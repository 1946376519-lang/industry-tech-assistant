"""Synthetic browser flows; no external model, source, or reranker requests."""
import json
from pathlib import Path

from playwright.sync_api import expect
import pytest

from app.candidate_routes import prepare_routes,expand_routes,SCHEMA,SCOPE_NOTE
from app.candidate_routes_models import CandidateRoutesInput
from test_candidate_routes import selection
from test_multi_patent_browser import install_multi,prepare_multi,choose_common

pytestmark=pytest.mark.browser


def install_routes(page):
    calls=install_multi(page);calls['routes']=[]
    def handler(route):
        body=route.request.post_data_json;calls['routes'].append(body)
        prepared=prepare_routes(CandidateRoutesInput.model_validate(body));ids=[r['reference_id'] for r in prepared['reference_registry'][:2]]
        picked=selection(ids)
        route.fulfill(json=dict(schema_version=SCHEMA,input_snapshot=prepared['input_snapshot'],reference_registry=prepared['reference_registry'],
            model_selection=picked,routes=expand_routes(picked,prepared),no_route_reason=picked['no_route_reason'],open_questions=picked['open_questions'],
            model='synthetic-flash',provider_response_model=None,generated_at='2026-10-24T01:04:00Z',usage=None,usage_status='unknown',scope_note=SCOPE_NOTE))
    page.route('**/api/patents/routes',handler)
    return calls


def prepare_routes_page(page,comparisons=3):
    multi=prepare_multi(page,comparisons=comparisons);choose_common(multi)
    multi.get_by_role('button',name='整理多份证据对照',exact=True).click()
    expect(multi.locator('.multi-matrix')).to_be_visible()
    return page.locator('#candidate-routes-panel')


def download(page,panel):
    with page.expect_download() as event:panel.get_by_role('button',name='下载候选路线记录',exact=True).click()
    return json.loads(event.value.path().read_text(encoding='utf-8'))


def test_routes_confirm_generate_adopt_sources_conditions_and_download(page,app_server):
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    with app_server(key=False) as (url,_):
        calls=install_routes(page);page.goto(url);panel=prepare_routes_page(page)
        expect(panel.get_by_role('button',name='生成候选技术路线',exact=True)).to_be_disabled()
        panel.get_by_label('我已核对本次需求、证据范围与共同条件',exact=True).check()
        panel.get_by_role('button',name='生成候选技术路线',exact=True).click()
        expect(panel.locator('.routes-pending')).to_be_visible()
        expect(panel.locator('.routes-current')).to_have_count(0)
        expect(panel).to_contain_text('跨材料应用推断')
        expect(panel).to_contain_text('条件冲突')
        expect(panel).to_contain_text('信息不足')
        ref=panel.locator('.routes-pending .route-basis .patent-evidence-citation').first
        ref.locator('summary').click();expect(ref.locator('mark')).to_have_text('重复。')
        panel.get_by_role('button',name='采用这份路线稿',exact=True).click()
        expect(panel.locator('.routes-current')).to_be_visible()
        data=download(page,panel)
        assert data['current']['stale'] is False and data['pending'] is None
        assert len(data['current']['result']['routes'][0]['condition_comparisons'])==3
        assert len(calls['routes'])==1
        assert 'review_notes' not in json.dumps(calls['routes'][0])
        Path('outputs/candidate-routes-2026-10-24').mkdir(parents=True,exist_ok=True)
        Path('outputs/candidate-routes-2026-10-24/synthetic-export.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
        for width,name in [(1440,'desktop'),(390,'mobile')]:
            page.set_viewport_size(dict(width=width,height=1000));panel.scroll_into_view_if_needed()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            panel.screenshot(path=f'outputs/candidate-routes-2026-10-24/{name}.png')
        assert errors==[]


def test_routes_exclusion_failure_and_stale_export_keep_old_snapshot(page,app_server):
    with app_server(key=False) as (url,_):
        calls=install_routes(page);page.goto(url);panel=prepare_routes_page(page,comparisons=2)
        expect(panel).to_contain_text('排除')
        expect(panel).to_contain_text('尚无采用的单件条件对照')
        panel.get_by_label('我已核对本次需求、证据范围与共同条件',exact=True).check()
        panel.get_by_role('button',name='生成候选技术路线',exact=True).click()
        expect(panel.locator('.routes-pending')).to_be_visible()
        panel.get_by_role('button',name='采用这份路线稿',exact=True).click()
        original=download(page,panel)
        page.route('**/api/patents/routes',lambda route:route.fulfill(status=503,json={'error':{'message':'模拟网络失败'}}))
        panel.get_by_label('我已核对本次需求、证据范围与共同条件',exact=True).check()
        panel.get_by_role('button',name='生成候选技术路线',exact=True).click()
        expect(panel).to_contain_text('模拟网络失败')
        expect(panel.locator('.routes-current')).to_be_visible()
        assert download(page,panel)['current']['result']==original['current']['result']
        page.locator('#problem').fill('新的企业问题')
        expect(panel).to_contain_text('需重新生成')
        data=download(page,panel)
        assert data['current']['stale'] is True
        assert data['current']['result']==original['current']['result']
        assert len(calls['routes'][0]['materials'])==2 and len(calls['routes'][0]['excluded'])==1


def test_routes_long_notes_are_preserved_visibly_until_valid_download(page,app_server):
    with app_server(key=False) as (url,_):
        install_routes(page);page.goto(url);panel=prepare_routes_page(page)
        panel.get_by_label('我已核对本次需求、证据范围与共同条件',exact=True).check()
        panel.get_by_role('button',name='生成候选技术路线',exact=True).click()
        expect(panel.locator('.routes-pending')).to_be_visible()
        panel.get_by_role('button',name='采用这份路线稿',exact=True).click()
        notes=panel.get_by_label('路线人工备注',exact=True);notes.fill('长'*4001)
        expect(panel.locator('.routes-notes-error')).to_contain_text('4000')
        panel.get_by_role('button',name='下载候选路线记录',exact=True).click()
        expect(notes).to_have_value('长'*4001)
        expect(panel.locator('.routes-error')).to_contain_text('4000')
        notes.fill('😀'*4000)
        data=download(page,panel)
        assert data['review_notes']=='😀'*4000
