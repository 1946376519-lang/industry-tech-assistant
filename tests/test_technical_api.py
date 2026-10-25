import pytest
from fastapi.testclient import TestClient
import httpx
from app.config import Settings
from app.main import create_app

def source():
    return dict(source_id='paper:software-test',kind='paper',title='合成论文',origin_url='https://example.org/paper',
        provider='合成软件测试',retrieved_at='2026-10-25T00:00:00Z',coverage='full_text',paragraphs=[dict(id='p1',text='原文给出一种实验方法。')])

def test_registered_analysis_rejects_unconfigured_model_without_network():
    def forbidden(request):raise AssertionError('Unexpected API call')
    with TestClient(create_app(Settings(),transport=httpx.MockTransport(forbidden))) as client:
        response=client.post('/api/technical/analyze',json=dict(source=source(),confirmed=True,need_context='合成需求',
            conditions=[dict(condition_id='c0001',text='现场无供水',category='constraint',requirement='mandatory')]))
    assert response.status_code==503 and response.json()['error']['code']=='not_configured'

def test_registered_mixed_routes_rejects_empty_prerequisites():
    with TestClient(create_app(Settings())) as client:
        response=client.post('/api/technical/routes',json=dict(confirmed=True,need_context='合成需求',conditions=[],analyses=[]))
    assert response.status_code==422 and response.json()['error']['code']=='invalid_input'

@pytest.mark.parametrize('path',['/api/technical/analyze','/api/technical/routes'])
def test_generic_body_is_bounded_before_json_parse_or_api(path):
    def forbidden(request):raise AssertionError('Unexpected API call')
    with TestClient(create_app(Settings(api_key='synthetic-key'),transport=httpx.MockTransport(forbidden))) as client:
        response=client.post(path,content=b' '* (2*1024*1024+1),headers={'Content-Type':'application/json'})
    assert response.status_code==413 and '2MiB' in response.json()['error']['message']

def test_release_asset_prefix_versions_the_complete_relative_module_graph():
    import re
    from app.main import STATIC
    with TestClient(create_app(Settings())) as client:
        html=client.get('/').text
        path=re.search(r'type="module" src="([^"]+)"',html).group(1)
        assert path=='/assets/20261025-paper-recovery/app.mjs'
        entry=client.get(path)
        assert entry.status_code==200 and entry.content==(STATIC/'app.mjs').read_bytes()
        for module in ['project-storage.mjs','patent-smart.mjs','retrieval.mjs','technical-workspace.mjs','paper-recovery.mjs']:
            response=client.get('/assets/20261025-paper-recovery/'+module)
            assert response.status_code==200 and response.content==(STATIC/module).read_bytes()
