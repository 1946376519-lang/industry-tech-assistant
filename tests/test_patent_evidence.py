"""Evidence cards verify exact source references; only public HTTP/model boundaries are mocked."""
import asyncio
from copy import deepcopy
import hashlib
import importlib
import json
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from app.config import Settings
from app.paper_models import RetrievalError


def modules():
    try:
        return importlib.import_module('app.patent_evidence'), importlib.import_module('app.patent_evidence_models')
    except ModuleNotFoundError:
        pytest.fail('Patent evidence generation with checked source citations is not implemented')


def source():
    return dict(provider='CNIPA重点产业专利信息服务平台',
        source_url='https://chinaip.cnipa.gov.cn/chinaip/index.html', retrieved_at='2026-10-20T00:00:00+00:00',
        query='电机散热', field='title', page=1, position=0,
        publication_number='CN119000001A', title='合成电机散热结构', status='available',
        claims=[dict(id='cl0001', number='0001', text='1.一种合成结构，包含散热片。\n其具有合成风道。')],
        description=[dict(id='p0001', number=None, text='技术领域'),
                     dict(id='p0002', number='0001', text='本合成示例涉及散热。普通文字')],
        missing_sections=[], warnings=['未获取附图、PDF或法律状态。'])


def independent_hash(data):
    payload = {key: data[key] for key in ('publication_number', 'title', 'status')}
    for name in ('claims', 'description'):
        payload[name] = [{key: row[key] for key in ('id', 'number', 'text')} for row in data[name]]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def body(data=None, **changes):
    data = data or source()
    fields = {key: data[key] for key in ('query', 'field', 'page', 'position', 'publication_number')}
    fields.update(ranking_query='降低电机运行温度，减少过载', need_snapshot='现有设备不能替换',
                  expected_source_hash=independent_hash(data))
    fields.update(changes)
    return modules()[1].PatentEvidenceInput(**fields)


def ref(**changes):
    result = dict(section='claims', paragraph_id='cl0001', quote='包含散热片。')
    result.update(changes)
    return result


def draft():
    return dict(technical_points=[dict(text='采用散热片和风道结构。', citations=[ref()])],
                conditions=[], limitations=[],
                relevance=dict(level='indirect', text='涉及散热构件，尚需核对具体设备。', citations=[ref()]),
                open_questions=['是否适用于现有电机的尺寸与工况？'])


def selection():
    return dict(technical_points=[dict(text='采用散热片和风道结构。', unit_ids=['u000001'])],
                conditions=[], limitations=[], inferences=[],
                relevance=dict(level='indirect', text='涉及散热构件，尚需核对具体设备。', unit_ids=['u000002']),
                open_questions=['是否适用于现有电机的尺寸与工况？'])


def model_response(payload=None, **changes):
    result = dict(choices=[dict(finish_reason='stop', message=dict(content=json.dumps(payload or selection(), ensure_ascii=False)))],
                  usage=dict(prompt_tokens=100, completion_tokens=80, total_tokens=180, provider_secret='PRIVATE'))
    result.update(changes)
    return result


def run(monkeypatch, data=None, payload=None, response=None, settings=None):
    module, _ = modules()
    data = data or source()
    calls = []
    async def fresh(fulltext_body, transport=None):
        calls.append(('source', fulltext_body.model_dump()))
        return deepcopy(data)
    monkeypatch.setattr(module, 'fetch_patent_fulltext', fresh)
    def model(request):
        calls.append(('model', json.loads(request.content)))
        assert request.headers['authorization'] == 'Bearer synthetic-key'
        return response if response is not None else httpx.Response(200, json=model_response(payload))
    result = asyncio.run(module.generate_patent_evidence(body(data), settings or Settings(api_key='synthetic-key'),
        transport=httpx.MockTransport(model)))
    return result, calls


