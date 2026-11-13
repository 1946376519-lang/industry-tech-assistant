"""Local project recovery uses no model or retrieval calls; fixtures are offline."""
import json

import pytest
from playwright.sync_api import expect

pytestmark=pytest.mark.browser


def test_project_refresh_and_json_roundtrip_restore_all_query_inputs_without_api(page,app_server):
    with app_server(key=False) as (url,calls):
        posted=[]
        page.on('request',lambda request:posted.append(request.url) if request.method=='POST' else None)
        page.route('**/api/retrieval-status',lambda route:route.fulfill(json={'status':'unavailable'}))
        page.goto(url)
        expect(page.locator('#project-export')).to_be_visible()
        page.locator('#input-text').fill('公开演示需求原文')
        page.locator('#problem').fill('车间通信恢复')
        page.locator('#search-query').fill('industrial network recovery')
        page.locator('#patent-query').fill('网络恢复')
        page.locator('#patent-smart-need').fill('保留多路需求')
        page.locator('#patent-smart-query-1').fill('环网')
        page.locator('#project-notes').fill('人工项目备注')
        page.locator('#project-save').click()
        expect(page.locator('#project-status')).to_contain_text('已保存')
        with page.expect_download() as download:
            page.locator('#project-export').click()
        packet=json.loads(download.value.path().read_text(encoding='utf-8'))
        assert packet['schema_version']=='industry-tech-project/1.0'
        page.reload()
        expect(page.locator('#problem')).to_have_value('车间通信恢复')
        expect(page.locator('#search-query')).to_have_value('industrial network recovery')
        expect(page.locator('#patent-query')).to_have_value('网络恢复')
        expect(page.locator('#patent-smart-need')).to_have_value('保留多路需求')
        expect(page.locator('#patent-smart-query-1')).to_have_value('环网')
        expect(page.locator('#project-notes')).to_have_value('人工项目备注')
        page.locator('#problem').fill('当前未导入内容')
        page.locator('#project-file').set_input_files({'name':'broken.json','mimeType':'application/json','buffer':b'{invalid'})
        expect(page.locator('#project-status')).to_contain_text('当前项目已保留')
        expect(page.locator('#problem')).to_have_value('当前未导入内容')
        invalid=page.evaluate('''async packet=>{const {decodeProject,encodeProject}=await import('/static/project-state.mjs');const state=await decodeProject(JSON.stringify(packet));state.card.current_draft.problem=17;return await encodeProject(state);}''',packet)
        page.locator('#project-file').set_input_files({'name':'invalid-state.json','mimeType':'application/json','buffer':json.dumps(invalid,ensure_ascii=False).encode('utf-8')})
        expect(page.locator('#project-status')).to_contain_text('当前项目已保留')
        expect(page.locator('#problem')).to_have_value('当前未导入内容')
        page.locator('#project-file').set_input_files({'name':'project.json','mimeType':'application/json','buffer':json.dumps(packet,ensure_ascii=False).encode('utf-8')})
        expect(page.locator('#project-status')).to_contain_text('已恢复')
        expect(page.locator('#problem')).to_have_value('车间通信恢复')
        assert calls==[]
        assert posted==[]
        for width in (390,1440):
            page.set_viewport_size({'width':width,'height':900})
            assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')


