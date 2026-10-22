"""Offline comparison contracts; only external source/model boundaries are replaced."""
import asyncio
from copy import deepcopy
import hashlib
import importlib
import json

import httpx
import pytest
from pydantic import ValidationError

from app.config import Settings
from app.paper_models import RetrievalError


def modules():
    try:
        return (importlib.import_module('app.patent_comparison'),
                importlib.import_module('app.patent_comparison_models'))
    except ModuleNotFoundError:
        pytest.fail('Source-checked patent condition comparison is not implemented')


def source():
    return dict(provider='CNIPA重点产业专利信息服务平台',
        source_url='https://chinaip.cnipa.gov.cn/chinaip/index.html', retrieved_at='2026-10-22T00:00:00Z',
        query='电机散热', field='title', page=1, position=0,
        publication_number='CN119000001A', title='合成电机散热结构', status='available',
        claims=[dict(id='cl0001', number='0001', text='1.一种合成结构，包含散热片。\n其具有合成风道。')],
        description=[dict(id='p0001', number=None, text='技术领域'),
                     dict(id='p0002', number='0001', text='本合成示例涉及散热。普通文字')],
        missing_sections=[], warnings=['未获取附图、PDF或法律状态。'])


def independent_hash(data):
    payload = {key: data[key] for key in ('publication_number', 'title', 'status')}
    for section in ('claims', 'description'):
        payload[section] = [{key: row[key] for key in ('id', 'number', 'text')} for row in data[section]]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def condition(identifier='c0001', **changes):
    result = dict(condition_id=identifier, text=' 现有设备具有散热片 ', category='existing', requirement='context')
    result.update(changes)
    return result


def input_values(data=None, **changes):
    data = data or source()
    result = {key: data[key] for key in ('query', 'field', 'page', 'position', 'publication_number')}
    result.update(expected_source_hash=independent_hash(data), need_context=' 改善现有电机散热 ',
                  conditions_confirmed=True, conditions=[condition()])
    result.update(changes)
    return result


def body(data=None, **changes):
    return modules()[1].PatentComparisonInput(**input_values(data, **changes))


def item(identifier='c0001', **changes):
    value = dict(condition_id=identifier, status='consistent', explanation='原文明确包括散热片。',
                 unit_ids=['u000001'], follow_up_question=None)
    value.update(changes)
    return value


def selection(*items):
    return dict(comparisons=list(items) if items else [item()])


def envelope(payload=None, **changes):
    value = dict(model='deepseek-flash-synthetic-revision', choices=[dict(finish_reason='stop',
        message=dict(content=json.dumps(payload if payload is not None else selection(), ensure_ascii=False)))],
        usage=dict(prompt_tokens=100, completion_tokens=80, total_tokens=180, private='PRIVATE'))
    value.update(changes)
    return value


def run(monkeypatch, *, data=None, payload=None, response=None, request_body=None, calls=None):
    module, _ = modules()
    data = source() if data is None else data
    calls = [] if calls is None else calls
    async def fresh(source_body, transport=None):
        calls.append(('source', source_body.model_dump()))
        return deepcopy(data)
    monkeypatch.setattr(module, 'fetch_patent_fulltext', fresh)
    def model(request):
        calls.append(('model', json.loads(request.content)))
        assert request.headers['authorization'] == 'Bearer synthetic-key'
        if isinstance(response, Exception):
            raise response
        return response if response is not None else httpx.Response(200, json=envelope(payload))
    result = asyncio.run(module.generate_patent_comparison(request_body or body(data),
        Settings(api_key='synthetic-key'), transport=httpx.MockTransport(model)))
    return result, calls


