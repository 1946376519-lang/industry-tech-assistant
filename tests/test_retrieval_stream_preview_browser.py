"""Live paper previews use validated checkpoints without committing pending searches."""
import math

import pytest
from playwright.sync_api import expect

from test_retrieval_browser import download_search, fill_search, paper, result, routes

pytestmark = pytest.mark.browser


def install_controlled_stream(page):
    page.add_init_script("""(() => {
      const original = window.fetch.bind(window);
      window.__paperStreamEnabled = false;
      window.__paperStreamCalls = 0;
      window.fetch = (input, options = {}) => {
        if (!window.__paperStreamEnabled || String(input) !== '/api/papers/search') {
          return original(input, options);
        }
        window.__paperStreamCalls += 1;
        const encoder = new TextEncoder();
        let active = true;
        const stream = new ReadableStream({
          start(controller) {
            window.__sendPaperEvent = event => controller.enqueue(encoder.encode(JSON.stringify(event) + '\\n'));
            window.__failPaperStream = () => controller.error(new Error('synthetic stream disconnected'));
            options.signal.addEventListener('abort', () => {
              if (active) controller.error(new DOMException('Aborted', 'AbortError'));
            }, {once: true});
          },
          cancel() { active = false; }
        });
        return Promise.resolve(new Response(stream, {headers: {'Content-Type': 'application/x-ndjson'}}));
      };
    })();""")


def coverage(scored=0, *, stage='scoring', status='running', total=2):
    return {'status': status, 'stage': stage, 'stop_reason': 'exhausted' if stage != 'fetching' else None,
            'pages_fetched': 1 if stage != 'fetching' else 0,
            'reported_total_initial': total, 'reported_total_latest': total, 'reported_total_max': total,
            'fetched_count': total if stage != 'fetching' else 0,
            'valid_count': total if stage != 'fetching' else 0,
            'scored_count': scored, 'unscored_count': total - scored if stage != 'fetching' else 0,
            'eligible_count': total if stage != 'fetching' else 0,
            'remaining_reported': 0, 'count_changed': False}


def send(page, event):
    page.evaluate('event => window.__sendPaperEvent(event)', event)


def begin_stream(page, *, total=2):
    page.evaluate('window.__paperStreamEnabled = true')
    page.get_by_label('检索词', exact=True).fill('new cooling query')
    page.get_by_role('button', name='检索并排序', exact=True).click()
    page.wait_for_function('typeof window.__sendPaperEvent === "function"')
    initial = result([], query='new cooling query')
    initial['coverage'] = coverage(stage='fetching', total=total)
    initial['rerank'] = {'status': 'pending', 'reason': 'not_run', 'metadata': None}
    send(page, {'type': 'start', 'record': initial})


def send_page(page, items):
    send(page, {'type': 'page', 'papers': items, 'coverage': coverage(total=len(items)),
                'totals': {'reported_total': len(items), 'upstream_count': len(items),
                           'invalid_count': 0, 'duplicate_count': 0}})


def unscored(rank):
    return paper(rank, 'unscored', title=f'流式材料 {rank}', raw_score=None, score=None,
                 rerank_rank=None, unscored_reason='not_run', tokens_before=None,
                 tokens_after=None, truncated=False, passage_used=None, input_ids=None)


def scored(rank, raw):
    return paper(rank, title=f'流式材料 {rank}', raw_score=raw, score=math.tanh(raw / 2),
                 rerank_rank=rank)


