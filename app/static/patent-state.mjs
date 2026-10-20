export const PATENT_SOURCE = 'https://chinaip.cnipa.gov.cn/chinaip/index.html';
export const PATENT_PROVIDER = 'CNIPA重点产业专利信息服务平台';
const copy = value => structuredClone(value);
const key = value => JSON.stringify(value);
const strings = value => Array.isArray(value) && value.every(item => typeof item === 'string');
const count = value => Number.isInteger(value) && value >= 0;
const reported = value => value === null || count(value);

export function createPatentState(draft) {
  return {query: '', field: 'title', demand: copy(draft), demand_key: key(draft), request_id: 0,
    pending: null, record: null, error: null, errors: [], fulltext_request_id: 0, fulltext_pending: null, fulltext_errors: {}};
}

export function editPatentInput(state, field, value) {
  if (!['query', 'field'].includes(field)) throw new Error('未知专利检索字段。');
  return {...state, [field]: value};
}

export function syncPatentDemand(state, draft) {
  return key(draft) === state.demand_key ? state : {...state, demand: copy(draft), demand_key: key(draft)};
}

export function validatePatentInputs(state) {
  if (!['title', 'abstract'].includes(state.field)) return '请选择名称或摘要检索字段。';
  if (typeof state.query !== 'string' || !state.query.trim() || Array.from(state.query.trim()).length > 100) return '请填写 1–100 字符的专利检索词；请手动缩短，内容不会自动截断。';
  if (/[<>'&\\/*#@+?=;\-\p{Cc}\p{Cf}]/u.test(state.query)) return '请使用普通关键字，检索词不能包含控制字符或 < > \' & \\ / * # @ + - ? = ;。';
  return null;
}

export function beginPatentSearch(state) {
  const error = validatePatentInputs(state);
  if (error) throw new Error(error);
  return {...state, request_id: state.request_id + 1, pending: {query: state.query.trim(), field: state.field, page: 1, demand_snapshot: copy(state.demand)},
    error: null, fulltext_request_id: state.fulltext_request_id + 1, fulltext_pending: null};
}

export function beginPatentNextPage(state) {
  const record = state.record;
  if (!record) throw new Error('请先检索专利。');
  if (record.received_pages.length >= 500 || record.records.length >= 5000) throw new Error('已达到 500 页 / 5,000 条资源上限，不能继续获取。');
  if (!record.has_next) throw new Error('来源没有报告可获取的下一页。');
  return {...state, request_id: state.request_id + 1, pending: {...copy(record.query_snapshot), page: record.received_pages.at(-1).page + 1,
    demand_snapshot: copy(record.demand_snapshot)}, error: null};
}

export function patentSearchPayload(state) {
  if (!state.pending) throw new Error('没有待执行的专利检索。');
  const {query, field, page} = state.pending;
  return {query, field, page};
}

function checkedRecord(record, page) {
  if (!record || typeof record.publication_number !== 'string' || !record.publication_number.trim() || typeof record.title !== 'string' ||
      record.page !== page || !Number.isInteger(record.position) || record.position < 0 || record.position > 9 ||
      record.source_rank !== (page - 1) * 10 + record.position + 1) throw new Error('专利记录的标识、来源页或原始位置不一致。');
  for (const field of ['applicants', 'ipc']) if (!strings(record[field])) throw new Error('专利记录字段不完整。');
  return {publication_number: record.publication_number, title: record.title,
    application_number: typeof record.application_number === 'string' ? record.application_number : '', applicants: copy(record.applicants),
    publication_date: typeof record.publication_date === 'string' ? record.publication_date : null,
    application_date: typeof record.application_date === 'string' ? record.application_date : null, ipc: copy(record.ipc),
    abstract: typeof record.abstract === 'string' ? record.abstract : '', source_rank: record.source_rank, page, position: record.position,
    source_url: PATENT_SOURCE, fulltext_status: 'not_requested'};
}

function checkedPage(response, pending) {
  if (!response || response.query !== pending.query || response.field !== pending.field || response.page !== pending.page) throw new Error('返回的检索词、字段或来源页与本次请求不一致，原有记录已保留。');
  if (response.page_size !== 10 || !Array.isArray(response.records) || response.records.length > 10 ||
      !reported(response.reported_total) || !reported(response.reported_pages) ||
      typeof response.has_next !== 'boolean' || typeof response.has_previous !== 'boolean' ||
      !['upstream_count', 'invalid_count', 'duplicate_count'].every(field => count(response[field])) || !strings(response.warnings) ||
      typeof response.retrieved_at !== 'string') throw new Error('来源分页数据不完整，原有记录已保留。');
  const records = response.records.map(record => checkedRecord(record, response.page));
  if (new Set(records.map(record => record.position)).size !== records.length) throw new Error('来源页含有重复的原始位置，原有记录已保留。');
  return {provider: PATENT_PROVIDER, source_url: PATENT_SOURCE, retrieved_at: response.retrieved_at, query: response.query, field: response.field,
    page: response.page, page_size: 10, reported_total: response.reported_total, reported_pages: response.reported_pages,
    has_next: response.has_next, has_previous: response.has_previous, upstream_count: response.upstream_count,
    invalid_count: response.invalid_count, duplicate_count: response.duplicate_count, records, warnings: copy(response.warnings)};
}

export function acceptPatentPage(state, requestId, response) {
  if (requestId !== state.request_id || !state.pending) return state;
  const pending = state.pending;
  const received = checkedPage(response, pending);
  const previous = pending.page === 1 ? null : state.record;
  if (pending.page > 1 && (!previous || key(previous.query_snapshot) !== key({query: pending.query, field: pending.field}) ||
      previous.received_pages.at(-1).page + 1 !== pending.page)) throw new Error('返回的来源页不符合本次连续分页请求。');
  const seen = new Set((previous?.records || []).map(record => record.publication_number));
  const records = received.records.filter(record => {
    if (seen.has(record.publication_number)) return false;
    seen.add(record.publication_number); return true;
  });
  if (previous && received.records.length && !records.length) throw new Error('来源返回重复记录页，没有新增专利；分页未推进，请重新核对检索。');
  const duplicates = received.records.length - records.length;
  received.records = records;
  const countChanged = Boolean(previous && (previous.count_changed || previous.reported_total_latest !== received.reported_total || previous.reported_pages_latest !== received.reported_pages));
  const warnings = [...new Set([...(previous?.warnings || []), ...received.warnings,
    ...(countChanged ? ['检索期间来源报告数量发生变化，不能确认取全。'] : []),
    ...(duplicates ? [`第 ${received.page} 页有 ${duplicates} 条跨页或页内重复记录，已按公开号去重。`] : [])])];
  const record = {provider: PATENT_PROVIDER, source_url: PATENT_SOURCE, query_snapshot: {query: pending.query, field: pending.field},
    demand_snapshot: previous ? previous.demand_snapshot : copy(pending.demand_snapshot),
    received_pages: [...(previous?.received_pages || []), received], records: [...(previous?.records || []), ...records],
    reported_total_initial: previous ? previous.reported_total_initial : received.reported_total, reported_total_latest: received.reported_total,
    reported_pages_initial: previous ? previous.reported_pages_initial : received.reported_pages, reported_pages_latest: received.reported_pages,
    count_changed: countChanged, has_next: received.has_next, current_page: received.page,
    upstream_count: (previous?.upstream_count || 0) + received.upstream_count, invalid_count: (previous?.invalid_count || 0) + received.invalid_count,
    duplicate_count: (previous?.duplicate_count || 0) + received.duplicate_count + duplicates,
    fulltexts_loaded: previous?.fulltexts_loaded || {}, warnings};
  return {...state, record, pending: null, error: null, errors: previous ? state.errors : [], fulltext_errors: previous ? state.fulltext_errors : {}};
}

export function failPatentSearch(state, requestId, message) {
  return requestId !== state.request_id || !state.pending ? state : {...state, pending: null, error: message, errors: [...state.errors, message]};
}

export function viewPatentPage(state, page) {
  if (!state.record?.received_pages.some(received => received.page === page)) throw new Error('这页尚未获取。');
  return {...state, record: {...state.record, current_page: page}};
}

export function isPatentRecordStale(state) {
  return Boolean(state.record && (key(state.record.demand_snapshot) !== state.demand_key || state.record.query_snapshot.query !== state.query.trim() || state.record.query_snapshot.field !== state.field));
}

export function beginPatentFulltext(state, publicationNumber) {
  const record = state.record?.records.find(record => record.publication_number === publicationNumber);
  if (!record) throw new Error('专利不在已获取记录中，请重新检索。');
  const {page, position, publication_number} = record;
  return {...state, fulltext_request_id: state.fulltext_request_id + 1,
    fulltext_pending: {...copy(state.record.query_snapshot), page, position, publication_number}};
}

export function patentFulltextPayload(state) {
  if (!state.fulltext_pending) throw new Error('没有待执行的全文请求。');
  return copy(state.fulltext_pending);
}

function checkedSection(section) {
  if (!Array.isArray(section) || !section.every(part => part && typeof part.id === 'string' &&
      (part.number === null || ['string', 'number'].includes(typeof part.number)) && typeof part.text === 'string')) throw new Error('中文全文段落数据不完整。');
  return section.map(({id, number, text}) => ({id, number, text}));
}

export function acceptPatentFulltext(state, requestId, response) {
  if (requestId !== state.fulltext_request_id || !state.fulltext_pending) return state;
  const pending = state.fulltext_pending;
  if (!response || Object.keys(pending).some(field => response[field] !== pending[field]) ||
      !state.record || key(state.record.query_snapshot) !== key({query: pending.query, field: pending.field})) throw new Error('全文标识与选定专利不一致，原有全文已保留。');
  if (!['available', 'partial', 'unavailable'].includes(response.status) || !strings(response.warnings) || !strings(response.missing_sections) ||
      typeof response.retrieved_at !== 'string') throw new Error('中文全文状态数据不完整。');
  const fulltext = {...copy(pending), provider: PATENT_PROVIDER, source_url: PATENT_SOURCE, retrieved_at: response.retrieved_at,
    title: typeof response.title === 'string' ? response.title : '', status: response.status,
    claims: checkedSection(response.claims), description: checkedSection(response.description),
    missing_sections: copy(response.missing_sections), warnings: copy(response.warnings)};
  if (fulltext.status === 'unavailable' && state.record.fulltexts_loaded[pending.publication_number]) {
    return failPatentFulltext(state, requestId, `本次中文全文不可用。${fulltext.warnings.join(' ')} 已保留此前读取的全文。`);
  }
  const fulltextErrors = {...state.fulltext_errors}; delete fulltextErrors[pending.publication_number];
  return {...state, fulltext_pending: null, fulltext_errors: fulltextErrors, record: {...state.record,
    records: state.record.records.map(record => record.publication_number === pending.publication_number ? {...record, fulltext_status: fulltext.status} : record),
    fulltexts_loaded: {...state.record.fulltexts_loaded, [pending.publication_number]: fulltext}}};
}

export function failPatentFulltext(state, requestId, message) {
  return requestId !== state.fulltext_request_id || !state.fulltext_pending ? state : {...state,
    fulltext_errors: {...state.fulltext_errors, [state.fulltext_pending.publication_number]: message}, fulltext_pending: null, errors: [...state.errors, message]};
}

export function buildPatentExport(state, nowISO) {
  const record = state.record;
  if (!record) throw new Error('请先完成一次专利检索。');
  return copy({schema_version: 'cnipa-patent-search/1.0', exported_at: nowISO, provider: record.provider, source_url: record.source_url,
    query_snapshot: record.query_snapshot, demand_snapshot: record.demand_snapshot, received_pages: record.received_pages, records: record.records,
    count_metadata: {received_pages: record.received_pages.length, received_unique_records: record.records.length, current_page: record.current_page,
      reported_total_initial: record.reported_total_initial, reported_total_latest: record.reported_total_latest,
      reported_pages_initial: record.reported_pages_initial, reported_pages_latest: record.reported_pages_latest, count_changed: record.count_changed,
      upstream_count: record.upstream_count, invalid_count: record.invalid_count, duplicate_count: record.duplicate_count,
      has_next: record.has_next, page_limit: 500, record_limit: 5000,
      coverage_note: '只记录用户主动获取的页面与已接收的去重记录；数量不代表已审阅全部命中或全部相关专利。'},
    fulltexts_loaded: record.fulltexts_loaded, warnings: record.warnings, errors: state.errors, fulltext_errors: state.fulltext_errors});
}
