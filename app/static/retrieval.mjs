import {createRetrievalState, syncDemand, knownDemand, editInput, applySearchPlan, validateInputs,
  beginSearch, acceptSearch, failSearch, cancelSearch, isRecordStale, papersForGroup, buildRetrievalExport, useSearchTopic} from './retrieval-state.mjs';
import {beginPaperRecovery,acceptPaperRecoveryBatch,finishPaperRecovery,diagnosePaperRecord,paperSourceCooldown,validatePaperRecoveryRecord} from './paper-recovery.mjs';
import {createStreamState, applyStreamEvent, interruptedRecord, readSearchResponse, stopText} from './retrieval-stream.mjs';
import {createResultDisclosures} from './result-disclosure.mjs';
import {validateStateFields, projectObject, projectArray, projectText} from './project-validation.mjs';
import {diagnoseRankingLanguages} from './ranking-language.mjs';

const $ = id => document.getElementById(id);
const node = (tag, text, className) => {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
};
const ABSTRACT_LABELS = {missing: '来源未提供摘要', empty: '来源摘要为空', invalid_index: '摘要索引无法可靠重建', too_large: '摘要超过可处理上限'};
const REASON_LABELS = {...ABSTRACT_LABELS, available: '摘要可用，但本次未完成重排',
  missing_abstract: '缺少可用摘要', no_abstract: '缺少可用摘要', no_abstracts: '候选均没有可用摘要',
  no_candidates: '本次没有有效候选', not_ready: '本地 BGE 服务未就绪', busy: '本地 BGE 正在处理其他任务',
  query_too_long: '匹配需求超过模型 token 上限，请缩短后再检索', timeout: '本地重排超时',
  out_of_memory: '本地模型显存不足', inference_failed: '本地模型评分失败',
  invalid_response: '本地重排结果未通过完整性检查', invalid_input: '本地重排输入未通过校验'};
Object.assign(REASON_LABELS,{not_run:'尚未进入评分',user_stopped:'用户已停止',connection_lost:'连接中断',time_limit:'达到本次运行时限'});
const reasonText = value => REASON_LABELS[value] || '本次未完成重排，详情见完整检索记录';
const beijingTime = value => Number.isFinite(Date.parse(value))
  ? new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',dateStyle:'medium',timeStyle:'medium',hour12:false}).format(new Date(value))+'（北京时间）'
  : '时间未报告';

function sourceLinks(paper) {
  const links = [];
  const match = /^(?:https:\/\/openalex\.org\/)?(W\d+)$/i.exec(paper.id || '');
  if (match) links.push(['OpenAlex 记录', `https://openalex.org/${match[1].toUpperCase()}`]);
  const doi = /^(?:https:\/\/doi\.org\/)?(10\.\d{4,9}\/[^\s<>]+)$/i.exec(paper.doi || '');
  if (doi) {
    try {
      const path = doi[1].split('/').map(part => encodeURIComponent(decodeURIComponent(part))).join('/');
      links.push(['DOI 原文入口', `https://doi.org/${path}`]);
    } catch { /* Malformed percent escapes do not produce a source link. */ }
  }
  return links;
}

function paperCard(paper, record, locked=false) {
  const article = node('article', undefined, 'paper-card');
  article.dataset.paperId = paper.id;
  const head = node('div', undefined, 'paper-heading');
  head.append(node('h4', paper.title, 'paper-title'));
  if (typeof paper.score === 'number') head.append(node('span', `展示分 ${paper.score.toFixed(4)}`, 'paper-score'));
  else head.append(node('span', '未评分', 'badge'));
  article.append(head);
  article.append(node('p', [paper.year || '年份未提供', (paper.authors || []).join('、') || '作者未提供', paper.venue || '发表来源未提供'].join(' · '), 'paper-meta'));
  const links = node('div', undefined, 'paper-links');
  for (const [label, href] of sourceLinks(paper)) {
    const link = node('a', label); link.href = href; link.target = '_blank'; link.rel = 'noopener noreferrer'; links.append(link);
  }
  article.append(links);
  if (paper.abstract_status !== 'available' || !paper.abstract) {
    article.append(node('p', `${ABSTRACT_LABELS[paper.abstract_status] || '缺少可用摘要'}。未评分不代表不相关。`, 'paper-warning'));
  }
  if (paper.display_group === 'unscored') article.append(node('p', `未评分原因：${reasonText(paper.unscored_reason || record.rerank.error?.code || record.rerank.reason)}`, 'paper-warning'));
  if (paper.truncated) article.append(node('p', '评分仅使用标题与摘要的部分内容；下方原始摘要仍完整保留。', 'paper-warning'));
  if (paper.abstract) {
    const details = node('details', undefined, 'abstract-details');
    details.append(node('summary', '查看完整原始摘要'), node('p', paper.abstract, 'paper-abstract')); article.append(details);
  }
  const scoring = node('details', undefined, 'score-details');
  scoring.append(node('summary', '来源与评分详情'));
  const lines = [`数据库原始名次：${paper.original_rank}`, `BGE 名次：${paper.rerank_rank ?? '未评分'}`];
  if (paper.raw_score !== null && paper.raw_score !== undefined) lines.push(`原始模型分（logit）：${paper.raw_score}`, `未舍入展示分：${paper.score}`);
  lines.push(`展示转换：${record.score_transform}`, `分组：${paper.display_group}`);
  if (paper.tokens_before !== null && paper.tokens_before !== undefined) lines.push(`模型输入 token：${paper.tokens_before} → ${paper.tokens_after}`, `材料截断：${paper.truncated ? '是' : '否'}`);
  scoring.append(node('p', lines.join('\n'), 'score-metadata'));
  if (paper.passage_used) scoring.append(node('p', '评分采用片段', 'detail-label'), node('p', paper.passage_used, 'paper-abstract'));
  article.append(scoring);
  const select=node('button',paper.abstract?'加入联合分析（仅摘要）':'加入联合分析并补充正文','secondary');select.type='button';select.dataset.technicalSource='paper';
  select.disabled=locked;
  select.addEventListener('click',()=>document.dispatchEvent(new CustomEvent('technical-source-selected',{detail:{kind:'paper',source_id:paper.id,title:paper.title,
    origin_url:sourceLinks(paper)[0]?.[1]||'',provider:record.provider,retrieved_at:record.retrieved_at,coverage:'abstract',paragraphs:paper.abstract?[{id:'abstract',text:paper.abstract}]:[]}})));
  article.append(node('p','技术分析当前仅采用来源摘要；可选择后补充原文，不能视作已读全文。','help'),select);
  return article;
}

