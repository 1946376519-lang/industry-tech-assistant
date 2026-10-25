"""Retrieve then rerank adapter; score presentation is not calibration."""
import asyncio
import copy
from datetime import datetime, timezone
import json
import math
from urllib.parse import urlsplit

import httpx

from app.openalex import read_limited
from app.paper_models import RetrievalError

MODEL = 'BAAI/bge-reranker-v2-m3'
REVISION = '953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e'
TRANSFORM = 'tanh_half_logit_v1'
THRESHOLDS = {
    'recommended': dict(lower=0, upper=1, lower_inclusive=True, upper_inclusive=True),
    'supplementary': dict(lower=-.5, upper=0, lower_inclusive=True, upper_inclusive=False),
    'below_threshold': dict(lower=-1, upper=-.5, lower_inclusive=True, upper_inclusive=False),
}
MESSAGES = {'not_ready': '本地 BGE 尚未就绪，候选已保留。', 'busy': '本地 BGE 正忙，候选已保留。',
            'queue_timeout': '等待本地 BGE 超时，候选已保留，请稍后主动重试。',
            'query_too_long': '匹配需求超过192 tokens，请缩短后主动重试。候选已保留。',
            'out_of_memory': '本地模型显存不足，候选已保留。', 'timeout': '本地重排超时，候选已保留。',
            'invalid_response': '本地重排结果未通过完整性检查，候选已保留且未评分。'}
MESSAGES.update(inference_failed='本地模型评分失败，已校验的评分与候选保留。', invalid_input='本地重排输入未通过校验。')


def display_score(raw):
    if type(raw) not in (int, float) or not math.isfinite(raw):
        raise ValueError('Invalid raw score')
    return math.tanh(raw / 2)


def display_group(score):
    if not math.isfinite(score) or not -1 <= score <= 1:
        raise ValueError('Invalid display score')
    return 'recommended' if score >= 0 else 'supplementary' if score >= -.5 else 'below_threshold'


def local_base(value):
    try:
        parsed = urlsplit(value)
        if (parsed.scheme != 'http' or parsed.hostname not in ('127.0.0.1', 'localhost', '::1') or
                parsed.username or parsed.password or parsed.path not in ('', '/') or parsed.query or parsed.fragment or
                not parsed.port or not 1 <= parsed.port <= 65535):
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise RetrievalError('not_ready', MESSAGES['not_ready']) from None
    return value.rstrip('/')


def validate_metadata(payload):
    if not isinstance(payload, dict):
        raise ValueError()
    expected = dict(model=MODEL, revision=REVISION, max_length=512, query_max_tokens=192, batch_size=3)
    if any(type(payload.get(k)) is not type(v) or payload.get(k) != v for k, v in expected.items()):
        raise ValueError()
    if payload.get('device') != 'cuda:0' or payload.get('dtype') not in ('torch.float16', 'float16'):
        raise ValueError()
    return expected | {'device': payload['device'], 'dtype': payload['dtype']}


async def retrieval_status(settings, transport=None):
    try:
        base = local_base(settings.reranker_base_url)
        async with asyncio.timeout(2):
            async with httpx.AsyncClient(timeout=2, transport=transport, follow_redirects=False, trust_env=False) as client:
                async with client.stream('GET', base + '/healthz') as response:
                    raw = await read_limited(response, 16384)
                    payload = json.loads(raw)
                    if response.status_code != 200 or payload.get('status') != 'ready':
                        raise ValueError()
        return {'status': 'ready'} | validate_metadata(payload)
    except (RetrievalError, httpx.HTTPError, TimeoutError, ValueError, TypeError, AttributeError):
        return {'status': 'unavailable'}


