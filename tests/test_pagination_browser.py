import asyncio
from contextlib import contextmanager
import json
import socket
import threading
import time

import pytest
from playwright.sync_api import expect
import httpx
import uvicorn

from test_retrieval_browser import result, paper, routes, fill_search, download_search
from test_paper_search import work, scoring
from app.main import create_app
from app.config import Settings

pytestmark = pytest.mark.browser


@contextmanager
def streaming_server():
    calls = {'openalex': [], 'reranker': []}

    async def oa(request):
        calls['openalex'].append(request)
        if request.url.params['page'] != '1':
            await asyncio.sleep(30)
        return httpx.Response(200, json={'meta': {'count': 905}, 'results': [work(i) for i in range(1, 101)]})

    def rr(request):
        if request.url.path == '/healthz':
            return httpx.Response(200, json=scoring([]) | {'status': 'ready'})
        calls['reranker'].append(request)
        ids = [p['id'] for p in json.loads(request.content)['papers']]
        return httpx.Response(200, json=scoring(ids))

    app = create_app(Settings(), openalex_transport=httpx.MockTransport(oa), reranker_transport=httpx.MockTransport(rr))
    sock = socket.socket(); sock.bind(('127.0.0.1', 0))
    server = uvicorn.Server(uvicorn.Config(app, log_level='error', lifespan='off'))
    thread = threading.Thread(target=server.run, kwargs={'sockets': [sock]}, daemon=True); thread.start()
    deadline = time.monotonic()+8
    while not server.started and time.monotonic()<deadline:
        time.sleep(.02)
    try:
        if not server.started: raise RuntimeError('Test server did not start')
        # This regression deliberately exercises the public continuous workspace.
        yield f'http://127.0.0.1:{sock.getsockname()[1]}/#all', calls
    finally:
        server.should_exit = True; thread.join(timeout=5); sock.close()


def test_real_stream_progress_can_stop_and_export_received_page(page):
    with streaming_server() as (url, calls):
        page.goto(url)
        fill_search(page)
        page.get_by_role('button', name='检索并排序', exact=True).click()
        expect(page.locator('#retrieval-progress')).to_contain_text('100 条')
        expect(page.locator('#retrieval-progress')).to_contain_text('已评分 100 篇', timeout=10000)
        expect(page.get_by_label('检索词', exact=True)).to_be_disabled()
        page.get_by_role('button', name='停止并保留已获取结果', exact=True).click()
        expect(page.locator('#coverage-summary')).to_contain_text('用户主动停止')
        expect(page.locator('#coverage-summary')).to_contain_text('805')
        expect(page.get_by_label('检索词', exact=True)).to_be_enabled()
        exported = download_search(page)
        assert len(exported['papers']) == 100 and exported['coverage']['status'] == 'partial'
        assert exported['coverage']['scored_count'] == 100
        assert len(calls['reranker']) == 4
        assert [len(json.loads(call.content)['papers']) for call in calls['reranker']] == [30, 30, 30, 10]
        assert all(item['raw_score'] is not None for item in exported['papers'])


def test_coverage_and_partial_scoring_are_visible_and_exported(page, app_server):
    data = result([paper(1), paper(2, 'unscored', raw_score=None, score=None, rerank_rank=None, unscored_reason='inference_failed')])
    data['coverage'] = {'status': 'partial', 'stop_reason': 'openalex_rate_limited', 'pages_fetched': 1,
                        'reported_total_initial': 905, 'reported_total_latest': 905, 'reported_total_max': 905,
                        'fetched_count': 2, 'valid_count': 2, 'scored_count': 1, 'unscored_count': 1,
                        'remaining_reported': 903, 'count_changed': False}
    data['rerank']['status'] = 'partial'
    with app_server(key=False) as (url, _):
        routes(page, [data])
        page.goto(url)
        fill_search(page)
        page.get_by_role('button', name='检索并排序', exact=True).click()
        expect(page.locator('#coverage-summary')).to_contain_text('部分完成')
        expect(page.locator('#coverage-summary')).to_contain_text('903')
        expect(page.locator('#coverage-summary')).to_contain_text('限流')
        expect(page.locator('#rerank-summary')).to_contain_text('部分')
        expect(page.locator('#bge-status')).to_contain_text('部分')
        exported = download_search(page)
        assert exported['schema_version'] == 'paper-search/3.0'
        assert exported['coverage']['scored_count'] == 1
        assert len(exported['papers']) == 2


def test_large_groups_use_incremental_rendering_but_export_all_papers(page, app_server):
    data = result([paper(i, 'unscored', score=None, raw_score=None, rerank_rank=None,
                         unscored_reason='missing', abstract_status='missing', abstract=None) for i in range(1, 122)])
    with app_server(key=False) as (url, _):
        routes(page, [data])
        page.goto(url)
        fill_search(page)
        page.get_by_role('button', name='检索并排序', exact=True).click()
        expect(page.locator('#unscored-list .paper-card')).to_have_count(50)
        page.get_by_role('button', name='显示更多未评分候选', exact=True).click()
        expect(page.locator('#unscored-list .paper-card')).to_have_count(100)
        assert len(download_search(page)['papers']) == 121
