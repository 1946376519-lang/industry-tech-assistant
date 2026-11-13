import {MULTI_SCOPE,MULTI_AVAILABILITY,confirmMultiBasis,multiMatrixIsStale,describeMaterialScope} from './multi-patent-state.mjs';
import {createEvidenceCitation} from './patent-evidence.mjs';

const node=(tag,text,className)=>{const el=document.createElement(tag);if(text!==undefined)el.textContent=text;if(className)el.className=className;return el;};
const statusNames={consistent:'条件一致',conflict:'条件冲突',insufficient:'信息不足'};
const categories={goal:'目标',context:'场景',existing:'已有条件',constraint:'限制',other:'其他'};
const requirements={mandatory:'必须满足',preference:'偏好',context:'背景'};
function control(el,locked,blocked=false,key) {
  el.dataset.multiControl='true';el.dataset.multiBlocked=String(blocked);el.disabled=locked||blocked;
  if(key)el.dataset.multiKey=key;return el;
}
function button(text,callback,locked,blocked=false,key) {
  const el=control(node('button',text,'secondary'),locked,blocked,key);el.type='button';el.addEventListener('click',callback);return el;
}
function refs(target,citations,bundle,prefix) {
  for(const [index,ref]of citations.entries()) {
    const detail=createEvidenceCitation(ref,bundle.evidence_entry.run.source_snapshot,bundle.source_units);
    detail.dataset.multiKey=`${prefix}-${index}`;target.append(detail);
  }
}
function columnView(column,conditions) {
  const article=node('article',undefined,'multi-column');article.dataset.publication=column.publication_number;
  article.append(node('h5',column.title),node('p',column.publication_number,'patent-meta'),
    node('p',MULTI_AVAILABILITY[column.availability],'multi-availability'));
  if(column.availability!=='ready') {
    article.append(node('p',column.reasons.join('；'),'patent-warning'));return article;
  }
  const bundle=column.bundle,run=bundle.evidence_entry.run,comparison=bundle.comparison_revision.result;
  article.append(node('p',`证据卡：${run.generated_at}\n条件对照：${comparison.generated_at}`,'patent-meta'),
    node('p',`正文范围：${run.acquisition_scope.missing_sections.length?'未获取 '+run.acquisition_scope.missing_sections.map(x=>({claims:'权利要求',description:'说明书'}[x])).join('、'):'权利要求及说明书'}；尚未核验：${run.acquisition_scope.unverified_materials.join('、')}`,'help'));
  for(const warning of run.acquisition_scope.warnings)article.append(node('p',warning,'help'));
  const findings=node('details');findings.dataset.multiKey=`findings-${column.publication_number}`;
  findings.append(node('summary','查看技术思路、原文条件与备注'));
  for(const [field,label]of [['technical_points','技术思路'],['conditions','原文所列条件'],['limitations','原文明示局限'],['inferences','AI初步推测（待验证）']]) {
    findings.append(node('h6',label));
    if(!run.model_draft[field].length)findings.append(node('p','本稿未提取，不代表原文不存在。','help'));
    for(const [index,item]of run.model_draft[field].entries()) {
      findings.append(node('p',item.text,'patent-text'));refs(findings,item.citations,bundle,`${column.publication_number}-${field}-${index}`);
    }
  }
  findings.append(node('h6','待验证问题'),node('p',run.model_draft.open_questions.join('；')||'本稿未列出。','help'),
    node('h6','人工备注（单独保存）'),node('p',`证据卡：${bundle.evidence_entry.review_notes||'未填写'}\n条件对照：${bundle.comparison_notes.review_notes||'未填写'}`,'patent-text'));
  if(bundle.evidence_entry.notes_need_review||bundle.comparison_notes.notes_need_review)findings.append(node('p','采用稿变化后，以上备注仍需重新核对。','patent-warning'));
  article.append(findings);
  for(const [index,cell]of column.cells.entries()) {
    const section=node('section',undefined,`multi-cell comparison-${cell.status}`);
    section.append(node('h6',`${index+1}. ${conditions[index].text}`),node('strong',statusNames[cell.status]),node('p',cell.explanation,'patent-text'));
    refs(section,cell.citations,bundle,`${column.publication_number}-cell-${index}`);
    if(cell.follow_up_question)section.append(node('p',`待补问题：${cell.follow_up_question}`,'help'));
    article.append(section);
  }
  return article;
}
/** Local-only view. Callbacks own state changes; this module has no request path. */
export function createMultiPatentPanel({state,context,locked,onSelect,onBasis,onConfirm,onBuild,onDownload}) {
  const panel=node('section',undefined,'multi-patent-content');
  panel.append(node('h4','多份专利证据对照'),node('p','选择1—5件已准备好证据卡的专利，至少1件已完成条件对照，再按同一组企业条件整理。整理本身不调用AI。','help'));
  const record=context.smart_state.record;
  const picker=node('details',undefined,'multi-picker');picker.open=true;picker.dataset.multiKey='picker';
  picker.append(node('summary',`选择专利与共同条件（已选${state.selected_ids.length}/5）`));
  const rows=(record?.records||[]).filter(row=>context.visible_ids.includes(row.publication_number)
    && record.evidence_cards?.[row.publication_number]?.run?.schema_version==='patent-evidence-card/1.1'
    && ['available','partial'].includes(record.fulltexts_loaded?.[row.publication_number]?.status));
  if(!rows.length){
    const empty=node('div',undefined,'notice multi-empty-guide');
    empty.append(node('strong','目前还没有可对照的专利证据'),node('p',record?.records?.length
      ? '已有专利候选。请先展开候选、读取中文正文，生成证据卡并完成条件对照，再回来选择。'
      : '请先完成中国专利检索。取得候选后，读取正文、生成证据卡并完成条件对照，才能在这里整理。','help'));
    const entry=node('a','前往中国专利检索 →','workbench-text-link');entry.href='#patents';empty.append(entry);panel.append(empty);
  }
  for(const row of rows) {
    const id=row.publication_number,selected=state.selected_ids.includes(id),pending=Boolean(record.evidence_cards[id].pending_run);
    const label=node('label',undefined,'multi-checkbox');
    const checkbox=control(node('input'),locked,pending||(!selected&&state.selected_ids.length>=5),`select-${id}`);
    checkbox.type='checkbox';checkbox.checked=selected;checkbox.setAttribute('aria-label',`选择专利 ${id}`);
    checkbox.addEventListener('change',()=>onSelect(checkbox.checked?[...state.selected_ids,id]:state.selected_ids.filter(x=>x!==id)));
    label.append(checkbox,node('span',`${row.title} · ${id}${pending?'（先处理证据卡新稿）':''}`));picker.append(label);
  }
  if(state.selected_ids.length)picker.append(button('清空选择',()=>onSelect([]),locked,false,'clear'));
  const basisLabel=node('label','共同条件基准'),select=control(node('select'),locked,false,'basis');
  select.setAttribute('aria-label','共同条件基准');const empty=node('option','请选择已有有效条件对照');empty.value='';select.append(empty);
  for(const id of state.selected_ids) {
    const entry=record?.condition_comparisons?.[id]?.entry,option=node('option',`${id}${entry?.revision?'':'（尚无条件对照）'}`);
    option.value=id;option.disabled=!entry?.revision;select.append(option);
  }
  select.value=state.basis_id||'';select.addEventListener('change',()=>onBasis(select.value));basisLabel.append(select);picker.append(basisLabel);
  const input=record?.condition_comparisons?.[state.basis_id]?.entry?.revision?.confirmed_input;
  let valid=false;
  try{valid=Boolean(state.basis_id&&confirmMultiBasis(state,context).basis_confirmation);}catch{}
  if(input) {
    picker.append(node('p',`共同企业背景：${input.need_context}`,'patent-text'));
    const list=node('ol');for(const item of input.conditions)list.append(node('li',`${item.text}（${categories[item.category]} · ${requirements[item.requirement]}）`));picker.append(list);
  }
  const confirmed=Boolean(valid&&state.basis_confirmation?.fingerprint===confirmMultiBasis(state,context).basis_confirmation.fingerprint);
  const confirmation=node('label',undefined,'multi-checkbox'),checkbox=control(node('input'),locked,!valid,'confirm');
  checkbox.type='checkbox';checkbox.checked=confirmed;checkbox.addEventListener('change',()=>onConfirm(checkbox.checked));
  confirmation.append(checkbox,node('span','我已核对本次共同条件'));picker.append(confirmation);
  const actions=node('div',undefined,'multi-actions');
  actions.append(button('整理多份证据对照',onBuild,locked,!confirmed||state.selected_ids.length<1,'build'),
    button('下载多份证据对照',onDownload,locked,!state.matrix,'download'));picker.append(actions);panel.append(picker);
  if(state.error)panel.append(node('p',state.error,'status error'));
  if(state.matrix) {
    const stale=multiMatrixIsStale(state,context);
    if(stale.stale)panel.append(node('p',`需重新整理：${stale.reasons.join('；')}`,'multi-stale'));
    panel.append(node('p',`整理时间：${state.matrix.generated_at} · 本次新增API调用：0`,'patent-meta'),
      node('p',describeMaterialScope(state.matrix.input_snapshot.selected_ids.length,state.matrix.columns.filter(col=>col.availability==='ready').length),'multi-material-scope help'),
      node('p',`本表共同背景：${state.matrix.need_context}`,'help'));
    const table=node('div',undefined,'multi-matrix');table.setAttribute('role','group');table.setAttribute('aria-label','共同条件证据对照');
    for(const col of state.matrix.columns)table.append(columnView(col,state.matrix.common_conditions));panel.append(table);
  }
  panel.append(node('p',MULTI_SCOPE,'help'));return panel;
}
