import hashlib
import json
from pathlib import Path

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


@pytest.mark.parametrize('source_changes', [False, True])
def test_api_evidence_binds_source_units_to_fresh_snapshot_before_model_request(source_changes):
    fixtures = Path(__file__).parent / 'fixtures' / 'cnipa'
    detail = (fixtures / 'detail.html').read_text(encoding='utf-8')
    requests = []

    def official(request):
        name = {'/chinaip/index.html': 'entry.html', '/search!doOverviewSearch4Index.action': 'results.html',
                '/search!doDetailSearch.action': 'detail.html'}[request.url.path]
        text = detail if name == 'detail.html' else (fixtures / name).read_text(encoding='utf-8')
        return httpx.Response(200, text=text)

    def model(request):
        requests.append(json.loads(request.content))
        selected = dict(technical_points=[dict(text='包含散热构件', unit_ids=['u000001'])],
            conditions=[], limitations=[], inferences=[],
            relevance=dict(level='unclear', text='仍需核对工况', unit_ids=[]), open_questions=[])
        return httpx.Response(200, json=dict(choices=[dict(finish_reason='stop',
            message=dict(content=json.dumps(selected, ensure_ascii=False)))]))

    app = create_app(Settings(api_key='synthetic-key'), transport=httpx.MockTransport(model),
                     cnipa_transport=httpx.MockTransport(official))
    with TestClient(app) as client:
        source_body = {key: value for key, value in evidence_input().items()
                       if key in {'query', 'field', 'page', 'position', 'publication_number'}}
        source_body['query'] = '电机散热'
        response = client.post('/api/patents/fulltext', json=source_body)
        assert response.status_code == 200
        snapshot = response.json()
        hash_payload = {key: snapshot[key] for key in ('publication_number', 'title', 'status')}
        for section in ('claims', 'description'):
            hash_payload[section] = [{key: row[key] for key in ('id', 'number', 'text')}
                                     for row in snapshot[section]]
        source_hash = hashlib.sha256(json.dumps(hash_payload, ensure_ascii=False,
                                                separators=(',', ':')).encode()).hexdigest()
        if source_changes:
            detail = detail.replace('散热片', '冷却片')
            # An explicit official refresh replaces the app-held verified snapshot.
            refreshed = client.post('/api/patents/fulltext', json=source_body)
            assert refreshed.status_code == 200
        response = client.post('/api/patents/evidence',
                               json=evidence_input(query='电机散热', expected_source_hash=source_hash))
    if source_changes:
        assert response.status_code == 409
        assert response.json()['error']['code'] == 'evidence_source_changed'
        assert requests == []
        return
    assert response.status_code == 200
    result = response.json()
    assert len(requests) == 1
    user_payload = json.loads(requests[0]['messages'][1]['content'])
    assert user_payload['source_snapshot']['source_hash'] == source_hash
    assert user_payload['source_units'] == result['source_units']
    assert result['source_snapshot']['source_hash'] == source_hash
    assert result['publication_number'] == snapshot['publication_number']
    assert result['source_snapshot']['claims'] == snapshot['claims']
    assert result['source_snapshot']['description'] == snapshot['description']
    assert result['model_draft']['technical_points'][0]['citations'] == [dict(
        unit_id='u000001', section='claims', paragraph_id='cl0001', quote='1.一种合成结构，包含散热片。\n')]
