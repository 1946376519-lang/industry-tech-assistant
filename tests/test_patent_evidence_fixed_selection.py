"""Fixed reference slots are validated before conversion; all providers are offline mocks."""
import asyncio
from copy import deepcopy
import json

import httpx
import pytest

from app.config import Settings
from app.paper_models import RetrievalError
import app.patent_evidence as evidence
from test_patent_evidence import body, independent_hash, model_response, run, selection, source


FORMAT = 'fixed-unit-selection/1.0'
FORMAT_V2 = 'fixed-unit-selection/2.0'


def fixed_selection():
    value = selection()
    for name in ('technical_points', 'conditions', 'limitations', 'inferences'):
        for finding in value[name]:
            ids = finding.pop('unit_ids')
            finding.update({f'unit_id_{index + 1}': ids[index] if index < len(ids) else None
                            for index in range(3)})
    ids = value['relevance'].pop('unit_ids')
    value['relevance'].update({f'unit_id_{index + 1}': ids[index] if index < len(ids) else None
                               for index in range(3)})
    return dict(selection_format=FORMAT, **value)


@pytest.mark.parametrize('ids', [['u000001'], ['u000001', 'u000002'],
                                 ['u000001', 'u000002', 'u000003']])
def test_fixed_slots_copy_one_to_three_exact_units_and_keep_public_11(monkeypatch, ids):
    value = fixed_selection()
    value['technical_points'][0].update({f'unit_id_{index + 1}': ids[index] if index < len(ids) else None
                                         for index in range(3)})
    response, calls = run(monkeypatch, payload=value)
    legacy = selection()
    legacy['technical_points'][0]['unit_ids'] = ids
    expected, count = evidence.selected_draft(legacy, source())
    assert response['schema_version'] == 'patent-evidence-card/1.1'
    assert response['citation_method'] == 'source-unit-selection/1.0'
    assert response['model_draft'] == expected
    assert response['citation_check']['citation_count'] == count
    assert 'selection_format' not in response
    assert [kind for kind, _ in calls] == ['source', 'model']
    request = calls[1][1]
    assert len(request['messages']) == 2
    assert request['response_format'] == {'type': 'json_object'}
    assert request['thinking'] == {'type': 'disabled'} and request['max_tokens'] == 4096
    assert FORMAT_V2 in request['messages'][0]['content']
    assert '一个主张' in request['messages'][0]['content']


def test_fixed_unclear_relevance_allows_three_explicit_nulls(monkeypatch):
    value = fixed_selection()
    value['relevance'].update(level='unclear', unit_id_1=None, unit_id_2=None, unit_id_3=None)
    response, _ = run(monkeypatch, payload=value)
    assert response['model_draft']['relevance']['citations'] == []
    assert response['citation_check']['citation_count'] == 1


@pytest.mark.parametrize('mutate', [
    lambda value: value['technical_points'][0].update(unit_id_4='u000004'),
    lambda value: value['technical_points'][0].update(unit_ids=['u000001']),
    lambda value: value['technical_points'][0].update(unit_id_2='u000001'),
    lambda value: value['technical_points'][0].update(unit_id_3='u000001'),
    lambda value: value['technical_points'][0].update(unit_id_1=None),
    lambda value: value['technical_points'][0].update(unit_id_1='u999999'),
    lambda value: value['technical_points'][0].update(unit_id_3='u999999'),
    lambda value: value['technical_points'][0].update(unit_id_1='cl0001'),
    lambda value: value['technical_points'][0].update(unit_id_2=''),
    lambda value: value['technical_points'][0].pop('unit_id_2'),
    lambda value: value['technical_points'][0].pop('unit_id_3'),
    lambda value: value['relevance'].update(unit_id_1=None, unit_id_2=None, unit_id_3=None),
    lambda value: value.update(selection_format='fixed-unit-selection/unknown'),
    lambda value: value.update(technical_points=value['technical_points'] * 4),
    lambda value: value.update(conditions=value['technical_points'] * 3),
    lambda value: value.update(open_questions=['问题'] * 5),
])
def test_invalid_fixed_slots_reject_whole_response_without_retry_or_legacy_fallback(monkeypatch, mutate):
    value = fixed_selection()
    mutate(value)
    calls = []
    def provider(request):
        calls.append(request)
        return httpx.Response(200, json=model_response(value))
    with pytest.raises(RetrievalError) as error:
        asyncio.run(evidence.call_model(body(), source(), Settings(api_key='synthetic-key'),
                                       httpx.MockTransport(provider)))
    assert error.value.code == 'invalid_evidence_response'
    assert len(calls) == 1


def test_declaring_fixed_format_on_otherwise_valid_legacy_payload_cannot_fall_back(monkeypatch):
    value = dict(selection_format=FORMAT, **selection())
    with pytest.raises(RetrievalError) as error:
        run(monkeypatch, payload=value)
    assert error.value.code == 'invalid_evidence_response'