def test_stream_shows_candidates_and_scores_before_complete_without_unlocking_or_exporting_old_record(page, app_server):
    install_controlled_stream(page)
    with app_server(key=False) as (url, _):
        calls = routes(page, [result([paper(99, title='此前已完成材料')])])
        page.goto(url)
        fill_search(page)
        page.get_by_role('button', name='检索并排序', exact=True).click()
        expect(page.locator('#recommended-list .paper-title')).to_have_text('此前已完成材料')
        begin_stream(page)
        send_page(page, [unscored(1), unscored(2)])
        expect(page.locator('#unscored-list .paper-title')).to_have_text(['流式材料 1', '流式材料 2'])
        expect(page.locator('#result-heading')).to_contain_text('进行中')
        expect(page.locator('#result-basis')).to_contain_text('new cooling query')
        expect(page.locator('#download-retrieval')).to_be_disabled()
        expect(page.locator('#search-papers')).to_be_disabled()
        expect(page.locator('#project-save')).to_be_disabled()
        expect(page.locator('#retrieval-results [data-technical-source]').first).to_be_disabled()

        first, second = scored(1, 2.0), scored(2, 1.0)
        send(page, {'type': 'scores', 'papers': [first], 'coverage': coverage(scored=1),
                    'rerank': {'status': 'partial', 'metadata': None}})
        expect(page.locator('#recommended-list .paper-score')).to_have_text('展示分 0.7616')
        page.locator('#recommended-list .result-disclosure > summary').click()
        page.get_by_label('推荐区顺序', exact=True).select_option('original')
        send(page, {'type': 'scores', 'papers': [second], 'coverage': coverage(scored=2),
                    'rerank': {'status': 'succeeded', 'metadata': None}})
        expect(page.locator('#recommended-list .paper-card')).to_have_count(2)
        expect(page.locator('#recommended-list .result-disclosure').first).to_have_attribute('open', '')
        expect(page.get_by_label('推荐区顺序', exact=True)).to_have_value('original')
        expect(page.locator('#search-papers')).to_be_disabled()
        expect(page.locator('#download-retrieval')).to_be_disabled()

        final = result([first, second], query='new cooling query')
        final['coverage'] = coverage(scored=2, stage='done', status='complete')
        send(page, {'type': 'complete', 'record': final})
        expect(page.locator('#search-papers')).to_be_enabled()
        expect(page.locator('#download-retrieval')).to_be_enabled()
        expect(page.locator('#recommended-list .result-disclosure').first).to_have_attribute('open', '')
        expect(page.get_by_label('推荐区顺序', exact=True)).to_have_value('original')
        exported = download_search(page)
        assert exported['query'] == 'new cooling query'
        assert [p['title'] for p in exported['papers']] == ['流式材料 1', '流式材料 2']
        assert exported['coverage']['scored_count'] == 2
        assert page.evaluate('window.__paperStreamCalls') == 1
        assert len(calls['search']) == 1


@pytest.mark.parametrize('termination', ['stop', 'disconnect'])
def test_stopped_or_broken_stream_commits_received_preview_as_partial(page, app_server, termination):
    install_controlled_stream(page)
    with app_server(key=False) as (url, _):
        routes(page, [])
        page.goto(url)
        fill_search(page)
        begin_stream(page, total=1)
        send_page(page, [unscored(1)])
        first = scored(1, 2.0)
        send(page, {'type': 'scores', 'papers': [first], 'coverage': coverage(scored=1, total=1),
                    'rerank': {'status': 'partial', 'metadata': None}})
        expect(page.locator('#recommended-list .paper-score')).to_have_text('展示分 0.7616')
        expect(page.locator('#bge-status')).to_contain_text('已评分 1 篇')
        if termination == 'stop':
            page.get_by_role('button', name='停止并保留已获取结果', exact=True).click()
        else:
            page.evaluate('window.__failPaperStream()')
        expect(page.locator('#search-papers')).to_be_enabled()
        expect(page.locator('#bge-status')).to_contain_text('已停止' if termination == 'stop' else '已中断')
        expect(page.locator('#bge-note')).to_contain_text('保留 1 篇评分')
        exported = download_search(page)
        assert len(exported['papers']) == 1
        assert exported['papers'][0]['score'] == first['score']
        assert exported['coverage']['operation_complete'] is False
        assert exported['coverage']['operation_stop_reason'] == ('user_stopped' if termination == 'stop' else 'connection_lost')


def test_stream_failure_before_first_page_keeps_previous_completed_record(page, app_server):
    install_controlled_stream(page)
    with app_server(key=False) as (url, _):
        routes(page, [result([paper(99, title='此前已完成材料')])])
        page.goto(url)
        fill_search(page)
        page.get_by_role('button', name='检索并排序', exact=True).click()
        expect(page.locator('#recommended-list .paper-title')).to_have_text('此前已完成材料')
        begin_stream(page)
        send(page, {'type': 'error', 'error': {'message': '合成上游失败'}})
        expect(page.locator('#retrieval-status')).to_contain_text('合成上游失败')
        expect(page.locator('#search-papers')).to_be_enabled()
        expect(page.locator('#recommended-list .paper-title')).to_have_text('此前已完成材料')
        expect(page.locator('#bge-status')).to_contain_text('本次未运行')
        expect(page.locator('#bge-note')).to_contain_text('未取得新材料')
        assert download_search(page)['query'] == 'fan noise'