def test_low_scored_papers_remain_readable_and_select_real_abstract_source(page,app_server):
    from test_retrieval_browser import paper,result,routes,fill_search
    with app_server(key=False) as (url,_):
        calls=routes(page,[result([paper(1),paper(2,'below_threshold',title='低分但可人工复核',score=-0.8,raw_score=-2.2)])])
        page.goto(url)
        fill_search(page)
        page.locator('#search-papers').click()
        expect(page.locator('#below-threshold-count')).to_contain_text('1')
        assert not page.locator('#below-threshold-section').evaluate('(el)=>el.open')
        page.locator('#below-threshold-count').click()
        expect(page.locator('#below-threshold-list')).to_contain_text('低分但可人工复核')
        page.locator('#below-threshold-list summary').first.click()
        page.evaluate("document.addEventListener('technical-source-selected',event=>window.__selected=event.detail,{once:true})")
        page.locator('#below-threshold-list [data-technical-source="paper"]').click()
        selected=page.evaluate('window.__selected')
        assert selected['source_id']=='https://openalex.org/W2'
        assert selected['kind']=='paper' and selected['coverage']=='abstract'
        assert selected['paragraphs']==[{'id':'abstract','text':'完整原始摘要 2'}]
        assert len(calls['search'])==1 and calls['plans']==[]


def test_indexeddb_accepts_project_larger_than_localstorage_and_quota_failure_keeps_export(page,app_server):
    with app_server(key=False) as (url,calls):
        page.route('**/api/retrieval-status',lambda route:route.fulfill(json={'status':'unavailable'}))
        page.goto(url)
        expect(page.locator('#project-export')).to_be_visible()
        check=page.evaluate('''async()=>{
          const {createProjectStore,initProjectPersistence}=await import('/static/project-storage.mjs');
          const store=createProjectStore();await store.save({text:'x'.repeat(6*1024*1024)});
          const size=(await store.load()).text.length;
          const host=document.createElement('div');document.body.append(host);
          const controller={captureProject:()=>({text:'kept'}),validateProject:()=>{},restoreProject:()=>{}};
          const manager=initProjectPersistence({controllers:{workspace:controller},isBusy:()=>false,host,store:{load:async()=>null,save:async()=>{throw Error('storage quota');}}});
          await manager.ready;await manager.flush();
          return {size,status:host.querySelector('#project-status').textContent,canExport:!host.querySelector('#project-export').disabled};
        }''')
        assert check['size']==6*1024*1024
        assert '当前项目已保留' in check['status'] and check['canExport']
        assert calls==[]


def test_smart_project_refresh_retains_fulltext_and_selects_partial_patent_without_requests(page,app_server):
    from test_patent_smart_browser import install,make_plan
    with app_server(key=False) as (url,_):
        calls=install(page)
        page.goto(url)
        make_plan(page)
        page.locator('#patent-smart-search').click()
        card=page.locator('#patent-smart-list .patent-smart-card').first
        card.locator(':scope > .result-disclosure > summary').click()
        card.get_by_role('button',name='读取中文全文',exact=True).click()
        expect(card.locator('[data-technical-source="patent"]')).to_be_visible()
        page.locator('#project-save').click()
        expect(page.locator('#project-status')).to_contain_text('已保存')
        before={key:len(calls[key]) for key in ('plan','search','rank','fulltext')}
        page.reload()
        expect(page.locator('#patent-smart-results')).to_be_visible()
        card=page.locator('#patent-smart-list .patent-smart-card').first
        card.locator(':scope > .result-disclosure > summary').click()
        expect(card).to_contain_text('合成权利要求')
        page.evaluate("document.addEventListener('technical-source-selected',event=>window.__selected=event.detail,{once:true})")
        card.locator('[data-technical-source="patent"]').click()
        selected=page.evaluate('window.__selected')
        assert selected['kind']=='patent' and selected['source_id']=='CN100000000A'
        assert selected['coverage']=='excerpt'
        assert selected['paragraphs']==[{'id':'cl:cl0001','text':'合成权利要求'}]
        assert before=={key:len(calls[key]) for key in before}


