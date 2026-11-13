import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {deriveWorkbenchSummary} from '../app/static/workbench-summary.mjs';
import {createTechnicalState,freezeTechnical} from '../app/static/technical-workspace-state.mjs';
import {buildTechnicalBrief} from '../app/static/technical-brief.mjs';

const fixture=JSON.parse(readFileSync(new URL('./fixtures/technical-workspace-synthetic.json',import.meta.url),'utf8'));
const draft={problem:'盐水处理',goals:[],contexts:[],existing_conditions:[],constraints:[],open_questions:[]};
function workspace(){
  return {...createTechnicalState(),need_context:fixture.analyses[0].need_context,
    conditions:fixture.analyses[0].conditions.map(c=>({...c,selected:true})),confirmed:true,
    source_versions:fixture.analyses.map(a=>({source_id:a.source_snapshot.source_id,source_hash:a.source_snapshot.source_hash})),
    analyses:fixture.analyses.map(result=>({result:structuredClone(result),status:'adopted'})),
    adopted_routes:structuredClone(fixture.routes)};
}
function addBrief(technical){
  return {...technical,brief:buildTechnicalBrief({need_context:technical.need_context,
    conditions:technical.adopted_routes.input_snapshot.conditions,
    analyses:technical.analyses.filter(a=>a.status==='adopted').map(a=>a.result),routes:technical.adopted_routes})};
}

test('an empty project reports real zeroes and begins at demand definition',()=>{
  assert.deepEqual(deriveWorkbenchSummary(),{projectName:'',problem:'',materialCount:0,paperCount:0,patentCount:0,
    readingCount:0,pendingCount:0,staleCount:0,routeCount:0,briefStatus:'尚未生成',
    nextStep:'先定义需要解决的技术问题。',nextPage:'demand'});
  assert.equal(deriveWorkbenchSummary({technical:{},retrieval:{},patents:{},patentSmart:{}}).materialCount,0);
});

test('acquired papers and the publication-number union count records rather than source totals or pending results',()=>{
  const summary=deriveWorkbenchSummary({draft,
    retrieval:{state:{record:{papers:[{id:'p1'},{id:'p2'}],reported_total:999},pending:{record:{papers:[{},{}]}}}},
    patents:{state:{record:{records:[{publication_number:'CN1A'},{publication_number:'CN2B'}],reported_total_latest:888}}},
    patentSmart:{state:{record:{records:[{publication_number:'CN2B'},{publication_number:'CN3A'}]},pending:{record:{records:[{publication_number:'CN4A'}]}}}}});
  assert.equal(summary.paperCount,2);assert.equal(summary.patentCount,3);assert.equal(summary.materialCount,5);
  assert.equal(summary.nextPage,'analysis');
});

test('project and problem strings remain literal text, including HTML and long project names',()=>{
  const projectName='<img src=x onerror=alert(1)>'.repeat(100),problem='<script>untrusted</script>';
  const summary=deriveWorkbenchSummary({projectName,draft:{...draft,problem}});
  assert.equal(summary.projectName,projectName);assert.equal(summary.problem,problem);
  assert.ok(Object.values(summary).every(v=>['string','number'].includes(typeof v)));
});

test('current adopted readings and current adopted routes are derived from the real synthetic workspace',()=>{
  const summary=deriveWorkbenchSummary({draft,technical:workspace()});
  assert.equal(summary.readingCount,2);assert.equal(summary.routeCount,1);
  assert.equal(summary.pendingCount,0);assert.equal(summary.staleCount,0);
  assert.equal(summary.briefStatus,'尚未生成');assert.equal(summary.nextPage,'brief');
});

test('pending and archived readings are not adopted; only current pending readings count as pending',()=>{
  const technical=workspace();technical.adopted_routes=null;
  technical.analyses=[{result:technical.analyses[0].result,status:'pending'},
    {result:technical.analyses[1].result,status:'archived'},
    {result:{...technical.analyses[0].result,need_context:'old demand'},status:'pending'}];
  const summary=deriveWorkbenchSummary({draft,technical});
  assert.equal(summary.readingCount,0);assert.equal(summary.pendingCount,1);assert.equal(summary.staleCount,1);
  assert.equal(summary.nextPage,'analysis');assert.match(summary.nextStep,/采用/);
});

test('expired reading versions count across all statuses and invalidate routes and the preserved brief',()=>{
  const technical=addBrief(workspace());
  technical.analyses.push({result:structuredClone(technical.analyses[0].result),status:'pending'},
    {result:structuredClone(technical.analyses[0].result),status:'archived'});
  technical.need_context='new demand';
  const summary=deriveWorkbenchSummary({draft,technical});
  assert.equal(summary.readingCount,0);assert.equal(summary.pendingCount,0);assert.equal(summary.staleCount,4);
  assert.equal(summary.routeCount,0);assert.equal(summary.briefStatus,'已过期');
  assert.equal(summary.nextPage,'analysis');assert.match(summary.nextStep,/过期/);
});

