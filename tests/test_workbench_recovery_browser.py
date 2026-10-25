"""Default workbench recovery and stale overview protection, entirely offline."""
import json
from pathlib import Path

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.browser
FIXTURE = json.loads((Path(__file__).parent / 'fixtures/technical-workspace-synthetic.json').read_text(encoding='utf-8'))


def test_restored_brief_exports_and_invalid_unsaved_edits_expire_the_overview(page, app_server):
    with app_server(key=False, view=None) as (url, calls):
        posts = []
        page.on('request', lambda request: posts.append(request.url) if request.method == 'POST' else None)
        page.goto(url)
        expect(page.locator('[data-workbench-view="overview"]')).to_be_visible()
        expect(page.locator('#project-export')).to_be_enabled()
        with page.expect_download() as empty_download:
            page.locator('#project-export').click()
        empty_packet = json.loads(empty_download.value.path().read_text(encoding='utf-8'))
        packet = page.evaluate('''async ({packet, fixture}) => {
          const base = new URL('.', document.querySelector('script[type="module"]').src);
          const {decodeProject, encodeProject} = await import(new URL('project-state.mjs', base));
          const {createTechnicalState} = await import(new URL('technical-workspace-state.mjs', base));
          const {buildTechnicalBrief} = await import(new URL('technical-brief.mjs', base));
          const state = await decodeProject(JSON.stringify(packet));
          const draft = {...state.card.current_draft, problem: '盐水处理'};
          state.metadata.name = '恢复的合成技术项目';
          state.card.current_draft = draft;
          state.technical = {
            ...createTechnicalState(), demand_snapshot: draft, need_context: '盐水处理',
            conditions: fixture.analyses[0].conditions.map(c => ({...c, selected: true})),
            confirmed: true,
            source_versions: fixture.analyses.map(a => ({source_id: a.source_snapshot.source_id,
              source_hash: a.source_snapshot.source_hash})),
            analyses: fixture.analyses.map(result => ({result, status: 'adopted'})),
            adopted_routes: fixture.routes,
          };
          state.technical.brief = buildTechnicalBrief({need_context: '盐水处理',
            conditions: fixture.routes.input_snapshot.conditions,
            analyses: fixture.analyses, routes: fixture.routes}, '2026-10-25T00:00:00Z');
          return await encodeProject(state);
        }''', {'packet': empty_packet, 'fixture': FIXTURE})
        page.locator('#project-file').set_input_files({
            'name': 'synthetic-restored-project.json', 'mimeType': 'application/json',
            'buffer': json.dumps(packet, ensure_ascii=False).encode('utf-8'),
        })
        expect(page.locator('#project-status')).to_contain_text('已恢复')
        expect(page.locator('[data-workbench-summary="readingCount"]')).to_have_text('2')
        expect(page.locator('[data-workbench-summary="routeCount"]')).to_have_text('1')
        for status in page.locator('[data-workbench-summary="briefStatus"]').all():
            expect(status).to_have_text('已生成')

        page.locator('a[data-workbench-page="brief"]').click()
        panel = page.locator('#technical-workspace-panel')
        preview = panel.locator('iframe[title="论文与专利技术简报预览"]')
        expect(preview).to_be_visible()
        expect(preview.content_frame.get_by_role('heading', name='产业技术简报', exact=True)).to_be_visible()
        with page.expect_download() as html_download:
            panel.get_by_role('button', name='下载简报HTML', exact=True).click()
        html = html_download.value.path().read_text(encoding='utf-8')
        assert '<!doctype html>' in html and 'synthetic:paper' in html and 'synthetic:patent' in html
        with page.expect_download() as json_download:
            panel.get_by_role('button', name='下载简报JSON', exact=True).click()
        brief = json.loads(json_download.value.path().read_text(encoding='utf-8'))
        assert brief['summary']['paper_count'] == 1 and brief['summary']['patent_count'] == 1
        assert brief['summary']['route_count'] == 1 and brief['new_api_calls'] == 0
        expect(panel.get_by_role('button', name='打印 / 另存为PDF', exact=True)).to_be_enabled()

        page.locator('a[data-workbench-page="analysis"]').click()
        panel.get_by_label('共同需求背景', exact=True).fill('超出保存上限的共同需求背景。' * 200)
        page.locator('a[data-workbench-page="overview"]').click()
        expect(page.locator('[data-workbench-summary="readingCount"]')).to_have_text('0')
        expect(page.locator('[data-workbench-summary="routeCount"]')).to_have_text('0')
        expect(page.locator('[data-workbench-summary="staleCount"]')).to_have_text('2')
        for status in page.locator('[data-workbench-summary="briefStatus"]').all():
            expect(status).to_have_text('已过期')
        page.locator('#project-save').click()
        expect(page.locator('#project-status')).to_contain_text('超过2000字符')
        assert not posts and not calls
