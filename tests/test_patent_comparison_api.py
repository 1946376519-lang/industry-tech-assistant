"""Comparison API integration uses local CNIPA HTML and synthetic provider replies."""
import hashlib
import json
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
import pytest

from app.config import Settings
from app.main import create_app


def comparison_input(**changes):
    result = dict(query='电机散热', field='title', page=1, position=0,
        publication_number='CN119000001A', expected_source_hash='0' * 64, need_context='改善散热',
        conditions_confirmed=True, conditions=[dict(condition_id='c0001', text='已有散热片',
            category='existing', requirement='context')])
    result.update(changes)
    return result


@pytest.mark.parametrize('changes', [dict(need_context=' '), dict(conditions_confirmed=False),
    dict(conditions_confirmed=1), dict(expected_source_hash='bad'), dict(conditions=[]),
    dict(conditions=[dict(condition_id='c0001', text=' ', category='existing', requirement='context')]),
    dict(model_draft={'technical_points': []}), dict(bge_score=0.9), dict(source_snapshot={})])
def test_comparison_input_validation_precedes_external_calls(changes):
    def forbidden(request):
        raise AssertionError('Invalid input must not call providers')
    transport = httpx.MockTransport(forbidden)
    with TestClient(create_app(Settings(api_key='synthetic-key'), transport=transport, cnipa_transport=transport)) as client:
        response = client.post('/api/patents/comparison', json=comparison_input(**changes))
    assert response.status_code == 422
    assert response.json()['error']['code'] == 'invalid_input'
    assert '条件' in response.json()['error']['message']


def test_unconfigured_comparison_api_never_fetches_patent():
    def forbidden(request):
        raise AssertionError('Unconfigured comparison must not call providers')
    transport = httpx.MockTransport(forbidden)
    with TestClient(create_app(Settings(), transport=transport, cnipa_transport=transport)) as client:
        response = client.post('/api/patents/comparison', json=comparison_input())
    assert response.status_code == 503 and response.json()['error']['code'] == 'not_configured'


@pytest.mark.parametrize('source_changes', [False, True])
def test_api_comparison_rechecks_source_then_returns_exact_selected_quote(source_changes):
    fixtures = Path(__file__).parent / 'fixtures' / 'cnipa'
    detail = (fixtures / 'detail.html').read_text(encoding='utf-8')
    observed, model_requests = [], []
    def official(request):
        observed.append(request.url.path)
        assert request.url.host == 'chinaip.cnipa.gov.cn'
        # Enterprise context and conditions must never reach the public patent service.
        assert '改善散热' not in str(request.url) and '已有散热片' not in request.content.decode()
        name = {'/chinaip/index.html': 'entry.html', '/search!doOverviewSearch4Index.action': 'results.html',
                '/search!doDetailSearch.action': 'detail.html'}[request.url.path]
        return httpx.Response(200, text=detail if name == 'detail.html' else (fixtures / name).read_text(encoding='utf-8'))
    def model(request):
        observed.append('model')
        model_requests.append(json.loads(request.content))
        value = dict(comparisons=[dict(condition_id='c0001', status='consistent',
            explanation='原文包括散热片，工程效果尚须核对。', unit_ids=['u000001'], follow_up_question=None)])
        return httpx.Response(200, json=dict(choices=[dict(finish_reason='stop',
            message=dict(content=json.dumps(value, ensure_ascii=False)))]))
    app = create_app(Settings(api_key='synthetic-key'), transport=httpx.MockTransport(model),
                     cnipa_transport=httpx.MockTransport(official))
    with TestClient(app) as client:
        location = {key: value for key, value in comparison_input().items()
                    if key in {'query', 'field', 'page', 'position', 'publication_number'}}
        fulltext = client.post('/api/patents/fulltext', json=location)
        assert fulltext.status_code == 200
        data = fulltext.json()
        hash_payload = {key: data[key] for key in ('publication_number', 'title', 'status')}
        for section in ('claims', 'description'):
            hash_payload[section] = [{key: row[key] for key in ('id', 'number', 'text')} for row in data[section]]
        source_hash = hashlib.sha256(json.dumps(hash_payload, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
        observed.clear()
        if source_changes:
            detail = detail.replace('散热片', '冷却片')
            refreshed = client.post('/api/patents/fulltext', json=location)
            assert refreshed.status_code == 200
            observed.clear()
        response = client.post('/api/patents/comparison', json=comparison_input(expected_source_hash=source_hash))
    if source_changes:
        assert observed[:3] == ['/chinaip/index.html', '/search!doOverviewSearch4Index.action', '/search!doDetailSearch.action']
        assert response.status_code == 409
        assert response.json()['error']['code'] == 'comparison_source_changed'
        assert model_requests == [] and len(observed) == 3
    else:
        assert observed == ['model']
        assert response.status_code == 200, response.text
        result = response.json()
        assert len(model_requests) == 1 and observed[-1] == 'model'
        assert result['source_snapshot']['source_hash'] == source_hash
        assert result['comparisons'][0]['citations'] == [dict(unit_id='u000001', section='claims',
            paragraph_id='cl0001', quote='1.一种合成结构，包含散热片。\n')]
        assert result['usage'] is None and result['usage_status'] == 'unknown'
        sent = json.loads(model_requests[0]['messages'][1]['content'])
        assert sent['conditions'] == comparison_input()['conditions']
        assert sent['source_units'] == result['source_units']
