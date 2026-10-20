"""Bounded CNIPA adapter behavior against hand-checked synthetic HTML, HTTP only mocked."""
import asyncio
import importlib
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest
from pydantic import ValidationError

from app.paper_models import RetrievalError

FIXTURES = Path(__file__).parent / 'fixtures' / 'cnipa'
ENTRY = 'https://chinaip.cnipa.gov.cn/chinaip/index.html'
FIRST = '/search!doOverviewSearch4Index.action'
NEXT = '/search!doOverviewSearch.action'
DETAIL = '/search!doDetailSearch.action'


def fixture(name):
    return (FIXTURES / name).read_text(encoding='utf-8')


def modules():
    # Keep new contract absence an explicit failing assertion in the RED run.
    try:
        return importlib.import_module('app.cnipa'), importlib.import_module('app.patent_models')
    except ModuleNotFoundError:
        pytest.fail('The CNIPA adapter and strict patent contracts are not implemented')


def body(**kwargs):
    return modules()[1].PatentSearchInput(query='电机散热', **kwargs)


def full_body(**kwargs):
    return modules()[1].PatentFulltextInput(query='电机散热', publication_number='CN119000001A', position=0, **kwargs)


class PublicSession:
    def __init__(self, search=None, detail=None, next_page=None, entry=None):
        self.search = search if search is not None else fixture('results.html')
        self.detail = detail if detail is not None else fixture('detail.html')
        self.next_page = next_page
        self.entry = entry if entry is not None else fixture('entry.html')
        self.requests = []

    def __call__(self, request):
        self.requests.append(request)
        assert request.url.scheme == 'https' and request.url.host == 'chinaip.cnipa.gov.cn'
        if request.url.path == '/chinaip/index.html':
            assert request.method == 'GET' and 'cookie' not in request.headers
            return httpx.Response(200, text=self.entry, headers={'set-cookie': 'anonymous=synthetic; Path=/; Secure'})
        assert request.method == 'POST'
        assert request.headers['referer'] == ENTRY
        assert request.headers.get('cookie') == 'anonymous=synthetic'
        data = parse_qs(request.content.decode(), keep_blank_values=True)
        assert data['strWhere'] in (['名称=电机散热'], ['摘要=电机散热'])
        assert not any(key.lower() in ('username', 'password', 'authtoken') for key in data)
        if request.url.path == FIRST:
            html = self.search.replace('名称=电机散热', '摘要=电机散热') if data['strWhere'] == ['摘要=电机散热'] else self.search
            return httpx.Response(200, text=html)
        if request.url.path == NEXT:
            assert data['start'] == ['2'] and data['limit'] == ['10']
            html = self.next_page if self.next_page is not None else self.search
            if data['strWhere'] == ['摘要=电机散热']:
                html = html.replace('名称=电机散热', '摘要=电机散热')
            return httpx.Response(200, text=html)
        if request.url.path == DETAIL:
            assert data['limit'] == ['1']
            return httpx.Response(200, text=self.detail)
        pytest.fail(f'Unexpected public route: {request.url.path}')


def search(session, **kwargs):
    return asyncio.run(modules()[0].search_patents(body(**kwargs), transport=httpx.MockTransport(session)))


def fulltext(session, **kwargs):
    return asyncio.run(modules()[0].fetch_patent_fulltext(full_body(**kwargs), transport=httpx.MockTransport(session)))


def test_search_returns_metadata_plain_text_and_explicit_coverage():
    result = search(PublicSession())
    assert (result['reported_total'], result['reported_pages'], result['page_size']) == (21, 3, 10)
    assert result['provider'] == 'CNIPA重点产业专利信息服务平台' and result['source_url'] == ENTRY
    assert result['has_next'] is True and result['has_previous'] is False
    assert (result['upstream_count'], result['invalid_count'], result['duplicate_count']) == (1, 0, 0)
    assert result['retrieved_at'].endswith('+00:00') and result['warnings']
    record = result['records'][0]
    assert record == dict(publication_number='CN119000001A', title='合成电机散热结构',
        application_number='CN202410000001.0', applicants=['合成研究所', '合成实验室'],
        publication_date='2025.01.03', application_date='2024.01.02',
        ipc=['H02K9/06(2006.01)', 'H02K7/10(2006.01)'], abstract='合成摘要含散热组件。',
        source_rank=1, page=1, position=0, source_url=ENTRY, fulltext_status='not_requested')


def test_page_two_follows_actual_form_and_retains_source_rank():
    page2 = fixture('results.html').replace('name="start" value="1"', 'name="start" value="2"')
    session = PublicSession(next_page=page2)
    result = search(session, page=2, field='abstract')
    assert result['page'] == 2 and result['records'][0]['source_rank'] == 11
    assert result['has_previous'] is True
    assert [request.url.path for request in session.requests] == ['/chinaip/index.html', FIRST, NEXT]


def test_ignored_page_is_an_error():
    with pytest.raises(RetrievalError) as caught:
        search(PublicSession(), page=2)
    assert caught.value.code == 'cnipa_invalid_response'