def test_one_call_expands_server_owned_quotes_and_preserves_confirmed_input(monkeypatch):
    result, calls = run(monkeypatch)
    assert [kind for kind, _ in calls] == ['source', 'model']
    assert calls[0][1] == dict(query='电机散热', field='title', page=1, position=0, publication_number='CN119000001A')
    sent = calls[1][1]
    assert sent['thinking'] == {'type': 'disabled'} and sent['max_tokens'] == 4096
    assert sent['response_format'] == {'type': 'json_object'}
    assert sent['model'] == 'deepseek-flash'
    user = json.loads(sent['messages'][1]['content'])
    assert set(user) == {'need_context', 'conditions', 'source_snapshot', 'source_units', 'acquisition_scope'}
    assert user['need_context'] == ' 改善现有电机散热 '
    assert user['conditions'] == [condition()]
    assert user['source_snapshot'] == dict(publication_number='CN119000001A', title='合成电机散热结构',
        status='available', source_hash=independent_hash(source()))
    assert user['source_units'][0] == dict(unit_id='u000001', section='claims', paragraph_id='cl0001',
        start=0, end=16, text='1.一种合成结构，包含散热片。\n')
    assert set(result) == {'schema_version', 'publication_number', 'title', 'model', 'provider_response_model',
        'generated_at', 'need_context', 'conditions', 'source_snapshot', 'source_units', 'citation_method',
        'acquisition_scope', 'model_selection', 'comparisons', 'citation_check', 'usage', 'usage_status', 'scope_note'}
    assert result['schema_version'] == 'patent-condition-comparison/1.0'
    assert result['citation_method'] == 'source-unit-selection/1.0'
    assert result['model'] == 'deepseek-flash'
    assert result['provider_response_model'] == 'deepseek-flash-synthetic-revision'
    assert result['generated_at'].endswith('Z')
    assert result['publication_number'] == 'CN119000001A' and result['title'] == '合成电机散热结构'
    assert result['need_context'] == ' 改善现有电机散热 ' and result['conditions'] == [condition()]
    assert result['source_snapshot']['source_hash'] == independent_hash(source())
    assert result['source_units'] == user['source_units']
    assert result['model_selection'] == selection()
    assert result['comparisons'] == [dict(condition=condition(), status='consistent',
        explanation='原文明确包括散热片。', citations=[dict(unit_id='u000001', section='claims',
        paragraph_id='cl0001', quote='1.一种合成结构，包含散热片。\n')], follow_up_question=None)]
    assert result['citation_check'] == dict(status='matched', citation_count=1)
    assert result['usage'] == dict(prompt_tokens=100, completion_tokens=80, total_tokens=180)
    assert result['usage_status'] == 'reported'
    assert result['acquisition_scope'] == dict(missing_sections=[],
        unverified_materials=['附图', 'PDF', '法律状态', '工程试验'], warnings=source()['warnings'])
    assert user['acquisition_scope'] == result['acquisition_scope']
    assert result['scope_note'] and 'PRIVATE' not in json.dumps(result)


@pytest.mark.parametrize('changes', [dict(need_context=' '), dict(need_context='x' * 2001),
    dict(need_context=1), dict(conditions_confirmed=False), dict(conditions_confirmed=1),
    dict(conditions=[]), dict(conditions=[condition(f'c{i:04d}') for i in range(9)]),
    dict(conditions=[condition(), condition()]), dict(expected_source_hash='F' * 64),
    dict(expected_source_hash='x'), dict(model_draft={}), dict(ranking_score=0.9),
    dict(raw_source='untrusted'), dict(conditions=[dict(**condition(), extra=True)])])
def test_request_rejects_unconfirmed_oversize_duplicate_or_untrusted_fields(changes):
    with pytest.raises(ValidationError):
        body(**changes)


@pytest.mark.parametrize('changes', [dict(condition_id='c1'), dict(condition_id='c00001'),
    dict(condition_id='x0001'), dict(text=' '), dict(text='x' * 301), dict(text=3),
    dict(category='goals'), dict(requirement='required')])
def test_condition_requires_stable_id_text_category_and_requirement(changes):
    with pytest.raises(ValidationError):
        body(conditions=[condition(**changes)])


def test_input_codepoint_limits_preserve_original_whitespace_and_nonbmp():
    value = body(need_context='😀' * 2000, conditions=[condition(text='😀' * 300)])
    assert len(value.need_context) == 2000 and value.conditions[0].text == '😀' * 300
    assert body().need_context == ' 改善现有电机散热 '


@pytest.mark.parametrize('mutate', [
    lambda v: v.update(extra='untrusted'), lambda v: v.update(comparisons=[]),
    lambda v: v.pop('comparisons'), lambda v: v['comparisons'].append(item()),
    lambda v: v['comparisons'].append(item('c0002')),
    lambda v: v['comparisons'][0].update(condition_id='c9999'),
    lambda v: v['comparisons'][0].update(status='applicable'),
    lambda v: v['comparisons'][0].update(explanation=' '),
    lambda v: v['comparisons'][0].update(explanation='x' * 201),
    lambda v: v['comparisons'][0].update(follow_up_question=' '),
    lambda v: v['comparisons'][0].update(follow_up_question='x' * 151),
    lambda v: v['comparisons'][0].update(unit_ids=[]),
    lambda v: v['comparisons'][0].update(status='conflict', unit_ids=[]),
    lambda v: v['comparisons'][0].update(status='insufficient', unit_ids=[]),
    lambda v: v['comparisons'][0].update(unit_ids=['u999999']),
    lambda v: v['comparisons'][0].update(unit_ids=['cl0001']),
    lambda v: v['comparisons'][0].update(unit_ids=['u000001', 'u000001']),
    lambda v: v['comparisons'][0].update(unit_ids=['u000001', 'u000002', 'u000003', 'u000004']),
    lambda v: v['comparisons'][0].update(quote='model authored text'),
    lambda v: v['comparisons'][0].pop('follow_up_question'),
])
def test_malformed_model_selection_rejects_whole_result_without_retry(monkeypatch, mutate):
    value, calls = selection(), []
    mutate(value)
    with pytest.raises(RetrievalError) as error:
        run(monkeypatch, payload=value, calls=calls)
    assert (error.value.code, error.value.status_code) == ('invalid_comparison_response', 502)
    assert [kind for kind, _ in calls] == ['source', 'model']


