"""Offline browser acceptance: patent retrieval must work without any model."""
import json

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.browser


def patent(position=0, page=1, **changes):
    item = {
        'publication_number': f'CN{100000000 + (page - 1) * 10 + position}A',
        'title': f'电机散热结构 {page}-{position}',
        'application_number': None, 'applicants': ['某企业'],
        'publication_date': '2025-01-01', 'application_date': None,
        'ipc': ['H02K9/00'], 'abstract': '散热结构的摘要',
        'source_rank': (page - 1) * 10 + position + 1,
        'page': page, 'position': position,
        'source_url': 'https://chinaip.cnipa.gov.cn/chinaip/index.html',
        'fulltext_status': 'not_requested',
    }
    item.update(changes)
    return item


def result(body, records=None):
    page = body['page']
    return {
        'provider': 'CNIPA重点产业专利信息服务平台',
        'source_url': 'https://chinaip.cnipa.gov.cn/chinaip/index.html',
        'retrieved_at': '2026-10-20T01:00:00Z',
        **body, 'page_size': 10, 'reported_total': 23, 'reported_pages': 3,
        'has_next': page < 3, 'has_previous': page > 1,
        'upstream_count': 10, 'invalid_count': 0, 'duplicate_count': 0,
        'records': records if records is not None else [patent(i, page) for i in range(10)],
        'warnings': [],
    }


def install_routes(page, failures=False, attack=False):
    calls = {'search': [], 'fulltext': [], 'generation': []}
    page.route('**/api/retrieval-status', lambda route: route.fulfill(json={'status': 'unavailable'}))

    def search(route):
        body = route.request.post_data_json
        calls['search'].append(body)
        if failures and len(calls['search']) > 1:
            route.fulfill(status=502, json={'error': {'code': 'cnipa_unavailable', 'message': '官方检索暂时不可用'}})
            return
        records = None
        if attack:
            records = [patent(title='<img src=x onerror="window.__patentXss=true">',
                              source_url='javascript:window.__patentXss=true')]
        route.fulfill(json=result(body, records))

    def fulltext(route):
        body = route.request.post_data_json
        calls['fulltext'].append(body)
        route.fulfill(json={
            **body, 'provider': 'CNIPA重点产业专利信息服务平台',
            'source_url': 'https://chinaip.cnipa.gov.cn/chinaip/index.html',
            'retrieved_at': '2026-10-20T01:01:00Z', 'title': '电机散热结构',
            'status': 'available', 'missing_sections': [], 'warnings': [],
            'claims': [{'id': 'cl0001', 'number': '0001', 'text': '一种电机散热结构，包括散热通道。'}],
            'description': [{'id': 'p0001', 'number': '0001', 'text': '该结构用于改善电机散热。'}],
        })

    def generation(route):
        calls['generation'].append(route.request.url)
        route.fulfill(status=503, json={'error': {'message': '此测试不应调用模型'}})

    page.route('**/api/patents/search', search)
    page.route('**/api/patents/fulltext', fulltext)
    page.route('**/api/demand-cards', generation)
    page.route('**/api/search-plans', generation)
    return calls


def download(page):
    with page.expect_download() as event:
        page.get_by_role('button', name='下载专利检索记录', exact=True).click()
    return json.loads(event.value.path().read_text(encoding='utf-8'))


def test_patent_pagination_coverage_fulltext_and_export_without_models(page, app_server):
    with app_server(key=False) as (url, _):
        calls = install_routes(page)
        page.goto(url)
        page.get_by_label('技术问题', exact=True).fill('降低电机运行温度')
        page.locator('#patent-query').fill('电机散热')
        page.locator('#search-patents').click()
        expect(page.locator('#patent-results .patent-card')).to_have_count(10)
        expect(page.locator('#patent-summary')).to_contain_text('23')
        page.get_by_role('button', name='继续获取下一页', exact=True).click()
        expect(page.locator('#patent-results .patent-card').first).to_contain_text('电机散热结构 2-0')
        page.locator('#patent-results .patent-card').first.locator(':scope > .result-disclosure > summary').click()
        page.locator('#patent-results .patent-card').first.get_by_role('button', name='读取中文全文', exact=True).click()
        expect(page.locator('#patent-results .patent-card').first).to_contain_text('cl0001')
        exported = download(page)
        assert exported['schema_version'] == 'cnipa-patent-search/1.0'
        serialized = json.dumps(exported, ensure_ascii=False)
        assert '降低电机运行温度' in serialized
        assert 'CN100000010A' in serialized
        assert '一种电机散热结构' in serialized
        assert calls['search'] == [
            {'query': '电机散热', 'field': 'title', 'page': 1},
            {'query': '电机散热', 'field': 'title', 'page': 2},
        ]
        assert calls['fulltext'] == [{'query': '电机散热', 'field': 'title', 'page': 2,
                                     'position': 0, 'publication_number': 'CN100000010A'}]
        assert calls['generation'] == []
        for width in (390, 1440):
            page.set_viewport_size({'width': width, 'height': 900})
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')


def test_failed_new_search_keeps_original_snapshot_for_selected_fulltext(page, app_server):
    with app_server(key=False) as (url, _):
        calls = install_routes(page, failures=True)
        page.goto(url)
        page.locator('#patent-query').fill('电机散热')
        page.locator('#search-patents').click()
        expect(page.locator('#patent-results .patent-card')).to_have_count(10)
        page.locator('#patent-query').fill('轴承降噪')
        page.locator('#search-patents').click()
        expect(page.locator('#patent-status')).to_contain_text('官方检索暂时不可用')
        expect(page.locator('#patent-results .patent-card')).to_have_count(10)
        page.locator('#patent-results .patent-card').first.locator(':scope > .result-disclosure > summary').click()
        page.locator('#patent-results .patent-card').first.get_by_role('button', name='读取中文全文', exact=True).click()
        expect(page.locator('#patent-results .patent-card').first).to_contain_text('cl0001')
        assert calls['fulltext'][0]['query'] == '电机散热'
        assert '电机散热' in json.dumps(download(page), ensure_ascii=False)


def test_patent_text_is_safe_and_invalid_query_is_rejected_before_request(page, app_server):
    with app_server(key=False) as (url, _):
        calls = install_routes(page, attack=True)
        page.goto(url)
        page.locator('#patent-query').fill('名称=电机')
        page.locator('#search-patents').click()
        assert calls['search'] == []
        page.locator('#patent-query').fill('电机散热')
        page.locator('#search-patents').click()
        expect(page.locator('#patent-results .patent-card')).to_have_count(1)
        expect(page.locator('#patent-results')).to_contain_text('<img src=x onerror=')
        assert page.evaluate('window.__patentXss === true') is False
        assert page.locator('a[href^="javascript:"]').count() == 0


def test_zero_source_results_are_not_described_as_one_page_of_patents(page, app_server):
    with app_server(key=False) as (url, _):
        page.route('**/api/retrieval-status', lambda route: route.fulfill(json={'status': 'unavailable'}))

        def empty(route):
            body = route.request.post_data_json
            data = result(body, [])
            data.update(reported_total=0, reported_pages=0, upstream_count=0, has_next=False)
            route.fulfill(json=data)

        page.route('**/api/patents/search', empty)
        page.goto(url)
        page.locator('#patent-query').fill('下压力 汽车')
        page.locator('#search-patents').click()
        expect(page.locator('#patent-summary')).to_contain_text('0')
        assert '已获取 1 页' not in page.locator('#patent-summary').inner_text()
        assert '尚未审阅全部命中' not in page.locator('#patent-coverage').inner_text()
        assert '不重复' not in page.locator('#patent-list').inner_text()