def test_wrong_query_page_is_rejected_instead_of_misattributed():
    with pytest.raises(RetrievalError) as caught:
        search(PublicSession(search=fixture('results.html').replace('名称=电机散热', '名称=错误词')))
    assert caught.value.code == 'cnipa_invalid_response'


def test_wrong_field_page_is_rejected_instead_of_misattributed():
    with pytest.raises(RetrievalError):
        search(PublicSession(search=fixture('results.html').replace('名称=电机散热', '摘要=电机散热')))


def test_last_allowed_page_has_no_next_when_reported_total_exceeds_cap():
    html = fixture('results.html').replace('value="21"', 'value="8001"')
    session = PublicSession(search=html)
    def respond(request):
        if request.url.path == NEXT:
            assert parse_qs(request.content.decode())['start'] == ['500']
            return httpx.Response(200, text=html.replace('name="start" value="1"', 'name="start" value="500"'))
        return session(request)
    result = search(respond, page=500)
    assert result['has_next'] is False and result['reported_pages'] == 801
    assert result['records'][0]['source_rank'] == 4991 and result['warnings']


def test_invalid_and_duplicate_cards_do_not_shift_original_positions():
    html = fixture('results.html')
    card = html[html.index('<div class="g_item">'):html.index('</div>\n<form')]
    invalid = card.replace('pnm="CN119000001A"', 'pnm="invalid"').replace('CN119000001A</td>', 'invalid</td>')
    other = card.replace('CN119000001A', 'CN119000002A').replace('viewDetail(0)', 'viewDetail(3)')
    result = search(PublicSession(search=html.replace(card, card + invalid + card + other)))
    assert (result['upstream_count'], result['invalid_count'], result['duplicate_count']) == (4, 1, 1)
    assert [(r['position'], r['source_rank']) for r in result['records']] == [(0, 1), (3, 4)]


def test_valid_zero_results_is_distinct_from_malformed_empty_page():
    html = fixture('results.html')
    html = html[:html.index('<div class="g_item">')] + html[html.index('</div>\n<form'):]
    result = search(PublicSession(search=html.replace('value="21"', 'value="0"')))
    assert result['reported_total'] == 0 and result['reported_pages'] == 0 and result['records'] == []


@pytest.mark.parametrize('response', ['', '<html><body>系统维护</body></html>', '<input id="allRecordCnt" value="0">'])
def test_blank_or_changed_layout_is_not_false_zero_results(response):
    with pytest.raises(RetrievalError) as caught:
        search(PublicSession(search=response))
    assert caught.value.code == 'cnipa_invalid_response'


def test_missing_total_is_rejected():
    with pytest.raises(RetrievalError):
        search(PublicSession(search=fixture('results.html').replace('id="allRecordCnt"', 'id="changed"')))


def test_navigation_cap_is_visible_and_does_not_claim_complete_coverage():
    result = search(PublicSession(search=fixture('results.html').replace('value="21"', 'value="8001"')))
    assert result['reported_total'] == 8001 and result['reported_pages'] == 801
    assert any('500' in warning for warning in result['warnings'])


def test_fulltext_fetch_is_explicit_with_structured_plain_text_sections():
    session = PublicSession()
    result = fulltext(session)
    assert [request.url.path for request in session.requests] == ['/chinaip/index.html', FIRST, DETAIL]
    data = parse_qs(session.requests[-1].content.decode())
    assert data['recordCursor'] == ['0']
    assert result['status'] == 'available' and result['missing_sections'] == []
    assert result['title'] == '合成电机散热结构'
    assert result['claims'] == [dict(id='cl0001', number='0001', text='1.一种合成结构，包含散热片。\n其具有合成风道。')]
    assert result['description'] == [dict(id='p0001', number=None, text='技术领域'), dict(id='p0002', number='0001', text='本合成示例涉及散热。普通文字')]
    assert 'malicious' not in str(result) and 'evil.invalid' not in str(result)


def test_fulltext_page_two_uses_absolute_official_cursor():
    page2 = fixture('results.html').replace('name="start" value="1"', 'name="start" value="2"')
    session = PublicSession(next_page=page2)
    fulltext(session, page=2)
    assert parse_qs(session.requests[-1].content.decode())['recordCursor'] == ['10']


@pytest.mark.parametrize('section,wanted', [('qlyqdiv', 'claims'), ('smsdiv', 'description')])
def test_missing_fulltext_section_is_explicitly_partial(section, wanted):
    detail = fixture('detail.html').replace(f'id="{section}"', 'id="not-a-section"')
    result = fulltext(PublicSession(detail=detail))
    assert result['status'] == 'partial' and result['missing_sections'] == [wanted]
    assert result[wanted] == []


def test_navigation_labels_do_not_prove_fulltext_available():
    detail = fixture('detail.html')
    detail = detail[:detail.index('<div class="nc_left" id="qlyqdiv"')] + '<a>权利要求书</a><a>说明书</a></body></html>'
    result = fulltext(PublicSession(detail=detail))
    assert result['status'] == 'unavailable' and result['missing_sections'] == ['claims', 'description']


