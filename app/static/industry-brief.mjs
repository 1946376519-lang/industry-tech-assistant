import {routesIsStale,verifyRoutesResult} from './candidate-routes-state.mjs';
import {buildBriefReadingAids} from './brief-reading-aids.mjs';
import {renderReadingOverview,renderVerificationTasks,renderReviewLinks,renderSourceReview} from './brief-reading-aids-view.mjs';

const clone=structuredClone;
const fail=message=>{throw Error(message);};
const freeze=value=>{if(value&&typeof value==='object'){Object.freeze(value);Object.values(value).forEach(freeze);}return value;};
const date=value=>{if(typeof value!=='string'||Number.isNaN(Date.parse(value)))fail('简报时间无效。');return value;};
export const BRIEF_SCOPE='本简报为待人工核对的产业技术工作稿，按已采用的候选路线和原文证据确定性整理，未新增模型判断。原文记载、旧模型解释、应用假设及人工备注分开保存；条件判断不等于工程验证，跨材料组合关系及效果待验证。';
export function createBriefState(){return {snapshot:null,error:null};}
export function briefReadiness(state,context){
 if(!state.entry)return {available:false,reason:'请先采用一份候选技术路线稿，再整理简报。'};
 if(state.pending)return {available:false,reason:'路线正在生成，请等待完成。'};
 if(state.pending_revision)return {available:false,reason:'请先处理待采用的新稿，再整理简报。'};
 if(state.notes_error)return {available:false,reason:state.notes_error};
 if(routesIsStale(state.entry,context).stale)return {available:false,reason:'当前采用路线已过期，请先更新证据与路线。'};
 return {available:true,reason:null};
}
export function buildIndustryBrief(state,context,nowISO){
 const ready=briefReadiness(state,context);if(!ready.available)fail(ready.reason);
 const result=verifyRoutesResult(state.entry.result);
 const document=freeze({title:'产业技术简报',created_at:date(nowISO),route_result:clone(result),reading_aids:buildBriefReadingAids(result),
  review_notes:state.notes,notes_need_review:state.notes_need_review,
  summary:{route_count:result.routes.length,mandatory_conflict_count:result.routes.filter(r=>r.mandatory_conflict).length,
   information_gap_count:result.routes.filter(r=>r.has_information_gap).length},
  method:'deterministic_adopted_routes_template',new_model_calls:0,scope_note:BRIEF_SCOPE});
 return {document,identity:{entry:state.entry,notes:state.notes,notes_need_review:state.notes_need_review}};
}
export function briefIsStale(brief,state,context){
 if(!brief)return {stale:false,stale_reasons:[]};
 const reasons=[];
 if(brief.identity.entry!==state.entry)reasons.push('当前采用的路线稿已变化。');
 if(brief.identity.notes!==state.notes||brief.identity.notes_need_review!==state.notes_need_review)reasons.push('路线人工备注或核对状态已变化。');
 if(routesIsStale(brief.identity.entry,context).stale)reasons.push('原路线的需求、证据或共同条件已变化。');
 return {stale:reasons.length>0,stale_reasons:reasons};
}
export function buildBriefExport(brief,state,context,nowISO){
 if(!brief)fail('请先整理产业技术简报。');
 return {schema_version:'industry-technical-brief/1.0',exported_at:date(nowISO),document:clone(brief.document),...briefIsStale(brief,state,context)};
}

