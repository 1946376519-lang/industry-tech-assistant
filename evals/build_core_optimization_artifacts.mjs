/** Derive a new brief/project from accepted public-case responses; never calls a provider. */
import {readFileSync,writeFileSync,mkdirSync,existsSync} from 'node:fs';
import {buildTechnicalBrief,renderTechnicalBrief,validateTechnicalBrief} from '../app/static/technical-brief.mjs';
import {decodeProject,encodeProject} from '../app/static/project-state.mjs';
import {validateTechnicalProject,routesStale} from '../app/static/technical-workspace-state.mjs';
import {deriveTechnicalQuality} from '../app/static/technical-quality.mjs';
const baseline='docs/engineering/evidence/complete-demo-2026-10-25';
const work='outputs/core-optimization-2026-10-25';
const dest=process.argv[2]||`${work}/artifacts-v1`;
if(existsSync(dest))throw Error('Output already exists; historical artifacts must not be overwritten.');
const read=p=>JSON.parse(readFileSync(p,'utf8'));
const accepted=p=>{const v=read(p);if(v.status_code!==200)throw Error('Only accepted responses can enter a brief.');return v.result;};
const analyses=[1,2].map(i=>accepted(`${work}/live-v1/analysis-${i}-v1.json`));
const routes=accepted(`${work}/live-v3/routes-v3.json`),old=read(`${baseline}/real-brief.json`);
const brief=buildTechnicalBrief({need_context:old.need_context,conditions:old.conditions,analyses,routes,
 review_notes:'公开材料与构造企业情境的开发验收。程序检查出处和结构，尚无领域专家或企业现场复核；不得作为可直接实施的工程方案。'});
const project=await decodeProject(readFileSync(`${baseline}/complete-project.json`,'utf8'));
const technical={...project.technical,analyses:[...project.technical.analyses.map(v=>({...v,status:'archived'})),...analyses.map(result=>({result,status:'adopted'}))],
 route_revision:null,adopted_routes:routes,route_history:[...project.technical.route_history,project.technical.adopted_routes],
 brief,brief_history:[...project.technical.brief_history,project.technical.brief]};
validateTechnicalProject(technical);validateTechnicalBrief(brief);
if(routesStale(routes,technical).stale)throw Error('New route must be current in the derived project.');
const packet=await encodeProject({...project,metadata:{name:'产业网络韧性公开材料验收 优化版',notes:'同一公开论文与专利的前后对照，历史版本保留；构造情境，未作工业验证。'},technical});
const restored=await decodeProject(JSON.stringify(packet));validateTechnicalProject(restored.technical);validateTechnicalBrief(restored.technical.brief);
if(JSON.stringify(restored.technical.brief)!==JSON.stringify(brief))throw Error('Round trip changed brief.');
const counts=q=>Object.fromEntries([...new Set(q.flags.map(v=>v.code))].map(code=>[code,q.flags.filter(v=>v.code===code).length]));
const before=deriveTechnicalQuality({analyses:old.analyses,routes:old.routes_result});
const ledger=read(`${work}/paid-ledger/ledger.json`),records=ledger.records;
const audit={schema_version:'core-case-artifact-check/1.0',constructed_scenario:true,source_materials:2,conditions:brief.conditions.length,
 original_source_hashes_unchanged:analyses.every((a,i)=>a.source_snapshot.source_hash===old.analyses[i].source_snapshot.source_hash),
 current_routes:!routesStale(routes,technical).stale,project_round_trip_equal:true,
 before:{summary:old.summary,quality_flag_counts:counts(before),mandatory:before.readiness.routes.map(v=>v.mandatory)},
 after:{summary:brief.summary,quality_flag_counts:counts(brief.quality),mandatory:brief.quality.readiness.routes.map(v=>v.mandatory)},
 evaluation_scope:'Deterministic lexical hints are not semantic accuracy; no industry validation or expert labels.',
 calls:records.length,automatic_retries:0,manual_route_revisions:2,remaining_authorized_calls:6-records.length,
 input_tokens:records.reduce((n,v)=>n+(v.usage?.prompt_tokens||0),0),output_tokens:records.reduce((n,v)=>n+(v.usage?.completion_tokens||0),0),
 provider_seconds:records.reduce((n,v)=>n+(v.elapsed_ms||0),0)/1000,
 conservative_cost_cny:records.reduce((n,v)=>n+v.charge_microcny,0)/1e6,brief_api_calls:0};
mkdirSync(dest,{recursive:true});
for(const [name,value]of Object.entries({'real-brief.json':brief,'complete-project.json':packet,'artifact-check.json':audit}))writeFileSync(`${dest}/${name}`,JSON.stringify(value,null,2)+'\n',{flag:'wx'});
writeFileSync(`${dest}/real-brief.html`,renderTechnicalBrief(brief),{flag:'wx'});
console.log(JSON.stringify(audit));
