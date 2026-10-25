"""App-level recovery uses mock data/provider transports only."""
import json

import httpx
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.paper_models import PaperSearchInput
from app.paper_workflow import search_events
from test_paper_search import scoring


KEY = 'synthetic-openalex-secret'
NEED = {'query': 'motor cooling', 'ranking_query': 'motor cooling structure optimization'}
PAPER = {'id': 'https://openalex.org/W1', 'title': 'Motor cooling',
         'abstract': 'A public synthetic cooling abstract.', 'original_rank': 1}


def quota_response():
    return httpx.Response(429, headers={'Retry-After': '60', 'X-RateLimit-Remaining': '0',
        'X-RateLimit-Remaining-USD': '0', 'X-RateLimit-Reset': '60'}, json={
        'error': 'Rate limit exceeded', 'message': 'Insufficient budget. PRIVATE_BODY',
        'retryAfter': 60, 'costUsd': .001, 'dailyRemainingUsd': 0,
        'prepaidRemainingUsd': 0, 'creditsRequired': 10, 'creditsRemaining': 0,
        'onetimeCreditsRemaining': 0})


def make_app(upstream, local=None, *, key=KEY):
    calls = {'source': 0, 'local': 0, 'generative': 0}
    def source(request):
        calls['source'] += 1
        return upstream(request)
    def bge(request):
        calls['local'] += 1
        assert request.url.host == '127.0.0.1'
        return (local(request) if local else httpx.Response(200, json=scoring(
            [row['id'] for row in json.loads(request.content)['papers']])) )
    def forbidden(request):
        calls['generative'] += 1
        raise AssertionError('Generative provider must not be called')
    app = create_app(Settings(api_key='synthetic-model-key', openalex_api_key=key),
        transport=httpx.MockTransport(forbidden), openalex_transport=httpx.MockTransport(source),
        reranker_transport=httpx.MockTransport(bge))
    return app, calls


def test_source_status_is_local_unknown_until_a_request_and_does_not_expose_key():
    app, calls = make_app(lambda request: quota_response())
    with TestClient(app) as client:
        response = client.get('/api/paper-source-status')
        assert response.status_code == 200
        state = response.json()
        assert state['api_key_configured'] is True and state['state'] == 'unknown'
        assert state['retry_after_seconds'] is None
        assert KEY not in response.text
        assert calls == {'source': 0, 'local': 0, 'generative': 0}


def test_json_failure_remembers_quota_and_prevents_repeat_source_queries():
    app, calls = make_app(lambda request: quota_response(), key=None)
    with TestClient(app) as client:
        first = client.post('/api/papers/search', json=NEED)
        assert first.status_code == 429
        assert first.json()['error']['code'] == 'openalex_budget_exhausted'
        assert first.json()['error']['diagnostics']['rate_limit_kind'] == 'budget'
        assert first.json()['error']['diagnostics']['resets_at']
        second = client.post('/api/papers/search', json=NEED | {'query': 'another public topic'})
        assert second.status_code == 429
        assert second.json()['error']['code'] == 'openalex_budget_exhausted'
        snapshot = client.get('/api/paper-source-status').json()
        assert snapshot['state'] == 'budget_exhausted' and snapshot['api_key_configured'] is False
        assert 0 < snapshot['retry_after_seconds'] <= 60 and snapshot['resets_at']
        assert 'PRIVATE_BODY' not in first.text + second.text + json.dumps(snapshot)
        assert calls == {'source': 1, 'local': 0, 'generative': 0}


def test_stream_and_json_share_the_same_safe_cooldown():
    app, calls = make_app(lambda request: quota_response())
    with TestClient(app) as client:
        response = client.post('/api/papers/search', json=NEED, headers={'Accept': 'application/x-ndjson'})
        events = [json.loads(line) for line in response.text.splitlines()]
        assert events[-1]['type'] == 'error'
        assert events[-1]['error']['code'] == 'openalex_budget_exhausted'
        assert events[-1]['source_acquisition']['status'] == 'failed'
        assert client.post('/api/papers/search', json=NEED).status_code == 429
        assert calls['source'] == 1 and calls['local'] == calls['generative'] == 0