def test_true_zero_results_explain_no_material_for_bge_without_changing_or_repeating_the_query(page, app_server):
    empty = result([])
    empty['reported_total'] = 0
    with app_server(key=False) as (url, _):
        calls = routes(page, [empty])
        page.goto(url)
        fill_search(page)
        page.get_by_role('button', name='检索并排序', exact=True).click()
        expect(page.locator('#retrieval-summary')).to_contain_text('没有有效候选')
        expect(page.locator('#recommended-list')).to_contain_text('数据库未返回候选，BGE尚无材料可评分')
        expect(page.locator('#recommended-list')).to_contain_text('核心技术主题')
        expect(page.locator('#search-query')).to_have_value('fan noise')
        assert page.locator('#recommended-list button').count() == 0
        assert len(calls['search']) == 1


def test_invalid_candidates_are_not_described_as_a_database_zero_result(page, app_server):
    empty = result([])
    empty.update(reported_total=3, upstream_count=3, invalid_count=3)
    with app_server(key=False) as (url, _):
        routes(page, [empty])
        page.goto(url)
        fill_search(page)
        page.get_by_role('button', name='检索并排序', exact=True).click()
        expect(page.locator('#recommended-list')).to_contain_text('未取得有效候选')
        expect(page.locator('#recommended-list')).not_to_contain_text('数据库未返回候选')


def test_live_bge_status_replaces_previous_zero_record_and_finishes_with_terminal_status(page, app_server):
    install_controlled_stream(page)
    empty = result([])
    empty['reported_total'] = 0
    with app_server(key=False) as (url, _):
        routes(page, [empty])
        page.goto(url)
        fill_search(page)
        page.get_by_role('button', name='检索并排序', exact=True).click()
        expect(page.locator('#bge-status')).to_contain_text('本次未运行')
        begin_stream(page)
        send_page(page, [unscored(1), unscored(2)])
        first, second = scored(1, 2.0), scored(2, 1.0)
        send(page, {'type': 'scores', 'papers': [first], 'coverage': coverage(scored=1),
                    'rerank': {'status': 'partial', 'metadata': None}})
        expect(page.locator('#bge-status')).to_contain_text('评分进行中')
        expect(page.locator('#bge-status')).to_contain_text('已评分 1 篇')
        send(page, {'type': 'scores', 'papers': [second], 'coverage': coverage(scored=2),
                    'rerank': {'status': 'succeeded', 'metadata': None}})
        expect(page.locator('#bge-status')).to_contain_text('已评分 2 篇')
        expect(page.locator('#bge-status')).not_to_contain_text('本次未运行')
        final = result([first, second], query='new cooling query')
        final['coverage'] = coverage(scored=2, stage='done', status='complete')
        send(page, {'type': 'complete', 'record': final})
        expect(page.locator('#search-papers')).to_be_enabled()
        expect(page.locator('#bge-status')).to_have_text('BGE 本次重排成功')


def test_live_failed_batch_status_does_not_claim_no_material_or_complete_success(page, app_server):
    install_controlled_stream(page)
    with app_server(key=False) as (url, _):
        routes(page, [])
        page.goto(url)
        fill_search(page)
        begin_stream(page, total=1)
        send_page(page, [unscored(1)])
        failed = {'status': 'failed', 'metadata': None,
                  'error': {'code': 'inference_failed', 'message': '合成本批评分失败'}}
        send(page, {'type': 'scores', 'papers': [], 'coverage': coverage(scored=0, total=1), 'rerank': failed})
        expect(page.locator('#bge-status')).to_contain_text('本批评分未完成')
        expect(page.locator('#bge-note')).to_contain_text('合成本批评分失败')
        final = result([unscored(1)], query='new cooling query')
        final['rerank'] = failed
        final['coverage'] = coverage(scored=0, stage='done', status='complete', total=1)
        send(page, {'type': 'complete', 'record': final})
        expect(page.locator('#search-papers')).to_be_enabled()
        expect(page.locator('#bge-status')).to_contain_text('本次未完成重排')


