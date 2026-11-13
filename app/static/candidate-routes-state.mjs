import {multiMatrixIsStale,describeMaterialScope} from './multi-patent-state.mjs';
import {verifyMultiPatentBundle} from './multi-patent-source.mjs';
import {evidenceSourceUnits,hasEvidenceText} from './evidence-units.mjs';

const clone=structuredClone;
const fail=message=>{throw Error(message);};
const object=x=>x!==null&&typeof x==='object'&&!Array.isArray(x);
const canonical=x=>JSON.stringify(x,(_key,value)=>object(value)?Object.fromEntries(Object.keys(value).sort().map(k=>[k,value[k]])):value);
const same=(a,b)=>canonical(a)===canonical(b);
const size=x=>Array.from(x).length;
const fields=(value,names)=>{if(!object(value)||!same(Object.keys(value).sort(),[...names].sort()))fail('路线字段不完整或含额外字段。');};
const text=(value,max)=>{if(typeof value!=='string'||!hasEvidenceText(value)||size(value)>max)fail('路线文字为空或超长。');return value;};
const list=(value,max,min=0)=>{if(!Array.isArray(value)||value.length<min||value.length>max)fail('路线条目数量无效。');return value;};
const strings=(value,maxItems,maxText,min=0)=>list(value,maxItems,min).map(x=>text(x,maxText));
const conditionKey=c=>JSON.stringify([c.text,c.category,c.requirement]);
const SOURCE=['provider','source_url','retrieved_at','query','field','page','position','publication_number','title','status','claims','description','missing_sections','warnings'];
const ref4=r=>Object.fromEntries(['unit_id','section','paragraph_id','quote'].map(k=>[k,r[k]]));
const freeze=x=>{if(x&&typeof x==='object'){Object.freeze(x);Object.values(x).forEach(freeze);}return x;};
export const ROUTES_SCOPE='候选技术路线属于应用推断，仅依据本次纳入的已采用证据及所引用片段；已核对冻结快照与引用自一致，未重新检查源站最新状态，也不认证客户端材料来源。原文引用存在不代表解释成立，旧条件对照仍是模型初读；跨材料组合及工程效果均待验证。未核验附图、PDF、法律状态或专利许可。采用仅表示选作工作材料。';
const resolve=context=>typeof context==='function'?context():context;
function capture(context){
 const ctx=resolve(context),matrix=ctx?.multi_state?.matrix;
 if(!matrix)fail('请先整理多份专利证据对照。');
 if(multiMatrixIsStale(ctx.multi_state,ctx.multi_context).stale)fail('证据矩阵已过期，请重新整理。');
 if(!matrix.columns.some(c=>c.availability==='ready'))fail('没有可用证据，不能生成路线。');
 return {matrix,guard:ctx.multi_state.matrix_guard};
}
function current(identity,context){
 try{const next=capture(context);return identity.matrix===next.matrix&&identity.guard===next.guard;}
 catch{return false;}
}
export function createRoutesState(){return {confirmation:null,pending:null,pending_revision:null,entry:null,history:[],notes:'',notes_error:null,notes_need_review:false,error:null};}
export function routesReadiness(state,context){
 try{const identity=capture(context);return {available:true,confirmed:Boolean(state.confirmation)&&current(state.confirmation,context),
  included:identity.matrix.columns.filter(c=>c.availability==='ready'),excluded:identity.matrix.columns.filter(c=>c.availability!=='ready'),reason:null};}
 catch(error){return {available:false,confirmed:false,included:[],excluded:[],reason:error.message};}
}
export function confirmRoutes(state,context,checked){
 if(state.pending)fail('路线生成中，请稍后操作。');
 return {...state,confirmation:checked?capture(context):null,error:null};
}
export async function projectRoutesMatrix(matrix){
 if(!matrix||matrix.schema_version!=='multi-patent-evidence-comparison/1.0')fail('请先整理证据矩阵。');
 const materials=[],excluded=[];
 for(const col of matrix.columns){
  if(col.availability!=='ready'){excluded.push({publication_number:col.publication_number,title:col.title,availability:col.availability,reasons:clone(col.reasons)});continue;}
  const bundle=col.bundle,run=bundle.evidence_entry.run,revision=bundle.comparison_revision,result=revision.result;
  const draft=clone(run.model_draft);
  for(const group of ['technical_points','conditions','limitations','inferences'])for(const item of draft[group])item.citations=item.citations.map(ref4);
  draft.relevance.citations=draft.relevance.citations.map(ref4);
  materials.push({publication_number:col.publication_number,
   source_snapshot:Object.fromEntries(SOURCE.map(k=>[k,clone(bundle.fulltext[k])])),source_hash:bundle.source_hash,
   evidence:{generated_at:run.generated_at,need_snapshot:run.need_snapshot,ranking_query:run.ranking_query,model_draft:draft},
   comparison:{generated_at:result.generated_at,need_context:result.need_context,conditions:clone(result.conditions),model_selection:clone(result.model_selection),
    comparisons:result.comparisons.map(row=>({...clone(row),citations:row.citations.map(ref4)})),
    parent_evidence:{generated_at:revision.parent_evidence.generated_at,source_hash:revision.parent_evidence.source_hash}}});
 }
 if(!materials.length)fail('没有可用证据，不能生成路线。');
 const bytes=new TextEncoder().encode(JSON.stringify(matrix));
 const matrixID=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),n=>n.toString(16).padStart(2,'0')).join('');
 const payload={confirmed:true,matrix_id:matrixID,need_context:matrix.need_context,conditions:clone(matrix.common_conditions),selected_ids:[...matrix.input_snapshot.selected_ids],materials,excluded};
 if(new TextEncoder().encode(JSON.stringify(payload)).length>2*1024*1024)fail('路线请求超过2MiB，未调用模型。');
 return payload;
}
export async function beginRoutes(state,context,requestId){
 if(state.pending||state.pending_revision)fail('请先处理正在生成或待采用的路线稿。');
 if(!state.confirmation||!current(state.confirmation,context))fail('请先核对本次需求、证据范围与共同条件。');
 const identity=capture(context),ctx=resolve(context);
 for(const col of identity.matrix.columns.filter(c=>c.availability==='ready')){
  const bundle=await verifyMultiPatentBundle(ctx.multi_context,col.publication_number);
  if(!same(bundle,col.bundle))fail('采用证据与矩阵不同，请重新整理。');
 }
 const payload=await projectRoutesMatrix(identity.matrix);
 if(!current(identity,context))fail('准备期间输入或证据已变化，请重新核对。');
 return {...state,pending:{request_id:requestId,identity,payload:freeze(payload)},error:null};
}
export function routesPayload(state){if(!state.pending)fail('请先准备并核对路线输入。');return clone(state.pending.payload);}

