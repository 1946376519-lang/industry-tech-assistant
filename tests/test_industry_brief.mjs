import test from 'node:test';
import assert from 'node:assert/strict';
import {makeBriefFixture} from './fixtures/brief-fixtures.mjs';
import * as R from '../app/static/candidate-routes-state.mjs';
import * as B from '../app/static/industry-brief.mjs';
const NOW='2026-10-24T02:00:00Z';

test('brief requires adopted current settled routes and bounded notes',async()=>{
 const {pending,state,context}=await makeBriefFixture();
 assert.throws(()=>B.buildIndustryBrief(pending,context,NOW),/采用/);
 assert.throws(()=>B.buildIndustryBrief({...state,pending_revision:pending.pending_revision},context,NOW),/新稿|采用/);
 assert.throws(()=>B.buildIndustryBrief({...state,pending:{request_id:'busy'}},context,NOW),/生成/);
 assert.throws(()=>B.buildIndustryBrief(R.setRoutesNotes(state,'长'.repeat(4001)),context,NOW),/4000/);
 context.multi_state={...context.multi_state,matrix:structuredClone(context.multi_state.matrix)};
 assert.throws(()=>B.buildIndustryBrief(state,context,NOW),/过期/);
});

test('brief freezes all routes, conditions, citations, source scope and separate human notes',async()=>{
 const {state,context}=await makeBriefFixture();const withNotes=R.setRoutesNotes(state,'团队待核对');
 const brief=B.buildIndustryBrief(withNotes,context,NOW),out=B.buildBriefExport(brief,withNotes,context,NOW);
 assert.equal(out.schema_version,'industry-technical-brief/1.0');assert.equal(out.stale,false);
 assert.deepEqual(out.document.route_result,state.entry.result);assert.equal(out.document.review_notes,'团队待核对');
 assert.equal(out.document.new_model_calls,0);assert.equal(out.document.summary.route_count,1);
 const html=B.renderBriefHTML(out);
 for(const text of ['条件冲突','信息不足','组合关系','待人工核对','模型用量未知','团队待核对','后续验证建议','原文依据'])assert.ok(html.includes(text),text);
 const refs=state.entry.result.reference_registry;
 for(const ref of refs){assert.ok(html.includes(ref.publication_number));assert.ok(html.includes(`id="ref-${ref.reference_id}"`));}
 for(const c of state.entry.result.input_snapshot.conditions)assert.ok(html.includes(c.text));
 assert.equal(html.includes('review_notes</'),false);
});

test('no-route accepted result becomes explicit evidence-insufficient brief',async()=>{
 const {state,context}=await makeBriefFixture({empty:true});const out=B.buildBriefExport(B.buildIndustryBrief(state,context,NOW),state,context,NOW);
 assert.equal(out.document.summary.route_count,0);assert.ok(B.renderBriefHTML(out).includes('现有证据不足'));
 assert.ok(B.renderBriefHTML(out).includes('补充实际负载'));
});

test('old brief keeps original snapshot and marks changes to notes, adopted revision or source context',async()=>{
 const {state,context}=await makeBriefFixture();const brief=B.buildIndustryBrief(state,context,NOW);
 assert.equal(B.briefIsStale(brief,state,context).stale,false);
 const changed=R.setRoutesNotes(state,'新备注');assert.equal(B.briefIsStale(brief,changed,context).stale,true);
 assert.equal(B.buildBriefExport(brief,changed,context,NOW).document.review_notes,'');
 assert.equal(B.briefIsStale(brief,{...state,entry:{...state.entry}},context).stale,true);
 context.multi_state={...context.multi_state,matrix:structuredClone(context.multi_state.matrix)};
 assert.equal(B.buildBriefExport(brief,state,context,NOW).stale,true);
});

test('overlong current notes block new brief but do not hide or block a valid old snapshot',async()=>{
 const {state,context}=await makeBriefFixture();const brief=B.buildIndustryBrief(state,context,NOW);
 const changed=R.setRoutesNotes(state,'长'.repeat(4001));
 assert.throws(()=>B.buildIndustryBrief(changed,context,NOW),/4000/);
 const out=B.buildBriefExport(brief,changed,context,NOW);
 assert.equal(out.stale,true);assert.equal(out.document.review_notes,'');
 assert.ok(B.renderBriefHTML(out).includes('已过期'));
});

test('HTML escapes unsafe source and human text and never loads remote content',async()=>{
 const {state,context}=await makeBriefFixture();const attack='<img src="https://bad.invalid" onerror="alert(1)"><script>bad()</script>';
 const withNotes=R.setRoutesNotes(state,attack),out=B.buildBriefExport(B.buildIndustryBrief(withNotes,context,NOW),withNotes,context,NOW);
 const html=B.renderBriefHTML(out);assert.ok(html.includes('&lt;script&gt;'));
 assert.equal(/<script|<img|<link|<iframe|onerror=/i.test(html.replaceAll('onerror=','escaped-text=')),false);
 assert.ok(html.includes('Content-Security-Policy'));assert.ok(html.includes('default-src'));
 assert.equal(B.renderBriefHTML({...out,stale:true,stale_reasons:['需求变化']}).includes('已过期'),true);
});

test('tampered citations and hidden conditions cannot be turned into a brief',async()=>{
 const {state,context}=await makeBriefFixture();
 for(const mutate of [r=>r.routes[0].technical_basis[0].citations[0].quote='伪造',r=>r.routes[0].condition_comparisons.pop()]){
  const bad=structuredClone(state.entry.result);mutate(bad);
  assert.throws(()=>B.buildIndustryBrief({...state,entry:{...state.entry,result:bad}},context,NOW));
 }
});

test('brief includes separate reading aids and old exports can render them without altering routes',async()=>{
 const {state,context}=await makeBriefFixture();
 const out=B.buildBriefExport(B.buildIndustryBrief(state,context,NOW),state,context,NOW);
 assert.equal(out.document.reading_aids.schema_version,'industry-reading-aids/1.0');
 assert.deepEqual(out.document.route_result,state.entry.result);
 const html=B.renderBriefHTML(out);
 for(const phrase of ['路线横向对照','后续取证工作表','原始判断依据','原文回查线索','尚未确认'])assert.ok(html.includes(phrase),phrase);
 const old=structuredClone(out);delete old.document.reading_aids;
 assert.ok(B.renderBriefHTML(old).includes('路线横向对照'));
 assert.equal('reading_aids' in old.document,false);
 const forged=structuredClone(out);forged.document.reading_aids={route_comparison:[{title:'伪造已核实结论'}]};
 assert.equal(B.renderBriefHTML(forged).includes('伪造已核实结论'),false);
});

test('real source review quotes escape text, retain exact position and navigate with independent IDs',async()=>{
 const {readFileSync}=await import('node:fs');
 const out=JSON.parse(readFileSync(new URL('../docs/engineering/evidence/industry-brief-2026-10-24/real-brief.json',import.meta.url),'utf8'));
 const before=JSON.stringify(out),html=B.renderBriefHTML(out);
 assert.ok(html.includes('p0047'));assert.ok(html.includes('D2=（D1+C）-S'));
 assert.ok(html.includes('href="#ref-review-r0003-3-'));
 assert.ok(html.includes('id="ref-review-r0003-3-'));
 assert.ok(html.includes('非已采用技术依据'));assert.equal(JSON.stringify(out),before);
});
