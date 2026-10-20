"""New patent matching boundaries remain independent of source retrieval."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.mark.parametrize('path,payload', [
    ('/api/patents/plan', {'text': ' '}),
    ('/api/patents/plan', {'text': '下压力 汽车', 'api_key': 'not-accepted'}),
    ('/api/patents/rerank', {'ranking_query': '汽车下压力', 'records': []}),
    ('/api/patents/rerank', {'ranking_query': '汽车下压力', 'records': [
        {'publication_number': 'https://example.com', 'title': '题名', 'abstract': '摘要'}]}),
])
def test_invalid_smart_inputs_are_rejected_before_external_calls(path, payload):
    async def forbidden(request):
        raise AssertionError('Input validation must run before any provider call')

    mock = httpx.MockTransport(forbidden)
    with TestClient(create_app(Settings(), transport=mock, cnipa_transport=mock, reranker_transport=mock)) as client:
        response = client.post(path, json=payload)
    assert response.status_code == 422
    assert response.json()['error']['code'] == 'invalid_input'


def test_patent_plan_without_key_does_not_attempt_source_search():
    async def forbidden(request):
        raise AssertionError('Planning must not retrieve candidates')

    with TestClient(create_app(Settings(), cnipa_transport=httpx.MockTransport(forbidden))) as client:
        response = client.post('/api/patents/plan', json={'text': '汽车下压力设计'})
    assert response.status_code == 503
    assert response.json()['error']['code'] == 'not_configured'


def test_patent_rerank_missing_abstract_needs_neither_generation_nor_source():
    async def forbidden(request):
        raise AssertionError('No scoring input, source or generation call should occur')

    mock = httpx.MockTransport(forbidden)
    with TestClient(create_app(Settings(), transport=mock, cnipa_transport=mock, reranker_transport=mock)) as client:
        response = client.post('/api/patents/rerank', json={'ranking_query': '汽车下压力', 'records': [
            {'publication_number': 'CN105835964A', 'title': '车辆的气动系统', 'abstract': None}]})
    assert response.status_code == 200
    data = response.json()
    assert data['ranking_query'] == '汽车下压力'
    assert data['records'][0]['score'] is None
    assert data['records'][0]['unscored_reason'] == 'missing_abstract'
