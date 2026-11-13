"""Accepted public-case output restores without provider calls; no engineering accuracy claim."""
from pathlib import Path
from playwright.sync_api import expect

EVIDENCE=Path(__file__).parents[1]/'docs/engineering/evidence/core-optimization-2026-10-25/artifacts-v1'


def test_real_optimized_project_restores_brief_and_keeps_incomplete_mandatory_conditions(page,app_server):
    with app_server(key=False) as (url,calls):
        posted=[]
        page.on('request',lambda request:posted.append(request.url) if request.method=='POST' else None)
        page.route('**/api/retrieval-status',lambda route:route.fulfill(json={'status':'unavailable'}))
        page.goto(url)
        expect(page.locator('#project-export')).to_be_visible()
        page.locator('#project-file').set_input_files(str(EVIDENCE/'complete-project.json'))
        expect(page.locator('#project-status')).to_contain_text('已恢复',timeout=15000)
        panel=page.locator('#technical-workspace-panel')
        route=panel.locator('.technical-route-result').first
        route.locator('summary').first.click()
        expect(route.locator('.technical-mandatory-summary')).to_contain_text('信息不足5条')
        assert panel.locator('.technical-reading').count()==4  # two adopted, two archived
        page.locator('#project-save').click()
        expect(page.locator('#project-status')).to_contain_text('已保存',timeout=15000)
        page.reload()
        expect(page.locator('#project-name')).to_have_value('产业网络韧性公开材料验收 优化版',timeout=15000)
        assert panel.locator('.technical-reading').count()==4
        assert not calls and not posted
        page.set_content((EVIDENCE/'real-brief.html').read_text(encoding='utf8'))
        expect(page.locator('h1')).to_have_text('产业技术简报')
        expect(page.locator('body')).to_contain_text('必须条件5条：冲突0条；信息不足5条')
        assert page.locator('details[id^="ref-"]').count()==35
        assert page.locator('details[id^="ref-"][open]').count()==0
        page.locator('a[href^="#ref-"]').first.click()
        target=page.locator(':target blockquote')
        expect(target).to_be_visible()
        preview=Path('outputs/core-optimization-2026-10-25/browser-preview-latest.png')
        preview.parent.mkdir(parents=True,exist_ok=True)
        page.screenshot(path=str(preview),full_page=False)
