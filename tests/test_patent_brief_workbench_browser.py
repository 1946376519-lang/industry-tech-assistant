"""The brief page mirrors actual patent output without generating or mutating evidence."""
import json
from pathlib import Path

import pytest
from playwright.sync_api import expect

from test_industry_brief_browser import prepare_adopted


pytestmark = pytest.mark.browser
FIXTURE = json.loads((Path(__file__).parent / 'fixtures/technical-workspace-synthetic.json').read_text(encoding='utf-8'))
HOST = '#patent-brief-workbench'
MIRROR = '#patent-brief-workbench-preview'


def prepare_brief(page, url):
    _, routes, panel = prepare_adopted(page, url)
    routes.get_by_role('button', name='采用这份路线稿', exact=True).click()
    panel.get_by_role('button', name='整理产业技术简报', exact=True).click()
    expect(page.locator('#industry-brief-preview')).to_be_visible()


def go(page, target):
    page.locator(f'a[data-workbench-page="{target}"]').click()


def test_patent_only_brief_is_readable_on_brief_page_with_identical_html_and_no_new_requests(page, app_server):
    posts = []
    page.on('request', lambda request: posts.append(request.url) if request.method == 'POST' else None)
    with app_server(key=False) as (url, _):
        prepare_brief(page, url)
        baseline = list(posts)
        go(page, 'brief')
        expect(page.locator(HOST)).to_be_visible()
        expect(page.locator(MIRROR)).to_be_visible()
        expect(page.locator('#technical-workspace-panel')).to_contain_text('当前可核对已采用阅读 0份')
        assert page.locator('#industry-brief-preview').get_attribute('srcdoc') == page.locator(MIRROR).get_attribute('srcdoc')
        assert page.locator(MIRROR).get_attribute('sandbox') == page.locator('#industry-brief-preview').get_attribute('sandbox')
        assert page.locator(f'{HOST} button').count() == 0
        frame = page.frame_locator(MIRROR)
        expect(frame.get_by_role('heading', name='产业技术简报', exact=True)).to_be_visible()
        expect(frame.locator('.brief-evidence .reference').first).to_be_hidden()
        frame.locator('a[href^="#ref-"]').first.click()
        expect(frame.locator('#ref-e000001')).to_be_visible()
        expect(frame.locator('.brief-evidence')).to_have_attribute('open', '')
        expect(page).to_have_url(url.split('#')[0] + '#brief')
        go(page, 'all')
        expect(page.locator(HOST)).to_be_hidden()
        expect(page.locator('#industry-brief-preview')).to_be_visible()
        go(page, 'brief')
        expect(page.locator(MIRROR)).to_be_visible()
        assert posts == baseline


def add_existing_generic_brief(page):
    with page.expect_download() as event:
        page.locator('#project-export').click()
    packet = json.loads(event.value.path().read_text(encoding='utf-8'))
    packet = page.evaluate('''async ({packet, fixture}) => {
      const base = new URL('.', document.querySelector('script[type="module"]').src);
      const {decodeProject, encodeProject} = await import(new URL('project-state.mjs', base));
      const {createTechnicalState} = await import(new URL('technical-workspace-state.mjs', base));
      const {buildTechnicalBrief} = await import(new URL('technical-brief.mjs', base));
      const state = await decodeProject(JSON.stringify(packet));
      state.technical = {...createTechnicalState(), demand_snapshot: state.card.current_draft,
        need_context: fixture.analyses[0].need_context,
        conditions: fixture.analyses[0].conditions.map(c => ({...c, selected: true})), confirmed: true,
        source_versions: fixture.analyses.map(a => ({source_id: a.source_snapshot.source_id, source_hash: a.source_snapshot.source_hash})),
        analyses: fixture.analyses.map(result => ({result, status: 'adopted'})), adopted_routes: fixture.routes};
      state.technical.brief = await buildTechnicalBrief({need_context: state.technical.need_context,
        conditions: fixture.routes.input_snapshot.conditions, analyses: fixture.analyses, routes: fixture.routes}, '2026-10-25T00:00:00Z');
      return await encodeProject(state);
    }''', {'packet': packet, 'fixture': FIXTURE})
    page.locator('#project-file').set_input_files({'name': 'coexisting-synthetic-briefs.json',
        'mimeType': 'application/json', 'buffer': json.dumps(packet, ensure_ascii=False).encode('utf-8')})
    expect(page.locator('#project-status')).to_contain_text('已恢复')


def test_patent_and_generic_briefs_coexist_and_restore_without_additional_posts(page, app_server):
    posts = []
    page.on('request', lambda request: posts.append(request.url) if request.method == 'POST' else None)
    with app_server(key=False) as (url, _):
        prepare_brief(page, url)
        baseline = list(posts)
        add_existing_generic_brief(page)
        go(page, 'brief')
        expect(page.locator(MIRROR)).to_be_visible()
        generic = page.locator('#technical-workspace-panel iframe[title="论文与专利技术简报预览"]')
        expect(generic).to_be_visible()
        expect(page.locator('#technical-workspace-panel')).to_contain_text('当前可核对已采用阅读 2份')
        assert page.locator(MIRROR).get_attribute('srcdoc') == page.locator('#industry-brief-preview').get_attribute('srcdoc')
        go(page, 'overview')
        page.locator('#project-save').click()
        expect(page.locator('#project-status')).to_contain_text('已保存')
        go(page, 'brief')
        page.reload()
        expect(page.locator(MIRROR)).to_be_visible()
        expect(generic).to_be_visible()
        assert page.locator(MIRROR).get_attribute('srcdoc') == page.locator('#industry-brief-preview').get_attribute('srcdoc')
        assert posts == baseline


def test_stale_patent_brief_mirrors_warning_and_project_switch_removes_previous_html(page, app_server):
    posts = []
    page.on('request', lambda request: posts.append(request.url) if request.method == 'POST' else None)
    with app_server(key=False) as (url, _):
        prepare_brief(page, url)
        baseline = list(posts)
        page.locator('#candidate-routes-panel').get_by_label('路线人工备注', exact=True).fill('已调整的人工备注')
        source_warning = page.locator('#industry-brief-panel .brief-stale').inner_text()
        go(page, 'brief')
        expect(page.locator(f'{HOST} .brief-stale')).to_have_text(source_warning)
        assert page.locator(MIRROR).get_attribute('srcdoc') == page.locator('#industry-brief-preview').get_attribute('srcdoc')
        go(page, 'overview')
        page.locator('#project-save').click()
        expect(page.locator('#project-status')).to_contain_text('已保存')
        first = page.locator('#project-select').input_value()
        page.locator('#project-new').click()
        expect(page.locator('#problem')).to_have_value('')
        expect(page.locator(HOST)).to_be_hidden()
        expect(page.locator(MIRROR)).to_have_count(0)
        page.locator('#project-select').select_option(first)
        go(page, 'brief')
        expect(page.locator(MIRROR)).to_be_visible()
        expect(page.locator(f'{HOST} .brief-stale')).to_have_text(source_warning)
        assert posts == baseline
