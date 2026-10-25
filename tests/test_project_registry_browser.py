"""Local project registry, migration and stale-tab protection; no model requests."""
import json
import pytest
from playwright.sync_api import expect

pytestmark=pytest.mark.browser


def open_project_page(page,url):
    page.route('**/api/retrieval-status',lambda route:route.fulfill(json={'status':'unavailable'}))
    page.goto(url)
    expect(page.locator('#project-status')).not_to_contain_text('正在检查')


def test_new_project_uses_initial_blank_and_switch_saves_each_projects_inputs(page,app_server):
    with app_server(key=False) as (url,calls):
        posts=[];page.on('request',lambda req:posts.append(req.url) if req.method=='POST' else None)
        open_project_page(page,url)
        page.locator('#project-name').fill('项目甲');page.locator('#problem').fill('甲的技术问题')
        page.locator('#search-query').fill('甲的查询');page.locator('#project-notes').fill('甲的备注')
        page.locator('#project-save').click();expect(page.locator('#project-status')).to_contain_text('已保存')
        first=page.locator('#project-select').input_value()
        page.locator('#project-new').click();expect(page.locator('#problem')).to_have_value('')
        expect(page.locator('#search-query')).to_have_value('');expect(page.locator('#project-notes')).to_have_value('')
        second=page.locator('#project-select').input_value();assert first!=second
        page.locator('#project-name').fill('项目乙');page.locator('#problem').fill('乙的技术问题')
        page.locator('#project-select').select_option(first)
        expect(page.locator('#problem')).to_have_value('甲的技术问题');expect(page.locator('#search-query')).to_have_value('甲的查询')
        expect(page.locator('#project-notes')).to_have_value('甲的备注')
        page.locator('#project-select').select_option(second);expect(page.locator('#problem')).to_have_value('乙的技术问题')
        page.reload();expect(page.locator('#project-name')).to_have_value('项目乙')
        assert page.locator('#project-select option').count()==2 and not calls and not posts


def test_json_import_defaults_to_new_project_and_keeps_current_work(page,app_server):
    with app_server(key=False) as (url,calls):
        open_project_page(page,url)
        page.locator('#project-name').fill('收到的样本');page.locator('#problem').fill('原始问题')
        with page.expect_download() as download:page.locator('#project-export').click()
        raw=download.value.path().read_bytes();packet=json.loads(raw)
        assert packet['schema_version']=='industry-tech-project/1.0'
        page.locator('#project-name').fill('当前工作');page.locator('#problem').fill('当前未保存的修改')
        page.locator('#project-file').set_input_files(dict(name='sample.json',mimeType='application/json',buffer=raw))
        expect(page.locator('#project-status')).to_contain_text('已恢复')
        expect(page.locator('#problem')).to_have_value('原始问题')
        assert page.locator('#project-select option').count()==2
        current=page.locator('#project-select option').filter(has_text='当前工作').get_attribute('value')
        page.locator('#project-select').select_option(current)
        expect(page.locator('#problem')).to_have_value('当前未保存的修改');assert not calls


def test_legacy_current_migration_is_atomic_and_never_overwrites_the_original(page,app_server):
    with app_server(key=False) as (url,calls):
        open_project_page(page,url)
        result=page.evaluate("""async()=>{
          const {createProjectStore}=await import('/static/project-storage.mjs');
          const factory={open:(_name,version)=>indexedDB.open('migration-regression',version)};
          const db=await new Promise((resolve,reject)=>{const r=factory.open('',1);r.onupgradeneeded=()=>r.result.createObjectStore('projects');r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error)});
          const legacy={schema_version:'old-test',text:'旧项目原始内容'};
          await new Promise((resolve,reject)=>{const tx=db.transaction('projects','readwrite');tx.objectStore('projects').put(legacy,'current');tx.oncomplete=resolve;tx.onerror=()=>reject(tx.error)});
          const a=createProjectStore(factory);const loaded=await a.load();const one=await a.list();
          await a.create({text:'新项目'},'新项目');const two=await a.list();
          const read=key=>new Promise((resolve,reject)=>{const r=db.transaction('projects').objectStore('projects').get(key);r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error)});
          const b=createProjectStore(factory);await b.load();const again=await b.list();
          return {loaded,legacy:await read('current'),backup:await read('legacy-current-backup'),one:one.projects.length,two:two.projects.length,again:again.projects.length};
        }""")
        assert result==dict(loaded=dict(schema_version='old-test',text='旧项目原始内容'),legacy=dict(schema_version='old-test',text='旧项目原始内容'),backup=dict(schema_version='old-test',text='旧项目原始内容'),one=1,two=2,again=2)
        assert not calls


