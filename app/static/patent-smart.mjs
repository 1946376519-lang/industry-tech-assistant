import {createSmartState,editSmartInput,syncSmartDemand,applySmartPlan,useSmartPlanTopic,beginSmartRound,nextSmartRoute,acceptSmartPage,failSmartRoute,finishSmartRound,
 acceptSmartScores,failSmartScores,smartGroups,smartLimits,isSmartStale,beginSmartFulltext,smartFulltextPayload,acceptSmartFulltext,failSmartFulltext,buildSmartExport} from './patent-smart-state.mjs';
import {PATENT_SOURCE} from './patent-state.mjs';
import {beginEvidence,evidencePayload,acceptEvidence,failEvidence,setEvidenceNotes,adoptEvidence,keepEvidence,buildEvidenceExport} from './patent-evidence-state.mjs';
import {createEvidencePanel} from './patent-evidence.mjs';
import {createComparisonState,loadComparisonConditions,editComparison,confirmComparison,beginComparison,comparisonPayload,acceptComparison,failComparison,setComparisonNotes,adoptComparison,keepComparison,buildComparisonExport} from './patent-comparison-state.mjs';
import {createComparisonPanel} from './patent-comparison.mjs';
import {createMultiPatentState,selectMultiPatents,chooseMultiBasis,confirmMultiBasis,buildMultiPatentMatrix,buildMultiMatrixExport} from './multi-patent-state.mjs';
import {createMultiPatentPanel} from './multi-patent.mjs';
import {createRoutesState,confirmRoutes,beginRoutes,routesPayload,acceptRoutes,failRoutes,adoptRoutes,keepRoutes,setRoutesNotes,buildRoutesExport} from './candidate-routes-state.mjs';
import {createCandidateRoutesPanel} from './candidate-routes.mjs';
import {buildIndustryBrief,buildBriefExport,renderBriefHTML} from './industry-brief.mjs';
import {createIndustryBriefPanel} from './industry-brief-panel.mjs';
import {createResultDisclosures} from './result-disclosure.mjs';
import {validateStateFields,validatePatentRecord,projectObject,projectArray,projectText} from './project-validation.mjs';
import {patentTechnicalSource,appendTechnicalSourceButton} from './project-sources.mjs';
import {verifyRoutesResult} from './candidate-routes-state.mjs';
import {validateCachedPatentArtifacts} from './project-cache-validation.mjs';
import {diagnoseRankingLanguages} from './ranking-language.mjs';
const $=id=>document.getElementById(id);
const node=(tag,text,className)=>{const el=document.createElement(tag);if(text!==undefined)el.textContent=text;if(className)el.className=className;return el;};
const fieldName=field=>field==='abstract'?'摘要':'名称';
const statusName=status=>({available:'中文全文可用',partial:'中文全文部分可用',unavailable:'中文全文不可用'}[status]||'中文全文尚未读取');
export function initPatentSmart({getDraft,isBusy,setBusy}) {
 const disclosures=createResultDisclosures();
 // Show the actual matches before the longer tools that consume those matches.
 const results=$('patent-smart-results');
 for(const id of ['multi-patent-panel','candidate-routes-panel','industry-brief-panel']){
  const panel=$(id);if(panel?.parentElement===results)results.append(panel);
 }
 const candidateEntry=node('div',undefined,'review-note');candidateEntry.hidden=true;
 candidateEntry.id='patent-smart-candidate-entry';$('patent-smart-summary').after(candidateEntry);
 const languageNote=node('p',undefined,'review-note');languageNote.hidden=true;
 languageNote.id='patent-smart-language-note';candidateEntry.after(languageNote);
 let state=createSmartState(getDraft()),locked=false,action=null,controller=null,stopped=false,evidenceRunID=0,comparisonRunID=0,comparisonSession=0;
 let multiState=createMultiPatentState(),multiRunID=0,activeMultiRequest=null;
 let routeState=createRoutesState(),routesRunID=0,activeRoutesRequest=null;
 let brief=null,briefError=null;
 const evidenceConfirmed=new Set();
 const comparisonReload=new Set();
 const shown={recommended:10,supplementary:10,unscored:10,below_threshold:10};
 function message(text,kind=''){$('patent-smart-status').textContent=text;$('patent-smart-status').className=`status ${kind}`;}
 function setLocked(value) {
  locked=value;$('patent-smart-fields').disabled=value;
  $('patent-smart-stop').hidden=!['search','ranking'].includes(action);$('patent-smart-stop').disabled=!action||stopped;
  const record=state.record,limits=record?smartLimits(record):{pages:0,raw:0};
  $('patent-smart-more').disabled=value||!record||limits.pages>=500||limits.raw>=5000||!record.routes.some(r=>!r.search_state?.record||r.search_state.record.has_next);
  $('patent-smart-rerank').disabled=value||!record?.records.some(r=>r.score===null&&r.abstract);
  $('patent-smart-download').disabled=!record;
  for(const button of $('patent-smart-results').querySelectorAll('button[data-fulltext]'))button.disabled=value;
  for(const button of $('patent-smart-results').querySelectorAll('[data-technical-source]'))button.disabled=value;
  for(const button of $('patent-smart-results').querySelectorAll('button[data-evidence-action]'))button.disabled=value||button.dataset.evidenceBlocked==='true';
  for(const textarea of $('patent-smart-results').querySelectorAll('.patent-evidence-notes'))textarea.disabled=value;
  for(const control of $('patent-smart-results').querySelectorAll('[data-comparison-control]'))control.disabled=value||control.dataset.comparisonBlocked==='true';
  for(const control of $('patent-smart-results').querySelectorAll('[data-multi-control]'))control.disabled=value||control.dataset.multiBlocked==='true';
  for(const control of $('patent-smart-results').querySelectorAll('[data-routes-control]'))control.disabled=value||control.dataset.routesBlocked==='true';
  for(const control of $('patent-smart-results').querySelectorAll('[data-brief-control]'))control.disabled=value||control.dataset.briefBlocked==='true';
 }
 function renderPlan(){
  const plan=state.plan;$('patent-smart-plan-details').hidden=!plan;if(!plan)return;
  $('patent-smart-plan-concepts').textContent=`技术概念：${plan.technical_concepts.join('、')||'未提供'}`;
  $('patent-smart-plan-contexts').textContent=`应用场景：${plan.application_contexts.join('、')||'未提供'}`;
  $('patent-smart-plan-expansions').textContent=`扩展建议（须人工核对）：${plan.expansion_terms.join('、')||'未提供'}`;
  $('patent-smart-plan-ranking').textContent=`AI建议匹配主题（未自动应用，请核对后主动采用或手动修改）：${plan.ranking_query}`;
  $('patent-smart-plan-explanation').textContent=plan.explanation_zh;
  $('patent-smart-plan-metadata').textContent=`模型：${plan.model} · ${plan.generated_at}`;
 }
 function renderIdentity(){$('patent-smart-stale').hidden=!isSmartStale(state);renderPlan();renderMulti();}
 function inputsFromState(){
  $('patent-smart-need').value=state.need;$('patent-smart-ranking').value=state.ranking_query;
  for(let i=0;i<4;i++){$(`patent-smart-query-${i+1}`).value=state.queries[i]?.query||'';$(`patent-smart-field-${i+1}`).value=state.queries[i]?.field||'title';}
 }
 function updateDemand(draft){const changed=JSON.stringify(state.demand)!==JSON.stringify(draft);state=syncSmartDemand(state,draft);$('patent-smart-need').value=state.need;$('patent-smart-ranking').value=state.ranking_query;if(changed&&state.record?.condition_comparisons){state={...state,record:{...state.record,condition_comparisons:Object.fromEntries(Object.entries(state.record.condition_comparisons).map(([id,item])=>[id,{...item,confirmed:false}]))}};render();}else renderIdentity();}
 function comparisonState(id){return state.record?.condition_comparisons?.[id]||createComparisonState();}
 function storeComparison(id,value){if(state.record)state={...state,record:{...state.record,condition_comparisons:{...state.record.condition_comparisons,[id]:value}}};}
 function comparisonContext(id){const record=state.record;return {demand:getDraft(),record_identity:JSON.stringify({session:comparisonSession,need:record?.need_snapshot,ranking:record?.ranking_query,queries:record?.query_snapshot,demand:record?.demand_snapshot}),parent_run:record?.evidence_cards?.[id]?.run,parent_pending:Boolean(record?.evidence_cards?.[id]?.pending_run),fulltext:record?.fulltexts_loaded?.[id]};}
 function multiContext(){const groups=state.record?smartGroups(state):{recommended:[],supplementary:[],unscored:[],below_threshold:[]};return {smart_state:state,record_identity:comparisonContext('').record_identity,comparison_contexts:Object.fromEntries((state.record?.records||[]).map(row=>[row.publication_number,comparisonContext(row.publication_number)])),visible_ids:[...groups.recommended,...groups.supplementary,...groups.unscored,...groups.below_threshold].map(row=>row.publication_number)};}
 function changeMulti(transform){if(locked||isBusy())return;try{multiState=transform(multiState,multiContext());}catch(error){multiState={...multiState,error:error.message};}renderMulti();}
 function renderMulti(){
  const host=$('multi-patent-panel');if(!host)return;
  const open=new Map(Array.from(host.querySelectorAll('details[data-multi-key]')).map(el=>[el.dataset.multiKey,el.open]));
  const focused=host.contains(document.activeElement)?document.activeElement.dataset.multiKey:null;
  host.replaceChildren(createMultiPatentPanel({state:multiState,context:multiContext(),locked,
   onSelect:ids=>changeMulti((item,context)=>selectMultiPatents(item,ids,context)),
   onBasis:id=>changeMulti((item,context)=>chooseMultiBasis(item,id,context)),
   onConfirm:checked=>changeMulti((item,context)=>confirmMultiBasis(item,context,checked)),onBuild:assembleMulti,
   onDownload:()=>{try{const now=new Date();downloadJSON(buildMultiMatrixExport(multiState,multiContext(),now.toISOString()),`multi-patent-evidence-${now.toISOString().replace(/[:.]/g,'-')}.json`);}catch(error){multiState={...multiState,error:error.message};renderMulti();}}}));
  for(const el of host.querySelectorAll('details[data-multi-key]'))if(open.has(el.dataset.multiKey))el.open=open.get(el.dataset.multiKey);
  if(focused)Array.from(host.querySelectorAll('[data-multi-control]')).find(el=>el.dataset.multiKey===focused)?.focus({preventScroll:true});
  renderRoutes();
 }
 function routesContext(){return {multi_state:multiState,multi_context:multiContext()};}
 function changeRoutes(transform){if(locked||isBusy())return;try{routeState=transform(routeState,routesContext());}catch(error){routeState={...routeState,error:error.message};}renderRoutes();}
 function renderRoutes(){
  const host=$('candidate-routes-panel');if(!host)return;
  const open=new Map(Array.from(host.querySelectorAll('details[data-routes-key]')).map(el=>[el.dataset.routesKey,el.open]));
  const focused=host.contains(document.activeElement)?document.activeElement.dataset.routesKey:null;
  host.replaceChildren(createCandidateRoutesPanel({state:routeState,context:routesContext(),locked,
   onConfirm:checked=>changeRoutes((s,ctx)=>confirmRoutes(s,ctx,checked)),onGenerate:generateRoutes,
   onAdopt:()=>changeRoutes(adoptRoutes),onKeep:()=>changeRoutes(keepRoutes),
   onNotes:notes=>{try{routeState=setRoutesNotes(routeState,notes);renderBrief();}catch(error){message(error.message,'error');}},
   onDownload:()=>{try{const now=new Date();downloadJSON(buildRoutesExport(routeState,routesContext(),now.toISOString()),`candidate-routes-${now.toISOString().replace(/[:.]/g,'-')}.json`);}catch(error){routeState={...routeState,error:error.message};renderRoutes();}}}));
  for(const el of host.querySelectorAll('details[data-routes-key]'))if(open.has(el.dataset.routesKey))el.open=open.get(el.dataset.routesKey);
  if(focused)Array.from(host.querySelectorAll('[data-routes-control]')).find(el=>el.dataset.routesKey===focused)?.focus({preventScroll:true});
  renderBrief();
 }
 function changeBrief(callback){if(locked||isBusy())return;try{callback();briefError=null;}catch(error){briefError=error.message;}renderBrief();}
 function renderBrief(){
  const host=$('industry-brief-panel');if(!host)return;
  const exportBrief=()=>buildBriefExport(brief,routeState,routesContext(),new Date().toISOString());
  const filename=ext=>`industry-brief-${new Date().toISOString().replace(/[:.]/g,'-')}.${ext}`;
  host.replaceChildren(createIndustryBriefPanel({brief,routeState,context:routesContext(),locked,error:briefError,
   onBuild:()=>changeBrief(()=>{brief=buildIndustryBrief(routeState,routesContext(),new Date().toISOString());}),
   onDownloadHTML:()=>changeBrief(()=>downloadText(renderBriefHTML(exportBrief()),filename('html'),'text/html;charset=utf-8')),
   onDownloadJSON:()=>changeBrief(()=>downloadJSON(exportBrief(),filename('json'))),
   onPrint:()=>{
    if(locked||isBusy())return;
    try{exportBrief();const frame=$('industry-brief-preview');if(!frame?.contentWindow||frame.contentDocument?.readyState!=='complete')throw Error('简报预览仍在加载，请稍后再打印。');frame.contentWindow.focus();frame.contentWindow.print();}
    catch(error){briefError=error.message;renderBrief();}
   }}));
  document.dispatchEvent(new CustomEvent('patent-brief-updated'));
 }
 async function generateRoutes(){
  if(locked||isBusy())return;
  const initial=routeState,requestID=`routes-${++routesRunID}`;activeRoutesRequest=requestID;start('routes');renderRoutes();
  message('正在核对冻结证据；通过后将调用一次DeepSeek生成候选路线……');
  try{
   const pending=await beginRoutes(initial,routesContext,requestID);
   if(routeState!==initial||activeRoutesRequest!==requestID)throw Error('准备期间输入已变化，请重新核对。');
   routeState=pending;renderRoutes();const response=await request('/api/patents/routes',routesPayload(pending),110000);
   if(routeState!==pending||activeRoutesRequest!==requestID)throw Error('本次请求已被替换，响应未采用。');
   const accepted=await acceptRoutes(pending,routesContext,requestID,response);
   if(routeState!==pending||activeRoutesRequest!==requestID)throw Error('核对期间路线状态已变化。');
   routeState=accepted;message('路线草稿已生成，请回看依据并选择采用或保留现有稿。','success');
  }catch(error){if(activeRoutesRequest===requestID){routeState=routeState.pending?.request_id===requestID?failRoutes(routeState,requestID,error.message):{...routeState,error:error.message};message(`路线未完成：${error.message}。原有稿件保留。`,'error');}}
  finally{if(activeRoutesRequest===requestID){activeRoutesRequest=null;end();renderRoutes();}}
 }
 async function assembleMulti(){
  if(locked||isBusy())return;
  const initial=multiState,requestID=`multi-${++multiRunID}`;activeMultiRequest=requestID;start('multi');renderMulti();
  try{const next=await buildMultiPatentMatrix(initial,()=>({state:multiState,context:multiContext(),request_id:activeMultiRequest}),requestID,new Date().toISOString());
   if(multiState!==initial||activeMultiRequest!==requestID)throw Error('本次整理期间输入已变化，请重新整理。');multiState=next;
  }catch(error){multiState={...multiState,error:error.message};}
  finally{activeMultiRequest=null;end();renderMulti();}
 }
 function changeComparison(id,transform){if(locked||isBusy())return;try{storeComparison(id,transform(comparisonState(id)));render();}catch(error){message(error.message,'error');}}
 async function request(url,payload,timeout) {
  if(stopped)throw Error('用户停止');
  controller=new AbortController();const active=controller;
  const timer=setTimeout(()=>active.abort(),timeout);
  try {
   const response=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload),signal:active.signal});
   let body;try{body=await response.json();}catch{throw Error('本地服务返回了无法读取的数据。');}
   if(!response.ok)throw Object.assign(Error(body.error?.message||'请求失败，请稍后主动重试。'),{code:body.error?.code});return body;
  }catch(error){if(stopped)throw Error('用户停止');if(active.signal.aborted)throw Error('请求超时，请稍后主动重试');throw error;}
  finally{clearTimeout(timer);if(controller===active)controller=null;}
 }
 function start(kind){action=kind;stopped=false;setBusy(true);setLocked(true);}
 function end(){controller=null;action=null;stopped=false;setBusy(false);setLocked(false);}
 function section(label,parts){
  const details=node('details',undefined,'patent-text-section');details.append(node('summary',`${label}（${parts.length} 段）`));
  if(!parts.length)details.append(node('p',`本次未取得${label}。`,'patent-warning'));
  for(const part of parts){const p=node('div',undefined,'patent-paragraph');p.dataset.sectionId=part.id;p.append(node('p',`段落编号：${part.number??'未提供'} · 原始标识：${part.id}`,'patent-paragraph-meta'),node('p',part.text,'patent-text'));details.append(p);}return details;
 }
 function card(row) {
  const article=node('article',undefined,'patent-smart-card patent-card');article.dataset.publication=row.publication_number;
  const scoreLabel=row.score===null?`未评分：${['missing','missing_abstract'].includes(row.unscored_reason)?'缺少可用摘要':'评分尚未完成'}`:`展示分 ${row.score.toFixed(4)}`;
  const heading=node('div',undefined,'patent-card-heading');heading.append(node('h4',row.title,'patent-title'),node('span',scoreLabel,'patent-text-status'));article.append(heading);
  article.append(node('p',`申请人：${row.applicants.join('、')||'未提供'}`,'patent-meta'));
  const origins=node('details');origins.append(node('summary',`查看匹配来源（${row.origins.length} 处）`));
  for(const origin of row.origins)origins.append(node('p',`${fieldName(origin.field)}：${origin.query} · 第 ${origin.page} 页 · 原始位置 ${origin.position+1} · 来源原序 ${origin.source_rank} · ${origin.retrieved_at}`,'patent-meta'));
  origins.append(node('p',`IPC：${row.ipc.join('、')||'未提供'} · 公开日：${row.publication_date||'未提供'}`,'patent-meta'));
  const link=node('a','打开官方检索入口');link.href=PATENT_SOURCE;link.target='_blank';link.rel='noopener noreferrer';origins.append(link);article.append(origins);
  const abstract=node('details');abstract.append(node('summary','查看摘要'),node('p',row.abstract||'未取得可用摘要。','patent-text'));article.append(abstract);
  const scoreInfo=node('details');scoreInfo.append(node('summary','查看评分依据'),node('p',`实际匹配需求：${state.record.ranking_query}\n原始分：${row.raw_score??'未评分'}\n展示转换：tanh(raw_score / 2)\n评分状态：${row.unscored_reason||'已评分'}\n截断：${row.truncated?'是':'否'}`,'patent-text'));if(row.passage_used)scoreInfo.append(node('p',row.passage_used,'patent-text'));article.append(scoreInfo);
  const actions=node('div',undefined,'patent-card-actions');const load=node('button','读取中文全文','secondary');load.type='button';load.dataset.fulltext=row.publication_number;load.addEventListener('click',()=>loadFulltext(row.publication_number));actions.append(load,node('span',statusName(row.fulltext_status),'help'));article.append(actions);
  if(state.fulltext_errors[row.publication_number])article.append(node('p',`读取失败：${state.fulltext_errors[row.publication_number]}。此前取得的正文仍保留。`,'status error'));
  const fulltext=state.record.fulltexts_loaded[row.publication_number];if(fulltext){const text=node('div',undefined,'patent-fulltext');text.append(node('p',`${statusName(fulltext.status)} · ${fulltext.retrieved_at}`,'patent-meta'));for(const warning of fulltext.warnings)text.append(node('p',warning,'patent-warning'));if(fulltext.missing_sections.length)text.append(node('p',`未取得：${fulltext.missing_sections.map(s=>({claims:'权利要求',description:'说明书'}[s]||s)).join('、')}`,'patent-warning'));text.append(section('权利要求',fulltext.claims),section('说明书',fulltext.description));article.append(text);}
  if(fulltext)appendTechnicalSourceButton(article,()=>patentTechnicalSource(row,fulltext),()=>locked||isBusy());
  const id=row.publication_number,entry=state.record.evidence_cards?.[id];
  article.append(createEvidencePanel({id,fulltext,entry,error:state.evidence_errors?.[id],confirmed:evidenceConfirmed.has(id),locked,
   onGenerate:()=>generateEvidence(id),onConfirm:()=>{if(locked||isBusy())return;evidenceConfirmed.add(id);render();},onCancelConfirm:()=>{evidenceConfirmed.delete(id);render();},
   onNotes:notes=>{try{state=setEvidenceNotes(state,id,notes);renderMulti();}catch(error){message(error.message,'error');}},
   onAdopt:()=>{if(locked||isBusy())return;state=adoptEvidence(state,id);render();message('已采用新证据卡。旧版保存在历史记录，人工备注保留，请重新核对。','success');},
   onKeep:()=>{if(locked||isBusy())return;state=keepEvidence(state,id);render();message('已保留现有证据卡和人工备注。');},
   onDownload:()=>{try{const now=new Date();downloadJSON(buildEvidenceExport(state,id,now.toISOString()),`patent-evidence-${id}-${now.toISOString().replace(/[:.]/g,'-')}.json`);}catch(error){message(error.message,'error');}}}));
  article.append(createComparisonPanel({id,state:comparisonState(id),context:comparisonContext(id),locked,reloadConfirmed:comparisonReload.has(id),
   onLoad:()=>changeComparison(id,item=>{const next=loadComparisonConditions(item,comparisonContext(id),true);comparisonReload.delete(id);return next;}),
   onConfirmReload:()=>{if(locked||isBusy())return;comparisonReload.add(id);render();},onCancelReload:()=>{comparisonReload.delete(id);render();},
   onEdit:edit=>changeComparison(id,item=>editComparison(item,edit)),onConfirm:checked=>changeComparison(id,item=>confirmComparison(item,comparisonContext(id),checked)),onGenerate:()=>generateComparison(id),
   onNotes:notes=>{try{storeComparison(id,setComparisonNotes(comparisonState(id),notes));renderMulti();}catch(error){message(error.message,'error');}},
   onAdopt:()=>changeComparison(id,adoptComparison),onKeep:()=>changeComparison(id,keepComparison),
   onDownload:()=>{try{const now=new Date();downloadJSON(buildComparisonExport(comparisonState(id),comparisonContext(id),now.toISOString()),`patent-comparison-${id}-${now.toISOString().replace(/[:.]/g,'-')}.json`);}catch(error){message(error.message,'error');}}}));return disclosures.wrap(article,{key:row.publication_number,identity:`公开号：${row.publication_number}`});
 }
 function render() {
  disclosures.remember($('patent-smart-results'));
  for(const [id,item]of Object.entries(state.record?.condition_comparisons||{}))if(item.confirmed){let current=false;try{current=confirmComparison(item,comparisonContext(id)).confirmation.fingerprint===item.confirmation?.fingerprint;}catch{}if(!current)storeComparison(id,{...item,confirmed:false,confirmation:null});}
  const openPanels=new Set(Array.from($('patent-smart-results').querySelectorAll('.patent-comparison-panel[open]')).map(el=>el.dataset.publication));
  const focused=document.activeElement,focusPanel=focused?.closest('.patent-comparison-panel'),focus=focusPanel?{id:focusPanel.dataset.publication,key:focused.dataset.comparisonKey,start:focused.selectionStart,end:focused.selectionEnd}:null;
  renderIdentity();const record=state.record;$('patent-smart-results').hidden=!record;if(!record){setLocked(locked);return;}
  const groups=smartGroups(state),limits=smartLimits(record);
  const languages=diagnoseRankingLanguages(record.ranking_query,record.records);
  languageNote.hidden=!languages.message;languageNote.textContent=languages.message;
  $('patent-smart-summary').textContent=`已接收去重候选 ${record.records.length} 条：推荐 ${groups.recommended.length} 条、补充 ${groups.supplementary.length} 条、未评分 ${groups.unscored.length} 条；低于展示阈值 ${groups.below_threshold.length} 条另列低分折叠区并保留下载。分页响应 ${limits.pages} 次、累计上游 ${limits.raw} 条。`;
  candidateEntry.hidden=Boolean(groups.recommended.length)||!record.records.length;candidateEntry.replaceChildren();
  if(!candidateEntry.hidden){
   const [targetId,label]=groups.supplementary.length?['patent-smart-supplementary','补充候选']:groups.below_threshold.length?['patent-smart-below','低分候选']:['patent-smart-unscored','未评分候选'];
   const view=node('button','查看已有候选与分数','secondary');view.type='button';
   view.addEventListener('click',()=>{const target=$(targetId);if(target.tagName==='DETAILS')target.open=true;target.scrollIntoView({block:'start'});target.querySelector('summary')?.focus({preventScroll:true});});
   candidateEntry.append(node('p',`当前推荐区暂无条目，已有 ${record.records.length} 条候选。可先查看${label}；低分或未评分不代表没有相关专利。`),view);
  }
  const coverage=[node('p','各路报告命中可能重叠，不相加为唯一专利总量；仅审阅已主动获取的页面，不能证明覆盖全部相关专利。')];
  for(const route of record.routes){const received=route.search_state?.record;const zero=received?.reported_total_latest===0&&received.upstream_count===0;coverage.push(node('p',`${fieldName(route.field)}：${route.query} · ${zero?'已完成查询，来源报告 0 条，未取得专利记录':`已取得 ${received?.received_pages.length||0} 页、${received?.records.length||0} 条；来源首次／最新报告 ${received?.reported_total_initial??'未知'}／${received?.reported_total_latest??'未知'} 条`}${received?.count_changed?'（数量已变化）':''}${route.error?` · 获取失败：${route.error}`:''}`));}
  for(const reason of record.partial_reasons)coverage.push(node('p',reason));
  for(const error of record.errors)coverage.push(node('p',error));$('patent-smart-coverage').replaceChildren(...coverage);
  $('patent-smart-snapshot').textContent=JSON.stringify({need:record.need_snapshot,ranking_query:record.ranking_query,queries:record.query_snapshot,demand:record.demand_snapshot,plan:record.plan_snapshot},null,2);
  $('patent-smart-models').textContent=JSON.stringify(record.score_batches,null,2);
  for(const [group,id,button]of [['recommended','patent-smart-list','patent-smart-expand'],['supplementary','patent-smart-supplementary-list','patent-smart-supplementary-more'],['unscored','patent-smart-unscored-list','patent-smart-unscored-more'],['below_threshold','patent-smart-below-list','patent-smart-below-more']]){
   if(!$(id)||!$(button))continue;
   $(id).replaceChildren(...groups[group].slice(0,shown[group]).map(card));$(button).hidden=groups[group].length<=shown[group];
  }
  if(!groups.recommended.length)$('patent-smart-list').append(node('p','本批已接收候选中暂无推荐区专利。可查看补充、未评分记录，或审核查询后继续检索。','empty-result'));
  $('patent-smart-supplementary-count').textContent=`补充候选（${groups.supplementary.length}）`;$('patent-smart-unscored').hidden=!groups.unscored.length;
  if($('patent-smart-below')){$('patent-smart-below').hidden=!groups.below_threshold.length;$('patent-smart-below-count').textContent=`低分候选（${groups.below_threshold.length}）`;}
  for(const panel of $('patent-smart-results').querySelectorAll('.patent-comparison-panel')){panel.open=openPanels.has(panel.dataset.publication);if(focus?.id===panel.dataset.publication){const target=Array.from(panel.querySelectorAll('[data-comparison-key]')).find(el=>el.dataset.comparisonKey===focus.key);if(target&&!target.disabled){target.focus({preventScroll:true});if(typeof focus.start==='number'&&target.tagName==='TEXTAREA')target.setSelectionRange(focus.start,focus.end);}}}renderMulti();setLocked(locked);
 }
 async function rankUnscored() {
  const ids=(state.record?.records||[]).filter(r=>r.score===null&&r.abstract).map(r=>r.publication_number);
  for(let i=0;i<ids.length&&!stopped;i+=30){const batch=ids.slice(i,i+30);const records=batch.map(id=>{const row=state.record.records.find(r=>r.publication_number===id);return {publication_number:id,title:row.title,abstract:row.abstract};});message(`正在用本地 BGE 比较 ${i+1}–${Math.min(i+30,ids.length)} 条候选……`);
   try{const response=await request('/api/patents/rerank',{ranking_query:state.record.ranking_query,records},55000);if(stopped)break;state=acceptSmartScores(state,batch,response);render();}
   catch(error){state=failSmartScores(state,error.message);render();if(stopped)break;}
  }
 }
 async function search(continuation=false) {
  if(locked||isBusy())return;updateDemand(getDraft());
  try{state=beginSmartRound(state,continuation);}catch(error){message(error.message,'error');return;}
  if(!continuation)for(const group of Object.keys(shown))shown[group]=10;
  if(!continuation){evidenceConfirmed.clear();comparisonReload.clear();comparisonSession++;}
  start('search');
  try {
   while(!stopped){const route=nextSmartRoute(state);if(!route)break;message(`正在获取${fieldName(route.field)}“${route.query}”第 ${route.page} 页……`);
    try{const response=await request('/api/patents/search',{query:route.query,field:route.field,page:route.page},65000);if(stopped)break;const newSearch=!state.pending.committed;state=acceptSmartPage(state,response);if(newSearch){disclosures.reset();if($('patent-smart-below'))$('patent-smart-below').open=false;}render();}
    catch(error){if(stopped)break;state=failSmartRoute(state,error.message);render();}
   }
   const committed=state.pending?.committed;state=finishSmartRound(state,stopped?'用户停止多路检索，已接收候选和此前评分保留。':null);render();
   if(!stopped&&committed)await rankUnscored();
   if(stopped){if(committed)state=failSmartScores(state,'用户停止多路检索，未完成的评分保留为未评分。');message('已停止，保留此前接收的候选和评分。');}
   else message(committed?'本轮多路检索与排序处理完成；请核对各路覆盖范围和评分状态。':'本轮未取得有效来源响应；此前记录与快照已保留。',committed?'success':'error');render();
  }finally{end();}
 }
 async function generatePlan(){
  if(locked||isBusy())return;updateDemand(getDraft());const text=state.need.trim();if(!text||Array.from(text).length>2000){message('请填写 1–2,000 字符技术需求，内容不会自动截断。','error');return;}
  start('plan');message('正在调用一次 DeepSeek 生成方案，请稍候……');
  try{
   state=applySmartPlan(state,await request('/api/patents/plan',{text},65000));inputsFromState();
   const notice=state.ranking_query.trim()?'方案已生成，当前匹配主题已保留。':'方案已生成；匹配主题尚未填写，请先填写“专利匹配需求”。';
   message(`${notice}请审核并修改查询，再主动点击“多路检索并排序”。`,'success');renderIdentity();
  }
  catch(error){message(`生成失败：${error.message}。原有输入与记录保留，可手动填写。`,'error');}finally{end();}
 }
 async function loadFulltext(id){
  if(locked||isBusy())return;try{state=beginSmartFulltext(state,id);}catch(error){message(error.message,'error');return;}const payload=smartFulltextPayload(state);start('fulltext');message(`正在读取 ${id} 的中文全文……`);
  try{state=acceptSmartFulltext(state,await request('/api/patents/fulltext',payload,65000));message(state.fulltext_errors[id]?`读取失败：${state.fulltext_errors[id]}`:`${id}：正文读取完成，请查看缺失部分与原始段落。`,state.fulltext_errors[id]?'error':'success');}
  catch(error){state=failSmartFulltext(state,error.message);message(`读取失败：${error.message}，候选与此前取得的正文已保留。`,'error');}finally{render();end();}
 }
 async function generateEvidence(id){
  if(locked||isBusy())return;
  const requestID=++evidenceRunID;evidenceConfirmed.delete(id);start('evidence');message(`正在核对 ${id} 的官方来源与正文；通过后才调用一次DeepSeek……`);
  try{state=await beginEvidence(state,id,requestID);const payload=evidencePayload(state);render();const response=await request('/api/patents/evidence',payload,120000);state=await acceptEvidence(state,requestID,response);message(state.record?.evidence_cards?.[id]?.pending_run?'新证据卡草稿已生成，请比较后选择采用或保留现有版本。':'证据卡已生成。引用文字与位置已核对，内容及适用性待人工核对。','success');}
  catch(error){const detail=sourceFailureMessage(error);state=failEvidence(state,requestID,detail);if(!state.evidence_errors?.[id])state={...state,evidence_errors:{...state.evidence_errors,[id]:detail}};message(`证据卡生成失败：${detail} 已有证据卡和人工备注保留。`,'error');}
  finally{render();end();}
 }
 function sourceFailureMessage(error){
  const beforeModel=['cnipa_identity_mismatch','evidence_source_changed','evidence_source_invalid','evidence_source_unavailable','evidence_input_limit','cnipa_timeout','cnipa_unavailable','cnipa_invalid_response'];
  return beforeModel.includes(error.code)?`${error.message.replace(/[。]+$/,'')}。本次未调用DeepSeek。请先重新读取中文全文；若仍提示位置无法核对，请重新检索后选择该专利。`:error.message;
 }
 async function generateComparison(id){
  if(locked||isBusy())return;
  const requestID=++comparisonRunID,initial=comparisonState(id),context=comparisonContext(id),identity=JSON.stringify(context);start('comparison');message(`正在核对 ${id} 来源并调用一次 DeepSeek 逐条对照……`);
  try{
   const pending=await beginComparison(initial,context,requestID);
   if(comparisonState(id)!==initial||JSON.stringify(comparisonContext(id))!==identity)throw Error('条件或来源已变化，请重新确认。');
   storeComparison(id,pending);render();const response=await request('/api/patents/comparison',comparisonPayload(pending),120000);
   if(comparisonState(id)!==pending||JSON.stringify(comparisonContext(id))!==identity)throw Error('条件或来源已变化，本次结果未采用。');
   const accepted=await acceptComparison(pending,context,requestID,response);
   if(comparisonState(id)!==pending||JSON.stringify(comparisonContext(id))!==identity)throw Error('核对期间条件或来源已变化，本次结果未采用。');
   storeComparison(id,accepted);message(accepted.entry?.pending_revision?'新对照稿已生成，请比较后决定采用或保留。':'条件对照已生成，请核对原文依据与适用范围。','success');
  }catch(error){storeComparison(id,failComparison(comparisonState(id),requestID,error.message));message(`条件对照未完成：${error.message}。此前结果和人工备注保留。`,'error');}
  finally{render();end();}
 }
 function downloadText(text,filename,type){const url=URL.createObjectURL(new Blob([text],{type}));const link=node('a');link.href=url;link.download=filename;document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}
 function downloadJSON(data,filename){downloadText(JSON.stringify(data,null,2),filename,'application/json;charset=utf-8');}
 for(const [id,field]of [['patent-smart-need','need'],['patent-smart-ranking','ranking_query']])$(id).addEventListener('input',()=>{state=editSmartInput(state,field,$(id).value);renderIdentity();});
 for(let i=1;i<=4;i++)for(const id of [`patent-smart-query-${i}`,`patent-smart-field-${i}`])$(id).addEventListener(id.includes('field')?'change':'input',()=>{state=editSmartInput(state,'queries',Array.from({length:4},(_,j)=>({query:$(`patent-smart-query-${j+1}`).value,field:$(`patent-smart-field-${j+1}`).value})).filter(q=>q.query.trim()));renderIdentity();});
 $('patent-smart-plan').addEventListener('click',generatePlan);$('patent-smart-search').addEventListener('click',()=>search());$('patent-smart-more').addEventListener('click',()=>search(true));
 $('patent-smart-use-plan-topic').addEventListener('click',()=>{
  if(locked||isBusy())return;
  try{state=useSmartPlanTopic(state);inputsFromState();renderIdentity();message('已采用建议中文匹配主题，未重新评分或调用模型；旧记录保留原主题和分数。请核对后主动发起检索与排序。','success');}
  catch(error){message(error.message,'error');}
 });
 $('patent-smart-stop').addEventListener('click',()=>{stopped=true;controller?.abort();$('patent-smart-stop').disabled=true;message('正在停止，保留已接收的数据……');});
 $('patent-smart-rerank').addEventListener('click',async()=>{if(locked||isBusy()||!state.record)return;start('ranking');try{await rankUnscored();if(stopped)state=failSmartScores(state,'用户停止评分，候选和此前评分保留。');message(stopped?'已停止评分，候选保留。':'本轮评分处理完成。');render();}finally{end();}});
 for(const [id,group]of [['patent-smart-expand','recommended'],['patent-smart-supplementary-more','supplementary'],['patent-smart-unscored-more','unscored'],['patent-smart-below-more','below_threshold']])$(id)?.addEventListener('click',()=>{shown[group]+=20;render();});
 $('patent-smart-download').addEventListener('click',()=>{try{const now=new Date(),data=buildSmartExport(state,now.toISOString());const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json;charset=utf-8'}));const link=node('a');link.href=url;link.download=`cnipa-patent-matching-${now.toISOString().replace(/[:.]/g,'-')}.json`;document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}catch(error){message(error.message,'error');}});
 async function validateProject(snapshot){
  projectObject(snapshot);validateStateFields(snapshot.state,createSmartState(getDraft()));if(snapshot.state.record)validatePatentRecord(snapshot.state.record,{smart:true});
  for(const field of ['multiState','routeState','shown'])projectObject(snapshot[field]);
  projectArray(snapshot.multiState.selected_ids);projectArray(snapshot.routeState.history);projectText(snapshot.routeState.notes);
  for(const key of ['evidenceConfirmed','comparisonReload'])for(const id of projectArray(snapshot[key]))projectText(id);
  for(const key of ['evidenceRunID','comparisonRunID','comparisonSession','multiRunID','routesRunID'])if(!Number.isSafeInteger(snapshot[key])||snapshot[key]<0)throw Error('项目会话标识无效。');
  for(const count of Object.values(snapshot.shown))if(!Number.isSafeInteger(count)||count<1||count>10000)throw Error('项目展示数量无效。');
  for(const revision of [snapshot.routeState.entry,snapshot.routeState.pending_revision,...snapshot.routeState.history])if(revision)verifyRoutesResult(revision.result);
  if(snapshot.brief){projectObject(snapshot.brief.identity);projectObject(snapshot.brief.document);verifyRoutesResult(snapshot.brief.document.route_result);}
  await validateCachedPatentArtifacts(snapshot);
 }
 function captureProject(){if(action||controller||activeMultiRequest||activeRoutesRequest)throw Error('请等待技术分析操作结束再保存。');return {state,multiState,routeState,brief,briefError,shown:{...shown},evidenceConfirmed:[...evidenceConfirmed],comparisonReload:[...comparisonReload],evidenceRunID,comparisonRunID,comparisonSession,multiRunID,routesRunID};}
 async function restoreProject(snapshot){await validateProject(snapshot);state=snapshot.state;multiState=snapshot.multiState;routeState=snapshot.routeState;brief=snapshot.brief;briefError=snapshot.briefError;
  ({evidenceRunID,comparisonRunID,comparisonSession,multiRunID,routesRunID}=snapshot);Object.assign(shown,snapshot.shown);evidenceConfirmed.clear();snapshot.evidenceConfirmed.forEach(id=>evidenceConfirmed.add(id));comparisonReload.clear();snapshot.comparisonReload.forEach(id=>comparisonReload.add(id));
  controller=null;action=null;activeMultiRequest=null;activeRoutesRequest=null;stopped=false;disclosures.reset();inputsFromState();render();
 }
 inputsFromState();render();return {updateDemand,setLocked,captureProject,validateProject,restoreProject};
}
