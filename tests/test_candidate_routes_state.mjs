import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {makeMultiFixture} from './fixtures/multi-patent-fixtures.mjs';
import {createMultiPatentState,selectMultiPatents,chooseMultiBasis,confirmMultiBasis,buildMultiPatentMatrix} from '../app/static/multi-patent-state.mjs';
import * as R from '../app/static/candidate-routes-state.mjs';

const clone=structuredClone;
async function setup(count=3){
 const context=await makeMultiFixture(count),ids=context.visible_ids;
 let multi=createMultiPatentState();multi=selectMultiPatents(multi,ids,context);multi=chooseMultiBasis(multi,ids[0],context);multi=confirmMultiBasis(multi,context);
 multi=await buildMultiPatentMatrix(multi,()=>({state:multi,context,request_id:'m'}),'m','2026-10-24T01:03:00Z');
 return {multi_state:multi,multi_context:context};
}
function modelSelection(ids=['e000001']){return {routes:[{route_id:'r0001',title:'候选散热思路',target_problem:'温度偏高',proposal:'考虑外部改造，需验证。',
 technical_basis:[{text:'原文提供调查线索。',reference_ids:ids}],assumptions:['安装空间待确认'],gaps:['负载未知'],verification_steps:['测量相同负载下的温度。']}],no_route_reason:null,open_questions:['工况是什么？']};}
function reply(payload,selection=modelSelection()){
 const registry=R.routesRegistry(payload);
 return {schema_version:'candidate-technical-routes/1.0',input_snapshot:clone(payload),reference_registry:registry,
  model_selection:selection,routes:R.expandRouteSelection(selection,payload,registry),no_route_reason:selection.no_route_reason,open_questions:selection.open_questions,
  model:'synthetic-flash',provider_response_model:null,generated_at:'2026-10-24T01:04:00Z',usage:null,usage_status:'unknown',scope_note:R.ROUTES_SCOPE};
}
test('confirmation and current matrix required; payload excludes notes/guards and duplicate source copies',async()=>{
 const ctx=await setup();let state=R.createRoutesState();
 await assert.rejects(R.beginRoutes(state,ctx,'one'),/核对/);
 state=R.confirmRoutes(state,ctx,true);state=await R.beginRoutes(state,ctx,'one');
 const p=R.routesPayload(state);assert.equal(p.materials.length,3);assert.equal(p.conditions.length,3);
 assert.equal('matrix_guard'in p,false);assert.equal('source_units'in p.materials[0],false);
 assert.equal(JSON.stringify(p).includes('review_notes'),false);
});
test('nonready columns are explicitly excluded while a ready baseline can generate',async()=>{
 const ctx=await setup();const m=clone(ctx.multi_state.matrix);m.columns[1]={publication_number:m.columns[1].publication_number,title:'合成',availability:'missing_comparison',reasons:['尚未生成']};
 // This is a contract-only projection case; current production construction is tested separately.
 const p=await R.projectRoutesMatrix(m);assert.equal(p.materials.length,2);assert.equal(p.excluded[0].availability,'missing_comparison');
 m.columns.forEach(c=>{c.availability='missing_comparison';c.reasons=['尚未生成'];});
 await assert.rejects(R.projectRoutesMatrix(m),/可用/);
});

for(const count of [1,2])test(`${count} selected materials can produce adopted single-source routes with limited scope`,async()=>{
 const ctx=await setup(count);let state=R.confirmRoutes(R.createRoutesState(),ctx,true);
 state=await R.beginRoutes(state,ctx,'small');const payload=R.routesPayload(state);
 assert.equal(payload.selected_ids.length,count);assert.equal(payload.materials.length,count);
 state=R.adoptRoutes(await R.acceptRoutes(state,ctx,'small',reply(payload)),ctx);
 const result=state.entry.result,route=result.routes[0];
 assert.equal(route.kind,'application_inference');assert.deepEqual(route.source_ids,[payload.selected_ids[0]]);
 assert.equal(route.condition_comparisons.length,3);
 assert.deepEqual(route.condition_comparisons.map(row=>row.comparisons[0].status),['consistent','conflict','insufficient']);
 const out=R.buildRoutesExport(state,ctx,'2026-10-24T02:00:00Z');
 assert.match(out.current.material_scope,/阶段性/);assert.match(out.current.material_scope,/覆盖有限/);
 if(count===1)assert.match(out.current.material_scope,/不构成跨材料对照/);
 assert.deepEqual(out.current.result.input_snapshot,payload);
});

