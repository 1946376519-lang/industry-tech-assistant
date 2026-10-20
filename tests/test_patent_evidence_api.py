import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def evidence_input(**changes):
    body={'query':'散热','field':'title','page':1,'position':0,
          'publication_number':'CN119000001A','ranking_query':'改善电机散热',
          'need_snapshot':'电机散热','expected_source_hash':'0'*64}
    body.update(changes)
    return body


@pytest.mark.parametrize('changes',[
    {'ranking_query':' '},
    {'expected_source_hash':'not-a-hash'},
    {'publication_number':'https://example.com'},
    {'api_key':'not-accepted'},
])
def test_evidence_input_validation_precedes_any_external_call(changes):
    async def forbidden(request):
        raise AssertionError('Invalid input must not call any provider')

    transport=httpx.MockTransport(forbidden)
    with TestClient(create_app(Settings(),transport=transport,cnipa_transport=transport)) as client:
        response=client.post('/api/patents/evidence',json=evidence_input(**changes))
    assert response.status_code==422
    assert response.json()['error']['code']=='invalid_input'


def test_evidence_without_model_configuration_does_not_fetch_source():
    async def forbidden(request):
        raise AssertionError('Unconfigured generation must not fetch a patent')

    with TestClient(create_app(Settings(),cnipa_transport=httpx.MockTransport(forbidden))) as client:
        response=client.post('/api/patents/evidence',json=evidence_input())
    assert response.status_code==503
    assert response.json()['error']['code']=='not_configured'
