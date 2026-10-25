"""Offline provider reliability checks; no real HTTP/provider/model calls."""
import asyncio
from datetime import datetime
import json
from types import SimpleNamespace

import httpx
import pytest

from app.openalex import fetch_work_page
from app.paper_models import PaperSearchInput, RetrievalError
from app.paper_workflow import search_events
from test_paper_search import scoring, work


KEY = 'test-only-openalex-SECRET'


def run(coro):
    return asyncio.run(coro)


def test_backend_key_uses_authorization_header_and_never_enters_url_or_payload():
    requests = []

    def upstream(request):
        requests.append(request)
        return httpx.Response(200, json={'meta': {'count': 0}, 'results': []})

    payload, size = run(fetch_work_page('public fan noise', transport=httpx.MockTransport(upstream), api_key=KEY))
    assert payload == {'meta': {'count': 0}, 'results': []} and size > 0
    assert requests[0].headers['authorization'] == 'Bearer ' + KEY
    assert KEY not in str(requests[0].url) and KEY not in json.dumps(payload)
    assert requests[0].url.params['search'] == 'public fan noise'
    assert len(requests) == 1


@pytest.mark.parametrize('status,code', [(401, 'openalex_authentication'), (403, 'openalex_authentication'),
                                        (429, 'openalex_rate_limited'), (503, 'openalex_unavailable')])
def test_provider_failure_is_sanitized_and_never_retried(status, code):
    requests = []

    def upstream(request):
        requests.append(request)
        return httpx.Response(status, text=KEY + ' private upstream body')

    with pytest.raises(RetrievalError) as exc:
        run(fetch_work_page('public example', transport=httpx.MockTransport(upstream), api_key=KEY))
    assert exc.value.code == code
    assert KEY not in str(exc.value) and 'private upstream body' not in str(exc.value)
    assert len(requests) == 1


def test_timeout_exception_cannot_echo_key_or_internal_request_details():
    requests = []

    def upstream(request):
        requests.append(request)
        raise httpx.ReadTimeout(KEY + ' ' + str(request.url), request=request)

    with pytest.raises(RetrievalError) as exc:
        run(fetch_work_page('public example', transport=httpx.MockTransport(upstream), api_key=KEY))
    assert exc.value.code == 'openalex_timeout' and exc.value.status_code == 504
    assert KEY not in str(exc.value) and 'public example' not in str(exc.value)
    assert len(requests) == 1


def test_zero_results_has_successful_source_acquisition_and_no_reranker_call():
    requests = []

    def upstream(request):
        requests.append(request)
        return httpx.Response(200, json={'meta': {'count': 0}, 'results': []})

    async def collect():
        return [event async for event in search_events(
            PaperSearchInput(query='public fan', ranking_query='no private conditions sent'),
            SimpleNamespace(openalex_api_key=KEY), httpx.MockTransport(upstream))]

    events = run(collect())
    record = events[-1]['record']
    source = record['source_acquisition']
    assert source['status'] == 'no_results' and source['cache_status'] == 'not_used'
    assert source['pages'] == [{'page': 1, 'acquired_at': source['pages'][0]['acquired_at']}]
    datetime.fromisoformat(source['pages'][0]['acquired_at'])
    assert record['papers'] == [] and record['coverage']['status'] == 'complete'
    assert requests[0].headers['authorization'] == 'Bearer ' + KEY
    assert KEY not in json.dumps(events) and len(requests) == 1


def test_failed_first_page_never_claims_successful_acquisition_or_no_results():
    async def collect():
        return [event async for event in search_events(
            PaperSearchInput(query='public fan', ranking_query='match noise'),
            SimpleNamespace(openalex_api_key=KEY),
            httpx.MockTransport(lambda request: httpx.Response(429, text=KEY)))]

    events = run(collect())
    assert events[-1]['type'] == 'error'
    assert events[-1]['error']['code'] == 'openalex_rate_limited'
    assert events[-1]['source_acquisition'] == {
        'status': 'failed', 'cache_status': 'not_used', 'pages': []}
    assert KEY not in json.dumps(events)


