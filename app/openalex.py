"""Bounded OpenAlex page adapter. Only explicit search words leave the app.

API reference: https://help.openalex.org/api/search/ and /api/authentication/.
This is application adapter code, not an OpenAlex-hosted ranking model.
"""
import asyncio
import json
import re
from urllib.parse import quote, unquote

import httpx

from app.paper_models import RetrievalError

MAX_RESPONSE_BYTES = 8 * 1024 * 1024
PAGE_SIZE = 100
FIELDS = 'id,title,publication_year,authorships,primary_location,doi,abstract_inverted_index'


def reconstruct_abstract(index):
    if index is None:
        return None, 'missing'
    if not isinstance(index, dict):
        return None, 'invalid_index'
    if not index:
        return None, 'empty'
    positions = {}
    for word, offsets in index.items():
        if not isinstance(word, str) or not word.strip() or not isinstance(offsets, list) or not offsets:
            return None, 'invalid_index'
        for position in offsets:
            if type(position) is not int or not 0 <= position <= 9999 or position in positions:
                return None, 'invalid_index'
            positions[position] = word
    if not positions or set(positions) != set(range(len(positions))):
        return None, 'invalid_index'
    text = ' '.join(positions[i] for i in range(len(positions)))
    if len(text) > 30000:
        return None, 'too_large'
    return (text, 'available') if text.strip() else (None, 'empty')


def normalized_doi(value):
    if not isinstance(value, str):
        return None
    value = re.sub(r'^https?://(?:dx\.)?doi\.org/', '', value.strip(), flags=re.I)
    try:
        value = unquote(value, errors='strict')
    except (UnicodeError, ValueError):
        return None
    if len(value) > 2000 or not re.fullmatch(r'10\.\d{4,9}/[^\s\x00-\x1f<>"\\]+', value, flags=re.I):
        return None
    return 'https://doi.org/' + quote(value.lower(), safe="/():;._-!$&'*,=+@~")


def normalize_works(payload, *, offset=0, seen_ids=None, seen_dois=None):
    if not isinstance(payload, dict) or not isinstance(payload.get('results'), list) or len(payload['results']) > PAGE_SIZE:
        raise RetrievalError('openalex_invalid_response', '文献库返回格式异常，原有记录已保留。')
    count = payload.get('meta', {}).get('count') if isinstance(payload.get('meta'), dict) else None
    if type(count) is not int or count < 0:
        raise RetrievalError('openalex_invalid_response', '文献库返回格式异常，原有记录已保留。')
    papers = []
    ids = seen_ids if seen_ids is not None else set()
    dois = seen_dois if seen_dois is not None else set()
    invalid = duplicate = 0
    for rank, item in enumerate(payload['results'], offset + 1):
        if not isinstance(item, dict):
            invalid += 1
            continue
        identifier = item.get('id')
        title = item.get('title')
        if not isinstance(identifier, str) or not re.fullmatch(r'https://openalex\.org/W\d+', identifier):
            invalid += 1
            continue
        if not isinstance(title, str) or not title.strip() or len(title) > 2000:
            invalid += 1
            continue
        doi = normalized_doi(item.get('doi'))
        if identifier in ids or (doi and doi in dois):
            duplicate += 1
            continue
        ids.add(identifier)
        if doi:
            dois.add(doi)
        abstract, abstract_status = reconstruct_abstract(item.get('abstract_inverted_index'))
        authors = []
        for author in (item.get('authorships') or [])[:100] if isinstance(item.get('authorships'), list) else []:
            name = author.get('author', {}).get('display_name') if isinstance(author, dict) and isinstance(author.get('author'), dict) else None
            if isinstance(name, str) and name.strip():
                authors.append(name[:500])
        location = item.get('primary_location')
        source = location.get('source') if isinstance(location, dict) else None
        venue = source.get('display_name') if isinstance(source, dict) else None
        year = item.get('publication_year')
        papers.append(dict(id=identifier, title=title.strip(), year=year if type(year) is int else None,
                           authors=authors, venue=venue[:1000] if isinstance(venue, str) else None,
                           doi=doi, source_url=identifier, abstract=abstract, abstract_status=abstract_status,
                           original_rank=rank, raw_score=None, score=None, display_group='unscored',
                           rerank_rank=None, unscored_reason=abstract_status if abstract_status != 'available' else 'not_run',
                           tokens_before=None, tokens_after=None, truncated=None, passage_used=None, input_ids=None))
    return dict(reported_total=count, upstream_count=len(payload['results']), invalid_count=invalid,
                duplicate_count=duplicate, papers=papers)


async def read_limited(response, limit):
    data = bytearray()
    async for chunk in response.aiter_bytes():
        if len(data) + len(chunk) > limit:
            raise RetrievalError('response_too_large', '服务返回内容超过大小限制，未采用该响应。')
        data.extend(chunk)
    return bytes(data)


async def fetch_work_page(query: str, page=1, transport=None, byte_limit=None, *, api_key=None):
    # The official API supports bearer auth. Keep the key out of URLs, source
    # records and all error messages; never return an upstream error body.
    headers = {'Authorization': f'Bearer {api_key.strip()}'} if api_key and api_key.strip() else {}
    try:
        async with asyncio.timeout(25):
            async with httpx.AsyncClient(timeout=25, transport=transport, follow_redirects=False) as client:
                async with client.stream('GET', 'https://api.openalex.org/works', params={
                    'search': query, 'per_page': PAGE_SIZE, 'page': page, 'select': FIELDS,
                }, headers=headers) as response:
                    if response.status_code in (401, 403):
                        raise RetrievalError('openalex_authentication', '文献库认证未通过，请检查后端 OpenAlex 配置；原有记录已保留。', 503)
                    if response.status_code == 429:
                        raise RetrievalError('openalex_rate_limited', '文献库限流或额度暂不可用，请稍后主动重试。', 429)
                    if response.status_code != 200:
                        raise RetrievalError('openalex_unavailable', '暂时无法取得文献候选，原有记录已保留。')
                    raw = await read_limited(response, min(MAX_RESPONSE_BYTES, byte_limit) if byte_limit is not None else MAX_RESPONSE_BYTES)
        payload = json.loads(raw)
        # Shape validation happens before shared deduplication state is touched.
        if (not isinstance(payload, dict) or not isinstance(payload.get('results'), list)
                or len(payload['results']) > PAGE_SIZE or not isinstance(payload.get('meta'), dict)
                or type(payload['meta'].get('count')) is not int or payload['meta']['count'] < 0):
            raise ValueError()
        return payload, len(raw)
    except (httpx.TimeoutException, TimeoutError):
        raise RetrievalError('openalex_timeout', '文献检索超时，原有记录已保留。', 504) from None
    except httpx.RequestError:
        raise RetrievalError('openalex_network', '无法连接文献库，原有记录已保留。') from None
    except (ValueError, UnicodeError):
        raise RetrievalError('openalex_invalid_response', '文献库返回格式异常，原有记录已保留。') from None
