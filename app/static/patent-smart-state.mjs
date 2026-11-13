import {evidenceCardsForExport} from './patent-evidence-state.mjs';
import {defaultRankingQuery, knownDemandText} from './retrieval-state.mjs';
import {PATENT_SOURCE, PATENT_PROVIDER, createPatentState, beginPatentSearch, beginPatentNextPage,
 acceptPatentPage, validatePatentInputs, beginPatentFulltext, acceptPatentFulltext} from './patent-state.mjs';
const copy = value => structuredClone(value);
const key = value => JSON.stringify(value);
const strList = value => Array.isArray(value) && value.every(item => typeof item === 'string');
export function createSmartState(draft) {
 const known=knownDemandText(draft);
 return {need:known,ranking_query:defaultRankingQuery(draft),need_manual:false,ranking_manual:false,queries:[],plan:null,demand:copy(draft),record:null,pending:null,fulltext_pending:null,fulltext_errors:{},evidence_pending:null,evidence_errors:{},errors:[]};
}
export function editSmartInput(state,field,value) {
 if(!['need','ranking_query','queries'].includes(field))throw Error('未知多路检索输入。');
 return {...state,[field]:copy(value),...(field==='need'?{need_manual:true}:{}),...(field==='ranking_query'?{ranking_manual:true}:{})};
}
export function syncSmartDemand(state,draft) {
 if(key(state.demand)===key(draft))return state;
 const known=knownDemandText(draft);
 return {...state,demand:copy(draft),need:state.need_manual?state.need:known,ranking_query:state.ranking_manual?state.ranking_query:defaultRankingQuery(draft)};
}
function checkedQueries(queries) {
 if(!Array.isArray(queries)||queries.length<1||queries.length>4)throw Error('请填写 1–4 路查询。');
 const seen=new Set();
 return queries.map(row=>{
  const error=validatePatentInputs(row);if(error)throw Error(error);
  const clean={query:row.query.trim(),field:row.field};const identity=key(clean);
  if(seen.has(identity))throw Error('相同字段与查询词不能重复。');seen.add(identity);return clean;
 });
}
export function applySmartPlan(state,plan) {
 if(!plan||!['technical_concepts','application_contexts','expansion_terms'].every(field=>strList(plan[field]))||typeof plan.ranking_query!=='string'||typeof plan.explanation_zh!=='string'||typeof plan.model!=='string'||typeof plan.generated_at!=='string')throw Error('检索方案字段不完整，请手动填写。');
 const queries=checkedQueries(plan.queries);
 if(!plan.ranking_query.trim()||Array.from(plan.ranking_query).length>600)throw Error('方案匹配需求必须为 1–600 字符。');
 const clean={...Object.fromEntries(['technical_concepts','application_contexts','expansion_terms','ranking_query','explanation_zh','model','generated_at'].map(field=>[field,copy(plan[field])])),queries:queries.map((q,i)=>({...q,rationale:typeof plan.queries[i].rationale==='string'?plan.queries[i].rationale:''}))};
 // Keep the model topic in its proposal; query generation never changes the actual topic or its origin.
 return {...state,plan:{...clean,input_snapshot:{need:state.need,demand:copy(state.demand)}},queries};
}
export function useSmartPlanTopic(state) {
 const plan=state.plan,topic=plan?.ranking_query?.trim();
 if(!topic||Array.from(topic).length>600)throw Error('请先生成并核对专利检索方案，或手动填写中文匹配主题。');
 if(!/\p{Script=Han}/u.test(topic))throw Error('该建议没有中文技术主题；请重新生成方案或手动填写中文主题，可保留PLC等缩写。本次未翻译或调用模型。');
 if(!plan.input_snapshot)throw Error('旧方案没有可核对的原始需求快照；请重新生成方案或手动填写中文主题。');
 if(plan.input_snapshot.need!==state.need||key(plan.input_snapshot.demand)!==key(state.demand))throw Error('生成方案后需求已变化；请重新生成方案，或核对后手动填写中文主题。');
 // Adopting a suggestion affects future work only; previous results retain their actual query and scores.
 return {...state,ranking_query:topic,ranking_manual:true};
}
function freshRecord(state) {
 const queries=checkedQueries(state.queries);
 if(typeof state.ranking_query!=='string'||!state.ranking_query.trim()||Array.from(state.ranking_query.trim()).length>600)throw Error('专利匹配需求须为 1–600 字符，内容不会自动截断。');
 if(typeof state.need!=='string'||Array.from(state.need).length>2000)throw Error('需求描述不能超过 2,000 字符。');
 return {provider:PATENT_PROVIDER,source_url:PATENT_SOURCE,need_snapshot:state.need,ranking_query:state.ranking_query.trim(),query_snapshot:queries,demand_snapshot:copy(state.demand),plan_snapshot:copy(state.plan),routes:queries.map(q=>({...q,search_state:null,error:null,errors:[]})),records:[],score_batches:[],fulltexts_loaded:{},evidence_cards:{},errors:[],partial_reasons:[]};
}
function routeNext(route) {
 const record=route.search_state?.record;
 return !record?1:record.has_next?record.received_pages.at(-1).page+1:null;
}
export function smartLimits(record) {
 return {pages:record.routes.reduce((n,r)=>n+(r.search_state?.record?.received_pages.length||0),0),raw:record.routes.reduce((n,r)=>n+(r.search_state?.record?.upstream_count||0),0)};
}
export function beginSmartRound(state,continuation=false) {
 if(continuation&&!state.record)throw Error('请先完成一次多路检索。');
 const record=continuation?copy(state.record):freshRecord(state);
 const limits=smartLimits(record);if(limits.pages>=500||limits.raw>=5000)throw Error('已达到累计 500 页 / 5,000 条原始位置资源上限。');
 const queue=record.routes.map((r,i)=>routeNext(r)?i:null).filter(i=>i!==null);
 if(!queue.length)throw Error('各路来源均未报告下一页。');
 return {...state,pending:{record,committed:continuation,queue,cursor:0},fulltext_pending:null,evidence_pending:null};
}
export function nextSmartRoute(state) {
 const pending=state.pending;if(!pending||pending.cursor>=pending.queue.length)return null;
 const limits=smartLimits(pending.record);if(limits.pages>=500||limits.raw>=5000)return null;
 const route_index=pending.queue[pending.cursor],route=pending.record.routes[route_index];
 return {route_index,query:route.query,field:route.field,page:routeNext(route)};
}
export function acceptSmartPage(state,response) {
 const request=nextSmartRoute(state);if(!request)throw Error('没有待接收的来源页。');
 const pending=state.pending,route=pending.record.routes[request.route_index];
 let ps=route.search_state;
 ps=ps?beginPatentNextPage(ps):beginPatentSearch({...createPatentState(pending.record.demand_snapshot),query:route.query,field:route.field});
 ps=acceptPatentPage(ps,ps.request_id,response);
 const received=ps.record.received_pages.at(-1);
 const record=copy(pending.record);record.routes[request.route_index]={...route,search_state:ps,error:null};
 // The base adapter validates every raw row before deduplicating a page. Keep
 // those coordinates as provenance even when a patent was seen on an older page.
 for(const raw of response.records) {
  const item=ps.record.records.find(row=>row.publication_number===raw.publication_number);
  const abstract=typeof raw.abstract==='string'?raw.abstract:'';
  const origin={query:route.query,field:route.field,page:raw.page,position:raw.position,source_rank:raw.source_rank,retrieved_at:received.retrieved_at};
  const existing=record.records.find(row=>row.publication_number===item.publication_number);
  if(existing){existing.origins.push(origin);if(!existing.abstract&&abstract){existing.abstract=abstract;existing.unscored_reason=existing.score===null?'not_ranked':null;}}
  else record.records.push({...item,origins:[origin],raw_score:null,score:null,display_group:'unscored',rerank_rank:null,unscored_reason:item.abstract?'not_ranked':'missing_abstract',tokens_before:null,tokens_after:null,truncated:false,passage_used:null,input_ids:null});
 }
 return {...state,record,pending:{...pending,record,committed:true,cursor:pending.cursor+1},fulltext_errors:pending.committed?state.fulltext_errors:{},evidence_errors:pending.committed?state.evidence_errors:{}};
}
export function failSmartRoute(state,message) {
 if(!state.pending)return state;
 const pending=state.pending,request=nextSmartRoute(state);if(!request)return state;
 const record=copy(pending.record),route=record.routes[request.route_index];
 route.error=String(message);route.errors.push(String(message));record.errors.push(`${route.query}：${message}`);
 return {...state,record:pending.committed?record:state.record,pending:{...pending,record,cursor:pending.cursor+1},errors:[...state.errors,String(message)]};
}
export function finishSmartRound(state,reason=null) {
 if(!state.pending)return state;
 let record=state.pending.committed?copy(state.pending.record):state.record;
 if(record&&reason&&state.pending.committed){record.partial_reasons.push(String(reason));}
 if(record&&state.pending.committed) {
  const limits=smartLimits(record);if(limits.pages>=500||limits.raw>=5000)record.partial_reasons.push('已达到累计 500 页 / 5,000 条原始位置资源上限。');
 }
 return {...state,record,pending:null,errors:reason?[...state.errors,reason]:state.errors};
}
export function isSmartStale(state) {
 return Boolean(state.record&&(state.record.need_snapshot!==state.need||state.record.ranking_query!==state.ranking_query.trim()||key(state.record.query_snapshot)!==key(state.queries.filter(q=>q.query?.trim()).map(q=>({query:q.query.trim(),field:q.field})))||key(state.record.demand_snapshot)!==key(state.demand)));
}
export function acceptSmartScores(state,ids,response) {
 const record=state.record;if(!record||!Array.isArray(ids)||!ids.length||ids.length>30||new Set(ids).size!==ids.length||!response||response.ranking_query!==record.ranking_query||response.score_transform!=='tanh_half_logit_v1'||!Array.isArray(response.records)||response.records.length!==ids.length||!response.rerank||typeof response.rerank.status!=='string')throw Error('评分批次、数量或匹配需求不一致。');
 const threshold=response.thresholds;
 for(const [group,lower,upper,upperInclusive]of [['recommended',0,1,true],['supplementary',-.5,0,false],['below_threshold',-1,-.5,false]])if(!threshold?.[group]||threshold[group].lower!==lower||threshold[group].upper!==upper||threshold[group].lower_inclusive!==true||threshold[group].upper_inclusive!==upperInclusive)throw Error('评分分区与当前展示标准不一致。');
 const runtime=response.rerank;
 if(!['succeeded','failed','unavailable','not_applicable'].includes(runtime.status))throw Error('评分运行状态不受支持。');
 if(runtime.status==='succeeded'&&runtime.error!==null)throw Error('成功评分的运行错误状态不一致。');
 let metadata=null;
 if(runtime.status==='succeeded'){
  const m=runtime.metadata,expected={model:'BAAI/bge-reranker-v2-m3',revision:'953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e',device:'cuda:0',max_length:512,query_max_tokens:192,batch_size:3};
  if(!m||Object.entries(expected).some(([field,value])=>m[field]!==value)||!['float16','torch.float16'].includes(m.dtype)||typeof m.duration_ms!=='number'||!Number.isFinite(m.duration_ms)||m.duration_ms<0)throw Error('评分模型与运行元数据不一致。');
  metadata={...expected,dtype:m.dtype,duration_ms:m.duration_ms};
 }else if(runtime.metadata!==null)throw Error('未完成评分的运行数据不一致。');
 const safeRuntime={status:runtime.status,metadata,error:runtime.error&&typeof runtime.error.code==='string'&&typeof runtime.error.message==='string'?{code:runtime.error.code,message:runtime.error.message}:null};
 const seen=new Set(),updates=new Map();
 for(const row of response.records) {
  if(!ids.includes(row.publication_number)||seen.has(row.publication_number)||!record.records.some(r=>r.publication_number===row.publication_number))throw Error('评分返回未知或重复标识。');seen.add(row.publication_number);
  const raw=row.raw_score,score=row.score;
  if(raw===null&&score===null){if(row.display_group!=='unscored'||typeof row.unscored_reason!=='string'||!row.unscored_reason||row.rerank_rank!==null||['tokens_before','tokens_after','passage_used','input_ids'].some(field=>row[field]!==null)||row.truncated!==false)throw Error('未评分输入与分区不一致。');}
  else if(typeof raw!=='number'||!Number.isFinite(raw)||typeof score!=='number'||!Number.isFinite(score)||score < -1||score>1||Math.abs(score-Math.tanh(raw/2))>1e-9||row.display_group!==(score>=0?'recommended':score>=-.5?'supplementary':'below_threshold'))throw Error('评分分数或转换不一致。');
  else if(runtime.status!=='succeeded'||!Number.isInteger(row.tokens_before)||!Number.isInteger(row.tokens_after)||row.tokens_after<1||row.tokens_after>row.tokens_before||row.tokens_after>512||!Array.isArray(row.input_ids)||row.input_ids.length!==row.tokens_after||row.input_ids.some(id=>!Number.isInteger(id)||id<0)||typeof row.truncated!=='boolean'||row.truncated!==(row.tokens_before>row.tokens_after)||typeof row.passage_used!=='string'||!row.passage_used.trim()||!Number.isInteger(row.rerank_rank)||row.rerank_rank<1||row.unscored_reason!==null)throw Error('评分输入或 token 证据不完整。');
  updates.set(row.publication_number,Object.fromEntries(['raw_score','score','display_group','rerank_rank','unscored_reason','tokens_before','tokens_after','truncated','passage_used','input_ids'].map(field=>[field,copy(row[field]??null)])));
 }
 const merged=record.records.map(r=>updates.has(r.publication_number)?{...r,...updates.get(r.publication_number)}:{...r});
 merged.filter(r=>r.raw_score!==null).sort((a,b)=>b.raw_score-a.raw_score).forEach((row,index)=>{row.rerank_rank=index+1;});
 const safeThresholds=Object.fromEntries(['recommended','supplementary','below_threshold'].map(group=>[group,Object.fromEntries(['lower','upper','lower_inclusive','upper_inclusive'].map(field=>[field,threshold[group][field]]))]));
 const next={...record,records:merged,score_batches:[...record.score_batches,copy({publication_numbers:ids,rerank:safeRuntime,score_transform:response.score_transform,thresholds:safeThresholds})]};
 if(state.pending?.committed)return {...state,record:next,pending:{...state.pending,record:next}};
 return {...state,record:next};
}
export function failSmartScores(state,message) {
 if(!state.record)return {...state,errors:[...state.errors,String(message)]};
 const record={...state.record,errors:[...state.record.errors,`BGE：${message}`]};
 return {...state,record,pending:state.pending?.committed?{...state.pending,record}:state.pending};
}
export function smartGroups(state) {
 const records=state.record?.records||[];
 return Object.fromEntries(['recommended','supplementary','below_threshold','unscored'].map(group=>[group,records.filter(r=>r.display_group===group).sort((a,b)=>(b.raw_score??-Infinity)-(a.raw_score??-Infinity))]));
}
export function beginSmartFulltext(state,id) {
 const selected=state.record?.records.find(row=>row.publication_number===id);if(!selected)throw Error('专利不在当前记录中。');
 const {query,field,page,position}=selected.origins[0];
 return {...state,fulltext_pending:{query,field,page,position,publication_number:id}};
}
export function smartFulltextPayload(state){if(!state.fulltext_pending)throw Error('没有待执行的全文请求。');return copy(state.fulltext_pending);}
export function acceptSmartFulltext(state,response) {
 const pending=state.fulltext_pending;if(!pending)return state;
 const selected=state.record.records.find(r=>r.publication_number===pending.publication_number);
 let ps={...createPatentState(state.record.demand_snapshot),record:{query_snapshot:{query:pending.query,field:pending.field},records:[selected],fulltexts_loaded:state.record.fulltexts_loaded}};
 ps=beginPatentFulltext(ps,pending.publication_number);ps=acceptPatentFulltext(ps,ps.fulltext_request_id,response);
 if(ps.fulltext_errors[pending.publication_number])return failSmartFulltext(state,ps.fulltext_errors[pending.publication_number]);
 const errors={...state.fulltext_errors};delete errors[pending.publication_number];
 return {...state,fulltext_pending:null,fulltext_errors:errors,record:{...state.record,fulltexts_loaded:ps.record.fulltexts_loaded,records:state.record.records.map(r=>r.publication_number===pending.publication_number?{...r,fulltext_status:response.status}:r)}};
}
export function failSmartFulltext(state,message) {
 if(!state.fulltext_pending)return state;
 return {...state,fulltext_pending:null,fulltext_errors:{...state.fulltext_errors,[state.fulltext_pending.publication_number]:String(message)}};
}
export function buildSmartExport(state,nowISO) {
 const record=state.record;if(!record)throw Error('尚未取得可下载的多路专利记录。');
 const routes=record.routes.map(route=>({query:route.query,field:route.field,error:route.error,errors:route.errors,
  received_pages:route.search_state?.record?.received_pages||[],count_metadata:route.search_state?.record?Object.fromEntries(['reported_total_initial','reported_total_latest','reported_pages_initial','reported_pages_latest','count_changed','upstream_count','invalid_count','duplicate_count','has_next'].map(field=>[field,route.search_state.record[field]])):null}));
 return copy({schema_version:'cnipa-patent-matching/1.1',exported_at:nowISO,provider:PATENT_PROVIDER,source_url:PATENT_SOURCE,
  need_snapshot:record.need_snapshot,ranking_query:record.ranking_query,query_snapshot:record.query_snapshot,demand_snapshot:record.demand_snapshot,plan_snapshot:record.plan_snapshot,routes,records:record.records,score_batches:record.score_batches,fulltexts_loaded:record.fulltexts_loaded,evidence_cards:evidenceCardsForExport(record),errors:[...record.errors,...state.errors],fulltext_errors:state.fulltext_errors,partial_reasons:record.partial_reasons,
  coverage_note:'各路报告命中可能重叠，不能相加为唯一专利总量；已收到候选不代表全部相关专利。',resource_limits:{page_limit:500,raw_position_limit:5000,...smartLimits(record)}});
}
