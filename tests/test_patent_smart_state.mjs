import test from 'node:test';
import assert from 'node:assert/strict';
import * as smart from '../app/static/patent-smart-state.mjs';

const draft = () => ({problem:'汽车下压力', goals:[], contexts:['汽车'], existing_conditions:[], constraints:[], open_questions:['猜测尾翼']});
const item = (id='CN100A', page=1, position=0) => ({publication_number:id,title:'汽车气动',application_number:null,applicants:[],publication_date:null,application_date:null,ipc:[],abstract:'减少升力',source_rank:(page-1)*10+position+1,page,position});
const page = (query='下压力', n=1, records=[item('CN100A',n)], extra={}) => ({query,field:'title',page:n,page_size:10,reported_total:628,reported_pages:63,has_next:true,has_previous:n>1,upstream_count:records.length,invalid_count:0,duplicate_count:0,records,warnings:[],retrieved_at:'2026-10-20T12:00:00Z',...extra});
const initial = () => smart.editSmartInput(smart.createSmartState(draft()),'queries',[{query:'下压力',field:'title'},{query:'气动',field:'title'}]);
const searched = () => {
 let state=smart.beginSmartRound(initial());
 state=smart.acceptSmartPage(state,page());
 state=smart.acceptSmartPage(state,page('气动',1,[item(),item('CN200A',1,1)]));
 return smart.finishSmartRound(state);
};
const scores = (rows) => ({ranking_query:'汽车下压力', records:rows, score_transform:'tanh_half_logit_v1', thresholds:{recommended:{lower:0,upper:1,lower_inclusive:true,upper_inclusive:true},supplementary:{lower:-.5,upper:0,lower_inclusive:true,upper_inclusive:false},below_threshold:{lower:-1,upper:-.5,lower_inclusive:true,upper_inclusive:false}},rerank:{status:'succeeded',error:null,metadata:{model:'BAAI/bge-reranker-v2-m3',revision:'953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e',device:'cuda:0',dtype:'float16',max_length:512,query_max_tokens:192,batch_size:3,duration_ms:12}}});
const score=(id,raw=2)=>({publication_number:id,raw_score:raw,score:Math.tanh(raw/2),display_group:raw>=0?'recommended':raw>=-1?'supplementary':'below_threshold',rerank_rank:1,unscored_reason:null,tokens_before:4,tokens_after:4,truncated:false,passage_used:'汽车气动\n减少升力',input_ids:[1,2,3,4]});

test('known demand defaults omit unconfirmed facts and preserve manual edits',()=>{
 let state=smart.createSmartState(draft());
 assert.doesNotMatch(state.need,/猜测/); assert.match(state.need,/汽车/);
 state=smart.editSmartInput(state,'need','手写需求');
 state=smart.syncSmartDemand(state,{...draft(),problem:'新问题'});
 assert.equal(state.need,'手写需求'); assert.match(state.ranking_query,/新问题/);
});

