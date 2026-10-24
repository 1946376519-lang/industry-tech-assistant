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
