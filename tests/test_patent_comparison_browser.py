"""Enterprise-condition comparison UI: synthetic evidence and mocked providers only."""
import hashlib
import json

import pytest
from playwright.sync_api import expect

from app.evidence_units import build_source_units
from test_patent_evidence_browser import install as install_evidence, prepare

pytestmark = pytest.mark.browser


def install(page, variants, evidence_variants=None):
    calls = install_evidence(page, evidence_variants or ['valid'])
    calls['comparison'] = []

    def compare(route):
        body = route.request.post_data_json
        calls['comparison'].append(body)
        variant = variants.pop(0)
        source = {key: body[key] for key in ('query', 'field', 'page', 'position', 'publication_number')}
        source.update(provider='CNIPA重点产业专利信息服务平台',
                      source_url='https://chinaip.cnipa.gov.cn/chinaip/index.html',
                      retrieved_at='2026-10-20T12:01:00Z', title='汽车下压力设计', status='partial',
                      claims=[{'id': 'cl0001', 'number': '0001', 'text': '合成权利要求明确记载控制结构。'}],
                      description=[], missing_sections=['description'], warnings=['说明书未返回'])
        manifest = {key: source[key] for key in ('publication_number', 'title', 'status', 'claims', 'description')}
        source['source_hash'] = hashlib.sha256(json.dumps(manifest, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
        assert source['source_hash'] == body['expected_source_hash']
        units = build_source_units(source)
        selections, comparisons = [], []
        for index, condition in enumerate(body['conditions']):
            status = ('consistent', 'conflict', 'insufficient')[index % 3]
            refs = [] if status == 'insufficient' else [units[0]['unit_id']]
            explanation = ('第二次模拟对照' if variant == 'new' else '模拟对照理由') + str(index)
            question = '需要补充哪种实际工况？' if status == 'insufficient' else None
            selections.append(dict(condition_id=condition['condition_id'], status=status,
                                   explanation=explanation, unit_ids=refs, follow_up_question=question))
            citations = [dict(unit_id=unit['unit_id'], section=unit['section'], paragraph_id=unit['paragraph_id'], quote=unit['text'])
                         for unit in units if unit['unit_id'] in refs]
            comparisons.append(dict(condition=condition, status=status, explanation=explanation,
                                    citations=citations, follow_up_question=question))
        if variant == 'invalid':
            comparisons[0]['citations'][0]['quote'] = '不存在的引文'
        route.fulfill(json=dict(schema_version='patent-condition-comparison/1.0',
            publication_number=source['publication_number'], title=source['title'], model='deepseek-flash',
            provider_response_model='mock-provider', generated_at='2026-10-22T05:00:00Z',
            need_context=body['need_context'], conditions=body['conditions'], source_snapshot=source,
            source_units=units, citation_method='source-unit-selection/1.0',
            acquisition_scope=dict(missing_sections=source['missing_sections'],
                unverified_materials=['附图', 'PDF', '法律状态', '工程试验'], warnings=source['warnings']),
            model_selection={'comparisons': list(reversed(selections))}, comparisons=comparisons,
            citation_check={'status': 'matched', 'citation_count': sum(len(row['citations']) for row in comparisons)},
            usage={'prompt_tokens': 10, 'completion_tokens': 20, 'total_tokens': 30}, usage_status='reported',
            scope_note='只比较已确认条件与本次正文，仍需人工与工程验证。'))

    page.route('**/api/patents/comparison', compare)
    return calls


def ready(page, count=3):
    page.locator('#problem').fill('降低设备运行温度')
    for i in range(count):
        page.get_by_role('button', name='添加限制条件', exact=True).click()
        page.get_by_label(f'限制条件 {i + 1}', exact=True).fill(f'已确认企业条件 {i + 1}')
    card = prepare(page)
    card.get_by_role('button', name='生成专利证据卡', exact=True).click()
    expect(card.locator('.patent-evidence-current')).to_be_visible()
    panel = card.locator('.patent-comparison-panel')
    panel.locator(':scope > summary').click()
    panel.get_by_role('button', name='从当前需求卡整理条件', exact=True).click()
    return card, panel


def generate(panel):
    panel.get_by_label('我已核对本次条件', exact=True).check()
    panel.get_by_role('button', name='生成条件对照', exact=True).click()


def download(panel, page):
    with page.expect_download() as event:
        panel.get_by_role('button', name='下载条件对照', exact=True).click()
    return json.loads(event.value.path().read_text(encoding='utf-8'))


def test_comparison_flow_sources_download_and_demand_change(page, app_server):
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    with app_server(key=False) as (url, _):
        calls = install(page, ['valid'])
        page.goto(url)
        card, panel = ready(page)
        assert calls['comparison'] == []
        generate(panel)
        expect(panel.locator('.comparison-current .comparison-row')).to_have_count(3)
        current = panel.locator('.comparison-current')
        for label in ('条件一致', '条件冲突', '信息不足'):
            expect(current).to_contain_text(label)
        current.locator('.patent-evidence-citation summary').first.click()
        expect(current.locator('mark').first).to_have_text('合成权利要求明确记载控制结构。')
        panel.get_by_label('条件对照人工备注', exact=True).fill('需要工程师复查')
        data = download(panel, page)
        assert data['revision']['result']['conditions'] == calls['comparison'][0]['conditions']
        assert data['review_notes'] == '需要工程师复查'
        assert len(data['revision']['condition_origins']) == 3
        assert len(calls['comparison']) == 1
        page.set_viewport_size({'width': 1440, 'height': 1000})
        panel.screenshot(path='outputs/comparison-dev/comparison-desktop.png')
        page.set_viewport_size({'width': 390, 'height': 900})
        panel.screenshot(path='outputs/comparison-dev/comparison-mobile.png')
        page.locator('#problem').fill('当前新需求，尚未重新确认')
        expect(panel.get_by_label('我已核对本次条件', exact=True)).not_to_be_checked()
        expect(panel).to_contain_text('旧')
        assert download(panel, page)['stale'] is True
        expect(panel.get_by_label('本次技术问题', exact=True)).to_have_value('降低设备运行温度')
        for width in (390, 1440):
            page.set_viewport_size({'width': width, 'height': 900})
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        assert errors == []


def test_new_revision_adoption_and_invalid_quote_preserve_results(page, app_server):
    with app_server(key=False) as (url, _):
        calls = install(page, ['valid', 'new', 'invalid'])
        page.goto(url)
        _, panel = ready(page)
        generate(panel)
        expect(panel.locator('.comparison-current')).to_be_visible()
        panel.get_by_label('条件对照人工备注', exact=True).fill('保留旧版核对意见')
        old = download(panel, page)
        panel.locator('.condition-text').first.fill('已修正的企业条件')
        generate(panel)
        panel.get_by_role('button', name='采用新对照稿', exact=True).click()
        adopted = download(panel, page)
        assert adopted['history'][0]['revision'] == old['revision']
        assert adopted['revision']['result']['conditions'][0]['text'] == '已修正的企业条件'
        assert adopted['review_notes'] == old['review_notes']
        generate(panel)
        expect(panel.locator('.comparison-error')).not_to_be_empty()
        after = download(panel, page)
        assert after['revision'] == adopted['revision']
        assert after['review_notes'] == adopted['review_notes']
        assert len(calls['comparison']) == 3


def test_more_than_eight_requires_selection_and_reload_confirmation(page, app_server):
    with app_server(key=False) as (url, _):
        calls = install(page, [])
        page.goto(url)
        _, panel = ready(page, 9)
        expect(panel.locator('.comparison-condition')).to_have_count(9)
        assert panel.locator('.comparison-condition input[type=checkbox]:checked').count() == 0
        for box in panel.locator('.comparison-condition input[type=checkbox]').all():
            box.check()
        expect(panel.get_by_role('button', name='生成条件对照', exact=True)).to_be_disabled()
        assert calls['comparison'] == []
        panel.locator('.condition-text').first.fill('手工修订不应丢失')
        panel.get_by_role('button', name='从当前需求卡整理条件', exact=True).click()
        panel.get_by_role('button', name='取消重新载入', exact=True).click()
        expect(panel.locator('.condition-text').first).to_have_value('手工修订不应丢失')


def test_late_response_cannot_replace_results_after_main_demand_changes(page, app_server):
    with app_server(key=False) as (url, _):
        calls = install(page, ['valid', 'new'])
        page.goto(url)
        _, panel = ready(page)
        generate(panel)
        expect(panel.locator('.comparison-current')).to_be_visible()
        old = download(panel, page)
        pending = []
        page.route('**/api/patents/comparison', lambda route: pending.append(route))
        generate(panel)
        expect(panel.get_by_role('button', name='生成条件对照', exact=True)).to_be_disabled()
        page.wait_for_function("document.querySelector('#patent-smart-status').textContent.includes('逐条对照')")
        # Disabled UI also has to reject a stale response if the parent changes
        # programmatically while the provider response is in flight.
        page.evaluate("const el=document.querySelector('#problem');el.value='响应途中改变主需求';el.dispatchEvent(new Event('input',{bubbles:true}));")
        assert len(pending) == 1
        pending[0].fallback()
        expect(page.locator('#patent-smart-status')).to_contain_text('未完成')
        after = download(panel, page)
        assert after['revision'] == old['revision']
        assert after['pending_revision'] is None
        assert after['stale'] is True
        assert len(calls['comparison']) == 2


def test_pending_parent_card_revokes_confirmation_until_resolved(page, app_server):
    with app_server(key=False) as (url, _):
        calls = install(page, ['valid'], evidence_variants=['valid', 'new'])
        page.goto(url)
        card, panel = ready(page)
        generate(panel)
        expect(panel.locator('.comparison-current')).to_be_visible()
        card.get_by_role('button', name='生成专利证据卡', exact=True).click()
        card.get_by_role('button', name='确认重新生成证据卡', exact=True).click()
        expect(card.get_by_role('button', name='采用新证据卡', exact=True)).to_be_visible()
        expect(panel.get_by_label('我已核对本次条件', exact=True)).not_to_be_checked()
        expect(panel.get_by_role('button', name='生成条件对照', exact=True)).to_be_disabled()
        card.get_by_role('button', name='保留现有证据卡', exact=True).click()
        expect(panel.get_by_label('我已核对本次条件', exact=True)).to_be_enabled()
        assert len(calls['comparison']) == 1


def test_composing_chinese_condition_keeps_active_editor_until_committed(page, app_server):
    with app_server(key=False) as (url, _):
        calls = install(page, [])
        page.goto(url)
        _, panel = ready(page)
        editor = panel.locator('.condition-text').first
        original = editor.element_handle()
        editor.evaluate("el=>{el.focus();el.dispatchEvent(new CompositionEvent('compositionstart',{bubbles:true}));el.value='新的中文工况';el.dispatchEvent(new InputEvent('input',{bubbles:true,isComposing:true}));}")
        assert original.evaluate('el=>el.isConnected') is True
        editor.evaluate("el=>el.dispatchEvent(new CompositionEvent('compositionend',{bubbles:true,data:'新的中文工况'}))")
        expect(panel.locator('.condition-text').first).to_have_value('新的中文工况')
        panel.get_by_label('我已核对本次条件', exact=True).check()
        assert calls['comparison'] == []
