import test from 'node:test';
import assert from 'node:assert/strict';
import * as state from '../app/static/retrieval-state.mjs';
import {readSearchResponse} from '../app/static/retrieval-stream.mjs';
let recovery;
try { recovery = await import('../app/static/paper-recovery.mjs'); } catch { recovery = {}; }

const demand = () => ({problem:'设备噪声低于60分贝且不能更换主机',goals:[],contexts:[],existing_conditions:[],constraints:[],open_questions:[]});
const meta = {model:'BAAI/bge-reranker-v2-m3',revision:'fixed',device:'cpu',dtype:'float32',max_length:512,query_max_tokens:192,batch_size:3,duration_ms:5};
const score = (id, raw=2) => ({id,raw_score:raw,score:Math.tanh(raw/2),display_group:raw>=0?'recommended':Math.tanh(raw/2)>=-.5?'supplementary':'below_threshold',rerank_rank:1,unscored_reason:null,tokens_before:4,tokens_after:3,truncated:true,passage_used:'评分片段',input_ids:[1,2,3]});
const paper = i => ({id:`W${i}`,title:`论文${i}`,abstract:`完整摘要${i}`,abstract_status:'available',original_rank:i,...score(`W${i}`,-3)});
const record = (size=31) => ({provider:'OpenAlex',query:'old query',ranking_query:'企业长条件',retrieved_at:'2026-10-20T00:00:00Z',demand_snapshot:demand(),papers:Array.from({length:size},(_,i)=>paper(i+1)),
  source_acquisition:{status:'succeeded',pages:[{page:1,acquired_at:'2026-10-20T00:00:00Z'}]},coverage:{status:'complete',stop_reason:'exhausted',fetched_count:size,scored_count:size},rerank:{status:'succeeded',metadata:meta},score_transform:'tanh_half_logit_v1'});
const begin = value => recovery.beginPaperRecovery(value,{ranking_query:'fan noise',current_query:'new unsent query',demand_snapshot:demand(),started_at:'2026-10-25T00:00:00Z'});
const response = ids => ({schema_version:'paper-rerank-batch/1.0',status:'succeeded',source_basis:'reused_client_candidates',scores:ids.map((id,i)=>score(id,i+1)),metadata:meta});

test('paper default follows search topic, manual input survives edits and patent default stays unchanged',()=>{
  let current=state.createRetrievalState(demand());
  assert.equal(current.ranking_query,'');
  current=state.editInput(current,'query','  fan noise  ');
  assert.equal(current.ranking_query,'fan noise');
  current=state.syncDemand(current,{...demand(),problem:'改变企业条件'});
  assert.equal(current.ranking_query,'fan noise');
  current=state.editInput(current,'ranking_query','人工完整条件');
  current=state.editInput(current,'query','vibration');
  assert.equal(current.ranking_query,'人工完整条件');
  current=state.applySearchPlan(current,{query:'new assisted topic'});
  assert.equal(current.ranking_query,'人工完整条件');
  current=state.useSearchTopic(current);
  assert.equal(current.ranking_query,'new assisted topic');
  assert.equal(current.ranking_query_origin,'default');
  assert.equal(state.defaultRankingQuery(demand()),demand().problem);
  current=state.applySearchPlan(current,{query:'a new short topic'});
  assert.equal(current.ranking_query,'a new short topic');
});

test('restored old defaults and old scores are not silently rewritten by card synchronisation',()=>{
  const old={...state.createRetrievalState(demand()),query:'fan noise',ranking_query:demand().problem,record:record(1)};
  const unchanged=state.syncDemand(old,demand());
  assert.equal(unchanged.ranking_query,demand().problem);
  assert.equal(unchanged.record,old.record);
  const changed=state.syncDemand(old,{...demand(),problem:'新条件'});
  assert.equal(changed.ranking_query,demand().problem);
});

test('recovery starts a clean 30-item batch copy and preserves original acquisition provenance',()=>{
  const original=record();original.papers.push({...paper(32),abstract:null,abstract_status:'missing'});
  const before=structuredClone(original),run=begin(original);
  assert.deepEqual(original,before);
  assert.deepEqual(run.batches.map(batch=>batch.length),[30,1]);
  assert.equal(run.record.papers.filter(p=>p.raw_score!==null).length,0);
  assert.equal(run.record.papers[31].unscored_reason,'missing_abstract');
  assert.equal(run.record.query,'old query');
  assert.equal(run.record.retrieved_at,before.retrieved_at);
  assert.deepEqual(run.record.coverage,before.coverage);
  assert.deepEqual(run.record.source_acquisition,before.source_acquisition);
  assert.equal(run.record.local_rerank.current_query,'new unsent query');
  assert.equal(run.record.local_rerank.ranking_query,'fan noise');
  assert.deepEqual(Object.keys(run.batches[0][0]).sort(),['abstract','id','original_rank','title']);
  assert.equal(run.record.score_history.length,1);
  assert.ok(!JSON.stringify(run.record.score_history).includes('abstract'));
  assert.ok(!JSON.stringify(run.record.score_history).includes('input_ids'));
});

