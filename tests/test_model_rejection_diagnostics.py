"""Offline rejection diagnostics disclose structure, never provider/user text."""
import asyncio
from copy import deepcopy
import importlib
import json

from fastapi.testclient import TestClient
import httpx
import pytest

from app.config import Settings
from app.main import create_app
from app.paper_models import RetrievalError
import test_patent_comparison as comparison
import test_patent_evidence as evidence


@pytest.mark.parametrize('field', ['selection_format', 'unit_id_1', 'unit_id_2', 'unit_id_3',
    'point_1', 'point_2', 'point_3', 'item_1', 'item_2',
    'question_1', 'question_2', 'question_3', 'question_4'])
def test_fixed_slot_paths_remain_readable_without_disclosing_unknown_model_fields(field):
    from app.model_rejections import ModelRejection
    known = ModelRejection('schema_validation', [(('technical_points', 0, field), 'missing')])
    assert known.diagnostics['issues'][0]['path'] == f'technical_points[0].{field}'
    unknown = ModelRejection('schema_validation', [(('private_provider_generated_text',), 'extra_forbidden')])
    assert unknown.diagnostics['issues'][0]['path'] == '<extra_field>'


def model_call(kind, response=None, payload=None):
    fixture = evidence if kind == 'evidence' else comparison
    module = importlib.import_module(f'app.patent_{kind}')
    source = fixture.source()
    source['source_hash'] = fixture.independent_hash(source)
    sent = []
    def provider(request):
        sent.append(request)
        envelope = evidence.model_response() if kind == 'evidence' else comparison.envelope()
        if payload is not None:
            envelope['choices'][0]['message']['content'] = json.dumps(payload, ensure_ascii=False)
        return response if response is not None else httpx.Response(200, json=envelope)
    args = [fixture.body(), source]
    if kind == 'comparison':
        args.append(importlib.import_module('app.evidence_units').build_source_units(source))
    with pytest.raises(RetrievalError) as error:
        asyncio.run(module.call_model(*args, Settings(api_key='synthetic-key'), httpx.MockTransport(provider)))
    assert len(sent) == 1
    assert (error.value.code, error.value.status_code) == (f'invalid_{kind}_response', 502)
    return error.value


@pytest.mark.parametrize('kind', ['evidence', 'comparison'])
@pytest.mark.parametrize(('response', 'category', 'rule'), [
    (httpx.Response(500, text='PRIVATE_PROVIDER_BODY'), 'provider_response', 'http_status'),
    (httpx.Response(200, text='PRIVATE_NOT_JSON'), 'invalid_json', 'invalid_envelope_json'),
    (httpx.Response(200, json={'choices': [None]}), 'provider_response', 'invalid_envelope'),
    (httpx.Response(200, json={'choices': [{'finish_reason': 'length', 'message': {'content': 'PRIVATE'}}]}),
     'incomplete_response', 'output_token_limit'),
    (httpx.Response(200, json={'choices': [{'finish_reason': 'stop', 'message': {'content': 'PRIVATE_BAD_JSON'}}]}),
     'invalid_json', 'invalid_model_json'),
    (httpx.Response(200, json={'choices': [{'finish_reason': 'stop', 'message': {'content': '{"PRIVATE":1,"PRIVATE":2}'}}]}),
     'invalid_json', 'duplicate_json_key'),
])
def test_bad_response_has_actionable_category_without_disclosing_raw_response(kind, response, category, rule):
    error = model_call(kind, response=response)
    assert error.diagnostics['schema_version'] == 'model-rejection/1.0'
    assert error.diagnostics['category'] == category
    assert error.diagnostics['issues'][0]['rule'] == rule
    assert 'PRIVATE' not in json.dumps(dict(message=error.message, diagnostics=error.diagnostics))
    if rule == 'output_token_limit':
        assert error.diagnostics['finish_reason'] == 'length' and '长度上限' in error.message


