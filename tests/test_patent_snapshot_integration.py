"""Official reads are shared across a new patent workflow; provider boundaries are mocked."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.patent_evidence import patent_source_hash
from test_cnipa import PublicSession, full_body


def model_boundary(requests):
    def provider(request):
        body = json.loads(request.content)
        requests.append(body)
        user = json.loads(body['messages'][1]['content'])
        if 'conditions' in user:
            result = {'comparisons': [dict(condition_id=c['condition_id'], status='consistent',
                explanation='给定原文包含散热构件。', unit_ids=['u000001'], follow_up_question=None)
                for c in user['conditions']]}
        else:
            result = dict(technical_points=[dict(text='原文给出散热构件。', unit_ids=['u000001'])],
                conditions=[], limitations=[], inferences=[],
                relevance=dict(level='indirect', text='与散热主题有关。', unit_ids=['u000001']),
                open_questions=[])
        return httpx.Response(200, json={'model': 'synthetic-flash-revision',
            'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(result, ensure_ascii=False)}}],
            'usage': {'prompt_tokens': 100, 'completion_tokens': 50, 'total_tokens': 150}})
    return httpx.MockTransport(provider)


def configured_app(session, requests):
    return create_app(Settings(api_key='synthetic-key'),
        transport=model_boundary(requests), cnipa_transport=httpx.MockTransport(session))


def evidence_input(source, **changes):
    body = {key: source[key] for key in ('query', 'field', 'page', 'position', 'publication_number')}
    body.update(expected_source_hash=patent_source_hash(source), ranking_query='电机散热',
        need_snapshot='现有电机散热改造')
    body.update(changes)
    return body


def comparison_input(source):
    body = evidence_input(source)
    body.pop('ranking_query'); body.pop('need_snapshot')
    return body | dict(need_context='现有电机散热改造', conditions_confirmed=True,
        conditions=[dict(condition_id='c0001', text='采用散热构件', category='goal', requirement='preference')])


def read_source(client):
    response = client.post('/api/patents/fulltext', json=full_body().model_dump())
    assert response.status_code == 200
    return response.json()


def test_fulltext_evidence_and_conditions_share_one_official_read_without_changing_quotes_or_time():
    session, models = PublicSession(), []
    with TestClient(configured_app(session, models)) as client:
        source = read_source(client)
        assert len(session.requests) == 3
        evidence = client.post('/api/patents/evidence', json=evidence_input(source))
        assert evidence.status_code == 200, evidence.text
        comparison = client.post('/api/patents/comparison', json=comparison_input(source))
        assert comparison.status_code == 200, comparison.text
        assert len(session.requests) == 3
        assert len(models) == 2
        assert evidence.json()['schema_version'] == 'patent-evidence-card/1.1'
        for result in (evidence.json(), comparison.json()):
            assert result['source_snapshot']['retrieved_at'] == source['retrieved_at']
            assert result['source_snapshot']['source_hash'] == patent_source_hash(source)
        expected = evidence.json()['model_draft']['technical_points'][0]['citations'][0]['quote']
        assert expected == comparison.json()['comparisons'][0]['citations'][0]['quote']


def test_same_publication_in_another_query_field_requires_its_own_official_lookup():
    session, models = PublicSession(), []
    with TestClient(configured_app(session, models)) as client:
        source = read_source(client)
        response = client.post('/api/patents/evidence', json=evidence_input(source, field='abstract'))
        assert response.status_code == 200
        assert len(session.requests) == 6 and len(models) == 1
        assert response.json()['source_snapshot']['field'] == 'abstract'


@pytest.mark.parametrize('path', ['/api/patents/evidence', '/api/patents/comparison'])
def test_wrong_hash_remains_a_pre_model_rejection_even_when_an_official_snapshot_exists(path):
    session, models = PublicSession(), []
    with TestClient(configured_app(session, models)) as client:
        source = read_source(client)
        body = evidence_input(source) if path.endswith('evidence') else comparison_input(source)
        body['expected_source_hash'] = 'f' * 64
        response = client.post(path, json=body)
        assert response.status_code == 409
        assert response.json()['error']['code'] in ('evidence_source_changed', 'comparison_source_changed')
        assert models == []


def test_explicit_official_refresh_replaces_the_previous_hash_and_rejects_an_old_page():
    session, models = PublicSession(), []
    with TestClient(configured_app(session, models)) as client:
        old = read_source(client)
        session.detail = session.detail.replace('散热片', '新增散热片')
        new = read_source(client)
        assert patent_source_hash(old) != patent_source_hash(new)
        response = client.post('/api/patents/evidence', json=evidence_input(old))
        assert response.status_code == 409 and models == []
        good = client.post('/api/patents/evidence', json=evidence_input(new))
        assert good.status_code == 200 and len(models) == 1


def test_failed_explicit_refresh_does_not_serve_the_previous_snapshot_to_a_later_generation():
    session, models = PublicSession(), []
    blocked = [False]
    def official(request):
        if blocked[0]:
            raise httpx.ReadTimeout('synthetic public source timeout')
        return session(request)
    with TestClient(configured_app(official, models)) as client:
        source = read_source(client)
        blocked[0] = True
        refresh = client.post('/api/patents/fulltext', json=full_body().model_dump())
        assert refresh.status_code == 504
        response = client.post('/api/patents/evidence', json=evidence_input(source))
        assert response.status_code == 504 and models == []


def test_official_snapshots_do_not_cross_application_instances():
    session, models = PublicSession(), []
    with TestClient(configured_app(session, models)) as first:
        source = read_source(first)
        assert len(session.requests) == 3
    with TestClient(configured_app(session, models)) as second:
        response = second.post('/api/patents/evidence', json=evidence_input(source))
        assert response.status_code == 200
        assert len(session.requests) == 6 and len(models) == 1


def test_client_cannot_populate_official_cache_and_diagnostics_do_not_expose_query_or_credentials():
    session, models = PublicSession(), []
    with TestClient(configured_app(session, models)) as client:
        source = read_source(client)
        response = client.post('/api/patents/evidence', json=evidence_input(source) | {'claims': source['claims']})
        assert response.status_code == 422 and models == [] and len(session.requests) == 3
        status = client.get('/api/patent-source-status')
        assert status.status_code == 200
        rendered = json.dumps(status.json(), ensure_ascii=False)
        assert '电机散热' not in rendered and 'synthetic-key' not in rendered
        assert 'claims' not in rendered and 'Authorization' not in rendered
