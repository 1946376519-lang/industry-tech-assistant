"""Whole smart-patent workflow with synthetic sources and model responses."""
import json
import math

import pytest
from playwright.sync_api import expect

from test_patent_browser import patent, result as page_result

pytestmark = pytest.mark.browser

PLAN = {
    'technical_concepts': ['下压力', '气动'], 'application_contexts': ['汽车'],
    'expansion_terms': ['尾翼'],
    'queries': [{'query': '下压力', 'field': 'title', 'rationale': '检索技术概念'},
                {'query': '气动', 'field': 'abstract', 'rationale': '检索相关技术表述'}],
    'ranking_query': '汽车下压力与气动设计', 'explanation_zh': '应用场景用于本地相关性比较。',
    'model': 'deepseek-flash', 'generated_at': '2026-10-20T12:00:00Z',
}


def install(page, fail_source=False, stop_second=False, fail_ranking=False, zero_source=False, all_low=False):
    calls = {'plan': [], 'search': [], 'rank': [], 'fulltext': [], 'pending': []}
    page.route('**/api/retrieval-status', lambda route: route.fulfill(json={'status': 'unavailable'}))

    def plan(route):
        calls['plan'].append(route.request.post_data_json)
        route.fulfill(json=PLAN)

    def search(route):
        body = route.request.post_data_json
        calls['search'].append(body)
        if fail_source and body['query'] == '气动':
            route.fulfill(status=502, json={'error': {'code': 'cnipa_unavailable', 'message': '第二路暂不可用'}})
            return
        if stop_second and len(calls['search']) == 2:
            calls['pending'].append(route)
            return
        items = [patent(0, body['page'], title=f'汽车下压力设计 {body["page"]}')]
        if body['query'] == '气动':
            items.append(patent(1, body['page'], title='井下压力计'))
        data = page_result(body, items)
        data.update(reported_total=628 if body['query'] == '下压力' else 321,
                    reported_pages=63 if body['query'] == '下压力' else 33,
                    upstream_count=len(items), has_next=True)
        if zero_source:
            data.update(records=[], reported_total=0, reported_pages=0, upstream_count=0, has_next=False)
        route.fulfill(json=data)

    def rank(route):
        body = route.request.post_data_json
        calls['rank'].append(body)
        rows = []
        for index, record in enumerate(body['records']):
            raw = -3.0 if all_low or record['title'] == '井下压力计' else 2.0
            rows.append({'publication_number': record['publication_number'], 'raw_score': raw,
                         'score': math.tanh(raw / 2), 'display_group': 'below_threshold' if raw < 0 else 'recommended',
                         'rerank_rank': index + 1, 'unscored_reason': None, 'tokens_before': 3, 'tokens_after': 3,
                         'truncated': False, 'passage_used': record['title'] + '\n' + record['abstract'], 'input_ids': [1, 2, 3]})
        if fail_ranking:
            # A valid prefix followed by an unknown ID must commit no score.
            rows.append(dict(rows[0], publication_number='CN199999999A'))
        route.fulfill(json={'ranking_query': body['ranking_query'], 'records': rows,
            'rerank': {'status': 'succeeded', 'error': None, 'metadata': {
                'model': 'BAAI/bge-reranker-v2-m3', 'revision': '953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e',
                'device': 'cuda:0', 'dtype': 'float16', 'max_length': 512, 'query_max_tokens': 192,
                'batch_size': 3, 'duration_ms': 12.0}},
            'score_transform': 'tanh_half_logit_v1',
            'thresholds': {'recommended': {'lower': 0, 'upper': 1, 'lower_inclusive': True, 'upper_inclusive': True},
                           'supplementary': {'lower': -0.5, 'upper': 0, 'lower_inclusive': True, 'upper_inclusive': False},
                           'below_threshold': {'lower': -1, 'upper': -0.5, 'lower_inclusive': True, 'upper_inclusive': False}}})

    def fulltext(route):
        body = route.request.post_data_json
        calls['fulltext'].append(body)
        route.fulfill(json={**body, 'provider': 'CNIPA重点产业专利信息服务平台',
            'source_url': 'https://chinaip.cnipa.gov.cn/chinaip/index.html',
            'retrieved_at': '2026-10-20T12:01:00Z', 'title': '汽车下压力设计',
            'status': 'partial', 'claims': [{'id': 'cl0001', 'number': '0001', 'text': '合成权利要求'}],
            'description': [], 'missing_sections': ['description'], 'warnings': ['说明书未返回']})

    page.route('**/api/patents/plan', plan)
    page.route('**/api/patents/search', search)
    page.route('**/api/patents/rerank', rank)
    page.route('**/api/patents/fulltext', fulltext)
    return calls


def make_plan(page):
    page.locator('#patent-smart-need').fill('下压力 汽车')
    # Explicit input: generating a plan preserves this field rather than supplying it.
    page.get_by_label('专利匹配需求', exact=True).fill(PLAN['ranking_query'])
    page.get_by_role('button', name='生成专利检索方案', exact=True).click()
    expect(page.get_by_label('专利查询词 1', exact=True)).to_have_value('下压力')
    expect(page.get_by_label('专利匹配需求', exact=True)).to_have_value(PLAN['ranking_query'])


def export_record(page):
    with page.expect_download() as event:
        page.get_by_role('button', name='下载多路专利记录', exact=True).click()
    return json.loads(event.value.path().read_text(encoding='utf-8'))


