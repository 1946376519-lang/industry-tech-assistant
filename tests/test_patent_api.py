"""Public patent API boundaries: validate before any external request."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_patent_search_rejects_blank_query_before_network():
    with TestClient(create_app(Settings())) as client:
        response = client.post('/api/patents/search', json={'query': '  ', 'field': 'title', 'page': 1})
    assert response.status_code == 422
    assert response.json()['error']['code'] == 'invalid_input'


@pytest.mark.parametrize('payload', [
    {'query': '散热', 'field': 'description', 'page': 1},
    {'query': '散热', 'field': 'title', 'page': 0},
    {'query': '散热', 'field': 'title', 'page': 501},
    {'query': '名称=散热', 'field': 'title', 'page': 1},
    {'query': '散热', 'field': 'title', 'page': 1, 'source_url': 'https://example.com'},
])
def test_patent_search_rejects_unsupported_fields_and_query_syntax(payload):
    with TestClient(create_app(Settings())) as client:
        response = client.post('/api/patents/search', json=payload)
    assert response.status_code == 422
    assert response.json()['error']['code'] == 'invalid_input'


def test_patent_fulltext_requires_a_valid_selected_position():
    with TestClient(create_app(Settings())) as client:
        response = client.post('/api/patents/fulltext', json={
            'query': '散热', 'field': 'title', 'page': 1,
            'position': 10, 'publication_number': 'CN122890784A',
        })
    assert response.status_code == 422
    assert response.json()['error']['code'] == 'invalid_input'


def test_patent_upstream_errors_are_safe_and_do_not_use_generation_transport():
    async def forbidden_generation(request):
        raise AssertionError('Patent retrieval must not call the generation provider')

    async def upstream(request):
        assert request.url.host == 'chinaip.cnipa.gov.cn'
        return httpx.Response(403, text='<html>PRIVATE_UPSTREAM_MARKER</html>')

    app = create_app(Settings(), transport=httpx.MockTransport(forbidden_generation),
                     cnipa_transport=httpx.MockTransport(upstream))
    with TestClient(app) as client:
        response = client.post('/api/patents/search', json={'query': '散热', 'field': 'title', 'page': 1})
    assert response.status_code in (502, 503)
    assert response.json()['error']['code']
    assert 'PRIVATE_UPSTREAM_MARKER' not in response.text


def test_empty_upstream_success_is_not_reported_as_zero_patents():
    async def upstream(request):
        return httpx.Response(200, text='')

    with TestClient(create_app(Settings(), cnipa_transport=httpx.MockTransport(upstream))) as client:
        response = client.post('/api/patents/search', json={'query': '散热', 'field': 'title', 'page': 1})
    assert response.status_code == 502
    assert 'records' not in response.json()
    assert response.json()['error']['code']
