"""Actual app boundaries use a fixed source fixture and mocked model transport."""
import json

from fastapi.testclient import TestClient
import httpx
import pytest

from app.config import Settings
from app.main import create_app
from test_candidate_routes import route_input,selection,sized_route_input


def test_route_api_single_call_no_source_refresh_and_exact_response():
    calls=[]
    def model(request):
        calls.append(json.loads(request.content))
        return httpx.Response(200,json=dict(model='synthetic-flash',usage=dict(prompt_tokens=10,completion_tokens=5,total_tokens=15),
            choices=[dict(finish_reason='stop',message=dict(content=json.dumps(selection(['e000001','e000002']),ensure_ascii=False)))]))
    def forbidden(request): raise AssertionError('No CNIPA refresh in frozen route generation')
    with TestClient(create_app(Settings(api_key='synthetic-key'),transport=httpx.MockTransport(model),cnipa_transport=httpx.MockTransport(forbidden))) as client:
        response=client.post('/api/patents/routes',json=route_input())
    assert response.status_code==200,response.text
    data=response.json()
    assert len(calls)==1 and calls[0]['max_tokens']==4096
    assert data['input_snapshot']==route_input()
    assert data['routes'][0]['mandatory_conflict'] is True
    assert data['usage']['total_tokens']==15 and data['usage_status']=='reported'
    assert '快照' in data['scope_note']
    assert 'source_snapshot' not in json.loads(calls[0]['messages'][1]['content'])


@pytest.mark.parametrize('count',[1,2,3,5])
def test_small_route_input_reaches_one_mocked_generation_with_full_conditions(count):
    value=sized_route_input(count)
    calls=[]
    def model(request):
        calls.append(json.loads(request.content))
        return httpx.Response(200,json=dict(choices=[dict(finish_reason='stop',message=dict(content=json.dumps(selection())))]))
    def forbidden(request):raise AssertionError('Small frozen sets must not refresh sources')
    with TestClient(create_app(Settings(api_key='synthetic-key'),transport=httpx.MockTransport(model),cnipa_transport=httpx.MockTransport(forbidden))) as client:
        response=client.post('/api/patents/routes',json=value)
    assert response.status_code==200,response.text
    data=response.json();assert len(calls)==1
    assert data['input_snapshot']==value
    assert data['routes'][0]['kind']=='application_inference'
    assert len(data['routes'][0]['condition_comparisons'])==len(value['conditions'])


@pytest.mark.parametrize('count',[0,6])
def test_out_of_bounds_selection_never_calls_model(count):
    value=sized_route_input(min(count,5))
    if count==6:
        value['selected_ids'].append('CN105835965A')
        value['excluded']=[dict(publication_number='CN105835965A',title='第六件材料',availability='missing_comparison',reasons=['尚未生成'])]
    def forbidden(request):raise AssertionError('Out-of-bounds selection must not call model')
    with TestClient(create_app(Settings(api_key='synthetic-key'),transport=httpx.MockTransport(forbidden))) as client:
        response=client.post('/api/patents/routes',json=value)
    assert response.status_code==422,response.text


@pytest.mark.parametrize('change',[lambda v:v.update(confirmed=False),lambda v:v.update(api_key='bad'),
    lambda v:v.update(materials=[]),lambda v:v['materials'][0].update(source_hash='0'*64)])
def test_bad_route_input_never_calls_model(change):
    value=route_input();change(value);calls=[]
    def forbidden(request):calls.append(request);raise AssertionError('Invalid input must not call model')
    with TestClient(create_app(Settings(api_key='synthetic-key'),transport=httpx.MockTransport(forbidden))) as client:
        response=client.post('/api/patents/routes',json=value)
    assert response.status_code in (409,422),response.text
    assert not calls


@pytest.mark.parametrize('code,expected',[(401,'provider_auth'),(402,'insufficient_balance'),(429,'rate_limited'),(500,'invalid_routes_response')])
def test_model_errors_are_distinct_and_never_retry(code,expected):
    calls=[]
    def model(request):calls.append(1);return httpx.Response(code,text='SECRET_UPSTREAM_DETAIL')
    with TestClient(create_app(Settings(api_key='synthetic-key'),transport=httpx.MockTransport(model))) as client:
        response=client.post('/api/patents/routes',json=route_input())
    assert response.json()['error']['code']==expected
    assert len(calls)==1 and 'SECRET' not in response.text


def test_unknown_reference_is_not_accepted_and_usage_not_fabricated():
    def model(request):return httpx.Response(200,json=dict(choices=[dict(finish_reason='stop',message=dict(content=json.dumps(selection(['e999999']))))]))
    with TestClient(create_app(Settings(api_key='synthetic-key'),transport=httpx.MockTransport(model))) as client:
        response=client.post('/api/patents/routes',json=route_input())
    assert response.json()['error']['code']=='invalid_routes_response'


def test_request_body_limit_applies_before_provider_call():
    def forbidden(request):raise AssertionError('Too large request must not call model')
    with TestClient(create_app(Settings(api_key='synthetic-key'),transport=httpx.MockTransport(forbidden))) as client:
        response=client.post('/api/patents/routes',content=b' '* (2*1024*1024+1),headers={'Content-Type':'application/json'})
    assert response.status_code==413 and response.json()['error']['code']=='route_input_limit'


@pytest.mark.parametrize('choice',[None,'bad-choice',7])
def test_malformed_choice_becomes_safe_invalid_response_after_one_call(choice):
    calls=[]
    def model(request):calls.append(1);return httpx.Response(200,json={'choices':[choice]})
    with TestClient(create_app(Settings(api_key='synthetic-key'),transport=httpx.MockTransport(model))) as client:
        response=client.post('/api/patents/routes',json=route_input())
    assert response.json()['error']['code']=='invalid_routes_response'
    assert '请求已发生' in response.json()['error']['message'] and len(calls)==1