def test_success_verifies_fresh_source_then_one_model_call_and_whitelists_output(monkeypatch):
    result, calls = run(monkeypatch)
    assert [kind for kind, _ in calls] == ['source', 'model']
    assert calls[0][1] == dict(query='电机散热', field='title', page=1, position=0, publication_number='CN119000001A')
    request = calls[1][1]
    assert request['thinking'] == {'type': 'disabled'} and request['max_tokens'] == 4096
    assert request['response_format'] == {'type': 'json_object'}
    assert request['model'] == 'deepseek-flash'
    user = json.loads(request['messages'][1]['content'])
    assert user['ranking_query'] == '降低电机运行温度，减少过载'
    assert user['source_snapshot'] == dict(publication_number='CN119000001A', title='合成电机散热结构',
                                          status='available', source_hash=independent_hash(source()))
    assert user['source_units'][0] == dict(unit_id='u000001', section='claims', paragraph_id='cl0001',
                                         start=0, end=16, text='1.一种合成结构，包含散热片。\n')
    assert 'expected_source_hash' not in user
    assert result['schema_version'] == 'patent-evidence-card/1.1'
    assert result['citation_method'] == 'source-unit-selection/1.0'
    assert result['publication_number'] == 'CN119000001A'
    assert result['model_draft']['technical_points'][0]['citations'] == [dict(unit_id='u000001',
        section='claims', paragraph_id='cl0001', quote='1.一种合成结构，包含散热片。\n')]
    assert result['model_draft']['inferences'] == []
    assert result['source_units'] == user['source_units']
    assert result['acquisition_scope'] == dict(missing_sections=[],
        unverified_materials=['附图', 'PDF', '法律状态', '工程试验'], warnings=source()['warnings'])
    assert result['model'] == 'deepseek-flash' and result['provider_response_model'] is None
    assert result['citation_check'] == {'status': 'matched', 'citation_count': 2}
    assert result['source_snapshot']['source_hash'] == independent_hash(source())
    assert result['usage'] == {'prompt_tokens': 100, 'completion_tokens': 80, 'total_tokens': 180}
    assert 'PRIVATE' not in json.dumps(result)
    assert result['scope_note'] and result['generated_at'].endswith('Z')


def test_hash_ignores_observation_time_warning_and_unknown_metadata_but_preserves_text():
    module, _ = modules()
    value = source()
    assert module.patent_source_hash(value) == independent_hash(value)
    value.update(retrieved_at='later', warnings=['other'], raw_html='SECRET')
    assert module.patent_source_hash(value) == independent_hash(source())
    value['claims'][0]['text'] += ' '
    assert module.patent_source_hash(value) != independent_hash(source())


@pytest.mark.parametrize('bad_ref', [ref(paragraph_id='absent'), ref(section='description'),
    ref(quote='包含 散热片'), ref(quote='包含散热片!'), ref(quote=''), ref(quote='其具有合成风道。包含散热片。')])
def test_legacy_bad_reference_rejects_whole_card(bad_ref):
    value = draft()
    value['technical_points'][0]['citations'] = [bad_ref]
    with pytest.raises(ValueError):
        modules()[0].checked_draft(value, source())


@pytest.mark.parametrize('mutate', [
    lambda d: d.update(extra='unsupported'),
    lambda d: d.update(technical_points=[]),
    lambda d: d['technical_points'][0].update(text='x' * 501),
    lambda d: d['technical_points'][0].update(unit_ids=[]),
    lambda d: d['relevance'].update(unit_ids=[]),
    lambda d: d.update(open_questions=['x' * 301]),
    lambda d: d['technical_points'][0].update(quote='model-written quote'),
    lambda d: d['technical_points'][0].update(unit_ids=['u999999']),
    lambda d: d['technical_points'][0].update(unit_ids=['cl0001']),
    lambda d: d['technical_points'][0].update(unit_ids=['u000001', 'u000001']),
    lambda d: d['technical_points'][0].update(unit_ids=['u000001', 'u000002', 'u000003', 'u000004']),
    lambda d: d.update(inferences=[dict(text='推断', unit_ids=[])]),
    lambda d: d.update(inferences=[dict(text='推断', unit_ids=['u000001'])] * 6),
    lambda d: d.pop('inferences'),
    lambda d: d.update(acquisition_scope={'warnings': []}),
])
def test_model_contract_limits_and_extra_fields_are_rejected(monkeypatch, mutate):
    value = selection()
    mutate(value)
    with pytest.raises(RetrievalError) as error:
        run(monkeypatch, payload=value)
    assert error.value.code == 'invalid_evidence_response'


