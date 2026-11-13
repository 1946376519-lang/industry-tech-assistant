import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {technicalSourceHash,technicalSourceUnits,checkedTechnicalSource,validateTechnicalAnalysis,validateTechnicalProject,createTechnicalState,technicalStale} from '../app/static/technical-workspace-state.mjs';
const source={source_id:'doi:example',kind:'paper',title:'Synthetic paper',origin_url:'https://example.org/source',provider:'user paste',retrieved_at:'2026-10-25T00:00:00Z',coverage:'full_text',paragraphs:[{id:'p1',text:'😀'+('字'.repeat(501))+'。Second sentence.'}]};
const canonical=value=>JSON.stringify(value,(_,v)=>v&&typeof v==='object'&&!Array.isArray(v)?Object.fromEntries(Object.entries(v).sort(([a],[b])=>a<b?-1:1)):v);
test('generic source hash matches independent SHA256 and Unicode offsets are exact',()=>{
 assert.equal(technicalSourceHash(source),createHash('sha256').update(canonical(source)).digest('hex'));
 const units=technicalSourceUnits(source);assert.equal(Array.from(units[0].text).length,500);assert.equal(units[1].start,500);assert.equal(units.map(u=>u.text).join(''),source.paragraphs[0].text);
 assert.notEqual(technicalSourceHash({...source,coverage:'abstract'}),technicalSourceHash(source));
});
test('source bounds reject duplicate paragraph identifiers and never truncate',()=>{
 assert.throws(()=>checkedTechnicalSource({...source,paragraphs:[source.paragraphs[0],source.paragraphs[0]]}));
 assert.throws(()=>checkedTechnicalSource({...source,paragraphs:[{id:'p1',text:'x'.repeat(40001)}]}));
});
test('project validator rejects incomplete state and current condition changes mark old result stale',()=>{
 const state=createTechnicalState();assert.equal(validateTechnicalProject(state),state);assert.throws(()=>validateTechnicalProject({...state,pending:{}}));
 const result={need_context:'A',conditions:[{text:'old'}],source_snapshot:{source_id:'x',source_hash:'a'}};
 assert.equal(technicalStale(result,{...state,need_context:'B'}).stale,true);
});
import {readFileSync} from 'node:fs';
import {validateTechnicalRoutes} from '../app/static/technical-workspace-state.mjs';
const fixture=JSON.parse(readFileSync(new URL('./fixtures/technical-workspace-synthetic.json',import.meta.url),'utf8'));
test('server-produced paper and patent snapshots validate independently; edited quote or omitted condition is rejected',()=>{
 for(const result of fixture.analyses)assert.equal(validateTechnicalAnalysis(result),result);
 assert.equal(validateTechnicalRoutes(fixture.routes),fixture.routes);
 const changed=structuredClone(fixture.analyses[0]);changed.technical_points[0].citations[0].quote='altered';assert.throws(()=>validateTechnicalAnalysis(changed));
 const missing=structuredClone(fixture.routes);missing.routes[0].condition_comparisons=[];assert.throws(()=>validateTechnicalRoutes(missing));
 const sourceChanged=structuredClone(fixture.analyses[0]);sourceChanged.source_snapshot.coverage='full_text';assert.throws(()=>validateTechnicalAnalysis(sourceChanged));
});
import {currentAnalyses} from '../app/static/technical-workspace-state.mjs';
test('a missing source version cannot make an old adopted analysis fresh after import',()=>{
 const analysis=fixture.analyses[0],{source_hash,...original}=analysis.source_snapshot;
 const source={...original,paragraphs:[{id:'changed',text:'用户已修改当前文字。'}]};
 const state={...createTechnicalState(),need_context:analysis.need_context,conditions:analysis.conditions.map(c=>({...c,selected:true})),source,source_draft:Object.fromEntries(['source_id','kind','title','origin_url','provider','retrieved_at'].map(k=>[k,source[k]])),coverage:source.coverage,editingText:source.paragraphs.map(p=>p.text).join('\n\n'),analyses:[{result:analysis,status:'adopted'}],source_versions:[]};
 assert.throws(()=>validateTechnicalProject(state));
 assert.equal(technicalStale(analysis,state).stale,true);assert.deepEqual(currentAnalyses(state),[]);
 const wrongVersion={...state,source_versions:[{source_id:source.source_id,source_hash}]};assert.throws(()=>validateTechnicalProject(wrongVersion));
});
