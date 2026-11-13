import test from 'node:test';
import assert from 'node:assert/strict';
import * as stream from '../app/static/retrieval-stream.mjs';

const paper = (n) => ({id:`W${n}`, title:`论文${n}`, original_rank:n, abstract:'摘要', abstract_status:'available', raw_score:null, score:null, display_group:'unscored', rerank_rank:null, unscored_reason:'not_run'});
const base = () => ({provider:'OpenAlex', papers:[], upstream_count:0, invalid_count:0, duplicate_count:0,
  rerank:{status:'not_applicable',metadata:null}, coverage:{status:'running',stage:'fetching',stop_reason:null,reported_total_initial:3,reported_total_max:3,pages_fetched:0}});
const page = () => ({type:'page', papers:[paper(1),paper(2)], totals:{upstream_count:2,invalid_count:0,duplicate_count:0,reported_total:3},coverage:{...base().coverage,pages_fetched:1,fetched_count:2}});

test('stopping after a received page retains candidates with explicit incomplete coverage', () => {
  let state = stream.createStreamState();
  state = stream.applyStreamEvent(state,{type:'start',record:base()});
  state = stream.applyStreamEvent(state,page());
  const record = stream.interruptedRecord(state,'user_stopped');
  assert.equal(record.papers.length,2);
  assert.equal(record.coverage.status,'partial');
  assert.equal(record.coverage.stop_reason,'user_stopped');
  assert.equal(record.coverage.remaining_reported,1);
  assert.equal(record.coverage.unscored_count,2);
  assert.ok(record.papers.every(p=>p.unscored_reason==='user_stopped'));
  assert.equal(record.rerank.error.code,'user_stopped');
  assert.equal('source_acquisition' in record,false);
});

for(const hadScores of [false,true])test(`stopping after a BGE failure checkpoint preserves its error and ${hadScores?'earlier scores':'unscored candidates'}`,()=>{
  const state=stream.applyStreamEvent(stream.createStreamState(),{type:'start',record:base()});
  stream.applyStreamEvent(state,page());
  const acquisition={status:'fetching',cache_status:'not_used',pages:[{page:1,acquired_at:'2026-10-25T01:00:04+00:00'}]};
  if(hadScores)stream.applyStreamEvent(state,{type:'scores',papers:[{id:'W1',raw_score:2,score:Math.tanh(1),display_group:'recommended'}],
    rerank:{status:'succeeded',metadata:{model:'fixed'},batches_completed:1},
    coverage:{...page().coverage,stage:'scoring'},source_acquisition:acquisition});
  const scoringError={code:'inference_failed',message:'本地模型评分失败，已校验的评分与候选保留。'};
  stream.applyStreamEvent(state,{type:'scores',papers:[],
    rerank:{status:hadScores?'partial':'failed',error:scoringError,metadata:hadScores?{model:'fixed'}:null,batches_completed:hadScores?1:0},
    coverage:{...page().coverage,stage:'scoring'},source_acquisition:acquisition});
  const before=structuredClone(state.record),record=stream.interruptedRecord(state,'user_stopped');
  assert.deepEqual(record.rerank.error,scoringError);
  assert.equal(record.rerank.status,hadScores?'partial':'failed');
  assert.equal(record.coverage.operation_stop_reason,'user_stopped');
  assert.equal(record.coverage.operation_complete,false);
  assert.equal(record.coverage.status,'partial');
  assert.deepEqual(record.source_acquisition,{...acquisition,status:'partial'});
  assert.equal(record.papers.length,2);
  assert.equal(record.coverage.scored_count,hadScores?1:0);
  assert.equal(record.papers[0].score,hadScores?Math.tanh(1):null);
  assert.ok(record.papers.filter(p=>p.raw_score===null).every(p=>p.unscored_reason==='inference_failed'));
  assert.deepEqual(state.record,before);
});

