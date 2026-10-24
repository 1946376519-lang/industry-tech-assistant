const e=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const items=values=>values.length?`<ul>${values.map(v=>`<li>${e(v)}</li>`).join('')}</ul>`:'<p>未另列；不代表已经验证。</p>';
const table=(headers,rows)=>`<div class="brief-table-wrap"><table><thead><tr>${headers.map(h=>`<th scope="col">${e(h)}</th>`).join('')}</tr></thead><tbody>${rows.join('')}</tbody></table></div>`;

export function renderReadingOverview(aids){
 const rows=aids.route_comparison.map(row=>`<tr><th scope="row">${e(row.route_id)} · ${e(row.title)}</th><td>${e(row.target_problem)}<p>来源：${e(row.source_ids.join('、'))}</p></td><td>${items(row.mandatory_conflicts.map(c=>`${c.text}（${c.source_ids.join('、')}）`))}</td><td>${items(row.unknown_conditions.map(c=>c.text))}</td><td>${items(row.assumptions)}</td></tr>`);
 return `<h3>路线横向对照</h3><p>${e(aids.material_coverage.statement)}</p><p class="notice">${e(aids.scope_note)}</p>`+
 (rows.length?table(['路线','对应问题与来源','已记录的必须条件冲突','信息不足的条件','应用假设'],rows):'<p>本次没有候选路线，不生成路线比较。</p>');
}
export function renderVerificationTasks(aids){
 const groups=aids.route_comparison.map(route=>{
  const rows=aids.verification_tasks.filter(t=>t.route_id===route.route_id).map(task=>`<tr><td>${e(task.priority)}<p>${e(task.question)}</p></td><td>${e(task.information_needed)}${items(task.recorded_questions)}</td><td>${e(task.acquisition_method)}</td><td>${task.criterion_original?e(task.criterion_original):'尚无明确判定标准；先明确所需信息和可检验口径。'}<p>${e(task.status)}</p></td></tr>`);
  return `<h4>${e(route.route_id)} · ${e(route.title)}</h4>`+table(['待核对问题','需要取得的信息','建议获取方式','原始判断依据／执行状态'],rows);
 });
 return '<h3>后续取证工作表</h3><p>由程序按原企业条件和旧稿缺口整理的工作建议，尚未执行；未重新判定旧模型结论。不把模型原有验证建议与缺口按序号强行配对。</p>'+ (groups.join('')||'<p>未形成候选路线，请先补充有效证据。</p>');
}
export function renderReviewLinks(aids,routeId){
 const rows=aids.source_rechecks.filter(q=>q.route_id===routeId&&q.hints.length);
 return '<h4>原文回查线索（非已采用技术依据）</h4>'+(rows.length?`<ul>${rows.map(row=>`<li>${e(row.query)} · ${row.hints.map(h=>`<a href="#${e(h.review_id)}">[${e(h.publication_number)} · ${e(h.unit_id)}]</a>`).join(' ')}</li>`).join('')}</ul>`:'<p>词片检索未找到足够线索；不代表原文没有相关信息。</p>');
}
export function renderSourceReview(aids){
 const reviews=aids.source_rechecks.filter(q=>q.hints.length);
 return '<h3>原文回查线索（尚未核定，非已采用技术依据）</h3><p>下面是从本次已取得的同路线原文中自动找到的候选，尚未确认能否填补缺口；不进入上方已采用引用表。须核对原文含义与适用范围。</p>'+ (reviews.length?reviews.map(row=>`<section><h4>${e(row.route_id)} · ${e(row.query)}</h4><p>${e(row.note)}</p>${row.hints.map(h=>`<div class="reference review-hint" id="${e(h.review_id)}"><strong>${e(h.publication_number)} · ${e(h.unit_id)}</strong><p>位置：${e(h.section)}/${e(h.paragraph_id)}，Unicode ${e(h.start)}–${e(h.end)}；SHA256 ${e(h.source_hash)}</p><p>定位方式：${h.method==='adjacent_formula'?'命中句后的相邻公式（共享符号）':'词片相近（非语义核验）'}</p><blockquote>${e(h.quote)}</blockquote></div>`).join('')}</section>`).join(''):'<p>本次未找到可列出的回查线索。</p>');
}
