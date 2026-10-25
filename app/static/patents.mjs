import {PATENT_SOURCE, createPatentState, editPatentInput, syncPatentDemand, validatePatentInputs, beginPatentSearch,
  beginPatentNextPage, patentSearchPayload, acceptPatentPage, failPatentSearch, viewPatentPage, isPatentRecordStale,
  beginPatentFulltext, patentFulltextPayload, acceptPatentFulltext, failPatentFulltext, buildPatentExport} from './patent-state.mjs';
import {createResultDisclosures} from './result-disclosure.mjs';
import {validateStateFields, validatePatentRecord, projectObject} from './project-validation.mjs';
import {patentTechnicalSource, appendTechnicalSourceButton} from './project-sources.mjs';
import {validateCachedPatentArtifacts} from './project-cache-validation.mjs';

const $ = id => document.getElementById(id);
const fieldName = field => field === 'abstract' ? '摘要' : '名称';
const statusName = status => ({available: '中文全文可用', partial: '中文全文部分可用', unavailable: '中文全文不可用', not_requested: '中文全文尚未读取'}[status] || '中文全文尚未读取');
function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}

async function requestJSON(url, payload, signal) {
  const response = await fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload), signal});
  let result;
  try { result = await response.json(); } catch { throw new Error('本地服务返回了无法读取的专利数据，请稍后再试。'); }
  if (!response.ok) throw new Error(result.error?.message || '专利请求失败，请核对输入后再试。');
  return result;
}

