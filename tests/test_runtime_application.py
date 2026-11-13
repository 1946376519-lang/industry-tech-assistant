"""Production assembly is checked separately from the budget transport unit tests."""
import json
from types import SimpleNamespace

import httpx
from fastapi.testclient import TestClient

import app.main as main
from app.config import Settings


def test_runtime_off_status_does_not_call_or_construct_provider(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('Provider protection must not initialize for direct mock Settings')
    monkeypatch.setattr(main, 'create_runtime_protection', forbidden, raising=False)
    with TestClient(main.create_app(Settings())) as client:
        response=client.get('/api/model-usage')
    assert response.status_code==200 and response.json()['enabled'] is False


def test_runtime_wraps_the_shared_paid_transport_and_closes_only_at_shutdown(monkeypatch):
    provider_calls=[]
    def provider(request):
        provider_calls.append(request)
        content=dict(problem='减少噪声',goals=[],contexts=[],existing_conditions=[],constraints=[],open_questions=[])
        return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps(content)},'finish_reason':'stop'}]})
    delegate=httpx.MockTransport(provider)
    class Protected(httpx.AsyncBaseTransport):
        closed=False
        calls=0
        async def handle_async_request(self,request):
            self.calls+=1
            return await delegate.handle_async_request(request)
        async def aclose(self):
            pass
        async def close(self):
            self.closed=True
        async def snapshot(self):
            return {'attempts':self.calls,'estimated_cost_cny':'0.00'}
    protected=Protected();factories=[]
    def factory(settings,transport=None):
        factories.append((settings,transport));return protected
    monkeypatch.setattr(main,'create_runtime_protection',factory,raising=False)
    settings=SimpleNamespace(api_key='synthetic-key',model='deepseek-flash',base_url='https://api.deepseek.com',
        reranker_base_url='http://127.0.0.1:8765',configured=True,runtime_protection_enabled=True)
    with TestClient(main.create_app(settings,transport=delegate)) as client:
        assert client.post('/api/demand-cards',json={'text':'降低噪声'}).status_code==200
        assert protected.calls==1 and not protected.closed
        status=client.get('/api/model-usage')
        assert status.status_code==200 and status.json()=={'enabled':True,'attempts':1,'estimated_cost_cny':'0.00'}
        assert len(provider_calls)==1 and len(factories)==1
    assert protected.closed and factories[0][1] is delegate
