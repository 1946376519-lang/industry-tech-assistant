"""Offline browser flow: generic paper/patent adoption and stale editor protection."""
import json
from pathlib import Path

FIXTURE=json.loads((Path(__file__).parent/'fixtures/technical-workspace-synthetic.json').read_text(encoding='utf-8'))


def seed(page):
    page.evaluate("""async () => {
      const {initTechnicalWorkspace}=await import('/static/technical-workspace.mjs');
      window.testTechnical=initTechnicalWorkspace({getDraft:()=>({problem:'盐水处理',goals:[{text:'处理盐水'}],contexts:[],existing_conditions:[],constraints:[],open_questions:[]}),isBusy:()=>false,setBusy:()=>{}});
    }""")


def test_generic_paper_analysis_adoption_stale_edit_and_zero_call_restore(page,app_server):
    with app_server() as (url,calls):
        page.goto(url);seed(page)
        source={k:v for k,v in FIXTURE['analyses'][0]['source_snapshot'].items() if k!='source_hash'}
        page.evaluate("s=>document.dispatchEvent(new CustomEvent('technical-source-selected',{detail:s}))",source)
        panel=page.locator('#technical-workspace-panel')
        panel.get_by_label('我已核对共同需求与1至8条条件').check()
        requests=[]
        def analyze(route):
            requests.append(route.request.post_data_json)
            route.fulfill(status=200,content_type='application/json',body=json.dumps(FIXTURE['analyses'][0],ensure_ascii=False))
        page.route('**/api/technical/analyze',analyze)
        panel.get_by_role('button',name='分析这份材料（一次模型调用）').click()
        panel.get_by_role('button',name='采用这份技术阅读').click()
        assert len(requests)==1 and requests[0]['source']['kind']=='paper'
        page.evaluate('window.technicalSnapshot=window.testTechnical.captureProject(); window.testTechnical.restoreProject(window.technicalSnapshot)')
        assert page.evaluate('window.testTechnical.captureProject()===window.technicalSnapshot')
        assert len(requests)==1 and len(calls)==0
        panel.get_by_label('材料原文文字',exact=True).fill('修改后的节选。')
        panel.get_by_label('材料原文文字',exact=True).press('Tab')
        assert panel.get_by_role('button',name='生成混合技术路线（一次模型调用）').is_disabled()
        assert '已过期' in panel.inner_text()
        page.evaluate('window.testTechnical.captureProject()')


def test_project_validation_rejects_quote_tamper_before_restoring(page,app_server):
    with app_server() as (url,calls):
        page.goto(url);seed(page)
        source={k:v for k,v in FIXTURE['analyses'][0]['source_snapshot'].items() if k!='source_hash'}
        result=page.evaluate("""({source,analysis})=>{
          const original=window.testTechnical.captureProject();
          const packet={...original,source,source_draft:Object.fromEntries(['source_id','kind','title','origin_url','provider','retrieved_at'].map(k=>[k,source[k]])),coverage:source.coverage,editingText:source.paragraphs.map(p=>p.text).join('\\n\\n'),source_versions:[{source_id:source.source_id,source_hash:analysis.source_snapshot.source_hash}],analyses:[{result:analysis,status:'adopted'}]};
          packet.analyses[0].result.technical_points[0].citations[0].quote='tampered';
          let rejected=false;try{window.testTechnical.restoreProject(packet)}catch{rejected=true}
          return {rejected,preserved:window.testTechnical.captureProject()===original};
        }""",dict(source=source,analysis=FIXTURE['analyses'][0]))
        assert result==dict(rejected=True,preserved=True) and not calls