@pytest.mark.parametrize('response', [
    {'choices': [{'finish_reason': 'length', 'message': {'content': '{}'}}]},
    {'choices': [{'finish_reason': 'stop', 'message': {'content': 'not json'}}]},
    {'choices': []}, {'choices': [{'finish_reason': 'stop', 'message': {'content': None}}]},
])
def test_incomplete_or_malformed_response_cannot_be_exported(monkeypatch, response):
    with pytest.raises(RetrievalError) as error:
        run(monkeypatch, response=httpx.Response(200, json=response))
    assert error.value.code == 'invalid_evidence_response'


@pytest.mark.parametrize(('status', 'code', 'expected_status'), [
    (401, 'provider_auth', 502), (403, 'provider_auth', 502),
    (402, 'insufficient_balance', 502), (429, 'rate_limited', 429),
    (500, 'invalid_evidence_response', 502),
])
def test_provider_errors_exclude_raw_body(monkeypatch, status, code, expected_status):
    with pytest.raises(RetrievalError) as error:
        run(monkeypatch, response=httpx.Response(status, text='PRIVATE_PROVIDER_BODY'))
    assert (error.value.code, error.value.status_code) == (code, expected_status)
    assert 'PRIVATE' not in error.value.message


def test_changed_source_hash_makes_no_paid_call(monkeypatch):
    module, _ = modules()
    calls = []
    async def fresh(*args, **kwargs):
        return source()
    monkeypatch.setattr(module, 'fetch_patent_fulltext', fresh)
    with pytest.raises(RetrievalError) as error:
        asyncio.run(module.generate_patent_evidence(body(expected_source_hash='0' * 64),
            Settings(api_key='synthetic-key'), transport=httpx.MockTransport(lambda r: calls.append(r))))
    assert (error.value.code, error.value.status_code) == ('evidence_source_changed', 409)
    assert calls == []


@pytest.mark.parametrize(('mutate', 'code'), [
    (lambda d: d.update(publication_number='CN119000002A'), 'cnipa_identity_mismatch'),
    (lambda d: d.update(status='unavailable', claims=[], description=[]), 'evidence_source_unavailable'),
    (lambda d: d['claims'].append(deepcopy(d['claims'][0])), 'evidence_source_invalid'),
    (lambda d: d['claims'][0].update(id=''), 'evidence_source_invalid'),
    (lambda d: d['claims'][0].update(text='  '), 'evidence_source_invalid'),
    (lambda d: d['claims'][0].update(number=1), 'evidence_source_invalid'),
    (lambda d: d['claims'][0].update(text='x' * 40001), 'evidence_input_limit'),
    (lambda d: d.update(claims=[dict(id=f'c{i}', number=None, text='x') for i in range(401)]), 'evidence_input_limit'),
])
def test_invalid_or_oversize_source_stops_before_paid_call(monkeypatch, mutate, code):
    module, _ = modules()
    original, changed = source(), source()
    mutate(changed)
    calls = []
    async def fresh(*args, **kwargs):
        return changed
    monkeypatch.setattr(module, 'fetch_patent_fulltext', fresh)
    with pytest.raises(RetrievalError) as error:
        asyncio.run(module.generate_patent_evidence(body(original), Settings(api_key='synthetic-key'),
            transport=httpx.MockTransport(lambda r: calls.append(r))))
    assert error.value.code == code and calls == []


