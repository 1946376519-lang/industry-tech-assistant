"""Standalone mixed brief navigation/printing; synthetic frozen data, no provider."""
import json
from pathlib import Path
from playwright.sync_api import expect

FIXTURE=json.loads((Path(__file__).parent/'fixtures/technical-workspace-synthetic.json').read_text(encoding='utf8'))

def test_mixed_brief_collapsed_reference_opens_on_navigation_and_print(page,app_server):
    with app_server(key=False) as (url,calls):
        page.goto(url)
        html=page.evaluate("""async f=>{
          const m=await import('/static/technical-brief.mjs');
          const b=m.buildTechnicalBrief({need_context:f.routes.input_snapshot.need_context,conditions:f.routes.input_snapshot.conditions,analyses:f.analyses,routes:f.routes});
          return m.renderTechnicalBrief(b);
        }""",FIXTURE)
        page.set_content(html)
        ref=FIXTURE['routes']['references'][0]
        box=page.locator('#ref-'+ref['reference_id'])
        expect(box.locator('blockquote')).not_to_be_visible()
        page.locator('a[href="#ref-'+ref['reference_id']+'"]').first.click()
        expect(box.locator('blockquote')).to_be_visible()
        page.emulate_media(media='print')
        for item in FIXTURE['routes']['references']:
            expect(page.locator('#ref-'+item['reference_id']+' blockquote')).to_be_visible()
        assert not calls