def checked_scores(payload, candidates):
    metadata = validate_metadata(payload)
    duration = payload.get('duration_ms')
    if type(duration) not in (int, float) or not math.isfinite(duration) or duration < 0:
        raise ValueError()
    metadata['duration_ms'] = duration
    scores = payload.get('scores')
    if not isinstance(scores, list) or len(scores) != len(candidates):
        raise ValueError()
    wanted = {p['id'] for p in candidates}
    seen, validated = set(), {}
    for row in scores:
        if not isinstance(row, dict) or not isinstance(row.get('id'), str) or row['id'] not in wanted or row['id'] in seen:
            raise ValueError()
        seen.add(row['id'])
        before, after, ids = row.get('tokens_before'), row.get('tokens_after'), row.get('input_ids')
        if (type(before) is not int or type(after) is not int or not 0 < after <= before or after > 512 or
                not isinstance(ids, list) or len(ids) != after or any(type(x) is not int or x < 0 for x in ids) or
                type(row.get('truncated')) is not bool or row['truncated'] != (before > after) or
                not isinstance(row.get('passage_used'), str) or not row['passage_used'].strip()):
            raise ValueError()
        score = display_score(row.get('raw_score'))
        validated[row['id']] = {k: row[k] for k in ('raw_score', 'tokens_before', 'tokens_after', 'truncated', 'passage_used', 'input_ids')}
        validated[row['id']].update(score=score, display_group=display_group(score), unscored_reason=None)
    if seen != wanted:
        raise ValueError()
    return validated, metadata


async def rerank_papers(papers, ranking_query, settings, transport=None):
    candidates = [p for p in papers if p['abstract_status'] == 'available']
    if not candidates:
        return {'status': 'not_applicable', 'reason': 'no_candidates' if not papers else 'no_abstracts', 'error': None, 'metadata': None}
    code = 'invalid_response'
    try:
        base = local_base(settings.reranker_base_url)
        async with asyncio.timeout(45):
            async with httpx.AsyncClient(timeout=httpx.Timeout(45, connect=2), transport=transport, follow_redirects=False, trust_env=False) as client:
                async with client.stream('POST', base + '/rerank', json={
                    'ranking_query': ranking_query,
                    'papers': [{k: p[k] for k in ('id', 'title', 'abstract', 'original_rank')} for p in candidates],
                }) as response:
                    raw = await read_limited(response, 4 * 1024 * 1024)
                    payload = json.loads(raw)
                    if response.status_code != 200:
                        error = payload.get('error', {}) if isinstance(payload, dict) else {}
                        code = error.get('code') if isinstance(error, dict) else 'invalid_response'
                        raise RetrievalError(code if code in MESSAGES else 'invalid_response', '')
        scores, metadata = checked_scores(payload, candidates)
        ordered = sorted(candidates, key=lambda p: (-scores[p['id']]['raw_score'], p['original_rank']))
        ranks = {p['id']: i for i, p in enumerate(ordered, 1)}
        for paper in candidates:
            paper.update(scores[paper['id']], rerank_rank=ranks[paper['id']])
        return {'status': 'succeeded', 'error': None, 'metadata': metadata}
    except (httpx.TimeoutException, TimeoutError):
        code = 'timeout'
    except httpx.RequestError:
        code = 'not_ready'
    except RetrievalError as error:
        code = error.code if error.code in MESSAGES else 'invalid_response'
    except (ValueError, TypeError, KeyError, OverflowError):
        code = 'invalid_response'
    for paper in papers:
        if paper['abstract_status'] == 'available':
            paper['unscored_reason'] = code
    return {'status': 'unavailable' if code == 'not_ready' else 'failed',
            'error': {'code': code, 'message': MESSAGES[code]}, 'metadata': None}


async def search_papers(body, settings, openalex_transport=None, reranker_transport=None, *, page_fetcher=None):
    # Import at the boundary so the workflow can reuse the independently tested
    # local batch adapter without a module initialization cycle.
    from app.paper_workflow import search_events
    async for event in search_events(body, settings, openalex_transport, reranker_transport,
                                    page_fetcher=page_fetcher):
        if event['type'] == 'error':
            error = event['error']
            raise RetrievalError(error['code'], error['message'], error['status_code'],
                                 diagnostics=error.get('diagnostics'))
        if event['type'] == 'complete':
            return event['record']
