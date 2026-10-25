/** Imported caches receive the same source/citation checks as a fresh accepted run. */
import {checkEvidenceRunForReuse} from './patent-evidence-state.mjs';
import {checkComparisonRevisionForReuse} from './patent-comparison-state.mjs';
import {verifyMultiPatentBundle} from './multi-patent-source.mjs';
import {projectRoutesMatrix,verifyRoutesResult} from './candidate-routes-state.mjs';
import {MULTI_SCOPE} from './multi-patent-state.mjs';
import {BRIEF_SCOPE} from './industry-brief.mjs';
import {buildBriefReadingAids} from './brief-reading-aids.mjs';
import {PATENT_PROVIDER,PATENT_SOURCE} from './patent-state.mjs';
import {evidenceSourceUnits} from './evidence-units.mjs';

const fail=()=>{throw Error('项目缓存的原文、引用或派生快照无法核对，当前项目已保留。');};
const canonical=value=>JSON.stringify(value,(_key,item)=>item&&typeof item==='object'&&!Array.isArray(item)?Object.fromEntries(Object.keys(item).sort().map(key=>[key,item[key]])):item);
const same=(a,b)=>canonical(a)===canonical(b);
const conditionKey=item=>JSON.stringify([item.text,item.category,item.requirement]);
function ownRecord(run){const source=run.source_snapshot;return {need_snapshot:run.need_snapshot,ranking_query:run.ranking_query,records:[{publication_number:run.publication_number,origins:[source]}]};}
function ownContext(revision,parentRun){const source=revision.result.source_snapshot,parent=revision.parent_evidence;
 return {demand:revision.demand_card_snapshot,record_identity:revision.record_identity,parent_pending:false,fulltext:source,
  parent_run:parentRun||{...parent,source_snapshot:source}};
}
function plainReferences(value,source){
 const copy=structuredClone(value),units=evidenceSourceUnits(source),stack=[copy];
 while(stack.length){const item=stack.pop();if(!item||typeof item!=='object')continue;
  if(Object.hasOwn(item,'unit_id')&&Object.hasOwn(item,'quote')){
   const names=Object.keys(item).sort(),base=['paragraph_id','quote','section','unit_id'].sort(),expanded=[...base,'publication_number','source_hash','start','end'].sort();
   if(!same(names,base)&&!same(names,expanded))fail();
   if(same(names,expanded)){const unit=units.find(unit=>unit.unit_id===item.unit_id);if(!unit||item.publication_number!==source.publication_number||item.source_hash!==source.source_hash||item.start!==unit.start||item.end!==unit.end)fail();for(const key of ['publication_number','source_hash','start','end'])delete item[key];}
  }
  stack.push(...Object.values(item));
 }return copy;
}
export async function validateCachedPatentArtifacts(snapshot){
 const objects=[],seen=new Set(),stack=[snapshot];
 while(stack.length){const value=stack.pop();if(!value||typeof value!=='object'||seen.has(value))continue;seen.add(value);objects.push(value);stack.push(...Object.values(value));}
 const runs=objects.filter(value=>['patent-evidence-card/1.0','patent-evidence-card/1.1'].includes(value.schema_version)&&('source_snapshot'in value||'model_draft'in value||'citation_check'in value));
 for(const holder of objects){
  if(holder.evidence_cards)for(const entry of Object.values(holder.evidence_cards)){if(!runs.includes(entry.run)||!Array.isArray(entry.history)||entry.pending_run&&!runs.includes(entry.pending_run)||entry.history.some(old=>!runs.includes(old.run)))fail();}
  if(holder.condition_comparisons)for(const state of Object.values(holder.condition_comparisons)){const valid=revision=>revision?.result?.schema_version==='patent-condition-comparison/1.0';if(state.entry&&(!valid(state.entry.revision)||!Array.isArray(state.entry.history)||state.entry.pending_revision&&!valid(state.entry.pending_revision)||state.entry.history.some(old=>!valid(old.revision))))fail();}
  if(holder.matrix&&holder.matrix.schema_version!=='multi-patent-evidence-comparison/1.0')fail();
 }
 for(const run of runs){const plain=plainReferences(run,run.source_snapshot),checked=await checkEvidenceRunForReuse(plain,ownRecord(plain),plain.publication_number,plain.source_snapshot);if(!same(plain,checked))fail();}
 const revisions=objects.filter(value=>value.result?.schema_version==='patent-condition-comparison/1.0');
 for(const revision of revisions){
  const parent=runs.find(run=>run.publication_number===revision.parent_evidence?.publication_number&&run.generated_at===revision.parent_evidence?.generated_at&&run.source_snapshot.source_hash===revision.parent_evidence?.source_hash);
  const plain=plainReferences(revision,revision.result.source_snapshot),checked=await checkComparisonRevisionForReuse(plain,ownContext(plain,parent));if(!same(plain,checked))fail();
 }
 for(const value of objects)if(value.fulltexts_loaded){
  for(const [id,source]of Object.entries(value.fulltexts_loaded)){
   if(source.publication_number!==id||source.provider!==PATENT_PROVIDER||source.source_url!==PATENT_SOURCE||!['available','partial','unavailable'].includes(source.status))fail();
   const missing=['claims','description'].filter(key=>!source[key]?.length);
   if(!same([...source.missing_sections].sort(),missing.sort())||source.status!==(missing.length===2?'unavailable':missing.length?'partial':'available'))fail();
   if(!['title','abstract'].includes(source.field)||!Number.isSafeInteger(source.page)||source.page<1||source.page>500||!Number.isSafeInteger(source.position)||source.position<0||source.position>9||typeof source.query!=='string'||!source.query.trim())fail();
   for(const section of ['claims','description']){const ids=new Set();for(const part of source[section]){if(typeof part.id!=='string'||!part.id||ids.has(part.id)||typeof part.text!=='string'||!part.text.trim())fail();ids.add(part.id);}}
  }
 }
 const matrices=objects.filter(value=>value.schema_version==='multi-patent-evidence-comparison/1.0');
 for(const matrix of matrices){
  if(!Array.isArray(matrix.columns)||!Array.isArray(matrix.input_snapshot?.selected_ids)||!same(matrix.columns.map(col=>col.publication_number),matrix.input_snapshot.selected_ids)||new Set(matrix.input_snapshot.selected_ids).size!==matrix.columns.length||matrix.scope_note!==MULTI_SCOPE||!same(matrix.assembly_usage,{api_calls:0}))fail();
  for(const col of matrix.columns){
   if(col.availability!=='ready'){if(col.bundle||col.cells||!['missing_comparison','pending_review','different_basis','stale','invalid_source'].includes(col.availability)||!Array.isArray(col.reasons))fail();continue;}
   const bundle=col.bundle,run=bundle?.evidence_entry?.run,revision=bundle?.comparison_revision;if(!run||!revision||bundle.publication_number!==col.publication_number)fail();
   const plainRevision=plainReferences(revision,revision.result.source_snapshot);
   const record={...ownRecord(run),fulltexts_loaded:{[col.publication_number]:bundle.fulltext},evidence_cards:{[col.publication_number]:bundle.evidence_entry},condition_comparisons:{[col.publication_number]:{entry:{revision:plainRevision,...bundle.comparison_notes}}}};
   const checked=await verifyMultiPatentBundle({smart_state:{record},comparison_contexts:{[col.publication_number]:ownContext(revision,run)}},col.publication_number);
   if(!same(checked,bundle))fail();
   const local=new Map(revision.confirmed_input.conditions.map(item=>[conditionKey(item),item]));
   if(revision.confirmed_input.need_context!==matrix.need_context||local.size!==matrix.common_conditions.length)fail();
   const expectedCells=matrix.common_conditions.map(condition=>{const item=local.get(conditionKey(condition));if(!item)fail();const comparison=revision.result.comparisons.find(row=>row.condition.condition_id===item.condition_id);return {baseline_condition_id:condition.condition_id,local_condition_id:item.condition_id,status:comparison.status,explanation:comparison.explanation,citations:comparison.citations,follow_up_question:comparison.follow_up_question};});
   const expectedMap=Object.fromEntries(expectedCells.map(cell=>[cell.baseline_condition_id,cell.local_condition_id]));
   if(!same(col.cells,expectedCells)||!same(col.condition_id_map,expectedMap))fail();
  }
  const baseline=matrix.columns.find(col=>col.publication_number===matrix.baseline?.publication_number);
  if(baseline?.availability!=='ready'||!same(matrix.common_conditions,baseline.bundle.comparison_revision.confirmed_input.conditions)||!same(matrix.baseline.parent_evidence,baseline.bundle.comparison_revision.parent_evidence)||matrix.baseline.comparison_generated_at!==baseline.bundle.comparison_revision.result.generated_at)fail();
  const versions=matrix.columns.map(col=>({publication_number:col.publication_number,availability:col.availability,...(col.bundle?{source_hash:col.bundle.source_hash,evidence_generated_at:col.bundle.evidence_entry.run.generated_at,comparison_generated_at:col.bundle.comparison_revision.result.generated_at}:{})}));
  if(!same(matrix.input_snapshot.selected_versions,versions))fail();
 }
 for(const revision of objects.filter(value=>value.result?.schema_version==='candidate-technical-routes/1.0')){
  verifyRoutesResult(revision.result);const matrix=revision.identity?.matrix;if(!matrices.includes(matrix)||!same(await projectRoutesMatrix(matrix),revision.result.input_snapshot))fail();
 }
 for(const brief of objects.filter(value=>value.document?.route_result?.schema_version==='candidate-technical-routes/1.0')){
  const doc=brief.document,result=doc.route_result;verifyRoutesResult(result);
  if(!same(result,brief.identity?.entry?.result)||doc.review_notes!==brief.identity.notes||doc.notes_need_review!==brief.identity.notes_need_review||doc.title!=='产业技术简报'||typeof doc.created_at!=='string'||Number.isNaN(Date.parse(doc.created_at))||doc.scope_note!==BRIEF_SCOPE||doc.method!=='deterministic_adopted_routes_template'||doc.new_model_calls!==0||!same(doc.reading_aids,buildBriefReadingAids(result))||!same(doc.summary,{route_count:result.routes.length,mandatory_conflict_count:result.routes.filter(route=>route.mandatory_conflict).length,information_gap_count:result.routes.filter(route=>route.has_information_gap).length}))fail();
 }
}
