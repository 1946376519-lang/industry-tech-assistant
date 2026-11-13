"""Plan proposals must not silently replace the topic actually sent to BGE."""
from copy import deepcopy
from pathlib import Path

import pytest
from playwright.sync_api import expect
from test_patent_smart_browser import PLAN,install,export_record

pytestmark=pytest.mark.browser


def test_plan_keeps_manual_topic_actual_requests_full_conditions_and_safe_suggestion(page,app_server):
    with app_server(key=False) as (url,_):
        calls=install(page);proposal=deepcopy(PLAN)
        proposal['ranking_query']='<img src=x onerror=alert(1)> 预算5万元，停机2小时'
        def model(route):
            calls['plan'].append(route.request.post_data_json);route.fulfill(json=proposal)
        page.route('**/api/patents/plan',model)
        page.goto(url);page.locator('#problem').fill('改善车辆气动下压力')
        for i,text in enumerate(['预算5万元','本地部署','停机不超过2小时'],1):
            page.get_by_role('button',name='添加限制条件',exact=True).click()
            page.get_by_label(f'限制条件 {i}',exact=True).fill(text)
        topic='车辆气动下压力调节'
        page.get_by_label('专利匹配需求',exact=True).fill(topic)
        need=page.get_by_label('专利技术需求',exact=True).input_value()
        page.get_by_role('button',name='生成专利检索方案',exact=True).click()
        expect(page.get_by_label('专利查询词 1',exact=True)).to_have_value('下压力')
        expect(page.get_by_label('专利匹配需求',exact=True)).to_have_value(topic)
        expect(page.get_by_label('专利技术需求',exact=True)).to_have_value(need)
        expect(page.locator('#patent-smart-plan-ranking')).to_contain_text(proposal['ranking_query'])
        expect(page.locator('#patent-smart-plan-ranking')).to_contain_text('未自动应用')
        expect(page.locator('#patent-smart-plan-details img, #patent-smart-plan-details script')).to_have_count(0)
        assert len(calls['plan'])==1 and calls['search']==[] and calls['rank']==[]
        page.get_by_role('button',name='多路检索并排序',exact=True).click()
        expect(page.locator('#patent-smart-status')).to_contain_text('完成')
        assert calls['rank'] and all(r['ranking_query']==topic for r in calls['rank'])
        saved=export_record(page)
        assert saved['ranking_query']==topic and saved['plan_snapshot']['ranking_query']==proposal['ranking_query']
        assert saved['need_snapshot']==need and saved['demand_snapshot']['constraints'][0]['text']=='预算5万元'


def test_generated_plan_keeps_default_topic_following_card_problem_changes(page,app_server):
    with app_server(key=False) as (url,_):
        calls=install(page);page.goto(url)
        page.locator('#problem').fill('改善车辆气动下压力')
        page.get_by_role('button',name='生成专利检索方案',exact=True).click()
        expect(page.get_by_label('专利查询词 1',exact=True)).to_have_value('下压力')
        expect(page.get_by_label('专利匹配需求',exact=True)).to_have_value('改善车辆气动下压力')
        qa=Path(__file__).resolve().parents[1]/'outputs/ranking-topic-preservation-2026-10-24'
        qa.mkdir(parents=True,exist_ok=True)
        page.locator('#patent-smart-fields').screenshot(path=str(qa/'topic-preserved.png'))
        page.locator('#problem').fill('降低车辆气动阻力')
        expect(page.get_by_label('专利匹配需求',exact=True)).to_have_value('降低车辆气动阻力')
        page.get_by_label('专利匹配需求',exact=True).fill('人工确认的技术主题')
        page.locator('#problem').fill('另一技术问题')
        expect(page.get_by_label('专利匹配需求',exact=True)).to_have_value('人工确认的技术主题')
        assert len(calls['plan'])==1 and calls['rank']==[] and calls['search']==[]


def test_empty_topic_requires_explicit_input_without_automatically_adopting_model_suggestion(page,app_server):
    with app_server(key=False) as (url,_):
        calls=install(page);page.goto(url)
        page.get_by_label('专利技术需求',exact=True).fill('合成技术需求：车辆下压力，预算5万元。')
        page.get_by_role('button',name='生成专利检索方案',exact=True).click()
        expect(page.get_by_label('专利查询词 1',exact=True)).to_have_value('下压力')
        expect(page.get_by_label('专利匹配需求',exact=True)).to_have_value('')
        expect(page.locator('#patent-smart-status')).to_contain_text('匹配主题尚未填写')
        page.get_by_role('button',name='多路检索并排序',exact=True).click()
        expect(page.locator('#patent-smart-status')).to_contain_text('1–600')
        assert calls['search']==[] and calls['rank']==[]
        page.get_by_label('专利匹配需求',exact=True).fill('车辆气动下压力')
        page.get_by_role('button',name='多路检索并排序',exact=True).click()
        expect(page.locator('#patent-smart-status')).to_contain_text('完成')
        assert calls['rank'] and all(r['ranking_query']=='车辆气动下压力' for r in calls['rank'])