async function requestJSON(url, body, signal) {
  const response = await fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body), signal});
  let result;
  try { result = await response.json(); } catch { throw new Error('本地服务返回了无法读取的结果，请稍后再试。'); }
    if (!response.ok) throw Object.assign(new Error(result.error?.message || '请求失败，请核对输入后再试。'),{code:result.error?.code,diagnostics:result.error?.diagnostics});
  return result;
}

export function initRetrieval({getDraft, isBusy, setBusy}) {
  let state = createRetrievalState(getDraft());
  let configured = false;
  let locked = false;
  let action = null;
  let operationId = 0;
  let recommendedLimit = 10;
  let supplementaryLimit = 50;
  let unscoredLimit = 50;
  let belowThresholdLimit = 50;
  let activeSearch = null;
  // A validated stream checkpoint is view-only until completion or interruption commits it.
  let previewRecord = null;
  let shownRecord = null;
  let sourceState = {state:'unknown',checked_at_ms:Date.now()};
  let sourceStatusEpoch = 0;
  let sourceTimer = null;
  const resultDisclosures=createResultDisclosures();

  function message(id, text, kind = '') {
    $(id).textContent = text; $(id).className = `status ${kind}`;
  }

  function setLocked(value) {
    locked = value;
    $('retrieval-fields').disabled = value;
    $('generate-search-plan').disabled = value || !configured;
    $('search-papers').disabled = value || paperSourceCooldown(sourceState).blocked;
    $('search-papers').setAttribute('aria-busy', String(action === 'search'));
    $('generate-search-plan').setAttribute('aria-busy', String(action === 'plan'));
    $('download-retrieval').disabled = !state.record || Boolean(previewRecord);
    $('stop-search').hidden = !['search','rerank'].includes(action);
    $('stop-search').disabled = !['search','rerank'].includes(action);
    $('stop-search').textContent = action === 'rerank' ? '停止本地重排并保留新分' : '停止并保留已获取结果';
    $('paper-source-refresh').disabled = value;
    refreshRecoveryControls();
    for(const button of $('retrieval-results').querySelectorAll('[data-technical-source]'))button.disabled=value;
  }

  function refreshRecoveryControls() {
    const d=diagnosePaperRecord(state.record),invalidTopic=!state.ranking_query.trim()||Array.from(state.ranking_query.trim()).length>600;
    $('rerank-existing').disabled=locked||isBusy()||!d.eligible||invalidTopic;
    $('rerank-existing').setAttribute('aria-busy',String(action==='rerank'));
    $('use-search-topic').disabled=locked||isBusy()||!state.query.trim();
    for(const control of $('retrieval-results').querySelectorAll('[data-paper-recovery]'))control.disabled=locked||isBusy()||
      (control.dataset.paperRecovery==='rerank'&&(!d.eligible||invalidTopic));
  }

  function renderSourceStatus() {
    clearTimeout(sourceTimer);
    const cooldown=paperSourceCooldown(sourceState),labels={unknown:'尚无已验证的来源状态',ready:'最近访问正常',rate_limited:'文献库正在限流',budget_exhausted:'文献库预算已耗尽',unavailable:'文献库暂不可用'};
    const until=cooldown.until?`恢复时间：${beijingTime(new Date(cooldown.until).toISOString())}。`:'';
    const expired=cooldown.until&&cooldown.until<=Date.now()?'已到可重试时间，实际状态以主动请求后的返回为准。':'';
    const key=sourceState.api_key_configured===true?'已配置独立 OpenAlex key。':sourceState.api_key_configured===false?'未配置独立 OpenAlex key，当前使用共享访问额度；可由管理员配置个人额度，不要在页面填写密钥。':'';
    $('paper-source-status').textContent=`${labels[cooldown.state]}。${sourceState.message||''} ${until}${expired}${key}已有候选仍可仅用本地 BGE 重排，不调用文献库或 DeepSeek。`;
    $('search-papers').disabled=locked||cooldown.blocked;
    if(cooldown.blocked&&cooldown.until)sourceTimer=setTimeout(renderSourceStatus,Math.min(Math.max(1,cooldown.until-Date.now()+50),2147483647));
  }

  async function refreshSourceStatus() {
    const epoch=++sourceStatusEpoch;
    try {
      const response=await fetch('/api/paper-source-status');
      if(!response.ok)throw Error();
      const result=await response.json();
      if(epoch!==sourceStatusEpoch)return;
      sourceState={state:result.state,api_key_configured:result.api_key_configured,message:typeof result.message==='string'?result.message:'',
        retry_after_seconds:result.retry_after_seconds,resets_at:result.resets_at,last_checked_at:result.last_checked_at,checked_at_ms:Date.now()};
    } catch {
      if(epoch!==sourceStatusEpoch)return;
      // A failed local status refresh must not erase an active, known cooldown.
      if(!paperSourceCooldown(sourceState).blocked)sourceState={state:'unknown',checked_at_ms:Date.now(),message:'本地来源状态暂不可读取。'};
    }
    renderSourceStatus();
  }

  function resetTopic() {
    if(locked||isBusy())return;
    state=useSearchTopic(state);renderInputs();
    message('retrieval-status','已使用当前检索主题；旧评分保留，点击“仅重排已有论文”才会更新分数。');
  }

  function sourceFailure(failure) {
    if(!['openalex_budget_exhausted','openalex_rate_limited'].includes(failure.code))return;
    sourceStatusEpoch++;
    sourceState={...sourceState,state:failure.code==='openalex_budget_exhausted'?'budget_exhausted':'rate_limited',
      message:failure.message,retry_after_seconds:failure.diagnostics?.retry_after_seconds,
      resets_at:failure.diagnostics?.resets_at,checked_at_ms:Date.now()};
    renderSourceStatus();
  }

  function renderInputs() {
    if ($('search-query').value !== state.query) $('search-query').value = state.query;
    if ($('ranking-query').value !== state.ranking_query) $('ranking-query').value = state.ranking_query;
    const queryLength = Array.from(state.query.trim()).length;
    const rankingLength = Array.from(state.ranking_query.trim()).length;
    $('query-count').textContent = `${queryLength} / 200 字符`;
    $('ranking-count').textContent = `${rankingLength} / 600 字符`;
    $('search-query').setAttribute('aria-invalid', String(queryLength > 200));
    $('ranking-query').setAttribute('aria-invalid', String(rankingLength > 600));
    $('ranking-limit').hidden = rankingLength <= 600;
    $('ranking-review').hidden = !state.ranking_review_needed;
    $('plan-review').hidden = !state.plan_review_needed;
    $('ranking-topic-review').hidden = !(state.query.trim()&&state.ranking_query_origin==='default'&&state.ranking_query.trim()!==state.query.trim())&&
      !(state.record&&state.record.ranking_query!==state.ranking_query.trim());
    refreshRecoveryControls();
    renderResultIdentity();
  }

  function renderPlan() {
    const plan = state.original_search_plan;
    $('search-plan-details').hidden = !plan;
    if (!plan) return;
    $('plan-explanation').textContent = plan.explanation_zh;
    $('plan-terms').replaceChildren(...(plan.terms || []).map(term => node('li', `${term.zh} · ${term.en}`)));
    $('plan-metadata').textContent = `原始建议 · ${plan.model} · ${plan.generated_at}。实际检索采用上方当前可见的检索词。`;
  }

  function renderResultIdentity() {
    const record = previewRecord || state.record;
    if (!record) return;
    $('result-heading').textContent = previewRecord ? action==='rerank'?'已有论文本地重排中（实时预览）':'本次检索进行中（实时预览）' : record.local_rerank?'已有论文本地重排结果':isRecordStale(state) ? '上次检索结果' : '本次检索结果';
    $('result-basis').textContent = `${record.provider} · ${beijingTime(record.retrieved_at)} · 原来源检索词：${record.query}`;
    $('result-query-snapshot').textContent = `${beijingTime(record.retrieved_at)}\n${record.query}`;
    $('result-ranking-query').textContent = record.ranking_query;
    $('result-demand-snapshot').textContent = JSON.stringify(record.demand_snapshot, null, 2);
    $('paper-recovery-query-note').hidden=state.query.trim()===record.query&&(!record.local_rerank||record.local_rerank.current_query===record.query);
    $('paper-recovery-query-note').textContent=`当前检索词输入未向文献库执行；本地重排仍复用原查询“${record.query}”于 ${record.retrieved_at} 取得的候选。新的检索词不会改写材料来源。`;
  }

  function renderGroup(group, orderId, listId, limit = null) {
    const record = previewRecord || state.record;
    let papers = papersForGroup(record.papers, group, orderId ? $(orderId).value : 'original');
    if (limit !== null) papers = papers.slice(0, limit);
    $(listId).replaceChildren(...papers.map(paper => resultDisclosures.wrap(paperCard(paper, record,Boolean(previewRecord)||locked||isBusy()),
      {key:paper.id,identity:`${paper.year||'年份未提供'} · 点击标题展开／收起详情`})));
    if (!papers.length) {
      if (group === 'recommended' && record.papers.length) {
        const alternatives = [
          ['supplementary', '补充', 'supplementary-section'],
          ['unscored', '未评分', 'unscored-section'],
          ['below_threshold', '低分', 'below-threshold-section'],
        ].map(([key, label, target]) => ({label, target, count: papersForGroup(record.papers, key).length}));
        $(listId).append(node('p', `本批候选中暂无推荐区论文。已获取 ${record.papers.length} 篇：${alternatives.map(item => `${item.label} ${item.count} 篇`).join('，')}。可查看下方保留的材料与真实评分，再核对匹配主题和企业条件。`, 'empty-result'));
        const actions = node('div', undefined, 'button-row');
        for (const item of alternatives.filter(item => item.count)) {
          const button = node('button', `查看${item.label}候选（${item.count}）`, 'secondary');
          button.type = 'button';
          button.addEventListener('click', () => {
            const target = $(item.target);
            if (target.tagName === 'DETAILS') target.open = true;
            target.scrollIntoView({block: 'start'});
            target.querySelector('summary')?.focus({preventScroll: true});
          });
          actions.append(button);
        }
        $(listId).append(actions);
        const reset=node('button','使用当前检索主题','secondary');reset.type='button';reset.dataset.paperRecovery='topic';reset.disabled=locked||isBusy()||!state.query.trim();reset.addEventListener('click',resetTopic);
        const rerank=node('button','仅重排已有论文','secondary');rerank.type='button';rerank.dataset.paperRecovery='rerank';rerank.disabled=locked||isBusy()||!diagnosePaperRecord(record).eligible;rerank.addEventListener('click',rerankExisting);
        actions.append(reset,rerank);
      } else {
        const emptyText = record.reported_total === 0 && record.upstream_count === 0
          ? '数据库未返回候选，BGE尚无材料可评分。请核对检索词，先围绕核心技术主题组织检索；企业目标与限制条件保留在需求卡中。修改后由你主动再次检索。'
          : '本次未取得有效候选，BGE尚无有效材料可评分。请核对来源统计与检索词，不能据此判断没有相关研究。';
        $(listId).append(node('p', group === 'recommended' ? emptyText : '本组暂无候选。', 'empty-result'));
      }
    }
  }

  function renderBgeStatus(record) {
    const rerank = record.rerank;
    if(record.local_rerank){
      const local=record.local_rerank;
      $('bge-status').textContent=`BGE 本地重排${local.status==='succeeded'?'完成':local.status==='stopped'?'已停止':'未完成'} · 已评分 ${local.scored_count} 篇`;
      $('bge-note').textContent=local.status==='succeeded'?'仅重排已有候选成功，未重新获取材料或调用 DeepSeek。':rerank.error?.message||'已校验的新分与未评分候选均已保留。';return;
    }
    const interrupted = record.coverage?.operation_complete === false && record.coverage.operation_stop_reason;
    if (interrupted) {
      const scoredCount = record.coverage.scored_count ?? record.papers.filter(paper => Number.isFinite(paper.raw_score)).length;
      $('bge-status').textContent = `BGE 本次评分${interrupted === 'connection_lost' ? '已中断' : '已停止'} · 已评分 ${scoredCount} 篇`;
      $('bge-note').textContent = `${stopText(interrupted)}，保留 ${scoredCount} 篇评分及 ${record.papers.length} 篇候选；未完成部分仍可核对。`;
      return;
    }
    if (rerank.status === 'succeeded') {
      $('bge-status').textContent = 'BGE 本次重排成功';
      $('bge-note').textContent = '本次重排成功，实际模型与运行信息已保存在结果详情和检索记录中。';
    } else if (rerank.status === 'partial') {
      $('bge-status').textContent = 'BGE 部分评分已保留';
      $('bge-note').textContent = rerank.error?.message || '已校验的评分保留，其余候选未评分。';
    } else if (rerank.status === 'unavailable' || rerank.status === 'failed') {
      $('bge-status').textContent = 'BGE 本次未完成重排';
      $('bge-note').textContent = `本次候选已保留：${rerank.error?.message || reasonText(rerank.error?.code || rerank.reason)}。`;
    } else {
      $('bge-status').textContent = 'BGE 本次未运行';
      $('bge-note').textContent = `本次无须重排：${reasonText(rerank.reason)}。`;
    }
  }

  function renderResults() {
    resultDisclosures.remember($('retrieval-results'));
    const record = previewRecord || state.record;
    $('retrieval-results').hidden = !record;
    $('download-retrieval').disabled = !record || Boolean(previewRecord);
    refreshRecoveryControls();
    if (!record) return;
    if (shownRecord !== record) {
      recommendedLimit = 10; supplementaryLimit = 50; unscoredLimit = 50; belowThresholdLimit=50; shownRecord = record;
      $('recommended-order').value = 'bge'; $('supplementary-order').value = 'bge';
      $('supplementary-section').open = false;
      $('rerank-runtime-details').open = false;
      if($('below-threshold-section'))$('below-threshold-section').open=false;
    }
    const papers = record.papers;
    const count = group => papers.filter(paper => paper.display_group === group).length;
    const withAbstract = papers.filter(paper => paper.abstract_status === 'available' && paper.abstract).length;
    $('retrieval-summary').textContent = papers.length
      ? `本次获得 ${papers.length} 篇有效候选（数据库报告命中 ${record.reported_total ?? '未知'} 条）；${withAbstract} 篇有可用摘要，${papers.length - withAbstract} 篇缺少可用摘要。推荐 ${count('recommended')} 篇，补充 ${count('supplementary')} 篇，未评分 ${count('unscored')} 篇；低于展示阈值 ${count('below_threshold')} 篇另列低分折叠区并保留下载。上游 ${record.upstream_count} 条，无效 ${record.invalid_count} 条，重复 ${record.duplicate_count} 条。`
      : '本次没有有效候选。可以修改检索词后再次检索；这次空记录仍可下载。';
    const rerank = record.rerank;
    const meta = rerank.metadata;
    const c = record.coverage;
    const diagnostics=diagnosePaperRecord(record),local=record.local_rerank;
    let languageWarning=$('paper-language-warning');
    if(!languageWarning){
      languageWarning=node('p',undefined,'review-note');languageWarning.id='paper-language-warning';
      languageWarning.setAttribute('role','status');
      $('paper-result-diagnostics').insertAdjacentElement('afterend',languageWarning);
    }
    // Diagnose the frozen score input, not the next topic being edited above.
    const language=diagnoseRankingLanguages(record.ranking_query,papers);
    languageWarning.textContent=language.message;languageWarning.hidden=!language.message;
    $('paper-result-diagnostics').textContent=`当前评分主题：${record.ranking_query}。缺少可用摘要 ${diagnostics.missing_abstract} 篇；评分失败或中断 ${diagnostics.failed} 篇。${diagnostics.scored&&diagnostics.negative===diagnostics.scored?'本轮已评分候选均低于推荐阈值；这表示主题评分偏低，不代表没有相关研究。':''}${Object.entries(diagnostics.unscored_reasons).map(([reason,count])=>`${reasonText(reason)} ${count} 篇`).join('；')}`;
    $('paper-recovery-summary').hidden=!local;
    $('paper-recovery-summary').textContent=local?`本轮本地重排：${local.status==='running'?'进行中':local.status==='succeeded'?'已完成':local.status==='stopped'?'已停止':'未完成'}；已评分 ${local.scored_count} 篇，可评分 ${local.eligible_count} 篇；开始 ${beijingTime(local.started_at)}，结束 ${local.finished_at?beijingTime(local.finished_at):'尚未结束'}。旧评分仅保留在历史摘要中，未完成项不混入旧分。`:'';
    $('paper-recovery-input').hidden=!local;
    $('paper-recovery-input-snapshot').textContent=local?JSON.stringify({ranking_query:local.ranking_query,current_query:local.current_query,demand_snapshot:local.demand_snapshot},null,2):'';
    $('paper-score-history').hidden=!record.score_history?.length;
    $('paper-score-history-summary').textContent=(record.score_history||[]).map((round,index)=>`${index+1}. ${round.ranking_query} · ${round.finished_at||'时间未知'} · ${round.model||'模型未报告'} / ${round.revision||'版本未报告'} · ${round.scores.filter(row=>Number.isFinite(row.raw_score)).length}篇评分；完整分数摘要保存在下载记录中。`).join('\n');
    $('coverage-summary').textContent = c
      ? `${c.status === 'complete' ? '获取已完成' : '获取部分完成'}：数据库报告 ${record.reported_total ?? c.reported_total_latest ?? '未知'} 条；已获取 ${c.fetched_count} 条，去重后有效 ${c.valid_count} 篇，已评分 ${c.scored_count} 篇，未评分 ${c.unscored_count} 篇；未获取（估计）${c.remaining_reported ?? '未知'} 条。${stopText(c.stop_reason)}。${c.count_changed ? '检索期间报告数量发生变化，无法确认取全。' : ''}${c.operation_stop_reason ? `操作停止原因：${stopText(c.operation_stop_reason)}。` : ''}“获取完成”仅指本次查询命中范围。`
      : '这份记录没有分页覆盖信息，无法据此确认是否取全了查询命中。';
    if(local)$('coverage-summary').textContent+=' 以上为原获取阶段的覆盖与评分记录；本轮新评分数量单列在本地重排进度中。';
    $('rerank-summary').textContent = rerank.status === 'succeeded'
      ? '本次 BGE 重排成功。'
      : rerank.status === 'partial' ? `本次 BGE 部分重排完成：${rerank.error?.message || '已校验评分保留，其余候选未评分。'}`
      : rerank.status === 'not_applicable' ? `本次无须重排：${reasonText(rerank.reason)}。`
        : `已检索、未重排：${rerank.error?.message || reasonText(rerank.error?.code || rerank.reason)}。候选按数据库原序保留。`;
    if (previewRecord) {
      const scoredCount = local?.scored_count ?? c?.scored_count ?? papers.filter(paper => Number.isFinite(paper.raw_score)).length;
      const batchIncomplete = ['failed', 'unavailable'].includes(rerank.status) || Boolean(rerank.error);
      $('bge-status').textContent = `BGE ${batchIncomplete ? '本批评分未完成' : '评分进行中'} · 已评分 ${scoredCount} 篇`;
      $('bge-note').textContent = batchIncomplete
        ? `本次已接收的候选和评分保留：${rerank.error?.message || reasonText(rerank.error?.code || rerank.reason)}。检索仍在进行。`
        : `本次已评分 ${scoredCount} 篇，材料与分数随接收进度更新；全部完成或停止后保存本次记录。`;
      if(!local)$('coverage-summary').textContent = `进行中预览：已获取 ${c?.fetched_count ?? record.upstream_count} 条，当前有效候选 ${papers.length} 篇；已评分 ${scoredCount} 篇，未评分 ${count('unscored')} 篇。检索或评分仍在进行，完成或停止后才保存为本次记录。`;
      $('rerank-summary').textContent = '当前展示已接收的材料和已校验的 BGE 分数；其余材料仍在处理，预览期间不能下载或加入技术分析。';
    } else renderBgeStatus(record);
    $('rerank-runtime-details').hidden = !meta;
    $('rerank-runtime-metadata').textContent = meta ? [
      `模型：${meta.model}`, `模型版本：${meta.revision}`, `运行设备：${meta.device}`, `计算精度：${meta.dtype}`,
      `配对长度上限：${meta.max_length} tokens`, `匹配需求上限：${meta.query_max_tokens} tokens`,
      `每批条数：${meta.batch_size}`, `本次重排耗时：${Number(meta.duration_ms).toFixed(1)} ms`
    ].join('\n') : '';
    $('supplementary-count').textContent = `补充候选（${count('supplementary')}）`;
    $('unscored-section').hidden = count('unscored') === 0;
    $('unscored-heading').textContent = `信息不足的候选（${count('unscored')}）`;
    $('expand-recommended').hidden = count('recommended') <= 10;
    $('expand-recommended').textContent = recommendedLimit >= count('recommended') ? '收起其余推荐' : `展开其余推荐（尚有 ${count('recommended') - recommendedLimit} 篇，每次最多 50 篇）`;
    $('more-supplementary').hidden = supplementaryLimit >= count('supplementary');
    $('more-unscored').hidden = unscoredLimit >= count('unscored');
    renderGroup('recommended', 'recommended-order', 'recommended-list', recommendedLimit);
    renderGroup('supplementary', 'supplementary-order', 'supplementary-list', supplementaryLimit);
    renderGroup('unscored', null, 'unscored-list', unscoredLimit);
    if($('below-threshold-section')){
      $('below-threshold-section').hidden=count('below_threshold')===0;$('below-threshold-count').textContent=`低分候选（${count('below_threshold')}）`;
      $('more-below-threshold').hidden=belowThresholdLimit>=count('below_threshold');renderGroup('below_threshold',null,'below-threshold-list',belowThresholdLimit);
    }
    renderResultIdentity();
    refreshRecoveryControls();
  }

  function updateDemand(draft) {
    state = syncDemand(state, draft);
    renderInputs();
  }

  function startOperation(type, timeoutMs) {
    const id = ++operationId;
    action = type;
    const controller = new AbortController();
    setBusy(true);
    const timeout = setTimeout(() => {
      if (operationId !== id) return;
      if (['search','rerank'].includes(type)) { controller.abort('time_limit'); return; }
      controller.abort();
      operationId += 1; action = null;
      message('plan-status', '检索词建议请求超时，原有输入和结果已保留。', 'error');
      setBusy(false);
    }, timeoutMs);
    return {id, signal: controller.signal, abort: reason => controller.abort(reason), finish: () => {
      clearTimeout(timeout);
      if (id === operationId) { action = null; setBusy(false); }
    }};
  }

  async function generatePlan() {
    if (locked || isBusy() || !configured) return;
    updateDemand(getDraft());
    const payload = knownDemand(state.demand);
    if (!payload.problem) { message('plan-status', '请先在需求卡中填写技术问题。', 'error'); return; }
    const operation = startOperation('plan', 65000);
    message('plan-status', '正在生成检索词建议，请稍候……');
    try {
      const plan = await requestJSON('/api/search-plans', payload, operation.signal);
      if (operation.id !== operationId) return;
      state = applySearchPlan(state, plan);
      renderInputs(); renderPlan();
      message('plan-status', '已生成建议。请核对或修改检索词，再主动点击“检索并排序”。', 'success');
    } catch (error) {
      if (operation.id === operationId) message('plan-status', `${error.message} 原有输入和结果已保留。`, 'error');
    } finally { operation.finish(); }
  }

  async function search() {
    if (locked || isBusy()) return;
    if(paperSourceCooldown(sourceState).blocked){message('retrieval-status','文献库仍在已知冷却期；请等待恢复时间，或仅重排已有论文。','error');return;}
    updateDemand(getDraft());
    const error = validateInputs(state);
    if (error) { message('retrieval-status', error, 'error'); return; }
    state = beginSearch(state);
    const requestId = state.request_id;
    const payload = {query: state.pending.query, ranking_query: state.pending.ranking_query};
    const operation = startOperation('search', 610000);
    activeSearch = operation;
    let checkpoint = createStreamState();
    $('retrieval-progress').hidden = false;
    $('retrieval-progress').textContent = '正在请求第一页，尚未取得候选。';
    message('retrieval-status', '正在逐页获取 OpenAlex 命中记录，每页到达后立即分批进行本地 BGE 评分，材料与分数实时显示……');
    try {
      const response = await fetch('/api/papers/search', {method:'POST',headers:{'Content-Type':'application/json','Accept':'application/x-ndjson'},body:JSON.stringify(payload),signal:operation.signal});
      const result = await readSearchResponse(response, event => {
        if (operation.id !== operationId) throw new Error('检索请求已过期。');
        checkpoint = applyStreamEvent(checkpoint,event);
        const c = checkpoint.record?.coverage;
        if (c) $('retrieval-progress').textContent = `${c.stage === 'scoring' ? '正在本地评分' : '正在获取候选'} · 已取 ${c.pages_fetched || 0} 页 / ${c.fetched_count || 0} 条，数据库报告 ${c.reported_total_latest ?? '待返回'} 条；已评分 ${c.scored_count || 0} 篇。`;
        if (checkpoint.hasPage && event.type !== 'complete') {
          if (!previewRecord) {
            previewRecord = {};
            resultDisclosures.reset();
          }
          // Preserve one display identity for the entire operation, including disclosure state.
          Object.assign(previewRecord, checkpoint.record, state.pending);
          renderResults();
        }
      });
      if (operation.id !== operationId) return;
      const hadPreview = Boolean(previewRecord);
      previewRecord = null;
      state = acceptSearch(state, requestId, result);
      if (hadPreview) shownRecord = state.record;
      else resultDisclosures.reset();
      renderResults();
      const partial = result.coverage?.status === 'partial' || !['succeeded','not_applicable'].includes(result.rerank.status);
      message('retrieval-status', partial ? '本次保留部分完成记录，请核对下方覆盖统计和停止原因。' : '本次检索记录已更新。请结合原文核查工况、成本和适用条件。', partial ? '' : 'success');
      message('retrieval-download-status', '');
    } catch (failure) {
      if (operation.id !== operationId) return;
      sourceFailure(failure);
      const reason = operation.signal.aborted ? operation.signal.reason === 'user_stopped' ? 'user_stopped' : 'time_limit' : 'connection_lost';
      const partial = interruptedRecord(checkpoint,reason);
      const hadPreview = Boolean(previewRecord);
      previewRecord = null;
      if (partial) {
        state = acceptSearch(state,requestId,partial);
        if (hadPreview) shownRecord = state.record;
        else resultDisclosures.reset();
        renderResults();
        message('retrieval-status', `${stopText(reason)}，已获取的 ${partial.papers.length} 篇候选和已校验评分保留，可下载检查点。`, 'error');
      } else {
        state = failSearch(state, requestId, failure.message);
        if (hadPreview) renderResults();
        $('bge-status').textContent = 'BGE 本次未运行';
        $('bge-note').textContent = '本次未取得新材料，尚无材料可评分；上次检索记录与评分仍保留。';
        message('retrieval-status', `检索失败：${operation.signal.aborted ? `${stopText(reason)}（请求超时或已停止）` : failure.message}。尚未取得新页面，上次记录已保留。`, 'error');
      }
    } finally { if (operation.id === operationId) {activeSearch=null;$('retrieval-progress').hidden=true;void refreshSourceStatus();} operation.finish(); }
  }

  async function rerankExisting() {
    if(locked||isBusy())return;
    updateDemand(getDraft());
    let run;
    try {run=beginPaperRecovery(state.record,{ranking_query:state.ranking_query,current_query:state.query,
      demand_snapshot:state.demand,ranking_query_origin:state.ranking_query_origin,started_at:new Date().toISOString()});}
    catch(error){message('retrieval-status',error.message,'error');return;}
    const operation=startOperation('rerank',600000);activeSearch=operation;
    previewRecord={...run.record};resultDisclosures.reset();renderResults();
    $('retrieval-progress').hidden=false;
    message('retrieval-status','正在仅用本地 BGE 重排已有摘要；不会重新检索文献库或调用 DeepSeek。');
    let reason=null,failureMessage=null;
    try {
      while(run.next_batch<run.batches.length){
        if(operation.signal.aborted)throw Error('本地重排已停止。');
        $('retrieval-progress').textContent=`本地重排第 ${run.next_batch+1} / ${run.batches.length} 批，每批最多30篇；已评分 ${run.record.local_rerank.scored_count} 篇。`;
        const result=await requestJSON('/api/papers/rerank',{ranking_query:run.record.ranking_query,papers:run.batches[run.next_batch]},operation.signal);
        if(operation.id!==operationId)return;
        if(operation.signal.aborted)throw Error('本地重排已停止。');
        run=acceptPaperRecoveryBatch(run,result);Object.assign(previewRecord,run.record);renderResults();
      }
    } catch(error) {
      if(operation.id!==operationId)return;
      reason=operation.signal.aborted?(operation.signal.reason==='user_stopped'?'user_stopped':'time_limit'):error.code||'connection_lost';
      failureMessage=operation.signal.aborted?stopText(reason):error.message;
    } finally {
      if(operation.id===operationId){
        const result=finishPaperRecovery(run,{reason,message:failureMessage,finished_at:new Date().toISOString()});
        previewRecord=null;state={...state,record:result,error:failureMessage};shownRecord=state.record;
        activeSearch=null;$('retrieval-progress').hidden=true;renderResults();
        message('retrieval-status',reason?`本轮本地重排未完成：${failureMessage}。仅保留已校验新分；其余候选明确列为未评分。`:'本轮本地重排已完成，材料来源、原查询与取得时间保持；新主题和需求另行记录。',reason?'error':'success');
      }
      operation.finish();
    }
  }

  $('search-query').addEventListener('input', () => { state = editInput(state, 'query', $('search-query').value); renderInputs(); });
  $('ranking-query').addEventListener('input', () => { state = editInput(state, 'ranking_query', $('ranking-query').value); renderInputs(); });
  $('generate-search-plan').addEventListener('click', generatePlan);
  $('use-search-topic').addEventListener('click',resetTopic);
  $('rerank-existing').addEventListener('click',rerankExisting);
  $('paper-source-refresh').addEventListener('click',refreshSourceStatus);
  $('search-papers').addEventListener('click', search);
  $('recommended-order').addEventListener('change', renderResults);
  $('supplementary-order').addEventListener('change', renderResults);
  $('expand-recommended').addEventListener('click', () => { recommendedLimit = recommendedLimit >= papersForGroup((previewRecord||state.record).papers,'recommended').length ? 10 : recommendedLimit+50; renderResults(); });
  $('more-supplementary').addEventListener('click',()=>{supplementaryLimit+=50;renderResults();});
  $('more-unscored').addEventListener('click',()=>{unscoredLimit+=50;renderResults();});
  $('more-below-threshold')?.addEventListener('click',()=>{belowThresholdLimit+=50;renderResults();});
  $('stop-search').addEventListener('click',()=>{activeSearch?.abort('user_stopped');});
  $('download-retrieval').addEventListener('click', () => {
    if (previewRecord) return;
    try {
      const now = new Date();
      const data = buildRetrievalExport(state, now.toISOString());
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], {type: 'application/json;charset=utf-8'}));
      const link = node('a'); link.href = url;
      link.download = `paper-search-${now.toISOString().replace(/[-:]/g, '').replace('T', '-').slice(0, 15)}.json`;
      document.body.append(link); link.click(); link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      message('retrieval-download-status', '完整检索记录已下载，包含本次全部有效候选和点击检索时的需求快照。', 'success');
    } catch (error) { message('retrieval-download-status', error.message, 'error'); }
  });

  renderInputs(); setLocked(false);void refreshSourceStatus();
  fetch('/api/retrieval-status').then(response => {
    if (!response.ok) throw new Error();
    return response.json();
  }).then(result => {
    // Any active or completed search is newer evidence than the page-load health check.
    if (state.record || state.request_id > 0) return;
    $('bge-status').textContent = result.status === 'ready' ? 'BGE 已就绪' : 'BGE 未就绪';
    $('bge-note').textContent = result.status === 'ready'
      ? `本地 ${result.model || 'BGE'} 已就绪。仅在主动检索时尝试重排。`
      : '本地 BGE 暂未就绪，仍可手动检索；本次无法重排的候选会单列保存。';
  }).catch(() => {
    if (state.record || state.request_id > 0) return;
    $('bge-status').textContent = 'BGE 状态未知';
    $('bge-note').textContent = '无法检查本地 BGE 状态，仍可手动检索。';
  });

  function validateProject(snapshot){
    projectObject(snapshot);validateStateFields(snapshot.state,createRetrievalState(getDraft()));
    if(snapshot.state.record){const record=snapshot.state.record;projectArray(record.papers);projectObject(record.rerank);for(const row of record.papers){projectText(row.id);projectText(row.title);}for(const key of ['provider','retrieved_at','query','ranking_query'])projectText(record[key]);validatePaperRecoveryRecord(record);}
    for(const key of ['recommendedLimit','supplementaryLimit','unscoredLimit'])if(!Number.isSafeInteger(snapshot[key])||snapshot[key]<1||snapshot[key]>10000)throw Error('项目论文展示范围无效。');
    if(snapshot.belowThresholdLimit!==undefined&&(!Number.isSafeInteger(snapshot.belowThresholdLimit)||snapshot.belowThresholdLimit<1||snapshot.belowThresholdLimit>10000))throw Error('项目低分论文展示范围无效。');
    for(const key of ['recommendedOrder','supplementaryOrder'])if(!['bge','original'].includes(snapshot[key]))throw Error('项目论文排序无效。');
  }
  function captureProject(){if(action||activeSearch)throw Error('请等待论文检索操作结束再保存。');return {state,recommendedLimit,supplementaryLimit,unscoredLimit,belowThresholdLimit,recommendedOrder:$('recommended-order').value,supplementaryOrder:$('supplementary-order').value};}
  function restoreProject(snapshot){validateProject(snapshot);state=snapshot.state;shownRecord=state.record;operationId++;action=null;activeSearch=null;previewRecord=null;
    recommendedLimit=snapshot.recommendedLimit;supplementaryLimit=snapshot.supplementaryLimit;unscoredLimit=snapshot.unscoredLimit;
    belowThresholdLimit=snapshot.belowThresholdLimit??50;
    $('recommended-order').value=snapshot.recommendedOrder;$('supplementary-order').value=snapshot.supplementaryOrder;resultDisclosures.reset();
    renderInputs();renderPlan();renderResults();setLocked(locked);
  }
  return {updateDemand, setLocked, captureProject,validateProject,restoreProject,setConfigured(value) {
    configured = value;
    $('search-plan-config').textContent = configured ? '每次主动生成会调用一次已配置的 DeepSeek。' : '未配置 DeepSeek，可直接手动填写检索词。';
    setLocked(locked);
  }};
}