def test_detail_identity_mismatch_rejects_requested_number_only_in_citation():
    detail = fixture('detail.html').replace('CN119000001A', 'CN119000099A').replace('技术领域', '引用CN119000001A')
    with pytest.raises(RetrievalError) as caught:
        fulltext(PublicSession(detail=detail))
    assert caught.value.status_code == 409 and caught.value.code == 'cnipa_identity_mismatch'


def test_conflicting_hidden_and_visible_publication_metadata_is_rejected():
    detail = fixture('detail.html').replace('<td>CN119000001A</td>', '<td>CN119000099A</td>')
    with pytest.raises(RetrievalError) as caught:
        fulltext(PublicSession(detail=detail))
    assert caught.value.code == 'cnipa_identity_mismatch' and caught.value.status_code == 409


def test_detail_missing_dedicated_identity_is_rejected_even_if_text_contains_requested_number():
    detail = fixture('detail.html').replace('id="paramPn"', 'id="changed"').replace('申请公布号：', '引用：')
    with pytest.raises(RetrievalError):
        fulltext(PublicSession(detail=detail))


@pytest.mark.parametrize('declaration', ['<!DOCTYPE claim SYSTEM "https://evil.invalid/">', '<!ENTITY xxe SYSTEM "file:///secret">'])
def test_fulltext_fragment_rejects_declarations_without_entity_resolution(declaration):
    detail = fixture('detail.html').replace('<claim id=', declaration + '<claim id=')
    with pytest.raises(RetrievalError) as caught:
        fulltext(PublicSession(detail=detail))
    assert caught.value.code == 'cnipa_invalid_response'


def test_missing_required_selection_position_is_a_conflict():
    model = modules()[1].PatentFulltextInput(query='电机散热', publication_number='CN119000001A', position=8)
    with pytest.raises(RetrievalError) as caught:
        asyncio.run(modules()[0].fetch_patent_fulltext(model, transport=httpx.MockTransport(PublicSession())))
    assert caught.value.status_code == 409


def test_selection_identity_mismatch_prevents_detail_request():
    session = PublicSession(search=fixture('results.html').replace('CN119000001A', 'CN119000002A'))
    with pytest.raises(RetrievalError) as caught:
        fulltext(session)
    assert caught.value.status_code == 409 and all(r.url.path != DETAIL for r in session.requests)


@pytest.mark.parametrize('location', ['https://evil.invalid/search', '//evil.invalid/search', '/login.action'])
def test_entry_form_must_resolve_to_allowlisted_public_route(location):
    with pytest.raises(RetrievalError):
        search(PublicSession(entry=fixture('entry.html').replace('../search!doOverviewSearch4Index.action', location)))


@pytest.mark.parametrize('status', [302, 401, 403, 429, 500])
def test_upstream_errors_and_redirects_never_become_empty_success(status):
    def respond(request):
        return httpx.Response(status, headers={'location': 'https://evil.invalid/'}, text='secret upstream diagnostic')
    with pytest.raises(RetrievalError) as caught:
        search(respond)
    assert 'secret' not in caught.value.message


def test_oversized_html_is_bounded():
    with pytest.raises(RetrievalError) as caught:
        search(lambda request: httpx.Response(200, content=b'x' * (2 * 1024 * 1024 + 1)))
    assert caught.value.code == 'cnipa_response_too_large'


def test_network_timeout_is_a_safe_distinct_error():
    def respond(request):
        raise httpx.ReadTimeout('secret internal data', request=request)
    with pytest.raises(RetrievalError) as caught:
        search(respond)
    assert caught.value.code == 'cnipa_timeout' and 'secret' not in caught.value.message


@pytest.mark.parametrize('query', ['', '   ', 'a' * 101, 'a<b', 'a>b', "a'b", 'a&b', 'a\\b', 'a/b', 'a*b', 'a#b', 'a@b', 'a+b', 'a-b', 'a?b', 'a=b', 'a;b', 'a\nb', 'a\x00b'])
def test_queries_reject_unsafe_expression_syntax_without_sanitizing(query):
    with pytest.raises(ValidationError):
        modules()[1].PatentSearchInput(query=query)


def test_query_strips_outer_whitespace_and_has_strict_bounds():
    model = modules()[1]
    assert model.PatentSearchInput(query=' 电机散热 ').query == '电机散热'
    for values in ({'page': 0}, {'page': 501}, {'page': True}, {'page': '2'}, {'field': 'all'}, {'url': ENTRY}):
        with pytest.raises(ValidationError):
            model.PatentSearchInput(query='电机散热', **values)
    for values in ({'position': 10}, {'position': -1}, {'publication_number': 'http://evil.invalid'}, {'publication_number': 'CN119000001A extra'}):
        with pytest.raises(ValidationError):
            model.PatentFulltextInput(query='电机散热', **({'position': 0, 'publication_number': 'CN119000001A'} | values))
