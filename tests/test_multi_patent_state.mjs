import test from 'node:test';
import assert from 'node:assert/strict';
import {makeMultiFixture, relinkContext} from './fixtures/multi-patent-fixtures.mjs';

const api = await import('../app/static/multi-patent-state.mjs').catch(() => ({}));
const time = '2026-10-23T08:00:00Z';
function selected(ctx, ids = ctx.visible_ids) {
  assert.equal(typeof api.createMultiPatentState, 'function', '共同条件矩阵尚未实现');
  let state = api.selectMultiPatents(api.createMultiPatentState(), ids, ctx);
  state = api.chooseMultiBasis(state, ids[0], ctx);
  return api.confirmMultiBasis(state, ctx);
}
async function built(ctx, state = selected(ctx)) {
  return api.buildMultiPatentMatrix(state, () => ({state, context: ctx, request_id: 'r1'}), 'r1', time);
}
function replaceConditions(ctx, pub, conditions, need) {
  const state = ctx.smart_state.record.condition_comparisons[pub], rev = state.entry.revision;
  const old = rev.result.comparisons[0];
  const origins = conditions.map((item, i) => ({field:'manual', index:i, original_text:item.text, edited:false}));
  state.draft.conditions = conditions.map((item, i) => ({...item, selected:true, origin: origins[i]}));
  rev.condition_origins = Object.fromEntries(conditions.map((item,i) => [item.condition_id, origins[i]]));
  rev.confirmed_input.conditions = structuredClone(conditions); rev.result.conditions = structuredClone(conditions);
  rev.result.comparisons = conditions.map(item => ({...structuredClone(old), condition: structuredClone(item)}));
  rev.result.model_selection.comparisons = conditions.map(item => ({condition_id:item.condition_id,
    status:old.status, explanation:old.explanation, unit_ids:old.citations.map(ref=>ref.unit_id), follow_up_question:old.follow_up_question}));
  rev.result.citation_check.citation_count = conditions.length * old.citations.length;
  if (need !== undefined) { state.draft.need_context = need; rev.confirmed_input.need_context = need; rev.result.need_context = need; }
}

test('selection_and_basis_bounds: accepts 1–5 distinct eligible patents at build, without automatic calls', async () => {
  const ctx = await makeMultiFixture(6);
  for (const count of [1,2,3,5]) {
    const state=await built(ctx, selected(ctx,ctx.visible_ids.slice(0,count)));
    assert.equal(state.matrix.columns.length,count);
    assert.deepEqual(state.matrix.assembly_usage,{api_calls:0});
  }
  await assert.rejects(built(ctx,api.createMultiPatentState()), /1|选择/);
  assert.throws(()=>selected(ctx,ctx.visible_ids),/5|选择/);
  assert.throws(()=>selected(ctx,[ctx.visible_ids[0],ctx.visible_ids[0],ctx.visible_ids[1]]),/重复/);
  const p = ctx.visible_ids[0]; ctx.smart_state.record.evidence_cards[p].run.schema_version = 'patent-evidence-card/1.0';
  assert.throws(()=>selected(ctx,ctx.visible_ids.slice(0,3)),/1.1|证据卡/);
});

test('small evidence exports describe actual ready coverage and preserve exclusions',async()=>{
  const ctx=await makeMultiFixture(2),p=ctx.visible_ids[1];
  delete ctx.smart_state.record.condition_comparisons[p];
  const state=await built(ctx),out=api.buildMultiMatrixExport(state,ctx,time);
  assert.equal(out.columns[0].availability,'ready');
  assert.equal(out.columns[1].availability,'missing_comparison');
  assert.match(out.material_scope,/选择2件.*纳入1件/);
  assert.match(out.material_scope,/阶段性/);assert.match(out.material_scope,/覆盖有限/);
  assert.match(out.material_scope,/不构成跨材料对照/);
  assert.equal(out.columns[0].cells.length,3);
});