test('complete batches produce global stable ranks and keep all source fields untouched',()=>{
  const original=record();let run=begin(original);
  run=recovery.acceptPaperRecoveryBatch(run,response(run.batches[0].map(p=>p.id)));
  const last=response(['W31']);last.scores[0]=score('W31',100);
  run=recovery.acceptPaperRecoveryBatch(run,last);
  const saved=recovery.finishPaperRecovery(run,{finished_at:'2026-10-25T00:02:00Z'});
  assert.equal(saved.rerank.status,'succeeded');
  assert.equal(saved.local_rerank.scored_count,31);
  assert.equal(saved.papers[30].rerank_rank,1);
  assert.deepEqual(saved.papers.map(p=>p.id),original.papers.map(p=>p.id));
  assert.deepEqual(saved.source_acquisition,original.source_acquisition);
  assert.deepEqual(saved.coverage,original.coverage);
  assert.equal(saved.local_rerank.finished_at,'2026-10-25T00:02:00Z');
  assert.equal(saved.rerank.metadata.duration_ms,10);
});

test('invalid batches do not modify a good checkpoint or inherit any old scores',()=>{
  const run=begin(record());const before=structuredClone(run);
  for(const mutate of [r=>r.scores.pop(),r=>r.scores[0].id='W999',r=>r.scores[1].id=r.scores[0].id,
    r=>r.scores[0].score=Infinity,r=>r.scores[0].input_ids=[],r=>r.scores[0].display_group='below_threshold',
    r=>r.scores[0].truncated=false,r=>Object.assign(r.scores[0],{tokens_before:514,tokens_after:513,input_ids:Array(513).fill(1)})]){
    const bad=response(run.batches[0].map(p=>p.id));mutate(bad);
    assert.throws(()=>recovery.acceptPaperRecoveryBatch(run,bad));
    assert.deepEqual(run,before);
  }
});

for(const reason of ['user_stopped','not_ready'])test(`partial ${reason} keeps only current-round successful scores`,()=>{
  let run=begin(record());run=recovery.acceptPaperRecoveryBatch(run,response(run.batches[0].map(p=>p.id)));
  const saved=recovery.finishPaperRecovery(run,{reason,message:'本轮未完成',finished_at:'2026-10-25T00:01:00Z'});
  assert.equal(saved.papers.filter(p=>p.raw_score!==null).length,30);
  assert.equal(saved.papers[30].raw_score,null);
  assert.equal(saved.papers[30].unscored_reason,reason);
  assert.equal(saved.rerank.status,'partial');
  assert.equal(saved.local_rerank.stop_reason,reason);
});

test('only two bounded older score summaries survive subsequent reranks',()=>{
  let value=record(1);
  for(let i=0;i<4;i++){
    let run=begin(value);run=recovery.acceptPaperRecoveryBatch(run,response(['W1']));
    value=recovery.finishPaperRecovery(run,{finished_at:`2026-10-25T00:0${i}:00Z`});
  }
  assert.equal(value.score_history.length,2);
  const encoded=JSON.stringify(value.score_history);
  for(const forbidden of ['abstract','input_ids','passage_used','完整摘要'])assert.ok(!encoded.includes(forbidden));
});

test('diagnostics distinguish absent abstracts, unfinished scoring and negative evaluated papers',()=>{
  const value=record(1);value.papers.push({...paper(2),raw_score:null,score:null,display_group:'unscored',unscored_reason:'not_ready'},
    {...paper(3),abstract:null,abstract_status:'missing',raw_score:null,score:null,display_group:'unscored',unscored_reason:'missing_abstract'});
  const d=recovery.diagnosePaperRecord(value);
  assert.equal(d.missing_abstract,1);assert.equal(d.failed,1);assert.equal(d.negative,1);
  assert.equal(d.unscored_reasons.not_ready,1);
});

test('source cooldown is explicit, expires without claiming the database is ready and unknown stays unknown',()=>{
  const now=Date.parse('2026-10-25T00:00:00Z');
  assert.equal(recovery.paperSourceCooldown({state:'budget_exhausted',resets_at:'2026-10-25T01:00:00Z'},now).blocked,true);
  assert.equal(recovery.paperSourceCooldown({state:'rate_limited',retry_after_seconds:30,checked_at_ms:now},now+1000).blocked,true);
  const expired=recovery.paperSourceCooldown({state:'budget_exhausted',resets_at:'2026-10-25T01:00:00Z'},now+3601000);
  assert.equal(expired.blocked,false);assert.equal(expired.state,'budget_exhausted');
  assert.equal(recovery.paperSourceCooldown({state:'unknown'},now).blocked,false);
  assert.equal(recovery.paperSourceCooldown({state:'rate_limited'},now).blocked,false);
});

test('a changed model revision mid-round and malformed history are readable rejections',()=>{
  let run=begin(record());run=recovery.acceptPaperRecoveryBatch(run,response(run.batches[0].map(p=>p.id)));
  const changed=response(['W31']);changed.metadata={...meta,revision:'another revision'};
  assert.throws(()=>recovery.acceptPaperRecoveryBatch(run,changed),/模型/);
  assert.throws(()=>begin({...record(),score_history:'bad history'}),/历史/);
  assert.throws(()=>begin({...record(),score_history:[{scores:[null]}]}),/历史/);
  assert.throws(()=>recovery.validatePaperRecoveryRecord({...record(),score_history:'bad'}),/历史/);
});

test('source errors keep safe codes and retry diagnostics through JSON and streamed transport',async()=>{
  const error={code:'openalex_budget_exhausted',message:'预算已耗尽',diagnostics:{retry_after_seconds:60}};
  for(const response of [new Response(JSON.stringify({error}),{status:429,headers:{'content-type':'application/json'}}),
    new Response(JSON.stringify({type:'error',error})+'\n',{headers:{'content-type':'application/x-ndjson'}})]){
    await assert.rejects(readSearchResponse(response,()=>{}),failure=>failure.code===error.code&&failure.diagnostics.retry_after_seconds===60);
  }
});