test('patent topical ranking leaves full conditions available to planning and saved evidence',()=>{
 const card={...draft(),problem:'  恢复工业网络通信  ',goals:[{text:'60秒内恢复'}],constraints:[{text:'本地部署，不得上传数据'}]};
 let state=smart.createSmartState(card);
 assert.equal(state.ranking_query,'恢复工业网络通信');
 assert.match(state.need,/60秒内恢复/);assert.match(state.need,/本地部署，不得上传数据/);
 state=smart.beginSmartRound(smart.editSmartInput(state,'queries',[{query:'工业网络',field:'title'}]));
 assert.equal(state.pending.record.ranking_query,'恢复工业网络通信');
 assert.match(state.pending.record.need_snapshot,/本地部署，不得上传数据/);
 assert.equal(state.pending.record.demand_snapshot.constraints[0].text,'本地部署，不得上传数据');
 state=smart.syncSmartDemand(state,{...card,problem:'保持网络可用',constraints:['预算5万元']});
 assert.equal(state.ranking_query,'保持网络可用');assert.match(state.need,/预算5万元/);
 state=smart.editSmartInput(state,'ranking_query','人工匹配需求');
 assert.equal(smart.syncSmartDemand(state,card).ranking_query,'人工匹配需求');
});
test('route validation rejects operators duplicate routes and overflow without silent truncation',()=>{
 assert.throws(()=>smart.beginSmartRound({...initial(),queries:[{query:'名称=下压力',field:'title'}]}),/关键字|字符/);
 assert.throws(()=>smart.beginSmartRound({...initial(),queries:Array(5).fill({query:'压力',field:'title'})}),/4/);
 assert.throws(()=>smart.beginSmartRound({...initial(),queries:[{query:'压力',field:'title'},{query:'压力',field:'title'}]}),/重复/);
 assert.throws(()=>smart.beginSmartRound({...initial(),ranking_query:'长'.repeat(601)}),/600/);
});
test('multiroute merge keeps all original locations and does not sum hit counts as a corpus total',()=>{
 const state=searched(); assert.equal(state.record.records.length,2);
 assert.deepEqual(state.record.records[0].origins.map(o=>[o.query,o.page,o.position]),[['下压力',1,0],['气动',1,0]]);
 assert.equal(state.record.records[0].origins[0].retrieved_at,'2026-10-20T12:00:00Z');
 assert.equal(state.record.routes[0].search_state.record.reported_total_latest,628);
 assert.equal(state.record.reported_total,undefined);
});
test('failed new search preserves previous record and first valid empty page commits a new checkpoint',()=>{
 let state=searched(); const old=state.record;
 state=smart.beginSmartRound(smart.editSmartInput(state,'queries',[{query:'新词',field:'title'}]));
 state=smart.failSmartRoute(state,'离线'); state=smart.finishSmartRound(state);
 assert.equal(state.record,old);
 state=smart.beginSmartRound(state); state=smart.acceptSmartPage(state,page('新词',1,[],{reported_total:0,reported_pages:0,has_next:false}));
 assert.equal(state.record.records.length,0); assert.equal(state.record.query_snapshot[0].query,'新词');
});
test('continuation uses immutable original queries and rejects repeated page without advancing',()=>{
 let state=smart.beginSmartRound(smart.editSmartInput(searched(),'queries',[{query:'新词',field:'abstract'}]),true);
 assert.deepEqual(smart.nextSmartRoute(state),{route_index:0,query:'下压力',field:'title',page:2});
 assert.throws(()=>smart.acceptSmartPage(state,page('下压力',2,[item('CN100A',2)])),/重复|新增/);
 assert.equal(state.record.routes[0].search_state.record.received_pages.length,1);
});
test('partial route failure retains successful route and retries failed route on next explicit round',()=>{
 let state=smart.beginSmartRound(initial());state=smart.acceptSmartPage(state,page());state=smart.failSmartRoute(state,'第二路离线');state=smart.finishSmartRound(state);
 assert.equal(state.record.records.length,1);assert.equal(state.record.routes[1].error,'第二路离线');
 state=smart.beginSmartRound(state,true); state=smart.acceptSmartPage(state,page('下压力',2,[item('CN300A',2)]));
 assert.deepEqual(smart.nextSmartRoute(state),{route_index:1,query:'气动',field:'title',page:1});
});
test('a score batch with extra ID or nonfinite transform commits no valid prefix',()=>{
 const state=searched();const original=state.record;
 assert.throws(()=>smart.acceptSmartScores(state,['CN100A','CN200A'],scores([score('CN100A'),score('CN200A'),score('CN999A')])),/评分|标识|数量/);
 assert.throws(()=>smart.acceptSmartScores(state,['CN100A','CN200A'],scores([score('CN100A'),{...score('CN200A'),score:NaN}])),/评分|分数/);
 assert.equal(state.record,original);assert.equal(state.record.records[0].score,null);
});
test('scores keep metadata and group negatives without manufacturing recommendations',()=>{
 let state=searched();state=smart.acceptSmartScores(state,['CN100A','CN200A'],scores([score('CN100A',-.5),score('CN200A',-3)]));
 const groups=smart.smartGroups(state);assert.equal(groups.recommended.length,0);assert.equal(groups.supplementary.length,1);assert.equal(groups.below_threshold.length,1);
 assert.equal(state.record.score_batches[0].rerank.metadata.model,'BAAI/bge-reranker-v2-m3');
});
test('fulltext uses first original route and rejects changed publication while retaining cached text',()=>{
 let state=smart.beginSmartFulltext(smart.editSmartInput(searched(),'queries',[{query:'新词',field:'abstract'}]),'CN100A');
 assert.deepEqual(smart.smartFulltextPayload(state),{query:'下压力',field:'title',page:1,position:0,publication_number:'CN100A'});
 const response={...smart.smartFulltextPayload(state),retrieved_at:'2026-10-20T12:01:00Z',status:'partial',title:'汽车气动',claims:[{id:'cl0001',number:'1',text:'权利要求'}],description:[],missing_sections:['description'],warnings:['缺少说明书']};
 state=smart.acceptSmartFulltext(state,response);assert.equal(state.record.fulltexts_loaded.CN100A.claims[0].id,'cl0001');
 state=smart.beginSmartFulltext(state,'CN100A');assert.throws(()=>smart.acceptSmartFulltext(state,{...response,publication_number:'CN999A'}),/不一致/);
 state=smart.failSmartFulltext(state,'失败');assert.equal(state.record.fulltexts_loaded.CN100A.claims[0].text,'权利要求');
});
test('export captures snapshots origins score batches failures and no internal controller state',()=>{
 let state=searched();state=smart.beginSmartRound(state,true);state=smart.finishSmartRound(state,'用户停止');
 const data=smart.buildSmartExport(state,'2026-10-20T13:00:00Z');assert.equal(data.schema_version,'cnipa-patent-matching/1.1');
 assert.equal(data.records[0].origins.length,2);assert.match(JSON.stringify(data),/用户停止/);assert.doesNotMatch(JSON.stringify(data),/search_state/);
 data.records[0].title='修改';assert.equal(state.record.records[0].title,'汽车气动');
});
test('untrusted model metadata and token evidence reject the whole batch',()=>{
 const state=searched(),ids=['CN100A','CN200A'];
 for(const field of ['revision','device','dtype','max_length','query_max_tokens','batch_size','duration_ms']){
  const response=scores(ids.map(id=>score(id)));response.rerank.metadata[field]='wrong';
  assert.throws(()=>smart.acceptSmartScores(state,ids,response),/模型|评分|运行/);
 }
 for(const bad of [{input_ids:[1]},{truncated:true},{tokens_after:513},{passage_used:''},{rerank_rank:0}])
  assert.throws(()=>smart.acceptSmartScores(state,ids,scores([score('CN100A'),{...score('CN200A'),...bad}])),/评分|输入/);
});
test('global ranks compare raw scores across batches and prior successes',()=>{
 let state=searched();state=smart.acceptSmartScores(state,['CN100A'],scores([score('CN100A',1)]));
 state=smart.acceptSmartScores(state,['CN200A'],scores([score('CN200A',3)]));
 assert.equal(state.record.records.find(r=>r.publication_number==='CN200A').rerank_rank,1);
 assert.equal(state.record.records.find(r=>r.publication_number==='CN100A').rerank_rank,2);
});
test('stopping an uncommitted attempt preserves old snapshot without adding old partial reasons',()=>{
 let state=searched();const previous=state.record;
 state=smart.beginSmartRound(smart.editSmartInput(state,'queries',[{query:'新词',field:'title'}]));
 state=smart.finishSmartRound(state,'用户停止');
 assert.equal(state.record,previous);assert.deepEqual(state.record.partial_reasons,[]);assert.match(state.errors.at(-1),/停止/);
});
test('later duplicate can provide a missing abstract without replacing original origin',()=>{
 let state=smart.beginSmartRound(initial());state=smart.acceptSmartPage(state,page('下压力',1,[{...item(),abstract:null}]));state=smart.acceptSmartPage(state,page('气动'));
 assert.equal(state.record.records[0].abstract,'减少升力');assert.equal(state.record.records[0].origins[0].query,'下压力');
});
test('a repeated patent on a partly new page retains its additional validated origin',()=>{
 let state=smart.beginSmartRound(searched(),true);
 state=smart.acceptSmartPage(state,page('下压力',2,[item('CN100A',2,0),item('CN300A',2,1)]));
 const record=state.record.records.find(r=>r.publication_number==='CN100A');
 assert.deepEqual(record.origins.map(origin=>[origin.query,origin.page,origin.position]),[['下压力',1,0],['气动',1,0],['下压力',2,0]]);
 assert.equal(state.record.records.filter(r=>r.publication_number==='CN100A').length,1);
});
test('score bounds and successful runtime consistency cannot be weakened by float tolerance',()=>{
 const state=searched();
 assert.throws(()=>smart.acceptSmartScores(state,['CN100A'],scores([{...score('CN100A',1000),score:1.0000000001}])),/评分|分数/);
 const response=scores([score('CN100A')]);response.rerank.error={code:'failed',message:'failed'};
 assert.throws(()=>smart.acceptSmartScores(state,['CN100A'],response),/评分|运行/);
});
test('score export drops unexpected threshold and metadata fields',()=>{
 let state=searched();const response=scores([score('CN100A')]);response.thresholds.secret='PRIVATE_MARKER';response.thresholds.recommended.extra='PRIVATE_MARKER';response.rerank.metadata.extra='PRIVATE_MARKER';
 state=smart.acceptSmartScores(state,['CN100A'],response);
 assert.doesNotMatch(JSON.stringify(smart.buildSmartExport(state,'now')),/PRIVATE_MARKER/);
});