def test_project_initial_read_never_overwrites_edits_or_prior_save(page,app_server):
    with app_server(key=False) as (url,_):
        page.route('**/api/retrieval-status',lambda route:route.fulfill(json={'status':'unavailable'}))
        page.goto(url)
        expect(page.locator('#project-export')).to_be_visible()
        check=page.evaluate('''async()=>{
          const {initProjectPersistence}=await import('/static/project-storage.mjs');
          const {encodeProject}=await import('/static/project-state.mjs');
          const old=await encodeProject({metadata:{name:'old',notes:''},workspace:{text:'old'}});
          let resolveRead,markStarted,writes=0,value={text:'initial'};const started=new Promise(resolve=>{markStarted=resolve;});
          const host=document.createElement('div');document.body.append(host);
          const controller={captureProject:()=>value,validateProject:()=>{},restoreProject:next=>{value=next;}};
          const manager=initProjectPersistence({controllers:{workspace:controller},isBusy:()=>false,host,store:{load:()=>new Promise(resolve=>{resolveRead=resolve;markStarted();}),save:async()=>{writes++;}}});
          value={text:'new user edit'};document.body.dispatchEvent(new Event('input',{bubbles:true}));
          await started;resolveRead(old);await manager.ready;
          return {value,writes,status:host.querySelector('#project-status').textContent};
        }''')
        assert check['value']=={'text':'new user edit'} and check['writes']==0
        assert '当前输入已保留' in check['status']


def test_low_scored_patents_keep_fulltext_review_and_original_scores(page,app_server):
    from test_patent_smart_browser import install,make_plan
    with app_server(key=False) as (url,_):
        calls=install(page)
        page.goto(url)
        make_plan(page)
        page.locator('#patent-smart-search').click()
        expect(page.locator('#patent-smart-below-count')).to_contain_text('1')
        assert not page.locator('#patent-smart-below').evaluate('(el)=>el.open')
        page.locator('#patent-smart-below-count').click()
        card=page.locator('#patent-smart-below-list .patent-smart-card').first
        card.locator(':scope > .result-disclosure > summary').click()
        expect(card).to_contain_text('井下压力计')
        expect(card).to_contain_text('原始分：-3')
        card.get_by_role('button',name='读取中文全文',exact=True).click()
        expect(card.locator('[data-technical-source="patent"]')).to_be_visible()
        assert page.locator('#patent-smart-below').evaluate('(el)=>el.open')
        assert len(calls['fulltext'])==1


def test_import_rechecks_cached_evidence_before_displaying_matched_quote(page,app_server):
    from test_patent_evidence_browser import install,prepare
    with app_server(key=False) as (url,_):
        calls=install(page,['valid'],unit_selection=True)
        page.goto(url)
        card=prepare(page)
        card.get_by_role('button',name='生成专利证据卡',exact=True).click()
        expect(card.locator('.patent-evidence-current')).to_be_visible()
        with page.expect_download() as download:
            page.locator('#project-export').click()
        packet=json.loads(download.value.path().read_text(encoding='utf-8'))
        bad=page.evaluate('''async packet=>{const {decodeProject,encodeProject}=await import('/static/project-state.mjs');const state=await decodeProject(JSON.stringify(packet));const id=state.patentSmart.state.record.records[0].publication_number;state.patentSmart.state.record.evidence_cards[id].run.model_draft.technical_points[0].citations[0].quote='伪造引用';return await encodeProject(state);}''',packet)
        page.locator('#problem').fill('导入失败时保留当前项目')
        before={key:len(calls[key]) for key in ('plan','search','rank','fulltext','evidence')}
        page.locator('#project-file').set_input_files({'name':'tampered-evidence.json','mimeType':'application/json','buffer':json.dumps(bad,ensure_ascii=False).encode('utf-8')})
        expect(page.locator('#project-status')).to_contain_text('当前项目已保留')
        expect(page.locator('#problem')).to_have_value('导入失败时保留当前项目')
        assert '伪造引用' not in page.locator('#patent-smart-results').inner_text()
        page.locator('#project-file').set_input_files({'name':'valid-evidence.json','mimeType':'application/json','buffer':json.dumps(packet,ensure_ascii=False).encode('utf-8')})
        expect(page.locator('#project-status')).to_contain_text('已恢复')
        assert before=={key:len(calls[key]) for key in before}