test('interruption retains backend acquisition timestamps and finalizes an unfinished fetch as partial',()=>{
  const initial={...base(),source_acquisition:{status:'fetching',cache_status:'not_used',pages:[]}};
  const state=stream.applyStreamEvent(stream.createStreamState(),{type:'start',record:initial});
  const checkpoint={...page(),source_acquisition:{status:'fetching',cache_status:'not_used',
    pages:[{page:1,acquired_at:'2026-10-25T01:00:04+00:00'}]}};
  stream.applyStreamEvent(state,checkpoint);
  const before=structuredClone(state.record);
  const record=stream.interruptedRecord(state,'connection_lost');
  assert.deepEqual(record.source_acquisition,{status:'partial',cache_status:'not_used',
    pages:[{page:1,acquired_at:'2026-10-25T01:00:04+00:00'}]});
  assert.deepEqual(state.record,before);
  checkpoint.source_acquisition.pages[0].acquired_at='2026-10-25T01:00:59+00:00';
  assert.equal(state.record.source_acquisition.pages[0].acquired_at,'2026-10-25T01:00:04+00:00');
});

test('score checkpoints preserve completed or limited acquisition independently of scoring interruption',()=>{
  for(const [status,stop_reason]of [['succeeded','exhausted'],['partial','openalex_rate_limited']]){
    const state=stream.applyStreamEvent(stream.createStreamState(),{type:'start',record:base()});
    stream.applyStreamEvent(state,page());
    stream.applyStreamEvent(state,{type:'scores',papers:[{id:'W1',raw_score:1,score:.46}],
      rerank:{status:'succeeded',metadata:{model:'fixed'}},
      source_acquisition:{status,cache_status:'not_used',pages:[{page:1,acquired_at:'2026-10-25T01:00:04+00:00'}]},
      coverage:{...page().coverage,stage:'scoring',stop_reason}});
    const record=stream.interruptedRecord(state,'user_stopped');
    assert.deepEqual(record.source_acquisition,{status,cache_status:'not_used',
      pages:[{page:1,acquired_at:'2026-10-25T01:00:04+00:00'}]});
    assert.equal(record.coverage.operation_complete,false);
  }
});

test('interleaved scoring is not evidence that fetching finished, including legacy streams',()=>{
  for(const withAcquisition of [true,false]){
    const state=stream.applyStreamEvent(stream.createStreamState(),{type:'start',record:base()});
    stream.applyStreamEvent(state,page());
    const scoreEvent={type:'scores',papers:[{id:'W1',raw_score:2,score:Math.tanh(1),display_group:'recommended'}],
      rerank:{status:'partial',metadata:null},coverage:{...page().coverage,stage:'scoring',stop_reason:null}};
    if(withAcquisition)scoreEvent.source_acquisition={status:'fetching',cache_status:'not_used',pages:[{page:1,acquired_at:'2026-10-25T01:00:04+00:00'}]};
    stream.applyStreamEvent(state,scoreEvent);
    const before=structuredClone(state.record),record=stream.interruptedRecord(state,'user_stopped');
    assert.equal(record.coverage.status,'partial');
    assert.equal(record.coverage.stop_reason,'user_stopped');
    assert.equal(record.coverage.operation_stop_reason,'user_stopped');
    assert.equal(record.coverage.scored_count,1);
    assert.equal(record.coverage.remaining_reported,1);
    assert.equal(record.papers[0].score,Math.tanh(1));
    assert.deepEqual(state.record,before);
    if(withAcquisition)assert.equal(record.source_acquisition.status,'partial');
  }
});

test('unfinished acquisition cannot inherit a contradictory exhausted flag from a score checkpoint',()=>{
  const state=stream.applyStreamEvent(stream.createStreamState(),{type:'start',record:base()});
  stream.applyStreamEvent(state,page());
  stream.applyStreamEvent(state,{type:'scores',papers:[{id:'W1',raw_score:2,score:Math.tanh(1),display_group:'recommended'}],
    rerank:{status:'partial',metadata:null},coverage:{...page().coverage,stage:'scoring',stop_reason:'exhausted'},
    source_acquisition:{status:'fetching',cache_status:'not_used',pages:[{page:1,acquired_at:'2026-10-25T01:00:04+00:00'}]}});
  const record=stream.interruptedRecord(state,'connection_lost');
  assert.equal(record.coverage.status,'partial');
  assert.equal(record.coverage.stop_reason,'connection_lost');
  assert.equal(record.source_acquisition.status,'partial');
  assert.equal(record.coverage.remaining_reported,1);
});

