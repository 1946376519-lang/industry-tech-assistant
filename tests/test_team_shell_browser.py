"""Browser workspace status is informational and never triggers paid generation."""
from pathlib import Path
from playwright.sync_api import expect


def test_workspace_budget_status_and_narrow_layout_keep_manual_work_available(page,app_server):
    with app_server(key=False) as (url,calls):
        page.route('**/api/retrieval-status',lambda route:route.fulfill(json={'status':'unavailable'}))
        page.route('**/api/model-usage',lambda route:route.fulfill(json=dict(enabled=True,budget_microcny=2000000,
            charged_microcny=120000,attempts=3,inflight=0,queued=2,halted=False,day_local='2026-10-25')))
        page.goto(url)
        expect(page.locator('#service-status')).to_contain_text('今日共享预算估算 ¥0.12 / ¥2.00')
        expect(page.locator('#service-status')).to_contain_text('等待2')
        page.locator('#problem').fill('界面本机验收示例')
        page.route('**/api/model-usage',lambda route:route.fulfill(status=503,json={'error':{'message':'unavailable'}}))
        page.locator('#refresh-service-status').click()
        expect(page.locator('#service-status')).to_contain_text('未取得')
        expect(page.locator('#problem')).to_have_value('界面本机验收示例')
        for width in (390,1440):
            page.set_viewport_size({'width':width,'height':1000})
            assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
        dest=Path('outputs/team-trial-2026-10-25');dest.mkdir(parents=True,exist_ok=True)
        page.evaluate('window.scrollTo(0,0)')
        page.screenshot(path=str(dest/'workspace-desktop.png'),full_page=False)
        assert not calls
