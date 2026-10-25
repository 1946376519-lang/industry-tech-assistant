import {createRetrievalState, syncDemand, knownDemand, editInput, applySearchPlan, validateInputs,
  beginSearch, acceptSearch, failSearch, cancelSearch, isRecordStale, papersForGroup, buildRetrievalExport} from './retrieval-state.mjs';
import {createStreamState, applyStreamEvent, interruptedRecord, readSearchResponse, stopText} from './retrieval-stream.mjs';
import {createResultDisclosures} from './result-disclosure.mjs';
import {validateStateFields, projectObject, projectArray, projectText} from './project-validation.mjs';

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
  if (!response.ok) throw new Error(result.error?.message || '请求失败，请核对输入后再试。');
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
  let shownRecord = null;
  const resultDisclosures=createResultDisclosures();

  function message(id, text, kind = '') {
    $(id).textContent = text; $(id).className = `status ${kind}`;
  }

  function setLocked(value) {
    locked = value;
    $('retrieval-fields').disabled = value;
    $('generate-search-plan').disabled = value || !configured;
    $('search-papers').disabled = value;
    $('search-papers').setAttribute('aria-busy', String(action === 'search'));
    $('generate-search-plan').setAttribute('aria-busy', String(action === 'plan'));
    $('download-retrieval').disabled = !state.record;
    $('stop-search').hidden = action !== 'search';
    $('stop-search').disabled = action !== 'search';
    for(const button of $('retrieval-results').querySelectorAll('[data-technical-source]'))button.disabled=value;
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
    const record = state.record;
    if (!record) return;
    $('result-heading').textContent = isRecordStale(state) ? '上次检索结果' : '本次检索结果';
    $('result-basis').textContent = `${record.provider} · ${record.retrieved_at} · 检索词：${record.query}`;
    $('result-query-snapshot').textContent = `${record.retrieved_at}\n${record.query}`;
    $('result-ranking-query').textContent = record.ranking_query;
    $('result-demand-snapshot').textContent = JSON.stringify(record.demand_snapshot, null, 2);
  }

  function renderGroup(group, orderId, listId, limit = null) {
    let papers = papersForGroup(state.record.papers, group, orderId ? $(orderId).value : 'original');
    if (limit !== null) papers = papers.slice(0, limit);
    $(listId).replaceChildren(...papers.map(paper => resultDisclosures.wrap(paperCard(paper, state.record,locked||isBusy()),
      {key:paper.id,identity:`${paper.year||'年份未提供'} · 点击标题展开／收起详情`})));
    if (!papers.length) $(listId).append(node('p', group === 'recommended' ? '本批候选中暂无推荐区论文。可以核对检索词与匹配需求后再次检索。' : '本组暂无候选。', 'empty-result'));
  }

  function renderResults() {
    resultDisclosures.remember($('retrieval-results'));
    const record = state.record;
    $('retrieval-results').hidden = !record;
    $('download-retrieval').disabled = !record;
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
    $('coverage-summary').textContent = c
      ? `${c.status === 'complete' ? '获取已完成' : '获取部分完成'}：数据库报告 ${record.reported_total ?? c.reported_total_latest ?? '未知'} 条；已获取 ${c.fetched_count} 条，去重后有效 ${c.valid_count} 篇，已评分 ${c.scored_count} 篇，未评分 ${c.unscored_count} 篇；未获取（估计）${c.remaining_reported ?? '未知'} 条。${stopText(c.stop_reason)}。${c.count_changed ? '检索期间报告数量发生变化，无法确认取全。' : ''}${c.operation_stop_reason ? `操作停止原因：${stopText(c.operation_stop_reason)}。` : ''}“获取完成”仅指本次查询命中范围。`
      : '这份记录没有分页覆盖信息，无法据此确认是否取全了查询命中。';
    $('rerank-summary').textContent = rerank.status === 'succeeded'
      ? '本次 BGE 重排成功。'
      : rerank.status === 'partial' ? `本次 BGE 部分重排完成：${rerank.error?.message || '已校验评分保留，其余候选未评分。'}`
      : rerank.status === 'not_applicable' ? `本次无须重排：${reasonText(rerank.reason)}。`
        : `已检索、未重排：${rerank.error?.message || reasonText(rerank.error?.code || rerank.reason)}。候选按数据库原序保留。`;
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
      if (type === 'search') { controller.abort('time_limit'); return; }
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
    message('retrieval-status', '正在逐页获取 OpenAlex 命中记录，随后分批进行本地 BGE 评分……');
    try {
      const response = await fetch('/api/papers/search', {method:'POST',headers:{'Content-Type':'application/json','Accept':'application/x-ndjson'},body:JSON.stringify(payload),signal:operation.signal});
      const result = await readSearchResponse(response, event => {
        if (operation.id !== operationId) throw new Error('检索请求已过期。');
        checkpoint = applyStreamEvent(checkpoint,event);
        const c = checkpoint.record?.coverage;
        if (c) $('retrieval-progress').textContent = `${c.stage === 'scoring' ? '正在本地评分' : '正在获取候选'} · 已取 ${c.pages_fetched || 0} 页 / ${c.fetched_count || 0} 条，数据库报告 ${c.reported_total_latest ?? '待返回'} 条；已评分 ${c.scored_count || 0} 篇。`;
      });
      if (operation.id !== operationId) return;
      state = acceptSearch(state, requestId, result);
      resultDisclosures.reset();
      renderResults();
      if (result.rerank.status === 'succeeded') {
        $('bge-status').textContent = 'BGE 本次重排成功';
        $('bge-note').textContent = '本次重排成功，实际模型与运行信息已保存在结果详情和检索记录中。';
      } else if (result.rerank.status === 'partial') {
        $('bge-status').textContent = 'BGE 部分评分已保留';
        $('bge-note').textContent = result.rerank.error?.message || '已校验的评分保留，其余候选未评分。';
      } else if (result.rerank.status === 'unavailable' || result.rerank.status === 'failed') {
        $('bge-status').textContent = 'BGE 本次未完成重排';
        $('bge-note').textContent = `本次候选已保留：${result.rerank.error?.message || reasonText(result.rerank.error?.code || result.rerank.reason)}。`;
      } else {
        $('bge-status').textContent = 'BGE 本次未运行';
        $('bge-note').textContent = `本次无须重排：${reasonText(result.rerank.reason)}。`;
      }
      const partial = result.coverage?.status === 'partial' || !['succeeded','not_applicable'].includes(result.rerank.status);
      message('retrieval-status', partial ? '本次保留部分完成记录，请核对下方覆盖统计和停止原因。' : '本次检索记录已更新。请结合原文核查工况、成本和适用条件。', partial ? '' : 'success');
      message('retrieval-download-status', '');
    } catch (failure) {
      if (operation.id !== operationId) return;
      const reason = operation.signal.aborted ? operation.signal.reason === 'user_stopped' ? 'user_stopped' : 'time_limit' : 'connection_lost';
      const partial = interruptedRecord(checkpoint,reason);
      if (partial) {
        state = acceptSearch(state,requestId,partial); resultDisclosures.reset(); renderResults();
        $('bge-status').textContent = '本次操作已停止';
        message('retrieval-status', `${stopText(reason)}，已获取的 ${partial.papers.length} 篇候选和已校验评分保留，可下载检查点。`, 'error');
      } else {
        state = failSearch(state, requestId, failure.message);
        message('retrieval-status', `检索失败：${operation.signal.aborted ? `${stopText(reason)}（请求超时或已停止）` : failure.message}。尚未取得新页面，上次记录已保留。`, 'error');
      }
    } finally { if (operation.id === operationId) {activeSearch=null;$('retrieval-progress').hidden=true;} operation.finish(); }
  }

  $('search-query').addEventListener('input', () => { state = editInput(state, 'query', $('search-query').value); renderInputs(); });
  $('ranking-query').addEventListener('input', () => { state = editInput(state, 'ranking_query', $('ranking-query').value); renderInputs(); });
  $('generate-search-plan').addEventListener('click', generatePlan);
  $('search-papers').addEventListener('click', search);
  $('recommended-order').addEventListener('change', renderResults);
  $('supplementary-order').addEventListener('change', renderResults);
  $('expand-recommended').addEventListener('click', () => { recommendedLimit = recommendedLimit >= papersForGroup(state.record.papers,'recommended').length ? 10 : recommendedLimit+50; renderResults(); });
  $('more-supplementary').addEventListener('click',()=>{supplementaryLimit+=50;renderResults();});
  $('more-unscored').addEventListener('click',()=>{unscoredLimit+=50;renderResults();});
  $('more-below-threshold')?.addEventListener('click',()=>{belowThresholdLimit+=50;renderResults();});
  $('stop-search').addEventListener('click',()=>{activeSearch?.abort('user_stopped');});
  $('download-retrieval').addEventListener('click', () => {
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

  renderInputs(); setLocked(false);
  fetch('/api/retrieval-status').then(response => {
    if (!response.ok) throw new Error();
    return response.json();
  }).then(result => {
    // A completed search is newer evidence than the page-load health check.
    if (state.record) return;
    $('bge-status').textContent = result.status === 'ready' ? 'BGE 已就绪' : 'BGE 未就绪';
    $('bge-note').textContent = result.status === 'ready'
      ? `本地 ${result.model || 'BGE'} 已就绪。仅在主动检索时尝试重排。`
      : '本地 BGE 暂未就绪，仍可手动检索；本次无法重排的候选会单列保存。';
  }).catch(() => {
    if (state.record) return;
    $('bge-status').textContent = 'BGE 状态未知';
    $('bge-note').textContent = '无法检查本地 BGE 状态，仍可手动检索。';
  });

  function validateProject(snapshot){
    projectObject(snapshot);validateStateFields(snapshot.state,createRetrievalState(getDraft()));
    if(snapshot.state.record){const record=snapshot.state.record;projectArray(record.papers);projectObject(record.rerank);for(const row of record.papers){projectText(row.id);projectText(row.title);}for(const key of ['provider','retrieved_at','query','ranking_query'])projectText(record[key]);}
    for(const key of ['recommendedLimit','supplementaryLimit','unscoredLimit'])if(!Number.isSafeInteger(snapshot[key])||snapshot[key]<1||snapshot[key]>10000)throw Error('项目论文展示范围无效。');
    if(snapshot.belowThresholdLimit!==undefined&&(!Number.isSafeInteger(snapshot.belowThresholdLimit)||snapshot.belowThresholdLimit<1||snapshot.belowThresholdLimit>10000))throw Error('项目低分论文展示范围无效。');
    for(const key of ['recommendedOrder','supplementaryOrder'])if(!['bge','original'].includes(snapshot[key]))throw Error('项目论文排序无效。');
  }
  function captureProject(){if(action||activeSearch)throw Error('请等待论文检索操作结束再保存。');return {state,recommendedLimit,supplementaryLimit,unscoredLimit,belowThresholdLimit,recommendedOrder:$('recommended-order').value,supplementaryOrder:$('supplementary-order').value};}
  function restoreProject(snapshot){validateProject(snapshot);state=snapshot.state;shownRecord=state.record;operationId++;action=null;activeSearch=null;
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
