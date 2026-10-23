import {PATENT_SOURCE,PATENT_PROVIDER} from './patent-state.mjs';
import {evidenceSourceUnits,hasEvidenceText} from './evidence-units.mjs';
const copy=value=>structuredClone(value);
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const chars=value=>Array.from(value).length;
const fail=message=>{throw Error(message);};
function string(value,label,max=2000,empty=false){if(typeof value!=='string'||(!empty&&!hasEvidenceText(value))||chars(value)>max)fail(`${label}为空或长度超出限制。`);return value;}
function list(value,label,min,max,check){if(!Array.isArray(value)||value.length<min||value.length>max)fail(`${label}数量不符合限制。`);return value.map(check);}
function section(value,label){const ids=new Set();return list(value,label,0,400,part=>{if(!part||typeof part!=='object')fail('原文段落格式不完整。');const id=string(part.id,'原文段落标识',100);if(ids.has(id))fail('原文段落标识重复。');ids.add(id);if(part.number!==null&&typeof part.number!=='string')fail('原文段落编号无效。');return {id,number:part.number,text:string(part.text,'原文段落',40000)};});}
export function checkedEvidenceSource(source) {
 if(!source||!['available','partial'].includes(source.status))fail('请先读取可用或部分可用的中文正文。');
 const clean={publication_number:string(source.publication_number,'公开号',50),title:string(source.title,'原文标题',2000),status:source.status,claims:section(source.claims,'权利要求'),description:section(source.description,'说明书')};
 const parts=[...clean.claims,...clean.description];if(!parts.length||parts.length>400||parts.reduce((sum,p)=>sum+chars(p.text),0)>40000)fail('正文须为 1–400 段、合计不超过 40,000 字符；请使用完整且符合限制的来源，系统不会截断。');
 return clean;
}
export function evidenceManifest(source) {
 return {publication_number:source.publication_number,title:source.title,status:source.status,
  claims:source.claims.map(({id,number,text})=>({id,number,text})),description:source.description.map(({id,number,text})=>({id,number,text}))};
}
export async function evidenceSourceHash(source) {
 const bytes=new TextEncoder().encode(JSON.stringify(evidenceManifest(source)));
 return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),byte=>byte.toString(16).padStart(2,'0')).join('');
}
function context(record,id){const row=record?.records.find(row=>row.publication_number===id),origin=row?.origins?.[0];if(!origin)fail('所选专利不在当前检索记录中。');return {query:origin.query,field:origin.field,page:origin.page,position:origin.position,publication_number:id,ranking_query:record.ranking_query,need_snapshot:record.need_snapshot};}
export async function beginEvidence(state,id,requestId) {
 const source=state.record?.fulltexts_loaded?.[id];checkedEvidenceSource(source);
 const payload={...context(state.record,id),expected_source_hash:await evidenceSourceHash(source)};
 const errors={...state.evidence_errors};delete errors[id];
 return {...state,evidence_pending:{request_id:requestId,payload,record_identity:JSON.stringify({need_snapshot:state.record.need_snapshot,ranking_query:state.record.ranking_query,query_snapshot:state.record.query_snapshot,demand_snapshot:state.record.demand_snapshot})},evidence_errors:errors};
}
export function evidencePayload(state){if(!state.evidence_pending)fail('没有待执行的证据卡请求。');return copy(state.evidence_pending.payload);}
function checkedRef(ref,source,units){if(!ref||!['claims','description'].includes(ref.section))fail('引用的原文类别无效。');const id=string(ref.paragraph_id,'引用段落标识',100),quote=string(ref.quote,'引用文字',500);const part=source[ref.section].find(p=>p.id===id);if(!part||!part.text.includes(quote))fail('引用文字与指定原文段落不匹配。');const clean={section:ref.section,paragraph_id:id,quote};if(units){const unit=units.get(ref.unit_id);if(!unit||unit.section!==ref.section||unit.paragraph_id!==id||unit.text!==quote)fail('引用与所选原文片段不匹配。');return {unit_id:unit.unit_id,...clean};}return clean;}
function checkedUnits(value,source){
 const expected=evidenceSourceUnits(source);
 if(!Array.isArray(value)||value.length!==expected.length)fail('原文片段清单与来源正文不匹配。');
 const clean=value.map(unit=>{if(!unit||!Number.isInteger(unit.start)||!Number.isInteger(unit.end))fail('原文片段位置无效。');return {unit_id:unit.unit_id,section:unit.section,paragraph_id:unit.paragraph_id,start:unit.start,end:unit.end,text:unit.text};});
 if(!same(clean,expected))fail('原文片段标识、位置或文字与来源正文不匹配。');return expected;
}
function checkedScope(value,source){
 const unverified_materials=['附图','PDF','法律状态','工程试验'];
 if(!value||!same(value.missing_sections,source.missing_sections)||!same(value.unverified_materials,unverified_materials)||!same(value.warnings,source.warnings))fail('本次采集与核验范围与来源记录不一致。');
 return {missing_sections:[...source.missing_sections],unverified_materials,warnings:[...source.warnings]};
}
async function checkedRun(response,payload){
 if(!response||!['patent-evidence-card/1.0','patent-evidence-card/1.1'].includes(response.schema_version)||response.publication_number!==payload.publication_number||response.ranking_query!==payload.ranking_query||response.need_snapshot!==payload.need_snapshot)fail('证据卡公开号或匹配需求与本次请求不一致。');
 const unitSelection=response.schema_version==='patent-evidence-card/1.1';
 const rawSource=response.source_snapshot,manifest=checkedEvidenceSource(rawSource);
 if(rawSource.provider!==PATENT_PROVIDER||rawSource.source_url!==PATENT_SOURCE)fail('证据卡原文来源与官方来源不一致。');
 if(manifest.publication_number!==payload.publication_number||rawSource.source_hash!==payload.expected_source_hash||await evidenceSourceHash(manifest)!==payload.expected_source_hash)fail('证据卡原文哈希或公开号与指定正文不一致。');
 for(const field of ['query','field','page','position'])if(rawSource[field]!==payload[field])fail('证据卡原文来源位置与请求不一致。');
 if(response.title!==manifest.title)fail('证据卡标题与原文标题不一致。');
 const source={provider:PATENT_PROVIDER,source_url:PATENT_SOURCE,retrieved_at:string(rawSource.retrieved_at,'原文读取时间',100),query:payload.query,field:payload.field,page:payload.page,position:payload.position,...manifest,missing_sections:list(rawSource.missing_sections,'缺失部分',0,2,item=>{if(!['claims','description'].includes(item))fail('原文缺失部分无效。');return item;}),warnings:list(rawSource.warnings,'原文提醒',0,50,item=>string(item,'原文提醒',2000)),source_hash:payload.expected_source_hash};
 const missing=['claims','description'].filter(name=>!source[name].length);if(!same([...source.missing_sections].sort(),[...missing].sort())||source.status!==(missing.length?'partial':'available'))fail('原文缺失部分与正文状态不一致。');
 let source_units,acquisition_scope,units;
 if(unitSelection){if(response.citation_method!=='source-unit-selection/1.0')fail('引用选择方式无效。');source_units=checkedUnits(response.source_units,source);units=new Map(source_units.map(unit=>[unit.unit_id,unit]));acquisition_scope=checkedScope(response.acquisition_scope,source);}
 const draft=response.model_draft;if(!draft)fail('证据卡内容不完整。');let citationCount=0;
 const refs=(items,min)=>list(items,'引用',min,3,item=>{citationCount++;return checkedRef(item,source,units);});
 const findings=(items,label,min)=>list(items,label,min,5,item=>({text:string(item?.text,label,500),citations:refs(item?.citations,1)}));
 const technical_points=findings(draft.technical_points,'技术思路',1),conditions=findings(draft.conditions,'原文所列条件',0),limitations=findings(draft.limitations,'原文明示局限',0);
 const inferences=unitSelection?findings(draft.inferences,'AI初步推测',0):undefined;
 if(!draft.relevance||!['direct','indirect','unclear'].includes(draft.relevance.level))fail('与需求关联类别无效。');
 const relevance={level:draft.relevance.level,text:string(draft.relevance.text,'与需求关联',600),citations:refs(draft.relevance.citations,draft.relevance.level==='unclear'?0:1)};
 const open_questions=list(draft.open_questions,'待验证问题',0,6,item=>string(item,'待验证问题',300));
 if(response.citation_check?.status!=='matched'||response.citation_check.citation_count!==citationCount)fail('引用核对数量不一致。');
 let usage=null;if(response.usage!==null){const u=response.usage;if(!u||!['prompt_tokens','completion_tokens','total_tokens'].every(field=>Number.isInteger(u[field])&&u[field]>=0)||u.total_tokens!==u.prompt_tokens+u.completion_tokens)fail('模型 token 用量不完整。');usage={prompt_tokens:u.prompt_tokens,completion_tokens:u.completion_tokens,total_tokens:u.total_tokens};}
 const run={schema_version:response.schema_version,publication_number:payload.publication_number,title:manifest.title,model:string(response.model,'模型名称',200),generated_at:string(response.generated_at,'生成时间',100),need_snapshot:payload.need_snapshot,ranking_query:payload.ranking_query,source_snapshot:source,model_draft:{technical_points,conditions,limitations,relevance,open_questions},citation_check:{status:'matched',citation_count:citationCount},usage,scope_note:string(response.scope_note,'证据卡适用范围',2000)};
 if(unitSelection){run.citation_method='source-unit-selection/1.0';run.source_units=source_units;run.acquisition_scope=acquisition_scope;run.model_draft.inferences=inferences;if(response.provider_response_model!==undefined)run.provider_response_model=response.provider_response_model===null?null:string(response.provider_response_model,'模型返回名称',200);}
 return run;
}
export async function acceptEvidence(state,requestId,response){
 const pending=state.evidence_pending;if(!pending||pending.request_id!==requestId||!state.record)return state;
 const payload=pending.payload;if(!same(context(state.record,payload.publication_number),Object.fromEntries(Object.entries(payload).filter(([key])=>key!=='expected_source_hash')))||pending.record_identity!==JSON.stringify({need_snapshot:state.record.need_snapshot,ranking_query:state.record.ranking_query,query_snapshot:state.record.query_snapshot,demand_snapshot:state.record.demand_snapshot}))return state;
 const loaded=state.record.fulltexts_loaded[payload.publication_number];if(!loaded||await evidenceSourceHash(loaded)!==payload.expected_source_hash)fail('当前正文版本已变化，请重新读取并主动生成证据卡。');
 const run=await checkedRun(response,payload),old=state.record.evidence_cards?.[payload.publication_number];
 const entry=old?{...old,pending_run:run}:{run,review_notes:'',history:[],pending_run:null,notes_need_review:false};
 const errors={...state.evidence_errors};delete errors[payload.publication_number];
 return {...state,evidence_pending:null,evidence_errors:errors,record:{...state.record,evidence_cards:{...state.record.evidence_cards,[payload.publication_number]:entry}}};
}
export function failEvidence(state,requestId,message){const pending=state.evidence_pending;if(!pending||pending.request_id!==requestId)return state;return {...state,evidence_pending:null,evidence_errors:{...state.evidence_errors,[pending.payload.publication_number]:String(message)}};}
function updateEntry(state,id,update){const entry=state.record?.evidence_cards?.[id];if(!entry)fail('该专利尚无可用的证据卡。');return {...state,record:{...state.record,evidence_cards:{...state.record.evidence_cards,[id]:update(entry)}}};}
export function setEvidenceNotes(state,id,notes){string(notes,'人工备注',10000,true);return updateEntry(state,id,entry=>({...entry,review_notes:notes}));}
export function adoptEvidence(state,id){return updateEntry(state,id,entry=>{if(!entry.pending_run)fail('没有待采用的新证据卡。');return {...entry,run:entry.pending_run,pending_run:null,history:[...entry.history,{run:copy(entry.run),review_notes:entry.review_notes,notes_need_review:Boolean(entry.notes_need_review)}],notes_need_review:Boolean(entry.review_notes)};});}
export function keepEvidence(state,id){return updateEntry(state,id,entry=>({...entry,pending_run:null}));}
export function evidenceCardsForExport(record){return copy(Object.fromEntries(Object.entries(record?.evidence_cards||{}).map(([id,entry])=>[id,{run:entry.run,review_notes:entry.review_notes,history:entry.history||[],pending_run:entry.pending_run||null,notes_need_review:Boolean(entry.notes_need_review)}])));}
export function buildEvidenceExport(state,id,nowISO){const entry=evidenceCardsForExport(state.record)[id];if(!entry)fail('该专利尚无可下载的证据卡。');return {schema_version:entry.run.schema_version,exported_at:nowISO,...entry};}