const e=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const p=text=>`<p>${e(text)}</p>`;
const list=items=>items.length?`<ul>${items.map(s=>`<li>${e(s)}</li>`).join('')}</ul>`:p('未另列；不表示已经核实或不存在问题。');
const status={consistent:'条件一致',conflict:'条件冲突',insufficient:'信息不足'};
const requirement={mandatory:'必须满足',preference:'偏好',context:'背景'};
const refs=items=>items.map(r=>`<a href="#ref-${e(r.reference_id)}">[${e(r.reference_id)} · ${e(r.publication_number)}]</a>`).join(' ');
const section=(title,body)=>`<section><h2>${e(title)}</h2>${body}</section>`;
function routeHTML(route,aids){
 const checks=route.condition_comparisons.map(item=>`<div class="condition"><h4>${e(item.condition.text)} · ${e(requirement[item.condition.requirement])}</h4>${item.comparisons.map(c=>
  `<div class="check"><strong>${e(c.publication_number)} · ${e(status[c.status])}</strong>${p(c.explanation)}${refs(c.citations)}${c.follow_up_question?p(`待补问题：${c.follow_up_question}`):''}</div>`).join('')}</div>`).join('');
 return `<article class="route"><h3>${e(route.route_id)} · ${e(route.title)}</h3>${p(`针对问题：${route.target_problem}`)}
 <p class="notice">${route.kind==='cross_source_inference'?'跨材料应用推断：组合关系及工程效果待验证。':'产业应用推断：现场条件和工程效果待验证。'}</p>
 ${route.mandatory_conflict?'<p class="warning">存在必须条件冲突，须优先处理；本路线未被证明满足企业要求。</p>':''}
 ${route.has_information_gap?'<p class="warning">仍有证据或条件信息不足。</p>':''}${p(route.proposal)}${p(`所用专利：${route.source_ids.join('、')}`)}
 <h4>技术依据（模型解释，待核对原文含义）</h4>${route.technical_basis.map(b=>`<div class="basis">${p(b.text)}${refs(b.citations)}</div>`).join('')}
 <h4>完整企业条件对照</h4>${p('以下完整复制所用专利的已采用模型初读，不是本次重新验证。')}${checks}
 <h4>应用假设（待确认）</h4>${list(route.assumptions)}<h4>证据缺口（旧模型列出，尚未重新核定）</h4>${list(route.gaps)}${renderReviewLinks(aids,route.route_id)}<h4>后续验证建议（旧模型建议，尚未执行）</h4>${list(route.verification_steps)}</article>`;
}
export function renderBriefHTML(exported){
 if(exported?.schema_version!=='industry-technical-brief/1.0')fail('简报格式无效。');
 const d=exported.document,r=d.route_result,s=r.input_snapshot;
 // Recompute from the frozen source rather than trusting optional exported hints.
 // This also gives older 1.0 exports the current reading view without rewriting them.
 const aids=buildBriefReadingAids(r);
 const sources=s.materials.map(m=>{const src=m.source_snapshot;return `<div class="source">${p(`${m.publication_number} · ${src.title}`)}
  ${p(`来源：${src.provider}；${src.source_url}`)}${p(`取得时间：${src.retrieved_at}；检索：${src.query}；字段：${src.field}；页：${src.page}；原位置：${src.position}`)}
  ${p(`正文状态：${src.status}；缺失部分：${src.missing_sections.join('、')||'无声明缺失'}`)}${list(src.warnings)}
  ${p(`来源SHA256：${m.source_hash}`)}${p(`证据卡生成：${m.evidence.generated_at}；条件对照生成：${m.comparison.generated_at}`)}</div>`;}).join('');
 const excluded=s.excluded.length?list(s.excluded.map(m=>`${m.publication_number} · ${m.title}：${m.reasons.join('；')}`)):p('本次矩阵未另列排除项。');
 const appendix=r.reference_registry.map(ref=>`<div class="reference" id="ref-${e(ref.reference_id)}"><h3>${e(ref.reference_id)} · ${e(ref.publication_number)} · ${e(ref.unit_id)}</h3>
  ${p(`位置：${ref.section}/${ref.paragraph_id}，Unicode ${ref.start}–${ref.end}；SHA256 ${ref.source_hash}`)}<blockquote>${e(ref.quote)}</blockquote></div>`).join('');
 const usage=r.usage_status==='reported'?`原路线生成：输入 ${r.usage.prompt_tokens}、输出 ${r.usage.completion_tokens}，合计 ${r.usage.total_tokens} tokens。`:'原路线模型用量未知，不能按0计算。';
 const body=section('一、本次问题与阅读摘要',p(s.need_context)+p(`本稿包含${d.summary.route_count}条候选路线；${d.summary.mandatory_conflict_count}条带有已记录的必须条件冲突，${d.summary.information_gap_count}条带有证据或条件缺口。数量不是适用性总评分。`)+p(d.scope_note))
  +section('二、企业条件与材料范围',`<ol>${s.conditions.map(c=>`<li>${e(c.text)} · ${e(requirement[c.requirement])} · ${e(c.category)}</li>`).join('')}</ol>`+p(`本次选择：${s.selected_ids.join('、')}。纳入${s.materials.length}件材料；各路线实际引用材料另列。`)+`<h3>排除材料</h3>${excluded}`)
  +section('三、候选技术路线',renderReadingOverview(aids)+(r.routes.length?r.routes.map(route=>routeHTML(route,aids)).join(''):p(`本次未形成候选路线：${r.no_route_reason}`)))
  +section('四、后续调研与人工备注',renderVerificationTasks(aids)+`<h3>本稿待补问题</h3>${list(r.open_questions)}<h3>独立人工备注</h3>${p(d.review_notes||'未填写。')}${d.notes_need_review?'<p class="warning">备注沿用自旧稿，仍需重新核对。</p>':''}`)
  +section('五、原文依据与来源范围',`<details class="brief-evidence"><summary>原文依据与来源范围（${r.reference_registry.length}条已采用引用，点击展开／收起）</summary><div class="brief-evidence-body">`+p('以下保留本次引用表中的原文单元；引用位置可核对，不等于模型解释正确。')+appendix+renderSourceReview(aids)+`<h3>纳入材料的取得信息</h3>${sources}</div></details>`)
  +section('六、生成记录与阅读说明',p(`简报整理时间：${d.created_at}；来源路线生成时间：${r.generated_at}。`)+p(`原路线模型：${r.model}；服务返回：${r.provider_response_model||'未报告'}。`)+p(usage)+p('本次简报为模板整理，新增模型调用0次；此前证据、条件对照和路线生成用量不重复计入。')+p(r.scope_note)+p('借鉴Sci2Pol面向目标读者组织科学信息、区分依据与启示的思想；未采用其代码、数据或模型权重。首版材料为专利，论文证据尚未综合纳入。'));
 return `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
 <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
 <title>产业技术简报</title><style>
 *{box-sizing:border-box}body{margin:0;background:#edf2ee;color:#18332b;font:15px/1.8 system-ui,"Microsoft YaHei",sans-serif;overflow-wrap:anywhere}main{max-width:980px;margin:24px auto;padding:32px;background:#fff}h1{font-size:30px;margin:0}h2{font-size:21px;border-bottom:2px solid #386c55;padding-bottom:8px;margin-top:32px}h3{font-size:18px}h4{font-size:16px;margin-bottom:6px}p,li,blockquote{white-space:pre-wrap}a{color:#27634d}.meta{color:#567063;font-size:13px}.notice,.warning{padding:12px;border-left:4px solid #ac7d36;background:#fff8e9}.route,.source,.reference{padding:14px;border:1px solid #d2dfd7;margin:16px 0}.condition{margin:12px 0;padding:10px;background:#f1f6f2}.check,.basis{margin:8px 0;padding:8px;border-left:3px solid #719483}blockquote{margin:10px 0;padding:12px;background:#f5f7f3}.reference:target{outline:2px solid #bc883c}ul,ol{padding-left:24px}
 @media(max-width:600px){main{margin:0;padding:16px}.route,.source,.reference{padding:10px}h1{font-size:25px}}
 .brief-evidence>summary{cursor:pointer;padding:12px 14px;border:1px solid #d2dfd7;border-radius:6px;background:#f1f6f2;font-weight:600;color:#27634d}.brief-evidence>summary:focus-visible{outline:2px solid #386c55;outline-offset:3px}
 .brief-table-wrap{overflow-x:auto}table{border-collapse:collapse;width:100%;table-layout:fixed;font-size:13px}th,td{border:1px solid #d2dfd7;padding:8px;text-align:left;vertical-align:top}th{background:#f1f6f2}td p{margin:6px 0}td ul{padding-left:16px}.review-hint{border-style:dashed}
 @media print{.brief-evidence::details-content{content-visibility:visible!important;display:block!important}.brief-evidence>.brief-evidence-body{display:block!important}.brief-evidence>summary{display:none}}
 @page{size:A4;margin:18mm}@media print{body{background:#fff;font-size:10.5pt;line-height:1.65}main{max-width:none;margin:0;padding:0}h1{font-size:22pt}h2{font-size:15pt}h3{font-size:12pt}h4{font-size:11pt}h1,h2,h3,h4{break-after:avoid}p,li,blockquote{orphans:2;widows:2}a{color:inherit;text-decoration:none}.route,.source,.reference,.condition{box-decoration-break:clone}.print-help{display:none}table{font-size:9pt}.brief-table-wrap{overflow:visible}thead{display:table-header-group}}
 </style></head><body><main><header><h1>${e(d.title)}</h1><p class="meta">产业技术需求助手 · 工作稿 · ${e(d.created_at)}</p>
 ${exported.stale?`<p class="warning">本简报已过期，保留的是旧快照：${e(exported.stale_reasons.join('；'))}</p>`:''}
 <p class="print-help meta">可使用浏览器“打印”选择“另存为PDF”。引用编号可点击跳到原文。</p></header>${body}</main></body></html>`;
}