test('two selected with one ready stays single-material through production preparation and export',async()=>{
 const context=await makeMultiFixture(2),ids=context.visible_ids;
 delete context.smart_state.record.condition_comparisons[ids[1]];
 let multi=selectMultiPatents(createMultiPatentState(),ids,context);
 multi=confirmMultiBasis(chooseMultiBasis(multi,ids[0],context),context);
 multi=await buildMultiPatentMatrix(multi,()=>({state:multi,context,request_id:'m'}),'m','2026-10-24T01:03:00Z');
 const ctx={multi_state:multi,multi_context:context};
 let state=await R.beginRoutes(R.confirmRoutes(R.createRoutesState(),ctx,true),ctx,'one-ready'),payload=R.routesPayload(state);
 assert.deepEqual(payload.selected_ids,ids);assert.equal(payload.materials.length,1);
 assert.equal(payload.excluded[0].publication_number,ids[1]);assert.equal(payload.excluded[0].availability,'missing_comparison');
 state=R.adoptRoutes(await R.acceptRoutes(state,ctx,'one-ready',reply(payload)),ctx);
 const out=R.buildRoutesExport(state,ctx,'later');assert.match(out.current.material_scope,/选择2件.*纳入1件/);
 assert.match(out.current.material_scope,/不构成跨材料对照/);
 assert.equal(out.current.result.routes[0].kind,'application_inference');
});
test('first result stays pending; adoption keeps old versions and notes are independent',async()=>{
 const ctx=await setup();let s=await R.beginRoutes(R.confirmRoutes(R.createRoutesState(),ctx,true),ctx,'a');
 const response=reply(R.routesPayload(s));s=await R.acceptRoutes(s,ctx,'a',response);
 assert.equal(s.entry,null);assert.ok(s.pending_revision);
 s=R.adoptRoutes(s,ctx);s=R.setRoutesNotes(s,'团队备注');
 s=await R.beginRoutes(R.confirmRoutes(s,ctx,true),ctx,'b');s=await R.acceptRoutes(s,ctx,'b',reply(R.routesPayload(s)));
 s=R.adoptRoutes(s,ctx);assert.equal(s.history.length,1);assert.equal(s.notes,'团队备注');assert.equal(s.notes_need_review,true);
 const out=R.buildRoutesExport(s,ctx,'2026-10-24T02:00:00Z');assert.equal(out.current.stale,false);assert.equal(out.history.length,1);
 assert.equal(JSON.stringify(out).includes('matrix_guard'),false);assert.equal(JSON.stringify(out).includes('fingerprint'),false);
});
test('keep or provider failure retains current adopted result',async()=>{
 const ctx=await setup();let s=await R.beginRoutes(R.confirmRoutes(R.createRoutesState(),ctx,true),ctx,'a');
 s=R.adoptRoutes(await R.acceptRoutes(s,ctx,'a',reply(R.routesPayload(s))),ctx);const original=s.entry;
 s=await R.beginRoutes(R.confirmRoutes(s,ctx,true),ctx,'b');s=await R.acceptRoutes(s,ctx,'b',reply(R.routesPayload(s)));
 s=R.keepRoutes(s);assert.equal(s.entry,original);assert.equal(s.pending_revision,null);
 s=await R.beginRoutes(R.confirmRoutes(s,ctx,true),ctx,'c');s=R.failRoutes(s,'c','网络失败');assert.equal(s.entry,original);assert.equal(s.pending,null);
});
test('wrong request is ignored and changed matrix rejects a late response; stale export stays old',async()=>{
 const ctx=await setup();let s=await R.beginRoutes(R.confirmRoutes(R.createRoutesState(),ctx,true),ctx,'a');const payload=R.routesPayload(s),result=reply(payload);
 assert.equal(await R.acceptRoutes(s,ctx,'wrong',result),s);
 const adopted=R.adoptRoutes(await R.acceptRoutes(s,ctx,'a',result),ctx);
 ctx.multi_state={...ctx.multi_state,matrix:clone(ctx.multi_state.matrix)};
 await assert.rejects(R.acceptRoutes(s,ctx,'a',result),/变化|过期/);
 const out=R.buildRoutesExport(adopted,ctx,'later');assert.equal(out.current.stale,true);assert.deepEqual(out.current.result.input_snapshot,payload);
});
test('cross-source references retain identities and all original condition judgments',async()=>{
 const ctx=await setup();let s=await R.beginRoutes(R.confirmRoutes(R.createRoutesState(),ctx,true),ctx,'a');
 const p=R.routesPayload(s),response=reply(p,modelSelection(['e000001','e000002']));
 s=await R.acceptRoutes(s,ctx,'a',response);const route=s.pending_revision.result.routes[0];
 assert.equal(route.kind,'cross_source_inference');assert.equal(route.condition_comparisons.length,3);
 assert.equal(route.condition_comparisons[0].comparisons.length,2);
 assert.notEqual(route.technical_basis[0].citations[0].publication_number,route.technical_basis[0].citations[1].publication_number);
});
test('tampered quote, hidden condition, extra field and unknown reference are rejected',async()=>{
 const ctx=await setup();const s=await R.beginRoutes(R.confirmRoutes(R.createRoutesState(),ctx,true),ctx,'a'),good=reply(R.routesPayload(s));
 for(const mutate of [r=>r.routes[0].technical_basis[0].citations[0].quote='伪造',r=>r.routes[0].condition_comparisons.pop(),r=>r.secret='extra',r=>r.model_selection.routes[0].technical_basis[0].reference_ids=['e999999']]){
  const bad=clone(good);mutate(bad);await assert.rejects(R.acceptRoutes(s,ctx,'a',bad));
 }
});
test('no-route answer is distinct from failure and still requires reason/questions',async()=>{
 const ctx=await setup();let s=await R.beginRoutes(R.confirmRoutes(R.createRoutesState(),ctx,true),ctx,'a');
 const selection={routes:[],no_route_reason:'材料不足',open_questions:['补充实际工况？']};
 s=await R.acceptRoutes(s,ctx,'a',reply(R.routesPayload(s),selection));assert.equal(s.pending_revision.result.routes.length,0);
 assert.equal(s.error,null);
});
test('Python golden response independently matches browser registry and expansion',()=>{
 const file=new URL('./fixtures/candidate_routes_response.json',import.meta.url);const response=JSON.parse(readFileSync(file,'utf8'));
 assert.deepEqual(R.routesRegistry(response.input_snapshot),response.reference_registry);
 assert.deepEqual(R.expandRouteSelection(response.model_selection,response.input_snapshot,response.reference_registry),response.routes);
});
test('overlong notes remain editable across redraws and block export/adoption until corrected',async()=>{
 const ctx=await setup();let s=await R.beginRoutes(R.confirmRoutes(R.createRoutesState(),ctx,true),ctx,'a');
 s=await R.acceptRoutes(s,ctx,'a',reply(R.routesPayload(s)));
 s=R.setRoutesNotes(s,'长'.repeat(4001));assert.equal(s.notes.length,4001);assert.match(s.notes_error,/4000/);
 assert.throws(()=>R.buildRoutesExport(s,ctx,'now'),/4000/);assert.throws(()=>R.adoptRoutes(s,ctx),/4000/);
 s=R.setRoutesNotes(s,'😀'.repeat(4000));assert.equal(s.notes_error,null);
 s=R.adoptRoutes(s,ctx);assert.equal(Array.from(R.buildRoutesExport(s,ctx,'now').review_notes).length,4000);
});
