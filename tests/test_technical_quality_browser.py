"""Review hints and mandatory counts from old real public material, no model access."""
import json
from pathlib import Path
from playwright.sync_api import expect

LEGACY=json.loads((Path(__file__).parents[1]/'docs/engineering/evidence/complete-demo-2026-10-25/real-brief.json').read_text(encoding='utf-8'))


def test_legacy_project_shows_model_initial_mandatory_counts_and_review_hints_without_calls(page,app_server):
    with app_server(key=False) as (url,calls):
        page.goto(url)
        page.evaluate("""async brief=>{
          const {initTechnicalWorkspace}=await import('/static/technical-workspace.mjs');
          const {createTechnicalState}=await import('/static/technical-workspace-state.mjs');
          const controller=initTechnicalWorkspace({getDraft:()=>null});
          const state={...createTechnicalState(),need_context:brief.need_context,conditions:brief.conditions.map(c=>({...c,selected:true})),confirmed:true,
            source_versions:brief.analyses.map(a=>({source_id:a.source_snapshot.source_id,source_hash:a.source_snapshot.source_hash})),
            analyses:brief.analyses.map(result=>({result,status:'adopted'})),adopted_routes:brief.routes_result,brief};
          controller.restoreProject(state);window.qualityController=controller;window.qualityBefore=JSON.stringify(controller.captureProject());
        }""",LEGACY)
        panel=page.locator('#technical-workspace-panel')
        route=panel.locator('.technical-route-result')
        route.locator('summary').first.click()
        expect(route.locator('.technical-mandatory-summary')).to_contain_text('必须条件5条')
        expect(route.locator('.technical-mandatory-summary')).to_contain_text('信息不足5条')
        expect(route.locator('.technical-mandatory-summary')).to_contain_text('模型初读，未验证')
        expect(route.locator('.technical-quality-notice')).to_contain_text('引用位置已核对，语义仍需核对')
        reading=panel.locator('.technical-reading').first
        reading.locator('summary').first.click()
        review=reading.locator('.technical-quality-flags')
        review.locator('summary').first.click()
        expect(review).to_contain_text('切换时间未给出精确上限')
        expect(review).to_contain_text('热备通道独立监测并调整参数')
        # Restore and view preserve old bytes; rendering projections have no write access to the snapshot.
        assert page.evaluate('JSON.stringify(window.qualityController.captureProject())===window.qualityBefore')
        assert page.evaluate('window.qualityController.captureProject().brief.schema_version')=='mixed-technical-brief/1.0'
        assert not calls