test('exhausted empty page keeps no-results acquisition when the completion event is lost',()=>{
  const state=stream.applyStreamEvent(stream.createStreamState(),{type:'start',record:base()});
  stream.applyStreamEvent(state,{...page(),papers:[],totals:{reported_total:0,upstream_count:0,invalid_count:0,duplicate_count:0},
    coverage:{...page().coverage,reported_total_initial:0,reported_total_max:0,stop_reason:'exhausted'},
    source_acquisition:{status:'no_results',cache_status:'not_used',pages:[{page:1,acquired_at:'2026-10-25T01:00:04+00:00'}]}});
  const record=stream.interruptedRecord(state,'connection_lost');
  assert.equal(record.source_acquisition?.status,'no_results');
  assert.equal(record.source_acquisition.pages[0].acquired_at,'2026-10-25T01:00:04+00:00');
});

test('malformed optional acquisition metadata cannot destroy the last good checkpoint',()=>{
  const state=stream.applyStreamEvent(stream.createStreamState(),{type:'start',record:base()});
  const before=structuredClone(state.record);
  assert.throws(()=>stream.applyStreamEvent(state,{...page(),source_acquisition:{status:'fetching',cache_status:'not_used',pages:null}}),/记录|格式/);
  assert.deepEqual(state.record,before);
  assert.equal(state.hasPage,false);
});

test('validated batch updates survive interruption and ranks span all received batches', () => {
  let state = stream.applyStreamEvent(stream.createStreamState(),{type:'start',record:base()});
  state = stream.applyStreamEvent(state,page());
  state = stream.applyStreamEvent(state,{type:'scores',papers:[{id:'W1',raw_score:1,score:.46,display_group:'recommended',rerank_rank:1}],rerank:{status:'succeeded',metadata:{model:'fixed'}},coverage:{...page().coverage,status:'complete',stop_reason:'exhausted'}});
  const record = stream.interruptedRecord(state,'connection_lost');
  assert.equal(record.papers[0].score,.46);
  assert.equal(record.papers[0].rerank_rank,1);
  assert.equal(record.papers[1].score,null);
  assert.equal(record.rerank.status,'partial');
  assert.equal(record.coverage.status,'complete');
  assert.equal(record.coverage.operation_stop_reason,'connection_lost');
  assert.equal(record.coverage.scored_count,1);
});

test('live ranks span score batches with original-rank ties while source order and values stay intact',()=>{
  const state=stream.applyStreamEvent(stream.createStreamState(),{type:'start',record:base()});
  const originals=[paper(1),paper(2),paper(3),paper(4)].map(p=>({...p,source_url:`https://openalex.org/${p.id}`}));
  stream.applyStreamEvent(state,{...page(),papers:originals,
    totals:{upstream_count:4,invalid_count:0,duplicate_count:0,reported_total:4},
    coverage:{...page().coverage,reported_total_max:4,fetched_count:4}});
  const apply=papers=>stream.applyStreamEvent(state,{type:'scores',papers,rerank:{status:'partial',metadata:null},
    coverage:{...page().coverage,stage:'scoring',reported_total_max:4,fetched_count:4}});
  apply([{id:'W1',raw_score:1,score:Math.tanh(.5),display_group:'recommended',rerank_rank:1}]);
  assert.deepEqual(state.record.papers.map(p=>p.rerank_rank),[1,null,null,null]);
  apply([{id:'W2',raw_score:2,score:Math.tanh(1),display_group:'recommended',rerank_rank:1},
    {id:'W3',raw_score:2,score:Math.tanh(1),display_group:'recommended',rerank_rank:2}]);
  assert.deepEqual(state.record.papers.map(p=>p.rerank_rank),[3,1,2,null]);
  assert.deepEqual(state.record.papers.map(p=>[p.id,p.original_rank,p.title,p.source_url]),
    originals.map(p=>[p.id,p.original_rank,p.title,p.source_url]));
  assert.deepEqual(state.record.papers.map(p=>[p.raw_score,p.score]),
    [[1,Math.tanh(.5)],[2,Math.tanh(1)],[2,Math.tanh(1)],[null,null]]);
  const interrupted=stream.interruptedRecord(state,'user_stopped');
  assert.deepEqual(interrupted.papers.map(p=>p.rerank_rank),[3,1,2,null]);
  assert.deepEqual(interrupted.papers.map(p=>p.id),['W1','W2','W3','W4']);
});

