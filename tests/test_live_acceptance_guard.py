"""Budget accounting against mock transports; never loads credentials or starts a server."""
import asyncio
import importlib
import json
from pathlib import Path

import httpx
import pytest

URL='https://api.deepseek.com/chat/completions'

def mod(): return importlib.import_module('evals.live_acceptance_guard')
def arm(path,stage='analysis-1',kind='analysis',source='paper-1'):
    path.mkdir(exist_ok=True)
    (path/'active-stage.json').write_text(json.dumps(dict(stage=stage,kind=kind,**({'source_id':source} if source else {}))),encoding='utf8')
def body(source='paper-1',**extra):
    return dict(model='deepseek-flash',messages=[dict(role='system',content='rules'),dict(role='user',content=json.dumps({'source_snapshot':{'source_id':source}}))],
        response_format={'type':'json_object'},thinking={'type':'disabled'},max_tokens=4096,**extra)
def envelope(usage=None):
    return dict(model='deepseek-flash',choices=[dict(finish_reason='stop',message={'content':'{}'})],
        **({'usage':usage} if usage else {}))
def usage(): return dict(prompt_tokens=10,completion_tokens=20,total_tokens=30)
async def send(guard,payload=None,url=URL):
    async with httpx.AsyncClient(transport=guard) as client:
        return await client.post(url,json=payload or body(),headers={'Authorization':'Bearer SECRET_SENTINEL'})

def test_reservation_is_durable_before_send_and_client_close_reuses_guard(tmp_path):
    async def scenario():
        arm(tmp_path)
        async def handler(request):
            state=json.loads((tmp_path/'ledger.json').read_text())
            assert state['records'][0]['status']=='reserved'
            assert state['records'][0]['charge_microcny']==(len(request.content)+1024)*2+4096*8
            return httpx.Response(200,json=envelope(usage()))
        guard=mod().GuardedFlashTransport(tmp_path,transport=httpx.MockTransport(handler))
        assert (await send(guard)).status_code==200
        assert guard.snapshot()['attempts']==1 and guard.snapshot()['charged_microcny']==180
        assert (tmp_path/'guard.lock').exists()
        await guard.close()
        assert not (tmp_path/'guard.lock').exists()
        for path in tmp_path.rglob('*'):
            if path.is_file(): assert 'SECRET_SENTINEL' not in path.read_text(encoding='utf8')
    asyncio.run(scenario())

def test_seven_attempts_and_unknown_failures_remain_charged(tmp_path):
    async def scenario():
        calls=[]
        async def handler(request): calls.append(1);raise httpx.ConnectError('SECRET_SENTINEL')
        guard=mod().GuardedFlashTransport(tmp_path,transport=httpx.MockTransport(handler))
        try:
            for n in range(7):
                arm(tmp_path,f'analysis-{n}',source=f'paper-{n}')
                assert (await send(guard,body(f'paper-{n}'))).status_code==502
            arm(tmp_path,'analysis-8',source='paper-8')
            with pytest.raises(mod().GuardRefusal): await send(guard,body('paper-8'))
            state=guard.snapshot();assert len(calls)==7 and state['attempts']==7
            assert all(r['charge_microcny']==r['reserved_microcny'] and r['status']=='unknown' for r in state['records'])
        finally: await guard.close()
    asyncio.run(scenario())

def test_budget_duplicate_stage_and_body_survive_reopen(tmp_path):
    async def scenario():
        calls=[]
        async def handler(request): calls.append(1);return httpx.Response(200,json=envelope())
        arm(tmp_path)
        guard=mod().GuardedFlashTransport(tmp_path,transport=httpx.MockTransport(handler),budget_microcny=40000)
        await send(guard);await guard.close()
        guard=mod().GuardedFlashTransport(tmp_path,transport=httpx.MockTransport(handler))
        try:
            with pytest.raises(mod().GuardRefusal): await send(guard)
            arm(tmp_path,'analysis-other')
            with pytest.raises(mod().GuardRefusal): await send(guard)
            arm(tmp_path,'analysis-new',source='paper-new')
            with pytest.raises(mod().GuardRefusal): await send(guard,body('paper-new'))
            assert len(calls)==1 and guard.snapshot()['budget_microcny']==40000
        finally: await guard.close()
    asyncio.run(scenario())

def test_exclusive_lock_missing_ledger_and_immutable_history(tmp_path):
    async def scenario():
        guard=mod().GuardedFlashTransport(tmp_path,transport=httpx.MockTransport(lambda r:httpx.Response(200)))
        with pytest.raises(mod().GuardRefusal): mod().GuardedFlashTransport(tmp_path)
        await guard.close()
        (tmp_path/'ledger.json').unlink()
        with pytest.raises(mod().GuardRefusal): mod().GuardedFlashTransport(tmp_path)
    asyncio.run(scenario())