test('material scope labels follow included evidence and reject invalid counts',()=>{
  for(const [selectedCount,includedCount] of [[1,1],[2,1],[5,1]]){
    const scope=api.describeMaterialScope(selectedCount,includedCount);
    assert.match(scope,/阶段性/);assert.match(scope,/覆盖有限/);assert.match(scope,/不构成跨材料对照/);
  }
  const two=api.describeMaterialScope(5,2);
  assert.match(two,/阶段性/);assert.match(two,/覆盖有限/);assert.doesNotMatch(two,/不构成跨材料对照/);
  for(const count of [3,5])assert.match(api.describeMaterialScope(count,count),/仅.*本次/);
  for(const counts of [[0,0],[6,1],[1,0],[1,2],[2,1.5],['2',1]])assert.throws(()=>api.describeMaterialScope(...counts),/数量|范围/);
});
test('a missing or ambiguous baseline blocks new assembly and condition count is 1–8', async () => {
  for (const count of [1,8,9]) {
    const ctx=await makeMultiFixture(),p=ctx.visible_ids[0];
    replaceConditions(ctx,p,Array.from({length:count},(_,i)=>({condition_id:`c${String(i+1).padStart(4,'0')}`,text:`条件${i}`,category:'other',requirement:'context'})));
    if(count<=8) assert.ok(selected(ctx).basis_confirmation); else assert.throws(()=>selected(ctx),/1|8|条件/);
  }
  const ctx=await makeMultiFixture(),p=ctx.visible_ids[0]; delete ctx.smart_state.record.condition_comparisons[p];
  assert.throws(()=>selected(ctx),/基准|条件对照/);
});
test('exact_basis_mapping: same condition with different ID/order maps; identical local IDs do not imply agreement', async () => {
  const ctx=await makeMultiFixture(),p=ctx.visible_ids[1];
  const old=structuredClone(ctx.smart_state.record.condition_comparisons[p].entry.revision.result.conditions);
  const reordered=old.map((item,i)=>({...item,condition_id:`c000${8-i}`})).reverse();
  replaceConditions(ctx,p,reordered);
  const state=await built(ctx),column=state.matrix.columns[1];
  assert.equal(column.availability,'ready'); assert.equal(column.condition_id_map.c0001,'c0008');
  assert.equal(column.cells[0].local_condition_id,'c0008');
  assert.equal(state.matrix.columns[0].cells[1].status,'conflict');
  assert.equal(state.matrix.columns[0].cells[2].status,'insufficient');
  assert.deepEqual(state.matrix.columns[0].cells[0].explanation,'合成判断1');
});
for (const [name,change] of [
  ['wording',xs=>{xs[0].text='温度降低';}],['space',xs=>{xs[0].text+=' ';}],
  ['category',xs=>{xs[0].category='other';}],['requirement',xs=>{xs[0].requirement='mandatory';}],
  ['missing',xs=>xs.pop()],['extra',xs=>xs.push({...xs[0],condition_id:'c0009',text:'额外条件'})],
  ['duplicate',xs=>{xs[1]={...xs[0],condition_id:'c0002'};}],
]) test(`exact_basis_mapping rejects ${name} for the entire candidate column`,async()=>{
  const ctx=await makeMultiFixture(),p=ctx.visible_ids[1],xs=structuredClone(ctx.smart_state.record.condition_comparisons[p].entry.revision.result.conditions);
  change(xs); replaceConditions(ctx,p,xs);
  const col=(await built(ctx)).matrix.columns[1]; assert.equal(col.availability,'different_basis'); assert.equal(col.cells,undefined);
});
test('background mismatch is different_basis; duplicate baseline is rejected',async()=>{
  const ctx=await makeMultiFixture(),p=ctx.visible_ids[1],xs=ctx.smart_state.record.condition_comparisons[p].entry.revision.result.conditions;
  replaceConditions(ctx,p,structuredClone(xs),'不同的企业背景');
  assert.equal((await built(ctx)).matrix.columns[1].availability,'different_basis');
  const b=ctx.visible_ids[0],ys=structuredClone(xs);ys[1]={...ys[0],condition_id:'c0002'};replaceConditions(ctx,b,ys);
  assert.throws(()=>selected(ctx),/重复|歧义/);
});
for(const mode of ['missing_comparison','pending_review','stale','invalid_source']) test(`availability_and_safe_export keeps ${mode} separate from insufficient`,async()=>{
  const ctx=await makeMultiFixture(),p=ctx.visible_ids[1];
  const st=ctx.smart_state.record.condition_comparisons[p];
  if(mode==='missing_comparison')delete ctx.smart_state.record.condition_comparisons[p];
  if(mode==='pending_review')st.entry.pending_revision=structuredClone(st.entry.revision);
  if(mode==='stale')st.draft.conditions[0].text='尚未重新分析的条件';
  if(mode==='invalid_source')st.entry.revision.result.comparisons[0].citations[0].quote='伪造引文';
  const result=await built(ctx),col=result.matrix.columns[1]; assert.equal(col.availability,mode);
  assert.equal(col.cells,undefined);assert.equal(col.bundle,undefined);assert.equal(result.matrix.columns[0].availability,'ready');
  assert.ok(!JSON.stringify(api.buildMultiMatrixExport(result,ctx,time)).includes('伪造引文'));
});
test('in-progress comparisons are pending_review; a parent pending card must be resolved',async()=>{
  const ctx=await makeMultiFixture(),p=ctx.visible_ids[1];
  ctx.smart_state.record.condition_comparisons[p].pending={request_id:'pending'};
  assert.equal((await built(ctx)).matrix.columns[1].availability,'pending_review');
  ctx.smart_state.record.evidence_cards[p].pending_run=structuredClone(ctx.smart_state.record.evidence_cards[p].run);relinkContext(ctx);
  assert.throws(()=>selected(ctx),/新稿|采用/);
});
test('frozen_stale_export preserves old inputs, notes, full source and usage after current changes',async()=>{
  const ctx=await makeMultiFixture(),p=ctx.visible_ids[0];
  ctx.smart_state.record.evidence_cards[p].review_notes='原人工备注';
  const state=await built(ctx),original=structuredClone(state.matrix);
  ctx.smart_state.need='新需求';ctx.smart_state.demand.problem='新问题';ctx.smart_state.record.evidence_cards[p].review_notes='新备注';relinkContext(ctx);
  const exported=api.buildMultiMatrixExport(state,ctx,'2026-10-23T09:00:00Z');
  assert.equal(exported.schema_version,'multi-patent-evidence-comparison/1.0');assert.equal(exported.stale,true);
  assert.deepEqual(exported.assembly_usage,{api_calls:0});assert.deepEqual(exported.input_snapshot,original.input_snapshot);
  assert.equal(exported.columns[0].bundle.evidence_entry.review_notes,'原人工备注');
  assert.deepEqual(exported.columns[0].bundle.evidence_entry.run.usage,{prompt_tokens:10,completion_tokens:5,total_tokens:15});
  exported.columns[0].title='下载对象修改';assert.deepEqual(state.matrix,original);
});
test('late_assembly_rejected when SHA is pending and context, selection or request changes',async()=>{
  for(const mode of ['demand','queries','session','parent','source','selection','request']){
    const ctx=await makeMultiFixture();let state=selected(ctx),request_id='r1';
    const digest=crypto.subtle.digest.bind(crypto.subtle);let release,started;
    const wait=new Promise(r=>{release=r;}),atDigest=new Promise(r=>{started=r;});let first=true;
    crypto.subtle.digest=async(...args)=>{if(first){first=false;started();await wait;}return digest(...args);};
    try{
      const pending=api.buildMultiPatentMatrix(state,()=>({state,context:ctx,request_id}),'r1',time);await atDigest;
      if(mode==='demand')ctx.smart_state.demand.problem='变化';
      if(mode==='queries')ctx.smart_state.queries[0].query='变化';
      if(mode==='session')ctx.record_identity='新会话';
      if(mode==='parent')ctx.smart_state.record.evidence_cards[ctx.visible_ids[0]].run.generated_at='新稿时间';
      if(mode==='source')ctx.smart_state.record.fulltexts_loaded[ctx.visible_ids[0]].claims[0].text='新版';
      if(mode==='selection')state={...state,selected_ids:state.selected_ids.slice().reverse()};
      if(mode==='request')request_id='r2';
      release();await assert.rejects(pending,/变化|过期|重新|本次/);
    }finally{release();crypto.subtle.digest=digest;}
  }
});
test('query drift blocks new matrix even if individual comparison is unchanged',async()=>{
  const ctx=await makeMultiFixture(),state=selected(ctx);ctx.smart_state.queries[0].query='其他';
  await assert.rejects(built(ctx,state),/变化|过期|重新/);
});
