import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import * as smart from '../app/static/patent-smart-state.mjs';
const evidence=await import('../app/static/patent-evidence-state.mjs').catch(()=>null);
const source=()=>({query:'下压力',field:'title',page:1,position:0,publication_number:'CN105835964A',title:'汽车气动装置',status:'available',retrieved_at:'2026-10-20T12:00:00Z',provider:'CNIPA重点产业专利信息服务平台',source_url:'https://chinaip.cnipa.gov.cn/chinaip/index.html',claims:[{id:'cl0001',number:'1',text:'一种汽车气动装置，包括可调尾翼。'}],description:[{id:'p0001',number:'0001',text:'尾翼可通过调节角度改变下压力。'}],missing_sections:[],warnings:[]});
const canonical='{"publication_number":"CN105835964A","title":"汽车气动装置","status":"available","claims":[{"id":"cl0001","number":"1","text":"一种汽车气动装置，包括可调尾翼。"}],"description":[{"id":"p0001","number":"0001","text":"尾翼可通过调节角度改变下压力。"}]}';
const expectedHash=createHash('sha256').update(canonical).digest('hex');
test('source hash binds the ordered source text but ignores retrieval timestamp',async()=>{
 assert.ok(evidence,'证据卡模块尚未实现');
 assert.equal(await evidence.evidenceSourceHash(source()),expectedHash);
 assert.equal(await evidence.evidenceSourceHash({...source(),retrieved_at:'later',warnings:['后来提醒']}),expectedHash);
 assert.notEqual(await evidence.evidenceSourceHash({...source(),description:[{id:'p0001',number:'0001',text:'已变化'}]}),expectedHash);
});
const stateWithSource=()=>({record:{need_snapshot:'希望提升汽车下压力',ranking_query:'汽车下压力',query_snapshot:[{query:'下压力',field:'title'}],demand_snapshot:{problem:'原始需求'},records:[{publication_number:'CN105835964A',origins:[{query:'下压力',field:'title',page:1,position:0}]}],fulltexts_loaded:{CN105835964A:source()},evidence_cards:{}},evidence_pending:null,evidence_errors:{}});
const ref=()=>({section:'description',paragraph_id:'p0001',quote:'调节角度改变下压力'});
const run=()=>({schema_version:'patent-evidence-card/1.0',publication_number:'CN105835964A',title:'汽车气动装置',model:'deepseek-chat',generated_at:'2026-10-20T12:10:00Z',need_snapshot:'希望提升汽车下压力',ranking_query:'汽车下压力',source_snapshot:{...source(),source_hash:expectedHash},model_draft:{technical_points:[{text:'调节尾翼角度',citations:[ref()]}],conditions:[],limitations:[],relevance:{level:'direct',text:'涉及汽车下压力',citations:[ref()]},open_questions:['需要验证在目标车型上的表现']},citation_check:{status:'matched',citation_count:2},usage:{prompt_tokens:100,completion_tokens:20,total_tokens:120},scope_note:'引用核对不代表产业适用性已验证。'});
test('evidence request binds the original route and need, not edited form inputs',async()=>{
 let state={...stateWithSource(),need:'新输入',ranking_query:'新匹配需求',queries:[{query:'新词',field:'abstract'}]};
 state=await evidence.beginEvidence(state,'CN105835964A',7);
 assert.deepEqual(evidence.evidencePayload(state),{query:'下压力',field:'title',page:1,position:0,publication_number:'CN105835964A',ranking_query:'汽车下压力',need_snapshot:'希望提升汽车下压力',expected_source_hash:expectedHash});
});
test('whole evidence draft is rejected for false quote, wrong section, duplicate paragraph or mismatched hash',async()=>{
 const state=await evidence.beginEvidence(stateWithSource(),'CN105835964A',1);
 for(const mutate of [r=>r.model_draft.technical_points[0].citations[0].quote='不存在的句子',r=>r.model_draft.technical_points[0].citations[0].section='claims',r=>r.model_draft.technical_points[0].citations[0].paragraph_id='missing',r=>r.source_snapshot.claims.push({...r.source_snapshot.claims[0]}),r=>r.source_snapshot.source_hash='0'.repeat(64),r=>r.ranking_query='新需求',r=>r.publication_number='CN999999A',r=>r.citation_check.citation_count=99]){
  const response=run();mutate(response);await assert.rejects(()=>evidence.acceptEvidence(state,1,response),/引用|原文|标识|需求|段落|哈希|核对|数量/);
 }
 assert.deepEqual(state.record.evidence_cards,{});
});
test('failed regeneration preserves original AI draft and separately entered human notes',async()=>{
 let state=await evidence.beginEvidence(stateWithSource(),'CN105835964A',1);state=await evidence.acceptEvidence(state,1,run());
 state=evidence.setEvidenceNotes(state,'CN105835964A','人工核对：尚缺风洞试验。');
 state=await evidence.beginEvidence(state,'CN105835964A',2);state=evidence.failEvidence(state,2,'源数据已变化，请重新读取正文。');
 assert.equal(state.record.evidence_cards.CN105835964A.run.model_draft.technical_points[0].text,'调节尾翼角度');
 assert.equal(state.record.evidence_cards.CN105835964A.review_notes,'人工核对：尚缺风洞试验。');
 assert.match(state.evidence_errors.CN105835964A,/变化/);
});
test('regeneration stays pending until adoption and adoption retains old draft and notes',async()=>{
 let state=await evidence.beginEvidence(stateWithSource(),'CN105835964A',1);state=await evidence.acceptEvidence(state,1,run());state=evidence.setEvidenceNotes(state,'CN105835964A','手写备注');
 state=await evidence.beginEvidence(state,'CN105835964A',2);const fresh=run();fresh.model_draft.technical_points[0].text='新的可调尾翼思路';state=await evidence.acceptEvidence(state,2,fresh);
 assert.equal(state.record.evidence_cards.CN105835964A.run.model_draft.technical_points[0].text,'调节尾翼角度');
 assert.equal(state.record.evidence_cards.CN105835964A.pending_run.model_draft.technical_points[0].text,'新的可调尾翼思路');
 const kept=evidence.keepEvidence(state,'CN105835964A');assert.equal(kept.record.evidence_cards.CN105835964A.pending_run,null);assert.equal(kept.record.evidence_cards.CN105835964A.review_notes,'手写备注');
 state=evidence.adoptEvidence(state,'CN105835964A');assert.equal(state.record.evidence_cards.CN105835964A.run.model_draft.technical_points[0].text,'新的可调尾翼思路');assert.equal(state.record.evidence_cards.CN105835964A.history[0].run.model_draft.technical_points[0].text,'调节尾翼角度');assert.equal(state.record.evidence_cards.CN105835964A.history[0].review_notes,'手写备注');assert.equal(state.record.evidence_cards.CN105835964A.review_notes,'手写备注');assert.equal(state.record.evidence_cards.CN105835964A.notes_need_review,true);
});
test('late responses cannot overwrite a newer request or a changed source record',async()=>{
 const original=await evidence.beginEvidence(stateWithSource(),'CN105835964A',1);
 const newer=await evidence.beginEvidence(original,'CN105835964A',2);
 assert.equal(await evidence.acceptEvidence(newer,1,run()),newer);
 const changed=structuredClone(original);changed.record.fulltexts_loaded.CN105835964A.description[0].text='新版正文';
 await assert.rejects(()=>evidence.acceptEvidence(changed,1,run()),/正文|版本|变化/);
 const removed={...original,record:null};assert.equal(await evidence.acceptEvidence(removed,1,run()),removed);
});
test('unavailable or oversized full text is rejected before an evidence request exists',async()=>{
 for(const patch of [{status:'unavailable'},{description:[{id:'p0001',number:'1',text:'字'.repeat(40001)}]},{description:Array.from({length:400},(_,i)=>({id:`p${i}`,number:null,text:'正文'}))}]){
  const state=stateWithSource();Object.assign(state.record.fulltexts_loaded.CN105835964A,patch);
  await assert.rejects(()=>evidence.beginEvidence(state,'CN105835964A',1),/正文|40,000|400|不可用|段落/);assert.equal(state.evidence_pending,null);
 }
});
test('download keeps source snapshots, human notes and revisions while dropping untrusted fields',async()=>{
 let state=await evidence.beginEvidence(stateWithSource(),'CN105835964A',1);const response=run();response.secret='PRIVATE_MARKER';response.source_snapshot.credentials='PRIVATE_MARKER';response.model_draft.technical_points[0].citations[0].extra='PRIVATE_MARKER';
 state=await evidence.acceptEvidence(state,1,response);state=evidence.setEvidenceNotes(state,'CN105835964A','人工备注');
 const data=evidence.buildEvidenceExport(state,'CN105835964A','now');assert.equal(data.schema_version,'patent-evidence-card/1.0');assert.equal(data.review_notes,'人工备注');assert.equal(data.run.source_snapshot.description[0].id,'p0001');assert.doesNotMatch(JSON.stringify(data),/PRIVATE_MARKER/);
 data.run.title='下载后修改';assert.equal(state.record.evidence_cards.CN105835964A.run.title,'汽车气动装置');
});
const page=(n=1,id='CN105835964A')=>({query:'下压力',field:'title',page:n,page_size:10,reported_total:20,reported_pages:2,has_next:n<2,has_previous:n>1,upstream_count:1,invalid_count:0,duplicate_count:0,warnings:[],retrieved_at:'2026-10-20T12:00:00Z',records:[{publication_number:id,title:'汽车气动装置',applicants:[],ipc:[],page:n,position:0,source_rank:(n-1)*10+1,abstract:'汽车气动'}]});
test('matching export includes evidence cards, continuation retains them, and successful new search starts clean',()=>{
 let state=smart.createSmartState({problem:'汽车下压力',goals:[],contexts:[],existing_conditions:[],constraints:[],open_questions:[]});state=smart.editSmartInput(state,'queries',[{query:'下压力',field:'title'}]);state=smart.beginSmartRound(state);state=smart.acceptSmartPage(state,page());state=smart.finishSmartRound(state);
 state.record.evidence_cards={CN105835964A:{run:run(),review_notes:'备注',history:[],pending_run:null,notes_need_review:false,extra:'PRIVATE_MARKER'}};
 state=smart.beginSmartRound(state,true);state=smart.acceptSmartPage(state,page(2,'CN123456789A'));state=smart.finishSmartRound(state);
 assert.equal(state.record.evidence_cards.CN105835964A.review_notes,'备注');
 const data=smart.buildSmartExport(state,'now');assert.equal(data.schema_version,'cnipa-patent-matching/1.1');assert.equal(data.evidence_cards.CN105835964A.review_notes,'备注');assert.doesNotMatch(JSON.stringify(data),/PRIVATE_MARKER/);
 state=smart.beginSmartRound(state);state=smart.acceptSmartPage(state,page());assert.deepEqual(state.record.evidence_cards,{});
});
test('oversized model findings and questions reject instead of being silently truncated',async()=>{
 const state=await evidence.beginEvidence(stateWithSource(),'CN105835964A',1);
 for(const mutate of [r=>r.model_draft.technical_points[0].text='字'.repeat(501),r=>r.model_draft.open_questions=['问'.repeat(301)],r=>r.model_draft.relevance.text='字'.repeat(601)]){const response=run();mutate(response);await assert.rejects(()=>evidence.acceptEvidence(state,1,response),/长度|限制/);}
});
test('source metadata must identify the official snapshot and coherent missing sections',async()=>{
 const state=await evidence.beginEvidence(stateWithSource(),'CN105835964A',1);
 for(const mutate of [r=>r.source_snapshot.provider='其他来源',r=>r.source_snapshot.source_url='https://example.com/',r=>r.source_snapshot.missing_sections=['description']]){const response=run();mutate(response);await assert.rejects(()=>evidence.acceptEvidence(state,1,response),/来源|原文|缺失/);}
});