def test_all_statuses_reorder_expansion_but_keep_original_model_order(monkeypatch):
    conditions = [condition(), condition('c0002', requirement='mandatory'), condition('c0003')]
    selected = selection(item('c0003', status='insufficient', unit_ids=[], follow_up_question='企业具体工况是什么？'),
        item('c0002', status='conflict', explanation='合成模型称必要条件冲突，仍须人工核对。'), item())
    result, _ = run(monkeypatch, request_body=body(conditions=conditions), payload=selected)
    assert result['model_selection'] == selected
    assert [row['condition']['condition_id'] for row in result['comparisons']] == ['c0001', 'c0002', 'c0003']
    assert [row['status'] for row in result['comparisons']] == ['consistent', 'conflict', 'insufficient']
    assert result['comparisons'][2]['citations'] == []
    assert result['comparisons'][2]['follow_up_question'] == '企业具体工况是什么？'
    assert result['citation_check'] == dict(status='matched', citation_count=2)


def test_missing_condition_is_not_filled_with_invented_insufficient_result(monkeypatch):
    with pytest.raises(RetrievalError) as error:
        run(monkeypatch, request_body=body(conditions=[condition(), condition('c0002')]))
    assert error.value.code == 'invalid_comparison_response'


@pytest.mark.parametrize(('explanation_length', 'question_length', 'accepted'), [(100, 50, True), (101, 50, False)])
def test_eight_insufficient_items_enforce_total_1200_codepoints(monkeypatch, explanation_length, question_length, accepted):
    conditions = [condition(f'c{i:04d}') for i in range(1, 9)]
    selected = selection(*[item(row['condition_id'], status='insufficient', explanation='😀' * explanation_length,
        unit_ids=[], follow_up_question='问' * question_length) for row in conditions])
    if accepted:
        result, calls = run(monkeypatch, request_body=body(conditions=conditions), payload=selected)
        assert len(result['comparisons']) == 8 and result['citation_check']['citation_count'] == 0
        assert len(calls) == 2
    else:
        with pytest.raises(RetrievalError) as error:
            run(monkeypatch, request_body=body(conditions=conditions), payload=selected)
        assert error.value.code == 'invalid_comparison_response'


@pytest.mark.parametrize('response', [
    {'choices': [{'finish_reason': 'length', 'message': {'content': '{}'}}]},
    {'choices': [{'finish_reason': 'stop', 'message': {'content': 'not json'}}]},
    {'choices': []}, {'choices': [{'finish_reason': 'stop', 'message': {'content': None}}]},
    {'choices': [{'finish_reason': 'stop', 'message': {'content': '{"comparisons":[],"comparisons":[]}'}}]},
    {'choices': [{'finish_reason': 'stop', 'message': {'content': '{"comparisons":[{"condition_id":"c0001","status":"consistent","explanation":"a","explanation":"b","unit_ids":["u000001"],"follow_up_question":null}]}'}}]},
    [], None,
])
def test_truncation_invalid_envelope_and_duplicate_json_keys_do_not_retry(monkeypatch, response):
    calls = []
    with pytest.raises(RetrievalError) as error:
        run(monkeypatch, response=httpx.Response(200, json=response), calls=calls)
    assert error.value.code == 'invalid_comparison_response'
    assert [kind for kind, _ in calls] == ['source', 'model']


@pytest.mark.parametrize(('status', 'code', 'status_code'), [(401, 'provider_auth', 502), (403, 'provider_auth', 502),
    (402, 'insufficient_balance', 502), (429, 'rate_limited', 429), (500, 'invalid_comparison_response', 502)])
