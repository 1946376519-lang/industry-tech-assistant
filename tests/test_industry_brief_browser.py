"""Brief browser acceptance uses only synthetic sources and mocked model responses."""
import json

import pytest
from playwright.sync_api import expect

from test_candidate_routes_browser import install_routes,prepare_routes_page

pytestmark=pytest.mark.browser


def prepare_adopted(page,url):
    calls=install_routes(page);page.goto(url);routes=prepare_routes_page(page)
    routes.get_by_label('我已核对本次需求、证据范围与共同条件',exact=True).check()
    routes.get_by_role('button',name='生成候选技术路线',exact=True).click()
    expect(routes.locator('.routes-pending')).to_be_visible()
    return calls,routes,page.locator('#industry-brief-panel')


def download_brief(page,panel,name):
    with page.expect_download() as event:panel.get_by_role('button',name=name,exact=True).click()
    return event.value.path().read_text(encoding='utf-8')


def test_adopted_brief_preview_download_stale_and_no_extra_model_calls(page,app_server):
    with app_server(key=False) as (url,_):
        calls,routes,panel=prepare_adopted(page,url)
        expect(panel.get_by_role('button',name='整理产业技术简报',exact=True)).to_be_disabled()
        routes.get_by_role('button',name='采用这份路线稿',exact=True).click()
        panel.get_by_role('button',name='整理产业技术简报',exact=True).click()
        frame=page.frame_locator('#industry-brief-preview')
        expect(frame.get_by_role('heading',name='产业技术简报',exact=True)).to_be_visible()
        expect(frame.locator('body')).to_contain_text('条件冲突')
        expect(frame.locator('body')).to_contain_text('信息不足')
        frame.locator('a[href^="#ref-"]').first.click()
        expect(frame.locator('#ref-e000001')).to_be_visible()
        data=json.loads(download_brief(page,panel,'下载简报JSON'))
        html=download_brief(page,panel,'下载简报HTML')
        assert data['schema_version']=='industry-technical-brief/1.0' and data['stale'] is False
        assert data['document']['new_model_calls']==0 and '完整企业条件对照' in html
        assert len(calls['routes'])==1 and len(calls['evidence'])==3 and len(calls['comparison'])==3
        routes.get_by_label('路线人工备注',exact=True).fill('长'*4001)
        expect(panel.get_by_role('button',name='整理产业技术简报',exact=True)).to_be_disabled()
        expect(panel.get_by_role('button',name='下载简报JSON',exact=True)).to_be_enabled()
        assert json.loads(download_brief(page,panel,'下载简报JSON'))['document']['review_notes']==''
        expect(page.frame_locator('#industry-brief-preview').get_by_role('heading',name='产业技术简报',exact=True)).to_be_visible()
        routes.get_by_label('路线人工备注',exact=True).fill('新备注尚未写入旧简报')
        expect(panel.locator('.brief-stale')).to_contain_text('需重新整理')
        old=json.loads(download_brief(page,panel,'下载简报JSON'))
        assert old['stale'] is True and old['document']['review_notes']==''
        panel.get_by_role('button',name='整理产业技术简报',exact=True).click()
        assert json.loads(download_brief(page,panel,'下载简报JSON'))['document']['review_notes']=='新备注尚未写入旧简报'
        page.locator('#problem').fill('新企业问题')
        expect(panel.locator('.brief-stale')).to_contain_text('需重新整理')
        expect(panel.get_by_role('button',name='整理产业技术简报',exact=True)).to_be_disabled()
        assert len(calls['routes'])==1


def test_brief_html_injection_is_literal_and_print_control_uses_preview(page,app_server):
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    with app_server(key=False) as (url,_):
        calls,routes,panel=prepare_adopted(page,url)
        routes.get_by_role('button',name='采用这份路线稿',exact=True).click()
        attack='<script>throw Error("injected")</script><img src=x onerror=alert(1)>'
        routes.get_by_label('路线人工备注',exact=True).fill(attack)
        panel.get_by_role('button',name='整理产业技术简报',exact=True).click()
        frame=page.frame_locator('#industry-brief-preview')
        expect(frame.locator('body')).to_contain_text(attack)
        expect(frame.locator('script,img')).to_have_count(0)
        page.evaluate("document.querySelector('#industry-brief-preview').contentWindow.print=()=>{document.body.dataset.briefPrinted='yes'}")
        panel.get_by_role('button',name='打印/另存PDF',exact=True).click()
        expect(page.locator('body')).to_have_attribute('data-brief-printed','yes')
        page.set_viewport_size({'width':390,'height':844})
        assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
        assert len(calls['routes'])==1 and errors==[]