def test_plan_review_multiroute_dedup_score_fulltext_origin_and_export(page, app_server):
    with app_server(key=False) as (url, _):
        calls = install(page)
        page.goto(url)
        make_plan(page)
        assert calls['search'] == []
        page.get_by_role('button', name='多路检索并排序', exact=True).click()
        expect(page.locator('#patent-smart-list .patent-smart-card')).to_have_count(1)
        expect(page.locator('#patent-smart-status')).to_contain_text('完成')
        assert '井下压力计' not in page.locator('#patent-smart-results').inner_text()
        page.locator('#patent-smart-list .patent-smart-card').first.locator(':scope > .result-disclosure > summary').click()
        page.locator('#patent-smart-list .patent-smart-card').first.get_by_role('button', name='读取中文全文', exact=True).click()
        expect(page.locator('#patent-smart-results')).to_contain_text('说明书未返回')
        data = export_record(page)
        assert data['schema_version'] == 'cnipa-patent-matching/1.1'
        assert len(data['records']) == 2
        matched = next(row for row in data['records'] if row['publication_number'] == 'CN100000000A')
        assert len(matched['origins']) == 2
        assert matched['score'] == pytest.approx(math.tanh(1))
        assert '合成权利要求' in json.dumps(data, ensure_ascii=False)
        assert calls['fulltext'] == [{'query': '下压力', 'field': 'title', 'page': 1, 'position': 0,
                                     'publication_number': 'CN100000000A'}]
        assert len(calls['plan']) == 1 and len(calls['search']) == 2
        assert all(row['ranking_query'] == PLAN['ranking_query'] for row in calls['rank'])
        page.get_by_label('专利查询词 1', exact=True).fill('新技术')
        page.get_by_role('button', name='继续获取各路下一页', exact=True).click()
        expect(page.locator('#patent-smart-status')).to_contain_text('完成')
        assert calls['search'][-2:] == [{'query': '下压力', 'field': 'title', 'page': 2},
                                       {'query': '气动', 'field': 'abstract', 'page': 2}]
        for width in (390, 1440):
            page.set_viewport_size({'width': width, 'height': 900})
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')


def test_partial_source_failure_retains_candidates_and_reports_each_route(page, app_server):
    with app_server(key=False) as (url, _):
        install(page, fail_source=True)
        page.goto(url)
        make_plan(page)
        page.get_by_role('button', name='多路检索并排序', exact=True).click()
        expect(page.locator('#patent-smart-status')).to_contain_text('完成')
        data = export_record(page)
        assert len(data['records']) == 1
        assert '第二路暂不可用' in json.dumps(data, ensure_ascii=False)
        expect(page.locator('#patent-smart-coverage')).to_contain_text('气动')


def test_stopping_retains_received_checkpoint_and_releases_shared_controls(page, app_server):
    with app_server(key=False) as (url, _):
        calls = install(page, stop_second=True)
        page.goto(url)
        make_plan(page)
        page.get_by_role('button', name='多路检索并排序', exact=True).click()
        expect(page.get_by_role('button', name='停止多路检索', exact=True)).to_be_enabled()
        expect(page.locator('#patent-smart-coverage')).to_contain_text('628')
        page.get_by_role('button', name='停止多路检索', exact=True).click()
        expect(page.get_by_role('button', name='多路检索并排序', exact=True)).to_be_enabled()
        data = export_record(page)
        assert len(data['records']) == 1
        assert len(calls['rank']) == 0
        assert '停止' in json.dumps(data, ensure_ascii=False)


def test_bad_score_batch_cannot_commit_valid_prefix(page, app_server):
    with app_server(key=False) as (url, _):
        install(page, fail_ranking=True)
        page.goto(url)
        make_plan(page)
        page.get_by_role('button', name='多路检索并排序', exact=True).click()
        expect(page.locator('#patent-smart-status')).to_contain_text('完成')
        data = export_record(page)
        assert len(data['records']) == 2
        assert all(row['score'] is None for row in data['records'])


def test_smart_zero_queries_are_reported_as_zero_patents_without_page_ambiguity(page, app_server):
    with app_server(key=False) as (url, _):
        calls = install(page, zero_source=True)
        page.goto(url)
        make_plan(page)
        page.get_by_role('button', name='多路检索并排序', exact=True).click()
        expect(page.locator('#patent-smart-status')).to_contain_text('完成')
        coverage = page.locator('#patent-smart-coverage').inner_text()
        assert '来源报告0条' in coverage.replace(' ', '')
        assert '取得 1 页' not in coverage
        assert calls['rank'] == []


def test_stopping_new_search_before_first_response_keeps_old_record_intact(page, app_server):
    with app_server(key=False) as (url, _):
        install(page)
        page.goto(url)
        make_plan(page)
        page.get_by_role('button', name='多路检索并排序', exact=True).click()
        expect(page.locator('#patent-smart-status')).to_contain_text('完成')
        before = export_record(page)
        pending = []
        page.route('**/api/patents/search', lambda route: pending.append(route))
        page.get_by_label('专利查询词 1', exact=True).fill('新技术')
        page.get_by_role('button', name='多路检索并排序', exact=True).click()
        page.get_by_role('button', name='停止多路检索', exact=True).click()
        expect(page.get_by_role('button', name='多路检索并排序', exact=True)).to_be_enabled()
        after = export_record(page)
        for key in ('records', 'routes', 'score_batches', 'fulltexts_loaded', 'partial_reasons'):
            assert after[key] == before[key]
        assert not any('BGE：用户停止' in error for error in after['errors'])