def test_chinese_topic_adoption_requires_click_and_preserves_old_scoring_snapshot(page,app_server):
    with app_server(key=False) as (url,_):
        calls=install(page);page.goto(url)
        topic=page.get_by_label('专利匹配需求',exact=True)
        topic.fill('vehicle aerodynamic downforce')
        page.get_by_label('专利技术需求',exact=True).fill('车辆下压力改进')
        page.get_by_role('button',name='生成专利检索方案',exact=True).click()
        expect(page.locator('#patent-smart-plan-ranking')).to_contain_text(PLAN['ranking_query'])
        expect(topic).to_have_value('vehicle aerodynamic downforce')
        page.get_by_role('button',name='多路检索并排序',exact=True).click()
        expect(page.locator('#patent-smart-status')).to_contain_text('完成')
        old=export_record(page)
        expect(page.locator('#patent-smart-language-note')).to_contain_text('跨语种')
        page.get_by_role('button',name='采用建议中文匹配主题',exact=True).click()
        expect(topic).to_have_value(PLAN['ranking_query'])
        expect(page.locator('#patent-smart-status')).to_contain_text('未重新评分')
        retained=export_record(page)
        assert {k:v for k,v in retained.items() if k!='exported_at'}=={k:v for k,v in old.items() if k!='exported_at'}
        expect(page.locator('#patent-smart-language-note')).to_contain_text('跨语种')
        page.get_by_role('button',name='多路检索并排序',exact=True).click()
        expect(page.locator('#patent-smart-status')).to_contain_text('完成')
        saved=export_record(page)
        assert saved['ranking_query']==PLAN['ranking_query']
        expect(page.locator('#patent-smart-language-note')).to_be_hidden()
        assert len(calls['plan'])==1


@pytest.mark.parametrize('change', ['need','demand'])
def test_topic_adoption_rejects_a_plan_after_its_demand_changes(page,app_server,change):
    with app_server(key=False) as (url,_):
        calls=install(page);page.goto(url)
        page.get_by_label('专利技术需求',exact=True).fill('车辆下压力改进')
        page.get_by_label('专利匹配需求',exact=True).fill('manual topic')
        page.get_by_role('button',name='生成专利检索方案',exact=True).click()
        expect(page.locator('#patent-smart-plan-ranking')).to_contain_text(PLAN['ranking_query'])
        if change=='need':
            page.get_by_label('专利技术需求',exact=True).fill('另一项人工需求')
        else:
            page.locator('#problem').fill('另一项技术问题')
        page.get_by_role('button',name='采用建议中文匹配主题',exact=True).click()
        expect(page.locator('#patent-smart-status')).to_contain_text('重新生成')
        expect(page.get_by_label('专利匹配需求',exact=True)).to_have_value('manual topic')
        assert len(calls['plan'])==1 and calls['search']==[] and calls['rank']==[]


def test_topic_adoption_rejects_an_english_only_proposal_without_extra_api_calls(page,app_server):
    with app_server(key=False) as (url,_):
        calls=install(page);proposal=deepcopy(PLAN);proposal['ranking_query']='vehicle downforce'
        def model(route):
            calls['plan'].append(route.request.post_data_json);route.fulfill(json=proposal)
        page.route('**/api/patents/plan',model)
        page.goto(url)
        page.get_by_label('专利技术需求',exact=True).fill('车辆下压力改进')
        page.get_by_label('专利匹配需求',exact=True).fill('已确认中文主题')
        page.get_by_role('button',name='生成专利检索方案',exact=True).click()
        expect(page.locator('#patent-smart-plan-ranking')).to_contain_text('vehicle downforce')
        page.get_by_role('button',name='采用建议中文匹配主题',exact=True).click()
        expect(page.locator('#patent-smart-status')).to_contain_text('中文')
        expect(page.get_by_label('专利匹配需求',exact=True)).to_have_value('已确认中文主题')
        assert len(calls['plan'])==1 and calls['search']==[] and calls['rank']==[]


def test_topic_adoption_is_disabled_while_model_work_is_in_flight(page,app_server):
    with app_server(key=False) as (url,_):
        calls=install(page);page.goto(url)
        page.get_by_label('专利技术需求',exact=True).fill('车辆下压力改进')
        page.get_by_role('button',name='生成专利检索方案',exact=True).click()
        adopt=page.get_by_role('button',name='采用建议中文匹配主题',exact=True)
        expect(adopt).to_be_enabled()
        pending=[]
        page.route('**/api/patents/plan',lambda route:pending.append(route))
        page.get_by_role('button',name='生成专利检索方案',exact=True).click()
        expect(adopt).to_be_disabled()
        expect(page.locator('#patent-smart-status')).to_contain_text('正在调用')
        assert pending
        pending[0].fulfill(json=PLAN)
        expect(adopt).to_be_enabled()
        assert calls['search']==[] and calls['rank']==[]
