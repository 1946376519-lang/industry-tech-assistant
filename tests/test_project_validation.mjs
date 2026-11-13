import test from 'node:test';
import assert from 'node:assert/strict';
import {makeBriefFixture} from './fixtures/brief-fixtures.mjs';
import {buildIndustryBrief} from '../app/static/industry-brief.mjs';
const mod=await import('../app/static/project-cache-validation.mjs').catch(()=>({}));
async function fixture(){const {state,context}=await makeBriefFixture();return {state:context.multi_context.smart_state,multiState:context.multi_state,routeState:state,brief:buildIndustryBrief(state,context,'2026-10-25T01:00:00Z')};}

test('project cache validation rechecks accepted evidence, comparisons, matrix and brief without API',async()=>{
 assert.equal(typeof mod.validateCachedPatentArtifacts,'function','cached artifact validation must exist');
 const snapshot=await fixture();let calls=0;const saved=globalThis.fetch;globalThis.fetch=()=>{calls++;throw Error('unexpected request');};
 try{await mod.validateCachedPatentArtifacts(snapshot);assert.equal(calls,0);}finally{globalThis.fetch=saved;}
});

for(const location of ['evidence','pending_evidence','old_evidence','comparison','pending_comparison','old_comparison','matrix_cell','matrix_bundle','route_matrix','brief'])test(`project import rejects tampered ${location} quote before changing current work`,async()=>{
 assert.equal(typeof mod.validateCachedPatentArtifacts,'function','cached artifact validation must exist');
 const snapshot=structuredClone(await fixture()),id=snapshot.state.record.records[0].publication_number;
 const entry=snapshot.state.record.evidence_cards[id],comparison=snapshot.state.record.condition_comparisons[id].entry;
 const quote=run=>{run.model_draft.technical_points[0].citations[0].quote='伪造引用';};
 if(location==='evidence')quote(entry.run);
 if(location==='pending_evidence'){entry.pending_run=structuredClone(entry.run);quote(entry.pending_run);}
 if(location==='old_evidence'){entry.history=[{run:structuredClone(entry.run),review_notes:'',notes_need_review:false}];quote(entry.history[0].run);}
 if(location==='comparison')comparison.revision.result.comparisons[0].citations[0].quote='伪造引用';
 if(location==='pending_comparison'){comparison.pending_revision=structuredClone(comparison.revision);comparison.pending_revision.result.comparisons[0].citations[0].quote='伪造引用';}
 if(location==='old_comparison'){comparison.history=[{revision:structuredClone(comparison.revision),review_notes:'',notes_need_review:false}];comparison.history[0].revision.result.comparisons[0].citations[0].quote='伪造引用';}
 if(location==='matrix_cell')snapshot.multiState.matrix.columns[0].cells[0].citations[0].quote='伪造引用';
 if(location==='matrix_bundle')quote(snapshot.multiState.matrix.columns[0].bundle.evidence_entry.run);
 if(location==='route_matrix'){snapshot.routeState.entry.identity.matrix=structuredClone(snapshot.routeState.entry.identity.matrix);snapshot.routeState.entry.identity.matrix.columns[0].cells[0].citations[0].quote='伪造引用';}
 if(location==='brief')snapshot.brief.document.route_result.reference_registry[0].quote='伪造引用';
 await assert.rejects(()=>mod.validateCachedPatentArtifacts(snapshot));
});