def test_a_successful_zero_result_updates_access_to_ready_without_claiming_recommendations():
    app, calls = make_app(lambda request: httpx.Response(200, json={'meta': {'count': 0}, 'results': []}))
    with TestClient(app) as client:
        record = client.post('/api/papers/search', json=NEED).json()
        assert record['papers'] == [] and record['source_acquisition']['status'] == 'no_results'
        state = client.get('/api/paper-source-status').json()
        assert state['state'] == 'ready' and state['retry_after_seconds'] is None
        assert calls == {'source': 1, 'local': 0, 'generative': 0}


def test_cooldown_from_another_app_does_not_block_an_independent_source_configuration():
    first, calls1 = make_app(lambda request: quota_response())
    second, calls2 = make_app(lambda request: httpx.Response(200, json={'meta': {'count': 0}, 'results': []}))
    with TestClient(first) as a, TestClient(second) as b:
        assert a.post('/api/papers/search', json=NEED).status_code == 429
        assert b.get('/api/paper-source-status').json()['state'] == 'unknown'
        assert b.post('/api/papers/search', json=NEED).status_code == 200
        assert calls1['source'] == calls2['source'] == 1


def test_existing_papers_can_rerank_during_source_quota_exhaustion_without_new_source_or_generation():
    app, calls = make_app(lambda request: quota_response())
    with TestClient(app) as client:
        assert client.post('/api/papers/search', json=NEED).status_code == 429
        response = client.post('/api/papers/rerank', json={'ranking_query': 'motor cooling', 'papers': [PAPER]})
        assert response.status_code == 200
        payload = response.json()
        assert payload['schema_version'] == 'paper-rerank-batch/1.0'
        assert payload['source_basis'] == 'reused_client_candidates'
        assert payload['scores'][0]['id'] == PAPER['id']
        assert payload['scores'][0]['display_group'] == 'recommended'
        assert client.get('/api/paper-source-status').json()['state'] == 'budget_exhausted'
        assert calls == {'source': 1, 'local': 1, 'generative': 0}


def test_invalid_rerank_batch_is_rejected_before_any_local_source_or_generative_call():
    app, calls = make_app(lambda request: quota_response())
    with TestClient(app) as client:
        response = client.post('/api/papers/rerank', json={'ranking_query': 'motor cooling', 'papers': [PAPER],
            'provider_api_key': KEY})
        assert response.status_code == 422 and KEY not in response.text
        assert calls == {'source': 0, 'local': 0, 'generative': 0}


def test_rerank_body_limit_is_enforced_before_parsing_and_does_not_block_health():
    app, calls = make_app(lambda request: quota_response())
    with TestClient(app) as client:
        response = client.post('/api/papers/rerank', content=b'x' * (4 * 1024 * 1024 + 1),
                               headers={'Content-Type': 'application/json'})
        assert response.status_code == 413
        assert client.get('/healthz').status_code == 200
        assert calls == {'source': 0, 'local': 0, 'generative': 0}


def test_workflow_accepts_injected_page_fetcher_without_sending_ranking_or_user_conditions():
    import asyncio
    calls = []
    async def fetch(query, page=1, byte_limit=None):
        calls.append((query, page, byte_limit))
        return {'meta': {'count': 0}, 'results': []}, 40
    async def collect():
        return [item async for item in search_events(PaperSearchInput(**NEED), Settings(), page_fetcher=fetch)]
    events = asyncio.run(collect())
    assert events[-1]['type'] == 'complete'
    assert len(calls) == 1 and calls[0][0:2] == ('motor cooling', 1)
    assert calls[0][2] > 0