@pytest.mark.parametrize('kind', ['evidence', 'comparison'])
def test_schema_length_failure_reports_known_field_path_and_rule(kind):
    payload = evidence.selection() if kind == 'evidence' else comparison.selection()
    field, text, limit = ('technical_points', 'text', 501) if kind == 'evidence' else ('comparisons', 'explanation', 201)
    payload[field][0][text] = 'PRIVATE' * limit
    error = model_call(kind, payload=payload)
    assert error.diagnostics['category'] == 'schema_validation'
    assert error.diagnostics['issues'] == [dict(path=f'{field}[0].{text}', rule='string_too_long')]
    assert f'{field}[0].{text}' in error.message
    assert 'PRIVATE' not in json.dumps(dict(message=error.message, diagnostics=error.diagnostics))


@pytest.mark.parametrize('kind', ['evidence', 'comparison'])
def test_unknown_unit_has_safe_id_and_precise_selection_path(kind):
    payload = evidence.selection() if kind == 'evidence' else comparison.selection()
    field = 'technical_points' if kind == 'evidence' else 'comparisons'
    payload[field][0]['unit_ids'] = ['u999999']
    error = model_call(kind, payload=payload)
    assert error.diagnostics['category'] == 'unknown_source_unit'
    assert error.diagnostics['unknown_unit_ids'] == ['u999999']
    assert error.diagnostics['issues'] == [dict(path=f'{field}[0].unit_ids[0]', rule='unknown_source_unit')]
    assert 'u999999' in error.message


def test_condition_set_mismatch_explains_missing_and_unexpected_safe_ids():
    error = model_call('comparison', payload=comparison.selection(comparison.item('c9999')))
    assert error.diagnostics['category'] == 'condition_id_mismatch'
    assert error.diagnostics['missing_condition_ids'] == ['c0001']
    assert error.diagnostics['unexpected_condition_ids'] == ['c9999']
    assert error.diagnostics['issues'] == [dict(path='comparisons', rule='condition_id_mismatch')]
    assert 'c0001' in error.message and 'c9999' in error.message


@pytest.mark.parametrize(('kind', 'changes', 'path', 'rule'), [
    ('evidence', dict(unit_ids=['u000001', 'u000001']), 'technical_points[0].unit_ids', 'duplicate_unit_ids'),
    ('evidence', dict(text='  '), 'technical_points[0].text', 'blank_text'),
    ('comparison', dict(unit_ids=['u000001', 'u000001']), 'comparisons[0]', 'duplicate_unit_ids'),
    ('comparison', dict(unit_ids=[]), 'comparisons[0]', 'support_required'),
    ('comparison', dict(status='insufficient', unit_ids=[]), 'comparisons[0]', 'follow_up_required'),
])
def test_custom_contract_checks_report_stable_rules_instead_of_exception_text(kind, changes, path, rule):
    payload = evidence.selection() if kind == 'evidence' else comparison.selection()
    payload['technical_points' if kind == 'evidence' else 'comparisons'][0].update(changes)
    error = model_call(kind, payload=payload)
    assert error.diagnostics['category'] == 'schema_validation'
    assert error.diagnostics['issues'] == [dict(path=path, rule=rule)]


def test_aggregate_text_limit_explains_the_whole_comparison_contract():
    payload = comparison.selection(*[comparison.item(f'c{i:04d}', status='insufficient',
        explanation='字' * 101, unit_ids=[], follow_up_question='问' * 50) for i in range(1, 9)])
    error = model_call('comparison', payload=payload)
    assert error.diagnostics['issues'] == [dict(path='$', rule='total_text_too_long')]


@pytest.mark.parametrize(('kind', 'payload', 'path', 'rule'), [
    ('evidence', {}, 'technical_points', 'missing'),
    ('comparison', dict(comparisons='PRIVATE'), 'comparisons', 'list_type'),
    ('comparison', comparison.selection(comparison.item(status='PRIVATE')), 'comparisons[0].status', 'literal_error'),
])
def test_schema_missing_wrong_type_and_enum_stay_safe(kind, payload, path, rule):
    error = model_call(kind, payload=payload)
    assert error.diagnostics['category'] == 'schema_validation'
    assert dict(path=path, rule=rule) in error.diagnostics['issues']
    assert 'PRIVATE' not in json.dumps(dict(message=error.message, diagnostics=error.diagnostics))