test('a changed source hash excludes only that reading and invalidates its adopted routes',()=>{
  const technical=workspace();technical.source_versions[0].source_hash='0'.repeat(64);
  const summary=deriveWorkbenchSummary({draft,technical});
  assert.equal(summary.readingCount,1);assert.equal(summary.staleCount,1);assert.equal(summary.routeCount,0);
  assert.equal(summary.nextPage,'analysis');
});

test('unsaved source edits use the official stale rule even when the stored version hash still matches',()=>{
  const technical=workspace();technical.source_dirty=true;technical.source_draft={source_id:'synthetic:paper'};
  const summary=deriveWorkbenchSummary({draft,technical});
  assert.equal(summary.readingCount,1);assert.equal(summary.staleCount,1);assert.equal(summary.routeCount,0);
});

test('a pending route draft is never counted as an adopted route',()=>{
  const technical=workspace();technical.route_revision=technical.adopted_routes;technical.adopted_routes=null;
  const summary=deriveWorkbenchSummary({draft,technical});
  assert.equal(summary.routeCount,0);assert.equal(summary.briefStatus,'尚未生成');
  assert.equal(summary.nextPage,'brief');assert.match(summary.nextStep,/采用/);
});

test('a stale pending route cannot become a final route or a brief recommendation',()=>{
  const technical=workspace();technical.route_revision={...technical.adopted_routes,
    input_snapshot:{...technical.adopted_routes.input_snapshot,need_context:'old demand'}};
  technical.adopted_routes=null;
  const summary=deriveWorkbenchSummary({draft,technical});
  assert.equal(summary.routeCount,0);assert.equal(summary.nextPage,'brief');assert.match(summary.nextStep,/生成/);
});

test('a current adopted result with no qualified route can still have a valid generated brief',()=>{
  const technical=workspace();technical.adopted_routes.routes=[];
  technical.adopted_routes.model_selection.routes=[];
  technical.adopted_routes.model_selection.no_route_reason='现有证据未形成合格路线。';
  technical.adopted_routes.no_route_reason='现有证据未形成合格路线。';
  const summary=deriveWorkbenchSummary({draft,technical:addBrief(technical)});
  assert.equal(summary.routeCount,0);assert.equal(summary.briefStatus,'已生成');
  assert.equal(summary.nextPage,'brief');assert.match(summary.nextStep,/查看|下载/);
});

test('a preserved brief is expired when its own frozen route inputs no longer match',()=>{
  const technical=structuredClone(addBrief(workspace()));
  technical.brief.routes_result.input_snapshot.need_context='old demand';
  const summary=deriveWorkbenchSummary({draft,technical});
  assert.equal(summary.routeCount,1);assert.equal(summary.briefStatus,'已过期');
  assert.equal(summary.nextPage,'brief');assert.match(summary.nextStep,/重新/);
});

test('current unrelated adopted readings remain counted but do not recommend generating routes',()=>{
  const technical=workspace();technical.adopted_routes=null;
  for(const entry of technical.analyses)entry.result.relevance.level='unrelated';
  const summary=deriveWorkbenchSummary({draft,technical});
  assert.equal(summary.readingCount,2);assert.equal(summary.nextPage,'search');assert.match(summary.nextStep,/关联/);
});

test('a defined demand with no acquired or manually supplied material leads to retrieval',()=>{
  const summary=deriveWorkbenchSummary({draft});assert.equal(summary.nextPage,'search');
  assert.match(summary.nextStep,/检索/);
});

test('manual materials can progress without inventing acquired retrieval counts',()=>{
  const technical=workspace();technical.analyses=[];technical.adopted_routes=null;
  technical.source=fixture.analyses[0].source_snapshot;
  const summary=deriveWorkbenchSummary({draft,technical});
  assert.equal(summary.materialCount,0);assert.equal(summary.nextPage,'analysis');
});

test('deriving an overview does not mutate deeply frozen project snapshots',()=>{
  const input=freezeTechnical({projectName:'只读项目',draft,technical:addBrief(workspace()),
    retrieval:{state:{record:{papers:[{id:'p1'}]}}},patents:{state:{record:{records:[{publication_number:'CN1A'}]}}}});
  const before=JSON.stringify(input),summary=deriveWorkbenchSummary(input);
  assert.equal(summary.briefStatus,'已生成');assert.equal(JSON.stringify(input),before);
  assert.deepEqual(deriveWorkbenchSummary(input),summary);
});