test('an interruption before a valid page cannot replace a previous result with an empty checkpoint', () => {
  let state = stream.applyStreamEvent(stream.createStreamState(),{type:'start',record:base()});
  assert.equal(stream.interruptedRecord(state,'user_stopped'),null);
  assert.throws(()=>stream.applyStreamEvent(state,{type:'scores',papers:[{id:'unknown',raw_score:1}],coverage:{}}),/记录|候选|顺序/);
});

test('scoring interruption retains an earlier retrieval limit as a separate cause',()=>{
  let state=stream.applyStreamEvent(stream.createStreamState(),{type:'start',record:base()});
  state=stream.applyStreamEvent(state,page());
  state.record.coverage={...page().coverage,status:'partial',stage:'scoring',stop_reason:'openalex_rate_limited'};
  const output=stream.interruptedRecord(state,'user_stopped');
  assert.equal(output.coverage.status,'partial');
  assert.equal(output.coverage.stop_reason,'openalex_rate_limited');
  assert.equal(output.coverage.operation_stop_reason,'user_stopped');
});

test('a malformed score event cannot commit its valid prefix to the retained checkpoint',()=>{
  let state=stream.applyStreamEvent(stream.createStreamState(),{type:'start',record:base()});
  state=stream.applyStreamEvent(state,page());
  const before=structuredClone(state.record);
  assert.throws(()=>stream.applyStreamEvent(state,{type:'scores',papers:[
    {id:'W1',raw_score:123,score:.99,display_group:'recommended'},
    {id:'UNKNOWN',raw_score:456,score:1,display_group:'recommended'},
  ],rerank:{status:'succeeded'},coverage:{status:'complete'}}),/记录|候选/);
  assert.deepEqual(state.record,before);
  assert.equal(stream.interruptedRecord(state,'connection_lost').coverage.scored_count,0);
});

test('missing score coverage or metadata cannot destroy the previous checkpoint',()=>{
  for (const missing of ['coverage','rerank']) {
    let state=stream.applyStreamEvent(stream.createStreamState(),{type:'start',record:base()});
    state=stream.applyStreamEvent(state,page());
    const before=structuredClone(state.record);
    const event={type:'scores',papers:[{id:'W1',raw_score:1,score:.46,display_group:'recommended'}],
      coverage:page().coverage,rerank:{status:'succeeded'}};
    delete event[missing];
    assert.throws(()=>stream.applyStreamEvent(state,event),/记录|格式/);
    assert.deepEqual(state.record,before);
    assert.equal(stream.interruptedRecord(state,'connection_lost').coverage.scored_count,0);
  }
});

test('reader handles UTF8 split across chunks and returns only a terminal record', async () => {
  const record = base(); record.papers=[paper(1)];
  const bytes = new TextEncoder().encode(JSON.stringify({type:'start',record:base()})+'\n'+JSON.stringify({type:'complete',record})+'\n');
  const body = new ReadableStream({start(c){for(let i=0;i<bytes.length;i+=7)c.enqueue(bytes.slice(i,i+7));c.close();}});
  const seen=[];
  const output=await stream.readSearchResponse(new Response(body,{headers:{'Content-Type':'application/x-ndjson'}}),e=>seen.push(e));
  assert.equal(output.papers[0].title,'论文1');
  assert.deepEqual(seen.map(e=>e.type),['start','complete']);
});

test('truncated stream rejects so the caller can retain the last checkpoint as partial',async()=>{
  const response=new Response(JSON.stringify({type:'start',record:base()})+'\n'+JSON.stringify(page())+'\n',{headers:{'Content-Type':'application/x-ndjson'}});
  const seen=[];
  await assert.rejects(stream.readSearchResponse(response,e=>seen.push(e)),/中断|未完成/);
  assert.equal(seen.length,2);
});

test('safe server errors and plain JSON compatibility preserve original API semantics',async()=>{
  const record=base();
  assert.deepEqual(await stream.readSearchResponse(new Response(JSON.stringify(record),{headers:{'Content-Type':'application/json'}}),()=>{}),record);
  const error=new Response(JSON.stringify({type:'error',error:{message:'额度暂不可用'}})+'\n',{headers:{'Content-Type':'application/x-ndjson'}});
  await assert.rejects(stream.readSearchResponse(error,()=>{}),/额度暂不可用/);
});