def test_no_key_stops_before_source_and_paid_calls(monkeypatch):
    module, _ = modules()
    async def forbidden(*args, **kwargs):
        pytest.fail('Unconfigured generation must not contact CNIPA')
    monkeypatch.setattr(module, 'fetch_patent_fulltext', forbidden)
    with pytest.raises(RetrievalError) as error:
        asyncio.run(module.generate_patent_evidence(body(), Settings()))
    assert (error.value.code, error.value.status_code) == ('not_configured', 503)


def test_partial_source_and_same_id_across_sections_are_supported(monkeypatch):
    value = source()
    value.update(status='partial', description=[], missing_sections=['description'])
    result, _ = run(monkeypatch, data=value)
    assert result['source_snapshot']['status'] == 'partial'
    assert result['source_snapshot']['missing_sections'] == ['description']
    value = source()
    value['description'][0]['id'] = 'cl0001'
    result, _ = run(monkeypatch, data=value)
    assert result['citation_check']['status'] == 'matched'


def test_unclear_relevance_without_reference_does_not_claim_evidence(monkeypatch):
    value = selection()
    value['relevance'] = dict(level='unclear', text='不足以判断需求关联。', unit_ids=[])
    result, _ = run(monkeypatch, payload=value)
    assert result['citation_check']['citation_count'] == 1


@pytest.mark.parametrize('usage', [None, {}, {'prompt_tokens': True, 'completion_tokens': 1, 'total_tokens': 2},
    {'prompt_tokens': -1, 'completion_tokens': 1, 'total_tokens': 0}])
def test_invalid_usage_is_not_reported_as_valid_token_measurement(monkeypatch, usage):
    result, _ = run(monkeypatch, response=httpx.Response(200, json=model_response(usage=usage)))
    assert result['usage'] is None


@pytest.mark.parametrize('changes', [dict(ranking_query=' '), dict(ranking_query='x' * 601),
    dict(need_snapshot='x' * 2001), dict(expected_source_hash='F' * 64), dict(expected_source_hash='x'),
    dict(raw_source='untrusted')])
def test_input_contract_rejects_unsupported_or_oversize_inputs(changes):
    with pytest.raises(ValidationError):
        body(**changes)


def test_real_adapter_to_model_flow_preserves_exact_synthetic_paragraphs():
    module, _ = modules()
    fixtures = Path(__file__).parent / 'fixtures' / 'cnipa'
    observed = []
    def official(request):
        observed.append(request.url.path)
        assert request.url.host == 'chinaip.cnipa.gov.cn'
        name = {'/chinaip/index.html': 'entry.html', '/search!doOverviewSearch4Index.action': 'results.html',
                '/search!doDetailSearch.action': 'detail.html'}[request.url.path]
        return httpx.Response(200, text=(fixtures / name).read_text(encoding='utf-8'))
    def model(request):
        observed.append('model')
        return httpx.Response(200, json=model_response())
    result = asyncio.run(module.generate_patent_evidence(body(), Settings(api_key='synthetic-key'),
        transport=httpx.MockTransport(model), cnipa_transport=httpx.MockTransport(official)))
    assert observed == ['/chinaip/index.html', '/search!doOverviewSearch4Index.action',
                        '/search!doDetailSearch.action', 'model']
    assert result['source_snapshot']['claims'][0]['text'] == '1.一种合成结构，包含散热片。\n其具有合成风道。'
    assert result['citation_check'] == {'status': 'matched', 'citation_count': 2}


