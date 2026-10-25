/** Deterministic publication of adopted mixed evidence; no network or model call. */
import {canonical,validateTechnicalAnalysis,validateTechnicalRoutes,freezeTechnical} from './technical-workspace-state.mjs';
import {deriveTechnicalQuality} from './technical-quality.mjs';
const SCHEMA='mixed-technical-brief/1.1',LEGACY_SCHEMA='mixed-technical-brief/1.0';
const SCOPE='本简报将已采用的论文与专利阅读、企业条件和候选路线按固定模板组织；编排不新增模型调用。引用核对只证明所附快照与引用文字自一致，不证明模型解释、原始材料完整性或工程可行性。应用推断、跨材料组合及验证建议均须后续核实。未获得内容与原文明示限制分别保留；不得把未提及当作反证。';
const same=(a,b)=>canonical(a)===canonical(b);
const clone=v=>JSON.parse(JSON.stringify(v));
const fail=m=>{throw Error(m);};
function summary(analyses,routes){return {paper_count:analyses.filter(a=>a.source_snapshot.kind==='paper').length,patent_count:analyses.filter(a=>a.source_snapshot.kind==='patent').length,route_count:routes.routes.length,excluded_count:routes.input_snapshot.excluded.length,condition_count:routes.input_snapshot.conditions.length,reference_count:routes.references.length};}
export function buildTechnicalBrief({need_context,conditions,analyses,routes,review_notes=''},nowISO=new Date().toISOString()){
 validateTechnicalRoutes(routes);analyses.forEach(validateTechnicalAnalysis);
 if(need_context!==routes.input_snapshot.need_context||!same(conditions,routes.input_snapshot.conditions)||!same(analyses,routes.input_snapshot.selected_analyses))fail('简报的需求、条件或已采用材料与路线冻结版本不同。');
 const brief={schema_version:SCHEMA,title:'产业技术简报',created_at:nowISO,need_context,conditions:clone(conditions),analyses:clone(analyses),routes_result:clone(routes),review_notes,summary:summary(analyses,routes),quality:deriveTechnicalQuality({analyses,routes}),new_api_calls:0,method:'deterministic_adopted_mixed_routes',scope_note:SCOPE};
 validateTechnicalBrief(brief);return freezeTechnical(brief);
}
export function validateTechnicalBrief(b){
 const keys=['schema_version','title','created_at','need_context','conditions','analyses','routes_result','review_notes','summary','new_api_calls','method','scope_note'];
 if(b?.schema_version===SCHEMA)keys.push('quality');
 if(!b||!same(Object.keys(b).sort(),keys.sort())||![SCHEMA,LEGACY_SCHEMA].includes(b.schema_version)||b.title!=='产业技术简报'||b.new_api_calls!==0||b.method!=='deterministic_adopted_mixed_routes'||b.scope_note!==SCOPE)fail('简报版本或字段无法核对。');
 if(typeof b.created_at!=='string'||!Number.isFinite(Date.parse(b.created_at))||typeof b.review_notes!=='string'||Array.from(b.review_notes).length>4000)fail('简报时间或人工备注无效。');
 validateTechnicalRoutes(b.routes_result);if(!Array.isArray(b.analyses))fail('简报材料无效。');b.analyses.forEach(validateTechnicalAnalysis);
 const s=b.routes_result.input_snapshot;if(b.need_context!==s.need_context||!same(b.conditions,s.conditions)||!same(b.analyses,s.selected_analyses)||!same(b.summary,summary(b.analyses,b.routes_result)))fail('简报冻结材料、条件或统计无法核对。');
 if(b.schema_version===SCHEMA&&!same(b.quality,deriveTechnicalQuality({analyses:b.analyses,routes:b.routes_result})))fail('简报派生质量信息与冻结材料不同。');return b;
}
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const names={paper:'论文',patent:'专利',full_text:'所附全文文字',abstract:'仅摘要',excerpt:'节选',mandatory:'必须满足',preference:'偏好',context:'背景',consistent:'条件一致（模型初读）',conflict:'条件冲突（模型初读）',insufficient:'信息不足',direct:'直接领域关联',indirect:'间接领域关联',unclear:'领域关联不明',unrelated:'明确不同领域'};
const bullets=values=>values.length?`<ul>${values.map(v=>`<li>${esc(v)}</li>`).join('')}</ul>`:'<p class="muted">本次未另列；不代表不存在。</p>';
const citeKey=c=>`${c.source_id}\u0000${c.unit_id}`;
function collection(rows,title){return `<h4>${title}</h4>${rows.length?rows.map(r=>`<p>${esc(r.text)}</p>${r.citations.map(c=>`<details><summary>${esc(c.source_id)} · ${esc(c.unit_id)} · 原文依据</summary><blockquote>${esc(c.quote)}</blockquote><small>${esc(c.paragraph_id)} · Unicode [${c.start}, ${c.end}) · SHA-256 ${esc(c.source_hash)}</small></details>`).join('')}`).join(''):'<p class="muted">本次未另列；不代表不存在。</p>'}`;}
function followUp(condition){
 const t=condition.text;
 if(/预算|万元|元|成本|费用/.test(t))return '向候选供应方取得设备、集成、软件及维护的分项报价；按本条预算原句核对总额。';
 if(/停机|小时|分钟|改造窗口/.test(t))return '列出安装、联调、回退与试运行工序，估算各项占时并确认可用窗口；当前没有现场排程依据。';
 if(/恢复|自愈|切换|秒/.test(t))return '先定义故障起点、业务恢复终点和测试负载，记录端到端时间与丢包；不能以链路切换时间代替业务恢复时间。';
 if(/PLC|网关|更换|现有设备|保留/.test(t))return '取得现场设备型号、固件、接口和协议清单，与候选机制逐项核对；当前不能据论文仿真推定兼容。';
 if(/本地|上传|出厂|数据|外网/.test(t))return '画出数据流向并核对实际部署、访问权限和外联行为；公开材料未说明本企业数据边界。';
 return '明确本条条件的核对方法、所需资料和责任人，再用现场记录或小规模试验确认。';
}
export function renderTechnicalBrief(value){
 const b=validateTechnicalBrief(value),r=b.routes_result,q=deriveTechnicalQuality({analyses:b.analyses,routes:r}),registry=new Map(r.references.map(c=>[citeKey(c),c.reference_id]));
 const readiness=route=>{const v=q.readiness.routes.find(v=>v.route_id===route.route_id),m=v.mandatory;return `<div class="notice"><b>必须条件${m.total}条：冲突${m.conflict}条；信息不足${m.insufficient}条；初步一致${m.consistent}条（模型初读，未验证）。</b><p>按每条条件统计；多材料中有冲突优先标冲突，其次信息不足。一致不证明工程可行。</p>${v.conditions.length?`<ul>${v.conditions.map(c=>`<li>${esc(c.condition.text)}：${names[c.status]}</li>`).join('')}</ul>`:'<p>本次没有标为必须的条件，不表示已具备实施条件。</p>'}</div>`;};
 const qualityHTML=`<section><h3>程序复核提示（未作语义验证）</h3><p class="notice">${esc(q.scope_note)}</p>${q.flags.length?`<details><summary>查看${q.flags.length}条待核对提示（可误报或漏报）</summary><ul>${q.flags.map(f=>`<li><b>${esc(f.source_id||f.route_id)} · ${esc(f.path)}</b><p>${esc(f.text)}</p><p>${esc(f.message)}</p><small>所选原文单元：${f.citation_unit_ids.map(esc).join('、')||'无'}${f.coverage?` · 取得范围：${names[f.coverage]}`:''}</small></li>`).join('')}</ul></details>`:'<p>本次规则未提示问题；不能据此判断解释正确或条件满足。</p>'}</section>`;
 const links=cs=>cs.map(c=>registry.has(citeKey(c))?`<a href="#ref-${registry.get(citeKey(c))}">[${esc(registry.get(citeKey(c)))}]</a>`:'').join(' ');
 const matrix=route=>`<table><thead><tr><th>完整企业条件</th><th>要求</th><th>逐材料初读与待补项</th></tr></thead><tbody>${route.condition_comparisons.map(c=>`<tr><td>${esc(c.condition.text)}</td><td>${names[c.condition.requirement]}</td><td>${c.comparisons.map(v=>`<p><b>${names[v.kind]} ${esc(v.source_id)}：${names[v.status]}</b><br>${esc(v.explanation)} ${links(v.citations)}${v.follow_up_question?`<br>待补：${esc(v.follow_up_question)}`:''}</p>`).join('')}</td></tr>`).join('')}</tbody></table>`;
 const routes=r.routes.map(route=>`<article><h3>${esc(route.route_id)} · ${esc(route.title)}</h3><p><b>针对：</b>${esc(route.target_problem)}</p><p class="notice">${route.kind==='cross_source_inference'?'跨材料应用推断':'应用推断'}；${route.mandatory_conflict?'存在必须条件冲突，不能据此直接实施。':route.has_information_gap?'仍有信息缺口，尚不能认定满足企业要求。':'仍须现场验证，条件初读不构成实施确认。'}</p><p>${esc(route.proposal)}</p>${readiness(route)}<h4>原文支持的技术依据</h4>${route.technical_basis.map(p=>`<p>${esc(p.text)} ${links(p.citations)}</p>`).join('')}<details><summary>查看完整企业条件（${route.condition_comparisons.length}条）</summary>${matrix(route)}</details><h4>待确认假设</h4>${bullets(route.assumptions)}<h4>证据缺口</h4>${bullets(route.gaps)}<h4>模型提出的验证步骤（尚未执行）</h4>${bullets(route.verification_steps)}</article>`).join('');
 const sources=b.analyses.map(a=>{const s=a.source_snapshot;return `<details><summary>${names[s.kind]} · ${esc(s.source_id)} · ${esc(s.title)} · ${names[s.coverage]}</summary><p>${names[a.relevance.level]}：${esc(a.relevance.text)}</p><p>取得范围：${names[s.coverage]}；${s.coverage==='abstract'?'未取得正文，不得据摘要宣称完整限制已查清。':s.coverage==='excerpt'?'未取得部分不作为原文缺陷或不存在的证据。':'仅分析所附文字；图像、PDF及数学排版完整性未核验。'}</p><p><a href="${esc(s.origin_url)}">原始来源</a> · ${esc(s.provider)} · ${esc(s.retrieved_at)}</p><p class="hash">SHA-256 ${esc(s.source_hash)}</p>${collection(a.technical_points,'原文明示技术要点')}${collection(a.limitations,'原文明示技术局限')}${collection(a.inferences,'应用推断（待验证）')}<h4>系统未取得内容 / 待补问题</h4>${bullets(a.open_questions)}<details><summary>展开本次附入原文（${s.paragraphs.length}段）</summary>${s.paragraphs.map(p=>`<h5>${esc(p.id)}</h5><pre>${esc(p.text)}</pre>`).join('')}</details></details>`;}).join('');
 const appendix=r.references.map(c=>`<details id="ref-${esc(c.reference_id)}"><summary>${esc(c.reference_id)} · ${names[c.kind]} ${esc(c.source_id)} · ${esc(c.unit_id)}</summary><p>取得范围：${names[c.coverage]}；位置：${esc(c.paragraph_id)}，Unicode [${c.start}, ${c.end})</p><p class="hash">SHA-256 ${esc(c.source_hash)}</p><blockquote>${esc(c.quote)}</blockquote></details>`).join('');
 return `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><title>产业技术简报</title><style>
:root{color-scheme:light;--brief-primary:#2563eb;--brief-ink:#10213b;--brief-text:#1e293b;--brief-muted:#53657f;--brief-border:#dfe7f2;--brief-ground:#f6f8fc;--brief-soft:#f2f6fd}
*{box-sizing:border-box}
body{font:16px/1.85 'PingFang SC','Microsoft YaHei','Noto Sans CJK SC',system-ui,sans-serif;color:var(--brief-text);background:var(--brief-ground);margin:0;-webkit-text-size-adjust:100%;text-size-adjust:100%}
main{max-width:1100px;margin:32px auto;padding:36px;background:#fff;border:1px solid var(--brief-border);border-radius:16px}
h1,h2,h3,h4,h5{color:var(--brief-ink);line-height:1.5;overflow-wrap:anywhere}
h1{font-size:30px;letter-spacing:-.4px;margin:0 0 16px}
h2{font-size:22px;margin-top:36px;border-bottom:1px solid var(--brief-border);padding-bottom:12px}
h3{font-size:19px;margin-top:24px}
h4{font-size:16px;margin-top:22px}
h5{font-size:15px}
p,li{overflow-wrap:anywhere}
article,details,.notice{background:#fff;border:1px solid var(--brief-border);border-radius:12px;padding:18px;margin:16px 0}
article{padding:22px}
summary{cursor:pointer;font-weight:600;overflow-wrap:anywhere;padding:3px 0;min-height:28px;color:var(--brief-ink)}
summary::marker{color:var(--brief-primary)}
details[open]>summary{margin-bottom:12px}
details:target{outline:3px solid var(--brief-primary);outline-offset:3px;scroll-margin-top:20px}
details:has(:target){outline:2px solid var(--brief-primary);outline-offset:3px}
details:target> :not(summary){display:block}
details:target::details-content{content-visibility:visible!important;display:block!important}
blockquote{background:var(--brief-soft);border-left:3px solid var(--brief-primary);border-radius:0 8px 8px 0;padding:16px;margin:16px 0;white-space:pre-wrap;overflow-wrap:anywhere}
pre{white-space:pre-wrap;word-break:break-word;font:inherit;background:var(--brief-soft);padding:14px;border-radius:8px}
.hash,small,.muted{font-size:13px;line-height:1.75;color:var(--brief-muted);overflow-wrap:anywhere}
table{width:100%;border-collapse:collapse;table-layout:fixed;font-variant-numeric:tabular-nums;font-size:15px;line-height:1.75}
th,td{padding:12px;border:1px solid var(--brief-border);text-align:left;vertical-align:top;overflow-wrap:anywhere}
th{background:#eef4fd;color:var(--brief-ink);font-weight:600}
a{color:var(--brief-primary);text-underline-offset:3px;overflow-wrap:anywhere}
a:focus-visible,summary:focus-visible{outline:3px solid var(--brief-primary);outline-offset:3px;border-radius:4px}
li{margin:8px 0}
.notice{background:#f7faff;border-left:4px solid var(--brief-primary);color:#344b6c}
@media(max-width:600px){main{margin:0;padding:18px 16px;border:0;border-radius:0}h1{font-size:26px}h2{font-size:20px;margin-top:30px}h3{font-size:18px}article,details,.notice{padding:14px}table{font-size:14px}th,td{padding:8px}blockquote{padding:14px}summary{min-height:36px}}
@media print{details::details-content{content-visibility:visible!important;display:block!important}body{background:white;font-size:11px}main{margin:0;padding:0;max-width:none;border:0;border-radius:0}details> :not(summary){display:block!important}details{break-inside:auto}h2,h3,summary{break-after:avoid}article{break-inside:auto}a{color:inherit;text-decoration:none}pre{font-size:9px}}
</style></head><body><main><h1>产业技术简报</h1><p>生成时间：${esc(b.created_at)} · 论文${b.summary.paper_count}份 · 专利${b.summary.patent_count}份 · 候选路线${b.summary.route_count}条</p><p class="notice">${esc(b.scope_note)}</p><h2>一、企业问题与阅读提示</h2><p>${esc(b.need_context)}</p><p>先阅读路线对照，再检查必须条件与后续取证；点击引用编号可定位折叠原文。候选顺序仅是模型组织顺序，不是已验证的优劣排名。</p><h2>二、候选路线对照</h2>${r.routes.length?`<table><thead><tr><th>候选路线</th><th>纳入材料</th><th>当前决策状态</th></tr></thead><tbody>${r.routes.map(v=>`<tr><td>${esc(v.title)}</td><td>${v.source_ids.map(esc).join('<br>')}</td><td>${v.mandatory_conflict?'必须条件存在冲突':v.has_information_gap?'证据不足，待补条件':'待现场核实'}；应用推断</td></tr>`).join('')}</tbody></table>`:`<p>没有形成候选路线：${esc(r.no_route_reason)}</p>`}${routes}<h2>三、完整企业条件与后续取证</h2><p>以下是按已确认条件生成的工作清单，不声称已完成检测，也不替代领域专家。</p><table><thead><tr><th>原始条件</th><th>要求</th><th>建议取得的下一份依据</th></tr></thead><tbody>${b.conditions.map(c=>`<tr><td>${esc(c.text)}</td><td>${names[c.requirement]}</td><td>${esc(followUp(c))}</td></tr>`).join('')}</tbody></table><h3>路线待补问题</h3>${bullets(r.open_questions)}${qualityHTML}<h2>四、材料范围与技术初读</h2><p>原文明示局限、系统未取得内容、应用推断和待验证问题分别保存。下面各论文与专利默认折叠。</p>${sources}${r.input_snapshot.excluded.map(s=>`<p class="notice">明确排除${names[s.kind]} ${esc(s.source_id)}：${esc(s.reason)}</p>`).join('')}<h2>五、原文依据与来源范围</h2><p>引用由程序按原文单元编号逐字复制。文字来源自一致不等于解释成立；附录默认折叠，打印时全部展开。</p>${appendix}<h2>六、人工核对与生成记录</h2><p>${b.review_notes?esc(b.review_notes):'尚无人工复核记录；采用仅表示选作工作材料。'}</p><p>本次简报编排新增API调用：0。阅读和路线此前的模型调用：</p><ul>${[...b.analyses.map(a=>({name:`${names[a.source_snapshot.kind]} ${a.source_snapshot.source_id}`,v:a})),{name:'混合路线',v:r}].map(({name,v})=>`<li>${esc(name)} · ${esc(v.model)} / 响应模型 ${esc(v.provider_response_model)} · ${esc(v.generated_at)} · ${v.usage?`输入${v.usage.prompt_tokens} / 输出${v.usage.completion_tokens} tokens`:'用量未报告'}</li>`).join('')}</ul><p class="muted">方法借鉴 Sci2Pol 将科研证据组织成面向使用者的结构化简报；本模块是项目自行编写的模板，没有调用 Sci2Pol 模型或复制其代码。模型能力、引用核对、企业适用性与工程效果分别评估。</p></main></body></html>`;
}
