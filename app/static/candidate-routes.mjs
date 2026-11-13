import {ROUTES_SCOPE,routesReadiness,routesIsStale} from './candidate-routes-state.mjs';
import {createEvidenceCitation} from './patent-evidence.mjs';
import {evidenceSourceUnits} from './evidence-units.mjs';
import {describeMaterialScope} from './multi-patent-state.mjs';

const node=(tag,text,className)=>{const el=document.createElement(tag);if(text!==undefined)el.textContent=text;if(className)el.className=className;return el;};
const statuses={consistent:'条件一致',conflict:'条件冲突',insufficient:'信息不足'};
const names={mandatory:'必须满足',preference:'偏好',context:'背景'};
function button(text,callback,locked,blocked=false,key=''){
 const el=node('button',text,'secondary');el.type='button';el.dataset.routesControl='true';el.dataset.routesBlocked=String(blocked);el.dataset.routesKey=key;
 el.disabled=locked||blocked;el.addEventListener('click',callback);return el;
}
function listText(target,label,items,empty='未另列，请结合原文及工况核对。'){
 target.append(node('h6',label));if(!items.length){target.append(node('p',empty,'help'));return;}
 const ul=node('ul');for(const item of items)ul.append(node('li',item));target.append(ul);
}
function citations(target,refs,result){
 for(const ref of refs){
  const source=result.input_snapshot.materials.find(m=>m.publication_number===ref.publication_number).source_snapshot;
  const box=createEvidenceCitation(ref,source,evidenceSourceUnits(source));
  box.dataset.routesKey=`ref-${ref.publication_number}-${ref.reference_id}-${target.dataset.routeKey||''}`;
  box.querySelector('summary').textContent=`查看原文：${ref.publication_number} · ${ref.unit_id} · ${ref.paragraph_id}`;target.append(box);
 }
}
function revisionView(revision,context,label,className){
 const result=revision.result,section=node('section',undefined,className),stale=routesIsStale(revision,context);
 section.append(node('h5',label));
 section.append(node('p',describeMaterialScope(result.input_snapshot.selected_ids.length,result.input_snapshot.materials.length),'routes-material-scope help'));
 if(stale.stale)section.append(node('p',`需重新生成：${stale.reasons.join('；')}`,'patent-warning routes-stale'));
 section.append(node('p',`模型：${result.model}${result.provider_response_model?` · 返回名称：${result.provider_response_model}`:''} · ${result.generated_at}`,'patent-meta'));
 section.append(node('p',result.usage_status==='reported'?`本次模型用量：输入 ${result.usage.prompt_tokens}、输出 ${result.usage.completion_tokens}，合计 ${result.usage.total_tokens} tokens；旧证据生成用量不重复计入。`:'本次模型用量：服务未报告，记为未知；不按0计算。','help'));
 const snapshot=node('details');snapshot.dataset.routesKey=`snapshot-${label}`;snapshot.append(node('summary','查看本稿需求与证据范围'),
  node('p',`需求：${result.input_snapshot.need_context}\n纳入：${result.input_snapshot.materials.map(m=>m.publication_number).join('、')}\n矩阵标识：${result.input_snapshot.matrix_id}`,'patent-text'));
 for(const item of result.input_snapshot.excluded)snapshot.append(node('p',`排除 ${item.publication_number}：${item.reasons.join('；')}`,'help'));
 for(const item of result.input_snapshot.materials){const s=item.source_snapshot;snapshot.append(node('p',`${item.publication_number} · 正文取得时间：${s.retrieved_at} · 缺失部分：${s.missing_sections.join('、')||'无声明缺失'}${s.warnings.length?` · ${s.warnings.join('；')}`:''}`,'help'));}
 section.append(snapshot);
 if(!result.routes.length)section.append(node('p',`本次未形成候选路线：${result.no_route_reason}`,'routes-no-result'));
 for(const route of result.routes){
  const card=node('article',undefined,'candidate-route');card.dataset.routeId=route.route_id;
  card.append(node('h5',route.title),node('p',`针对问题：${route.target_problem}`,'patent-text'),
   node('p',route.kind==='cross_source_inference'?'跨材料应用推断：组合关系及工程效果待验证。':'产业应用推断：尚需核对现场条件并验证效果。','patent-warning'),node('p',route.proposal,'patent-text'));
  if(route.mandatory_conflict)card.append(node('p','所用材料存在必须条件冲突，请优先处理；本路线不能据此视为满足企业要求。','patent-warning'));
  if(route.has_information_gap)card.append(node('p','仍有证据或条件信息不足，需补充资料和验证。','help'));
  const basis=node('section',undefined,'route-basis');basis.append(node('h6','技术依据（原文记载与模型解释须分别核对）'));
  for(const [index,item]of route.technical_basis.entries()){
   const finding=node('div',undefined,'patent-evidence-finding');finding.dataset.routeKey=`${label}-${route.route_id}-${index}`;
   finding.append(node('p',item.text,'patent-text'));citations(finding,item.citations,result);basis.append(finding);
  }
  card.append(basis);
  const conditions=node('details',undefined,'route-conditions');conditions.dataset.routesKey=`conditions-${label}-${route.route_id}`;
  conditions.append(node('summary',`查看完整条件对照（${route.condition_comparisons.length}条）`));
  conditions.append(node('p','以下为所用专利已采用的模型初步对照，程序完整复制；不是本次重新验证的结论。','help'));
  for(const item of route.condition_comparisons){
   const row=node('section',undefined,'route-condition');row.append(node('h6',`${item.condition.text} · ${names[item.condition.requirement]}`));
   for(const check of item.comparisons){
    const box=node('div');box.dataset.routeKey=`${label}-${route.route_id}-${item.condition.condition_id}-${check.publication_number}`;
    box.append(node('p',`${check.publication_number}：${statuses[check.status]}。${check.explanation}`,'patent-text'));
    citations(box,check.citations,result);if(check.follow_up_question)box.append(node('p',`待补问题：${check.follow_up_question}`,'help'));row.append(box);
   }
   conditions.append(row);
  }
  card.append(conditions);listText(card,'应用假设（待确认）',route.assumptions);listText(card,'证据缺口',route.gaps);listText(card,'后续验证建议（尚未执行）',route.verification_steps);section.append(card);
 }
 listText(section,'本稿待补问题',result.open_questions);
 if(revision.notes_snapshot!==undefined)section.append(node('p',`当时备注：${revision.notes_snapshot||'未填写'}`,'help'));
 return section;
}
export function createCandidateRoutesPanel({state,context,locked,onConfirm,onGenerate,onAdopt,onKeep,onNotes,onDownload}){
 const panel=node('section',undefined,'candidate-routes-content'),ready=routesReadiness(state,context);
 panel.append(node('h4','候选技术路线'),node('p','基于本次已采用的专利证据，整理可讨论的技术思路、条件与验证建议。核对后主动生成，将调用一次已配置的DeepSeek。','help'));
 panel.append(node('p',ROUTES_SCOPE,'help'));
 if(!ready.available)panel.append(node('p',ready.reason,'help'));
 else{
  panel.append(node('p',`本次纳入 ${ready.included.length} 件可用证据：${ready.included.map(c=>c.publication_number).join('、')}`,'patent-meta'));
  panel.append(node('p',describeMaterialScope(ready.included.length+ready.excluded.length,ready.included.length),'routes-material-scope help'));
  for(const col of ready.excluded)panel.append(node('p',`排除 ${col.publication_number}：${col.reasons.join('；')}`,'patent-warning'));
 }
 const label=node('label',undefined,'routes-confirm'),check=node('input');check.type='checkbox';check.checked=ready.confirmed;
 check.setAttribute('aria-label','我已核对本次需求、证据范围与共同条件');check.dataset.routesControl='true';check.dataset.routesKey='confirm';
 const blocked=!ready.available||Boolean(state.pending_revision)||Boolean(state.pending);check.dataset.routesBlocked=String(blocked);check.disabled=locked||blocked;
 check.addEventListener('change',()=>onConfirm(check.checked));label.append(check,document.createTextNode('我已核对本次需求、证据范围与共同条件'));panel.append(label);
 const actions=node('div',undefined,'patent-card-actions');actions.append(button('生成候选技术路线',onGenerate,locked,blocked||!ready.confirmed,'generate'),
  button('下载候选路线记录',onDownload,locked,!state.entry&&!state.pending_revision,'download'));panel.append(actions);
 if(state.pending)panel.append(node('p','正在生成并核对路线；请求可能已产生模型用量，请等待。','status'));
 if(state.error)panel.append(node('p',`路线未完成：${state.error} 原有稿件和备注保留。`,'status error routes-error'));
 if(state.pending_revision){const draft=revisionView(state.pending_revision,context,'待采用的路线稿','routes-pending'),stale=routesIsStale(state.pending_revision,context);
  draft.append(button('采用这份路线稿',onAdopt,locked,stale.stale,'adopt'),button('保留现有稿并丢弃新稿',onKeep,locked,false,'keep'));panel.append(draft);
 }
 if(state.entry)panel.append(revisionView(state.entry,context,'当前采用的路线稿','routes-current'));
 if(state.entry||state.pending_revision){
  const notesLabel=node('label','路线人工备注（与AI原稿分开保存）'),notes=node('textarea');notes.setAttribute('aria-label','路线人工备注');notes.rows=3;notes.maxLength=8000;notes.value=state.notes;
  notes.dataset.routesControl='true';notes.dataset.routesBlocked='false';notes.dataset.routesKey='notes';notes.disabled=locked;
  const noteError=node('p',state.notes_error||'','status error routes-notes-error');noteError.hidden=!state.notes_error;noteError.setAttribute('role','status');
  notes.setAttribute('aria-invalid',String(Boolean(state.notes_error)));
  notes.addEventListener('input',()=>{
   onNotes(notes.value);const invalid=Array.from(notes.value).length>4000;
   noteError.textContent=invalid?'备注超过4000字符；内容仍保留，请缩短后再下载或采用新稿。':'';noteError.hidden=!invalid;notes.setAttribute('aria-invalid',String(invalid));
   const old=panel.querySelector('.routes-error');if(!invalid&&old?.textContent.includes('备注超过4000字符'))old.remove();
  });
  notesLabel.append(notes);panel.append(notesLabel,node('p','备注最多4000字符，按Unicode码点计数；超限内容保留在编辑框，缩短后才可下载或采用新稿。','help'),noteError);
  if(state.notes_need_review)panel.append(node('p','新稿已采用，保留的人工备注请重新核对。','patent-warning'));
 }
 if(state.history.length){const history=node('details',undefined,'routes-history');history.dataset.routesKey='history';history.append(node('summary',`查看历史路线稿（${state.history.length}）`));for(const [index,old]of state.history.entries())history.append(revisionView(old,context,`历史稿${index+1}`,'routes-old'));panel.append(history);}
 return panel;
}