def test_revision_conflict_blocks_stale_tab_overwrite_but_allows_explicit_copy(page,app_server):
    with app_server(key=False) as (url,calls):
        open_project_page(page,url)
        result=page.evaluate("""async()=>{
          const {createProjectStore}=await import('/static/project-storage.mjs');
          const factory={open:(_name,version)=>indexedDB.open('conflict-regression',version)};
          const a=createProjectStore(factory),b=createProjectStore(factory);
          await a.save({text:'最初'});await b.load();await a.save({text:'较新内容'});
          let code;try{await b.save({text:'另一标签旧稿'})}catch(e){code=e.code}
          const newest=await a.load();await b.create({text:'另一标签旧稿'},'另存副本');
          const listing=await b.list();
          return {code,newest,copy:await b.load(),count:listing.projects.length};
        }""")
        assert result==dict(code='project_conflict',newest=dict(text='较新内容'),copy=dict(text='另一标签旧稿'),count=2)
        assert not calls


def test_create_quota_failure_rolls_back_whole_workspace_and_active_pointer(page,app_server):
    with app_server(key=False) as (url,calls):
        open_project_page(page,url)
        page.locator('#project-name').fill('保留项目');page.locator('#problem').fill('保留的技术问题')
        page.locator('#search-query').fill('保留的查询');page.locator('#project-save').click()
        expect(page.locator('#project-status')).to_contain_text('已保存')
        original=page.locator('#project-select').input_value()
        page.evaluate("""id=>{const put=IDBObjectStore.prototype.put;window.restorePut=()=>{IDBObjectStore.prototype.put=put};IDBObjectStore.prototype.put=function(value,key){if(typeof key==='string'&&key.startsWith('project:')&&key!=='project:'+id)throw new DOMException('quota','QuotaExceededError');return put.call(this,value,key)}}""",original)
        page.locator('#project-new').click();expect(page.locator('#project-status')).to_contain_text('当前项目已保留')
        expect(page.locator('#project-name')).to_have_value('保留项目');expect(page.locator('#problem')).to_have_value('保留的技术问题')
        expect(page.locator('#search-query')).to_have_value('保留的查询');assert page.locator('#project-select').input_value()==original
        assert page.locator('#project-select option').count()==1
        page.evaluate('window.restorePut()');page.reload();expect(page.locator('#problem')).to_have_value('保留的技术问题')
        assert not calls


def test_unchanged_stale_tab_cannot_report_saved_over_a_newer_project(page,app_server):
    with app_server(key=False) as (url,calls):
        open_project_page(page,url)
        page.locator('#project-name').fill('共享标签的项目');page.locator('#problem').fill('旧内容')
        page.locator('#project-save').click();expect(page.locator('#project-status')).to_contain_text('已保存')
        original=page.locator('#project-select').input_value()
        other=page.context.new_page();open_project_page(other,url)
        expect(other.locator('#problem')).to_have_value('旧内容')
        page.locator('#problem').fill('另一标签保存的新内容');page.locator('#project-save').click()
        expect(page.locator('#project-status')).to_contain_text('已保存')
        other.locator('#project-save').click()
        expect(other.locator('#project-status')).to_contain_text('其他标签页')
        expect(other.locator('#problem')).to_have_value('旧内容')
        other.locator('#project-copy').click();expect(other.locator('#project-status')).to_contain_text('另存当前副本')
        assert other.locator('#project-select option').count()==2
        other.locator('#project-select').select_option(original)
        expect(other.locator('#problem')).to_have_value('另一标签保存的新内容');assert not calls
        other.close()