def test_page_checkpoint_preserves_actual_acquisition_time_before_completion(monkeypatch):
    times = iter(['2026-10-25T01:00:00+00:00', '2026-10-25T01:00:04+00:00'])
    monkeypatch.setattr('app.paper_workflow.now', lambda: next(times))

    async def collect_page():
        events = search_events(
            PaperSearchInput(query='public fan', ranking_query='match noise'), SimpleNamespace(),
            httpx.MockTransport(lambda request: httpx.Response(200, json={
                'meta': {'count': 101}, 'results': [work(i) for i in range(1, 101)]})))
        try:
            start = await anext(events)
            page = await anext(events)
            return start, page
        finally:
            await events.aclose()

    start, page = run(collect_page())
    assert len(page['papers']) == 100 and page['coverage']['pages_fetched'] == 1
    assert page.get('source_acquisition') == {
        'status': 'fetching', 'cache_status': 'not_used',
        'pages': [{'page': 1, 'acquired_at': '2026-10-25T01:00:04+00:00'}]}
    assert start['record']['source_acquisition']['pages'] == []


def test_scoring_checkpoint_precedes_later_rate_limit_and_preserves_acquisition(monkeypatch):
    times = iter(['2026-10-25T01:00:00+00:00', '2026-10-25T01:00:04+00:00',
                  '2026-10-25T01:00:09+00:00'])
    monkeypatch.setattr('app.paper_workflow.now', lambda: next(times))

    async def no_delay(_):
        pass

    monkeypatch.setattr('app.paper_workflow.asyncio.sleep', no_delay)

    def upstream(request):
        if request.url.params['page'] == '1':
            return httpx.Response(200, json={'meta': {'count': 101},
                                           'results': [work(i) for i in range(1, 101)]})
        return httpx.Response(429, text=KEY)

    def reranker(request):
        if request.url.path == '/healthz':
            return httpx.Response(200, json=scoring([]) | {'status': 'ready'})
        ids = [p['id'] for p in json.loads(request.content)['papers']]
        return httpx.Response(200, json=scoring(ids))

    async def collect():
        return [event async for event in search_events(
            PaperSearchInput(query='public fan', ranking_query='match noise'),
            SimpleNamespace(reranker_base_url='http://127.0.0.1:8765'),
            httpx.MockTransport(upstream), httpx.MockTransport(reranker))]

    events = run(collect())
    scores = [event for event in events if event['type'] == 'scores']
    assert len(scores) == 4
    assert scores[0].get('source_acquisition') == {
        'status': 'fetching', 'cache_status': 'not_used',
        'pages': [{'page': 1, 'acquired_at': '2026-10-25T01:00:04+00:00'}]}
    assert events[1].get('source_acquisition', {}).get('status') == 'fetching'
    assert all(event['source_acquisition'] == scores[0]['source_acquisition'] for event in scores)
    assert events[-1]['record']['source_acquisition'] == {
        'status': 'partial', 'cache_status': 'not_used',
        'pages': [{'page': 1, 'acquired_at': '2026-10-25T01:00:04+00:00'}]}
    assert events[-1]['record']['coverage']['scored_count'] == 100
    assert events[-1]['record']['coverage']['stop_reason'] == 'openalex_rate_limited'
    assert KEY not in json.dumps(events)


def test_exhausted_page_checkpoint_reports_no_results_before_completion():
    async def collect():
        return [event async for event in search_events(
            PaperSearchInput(query='public fan', ranking_query='match noise'), SimpleNamespace(),
            httpx.MockTransport(lambda request: httpx.Response(200, json={
                'meta': {'count': 0}, 'results': []})))]

    events = run(collect())
    assert events[1].get('source_acquisition') == events[-1]['record']['source_acquisition']
    assert events[1].get('source_acquisition', {}).get('status') == 'no_results'