def test_fixed_text_budget_rejects_whole_output_and_legacy_bounds_remain_compatible(monkeypatch):
    value = fixed_selection()
    value['technical_points'] = [dict(value['technical_points'][0], text='文' * 500) for _ in range(3)]
    value['relevance']['text'] = '文' * 301
    with pytest.raises(RetrievalError) as error:
        run(monkeypatch, payload=value)
    assert error.value.code == 'invalid_evidence_response'
    legacy = selection()
    legacy['technical_points'] *= 5
    for name in ('conditions', 'limitations', 'inferences'):
        legacy[name] = deepcopy(legacy['technical_points'])
    legacy['open_questions'] *= 6
    accepted, _ = run(monkeypatch, payload=legacy)
    assert len(accepted['model_draft']['technical_points']) == 5
    assert len(accepted['model_draft']['conditions']) == 5
    assert len(accepted['model_draft']['open_questions']) == 6


@pytest.mark.parametrize('content', ['{"selection_format":',
                                     '{"selection_format":"fixed-unit-selection/1.0","selection_format":null}'])
def test_broken_or_duplicate_key_json_never_reaches_fixed_selection(monkeypatch, content):
    envelope = model_response()
    envelope['choices'][0]['message']['content'] = content
    with pytest.raises(RetrievalError) as error:
        run(monkeypatch, response=httpx.Response(200, json=envelope))
    assert error.value.diagnostics['category'] == 'invalid_json'


def test_fixed_selection_with_nonstop_finish_is_not_repaired_or_retried(monkeypatch):
    envelope = model_response(fixed_selection())
    envelope['choices'][0]['finish_reason'] = 'length'
    with pytest.raises(RetrievalError) as error:
        run(monkeypatch, response=httpx.Response(200, json=envelope))
    assert error.value.diagnostics['category'] == 'incomplete_response'


def generate_with_resolver(monkeypatch, resolved):
    events = []
    async def no_direct_source(*args, **kwargs):
        pytest.fail('Injected resolver must replace direct official fetch, not run both')
    async def resolver(route, *, expected_hash):
        events.append(('source', route.model_dump(), expected_hash))
        return deepcopy(resolved)
    def provider(request):
        events.append(('model', json.loads(request.content)))
        return httpx.Response(200, json=model_response(fixed_selection()))
    monkeypatch.setattr(evidence, 'fetch_patent_fulltext', no_direct_source)
    return asyncio.run(evidence.generate_patent_evidence(body(), Settings(api_key='synthetic-key'),
        transport=httpx.MockTransport(provider), source_resolver=resolver)), events


def test_injected_source_resolver_receives_only_route_and_expected_hash(monkeypatch):
    resolved = source()
    resolved['raw_client_extra'] = 'must not leave source checker'
    response, events = generate_with_resolver(monkeypatch, resolved)
    assert [event[0] for event in events] == ['source', 'model']
    assert events[0][1] == {key: source()[key] for key in ('query', 'field', 'page', 'position', 'publication_number')}
    assert events[0][2] == independent_hash(source())
    assert response['source_snapshot']['retrieved_at'] == source()['retrieved_at']
    assert 'raw_client_extra' not in response['source_snapshot']


@pytest.mark.parametrize(('mutate', 'code'), [
    (lambda value: value.update(publication_number='CN119000002A'), 'cnipa_identity_mismatch'),
    (lambda value: value['claims'][0].update(text='正文已变化。'), 'evidence_source_changed'),
    (lambda value: value['claims'][0].update(text='文' * 40001), 'evidence_input_limit'),
    (lambda value: value.update(description=[dict(id=f'p{i}', number=None, text='文') for i in range(400)]), 'evidence_input_limit'),
    (lambda value: value.update(status='unavailable'), 'evidence_source_unavailable'),
])
def test_resolved_source_still_passes_original_identity_hash_scope_and_input_limits(monkeypatch, mutate, code):
    value = source()
    mutate(value)
    with pytest.raises(RetrievalError) as error:
        generate_with_resolver(monkeypatch, value)
    assert error.value.code == code


def fixed_selection_v2():
    value = fixed_selection()
    value['selection_format'] = FORMAT_V2
    value['technical_points'] = dict(point_1=value['technical_points'][0], point_2=None, point_3=None)
    for name in ('conditions', 'limitations', 'inferences'):
        value[name] = dict(item_1=None, item_2=None)
    value['open_questions'] = {f'question_{i}': value['open_questions'][0] if i == 1 else None
                               for i in range(1, 5)}
    return value