def test_saved_search_restores_terminal_bge_status_after_reload(page, app_server):
    with app_server(key=False) as (url, _):
        routes(page, [result([paper(1, title='保存的已评分材料')])])
        page.goto(url)
        fill_search(page)
        page.get_by_role('button', name='检索并排序', exact=True).click()
        expect(page.locator('#bge-status')).to_have_text('BGE 本次重排成功')
        page.locator('#project-save').click()
        expect(page.locator('#project-status')).to_contain_text('已保存')
        page.reload()
        expect(page.locator('#recommended-list .paper-title')).to_have_text('保存的已评分材料')
        expect(page.locator('#bge-status')).to_have_text('BGE 本次重排成功')


def test_late_health_response_does_not_replace_a_first_search_failure_status(page, app_server):
    install_controlled_stream(page)
    delayed_health = []
    with app_server(key=False) as (url, _):
        routes(page, [])
        page.route('**/api/retrieval-status', lambda route: delayed_health.append(route))
        page.goto(url)
        fill_search(page)
        begin_stream(page)
        send(page, {'type': 'error', 'error': {'message': '合成首批获取失败'}})
        expect(page.locator('#search-papers')).to_be_enabled()
        expect(page.locator('#bge-status')).to_have_text('BGE 本次未运行')
        assert len(delayed_health) == 1
        delayed_health[0].fulfill(json={'status': 'ready'})
        page.wait_for_function("performance.getEntriesByName(location.origin + '/api/retrieval-status').length > 0")
        expect(page.locator('#bge-status')).to_have_text('BGE 本次未运行')
        expect(page.locator('#bge-note')).to_contain_text('未取得新材料')


def test_stopped_scored_search_keeps_interrupted_status_after_sort_and_saved_reload(page, app_server):
    install_controlled_stream(page)
    with app_server(key=False) as (url, _):
        routes(page, [])
        page.goto(url)
        fill_search(page)
        begin_stream(page, total=1)
        send_page(page, [unscored(1)])
        send(page, {'type': 'scores', 'papers': [scored(1, 2.0)],
                    'coverage': coverage(scored=1, total=1),
                    'rerank': {'status': 'succeeded', 'metadata': None}})
        expect(page.locator('#bge-status')).to_contain_text('已评分 1 篇')
        page.get_by_role('button', name='停止并保留已获取结果', exact=True).click()
        expect(page.locator('#search-papers')).to_be_enabled()
        expect(page.locator('#bge-status')).to_contain_text('已停止')
        page.get_by_label('推荐区顺序', exact=True).select_option('original')
        expect(page.locator('#bge-status')).to_contain_text('已停止')
        expect(page.locator('#bge-note')).to_contain_text('保留 1 篇评分')
        page.locator('#project-save').click()
        expect(page.locator('#project-status')).to_contain_text('已保存')
        page.reload()
        expect(page.locator('#recommended-list .paper-score')).to_have_text('展示分 0.7616')
        expect(page.locator('#bge-status')).to_contain_text('已停止')
        expect(page.locator('#bge-status')).not_to_contain_text('重排成功')
        expect(page.locator('#bge-note')).to_contain_text('保留 1 篇评分')


@pytest.mark.parametrize(('group', 'name', 'section', 'list_id', 'raw'), [
    ('supplementary', '补充', 'supplementary-section', 'supplementary-list', -1.0),
    ('below_threshold', '低分', 'below-threshold-section', 'below-threshold-list', -6.0),
    ('unscored', '未评分', 'unscored-section', 'unscored-list', None),
])
def test_zero_recommendations_explains_retained_candidates_and_opens_the_requested_group(page, app_server, group, name, section, list_id, raw):
    item = paper(1, group, title='保留的非推荐材料', raw_score=raw,
                 score=None if raw is None else math.tanh(raw / 2))
    with app_server(key=False) as (url, _):
        routes(page, [result([item])])
        page.goto(url)
        fill_search(page)
        page.get_by_role('button', name='检索并排序', exact=True).click()
        expect(page.locator('#recommended-list')).to_contain_text('已获取 1 篇')
        page.get_by_role('button', name=f'查看{name}候选（1）', exact=True).click()
        expect(page.locator(f'#{list_id} .paper-title')).to_be_visible()
        if group != 'unscored':
            expect(page.locator(f'#{section}')).to_have_attribute('open', '')
            expect(page.locator(f'#{list_id} .paper-score')).to_have_text(f'展示分 {item["score"]:.4f}')
        else:
            assert page.locator(f'#{list_id} .paper-score').count() == 0
        assert download_search(page)['papers'][0]['display_group'] == group