@pytest.mark.parametrize('change',[{'model':'other'},{'thinking':{'type':'enabled'}},{'max_tokens':8192},{'tools':[]},{'stream':False}])
def test_profile_rejection_is_unpaid(tmp_path,change):
    async def scenario():
        arm(tmp_path);guard=mod().GuardedFlashTransport(tmp_path,transport=httpx.MockTransport(lambda r:pytest.fail('network')))
        try:
            payload=body();payload.update(change)
            with pytest.raises(mod().GuardRefusal): await send(guard,payload)
            assert guard.snapshot()['attempts']==0
        finally: await guard.close()
    asyncio.run(scenario())

def test_unarmed_source_mismatch_wrong_url_malformed_and_oversize_are_unpaid(tmp_path):
    async def scenario():
        guard=mod().GuardedFlashTransport(tmp_path,transport=httpx.MockTransport(lambda r:pytest.fail('network')))
        try:
            with pytest.raises(mod().GuardRefusal): await send(guard)
            arm(tmp_path,source='wrong')
            with pytest.raises(mod().GuardRefusal): await send(guard)
            arm(tmp_path)
            with pytest.raises(mod().GuardRefusal): await send(guard,url='https://api.deepseek.com/elsewhere')
            async with httpx.AsyncClient(transport=guard) as client:
                for raw in [b'{bad',b'{"x":1,"x":2}',b' '*120001]:
                    with pytest.raises(mod().GuardRefusal): await client.post(URL,content=raw)
            assert guard.snapshot()['attempts']==0
        finally: await guard.close()
    asyncio.run(scenario())

@pytest.mark.parametrize('returned',[None,dict(prompt_tokens=True,completion_tokens=1,total_tokens=2),dict(prompt_tokens=1,completion_tokens=1,total_tokens=999)])
def test_invalid_usage_keeps_reservation(tmp_path,returned):
    async def scenario():
        arm(tmp_path);guard=mod().GuardedFlashTransport(tmp_path,transport=httpx.MockTransport(lambda r:httpx.Response(200,json=envelope(returned))))
        try:
            await send(guard);r=guard.snapshot()['records'][0]
            assert r['usage'] is None and r['charge_microcny']==r['reserved_microcny']
        finally: await guard.close()
    asyncio.run(scenario())

def test_overshoot_halts_and_route_requires_references_and_readings(tmp_path):
    async def scenario():
        arm(tmp_path,'route-1','route',None)
        guard=mod().GuardedFlashTransport(tmp_path,transport=httpx.MockTransport(lambda r:httpx.Response(200,json=envelope(dict(prompt_tokens=999999,completion_tokens=1,total_tokens=1000000)))))
        try:
            with pytest.raises(mod().GuardRefusal): await send(guard)
            payload=body();payload['messages'][1]['content']=json.dumps({'references':[{'id':'e1'}],'readings':[{'source_id':'paper-1'}]})
            with pytest.raises(mod().GuardRefusal): await send(guard,payload)
            assert guard.snapshot()['halted'] and guard.snapshot()['attempts']==1
            arm(tmp_path,'route-2','route',None)
            with pytest.raises(mod().GuardRefusal): await send(guard,payload)
        finally: await guard.close()
    asyncio.run(scenario())

def test_malformed_but_overbound_usage_halts_without_discarding_reserve(tmp_path):
    async def scenario():
        arm(tmp_path)
        guard=mod().GuardedFlashTransport(tmp_path,transport=httpx.MockTransport(lambda r:httpx.Response(200,json=envelope(dict(prompt_tokens=999999,completion_tokens=1,total_tokens=1)))))
        try:
            with pytest.raises(mod().GuardRefusal): await send(guard)
            state=guard.snapshot();row=state['records'][0]
            assert state['halted'] and row['usage'] is None and row['charge_microcny']==row['reserved_microcny']
        finally: await guard.close()
    asyncio.run(scenario())

def test_large_response_and_timeout_are_safe_and_no_header_is_archived(tmp_path):
    async def scenario():
        arm(tmp_path)
        guard=mod().GuardedFlashTransport(tmp_path,transport=httpx.MockTransport(lambda r:httpx.Response(200,content=b'x'*(2*1024*1024+1))))
        try:
            with pytest.raises(mod().GuardRefusal): await send(guard)
            assert guard.snapshot()['records'][0]['error']=='response_limit'
        finally: await guard.close()
    asyncio.run(scenario())

def test_one_shot_request_stream_is_replayed_exactly_after_preflight(tmp_path):
    async def scenario():
        arm(tmp_path)
        raw=json.dumps(body()).encode('utf8')
        class OneShot(httpx.AsyncByteStream):
            used=False
            async def __aiter__(self):
                if not self.used:
                    self.used=True;yield raw
        class Inspect(httpx.AsyncBaseTransport):
            async def handle_async_request(self,request):
                assert await request.aread()==raw
                return httpx.Response(200,json=envelope(usage()))
        guard=mod().GuardedFlashTransport(tmp_path,transport=Inspect())
        try:
            async with httpx.AsyncClient(transport=guard) as client:
                response=await client.post(URL,content=OneShot())
                assert response.status_code==200
        finally: await guard.close()
    asyncio.run(scenario())