// Revalidate a cached adopted card without sending a request or modifying its entry.
export async function checkEvidenceRunForReuse(run,record,publicationNumber,fulltext) {
 try {
  const frozen=copy(run),source=frozen.source_snapshot;
  if(frozen.publication_number!==publicationNumber)fail('采用稿与所选公开号不一致。');
  const payload={...Object.fromEntries(['query','field','page','position'].map(key=>[key,source[key]])),
   publication_number:publicationNumber,need_snapshot:frozen.need_snapshot,ranking_query:frozen.ranking_query,
   expected_source_hash:await evidenceSourceHash(checkedEvidenceSource(source))};
  const clean=await checkedRun(frozen,payload);
  const loaded=checkedEvidenceSource(fulltext);
  if(fulltext.provider!==PATENT_PROVIDER||fulltext.source_url!==PATENT_SOURCE||loaded.publication_number!==publicationNumber)
   fail('当前正文的官方来源或公开号无效。');
  const location=value=>{
   string(value.query,'来源检索词',100);
   if(!['title','abstract'].includes(value.field)||!Number.isInteger(value.page)||value.page<1||value.page>500
    ||!Number.isInteger(value.position)||value.position<0||value.position>9)fail('来源位置无效。');
   return Object.fromEntries(['query','field','page','position'].map(key=>[key,value[key]]));
  };
  location(source);location(fulltext);
  const missing=['claims','description'].filter(key=>!loaded[key].length);
  if(!same([...fulltext.missing_sections].sort(),missing.sort())||loaded.status!==(missing.length?'partial':'available')
   ||!Array.isArray(fulltext.warnings)||fulltext.warnings.some(item=>typeof item!=='string'))fail('当前正文获取范围无效。');
  const current=context(record,publicationNumber);
  if(!same(evidenceManifest(clean.source_snapshot),loaded)||!same(location(source),location(fulltext))
   ||!same(location(source),location(current))||clean.need_snapshot!==current.need_snapshot||clean.ranking_query!==current.ranking_query
   ||!same(source.missing_sections,fulltext.missing_sections)||!same(source.warnings,fulltext.warnings))
   throw Object.assign(Error('采用证据卡与当前正文或检索版本不同。'),{kind:'stale'});
  return clean;
 }catch(error){if(!error.kind)error.kind='invalid_source';throw error;}
}
