// Client-side checkpoints keep received candidates when a stream is stopped.
export const STOP_REASONS = {
  exhausted: '本次查询报告的命中记录已获取', record_limit: '达到单次记录上限', byte_limit: '达到单次数据量上限',
  time_limit: '达到本次运行时限', user_stopped: '用户主动停止', connection_lost: '连接中断',
  repeated_page: '数据库返回重复页面', count_changed: '检索期间数据库报告数量发生变化', count_mismatch: '返回数量与数据库报告不一致',
  page_overlap: '分页出现重复来源 ID，无法确认取全',
  openalex_rate_limited: '文献库限流或额度暂不可用', openalex_timeout: '文献库请求超时',
  openalex_budget_exhausted: '文献库预算已耗尽',
  openalex_network: '无法连接文献库', openalex_unavailable: '文献库暂不可用',
  openalex_invalid_response: '文献库返回格式异常', response_too_large: '文献库单页超过大小限制',
};
export const stopText = code => STOP_REASONS[code] || '本次未完成，详情见下载记录';

export function createStreamState() { return {record: null, hasPage: false, done: false}; }
const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const sourceError = error => Object.assign(new Error(error?.message || '检索未完成。'),
  {code:error?.code,diagnostics:error?.diagnostics});
function rankScoredPapers(record) {
  const scored = record.papers.filter(paper => Number.isFinite(paper.raw_score))
    .sort((a,b) => b.raw_score-a.raw_score || a.original_rank-b.original_rank);
  scored.forEach((paper,index) => { paper.rerank_rank=index+1; });
  return scored;
}

export function applyStreamEvent(state, event) {
  if (event.type === 'error') throw sourceError(event.error);
  if (event.type === 'complete') {
    if (!Array.isArray(event.record?.papers)) throw new Error('检索记录格式异常。');
    state.record = event.record; state.done = true; return state;
  }
  if (event.type === 'start') {
    if (state.record || !Array.isArray(event.record?.papers) || !object(event.record?.coverage)) throw new Error('检索记录顺序或格式异常。');
    state.record = event.record; return state;
  }
  const record = state.record;
  if (!record || !Array.isArray(event.papers) || !object(event.coverage)) throw new Error('检索记录顺序或覆盖格式异常。');
  let acquisition;
  if (Object.hasOwn(event,'source_acquisition')) {
    const value=event.source_acquisition;
    if (!object(value) || !['fetching','succeeded','no_results','partial','failed'].includes(value.status) ||
        typeof value.cache_status!=='string' || !value.cache_status || !Array.isArray(value.pages) ||
        value.pages.some(p=>!object(p) || !Number.isSafeInteger(p.page) || p.page<1 ||
          typeof p.acquired_at!=='string' || !Number.isFinite(Date.parse(p.acquired_at)))) throw new Error('检索来源取得记录格式异常。');
    acquisition=structuredClone(value);
  }
  if (event.type === 'page') {
    const totalFields = ['reported_total','upstream_count','invalid_count','duplicate_count'];
    if (!object(event.totals) || totalFields.some(key=>!Number.isSafeInteger(event.totals[key]) || event.totals[key]<0)) throw new Error('检索统计记录格式异常。');
    const ids = new Set(record.papers.map(p => p.id));
    for (const paper of event.papers) {
      if (typeof paper.id !== 'string' || ids.has(paper.id)) throw new Error('候选记录重复或无效。');
      ids.add(paper.id);
    }
    record.papers.push(...event.papers);
    for (const key of totalFields) record[key] = event.totals[key];
    state.hasPage = true;
  } else if (event.type === 'scores') {
    if (!object(event.rerank)) throw new Error('评分运行记录格式异常。');
    const byId = new Map(record.papers.map(p => [p.id,p]));
    const seen = new Set();
    const fields = ['raw_score','score','display_group','rerank_rank','unscored_reason','tokens_before','tokens_after','truncated','passage_used','input_ids'];
    for (const update of event.papers) {
      if (!byId.has(update.id) || seen.has(update.id)) throw new Error('评分对应的候选记录不存在或重复。');
      seen.add(update.id);
    }
    // Validate the complete event before touching the last good checkpoint.
    for (const update of event.papers) {
      const paper = byId.get(update.id);
      for (const key of fields) if (Object.hasOwn(update,key)) paper[key] = update[key];
    }
    rankScoredPapers(record);
    record.rerank = event.rerank;
  } else throw new Error('检索事件格式异常。');
  record.coverage = event.coverage;
  if (acquisition) record.source_acquisition=acquisition;
  return state;
}

