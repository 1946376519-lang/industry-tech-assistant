import json
import asyncio
from functools import wraps

def run_async(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        return asyncio.run(function(*args, **kwargs))
    return wrapper

import httpx
import pytest
from pydantic import ValidationError

from app.config import Settings
from app.paper_models import RetrievalError
from app.technical_sources import TechnicalSource, source_snapshot, source_units
from app.technical_analysis import TechnicalAnalysisRequest, analyze_technical_source, validate_analysis
from app.technical_routes import TechnicalRoutesRequest, build_technical_routes


def material(kind='paper', identifier='doi:example'):
    return dict(source_id=identifier, kind=kind, title='公开材料', origin_url='https://example.org/source',
                provider='用户提供正文', retrieved_at='2026-10-25T00:00:00Z', coverage='full_text',
                paragraphs=[dict(id='p1', text='太阳能驱动膜蒸馏可处理盐水。温度需要进一步试验。')])


def body(source=None):
    return dict(source=source or material(), confirmed=True, need_context='盐水处理',
                conditions=[dict(condition_id='c0001', text='处理盐水', category='goal', requirement='preference')])


def selection(relevance='direct'):
    return dict(technical_points=[dict(text='膜蒸馏方案', unit_ids=['u000001'])], limitations=[], inferences=[],
                relevance=dict(level=relevance, text='本材料讨论盐水处理。', unit_ids=['u000001']),
                open_questions=['需要核对现场工况。'], comparisons=[dict(condition_id='c0001', status='consistent',
                explanation='原文涉及盐水处理。', unit_ids=['u000001'], follow_up_question=None)])


def envelope(payload):
    return {'model': 'deepseek-flash', 'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(payload)}}]}


def test_generic_source_unicode_offsets_and_hash_are_exact():
    raw=material(); raw['paragraphs'][0]['text']='😀'+('字'*501)+'。'
    source=TechnicalSource.model_validate(raw); snapshot=source_snapshot(source); units=source_units(source)
    assert len(units[0]['text']) == 500
    assert ''.join(unit['text'] for unit in units) == raw['paragraphs'][0]['text']
    assert units[1]['start'] == 500 and units[1]['paragraph_id'] == 'p1'
    assert source_snapshot(TechnicalSource.model_validate(dict(reversed(list(raw.items())))))['source_hash'] == snapshot['source_hash']
    raw['coverage']='abstract'
    assert source_snapshot(TechnicalSource.model_validate(raw))['source_hash'] != snapshot['source_hash']


def test_source_rejects_blank_duplicate_and_oversize_without_truncation():
    raw=material(); raw['paragraphs']*=2
    with pytest.raises(ValidationError): TechnicalSource.model_validate(raw)
    raw=material(); raw['paragraphs'][0]['text']='x'*40001
    with pytest.raises(ValidationError): TechnicalSource.model_validate(raw)


@run_async
async def test_one_call_combines_paper_evidence_all_conditions_and_exact_quotes():
    requests=[]
    def handler(request):
        requests.append(json.loads(request.content)); return httpx.Response(200, json=envelope(selection()))
    result=await analyze_technical_source(TechnicalAnalysisRequest.model_validate(body()), Settings(api_key='test'), httpx.MockTransport(handler))
    assert len(requests)==1 and requests[0]['max_tokens']==4096 and requests[0]['thinking']=={'type':'disabled'}
    assert result['source_snapshot']['kind']=='paper'
    assert result['comparisons'][0]['citations'][0]['quote']=='太阳能驱动膜蒸馏可处理盐水。'
    assert result['technical_points'][0]['citations'][0]['source_id']=='doi:example'
    assert validate_analysis(result)==result


@run_async
async def test_unknown_citation_and_missing_condition_reject_once():
    calls=[]; bad=selection(); bad['technical_points'][0]['unit_ids']=['u999999']
    def handler(request): calls.append(1); return httpx.Response(200,json=envelope(bad))
    with pytest.raises(RetrievalError) as error:
        await analyze_technical_source(TechnicalAnalysisRequest.model_validate(body()),Settings(api_key='test'),httpx.MockTransport(handler))
    assert error.value.code=='invalid_technical_response' and len(calls)==1
    bad=selection(); bad['comparisons'][0]['condition_id']='c0002'
    with pytest.raises(RetrievalError):
        await analyze_technical_source(TechnicalAnalysisRequest.model_validate(body()),Settings(api_key='test'),httpx.MockTransport(handler))


@run_async
async def test_routes_revalidate_quotes_and_exclude_unrelated_without_paid_call():
    async def analyze(raw, level='direct'):
        return await analyze_technical_source(TechnicalAnalysisRequest.model_validate(body(raw)),Settings(api_key='test'),
            httpx.MockTransport(lambda request:httpx.Response(200,json=envelope(selection(level)))))
    first=await analyze(material()); second=await analyze(material('patent','CN-example'),'unrelated')
    request=dict(confirmed=True,need_context='盐水处理',conditions=body()['conditions'],analyses=[first,second])
    calls=[]
    def handler(req):
        calls.append(json.loads(req.content));return httpx.Response(200,json=envelope(dict(routes=[],no_route_reason='证据不足以形成路线。',open_questions=['先补充工况。'])))
    result=await build_technical_routes(TechnicalRoutesRequest.model_validate(request),Settings(api_key='test'),httpx.MockTransport(handler))
    assert len(calls)==1 and len(result['input_snapshot']['analyses'])==1
    assert result['input_snapshot']['excluded'][0]['source_id']=='CN-example'
    first['technical_points'][0]['citations'][0]['quote']='伪造'
    with pytest.raises(RetrievalError):
        await build_technical_routes(TechnicalRoutesRequest.model_validate(request),Settings(api_key='test'),httpx.MockTransport(handler))
    assert len(calls)==1


def test_model_request_json_bound_prevents_call_and_lone_surrogate_is_invalid():
    from app.technical_analysis import bounded_message
    with pytest.raises(RetrievalError) as error: bounded_message({'text':'字'*40001})
    assert error.value.code=='technical_input_limit'
    raw=material(); raw['paragraphs'][0]['text']='\ud800'
    with pytest.raises(ValidationError): TechnicalSource.model_validate(raw)


@run_async
async def test_eight_conditions_are_complete_in_original_order_and_explicit_limits_stay_separate():
    raw=body(); raw['conditions']=[dict(condition_id=f'c{i:04d}',text=f'合成条件{i}',category='constraint',requirement='mandatory') for i in range(1,9)]
    chosen=selection(); chosen['limitations']=[dict(text='原文明示温度尚待试验。',unit_ids=['u000002'])]
    chosen['inferences']=[dict(text='对现场工况的应用需验证。',unit_ids=['u000001'])]
    chosen['comparisons']=[dict(condition_id=c['condition_id'],status='insufficient',explanation='缺少该条件可比工况。',unit_ids=[],follow_up_question='请补具体工况。') for c in reversed(raw['conditions'])]
    result=await analyze_technical_source(TechnicalAnalysisRequest.model_validate(raw),Settings(api_key='test'),httpx.MockTransport(lambda r:httpx.Response(200,json=envelope(chosen))))
    assert [c['condition'] for c in result['comparisons']]==raw['conditions']
    assert result['limitations'][0]['citations'][0]['unit_id']=='u000002'
    assert result['inferences'][0]['text']=='对现场工况的应用需验证。'
    assert all(c['status']=='insufficient' and c['follow_up_question'] for c in result['comparisons'])

@run_async
async def test_empty_question_is_rejected_once_and_prompt_requires_json_null():
    from app.technical_analysis import SYSTEM_PROMPT
    assert 'consistent/conflict如无问题必须输出JSON null' in SYSTEM_PROMPT
    assert '严禁空字符串或纯空白' in SYSTEM_PROMPT
    bad=selection();bad['comparisons'][0]['follow_up_question']='';calls=[]
    def handler(request):calls.append(request);return httpx.Response(200,json=envelope(bad))
    with pytest.raises(RetrievalError) as error:
        await analyze_technical_source(TechnicalAnalysisRequest.model_validate(body()),Settings(api_key='test'),httpx.MockTransport(handler))
    assert len(calls)==1 and error.value.code=='invalid_technical_response'
    assert error.value.diagnostics['issues'][0]['path']=='comparisons[0].follow_up_question'

@run_async
async def test_over_three_selected_units_reject_once_and_prompt_explicitly_bounds_every_array():
    from app.technical_analysis import SYSTEM_PROMPT
    assert '每一个unit_ids数组最多3个且不能重复' in SYSTEM_PROMPT
    assert '每个comparisons.condition_id必须与输入的全部编号一一对应且恰好一次' in SYSTEM_PROMPT
    bad=selection();bad['technical_points'][0]['unit_ids']=['u000001','u000002','u000003','u000004'];calls=[]
    def handler(request):calls.append(request);return httpx.Response(200,json=envelope(bad))
    with pytest.raises(RetrievalError) as error:
        await analyze_technical_source(TechnicalAnalysisRequest.model_validate(body()),Settings(api_key='test'),httpx.MockTransport(handler))
    assert len(calls)==1 and error.value.code=='invalid_technical_response'
    assert error.value.diagnostics['issues'][0]['path']=='technical_points[0].unit_ids'

def test_route_prompt_lists_all_list_bounds_and_six_questions_are_not_repaired():
    from app.technical_routes import SYSTEM_PROMPT
    from app.candidate_routes_models import CandidateRoutesSelection
    from app.model_rejections import schema_rejection
    assert 'assumptions与gaps各0–5条' in SYSTEM_PROMPT
    assert 'open_questions最多5条' in SYSTEM_PROMPT
    with pytest.raises(ValidationError) as error:
        CandidateRoutesSelection.model_validate(dict(routes=[],no_route_reason='证据不足。',open_questions=['补资料。']*6))
    assert schema_rejection(error.value).diagnostics['issues'][0]['path']=='open_questions'
    with pytest.raises(ValidationError) as route_error:
        CandidateRoutesSelection.model_validate(dict(routes=[dict(route_id='r0001',title='合成路线',target_problem='合成问题',proposal='应用推断。',technical_basis=[dict(text='依据。',reference_ids=['e000001'])],assumptions=[],gaps=['缺口。']*6,verification_steps=['待验证。'])],no_route_reason=None,open_questions=[]))
    assert schema_rejection(route_error.value).diagnostics['issues'][0]['path']=='routes[0].gaps'

def test_route_prompt_requires_one_complete_json_object_and_string_steps():
    from app.technical_routes import SYSTEM_PROMPT
    assert 'verification_steps必须是字符串数组' in SYSTEM_PROMPT
    assert '只输出一个完整JSON对象' in SYSTEM_PROMPT


@run_async
async def test_sent_prompts_require_atomic_supported_claims_and_keep_missing_information_out_of_limitations():
    sent=[]
    def handler(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200,json=envelope(selection()))
    await analyze_technical_source(TechnicalAnalysisRequest.model_validate(body()),Settings(api_key='test'),httpx.MockTransport(handler))
    prompt=sent[0]['messages'][0]['content']
    assert '一个短小的单一主张' in prompt
    assert '所选片段必须覆盖本项全部主张' in prompt
    assert '缺失信息放open_questions或insufficient' in prompt
    assert '指标、单位、工况与仿真/实验范围' in prompt
    from app.technical_routes import SYSTEM_PROMPT as route_prompt
    assert '所选片段必须覆盖本项全部主张' in route_prompt
    assert '零丢包、亚毫秒' in route_prompt