def test_provider_error_is_safe_and_one_call_only(monkeypatch, status, code, status_code):
    calls = []
    with pytest.raises(RetrievalError) as error:
        run(monkeypatch, response=httpx.Response(status, text='PRIVATE_PROVIDER_BODY'), calls=calls)
    assert (error.value.code, error.value.status_code) == (code, status_code)
    assert 'PRIVATE' not in error.value.message and '对照' in error.value.message
    assert len([entry for entry in calls if entry[0] == 'model']) == 1


@pytest.mark.parametrize(('exception', 'code', 'status_code'), [(httpx.ReadTimeout('PRIVATE'), 'timeout', 504),
    (httpx.ConnectError('PRIVATE'), 'network_error', 502)])
def test_model_timeout_and_network_error_are_safe_without_retry(monkeypatch, exception, code, status_code):
    calls = []
    with pytest.raises(RetrievalError) as error:
        run(monkeypatch, response=exception, calls=calls)
    assert (error.value.code, error.value.status_code) == (code, status_code)
    assert 'PRIVATE' not in error.value.message and len(calls) == 2


@pytest.mark.parametrize(('mutate', 'code', 'status_code'), [
    (lambda d: d.update(publication_number='CN119000002A'), 'cnipa_identity_mismatch', 409),
    (lambda d: d.update(query='其他词'), 'cnipa_identity_mismatch', 409),
    (lambda d: d.update(field='abstract'), 'cnipa_identity_mismatch', 409),
    (lambda d: d.update(page=2), 'cnipa_identity_mismatch', 409),
    (lambda d: d.update(position=1), 'cnipa_identity_mismatch', 409),
    (lambda d: d.update(status='unavailable', claims=[], description=[]), 'evidence_source_unavailable', 422),
    (lambda d: d['claims'].append(deepcopy(d['claims'][0])), 'evidence_source_invalid', 502),
    (lambda d: d['claims'][0].update(text=' '), 'evidence_source_invalid', 502),
    (lambda d: d['claims'][0].update(number=1), 'evidence_source_invalid', 502),
    (lambda d: d['claims'][0].update(text='x' * 40001), 'comparison_input_limit', 422),
    (lambda d: d.update(claims=[dict(id=f'c{i}', number=None, text='x') for i in range(401)]), 'comparison_input_limit', 422),
    (lambda d: d['claims'][0].update(text='Changed text'), 'comparison_source_changed', 409),
    (lambda d: d.update(title='Changed title'), 'comparison_source_changed', 409),
    (lambda d: d.update(status='partial', missing_sections=[]), 'comparison_source_changed', 409),
])
def test_invalid_changed_and_oversize_source_prevent_any_model_call(monkeypatch, mutate, code, status_code):
    data, calls = source(), []
    mutate(data)
    with pytest.raises(RetrievalError) as error:
        run(monkeypatch, data=data, request_body=body(), calls=calls)
    assert (error.value.code, error.value.status_code) == (code, status_code)
    assert [kind for kind, _ in calls] == ['source']


def test_unconfigured_comparison_does_not_fetch_source_or_model(monkeypatch):
    module, _ = modules()
    async def forbidden(*args, **kwargs):
        pytest.fail('Unconfigured comparison must not fetch source')
    monkeypatch.setattr(module, 'fetch_patent_fulltext', forbidden)
    with pytest.raises(RetrievalError) as error:
        asyncio.run(module.generate_patent_comparison(body(), Settings(),
            transport=httpx.MockTransport(lambda request: pytest.fail('Must not call model'))))
    assert (error.value.code, error.value.status_code) == ('not_configured', 503)


def test_partial_scope_is_preserved_in_prompt_and_response(monkeypatch):
    data = source()
    data.update(status='partial', description=[], missing_sections=['description'], warnings=['说明书缺失'])
    result, calls = run(monkeypatch, data=data)
    assert result['source_snapshot']['status'] == 'partial'
    assert result['acquisition_scope'] == dict(missing_sections=['description'],
        unverified_materials=['附图', 'PDF', '法律状态', '工程试验'], warnings=['说明书缺失'])
    assert json.loads(calls[1][1]['messages'][1]['content'])['acquisition_scope'] == result['acquisition_scope']


def test_nonbmp_repeated_text_selects_the_correct_codepoint_range(monkeypatch):
    data = source()
    data['claims'][0]['text'] = '😀重复句。😀重复句。'
    result, _ = run(monkeypatch, data=data, payload=selection(item(unit_ids=['u000002'])))
    assert result['source_units'][:2] == [
        dict(unit_id='u000001', section='claims', paragraph_id='cl0001', start=0, end=5, text='😀重复句。'),
        dict(unit_id='u000002', section='claims', paragraph_id='cl0001', start=5, end=10, text='😀重复句。')]
    assert result['comparisons'][0]['citations'] == [dict(unit_id='u000002', section='claims',
        paragraph_id='cl0001', quote='😀重复句。')]