export function interruptedRecord(state, reason) {
  if (!state.hasPage || !state.record) return null;
  const record = structuredClone(state.record);
  const c = record.coverage;
  // Page-level scores may arrive before later database pages have been fetched.
  // Prefer explicit acquisition state; old streams still carry a terminal stop reason.
  const acquisitionStatus = record.source_acquisition?.status;
  const fetchingFinished = acquisitionStatus
    ? acquisitionStatus !== 'fetching'
    : c.stage === 'done' || Boolean(c.stop_reason);
  if (!fetchingFinished) { c.status = 'partial'; c.stop_reason = reason; }
  else c.status = c.stop_reason === 'exhausted' ? 'complete' : 'partial';
  if (record.source_acquisition?.status==='fetching') {
    // Keep backend acquisition times; stopping the browser is not a new fetch.
    record.source_acquisition.status=c.status==='complete'
      ? record.reported_total===0?'no_results':'succeeded'
      : c.pages_fetched>0?'partial':'failed';
  }
  c.operation_stop_reason = reason; c.operation_complete = false; c.stage = 'done';
  c.finished_at = new Date().toISOString();
  const scored = rankScoredPapers(record);
  const scoringError = record.rerank?.error;
  for (const paper of record.papers) if (paper.abstract_status === 'available' && paper.raw_score === null) paper.unscored_reason = scoringError?.code || reason;
  c.fetched_count = record.upstream_count;
  c.valid_count = record.papers.length; c.scored_count = scored.length;
  c.eligible_count = record.papers.filter(p=>p.abstract_status==='available').length;
  c.unscored_count = record.papers.length-scored.length;
  c.remaining_reported = c.page_overlap_count ? null : Math.max(0,(c.reported_total_max ?? record.reported_total ?? 0)-record.upstream_count);
  if (c.scored_count < c.eligible_count) record.rerank = {...record.rerank,
    status:scored.length?'partial':'failed', error:scoringError || {code:reason,message:`${stopText(reason)}，已获取记录和评分保留。`}};
  return record;
}

export async function readSearchResponse(response, onEvent) {
  if (!response.ok || !response.headers.get('content-type')?.includes('application/x-ndjson')) {
    let record;
    try { record = await response.json(); } catch { throw new Error('本地服务返回了无法读取的结果。'); }
    if (!response.ok) throw sourceError(record.error);
    onEvent({type:'complete',record}); return record;
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '', received = 0;
  const consume = line => {
    let event;
    try { event = JSON.parse(line); } catch { throw new Error('检索连接中断或事件格式异常。'); }
    if (event.type === 'error') throw sourceError(event.error);
    onEvent(event);
    return event.type === 'complete' ? event.record : null;
  };
  try {
    while (true) {
      const {done,value} = await reader.read();
      if (value) {
        received += value.byteLength;
        if (received > 256*1024*1024) throw new Error('检索记录超过浏览器本次接收上限。');
      }
      buffer += decoder.decode(value,{stream:!done});
      if (buffer.length > 128*1024*1024) throw new Error('检索单条事件超过处理上限。');
      let newline;
      while ((newline=buffer.indexOf('\n'))>=0) {
        const line=buffer.slice(0,newline).trim(); buffer=buffer.slice(newline+1);
        if (!line) continue;
        const result=consume(line); if(result) return result;
      }
      if (done) {
        if (buffer.trim()) {const result=consume(buffer);if(result)return result;}
        throw new Error('检索连接中断，尚未收到完成记录。');
      }
    }
  } finally { await reader.cancel().catch(()=>{}); reader.releaseLock(); }
}
