import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {buildTechnicalBrief,validateTechnicalBrief,renderTechnicalBrief} from '../app/static/technical-brief.mjs';

const fixture=()=>JSON.parse(readFileSync(new URL('./fixtures/technical-workspace-synthetic.json',import.meta.url),'utf8'));
const legacy=()=>JSON.parse(readFileSync(new URL('../docs/engineering/evidence/complete-demo-2026-10-25/real-brief.json',import.meta.url),'utf8'));
const input=f=>({need_context:f.routes.input_snapshot.need_context,conditions:f.routes.input_snapshot.conditions,analyses:f.analyses,routes:f.routes});
const quality=async input=>(await import('../app/static/technical-quality.mjs')).deriveTechnicalQuality(input);
function finding(analysis,key,text,unit='u000001'){
 const u=analysis.source_units.find(u=>u.unit_id===unit),s=analysis.source_snapshot;
 analysis.model_selection[key]=[{text,unit_ids:[unit]}];
 analysis[key]=[{text,citations:[{source_id:s.source_id,kind:s.kind,source_hash:s.source_hash,unit_id:unit,paragraph_id:u.paragraph_id,start:u.start,end:u.end,quote:u.text}]}];
}

test('new brief exports recomputed review hints and rejects a forged quality projection',()=>{
 const f=fixture(),b=buildTechnicalBrief(input(f),'2026-10-25T01:00:00Z');
 assert.equal(b.schema_version,'mixed-technical-brief/1.1');
 assert.equal(b.quality.semantic_verification,'not_performed');
 const forged=structuredClone(b);forged.quality.readiness.engineering_verified=true;
 assert.throws(()=>validateTechnicalBrief(forged),/质量|派生/);
 const omitted=structuredClone(b);delete omitted.quality;assert.throws(()=>validateTechnicalBrief(omitted));
});

test('legacy 1.0 brief validates and renders new review hints without mutating historical bytes',()=>{
 const b=legacy(),before=JSON.stringify(b);assert.equal(validateTechnicalBrief(b),b);
 const html=renderTechnicalBrief(b);
 assert.ok(html.includes('引用位置已核对，语义仍需核对'));
 assert.ok(html.includes('必须条件5条'));
 assert.ok(html.includes('信息不足5条'));
 assert.ok(html.includes('双冗余切换以综合通信质量指数持续低于阈值超过200毫秒为触发条件，切换时间未给出精确上限。'));
 assert.equal(JSON.stringify(b),before);assert.equal(b.schema_version,'mixed-technical-brief/1.0');assert.equal('quality' in b,false);
});

test('known legacy missing-information limitations and compound claims surface as review hints',async()=>{
 const b=legacy(),before=JSON.stringify(b),q=await quality({analyses:b.analyses,routes:b.routes_result});
 assert.equal(q.semantic_verification,'not_performed');assert.equal(q.readiness.engineering_verified,false);
 const missing=q.flags.filter(f=>f.code==='limitation_missing_information_review');
 assert.ok(missing.some(f=>f.source_id==='CN121603458A'&&f.text.includes('未给出精确上限')));
 assert.ok(missing.some(f=>f.source_id==='arxiv:2507.11250v1'&&f.text.includes('未在真实工业网络')));
 assert.ok(q.flags.some(f=>f.code==='compound_claim_review'&&f.text.includes('热备通道独立监测并调整参数')));
 assert.deepEqual(q.readiness.routes[0].mandatory,{total:5,conflict:0,insufficient:5,consistent:0});
 assert.deepEqual(q.readiness.routes[0].conditions.map(c=>c.condition.text),b.conditions.filter(c=>c.requirement==='mandatory').map(c=>c.text));
 assert.equal(JSON.stringify(b),before);
});

test('numeric hints compare selected quotes and retain scope uncertainty even when words match',async()=>{
 const a=fixture().analyses[0];finding(a,'technical_points','恢复不超过50毫秒，且零丢包。');
 const q=await quality({analyses:[a]});
 const flag=q.flags.find(f=>f.code==='quantitative_claim_review');
 assert.ok(flag);assert.ok(flag.details.unmatched_terms.includes('50毫秒'));assert.ok(flag.details.unmatched_terms.includes('零丢包'));
 assert.deepEqual(flag.citation_unit_ids,['u000001']);assert.equal(flag.text,a.technical_points[0].text);
 assert.equal(flag.coverage,'excerpt');assert.equal(q.semantic_verification,'not_performed');
 const old=legacy(),oldq=await quality({analyses:old.analyses,routes:old.routes_result});
 assert.ok(oldq.flags.some(f=>f.code==='quantitative_claim_review'&&f.text.includes('2–3倍')));
});

test('absence cues are conservative review hints and original explicit limitations remain intact',async()=>{
 const a=fixture().analyses[0];finding(a,'limitations','现场性能未验证。','u000002');const before=JSON.stringify(a);
 const q=await quality({analyses:[a]});
 assert.ok(q.flags.some(f=>f.code==='limitation_missing_information_review'));
 assert.equal(JSON.stringify(a),before);assert.equal(a.limitations[0].citations[0].quote,'现场性能未验证。');
 // A lexical match must never produce a semantic acceptance or remove a model statement.
 assert.equal(q.semantic_verification,'not_performed');assert.equal(q.readiness.engineering_verified,false);
});

test('mandatory counts use condition precedence across materials rather than counting rows as requirements',async()=>{
 const f=fixture();
 for(const a of [...f.analyses,...f.routes.input_snapshot.analyses,...f.routes.input_snapshot.selected_analyses]){
  a.conditions[0].requirement='mandatory';a.comparisons[0].condition.requirement='mandatory';
  if(a.source_snapshot.kind==='patent'){
   a.model_selection.comparisons[0].status='conflict';a.comparisons[0].status='conflict';
  }
 }
 f.routes.input_snapshot.conditions[0].requirement='mandatory';
 const c=f.routes.routes[0].condition_comparisons[0];c.condition.requirement='mandatory';c.comparisons[1].status='conflict';f.routes.routes[0].mandatory_conflict=true;
 const q=await quality({analyses:f.analyses,routes:f.routes});
 assert.deepEqual(q.readiness.routes[0].mandatory,{total:1,conflict:1,insufficient:0,consistent:0});
 assert.equal(q.readiness.routes[0].conditions[0].status,'conflict');
 assert.deepEqual(q.readiness.routes[0].conditions[0].source_statuses.map(s=>s.status),['consistent','conflict']);
 assert.deepEqual(q.readiness.analyses[0].mandatory,{total:1,conflict:0,insufficient:0,consistent:1});
 assert.equal(q.readiness.engineering_verified,false);
});

test('derived review does not relax quote validation or accept a route with different frozen analyses',async()=>{
 const f=fixture();f.analyses[0].technical_points[0].citations[0].quote='伪造';
 await assert.rejects(()=>quality({analyses:f.analyses,routes:f.routes}));
 const mismatch=fixture();finding(mismatch.analyses[0],'technical_points','不同但格式合法的初读');
 await assert.rejects(()=>quality({analyses:mismatch.analyses,routes:mismatch.routes}));
});