def test_mixed_brief_is_preserved_as_validated_json_on_zero_call_restore(page,app_server):
    with app_server() as (url,calls):
        page.goto(url);seed(page)
        page.evaluate("""async fixture=>{
          const {createTechnicalState}=await import('/static/technical-workspace-state.mjs');
          const old=window.testTechnical.captureProject(),source=fixture.analyses[0].source_snapshot;
          const {source_hash,...raw}=source;
          const state={...createTechnicalState(),demand_snapshot:old.demand_snapshot,need_context:'盐水处理',conditions:fixture.analyses[0].conditions.map(c=>({...c,selected:true})),confirmed:true,source:raw,source_draft:Object.fromEntries(['source_id','kind','title','origin_url','provider','retrieved_at'].map(k=>[k,source[k]])),coverage:source.coverage,editingText:raw.paragraphs.map(p=>p.text).join('\\n\\n'),source_versions:fixture.analyses.map(a=>({source_id:a.source_snapshot.source_id,source_hash:a.source_snapshot.source_hash})),analyses:fixture.analyses.map(result=>({result,status:'adopted'})),adopted_routes:fixture.routes};
          window.testTechnical.restoreProject(state);
        }""",FIXTURE)
        panel=page.locator('#technical-workspace-panel')
        panel.get_by_role('button',name='预览零调用简报').click()
        panel.locator('iframe[title="论文与专利技术简报预览"]').wait_for()
        result=page.evaluate("""()=>{
          const snapshot=window.testTechnical.captureProject(),before=document.querySelector('.technical-brief-preview').srcdoc;
          window.testTechnical.restoreProject(snapshot);
          return {identity:window.testTechnical.captureProject()===snapshot,brief:snapshot.brief.schema_version,html:before===document.querySelector('.technical-brief-preview').srcdoc};
        }""")
        assert result==dict(identity=True,brief='mixed-technical-brief/1.1',html=True) and not calls

def test_source_without_abstract_opens_empty_editor_and_requires_valid_text_before_analysis(page,app_server):
    with app_server() as (url,calls):
        page.goto(url);seed(page)
        source={k:v for k,v in FIXTURE['analyses'][0]['source_snapshot'].items() if k!='source_hash'}
        source.update(paragraphs=[],coverage='abstract')
        page.evaluate("s=>document.dispatchEvent(new CustomEvent('technical-source-selected',{detail:s}))",source)
        panel=page.locator('#technical-workspace-panel')
        assert panel.get_by_label('标题',exact=True).input_value()==source['title']
        assert panel.get_by_label('材料原文文字',exact=True).input_value()==''
        assert panel.get_by_role('button',name='分析这份材料（一次模型调用）').count()==0
        panel.get_by_label('材料原文文字',exact=True).fill('用户补充取得的节选原文。')
        panel.get_by_role('button',name='应用材料文字与范围').click()
        panel.get_by_label('我已核对共同需求与1至8条条件').check()
        assert panel.get_by_role('button',name='分析这份材料（一次模型调用）').is_enabled()
        assert page.evaluate('window.testTechnical.captureProject().source.paragraphs[0].text')=='用户补充取得的节选原文。'
        assert not calls

def test_restore_rejects_missing_current_source_version_transactionally(page,app_server):
    with app_server() as (url,calls):
        page.goto(url);seed(page)
        result=page.evaluate("""analysis=>{
          const original=window.testTechnical.captureProject(),{source_hash,...raw}=analysis.source_snapshot;
          const source={...raw,paragraphs:[{id:'edited',text:'当前文字已经修改。'}]};
          const packet={...original,source,source_draft:Object.fromEntries(['source_id','kind','title','origin_url','provider','retrieved_at'].map(k=>[k,source[k]])),coverage:source.coverage,editingText:source.paragraphs[0].text,source_versions:[],analyses:[{result:analysis,status:'adopted'}]};
          let rejected=false;try{window.testTechnical.restoreProject(packet)}catch{rejected=true}
          return {rejected,preserved:window.testTechnical.captureProject()===original};
        }""",FIXTURE['analyses'][0])
        assert result==dict(rejected=True,preserved=True) and not calls

def test_pending_txt_read_blocks_capture_then_preserves_exact_local_text_without_api(page,app_server):
    with app_server() as (url,calls):
        page.goto(url);seed(page)
        source={k:v for k,v in FIXTURE['analyses'][0]['source_snapshot'].items() if k!='source_hash'}
        source.update(paragraphs=[],coverage='excerpt')
        page.evaluate("s=>document.dispatchEvent(new CustomEvent('technical-source-selected',{detail:s}))",source)
        page.evaluate("""()=>{const read=File.prototype.arrayBuffer;File.prototype.arrayBuffer=function(){return new Promise((resolve,reject)=>{window.releaseTechnicalText=()=>read.call(this).then(resolve,reject);});};}""")
        panel=page.locator('#technical-workspace-panel')
        exact='本地TXT：😀原文\r\n保持字符与段落。'
        panel.get_by_label('导入材料TXT',exact=True).set_input_files(dict(name='paper.txt',mimeType='text/plain',buffer=exact.encode('utf-8')))
        assert page.evaluate("()=>{try{window.testTechnical.captureProject();return false}catch{return true}}")
        page.evaluate('window.releaseTechnicalText()')
        panel.get_by_role('button',name='应用材料文字与范围').click()
        assert page.evaluate('window.testTechnical.captureProject().source.paragraphs[0].text')==exact
        assert not calls