export function routesRegistry(payload){
 const registry=[];
 for(const material of payload.materials){
  const units=evidenceSourceUnits(material.source_snapshot),used=new Set();
  const draft=material.evidence.model_draft,all=[];
  for(const group of ['technical_points','conditions','limitations','inferences'])for(const item of draft[group])all.push(...item.citations);
  all.push(...draft.relevance.citations);for(const row of material.comparison.comparisons)all.push(...row.citations);
  for(const ref of all){
   const unit=units.find(u=>u.unit_id===ref.unit_id);
   if(!unit||unit.section!==ref.section||unit.paragraph_id!==ref.paragraph_id||unit.text!==ref.quote)fail('指定原文单元无法核对。');
   used.add(unit.unit_id);
  }
  for(const unit of units)if(used.has(unit.unit_id))registry.push({reference_id:`e${String(registry.length+1).padStart(6,'0')}`,
   publication_number:material.publication_number,source_hash:material.source_hash,unit_id:unit.unit_id,section:unit.section,
   paragraph_id:unit.paragraph_id,start:unit.start,end:unit.end,quote:unit.text});
 }
 return registry;
}
function validateSelection(selection){
 fields(selection,['routes','no_route_reason','open_questions']);list(selection.routes,3);strings(selection.open_questions,5,200);
 if(!selection.routes.length){text(selection.no_route_reason,500);list(selection.open_questions,5,1);}
 else if(selection.no_route_reason!==null)fail('有路线时无路线原因须为null。');
 const ids=new Set();
 for(const route of selection.routes){
  fields(route,['route_id','title','target_problem','proposal','technical_basis','assumptions','gaps','verification_steps']);
  if(typeof route.route_id!=='string'||!/^r[0-9]{4}$/.test(route.route_id)||ids.has(route.route_id))fail('路线编号无效或重复。');ids.add(route.route_id);
  text(route.title,80);text(route.target_problem,300);text(route.proposal,600);
  strings(route.assumptions,5,200);strings(route.gaps,5,200);strings(route.verification_steps,5,250,1);
  for(const basis of list(route.technical_basis,5,1)){
   fields(basis,['text','reference_ids']);text(basis.text,300);list(basis.reference_ids,3,1);
   if(new Set(basis.reference_ids).size!==basis.reference_ids.length||basis.reference_ids.some(id=>typeof id!=='string'||!/^e[0-9]{6}$/.test(id)))fail('引用编号无效或重复。');
  }
 }
 function length(value){return typeof value==='string'?size(value):Array.isArray(value)?value.reduce((n,x)=>n+length(x),0):object(value)?Object.values(value).reduce((n,x)=>n+length(x),0):0;}
 if(length(selection)>5000)fail('路线文本超过5000码点。');
}
export function expandRouteSelection(selection,payload,registry){
 validateSelection(selection);const lookup=new Map(registry.map(r=>[r.reference_id,r]));
 return selection.routes.map(route=>{
  const used=new Set();
  const basis=route.technical_basis.map(item=>({text:item.text,citations:item.reference_ids.map(id=>{
   const ref=lookup.get(id);if(!ref)fail('未知原文引用编号。');used.add(ref.publication_number);return clone(ref);
  })}));
  const materials=payload.materials.filter(m=>used.has(m.publication_number));
  const comparisons=payload.conditions.map(condition=>({condition:clone(condition),comparisons:materials.map(material=>{
   const row=material.comparison.comparisons.find(r=>conditionKey(r.condition)===conditionKey(condition));
   if(!row)fail('共同条件缺失。');
   return {publication_number:material.publication_number,title:material.source_snapshot.title,status:row.status,explanation:row.explanation,
    citations:row.citations.map(r=>{const ref=registry.find(x=>x.publication_number===material.publication_number&&x.unit_id===r.unit_id);if(!ref)fail('条件引用缺失。');return clone(ref);}),follow_up_question:row.follow_up_question};
  })}));
  return {...clone(route),technical_basis:basis,source_ids:materials.map(m=>m.publication_number),
   kind:materials.length>1?'cross_source_inference':'application_inference',condition_comparisons:comparisons,
   mandatory_conflict:comparisons.some(c=>c.condition.requirement==='mandatory'&&c.comparisons.some(r=>r.status==='conflict')),
   has_information_gap:route.gaps.length>0||comparisons.some(c=>c.comparisons.some(r=>r.status==='insufficient'))};
 });
}
function checkedResponse(result,payload){
 fields(result,['schema_version','input_snapshot','reference_registry','model_selection','routes','no_route_reason','open_questions','model','provider_response_model','generated_at','usage','usage_status','scope_note']);
 if(result.schema_version!=='candidate-technical-routes/1.0'||!same(result.input_snapshot,payload)||result.scope_note!==ROUTES_SCOPE)fail('路线响应与本次冻结输入不一致。');
 const registry=routesRegistry(payload);
 if(!same(registry,result.reference_registry)||!same(expandRouteSelection(result.model_selection,payload,registry),result.routes)
  ||result.no_route_reason!==result.model_selection.no_route_reason||!same(result.open_questions,result.model_selection.open_questions))fail('路线引用、条件或模型选择无法核对。');
 text(result.model,200);text(result.generated_at,100);if(Number.isNaN(Date.parse(result.generated_at)))fail('生成时间无效。');
 if(result.provider_response_model!==null)text(result.provider_response_model,500);
 if(result.usage===null){if(result.usage_status!=='unknown')fail('用量状态无效。');}
 else{fields(result.usage,['prompt_tokens','completion_tokens','total_tokens']);if(result.usage_status!=='reported'||Object.values(result.usage).some(n=>!Number.isSafeInteger(n)||n<0)||result.usage.total_tokens!==result.usage.prompt_tokens+result.usage.completion_tokens)fail('模型用量无效。');}
 return freeze(clone(result));
}
// Reuse the accepted-route contract when creating derived, local-only documents.
export function verifyRoutesResult(result){return checkedResponse(result,result.input_snapshot);}
export async function acceptRoutes(state,context,requestId,result){
 if(state.pending?.request_id!==requestId)return state;
 const pending=state.pending;if(!current(pending.identity,context))fail('生成期间输入、会话或矩阵已变化，本次响应未采用。');
 const checked=checkedResponse(result,pending.payload);
 if(!current(pending.identity,context))fail('核对期间输入已变化，本次响应未采用。');
 return {...state,pending:null,confirmation:null,pending_revision:{result:checked,identity:pending.identity},error:null};
}
export function failRoutes(state,requestId,message){return state.pending?.request_id===requestId?{...state,pending:null,error:message}:state;}
export function routesIsStale(revision,context){
 const stale=Boolean(revision)&&!current(revision.identity,context);
 return {stale,reasons:stale?['需求、查询、选件、证据版本或矩阵已变化；保留本稿原快照。']:[]};
}
export function adoptRoutes(state,context){
 if(state.notes_error)fail(state.notes_error);
 if(state.pending||!state.pending_revision)fail('没有可采用的完整路线稿。');
 if(routesIsStale(state.pending_revision,context).stale)fail('待采用稿已过期，请重新生成。');
 const history=state.entry?[...state.history,{...state.entry,notes_snapshot:state.notes}]:state.history;
 return {...state,entry:state.pending_revision,pending_revision:null,history,notes_need_review:Boolean(state.notes),error:null};
}
export function keepRoutes(state){if(state.pending)fail('请等待本次生成结束。');return {...state,pending_revision:null,error:null};}
export function setRoutesNotes(state,notes){
 if(typeof notes!=='string')fail('备注须为文字。');
 const error=size(notes)>4000?'备注超过4000字符；内容仍保留，请缩短后再下载或采用新稿。':null;
 return {...state,notes,notes_error:error,notes_need_review:false,error:state.error===state.notes_error?null:state.error};
}
export function buildRoutesExport(state,context,nowISO){
 if(state.notes_error)fail(state.notes_error);
 if(!state.entry&&!state.pending_revision)fail('尚无完整路线稿可下载。');
 const record=revision=>revision?{result:clone(revision.result),...routesIsStale(revision,context),
  material_scope:describeMaterialScope(revision.result.input_snapshot.selected_ids.length,revision.result.input_snapshot.materials.length),
  ...(revision.notes_snapshot!==undefined?{notes_snapshot:revision.notes_snapshot}:{})}:null;
 return {schema_version:'candidate-technical-routes/1.0',exported_at:nowISO,current:record(state.entry),pending:record(state.pending_revision),
  history:state.history.map(record),review_notes:state.notes,notes_need_review:state.notes_need_review,scope_note:ROUTES_SCOPE};
}
