"""Brief browser acceptance uses only synthetic sources and mocked model responses."""
import json
from pathlib import Path
import shutil
import subprocess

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
        expect(frame.locator('.brief-evidence .reference').first).to_be_hidden()
        frame.locator('a[href^="#ref-"]').first.click()
        expect(frame.locator('#ref-e000001')).to_be_visible()
        expect(frame.locator('.brief-evidence')).to_have_attribute('open','')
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


def test_standalone_collapsed_sources_reveal_on_reference_deeplink_and_print(page,tmp_path):
    root=Path(__file__).resolve().parents[1]
    code="""import {makeBriefFixture} from './tests/fixtures/brief-fixtures.mjs';
import {buildIndustryBrief,buildBriefExport,renderBriefHTML} from './app/static/industry-brief.mjs';
const {state,context}=await makeBriefFixture();const now='2026-10-24T14:30:00Z';
process.stdout.write(renderBriefHTML(buildBriefExport(buildIndustryBrief(state,context,now),state,context,now)));"""
    result=subprocess.run([shutil.which('node'),'--input-type=module','-e',code],cwd=root,
        capture_output=True,text=True,encoding='utf-8',timeout=15,check=True)
    html=tmp_path/'brief.html';html.write_text(result.stdout,encoding='utf-8')
    requests=[];page.on('request',lambda req:requests.append(req.url) if req.url.startswith(('https:','http:')) else None)
    page.goto(html.as_uri())
    folded=page.locator('.brief-evidence');target=page.locator('#ref-e000001')
    expect(target).to_be_hidden()
    page.locator('a[href="#ref-e000001"]').first.click()
    expect(target).to_be_visible();expect(folded).to_have_attribute('open','')
    folded.locator('summary').click();expect(target).to_be_hidden()
    page.emulate_media(media='print')
    expect(target).to_be_visible();expect(page.locator('.reference').last).to_be_visible()
    page.emulate_media(media='screen');expect(target).to_be_hidden()
    page.goto(html.as_uri()+'#ref-e000001')
    expect(target).to_be_visible();expect(folded).to_have_attribute('open','')
    expect(page.locator('script')).to_have_count(0)
    assert requests==[]


def test_real_archived_source_hints_are_separate_clickable_and_printable(page,tmp_path):
    root=Path(__file__).resolve().parents[1]
    code="""import {readFileSync} from 'node:fs';
import {renderBriefHTML} from './app/static/industry-brief.mjs';
const data=JSON.parse(readFileSync('docs/engineering/evidence/industry-brief-2026-10-24/real-brief.json','utf8'));
process.stdout.write(renderBriefHTML(data));"""
    result=subprocess.run([shutil.which('node'),'--input-type=module','-e',code],cwd=root,
        capture_output=True,text=True,encoding='utf-8',timeout=15,check=True)
    html=tmp_path/'review.html';html.write_text(result.stdout,encoding='utf-8')
    page.goto(html.as_uri());body=page.locator('body')
    expect(body).to_contain_text('路线横向对照')
    expect(body).to_contain_text('后续取证工作表')
    link=page.locator('a[href^="#ref-review-r0003-3-"]').last
    target=page.locator(link.get_attribute('href'))
    expect(target).to_be_hidden();link.click();expect(target).to_be_visible()
    expect(page.locator('.brief-evidence')).to_have_attribute('open','')
    expect(body).to_contain_text('非已采用技术依据')
    assert page.locator('.review-hint').filter(has_text='p0047').count()>=1
    page.locator('.brief-evidence>summary').click()
    page.emulate_media(media='print');expect(target).to_be_visible()
    page.emulate_media(media='screen');expect(target).to_be_hidden()
    page.set_viewport_size({'width':390,'height':844})
    assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
    expect(page.locator('script,img,iframe')).to_have_count(0)
