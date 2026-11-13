"""Paper recovery uses only mocked local reranking; no source or generation is repeated."""
from datetime import datetime, timedelta, timezone
import json
import math

import pytest
from playwright.sync_api import expect

from test_retrieval_browser import download_search, fill_search, paper, result, routes

pytestmark = pytest.mark.browser


def score(row, raw=2):
    return dict(id=row['id'], raw_score=raw, score=math.tanh(raw / 2), display_group='recommended',
        rerank_rank=1, unscored_reason=None, tokens_before=4, tokens_after=3, truncated=True,
        passage_used='合成评分片段', input_ids=[1, 2, 3])


def install(page, *, fail_second=False):
    papers = [paper(i, 'below_threshold', raw_score=-4, score=math.tanh(-2)) for i in range(1, 32)]
    papers.append(paper(32, 'unscored', abstract=None, abstract_status='missing', raw_score=None,
                        score=None, rerank_rank=None, unscored_reason='missing_abstract'))
    response = result(papers)
    response['coverage'] = dict(status='complete', stage='done', stop_reason='exhausted', pages_fetched=1,
        fetched_count=32, valid_count=32, scored_count=31, unscored_count=1, remaining_reported=0)
    response['source_acquisition'] = dict(status='succeeded', cache_status='not_cached',
        pages=[dict(page=1, acquired_at='2026-10-20T01:00:00Z')])
    calls = routes(page, [response])
    calls['rerank'] = []
    source = dict(state='ready', api_key_configured=False, message='来源状态已知',
                  retry_after_seconds=None, resets_at=None, last_checked_at=None)
    page.route('**/api/paper-source-status', lambda route: route.fulfill(json=source))
    def rerank(route):
        body = route.request.post_data_json
        calls['rerank'].append(body)
        if fail_second and len(calls['rerank']) == 2:
            route.fulfill(status=503, json={'error': {'code': 'not_ready', 'message': '合成本地模型未就绪'}})
            return
        rows = [score(row, 4 if row['original_rank'] == 31 else 2) for row in body['papers']]
        route.fulfill(json=dict(schema_version='paper-rerank-batch/1.0', status='succeeded',
            source_basis='reused_client_candidates', scores=rows, metadata=response['rerank']['metadata']))
    page.route('**/api/papers/rerank', rerank)
    return calls, source, response


def acquire(page):
    fill_search(page)
    page.locator('#search-papers').click()
    expect(page.locator('#retrieval-summary')).to_contain_text('32 篇有效候选')


def test_default_topic_manual_override_and_explicit_reset_need_no_generation(page, app_server):
    with app_server(key=False) as (url, upstream):
        calls, _, _ = install(page)
        page.goto(url)
        page.locator('#problem').fill('企业设备必须低于60分贝且不能更换主机')
        page.locator('#search-query').fill('indoor equipment noise')
        expect(page.locator('#ranking-query')).to_have_value('indoor equipment noise')
        page.locator('#ranking-query').fill('人工主题与完整条件')
        page.locator('#search-query').fill('fan noise')
        expect(page.locator('#ranking-query')).to_have_value('人工主题与完整条件')
        page.locator('#use-search-topic').click()
        expect(page.locator('#ranking-query')).to_have_value('fan noise')
        expect(page.locator('#problem')).to_have_value('企业设备必须低于60分贝且不能更换主机')
        assert not calls['search'] and not calls['plans'] and not calls['rerank'] and not upstream


def test_budget_cooldown_keeps_local_rerank_available_preserves_source_query_and_restores_result(page, app_server):
    with app_server(key=False) as (url, upstream):
        calls, source, original = install(page)
        page.goto(url)
        acquire(page)
        expect(page.locator('#paper-result-diagnostics')).to_contain_text('缺少可用摘要 1 篇')
        expect(page.locator('#paper-result-diagnostics')).to_contain_text('已评分候选均低于推荐阈值')
        source.update(state='budget_exhausted', message='文献库本轮预算已耗尽', retry_after_seconds=3600,
            resets_at=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat())
        page.locator('#paper-source-refresh').click()
        expect(page.locator('#paper-source-status')).to_contain_text('预算已耗尽')
        expect(page.locator('#search-papers')).to_be_disabled()
        expect(page.locator('#rerank-existing')).to_be_enabled()
        page.locator('#search-query').fill('new unsent topic')
        page.locator('#rerank-existing').click()
        expect(page.locator('#rerank-existing')).to_be_enabled()
        expect(page.locator('#paper-recovery-summary')).to_contain_text('已评分 31 篇')
        expect(page.locator('#paper-recovery-query-note')).to_contain_text('未向文献库执行')
        saved = download_search(page)
        assert [len(body['papers']) for body in calls['rerank']] == [30, 1]
        assert all(body['ranking_query'] == 'new unsent topic' for body in calls['rerank'])
        assert saved['query'] == 'fan noise' and saved['retrieved_at'] == original['retrieved_at']
        assert saved['source_acquisition'] == original['source_acquisition']
        assert saved['coverage'] == original['coverage']
        assert saved['local_rerank']['current_query'] == 'new unsent topic'
        assert saved['papers'][30]['rerank_rank'] == 1
        assert saved['papers'][31]['raw_score'] is None and saved['papers'][31]['unscored_reason'] == 'missing_abstract'
        assert len(saved['score_history']) == 1
        assert '"abstract"' not in json.dumps(saved['score_history']) and '"input_ids"' not in json.dumps(saved['score_history'])
        page.locator('#project-save').click()
        expect(page.locator('#project-status')).to_contain_text('已保存')
        page.reload()
        expect(page.locator('#paper-recovery-summary')).to_contain_text('已评分 31 篇')
        assert download_search(page)['local_rerank'] == saved['local_rerank']
        assert len(calls['search']) == 1 and not calls['plans'] and not upstream


@pytest.mark.parametrize('termination', ['failure', 'stop'])
def test_partial_recovery_never_reuses_old_scores_after_failed_or_stopped_second_batch(page, app_server, termination):
    if termination == 'stop':
        page.add_init_script('''(() => {
          const original = window.fetch.bind(window); let batches = 0;
          window.fetch = (url, options = {}) => {
            if (String(url) === '/api/papers/rerank' && ++batches === 2) {
              window.__recoveryWaiting = true;
              return new Promise((resolve, reject) => options.signal.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), {once: true}));
            }
            return original(url, options);
          };
        })();''')
    with app_server(key=False) as (url, upstream):
        calls, _, _ = install(page, fail_second=termination == 'failure')
        page.goto(url)
        acquire(page)
        page.locator('#rerank-existing').click()
        if termination == 'stop':
            page.wait_for_function('window.__recoveryWaiting === true')
            expect(page.locator('#download-retrieval')).to_be_disabled()
            page.locator('#stop-search').click()
        expect(page.locator('#rerank-existing')).to_be_enabled()
        saved = download_search(page)
        assert sum(p['raw_score'] is not None for p in saved['papers']) == 30
        assert saved['papers'][30]['raw_score'] is None
        assert saved['papers'][30]['unscored_reason'] == ('user_stopped' if termination == 'stop' else 'not_ready')
        assert saved['rerank']['status'] == 'partial'
        assert saved['local_rerank']['scored_count'] == 30
        assert len(calls['search']) == 1 and not calls['plans'] and not upstream