def test_selected_draft_copies_whole_units_and_keeps_inference_separate_from_explicit_limits():
    module, _ = modules()
    value = selection()
    value['conditions'] = [dict(text='明确适用条件', unit_ids=['u000002'])]
    value['limitations'] = [dict(text='原文明示局限', unit_ids=['u000004'])]
    value['inferences'] = [dict(text='可能适用于改造，尚待验证', unit_ids=['u000001', 'u000002'])]
    checked, count = module.selected_draft(value, source())
    assert count == 6
    assert checked['inferences'] == [dict(text='可能适用于改造，尚待验证', citations=[
        dict(unit_id='u000001', section='claims', paragraph_id='cl0001', quote='1.一种合成结构，包含散热片。\n'),
        dict(unit_id='u000002', section='claims', paragraph_id='cl0001', quote='其具有合成风道。')])]
    assert checked['limitations'] == [dict(text='原文明示局限', citations=[
        dict(unit_id='u000004', section='description', paragraph_id='p0002', quote='本合成示例涉及散热。')])]
    assert checked['open_questions'] == value['open_questions']


def test_new_generation_rejects_legacy_model_quotes_instead_of_falling_back(monkeypatch):
    with pytest.raises(RetrievalError) as error:
        run(monkeypatch, payload=draft())
    assert error.value.code == 'invalid_evidence_response'


def test_legacy_checked_draft_preserves_old_shape_and_has_no_null_unit_id():
    checked, count = modules()[0].checked_draft(draft(), source())
    expected = draft()
    assert checked == expected and count == 2
    assert 'unit_id' not in checked['technical_points'][0]['citations'][0]


def test_legacy_draft_model_defaults_inferences_without_requiring_old_cards_to_supply_it():
    assert modules()[1].PatentEvidenceDraft.model_validate(draft()).inferences == []


@pytest.mark.parametrize('reference', [
    ref(unit_id='u999999'), ref(unit_id='u000002'),
    ref(unit_id='u000001'),
])
def test_checked_draft_rejects_unit_id_when_quote_is_not_that_canonical_unit(reference):
    value = draft()
    value['technical_points'][0]['citations'] = [reference]
    with pytest.raises(ValueError):
        modules()[0].checked_draft(value, source())


def test_checked_draft_accepts_canonical_reference_with_unit_id():
    value = draft()
    value['technical_points'][0]['citations'] = [ref(unit_id='u000001', quote='1.一种合成结构，包含散热片。\n')]
    checked, count = modules()[0].checked_draft(value, source())
    assert checked['technical_points'][0]['citations'] == value['technical_points'][0]['citations']
    assert count == 2


def test_generation_payload_excludes_duplicate_raw_source_and_paragraph_numbers():
    module, _ = modules()
    payload = module.generation_payload(body(), source())
    assert set(payload) == {'ranking_query', 'need_snapshot', 'source_snapshot', 'source_units'}
    assert set(payload['source_snapshot']) == {'publication_number', 'title', 'status'}
    assert len(payload['source_units']) == 5
    assert all(set(unit) == {'unit_id', 'section', 'paragraph_id', 'start', 'end', 'text'}
               for unit in payload['source_units'])
    assert all('number' not in key for unit in payload['source_units'] for key in unit)


def test_provider_response_revision_is_separate_from_requested_model(monkeypatch):
    result, _ = run(monkeypatch, response=httpx.Response(200, json=model_response(model='deepseek-flash-revision')))
    assert result['model'] == 'deepseek-flash'
    assert result['provider_response_model'] == 'deepseek-flash-revision'


def test_partial_source_scope_is_server_owned_without_becoming_model_limitation(monkeypatch):
    value = source()
    value.update(status='partial', description=[], missing_sections=['description'], warnings=['正文缺失，未获取附图。'])
    selected = selection()
    selected['inferences'] = [dict(text='可能需要改造验证', unit_ids=['u000001'])]
    result, _ = run(monkeypatch, data=value, payload=selected)
    assert result['acquisition_scope'] == dict(missing_sections=['description'],
        unverified_materials=['附图', 'PDF', '法律状态', '工程试验'], warnings=['正文缺失，未获取附图。'])
    assert result['model_draft']['limitations'] == []
    assert result['model_draft']['inferences'][0]['text'] == '可能需要改造验证'