def test_edit_during_initial_load_requires_copy_or_restore_before_saving(page,app_server):
    with app_server(key=False) as (url,calls):
        open_project_page(page,url)
        result=page.evaluate("""async()=>{
          const {createProjectStore,initProjectPersistence}=await import('/static/project-storage.mjs');
          const {encodeProject,decodeProject}=await import('/static/project-state.mjs');
          const base=createProjectStore({open:(_name,v)=>indexedDB.open('initial-race-regression',v)});
          await base.save(await encodeProject({metadata:{name:'以前的项目',notes:''},workspace:{text:'以前的内容'}}),'以前的项目');
          let release;const gate=new Promise(resolve=>{release=resolve});let value={text:'空白'};
          const host=document.createElement('div');document.body.append(host);
          const controller={captureProject:()=>value,validateProject:()=>{},restoreProject:s=>{value=s}};
          const manager=initProjectPersistence({controllers:{workspace:controller},isBusy:()=>false,host,store:{...base,load:async()=>{await gate;return base.load()}}});
          value={text:'加载完成前的新输入'};document.body.dispatchEvent(new Event('input',{bubbles:true}));release();await manager.ready;await manager.flush();
          const saved=await decodeProject(JSON.stringify(await base.load()));
          return {value,saved:saved.workspace,status:host.querySelector('#project-status').textContent};
        }""")
        assert result['value']==dict(text='加载完成前的新输入')
        assert result['saved']==dict(text='以前的内容')
        assert '另存' in result['status'] and not calls


def test_five_isolated_clients_keep_independent_local_projects(browser,app_server):
    with app_server(key=False) as (url,calls):
        contexts=[browser.new_context() for _ in range(5)]
        try:
            pages=[c.new_page() for c in contexts]
            for i,p in enumerate(pages):
                open_project_page(p,url);p.locator('#project-name').fill(f'成员{i+1}项目')
                p.locator('#problem').fill(f'成员{i+1}独立需求');p.locator('#project-save').click()
                expect(p.locator('#project-status')).to_contain_text('已保存')
            ids=[p.locator('#project-select').input_value() for p in pages];assert len(set(ids))==5
            for i,p in enumerate(pages):
                p.reload();expect(p.locator('#problem')).to_have_value(f'成员{i+1}独立需求')
                # Controllers restore before the asynchronous catalog refresh completes.
                expect(p.locator('#project-select option')).to_have_count(1)
                expect(p.locator('#project-select')).to_be_enabled()
            assert not calls
        finally:
            for c in contexts:c.close()


def test_busy_file_selection_is_cleared_without_importing_or_changing_active_project(page,app_server):
    with app_server(key=False) as (url,calls):
        open_project_page(page,url)
        raw=page.evaluate("""async()=>{
          const {createProjectStore,initProjectPersistence}=await import('/static/project-storage.mjs');const {encodeProject}=await import('/static/project-state.mjs');
          let value={text:'当前工作'},busy=false;const host=document.createElement('div');host.id='busy-registry';document.body.append(host);
          const store=createProjectStore({open:(_n,v)=>indexedDB.open('busy-regression',v)});
          const manager=initProjectPersistence({controllers:{workspace:{captureProject:()=>value,validateProject:()=>{},restoreProject:s=>{value=s}}},isBusy:()=>busy,host,store});await manager.ready;await manager.flush();
          window.setRegistryBusy=v=>{busy=v;manager.setLocked(v)};window.registryValue=()=>value;
          return JSON.stringify(await encodeProject({metadata:{name:'导入项目',notes:''},workspace:{text:'外来内容'}}));
        }""")
        page.evaluate('window.setRegistryBusy(true)')
        expect(page.locator('#busy-registry #project-new')).to_be_disabled()
        page.locator('#busy-registry #project-file').set_input_files(dict(name='busy.json',mimeType='application/json',buffer=raw.encode('utf-8')))
        expect(page.locator('#busy-registry #project-status')).to_contain_text('请等待')
        assert page.evaluate("document.querySelector('#busy-registry #project-file').value")==''
        assert page.evaluate('window.registryValue()')==dict(text='当前工作')
        assert page.locator('#busy-registry #project-select option').count()==1 and not calls