export function initPatents({getDraft, isBusy, setBusy}) {
  const disclosures = createResultDisclosures();
  let state = createPatentState(getDraft());
  let locked = false;
  let action = null;
  let operationId = 0;

  function message(id, text, kind = '') {
    $(id).textContent = text;
    $(id).className = `status ${kind}`;
  }

  function setLocked(value) {
    locked = value;
    $('patent-fields').disabled = locked;
    $('search-patents').disabled = locked;
    $('search-patents').setAttribute('aria-busy', String(action === 'search'));
    const record = state.record;
    const cachedNext = Boolean(record && record.current_page < record.received_pages.at(-1).page);
    const capped = Boolean(record && (record.received_pages.length >= 500 || record.records.length >= 5000));
    $('patent-prev').disabled = locked || !record || record.current_page <= 1;
    $('patent-next').disabled = locked || !record || (!cachedNext && (!record.has_next || capped));
    $('patent-next').textContent = cachedNext ? '查看已获取的下一页' : '继续获取下一页';
    $('patent-next').setAttribute('aria-busy', String(action === 'next'));
    $('download-patents').disabled = !record;
    for (const button of $('patent-list').querySelectorAll('button[data-patent-action]')) {
      button.disabled = locked;
      button.setAttribute('aria-busy', String(action === 'fulltext' && state.fulltext_pending?.publication_number === button.dataset.publication));
    }
  }

  function renderIdentity() {
    const record = state.record;
    const stale = isPatentRecordStale(state);
    $('patent-query-count').textContent = `${Array.from(state.query.trim()).length} / 100 字符`;
    $('patent-query').setAttribute('aria-invalid', String(Boolean(state.query && validatePatentInputs(state))));
    $('patent-stale').hidden = !stale;
    if (!record) return;
    $('patent-result-heading').textContent = stale ? '上次专利检索记录' : '本次专利检索记录';
    $('patent-basis').textContent = `${record.provider} · ${fieldName(record.query_snapshot.field)}：${record.query_snapshot.query}`;
    $('patent-query-snapshot').textContent = `检索字段：${fieldName(record.query_snapshot.field)}\n实际检索词：${record.query_snapshot.query}\n首次获取时间：${record.received_pages[0].retrieved_at}`;
    $('patent-demand-snapshot').textContent = JSON.stringify(record.demand_snapshot, null, 2);
  }

  function fulltextSection(label, parts) {
    const section = node('details', undefined, 'patent-text-section');
    section.append(node('summary', `${label}（${parts.length} 段）`));
    if (!parts.length) section.append(node('p', `本次未取得${label}，请结合缺失说明核查官方来源。`, 'patent-warning'));
    for (const part of parts) {
      const paragraph = node('div', undefined, 'patent-paragraph');
      paragraph.dataset.sectionId = part.id;
      paragraph.append(node('p', `段落编号：${part.number ?? '来源未提供'} · 原始标识：${part.id}`, 'patent-paragraph-meta'), node('p', part.text, 'patent-text'));
      section.append(paragraph);
    }
    return section;
  }

  function patentCard(record) {
    const article = node('article', undefined, 'patent-card');
    article.dataset.publication = record.publication_number;
    const heading = node('div', undefined, 'patent-card-heading');
    heading.append(node('h4', record.title || '来源未提供名称', 'patent-title'), node('span', statusName(record.fulltext_status), 'patent-text-status'));
    article.append(heading, node('p', `来源原序：${record.source_rank}`, 'patent-meta'),
      node('p', `申请人：${record.applicants.join('、') || '未提供'} · 公开日：${record.publication_date || '未提供'}`, 'patent-meta'));
    const bibliographic = node('details', undefined, 'patent-bibliographic');
    bibliographic.append(node('summary', '查看著录信息与官方入口'), node('p', `申请号：${record.application_number || '未提供'}\n申请日：${record.application_date || '未提供'}\nIPC：${record.ipc.join('、') || '未提供'}\n来源第 ${record.page} 页 · 原始位置 ${record.position + 1}`, 'patent-text'));
    const source = node('a', '打开官方检索入口'); source.href = PATENT_SOURCE; source.target = '_blank'; source.rel = 'noopener noreferrer';
    bibliographic.append(source); article.append(bibliographic);
    const abstract = node('details', undefined, 'patent-abstract');
    abstract.append(node('summary', '查看摘要'), node('p', record.abstract || '来源未提供可用摘要。', 'patent-text')); article.append(abstract);
    const actions = node('div', undefined, 'patent-card-actions');
    const load = node('button', '读取中文全文', 'secondary'); load.type = 'button'; load.dataset.patentAction = 'fulltext'; load.dataset.publication = record.publication_number;
    load.addEventListener('click', () => loadFulltext(record.publication_number));
    actions.append(load, node('span', '主动读取此条专利的权利要求与说明书。', 'help')); article.append(actions);
    const failure = state.fulltext_errors[record.publication_number];
    if (failure) { const note = node('p', `读取失败：${failure}`, 'status error'); note.setAttribute('role', 'status'); article.append(note); }
    const fulltext = state.record.fulltexts_loaded[record.publication_number];
    if (fulltext) {
      const content = node('div', undefined, 'patent-fulltext');
      content.append(node('p', `${statusName(fulltext.status)} · 获取时间：${fulltext.retrieved_at}`, 'patent-meta'));
      if (fulltext.missing_sections.length) content.append(node('p', `未取得的部分：${fulltext.missing_sections.map(section => ({claims: '权利要求', description: '说明书'}[section] || section)).join('、')}。`, 'patent-warning'));
      for (const warning of fulltext.warnings) content.append(node('p', warning, 'patent-warning'));
      content.append(fulltextSection('权利要求', fulltext.claims), fulltextSection('说明书', fulltext.description)); article.append(content);
      appendTechnicalSourceButton(article,()=>patentTechnicalSource(record,fulltext),()=>locked||isBusy());
    }
    return disclosures.wrap(article, {key: record.publication_number, identity: `公开号：${record.publication_number}`});
  }

  function renderResults() {
    disclosures.remember($('patent-results'));
    const record = state.record;
    $('patent-results').hidden = !record;
    renderIdentity();
    if (!record) { setLocked(locked); return; }
    const page = record.received_pages.find(received => received.page === record.current_page);
    const zero = record.reported_total_latest === 0 && record.upstream_count === 0;
    $('patent-summary').textContent = zero ? '来源报告 0 条，未取得专利记录。已收到空结果响应，请核对字段与检索词。' : `已获取 ${record.received_pages.length} 页，已接收去重记录 ${record.records.length} 条；来源最新报告命中 ${record.reported_total_latest ?? '未知'} 条、${record.reported_pages_latest ?? '未知'} 页。当前查看第 ${record.current_page} 页。`;
    $('patent-coverage').textContent = zero ? '本次查询在当前来源中没有命中，不代表不存在相关专利。可以拆分技术概念与应用场景，审核多路查询后再检索。' : `仅展示已主动获取的页面，尚未审阅全部命中。累计收到上游 ${record.upstream_count} 条，无效 ${record.invalid_count} 条、重复 ${record.duplicate_count} 条。来源命中数量会变化，已接收数量不能证明取全或覆盖全部相关专利。${record.count_changed ? ` 首次报告 ${record.reported_total_initial ?? '未知'} 条，最新报告 ${record.reported_total_latest ?? '未知'} 条，数量已变化，不能确认取全。` : ''}${record.received_pages.length >= 500 || record.records.length >= 5000 ? ' 已达到 500 页 / 5,000 条资源上限。' : ''}`;
    $('patent-page-status').textContent = zero ? `空结果响应时间：${page.retrieved_at}` : `第 ${record.current_page} 页 · 已获取第 1–${record.received_pages.at(-1).page} 页 · 本页获取时间：${page.retrieved_at}`;
    $('patent-warnings').replaceChildren(...record.warnings.map(warning => node('li', warning)));
    $('patent-warnings').hidden = !record.warnings.length;
    const shown = record.records.filter(record => record.page === state.record.current_page);
    $('patent-list').replaceChildren(...shown.map(patentCard));
    if (!shown.length) $('patent-list').append(node('p', zero ? '本次查询未命中。可以核对检索词或查看官方来源。' : '本页没有有效且不重复的专利记录。可以核对检索词或查看官方来源。', 'empty-result'));
    setLocked(locked);
  }

  function updateDemand(draft) {
    state = syncPatentDemand(state, draft);
    renderIdentity();
  }

  function startOperation(type) {
    const id = ++operationId;
    const controller = new AbortController();
    action = type; setBusy(true);
    const timeout = setTimeout(() => controller.abort(), 65000);
    return {id, signal: controller.signal, finish() {
      clearTimeout(timeout);
      if (id === operationId) { action = null; setBusy(false); }
    }};
  }

  async function search(nextPage = false) {
    if (locked || isBusy()) return;
    updateDemand(getDraft());
    try { state = nextPage ? beginPatentNextPage(state) : beginPatentSearch(state); }
    catch (error) { message('patent-status', error.message, 'error'); return; }
    const requestId = state.request_id;
    const payload = patentSearchPayload(state);
    const operation = startOperation(nextPage ? 'next' : 'search');
    message('patent-status', `正在获取官方来源第 ${payload.page} 页（每页最多 10 条），请稍候……`);
    try {
      const response = await requestJSON('/api/patents/search', payload, operation.signal);
      if (operation.id !== operationId) return;
      state = acceptPatentPage(state, requestId, response);
      if (!nextPage) disclosures.reset();
      renderResults();
      message('patent-status', `已接收第 ${payload.page} 页。请主动查看候选；需要更多结果时再获取下一页。`, 'success');
      message('patent-download-status', '');
    } catch (error) {
      if (operation.id !== operationId) return;
      const reason = operation.signal.aborted ? '请求超时，请稍后重试' : error.message;
      state = failPatentSearch(state, requestId, reason);
      message('patent-status', `检索失败：${reason}。${state.record ? '此前获取的页面、需求快照与已读取全文已保留。' : '尚未接收到新页面，输入已保留。'}`, 'error');
      renderIdentity();
    } finally { operation.finish(); }
  }

  async function loadFulltext(publicationNumber) {
    if (locked || isBusy()) return;
    try { state = beginPatentFulltext(state, publicationNumber); }
    catch (error) { message('patent-status', error.message, 'error'); return; }
    const requestId = state.fulltext_request_id;
    const payload = patentFulltextPayload(state);
    const operation = startOperation('fulltext');
    message('patent-status', `正在读取 ${publicationNumber} 的中文全文……`);
    try {
      const response = await requestJSON('/api/patents/fulltext', payload, operation.signal);
      if (operation.id !== operationId) return;
      state = acceptPatentFulltext(state, requestId, response);
      renderResults();
      const failure = state.fulltext_errors[publicationNumber];
      message('patent-status', failure ? `读取失败：${failure}` : `${publicationNumber}：${statusName(response.status)}。请展开权利要求和说明书查看原始段落。`, failure ? 'error' : response.status === 'available' ? 'success' : '');
    } catch (error) {
      if (operation.id !== operationId) return;
      const reason = operation.signal.aborted ? '请求超时，请稍后重试' : error.message;
      const cached = Boolean(state.record?.fulltexts_loaded[publicationNumber]);
      state = failPatentFulltext(state, requestId, `${reason}${cached ? '。此前读取的全文已保留。' : ''}`);
      renderResults();
      message('patent-status', `读取中文全文失败：${reason}。${cached ? '此前读取的全文已保留。' : '已获取的候选记录已保留。'}`, 'error');
    } finally { operation.finish(); }
  }

  $('patent-query').addEventListener('input', () => { state = editPatentInput(state, 'query', $('patent-query').value); renderIdentity(); });
  $('patent-field').addEventListener('change', () => { state = editPatentInput(state, 'field', $('patent-field').value); renderIdentity(); });
  $('search-patents').addEventListener('click', () => search());
  $('patent-prev').addEventListener('click', () => {
    if (locked || isBusy() || !state.record) return;
    state = viewPatentPage(state, state.record.current_page - 1); renderResults();
  });
  $('patent-next').addEventListener('click', () => {
    if (locked || isBusy() || !state.record) return;
    if (state.record.current_page < state.record.received_pages.at(-1).page) {
      state = viewPatentPage(state, state.record.current_page + 1); renderResults();
    } else search(true);
  });
  $('download-patents').addEventListener('click', () => {
    try {
      const now = new Date();
      const exported = buildPatentExport(state, now.toISOString());
      const url = URL.createObjectURL(new Blob([JSON.stringify(exported, null, 2)], {type: 'application/json;charset=utf-8'}));
      const link = node('a'); link.href = url; link.download = `cnipa-patent-search-${now.toISOString().replace(/[-:]/g, '').replace('T', '-').slice(0, 15)}.json`;
      document.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
      message('patent-download-status', '专利检索记录已下载，包含已接收页面、需求快照、已读取全文与失败原因。', 'success');
    } catch (error) { message('patent-download-status', error.message, 'error'); }
  });

  renderIdentity(); setLocked(false);
  async function validateProject(snapshot){projectObject(snapshot);validateStateFields(snapshot.state,createPatentState(getDraft()));if(snapshot.state.record)validatePatentRecord(snapshot.state.record);await validateCachedPatentArtifacts(snapshot);}
  function captureProject(){if(action)throw Error('请等待专利操作结束再保存。');return {state};}
  async function restoreProject(snapshot){await validateProject(snapshot);state=snapshot.state;operationId++;action=null;disclosures.reset();$('patent-query').value=state.query;$('patent-field').value=state.field;renderResults();}
  return {updateDemand, setLocked,captureProject,validateProject,restoreProject};
}