@pytest.mark.parametrize('kind', ['evidence', 'comparison'])
def test_arbitrary_extra_keys_and_values_are_redacted_and_diagnostics_are_bounded(kind):
    payload = evidence.selection() if kind == 'evidence' else comparison.selection()
    payload.update({f'PRIVATE_{i}': f'PRIVATE_VALUE_{i}' for i in range(30)})
    error = model_call(kind, payload=payload)
    assert error.diagnostics['category'] == 'schema_validation'
    assert 1 <= len(error.diagnostics['issues']) <= 8
    assert all(issue == dict(path='<extra_field>', rule='extra_forbidden') for issue in error.diagnostics['issues'])
    assert error.diagnostics['omitted_issue_count'] == 22
    assert 'PRIVATE' not in json.dumps(dict(message=error.message, diagnostics=error.diagnostics))


@pytest.mark.parametrize('kind', ['evidence', 'comparison'])
def test_unknown_finish_reason_and_invalid_ids_never_echo_model_text(kind):
    error = model_call(kind, response=httpx.Response(200, json={'choices': [dict(
        finish_reason='PRIVATE_REASON', message=dict(content='PRIVATE_CONTENT'))]}))
    assert error.diagnostics['finish_reason'] == 'unknown'
    assert 'PRIVATE' not in json.dumps(dict(message=error.message, diagnostics=error.diagnostics))
    payload = evidence.selection() if kind == 'evidence' else comparison.selection()
    payload['technical_points' if kind == 'evidence' else 'comparisons'][0]['unit_ids'] = ['PRIVATE_ID']
    error = model_call(kind, payload=payload)
    assert 'PRIVATE' not in json.dumps(dict(message=error.message, diagnostics=error.diagnostics))
    assert error.diagnostics.get('unknown_unit_ids', []) == []


@pytest.mark.parametrize('kind', ['evidence', 'comparison'])
def test_overdeep_model_json_rejects_safely(kind):
    response = httpx.Response(200, json={'choices': [dict(finish_reason='stop',
        message=dict(content='[' * 10000 + '0' + ']' * 10000))]})
    assert model_call(kind, response=response).diagnostics['category'] == 'invalid_json'


@pytest.mark.parametrize('kind', ['evidence', 'comparison'])
def test_api_preserves_error_code_and_returns_only_sanitized_structural_diagnostics(monkeypatch, kind):
    fixture = evidence if kind == 'evidence' else comparison
    module = importlib.import_module(f'app.patent_{kind}')
    async def source(*args, **kwargs):
        return deepcopy(fixture.source())
    monkeypatch.setattr(module, 'fetch_patent_fulltext', source)
    monkeypatch.setattr(importlib.import_module('app.patent_source_cache'), 'fetch_patent_fulltext', source)
    payload = fixture.selection()
    payload['PRIVATE_FIELD'] = {'private': 'PRIVATE_BODY'}
    response = evidence.model_response(payload) if kind == 'evidence' else comparison.envelope(payload)
    sent = []
    def provider(request):
        sent.append(request)
        return httpx.Response(200, json=response, headers={'X-Private': 'PRIVATE_HEADER'})
    with TestClient(create_app(Settings(api_key='PRIVATE_KEY'), transport=httpx.MockTransport(provider))) as client:
        result = client.post(f'/api/patents/{kind}', json=fixture.body().model_dump())
    assert result.status_code == 502 and len(sent) == 1
    error = result.json()['error']
    assert error['code'] == f'invalid_{kind}_response'
    assert error['diagnostics']['category'] == 'schema_validation'
    assert error['diagnostics']['issues'] == [dict(path='<extra_field>', rule='extra_forbidden')]
    assert 'PRIVATE' not in result.text
