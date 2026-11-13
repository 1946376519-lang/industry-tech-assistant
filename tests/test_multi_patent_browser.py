"""Multi-patent UI acceptance: synthetic sources and mocked HTTP boundaries only."""
import hashlib
import json
from pathlib import Path

import pytest
from playwright.sync_api import expect

from app.evidence_units import build_source_units
from test_patent_browser import patent, result
from test_patent_smart_browser import install as install_smart, make_plan

pytestmark = pytest.mark.browser
PUBS = [f'CN{100000000+i}A' for i in range(3)]


def install_multi(page):
    calls = install_smart(page)
    calls.update(evidence=[], comparison=[])
    sources = {}

    def search(route):
        body = route.request.post_data_json
        calls['search'].append(body)
        rows = [patent(i, body['page'], title=f'合成专利 {i}') for i in range(3)]
        data = result(body, rows)
        data.update(upstream_count=3, reported_total=3, reported_pages=1, has_next=False)
        route.fulfill(json=data)

    def fulltext(route):
        body = route.request.post_data_json
        calls['fulltext'].append(body)
        source = dict(**body, provider='CNIPA重点产业专利信息服务平台',
            source_url='https://chinaip.cnipa.gov.cn/chinaip/index.html', retrieved_at='2026-10-23T01:00:00Z',
            title=f'合成专利 {PUBS.index(body["publication_number"])}', status='partial',
            claims=[dict(id='cl0001', number='1', text='😀首句；重复。重复。')],
            description=[], missing_sections=['description'], warnings=['本次未获取说明书'])
        sources[body['publication_number']] = source
        route.fulfill(json=source)

    def material(body):
        source = sources[body['publication_number']].copy()
        manifest = {k: source[k] for k in ('publication_number','title','status','claims','description')}
        source['source_hash'] = hashlib.sha256(json.dumps(manifest, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
        assert source['source_hash'] == body['expected_source_hash']
        units = build_source_units(source)
        unit = units[2]
        ref = dict(unit_id=unit['unit_id'], section=unit['section'], paragraph_id=unit['paragraph_id'], quote=unit['text'])
        scope = dict(missing_sections=source['missing_sections'], unverified_materials=['附图','PDF','法律状态','工程试验'], warnings=source['warnings'])
        common = dict(publication_number=body['publication_number'], title=source['title'], model='synthetic-flash',
            generated_at='2026-10-23T01:02:00Z', source_snapshot=source, source_units=units,
            citation_method='source-unit-selection/1.0', acquisition_scope=scope,
            usage=dict(prompt_tokens=10,completion_tokens=5,total_tokens=15), scope_note='合成软件演示，不是产业效果。')
        return common, ref

    def evidence(route):
        body = route.request.post_data_json
        calls['evidence'].append(body)
        common, ref = material(body)
        route.fulfill(json=dict(**common, schema_version='patent-evidence-card/1.1',
            need_snapshot=body['need_snapshot'], ranking_query=body['ranking_query'],
            model_draft=dict(technical_points=[dict(text='原文结构说明',citations=[ref])], conditions=[], limitations=[], inferences=[],
                relevance=dict(level='unclear',text='待核对',citations=[]), open_questions=['需测量工况']),
            citation_check=dict(status='matched',citation_count=1)))

    def comparison(route):
        body = route.request.post_data_json
        calls['comparison'].append(body)
        common, ref = material(body)
        selections, rows = [], []
        for i, condition in enumerate(body['conditions']):
            status = ('consistent','conflict','insufficient')[i % 3]
            refs = [] if status == 'insufficient' else [ref]
            question = '还需要哪些工况数据？' if status == 'insufficient' else None
            selections.append(dict(condition_id=condition['condition_id'],status=status,explanation=f'合成判断{i}',
                                   unit_ids=[r['unit_id'] for r in refs],follow_up_question=question))
            rows.append(dict(condition=condition,status=status,explanation=f'合成判断{i}',citations=refs,follow_up_question=question))
        route.fulfill(json=dict(**common,schema_version='patent-condition-comparison/1.0',provider_response_model=None,
            need_context=body['need_context'],conditions=body['conditions'],model_selection=dict(comparisons=selections),comparisons=rows,
            citation_check=dict(status='matched',citation_count=sum(len(row['citations']) for row in rows)),usage_status='reported'))

    for endpoint, handler in [('search',search),('fulltext',fulltext),('evidence',evidence),('comparison',comparison)]:
        page.route(f'**/api/patents/{endpoint}',handler)
    return calls


def prepare_multi(page, comparisons=3):
    page.locator('#problem').fill('降低电机温度')
    for i in range(3):
        page.get_by_role('button',name='添加限制条件',exact=True).click()
        page.get_by_label(f'限制条件 {i+1}',exact=True).fill(f'企业条件{i+1}')
    make_plan(page)
    page.get_by_role('button',name='多路检索并排序',exact=True).click()
    expect(page.locator('#patent-smart-list .patent-smart-card')).to_have_count(3)
    for i,pub in enumerate(PUBS):
        card=page.locator(f'.patent-smart-card[data-publication="{pub}"]')
        card.locator(':scope > .result-disclosure > summary').click()
        card.get_by_role('button',name='读取中文全文',exact=True).click()
        card.get_by_role('button',name='生成专利证据卡',exact=True).click()
        expect(card.locator('.patent-evidence-current')).to_be_visible()
        if i < comparisons:
            panel=card.locator('.patent-comparison-panel')
            panel.locator(':scope > summary').click()
            panel.get_by_role('button',name='从当前需求卡整理条件',exact=True).click()
            panel.get_by_label('我已核对本次条件',exact=True).check()
            panel.get_by_role('button',name='生成条件对照',exact=True).click()
            expect(panel.locator('.comparison-current')).to_be_visible()
    return page.locator('#multi-patent-panel')


def choose_common(panel):
    for pub in PUBS:
        panel.get_by_label(f'选择专利 {pub}',exact=True).check()
    panel.get_by_label('共同条件基准',exact=True).select_option(PUBS[0])
    panel.get_by_label('我已核对本次共同条件',exact=True).check()


def download_multi(page,panel):
    with page.expect_download() as event:
        panel.get_by_role('button',name='下载多份证据对照',exact=True).click()
    return json.loads(event.value.path().read_text(encoding='utf-8'))


def test_multi_patent_confirm_compare_sources_and_download(page,app_server):
    errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    with app_server(key=False) as (url,_):
        calls=install_multi(page);page.goto(url);panel=prepare_multi(page)
        counts={key:len(value) for key,value in calls.items()}
        choose_common(panel)
        panel.get_by_role('button',name='整理多份证据对照',exact=True).click()
        expect(panel.locator('.multi-matrix')).to_be_visible()
        expect(panel.locator('.multi-column')).to_have_count(3)
        expect(panel).to_contain_text('条件冲突');expect(panel).to_contain_text('信息不足')
        first=panel.locator('.multi-column').first
        first.locator('.multi-cell .patent-evidence-citation summary').first.click()
        expect(first.locator('.multi-cell .patent-evidence-source mark').first).to_have_text('重复。')
        expect(first).to_contain_text(PUBS[0])
        data=download_multi(page,panel)
        assert data['schema_version']=='multi-patent-evidence-comparison/1.0'
        assert data['assembly_usage']=={'api_calls':0} and data['stale'] is False
        assert data['columns'][0]['cells'][0]['citations'][0]['start']==7
        assert [col['publication_number'] for col in data['columns']]==PUBS
        assert {key:len(value) for key,value in calls.items()}==counts
        for width,name in [(1440,'desktop'),(390,'mobile')]:
            page.set_viewport_size(dict(width=width,height=1000))
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            panel.scroll_into_view_if_needed()
            Path('outputs').mkdir(exist_ok=True)
            page.screenshot(path=f'outputs/multi-patent-{name}.png')
        assert errors==[]


def test_multi_patent_unavailable_columns_and_late_result(page,app_server):
    with app_server(key=False) as (url,_):
        install_multi(page);page.goto(url);panel=prepare_multi(page,comparisons=2);choose_common(panel)
        panel.get_by_role('button',name='整理多份证据对照',exact=True).click()
        expect(panel.locator('.multi-column').last).to_contain_text('尚未生成')
        old=download_multi(page,panel)
        page.evaluate('''() => {const digest=crypto.subtle.digest.bind(crypto.subtle);let first=true;
          crypto.subtle.digest=async(...args)=>{if(first){first=false;await new Promise(r=>window.releaseDigest=r);}return digest(...args);};}''')
        panel.get_by_role('button',name='整理多份证据对照',exact=True).click()
        page.wait_for_function('typeof window.releaseDigest === "function"')
        page.locator('#problem').evaluate("el=>{el.value='改变后的企业问题';el.dispatchEvent(new Event('input',{bubbles:true}));}")
        page.evaluate('window.releaseDigest()')
        expect(panel).to_contain_text('变化')
        latest=download_multi(page,panel)
        assert latest['stale'] is True and latest['generated_at']==old['generated_at']
        assert latest['input_snapshot']==old['input_snapshot']


def test_multi_patent_editor_and_download_regression(page,app_server):
    with app_server(key=False) as (url,_):
        calls=install_multi(page);page.goto(url);panel=prepare_multi(page);choose_common(panel)
        panel.get_by_role('button',name='整理多份证据对照',exact=True).click()
        expect(panel.locator('.multi-matrix')).to_be_visible()
        original=download_multi(page,panel)
        single=page.locator(f'.patent-smart-card[data-publication="{PUBS[0]}"] .patent-comparison-panel')
        single.locator(':scope > summary').click() if not single.get_attribute('open') else None
        editor=single.locator('.condition-text').first;handle=editor.element_handle()
        editor.evaluate("el=>{el.focus();el.dispatchEvent(new CompositionEvent('compositionstart',{bubbles:true}));el.value='新的中文条件';el.dispatchEvent(new InputEvent('input',{bubbles:true,isComposing:true}));}")
        assert handle.evaluate('el=>el.isConnected')
        editor.evaluate("el=>el.dispatchEvent(new CompositionEvent('compositionend',{bubbles:true,data:'新的中文条件'}))")
        expect(single.locator('.condition-text').first).to_have_value('新的中文条件')
        expect(panel).to_contain_text('需重新整理')
        data=download_multi(page,panel)
        assert data['stale'] is True and data['input_snapshot']==original['input_snapshot']
        assert len(calls['comparison'])==3
