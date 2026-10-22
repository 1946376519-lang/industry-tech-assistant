import {comparisonAvailability,comparisonIsStale} from './patent-comparison-state.mjs';
import {createEvidenceCitation} from './patent-evidence.mjs';
const node=(tag,text,className)=>{const el=document.createElement(tag);if(text!==undefined)el.textContent=text;if(className)el.className=className;return el;};
const categories={goal:'目标',context:'场景',existing:'已有条件',constraint:'限制条件',other:'其他'};
const requirements={mandatory:'必须满足',preference:'希望满足',context:'背景信息'};
const originFields={goals:'目标',contexts:'应用场景',existing_conditions:'已有条件',constraints:'限制条件',manual:'手工补充'};
const labels={consistent:'条件一致',conflict:'条件冲突',insufficient:'信息不足'};
function control(el,key,locked,blocked=false){el.dataset.comparisonControl='true';el.dataset.comparisonKey=key;el.dataset.comparisonBlocked=String(blocked);el.disabled=locked||blocked;return el;}
function button(text,callback,locked,blocked=false){const el=control(node('button',text,'secondary'),text,locked,blocked);el.type='button';el.addEventListener('click',callback);return el;}
function select(label,values,current,callback,key,locked){const wrap=node('label',label),el=control(node('select'),key,locked);el.setAttribute('aria-label',label);for(const [value,text]of Object.entries(values)){const option=node('option',text);option.value=value;el.append(option);}el.value=current;el.addEventListener('change',()=>callback(el.value));wrap.append(el);return wrap;}
function editedText(el,callback){el.addEventListener('input',event=>{if(!event.isComposing)callback(el.value);});el.addEventListener('compositionend',()=>callback(el.value));}
function revisionView(revision,className){
 const result=revision.result,view=node('section',undefined,className);
 view.append(node('p',`模型：${result.model} · ${result.generated_at}`,'patent-meta'),node('p',`本次技术问题：${result.need_context}`,'patent-text'));
 const basis=node('details');basis.append(node('summary','查看本版条件与来源快照'),node('p',`公开号：${result.publication_number}\n正文版本 SHA-256：${result.source_snapshot.source_hash}`,'patent-text'));
 for(const condition of result.conditions)basis.append(node('p',`${condition.condition_id} · ${categories[condition.category]} · ${requirements[condition.requirement]}：${condition.text}`,'patent-text'));
 view.append(basis);
 for(const row of result.comparisons){
  const item=node('div',undefined,`comparison-row comparison-${row.status}`);item.append(node('h6',row.condition.text),node('strong',labels[row.status],'comparison-status'),node('p',row.explanation,'patent-text'));
  for(const citation of row.citations)item.append(createEvidenceCitation(citation,result.source_snapshot,result.source_units));
  if(row.follow_up_question)item.append(node('p',`需要补充：${row.follow_up_question}`,'patent-text'));view.append(item);
 }
 const scope=result.acquisition_scope;view.append(node('p',`未取得的正文：${scope.missing_sections.map(s=>s==='claims'?'权利要求':'说明书').join('、')||'无'}；尚未核验：${scope.unverified_materials.join('、')}。`,'patent-warning'));
 for(const warning of scope.warnings)view.append(node('p',warning,'help'));
 view.append(node('p',result.scope_note,'help'),node('p',result.usage_status==='reported'?`本次接口报告用量：${result.usage.total_tokens} tokens。`:'本次接口未报告可核对的完整 token 用量。','help'));
 return view;
}
export function createComparisonPanel({id,state,context,locked,reloadConfirmed,onLoad,onConfirmReload,onCancelReload,onEdit,onConfirm,onGenerate,onNotes,onAdopt,onKeep,onDownload}){
 const panel=node('details',undefined,'patent-comparison-panel');panel.dataset.publication=id;panel.append(node('summary','企业条件对照'));
 panel.append(node('p','先核对企业条件，再主动调用一次 DeepSeek 逐条对照。准备条件、修改和下载均不调用模型。','help'));
 const unavailable=comparisonAvailability(context);
 if(unavailable)panel.append(node('p',unavailable,'patent-warning'));
 if(!context.parent_run)return panel;
 const basis=node('details');basis.append(node('summary','查看检索时需求与当前需求'),node('p',`检索时需求：${context.parent_run.need_snapshot||'未填写'}\n当前需求卡：${context.demand.problem||'未填写'}`,'patent-text'));panel.append(basis);
 panel.append(button('从当前需求卡整理条件',state.draft.loaded?onConfirmReload:onLoad,locked,Boolean(unavailable)));
 if(reloadConfirmed){const prompt=node('div',undefined,'comparison-reload');prompt.append(node('p','重新载入会替换下方草稿条件；已有对照结果与备注保留。'),button('确认重新载入条件',onLoad,locked),button('取消重新载入',onCancelReload,locked));panel.append(prompt);}
 if(state.draft.loaded){
  const label=node('label','本次技术问题'),input=control(node('textarea'),'context',locked);input.setAttribute('aria-label','本次技术问题');input.rows=2;input.value=state.draft.need_context;editedText(input,text=>onEdit({type:'context',text}));label.append(input);panel.append(label);
  panel.append(node('p','勾选本次要对照的 1–8 条条件，并核对条件类别与要求。待确认事项不会自动作为事实载入。','help'));
  for(const condition of state.draft.conditions){
   const row=node('div',undefined,'comparison-condition'),checkLabel=node('label',`参与对照 · ${condition.condition_id}`,'comparison-select'),check=control(node('input'),`selected-${condition.condition_id}`,locked);check.type='checkbox';check.checked=condition.selected;check.setAttribute('aria-label',`参与对照 ${condition.condition_id}`);check.addEventListener('change',()=>onEdit({type:'item',id:condition.condition_id,field:'selected',value:check.checked}));checkLabel.prepend(check);row.append(checkLabel);
   const text=control(node('textarea',undefined,'condition-text'),`text-${condition.condition_id}`,locked);text.rows=2;text.value=condition.text;text.setAttribute('aria-label',`条件 ${condition.condition_id}`);editedText(text,value=>onEdit({type:'item',id:condition.condition_id,field:'text',value}));row.append(text);
   const settings=node('div',undefined,'comparison-condition-settings');settings.append(select(`类别 ${condition.condition_id}`,categories,condition.category,value=>onEdit({type:'item',id:condition.condition_id,field:'category',value}),`category-${condition.condition_id}`,locked),select(`要求 ${condition.condition_id}`,requirements,condition.requirement,value=>onEdit({type:'item',id:condition.condition_id,field:'requirement',value}),`requirement-${condition.condition_id}`,locked),button('删除条件',()=>onEdit({type:'remove',id:condition.condition_id}),locked));row.append(settings);
   row.append(node('p',`来源：${originFields[condition.origin.field]||condition.origin.field}${condition.origin.edited?' · 已人工修改':''}`,'help'));panel.append(row);
  }
  panel.append(button('添加对照条件',()=>onEdit({type:'add'}),locked));
  const selected=state.draft.conditions.filter(c=>c.selected),invalid=selected.length<1||selected.length>8||Array.from(state.draft.need_context.trim()).length<1||Array.from(state.draft.need_context).length>2000||selected.some(c=>!c.text.trim()||Array.from(c.text).length>300);
  panel.append(node('p',`已选 ${selected.length} 条；单次允许 1–8 条，每条最多 300 字符，技术问题最多 2,000 字符。`,'help'));
  const confirmLabel=node('label','我已核对本次条件','comparison-confirm'),confirm=control(node('input'),'confirm',locked,invalid||Boolean(unavailable));confirm.type='checkbox';confirm.checked=state.confirmed;confirm.setAttribute('aria-label','我已核对本次条件');confirm.addEventListener('change',()=>onConfirm(confirm.checked));confirmLabel.prepend(confirm);panel.append(confirmLabel);
  panel.append(button('生成条件对照',onGenerate,locked,invalid||!state.confirmed||Boolean(unavailable)||Boolean(state.entry?.pending_revision)),node('p','“条件一致”仅表示资料记载与所填条件相符，仍需检查完整方案并开展工程验证。','help'));
 }
 if(state.error)panel.append(node('p',`条件对照未完成：${state.error}。此前结果和备注保留。`,'status error comparison-error'));
 if(state.entry){
  if(comparisonIsStale(state,context))panel.append(node('p','旧条件或旧来源的对照结果：下方仍保留生成时的条件与引文；需要重新确认后生成新稿。','patent-warning comparison-stale'));
  panel.append(revisionView(state.entry.revision,'comparison-current'));
  const label=node('label','条件对照人工备注'),notes=control(node('textarea'),'notes',locked);notes.rows=3;notes.maxLength=10000;notes.setAttribute('aria-label','条件对照人工备注');notes.value=state.entry.review_notes;notes.addEventListener('input',()=>onNotes(notes.value));label.append(notes);panel.append(label,button('下载条件对照',onDownload,locked));
  if(state.entry.notes_need_review)panel.append(node('p','对照稿已更新，保留的人工备注请重新核对。','patent-warning'));
  if(state.entry.pending_revision){const pending=node('section',undefined,'comparison-pending');pending.append(node('h5','待采用的新对照稿'),revisionView(state.entry.pending_revision,'comparison-preview'),button('采用新对照稿',onAdopt,locked),button('保留现有对照稿',onKeep,locked));panel.append(pending);}
  if(state.entry.history.length){const history=node('details');history.append(node('summary',`查看历史条件对照（${state.entry.history.length}）`));for(const entry of state.entry.history){history.append(revisionView(entry.revision,'comparison-history'),node('p',`当时的人工备注：${entry.review_notes||'未填写'}`,'patent-text'));}panel.append(history);}
 }
 return panel;
}
