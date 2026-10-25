"""Strict internal flat selection; the frozen public route result stays at 1.0."""
import asyncio
from copy import deepcopy
from functools import wraps
import json
from pathlib import Path

import httpx
import pytest

from app.config import Settings
from app.candidate_routes_models import CandidateRoutesSelection
from app.paper_models import RetrievalError
from app.technical_routes import TechnicalRoutesRequest,build_technical_routes

FIXTURE=json.loads((Path(__file__).parent/'fixtures/technical-workspace-synthetic.json').read_text(encoding='utf-8'))


def run_async(function):
    @wraps(function)
    def wrapper(*args,**kwargs):
        return asyncio.run(function(*args,**kwargs))
    return wrapper


def flat():
    return dict(has_route=True,title='合成候选方向',target_problem='盐水处理',proposal='应用推断，仍须验证。',
                technical_basis=[dict(text='合成盐水处理依据。',reference_ids=['e000001'])],
                assumptions=[],gaps=['仍缺少现场记录。'],verification_steps=['核对工况和接口。'],
                no_route_reason=None,open_questions=['现场工况是什么？'])


def no_route():
    return dict(has_route=False,title=None,target_problem=None,proposal=None,technical_basis=[],
                assumptions=[],gaps=[],verification_steps=[],no_route_reason='目前不足以形成候选方向。',
                open_questions=['请补现场工况。'])


async def build(raw,requests):
    body=TechnicalRoutesRequest.model_validate(dict(confirmed=True,need_context=FIXTURE['routes']['input_snapshot']['need_context'],
        conditions=deepcopy(FIXTURE['routes']['input_snapshot']['conditions']),analyses=deepcopy(FIXTURE['analyses'])))
    def handler(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200,json=dict(model='mock-deepseek-flash',choices=[dict(finish_reason='stop',message=dict(content=raw if isinstance(raw,str) else json.dumps(raw,ensure_ascii=False)))]))
    return await build_technical_routes(body,Settings(api_key='test-only'),httpx.MockTransport(handler))


@run_async
async def test_flat_route_is_strictly_validated_then_persisted_as_legacy_selection_with_exact_quotes():
    sent=[];result=await build(flat(),sent)
    assert len(sent)==1 and result['schema_version']=='mixed-technical-routes/1.0'
    selected=result['model_selection'];assert set(selected)=={'routes','no_route_reason','open_questions'}
    assert selected['routes'][0]['route_id']=='r0001';assert len(selected['routes'])==1
    assert CandidateRoutesSelection.model_validate(selected).model_dump()==selected
    route=result['routes'][0]
    assert route['technical_basis'][0]['citations'][0]['quote']=='合成材料：😀膜蒸馏可处理盐水。'
    assert len(route['condition_comparisons'])==len(FIXTURE['routes']['input_snapshot']['conditions'])
    assert result['input_snapshot']['selected_analyses']==FIXTURE['analyses']
    prompt=sent[0]['messages'][0]['content']
    assert '平铺' in prompt and 'has_route' in prompt and '0至1条' in prompt
    assert 'verification_steps必须是字符串数组' in prompt
    assert '"routes":[' not in prompt


@run_async
async def test_flat_no_route_retains_reason_questions_and_empty_legacy_routes():
    sent=[];result=await build(no_route(),sent)
    assert len(sent)==1 and result['routes']==[]
    assert result['model_selection']==dict(routes=[],no_route_reason='目前不足以形成候选方向。',open_questions=['请补现场工况。'])
    assert result['no_route_reason']=='目前不足以形成候选方向。'


@pytest.mark.parametrize('field,value',[
    ('title','字'*81),('target_problem','字'*301),('proposal','字'*601),
    ('technical_basis',[dict(text='依据',reference_ids=['e000001'])]*6),
    ('technical_basis',[dict(text='依据',reference_ids=['e000001']*2)]),
    ('technical_basis',[dict(text='依据',reference_ids=['e000001','e000002','e000003','e000004'])]),
    ('technical_basis',[dict(text='依据',reference_ids=['e999999'])]),
    ('technical_basis',[dict(text='字'*301,reference_ids=['e000001'])]),
    ('assumptions',['前提']*6),('gaps',['缺口']*6),('verification_steps',[]),
    ('verification_steps',['验证']*6),('verification_steps',['字'*251]),
    ('verification_steps',[{'step':'不是字符串'}]),('open_questions',['问题']*6),
    ('title','   '),('has_route','true'),('no_route_reason','有路线不能同时给无路线原因。'),
    ('routes',[]),
])
@run_async
async def test_flat_route_rejects_invalid_fields_without_repairs_or_retry(field,value):
    raw=flat();raw[field]=value;sent=[]
    with pytest.raises(RetrievalError) as error:await build(raw,sent)
    assert error.value.code=='invalid_technical_response' and len(sent)==1


@pytest.mark.parametrize('field,value',[
    ('title','不允许有标题'),('target_problem','不允许有问题'),('proposal','不允许有建议'),
    ('technical_basis',[dict(text='依据',reference_ids=['e000001'])]),
    ('assumptions',['前提']),('gaps',['缺口']),('verification_steps',['验证']),
    ('no_route_reason',None),('open_questions',[]),
])
@run_async
async def test_flat_no_route_requires_null_texts_empty_route_arrays_reason_and_questions(field,value):
    raw=no_route();raw[field]=value;sent=[]
    with pytest.raises(RetrievalError) as error:await build(raw,sent)
    assert error.value.code=='invalid_technical_response' and len(sent)==1


@run_async
async def test_flat_free_text_total_keeps_the_existing_3000_character_limit():
    raw=flat();raw.update(title='字'*80,target_problem='字'*300,proposal='字'*600,
        technical_basis=[dict(text='字'*300,reference_ids=['e000001'])]*5,assumptions=['字'*200]*5)
    sent=[]
    with pytest.raises(RetrievalError) as error:await build(raw,sent)
    assert error.value.code=='invalid_technical_response' and len(sent)==1


@run_async
async def test_malformed_array_closure_is_still_rejected_instead_of_repaired():
    raw=json.dumps(flat(),ensure_ascii=False).replace('"核对工况和接口。"]','"核对工况和接口。"}')
    sent=[]
    with pytest.raises(RetrievalError) as error:await build(raw,sent)
    assert error.value.code=='invalid_technical_response' and len(sent)==1


@run_async
async def test_valid_legacy_routes_remain_an_explicit_compatible_format():
    raw=deepcopy(FIXTURE['routes']['model_selection']);sent=[];result=await build(raw,sent)
    assert len(sent)==1 and result['model_selection']==raw
    assert result['routes']==FIXTURE['routes']['routes']
