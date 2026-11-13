"""Bounded anonymous adapter for the observed CNIPA industry public HTML flow.

Each call opens its own cookie session. No JavaScript execution, login, retry,
external content fetch, indexing, model call, or server-side result cache.
"""
import asyncio
from datetime import datetime, timezone
from html.parser import HTMLParser
import re
from urllib.parse import urljoin, urlsplit

import httpx

from app.paper_models import RetrievalError
from app.patent_models import PUBLICATION_PATTERN

ENTRY = 'https://chinaip.cnipa.gov.cn/chinaip/index.html'
ORIGIN = 'https://chinaip.cnipa.gov.cn'
FIRST = '/search!doOverviewSearch4Index.action'
NEXT = '/search!doOverviewSearch.action'
DETAIL = '/search!doDetailSearch.action'
PROVIDER = 'CNIPA重点产业专利信息服务平台'
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
PAGE_SIZE = 10
FORM_FIELDS = frozenset(('wgViewmodle', 'strWhere', 'start', 'limit', 'option', 'iHitPointType',
                        'strSortMethod', 'strSources', 'strSynonymous', 'yuyijs', 'filterChannel',
                        'keyword2Save', 'key2Save', 'forward', 'otherWhere', 'fr', 'recordCursor'))
VOID = frozenset(('area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'track', 'wbr'))
HIDDEN = frozenset(('script', 'style', 'iframe', 'object', 'embed', 'svg', 'template', 'noscript'))


def invalid():
    return RetrievalError('cnipa_invalid_response', '专利平台返回页面无法核对，请稍后主动重试。')


class Node:
    def __init__(self, tag='', attrs=None):
        self.tag, self.attrs, self.children = tag, attrs or {}, []

    def walk(self):
        yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.walk()

    def text(self):
        if self.tag in HIDDEN:
            return ''
        parts = []
        for child in self.children:
            if isinstance(child, str):
                parts.append(child)
            else:
                text = child.text()
                parts.append(('\n' + text + '\n') if child.tag in ('p', 'br', 'claim') else text)
        return ''.join(parts)


class PublicHTML(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.root = Node()
        self.stack = [self.root]
        self.count = 0
        # HTMLParser never loads external DTDs; entity declarations are unsupported.
        if re.search(r'<!\s*ENTITY\b', html, re.I):
            raise invalid()
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.count += 1
        if self.count > 40000 or len(self.stack) > 128:
            raise invalid()
        node = Node(tag, dict(attrs))
        self.stack[-1].children.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if self.stack[-1].tag == tag and tag not in VOID:
            self.stack.pop()

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        self.stack[-1].children.append(data)

    def handle_decl(self, decl):
        # Outer observed HTML4 DOCTYPEs are inert. Fulltext declarations are not accepted.
        if any(node.attrs.get('id') in ('qlyqdiv', 'smsdiv') for node in self.stack):
            raise invalid()


def clean(value):
    return ' '.join(value.split())


def plain(value):
    return clean(PublicHTML(value).root.text())


def by_id(root, identifier):
    found = [node for node in root.walk() if node.attrs.get('id') == identifier]
    if len(found) > 1:
        raise invalid()
    return found[0] if found else None


def has_class(node, class_name):
    return class_name in (node.attrs.get('class') or '').split()


def form(root, identifier, path, base=ENTRY):
    node = by_id(root, identifier)
    if node is None or node.tag != 'form' or (node.attrs.get('method') or '').lower() != 'post':
        raise invalid()
    url = urljoin(base, node.attrs.get('action') or '')
    parsed = urlsplit(url)
    if (parsed.scheme != 'https' or parsed.netloc != 'chinaip.cnipa.gov.cn' or parsed.path != path
            or parsed.username or parsed.password or parsed.query or parsed.fragment):
        raise invalid()
    data = {}
    for item in node.walk():
        key = item.attrs.get('name')
        if item.tag == 'input' and key in FORM_FIELDS:
            if key in data:
                raise invalid()
            data[key] = item.attrs.get('value') or ''
    return url, data


def label(value):
    return re.sub(r'[\s:：()（）]', '', value)


def metadata(card):
    result = {}
    for node in card.walk():
        if node.tag != 'td':
            continue
        spans = [child for child in node.children if isinstance(child, Node) and child.tag == 'span']
        if not spans:
            continue
        prefix = clean(spans[0].text())
        key = label(prefix)
        text = clean(node.text())
        if prefix and text.startswith(prefix):
            result[key] = text[len(prefix):].strip()
    return result


def split_values(value):
    return [part.strip() for part in re.split(r'[;；]', value or '') if part.strip()]


def publication(value):
    return isinstance(value, str) and re.fullmatch(PUBLICATION_PATTERN, value) is not None


def normalize_page(root, body):
    _, data = form(root, 'searchForm', NEXT)
    try:
        actual_page = int(data['start'])
        limit = int(data['limit'])
        total_node = by_id(root, 'allRecordCnt')
        raw_total = total_node.attrs.get('value', '') if total_node else ''
        if not re.fullmatch(r'[0-9]{1,12}', raw_total):
            raise ValueError()
        total = int(raw_total)
    except (ValueError, KeyError):
        raise invalid() from None
    lists = [node for node in root.walk() if has_class(node, 'g_list')]
    if (actual_page != body.page or limit != PAGE_SIZE or len(lists) != 1
            or data.get('strWhere') != query_expression(body)):
        raise invalid()
    start_page = by_id(root, 'startPage')
    if start_page is not None and start_page.attrs.get('value') != str(body.page):
        raise invalid()
    cards = [node for node in lists[0].walk() if has_class(node, 'g_item')]
    if len(cards) > PAGE_SIZE or (not cards and total > 0) or (cards and total == 0):
        raise invalid()
    pages = (total + PAGE_SIZE - 1) // PAGE_SIZE
    if body.page > max(pages, 1):
        raise RetrievalError('cnipa_page_unavailable', '所选专利页已超出平台当前报告的范围，请重新检索。', 409)
    records, seen = [], set()
    invalid_count = duplicate_count = 0
    for position, card in enumerate(cards):
        fields = metadata(card)
        ids = [node.attrs.get('pnm') for node in card.walk() if node.tag == 'input' and node.attrs.get('name') == 'recordno']
        title_nodes = [node for node in card.walk() if node.attrs.get('name') == 'patti']
        number = ids[0] if len(ids) == 1 else None
        title = plain(title_nodes[0].attrs.get('title') or '') if len(title_nodes) == 1 else ''
        if not publication(number) or fields.get('公开公告号') != number or not title or len(title) > 2000:
            invalid_count += 1
            continue
        if number in seen:
            duplicate_count += 1
            continue
        seen.add(number)
        records.append(dict(publication_number=number, title=title,
                            application_number=fields.get('申请号') or None,
                            applicants=split_values(fields.get('申请专利权人')),
                            publication_date=fields.get('公开公告日') or None,
                            application_date=fields.get('申请日') or None,
                            ipc=split_values(fields.get('分类号')), abstract=fields.get('摘要') or None,
                            source_rank=(body.page - 1) * PAGE_SIZE + position + 1,
                            page=body.page, position=position, source_url=ENTRY, fulltext_status='not_requested'))
    warnings = ['仅反映该平台本次关键词检索及当前页；平台报告的数量不代表全部中国专利或完整覆盖。']
    if total > 5000:
        warnings.append('本应用最多可浏览500页（5000个来源位置）；超过范围的结果未获取，请缩小关键词范围。')
    if invalid_count or duplicate_count:
        warnings.append(f'当前页有{invalid_count}条无法核对、{duplicate_count}条重复，已跳过且保留原始位置。')
    return dict(provider=PROVIDER, source_url=ENTRY, retrieved_at=datetime.now(timezone.utc).isoformat(),
                query=body.query, field=body.field, page=body.page, page_size=PAGE_SIZE,
                reported_total=total, reported_pages=pages, has_next=body.page < min(pages, 500),
                has_previous=body.page > 1, upstream_count=len(cards), invalid_count=invalid_count,
                duplicate_count=duplicate_count, records=records, warnings=warnings)


async def request_html(client, method, url, data=None):
    # Routes are checked again at the I/O boundary, including the fixed entry GET.
    if url not in (ENTRY, ORIGIN + FIRST, ORIGIN + NEXT, ORIGIN + DETAIL):
        raise invalid()
    async with client.stream(method, url, data=data, headers={'Referer': ENTRY} if method == 'POST' else {}) as response:
        if response.status_code != 200:
            raise RetrievalError('cnipa_unavailable', '专利平台暂不可访问，可能需要人工访问或稍后主动重试。')
        raw = bytearray()
        async for chunk in response.aiter_bytes():
            raw.extend(chunk)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise RetrievalError('cnipa_response_too_large', '专利平台页面超过本次读取上限，请缩小检索范围。')
        try:
            html = raw.decode(response.charset_encoding or 'utf-8', errors='strict')
        except (UnicodeError, LookupError):
            raise invalid() from None
    if not html.strip():
        raise invalid()
    return PublicHTML(html).root


def query_expression(body):
    return ('名称' if body.field == 'title' else '摘要') + '=' + body.query


async def retrieve_page(client, body):
    entry = await request_html(client, 'GET', ENTRY)
    url, data = form(entry, 'searchForm', FIRST)
    data['strWhere'] = query_expression(body)
    root = await request_html(client, 'POST', url, data)
    if body.page > 1:
        # Validate the starting page before following its actual normal pagination form.
        normalize_page(root, body.model_copy(update={'page': 1}))
        url, data = form(root, 'searchForm', NEXT)
        data.update(strWhere=query_expression(body), start=str(body.page), limit=str(PAGE_SIZE))
        root = await request_html(client, 'POST', url, data)
    return root, normalize_page(root, body)


def paragraphs(section, kind):
    if section is None:
        return []
    result, seen = [], set()
    for node in section.walk():
        if node.tag != ('claim' if kind == 'claims' else 'p'):
            continue
        identifier = node.attrs.get('id') or ''
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_.:-]{0,99}', identifier) or identifier in seen:
            raise invalid()
        seen.add(identifier)
        text = '\n'.join(clean(line) for line in node.text().splitlines() if clean(line))
        if text:
            result.append(dict(id=identifier, number=clean(node.attrs.get('num') or '') or None, text=text))
    return result


def normalize_detail(root, body, selected):
    identity_node = by_id(root, 'paramPn')
    identity = identity_node.attrs.get('value') if identity_node else None
    # paramPn is dedicated publication metadata, never free text or citation matching.
    if not publication(identity):
        raise invalid()
    visible_identities = []
    for node in root.walk():
        if node.tag != 'tr':
            continue
        cells = [child for child in node.children if isinstance(child, Node) and child.tag == 'td']
        if len(cells) == 2 and label(cells[0].text()) in ('申请公布号', '授权公告号', '公开公告号'):
            visible_identities.append(clean(cells[1].text()))
    if identity != body.publication_number or any(value != identity for value in visible_identities):
        raise RetrievalError('cnipa_identity_mismatch', '专利平台返回的公开号与所选记录不同，请重新检索后选择。', 409)
    detail_title = None
    first_tab = by_id(root, 'nct1')
    if first_tab:
        titles = [node for node in first_tab.walk() if node.tag == 'h3']
        if len(titles) == 1:
            detail_title = clean(titles[0].text())
    claims = paragraphs(by_id(root, 'qlyqdiv'), 'claims')
    description = paragraphs(by_id(root, 'smsdiv'), 'description')
    missing = [name for name, rows in (('claims', claims), ('description', description)) if not rows]
    warnings = ['原文仅来自所选专利本次返回的权利要求书与说明书段落，未获取附图、PDF或法律状态。']
    if missing:
        warnings.append('平台本次未返回可核对的部分正文；缺失部分不能视为不存在。')
    return dict(provider=PROVIDER, source_url=ENTRY, retrieved_at=datetime.now(timezone.utc).isoformat(),
                query=body.query, field=body.field, page=body.page, position=body.position,
                publication_number=identity, title=detail_title or selected['title'],
                status='available' if not missing else 'unavailable' if len(missing) == 2 else 'partial',
                claims=claims, description=description, missing_sections=missing, warnings=warnings)


async def run_request(body, transport, fulltext):
    try:
        async with asyncio.timeout(45):
            async with httpx.AsyncClient(timeout=httpx.Timeout(45, connect=10), transport=transport,
                                         verify=True, trust_env=False, follow_redirects=False) as client:
                root, result = await retrieve_page(client, body)
                if not fulltext:
                    return result
                selected = next((record for record in result['records'] if record['position'] == body.position), None)
                if selected is None or selected['publication_number'] != body.publication_number:
                    raise RetrievalError('cnipa_identity_mismatch', '所选位置与公开号已无法核对，请重新检索后选择。', 409)
                url, data = form(root, 'detailSearch', DETAIL)
                data.update(strWhere=query_expression(body), start=str(body.page), limit='1',
                            recordCursor=str((body.page - 1) * PAGE_SIZE + body.position))
                detail = await request_html(client, 'POST', url, data)
                return normalize_detail(detail, body, selected)
    except (httpx.TimeoutException, TimeoutError):
        raise RetrievalError('cnipa_timeout', '专利平台本次读取超时，请稍后主动重试。', 504) from None
    except httpx.HTTPError:
        raise RetrievalError('cnipa_unavailable', '专利平台暂不可访问，请稍后主动重试。') from None
    except (ValueError, RecursionError):
        raise invalid() from None


async def search_patents(body, transport=None):
    return await run_request(body, transport, False)


async def fetch_patent_fulltext(body, transport=None):
    return await run_request(body, transport, True)