@pytest.mark.parametrize('usage', [None, {}, dict(prompt_tokens=True, completion_tokens=1, total_tokens=2),
    dict(prompt_tokens=-1, completion_tokens=1, total_tokens=0),
    dict(prompt_tokens=1, completion_tokens=2, total_tokens=4),
    dict(prompt_tokens=1.0, completion_tokens=2, total_tokens=3),
    dict(prompt_tokens=1, total_tokens=1)])
def test_incomplete_or_inconsistent_usage_remains_unknown(monkeypatch, usage):
    result, _ = run(monkeypatch, response=httpx.Response(200, json=envelope(usage=usage)))
    assert result['usage'] is None and result['usage_status'] == 'unknown'


@pytest.mark.parametrize('response_model', [None, '', 42, '   '])
def test_unavailable_provider_revision_is_explicitly_unknown(monkeypatch, response_model):
    result, _ = run(monkeypatch, response=httpx.Response(200, json=envelope(model=response_model)))
    assert result['provider_response_model'] is None


@pytest.mark.parametrize('mutate', [lambda d: d.update(provider='different provider'),
    lambda d: d.update(source_url='https://example.test'), lambda d: d.update(retrieved_at=' '),
    lambda d: d.update(missing_sections=None), lambda d: d.update(missing_sections=['description']),
    lambda d: d.update(missing_sections=['unrecognized']), lambda d: d.update(warnings=None),
    lambda d: d.update(warnings='warning'), lambda d: d.update(warnings=[' ']),
    lambda d: d.update(status='partial'), lambda d: d.update(title='x' * 2001)])
def test_inconsistent_source_metadata_is_rejected_before_model_call(monkeypatch, mutate):
    data, calls = source(), []
    mutate(data)
    with pytest.raises(RetrievalError) as error:
        run(monkeypatch, data=data, calls=calls)
    assert error.value.code == 'evidence_source_invalid'
    assert [kind for kind, _ in calls] == ['source']


def test_overdeep_json_is_safe_invalid_response_without_retry(monkeypatch):
    value = envelope()
    value['choices'][0]['message']['content'] = '[' * 10000 + '0' + ']' * 10000
    calls = []
    with pytest.raises(RetrievalError) as error:
        run(monkeypatch, response=httpx.Response(200, json=value), calls=calls)
    assert error.value.code == 'invalid_comparison_response' and len(calls) == 2


def test_actual_model_deadline_cancels_wait_without_retry(monkeypatch):
    module, _ = modules()
    original_timeout, calls, deadlines = asyncio.timeout, [], []
    def short_timeout(seconds):
        deadlines.append(seconds)
        return original_timeout(0.001 if seconds == 60 else seconds)
    async def fresh(*args, **kwargs):
        calls.append('source')
        return source()
    async def slow_model(request):
        calls.append('model')
        await asyncio.sleep(0.03)
        return httpx.Response(200, json=envelope())
    monkeypatch.setattr(module.asyncio, 'timeout', short_timeout)
    monkeypatch.setattr(module, 'fetch_patent_fulltext', fresh)
    with pytest.raises(RetrievalError) as error:
        asyncio.run(module.generate_patent_comparison(body(), Settings(api_key='synthetic-key'),
            transport=httpx.MockTransport(slow_model)))
    assert (error.value.code, error.value.status_code) == ('timeout', 504)
    assert calls == ['source', 'model'] and deadlines == [110, 60]


def test_actual_total_deadline_stops_slow_source_before_model_call(monkeypatch):
    module, _ = modules()
    original_timeout, calls, deadlines = asyncio.timeout, [], []
    def short_timeout(seconds):
        deadlines.append(seconds)
        return original_timeout(0.001 if seconds == 110 else seconds)
    async def slow_source(*args, **kwargs):
        calls.append('source')
        await asyncio.sleep(0.03)
        return source()
    monkeypatch.setattr(module.asyncio, 'timeout', short_timeout)
    monkeypatch.setattr(module, 'fetch_patent_fulltext', slow_source)
    with pytest.raises(RetrievalError) as error:
        asyncio.run(module.generate_patent_comparison(body(), Settings(api_key='synthetic-key'),
            transport=httpx.MockTransport(lambda request: pytest.fail('No model after source deadline'))))
    assert (error.value.code, error.value.status_code) == ('timeout', 504)
    assert calls == ['source'] and deadlines == [110]
