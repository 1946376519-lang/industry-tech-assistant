import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {buildBriefReadingAids} from '../app/static/brief-reading-aids.mjs';
import {makeBriefFixture} from './fixtures/brief-fixtures.mjs';

test('reading aids preserve input and compare actual routes without new scores',async()=>{
 const {state}=await makeBriefFixture(),result=state.entry.result,before=structuredClone(result);
 const aids=buildBriefReadingAids(result);
 assert.deepEqual(result,before);assert.equal(aids.schema_version,'industry-reading-aids/1.0');
 assert.equal(aids.new_model_calls,0);assert.equal(aids.route_comparison.length,1);
 const row=aids.route_comparison[0];assert.equal(row.route_id,result.routes[0].route_id);
 assert.deepEqual(row.source_ids,result.routes[0].source_ids);
 const actualConflicts=result.routes[0].condition_comparisons.filter(r=>r.condition.requirement==='mandatory'&&r.comparisons.some(c=>c.status==='conflict'));
 assert.equal(row.mandatory_conflicts.length,actualConflicts.length);assert.equal(row.unknown_conditions.length,1);
 assert.deepEqual(row.model_verification_steps,result.routes[0].verification_steps);
 assert.equal('score' in row,false);assert.ok(aids.scope_note.includes('不能据此'));
});

test('verification tasks retain original criteria, separate condition rows and source gaps',async()=>{
 const {state}=await makeBriefFixture(),result=structuredClone(state.entry.result),route=result.routes[0];
 route.condition_comparisons=[{condition:{condition_id:'c0001',text:'预算不超过5万元',category:'constraint',requirement:'mandatory'},
  comparisons:[{publication_number:route.source_ids[0],status:'insufficient',follow_up_question:'需要什么设备？',explanation:'成本未知'}]},
 {condition:{condition_id:'c0002',text:'端到端恢复不超过60秒',category:'goal',requirement:'mandatory'},
  comparisons:[{publication_number:route.source_ids[0],status:'conflict',explanation:'需确认恢复口径'}]}];
 const aids=buildBriefReadingAids(result),tasks=aids.verification_tasks;
 const budget=tasks.find(t=>t.condition_id==='c0001'),recovery=tasks.find(t=>t.condition_id==='c0002');
 assert.equal(budget.criterion_original,'预算不超过5万元');assert.match(budget.acquisition_method,/报价|清单/);
 assert.equal(recovery.priority,'先核对已记录冲突');assert.match(recovery.acquisition_method,/起止|端到端/);
 assert.ok(tasks.some(t=>t.kind==='source_gap'&&t.question===route.gaps[0]&&t.criterion_original===null));
 assert.ok(tasks.every(t=>t.status==='未执行，待核对'));assert.equal(JSON.stringify(tasks).includes('99.9'),false);
});

test('known real brief recovers range and adjacent formula only as source review hints',()=>{
 const data=JSON.parse(readFileSync(new URL('../docs/engineering/evidence/industry-brief-2026-10-24/real-brief.json',import.meta.url),'utf8'));
 const result=data.document.route_result,before=JSON.stringify(result),aids=buildBriefReadingAids(result);
 const review=aids.source_rechecks.find(x=>x.route_id==='r0003'&&x.query.includes('关系式'));
 assert.ok(review);assert.ok(review.hints.some(h=>h.paragraph_id==='p0046'));
 assert.ok(review.hints.some(h=>h.paragraph_id==='p0047'&&h.quote.normalize('NFKC').includes('D2=(D1+C)-S')));
 assert.ok(review.hints.every(h=>h.publication_number==='CN122830835A'));
 assert.ok(review.hints.every(h=>h.source_hash&&h.review_id.startsWith('ref-review-')));
 for(const hint of review.hints){
  const source=result.input_snapshot.materials.find(m=>m.publication_number===hint.publication_number).source_snapshot;
  const paragraph=source[hint.section].find(p=>p.id===hint.paragraph_id);
  assert.equal(Array.from(paragraph.text).slice(hint.start,hint.end).join(''),hint.quote);
 }
 assert.equal(review.resolved,false);assert.match(review.note,/尚未确认/);
 assert.equal(JSON.stringify(result),before);assert.equal(result.reference_registry.some(r=>r.publication_number==='CN122830835A'&&r.paragraph_id==='p0047'),false);
});

test('source review remains same-route, bounded, and empty for unrelated words',async()=>{
 const {state}=await makeBriefFixture(),result=structuredClone(state.entry.result);
 result.routes[0].gaps=['量子引力黑洞熵公式未说明。'];
 let aids=buildBriefReadingAids(result);assert.deepEqual(aids.source_rechecks[0].hints,[]);
 result.routes[0].gaps=['风冷散热安装条件待核实'];
 result.input_snapshot.materials[2].source_snapshot.description=[{id:'p0001',text:'风冷散热安装条件适用。'}];
 aids=buildBriefReadingAids(result);
 assert.ok(aids.source_rechecks[0].hints.every(h=>result.routes[0].source_ids.includes(h.publication_number)));
 assert.ok(aids.source_rechecks.every(q=>q.hints.length<=4));
});

test('empty routes produce no invented comparison, tasks or source hints',async()=>{
 const {state}=await makeBriefFixture({empty:true});const aids=buildBriefReadingAids(state.entry.result);
 for(const key of ['route_comparison','verification_tasks','source_rechecks'])assert.deepEqual(aids[key],[]);
});

test('one source has explicit partial coverage and never claims cross-material proof',async()=>{
 const {state}=await makeBriefFixture(),result=structuredClone(state.entry.result);
 result.input_snapshot.selected_ids=result.input_snapshot.selected_ids.slice(0,1);
 result.input_snapshot.materials=result.input_snapshot.materials.slice(0,1);
 const aids=buildBriefReadingAids(result);
 assert.equal(aids.material_coverage.included_count,1);assert.match(aids.material_coverage.statement,/阶段性|不构成跨材料/);
 assert.match(aids.material_coverage.statement,/有限/);
});
