import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {buildTechnicalBrief,renderTechnicalBrief} from '../app/static/technical-brief.mjs';
const fixture=()=>JSON.parse(readFileSync(new URL('./fixtures/technical-workspace-synthetic.json',import.meta.url),'utf8'));
const input=f=>({need_context:f.routes.input_snapshot.need_context,conditions:f.routes.input_snapshot.conditions,analyses:f.analyses,routes:f.routes});
const NOW='2026-10-25T01:00:00Z';
test('mixed brief retains both source kinds, all conditions and exact adopted routes without another API',async()=>{
 const f=fixture(),before=JSON.stringify(f),brief=await buildTechnicalBrief(input(f),NOW);
 assert.equal(brief.schema_version,'mixed-technical-brief/1.1');assert.equal(brief.new_api_calls,0);
 assert.equal(brief.summary.paper_count,1);assert.equal(brief.summary.patent_count,1);
 assert.deepEqual(brief.routes_result,f.routes);assert.equal(JSON.stringify(f),before);assert.ok(Object.isFrozen(brief));
 const html=renderTechnicalBrief(brief);
 for(const phrase of ['论文','专利','路线对照','完整企业条件','后续取证','原文依据','取得范围','应用推断'])assert.ok(html.includes(phrase),phrase);
 for(const c of f.routes.input_snapshot.conditions)assert.ok(html.includes(c.text));
 for(const ref of f.routes.references){assert.ok(html.includes(`id="ref-${ref.reference_id}"`));assert.ok(html.includes(ref.source_hash));}
 assert.ok(html.includes('<details'));assert.equal(/<script|<img|<iframe|<link\b/i.test(html),false);
});
test('edited source quotes and omitted conditions cannot be turned into a credible brief',async()=>{
 for(const mutate of [f=>f.routes.references[0].quote='伪造原文',f=>f.routes.routes[0].condition_comparisons=[],f=>f.analyses[0].source_snapshot.source_hash='0'.repeat(64)]){
  const f=fixture();mutate(f);await assert.rejects(async()=>buildTechnicalBrief(input(f),NOW));
 }
});
test('current need or adopted material mismatch blocks brief instead of silently mixing versions',async()=>{
 const f=fixture();await assert.rejects(async()=>buildTechnicalBrief({...input(f),need_context:'新需求'},NOW));
 await assert.rejects(async()=>buildTechnicalBrief({...input(f),analyses:f.analyses.slice(0,1)},NOW));
});
test('review notes escape HTML and remain separate from the model route',async()=>{
 const f=fixture(),attack='<script>alert(1)</script><img src=x onerror=alert(1)>';
 const b=await buildTechnicalBrief({...input(f),review_notes:attack},NOW),html=renderTechnicalBrief(b);
 assert.equal(b.review_notes,attack);assert.ok(html.includes('&lt;script&gt;'));assert.equal(/<script|<img/i.test(html),false);
 assert.deepEqual(b.routes_result,f.routes);assert.ok(html.includes('Content-Security-Policy'));
 await assert.rejects(async()=>buildTechnicalBrief({...input(f),review_notes:'字'.repeat(4001)},NOW));
});
