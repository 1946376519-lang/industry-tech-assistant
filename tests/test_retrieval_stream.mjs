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