def test_input_during_saved_catalog_refresh_aborts_switch_without_losing_new_edits(page,app_server):
    with app_server(key=False) as (url,calls):
        open_project_page(page,url)
        page.evaluate("""async()=>{
          const {createProjectStore,initProjectPersistence}=await import('/static/project-storage.mjs');
          let value={text:'空白'},pause=false,release,started;const gate=new Promise(r=>{release=r});window.registryPauseStarted=new Promise(r=>{started=r});
          const base=createProjectStore({open:(_n,v)=>indexedDB.open('switch-race-regression',v)});
          const host=document.createElement('div');host.id='switch-race';document.querySelector('main').append(host);
          const store={...base,list:async()=>{if(pause){started();await gate;}return base.list()}};
          const manager=initProjectPersistence({controllers:{workspace:{captureProject:()=>value,validateProject:()=>{},restoreProject:s=>{value=s}}},isBusy:()=>false,host,store});
          await manager.ready;value={text:'当前项目'};await manager.flush();pause=true;
          window.registryRaceEdit=()=>{value={text:'保存列表等待期间的新输入'};document.body.dispatchEvent(new Event('input',{bubbles:true}));pause=false;release()};
          window.registryRaceValue=()=>value;
        }""")
        page.locator('#switch-race #project-new').click();page.evaluate('window.registryPauseStarted')
        page.evaluate('window.registryRaceEdit()')
        expect(page.locator('#switch-race #project-status')).to_contain_text('当前项目已保留')
        assert page.evaluate('window.registryRaceValue()')==dict(text='保存列表等待期间的新输入')
        assert page.locator('#switch-race #project-select option').count()==1 and not calls


def test_input_during_copy_encoding_cannot_be_overwritten_by_older_snapshot(page,app_server):
    import re
    with app_server(key=False) as (url,calls):
        open_project_page(page,url)
        page.evaluate("""async()=>{
          const {createProjectStore,initProjectPersistence}=await import('/static/project-storage.mjs');
          let value={text:'captured-before-copy'};
          const host=document.createElement('div');host.id='copy-race';document.querySelector('main').append(host);
          const store=createProjectStore({open:(_n,v)=>indexedDB.open('copy-race-regression',v)});
          const manager=initProjectPersistence({controllers:{workspace:{captureProject:()=>value,validateProject:()=>{},restoreProject:s=>{value=s}}},isBusy:()=>false,host,store});
          await manager.ready;await manager.flush();
          let first=true,started,release;const gate=new Promise(r=>{release=r});window.copyPauseStarted=new Promise(r=>{started=r});
          const nativeDigest=crypto.subtle.digest.bind(crypto.subtle);
          crypto.subtle.digest=async(...args)=>{if(first){first=false;started();await gate;}return nativeDigest(...args)};
          window.copyRaceEdit=()=>{value={text:'typed-during-copy'};document.body.dispatchEvent(new Event('input',{bubbles:true}));release()};
          window.copyRaceValue=()=>value;
        }""")
        page.locator('#copy-race #project-copy').click()
        page.evaluate('window.copyPauseStarted')
        page.evaluate('window.copyRaceEdit()')
        expect(page.locator('#copy-race #project-status')).to_contain_text(re.compile('另存当前副本|当前项目已保留'))
        assert page.evaluate('window.copyRaceValue()')==dict(text='typed-during-copy')
        assert page.locator('#copy-race #project-select option').count()==1 and not calls


def test_copy_digest_wait_cannot_restore_older_snapshot_over_new_input(page,app_server):
    with app_server(key=False) as (url,calls):
        open_project_page(page,url)
        page.locator('#project-name').fill('复制竞态原项目');page.locator('#problem').fill('复制前的已保存内容')
        page.locator('#project-save').click();expect(page.locator('#project-status')).to_contain_text('已保存')
        original=page.locator('#project-select').input_value()
        page.evaluate("""()=>{
          const digest=crypto.subtle.digest.bind(crypto.subtle);let first=true,release,started;
          const gate=new Promise(resolve=>{release=resolve});window.copyDigestStarted=new Promise(resolve=>{started=resolve});
          crypto.subtle.digest=async(...args)=>{if(first){first=false;started();await gate;}return digest(...args)};
          window.releaseCopyDigest=()=>{crypto.subtle.digest=digest;release()};
        }""")
        page.locator('#project-copy').click();page.evaluate('window.copyDigestStarted')
        page.locator('#problem').fill('复制等待期间新输入，不能丢失')
        page.evaluate('window.releaseCopyDigest()')
        expect(page.locator('#project-copy')).to_be_enabled()
        expect(page.locator('#problem')).to_have_value('复制等待期间新输入，不能丢失')
        expect(page.locator('#project-status')).to_contain_text('当前项目已保留')
        assert page.locator('#project-select').input_value()==original
        assert page.locator('#project-select option').count()==1
        assert not calls