@pytest.mark.parametrize('point_count', [1, 3])
def test_v2_fixed_entry_slots_convert_to_original_11_lists_without_losing_text_or_references(monkeypatch, point_count):
    value = fixed_selection_v2()
    expected = selection()
    for index in range(2, point_count + 1):
        point = dict(value['technical_points']['point_1'], text=f'独立要点{index}')
        value['technical_points'][f'point_{index}'] = point
        expected['technical_points'].append(dict(text=point['text'], unit_ids=['u000001']))
    value['technical_points']['point_1'].update(unit_id_2='u000002', unit_id_3='u000003')
    expected['technical_points'][0]['unit_ids'] = ['u000001', 'u000002', 'u000003']
    value['conditions']['item_2'] = dict(value['technical_points']['point_1'], text='独立条件')
    expected['conditions'] = [dict(text='独立条件', unit_ids=['u000001', 'u000002', 'u000003'])]
    value['open_questions']['question_4'] = '后续验证什么？'
    expected['open_questions'].append('后续验证什么？')
    response, calls = run(monkeypatch, payload=value)
    draft, count = evidence.selected_draft(expected, source())
    assert response['schema_version'] == 'patent-evidence-card/1.1'
    assert response['model_draft'] == draft
    assert response['citation_check']['citation_count'] == count
    assert [kind for kind, _ in calls] == ['source', 'model']
    assert 'selection_format' not in response


def test_v2_unclear_relevance_and_empty_optional_slots_remain_empty(monkeypatch):
    value = fixed_selection_v2()
    value['relevance'].update(level='unclear', unit_id_1=None, unit_id_2=None, unit_id_3=None)
    value['open_questions'] = {f'question_{i}': None for i in range(1, 5)}
    response, _ = run(monkeypatch, payload=value)
    draft = response['model_draft']
    assert draft['conditions'] == draft['limitations'] == draft['inferences'] == draft['open_questions'] == []
    assert draft['relevance']['citations'] == []


@pytest.mark.parametrize('mutate', [
    lambda value: value['technical_points'].update(point_4=value['technical_points']['point_1']),
    lambda value: value['technical_points'].pop('point_2'),
    lambda value: value['technical_points'].update(point_1=None),
    lambda value: value['technical_points'].update(point_1='null'),
    lambda value: value['technical_points']['point_1'].update(unit_id_1='u999999'),
    lambda value: value['technical_points']['point_1'].update(unit_id_2='u000001'),
    lambda value: value['technical_points']['point_1'].update(unit_id_4='u000004'),
    lambda value: value['technical_points']['point_1'].pop('unit_id_3'),
    lambda value: value['technical_points']['point_1'].update(unit_ids=['u000001']),
    lambda value: value['conditions'].update(item_3=value['technical_points']['point_1']),
    lambda value: value['limitations'].pop('item_2'),
    lambda value: value['inferences'].update(item_1=[]),
    lambda value: value['open_questions'].update(question_5='额外问题'),
    lambda value: value['open_questions'].pop('question_4'),
    lambda value: value['open_questions'].update(question_1='   '),
    lambda value: value['open_questions'].update(question_1='文' * 301),
    lambda value: value.update(technical_points=[value['technical_points']['point_1']]),
    lambda value: value.update(conditions=[]),
    lambda value: value.update(open_questions=[]),
    lambda value: value['relevance'].update(unit_id_1=None, unit_id_2=None, unit_id_3=None),
])
def test_v2_extra_missing_empty_or_invalid_slots_are_rejected_whole_without_retry(monkeypatch, mutate):
    value = fixed_selection_v2()
    mutate(value)
    calls = []
    def provider(request):
        calls.append(request)
        return httpx.Response(200, json=model_response(value))
    with pytest.raises(RetrievalError) as error:
        asyncio.run(evidence.call_model(body(), source(), Settings(api_key='synthetic-key'), httpx.MockTransport(provider)))
    assert error.value.code == 'invalid_evidence_response'
    assert len(calls) == 1


def test_v2_declared_format_cannot_fall_back_to_valid_v1_arrays(monkeypatch):
    value = dict(fixed_selection(), selection_format=FORMAT_V2)
    with pytest.raises(RetrievalError) as error:
        run(monkeypatch, payload=value)
    assert error.value.code == 'invalid_evidence_response'


def test_v2_generated_prompt_contains_a_complete_valid_example(monkeypatch):
    response, calls = run(monkeypatch, payload=fixed_selection_v2())
    system = calls[1][1]['messages'][0]['content']
    sample, _ = json.JSONDecoder().raw_decode(system[system.index('{"selection_format"'):])
    assert sample['selection_format'] == FORMAT_V2
    assert set(sample['technical_points']) == {'point_1', 'point_2', 'point_3'}
    assert all(set(sample[name]) == {'item_1', 'item_2'} for name in ('conditions', 'limitations', 'inferences'))
    assert set(sample['open_questions']) == {f'question_{i}' for i in range(1, 5)}
    example, _ = evidence.selected_draft(sample, source())
    assert len(example['technical_points']) >= 1
    assert response['schema_version'] == 'patent-evidence-card/1.1'


def test_v2_total_text_limit_is_checked_before_conversion(monkeypatch):
    value = fixed_selection_v2()
    value['technical_points'] = {f'point_{i}': dict(value['technical_points']['point_1'], text='文' * 500)
                                  for i in range(1, 4)}
    value['relevance']['text'] = '文' * 301
    with pytest.raises(RetrievalError) as error:
        run(monkeypatch, payload=value)
    assert error.value.code == 'invalid_evidence_response'
