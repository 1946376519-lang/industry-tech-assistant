import {checkedEvidenceSource,evidenceManifest} from './patent-evidence-state.mjs';
const node=(tag,text,className)=>{const el=document.createElement(tag);if(text!==undefined)el.textContent=text;if(className)el.className=className;return el;};
const names={claims:'权利要求',description:'说明书'};
function action(text,callback,locked){const el=node('button',text,'secondary');el.type='button';el.dataset.evidenceAction='true';el.dataset.evidenceBlocked='false';el.disabled=locked;el.addEventListener('click',callback);return el;}
export function createEvidenceCitation(ref,source,units) {
 const unit=units?.find(item=>item.unit_id===ref.unit_id);
 const box=node('details',undefined,'patent-evidence-citation');box.append(node('summary',`查看原文：${names[ref.section]} ${ref.paragraph_id}${unit?` · 原文片段 ${unit.unit_id}`:''}`));
 const part=source[ref.section].find(p=>p.id===ref.paragraph_id);
 box.append(node('p',`公开号：${source.publication_number} · ${names[ref.section]} · 段落标识：${part.id} · 编号：${part.number??'未提供'}`,'patent-paragraph-meta'));
 const text=node('p',undefined,'patent-text patent-evidence-source'),characters=Array.from(part.text),index=unit?unit.start:part.text.indexOf(ref.quote);
 const before=unit?characters.slice(0,index).join(''):part.text.slice(0,index),after=unit?characters.slice(unit.end).join(''):part.text.slice(index+ref.quote.length);
 text.append(document.createTextNode(before),node('mark',ref.quote),document.createTextNode(after));box.append(text);return box;
}
const citation=createEvidenceCitation;
function findings(label,items,source,units,emptyText='原文中未提取到明确内容，仍需人工检查。'){const section=node('section',undefined,'patent-evidence-findings');section.append(node('h6',label));if(!items.length)section.append(node('p',emptyText,'help'));for(const item of items){const finding=node('div',undefined,'patent-evidence-finding');finding.append(node('p',item.text,'patent-text'));for(const ref of item.citations)finding.append(citation(ref,source,units));section.append(finding);}return section;}
function acquisitionScope(scope){
 const section=node('section',undefined,'patent-evidence-findings');section.append(node('h6','本次未获取或未核验的信息'));
 section.append(node('p',scope.missing_sections.length?`未获取正文：${scope.missing_sections.map(name=>names[name]).join('、')}。`:'本次已取得权利要求与说明书正文。','help'));
 section.append(node('p',`未核验材料或事项：${scope.unverified_materials.join('、')}。`,'help'));
 for(const warning of scope.warnings)section.append(node('p',warning,'patent-warning'));
 section.append(node('p','上述信息反映本次资料获取与核验范围，不能据此认定专利存在缺陷。','help'));return section;
}
function draftView(run,className){
 const view=node('div',undefined,className),source=run.source_snapshot,draft=run.model_draft;
 view.append(node('p',`模型：${run.model} · ${run.generated_at}`,'patent-meta'),node('p','引用文字与位置已核对，内容及适用性待人工核对','patent-evidence-check'));
 if(!run.acquisition_scope){
  if(source.status==='partial'||source.missing_sections.length)view.append(node('p',`基于部分正文；未取得：${source.missing_sections.map(s=>names[s]||s).join('、')||'请核对来源提醒'}。`,'patent-warning'));
  for(const warning of source.warnings)view.append(node('p',warning,'patent-warning'));
  view.append(node('p','只核对已取得的权利要求与说明书文字；尚未与官方 PDF、附图或法律状态逐项核验。','help'));
 }
 view.append(node('p',run.scope_note,'help'));
 const basis=node('details',undefined,'patent-evidence-basis');basis.append(node('summary','查看证据卡的原始需求与来源版本'),node('p',`原始需求：${run.need_snapshot||'未填写'}\n实际匹配需求：${run.ranking_query}\n公开号：${run.publication_number}\n正文版本 SHA-256：${source.source_hash}`,'patent-text'));view.append(basis);
 for(const [label,field]of [['技术思路','technical_points'],['原文所列条件','conditions'],['原文明示局限','limitations']])view.append(findings(label,draft[field],source,run.source_units,field==='limitations'?'本次已取得正文中未提取到明示技术局限；不代表专利不存在局限。':undefined));
 if(draft.inferences)view.append(findings('AI初步推测（待验证）',draft.inferences,source,run.source_units,'未生成初步推测，请结合原文与工况人工核对。'));
 if(run.acquisition_scope)view.append(acquisitionScope(run.acquisition_scope));
 const rel=node('section',undefined,'patent-evidence-findings');rel.append(node('h6','与需求关联'),node('p',`模型初步判断：${{direct:'直接关联',indirect:'间接关联',unclear:'暂不明确'}[draft.relevance.level]}。${draft.relevance.text}`,'patent-text'));for(const ref of draft.relevance.citations)rel.append(citation(ref,source,run.source_units));view.append(rel);
 const questions=node('section',undefined,'patent-evidence-findings');questions.append(node('h6','待验证问题'));if(draft.open_questions.length){const list=node('ul');for(const item of draft.open_questions)list.append(node('li',item));questions.append(list);}else questions.append(node('p','未生成待验证问题，请人工补充。','help'));view.append(questions);return view;
}
export function createEvidencePanel({id,fulltext,entry,error,confirmed,locked,onGenerate,onConfirm,onCancelConfirm,onNotes,onAdopt,onKeep,onDownload}){
 const panel=node('section',undefined,'patent-evidence-panel');panel.dataset.publication=id;panel.append(node('h5','可追溯的专利证据卡'));
 let unavailable=null;try{checkedEvidenceSource(fulltext);}catch(error){unavailable=error.message;}
 panel.append(node('p','点击生成将主动调用一次已配置的 DeepSeek，发送当前检索记录的需求与该专利正文。生成内容须人工核对。','help'));
 const actions=node('div',undefined,'patent-card-actions');const blocked=Boolean(unavailable)||Boolean(entry?.pending_run);const generate=action('生成专利证据卡',entry?onConfirm:onGenerate,locked||blocked);generate.dataset.evidenceBlocked=String(blocked);generate.dataset.generateEvidence=id;actions.append(generate);if(entry)actions.append(action('下载证据卡',onDownload,locked));panel.append(actions);
 if(unavailable)panel.append(node('p',unavailable,'help'));
 if(confirmed){const confirm=node('div',undefined,'patent-evidence-confirm');confirm.append(node('p','将再次调用一次模型。现有证据卡与人工备注保留，新草稿生成后由你决定是否采用。'),action('确认重新生成证据卡',onGenerate,locked||Boolean(unavailable)),action('取消重新生成',onCancelConfirm,locked));panel.append(confirm);}
 if(error)panel.append(node('p',`证据卡生成失败：${error}。已有证据卡和人工备注保留。`,'status error patent-evidence-error'));
 if(!entry)return panel;
 if(fulltext&&JSON.stringify(evidenceManifest(fulltext))!==JSON.stringify(evidenceManifest(entry.run.source_snapshot)))panel.append(node('p','基于旧版正文：本卡引用仍指向生成时的来源快照；当前新读取的正文未替换这些引用。','patent-warning patent-evidence-old-source'));
 panel.append(draftView(entry.run,'patent-evidence-current'));
 const label=node('label','证据卡人工备注'),textarea=node('textarea',undefined,'patent-evidence-notes');textarea.setAttribute('aria-label','证据卡人工备注');textarea.maxLength=10000;textarea.rows=3;textarea.value=entry.review_notes;textarea.disabled=locked;textarea.addEventListener('input',()=>onNotes(textarea.value));label.append(textarea);panel.append(label,node('p','人工备注与只读 AI 原稿分别保存。','help'));
 if(entry.notes_need_review)panel.append(node('p','模型原稿已更新，保留的人工备注需要重新核对。','patent-warning'));
 if(entry.pending_run){const preview=node('section',undefined,'patent-evidence-pending');preview.append(node('h5','待采用的新证据卡'),node('p','现有证据卡仍为当前版本。请比较后主动选择。','help'),draftView(entry.pending_run,'patent-evidence-preview'));const buttons=node('div',undefined,'patent-card-actions');buttons.append(action('采用新证据卡',onAdopt,locked),action('保留现有证据卡',onKeep,locked));preview.append(buttons);panel.append(preview);}
 if(entry.history?.length){const history=node('details',undefined,'patent-evidence-history');history.append(node('summary',`查看历史证据卡（${entry.history.length}）`));for(const old of entry.history){const revision=draftView(old.run,'patent-evidence-revision');revision.append(node('p',`当时的人工备注：${old.review_notes||'未填写'}`,'patent-text'));history.append(revision);}panel.append(history);}
 return panel;
}
