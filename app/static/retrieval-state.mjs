const FACT_FIELDS = ['goals', 'contexts', 'existing_conditions', 'constraints'];
const LABELS = {problem: '技术问题', goals: '目标', contexts: '应用场景', existing_conditions: '已有条件', constraints: '限制条件'};
const copy = value => structuredClone(value);
const fingerprint = value => JSON.stringify(value);
const textOf = item => (typeof item === 'string' ? item : item?.text || '').trim();

export function knownDemand(draft) {
  return {problem: (draft.problem || '').trim(), ...Object.fromEntries(FACT_FIELDS.map(field =>
    [field, (draft[field] || []).map(textOf).filter(Boolean)]))};
}

export function knownDemandText(draft) {
  return Object.entries(knownDemand(draft)).flatMap(([field, value]) => {
    const text = Array.isArray(value) ? value.join('；') : value;
    return text ? [`${LABELS[field]}：${text}`] : [];
  }).join('\n');
}

export function defaultRankingQuery(draft) {
  return (draft.problem || '').trim();
}

export function createRetrievalState(draft) {
  return {query: '', ranking_query: '', query_origin: 'manual', ranking_query_origin: 'default',
    demand: copy(draft), demand_key: fingerprint(draft), ranking_basis: fingerprint(draft), plan_basis: null,
    original_search_plan: null, ranking_review_needed: false, plan_review_needed: false,
    request_id: 0, pending: null, record: null, error: null};
}

export function syncDemand(state, draft) {
  const key = fingerprint(draft);
  if (key === state.demand_key) return state;
  return {...state, demand: copy(draft), demand_key: key,
    ranking_review_needed: state.ranking_query_origin === 'manual' && state.ranking_basis !== key,
    plan_review_needed: Boolean(state.original_search_plan && state.plan_basis !== key)};
}

export function editInput(state, field, text) {
  if (!['query', 'ranking_query'].includes(field)) throw new Error('未知检索字段');
  const next = {...state, [field]: text, [`${field}_origin`]: 'manual'};
  if (field === 'query' && state.ranking_query_origin === 'default') next.ranking_query = text.trim();
  if (field === 'ranking_query') {
    next.ranking_basis = state.demand_key;
    next.ranking_review_needed = false;
  }
  return next;
}

export function applySearchPlan(state, plan) {
  return {...state, query: plan.query, query_origin: 'model_assisted', original_search_plan: copy(plan),
    ranking_query: state.ranking_query_origin === 'default' ? plan.query.trim() : state.ranking_query,
    plan_basis: state.demand_key, plan_review_needed: false};
}

export function useSearchTopic(state) {
  return {...state, ranking_query: state.query.trim(), ranking_query_origin: 'default',
    ranking_basis: state.demand_key, ranking_review_needed: false};
}

export function validateInputs(state) {
  if (!state.query.trim() || Array.from(state.query.trim()).length > 200) return '请填写非空检索词，最多 200 字符。';
  if (!state.ranking_query.trim() || Array.from(state.ranking_query.trim()).length > 600) return '请填写非空的本次匹配需求，最多 600 字符；请手动缩短，内容不会自动截断。';
  return null;
}

export function beginSearch(state) {
  const error = validateInputs(state);
  if (error) throw new Error(error);
  const pending = {query: state.query.trim(), ranking_query: state.ranking_query.trim(), demand_snapshot: copy(state.demand),
    query_origin: state.query_origin, ranking_query_origin: state.ranking_query_origin};
  if (state.original_search_plan) pending.original_search_plan = copy(state.original_search_plan);
  return {...state, request_id: state.request_id + 1, pending, error: null};
}

export function acceptSearch(state, requestId, response) {
  if (requestId !== state.request_id || !state.pending) return state;
  return {...state, record: {...copy(response), ...copy(state.pending)}, pending: null, error: null};
}

export function failSearch(state, requestId, message) {
  if (requestId !== state.request_id || !state.pending) return state;
  return {...state, pending: null, error: message};
}

export function cancelSearch(state, message) {
  return {...state, request_id: state.request_id + 1, pending: null, error: message};
}

export function isRecordStale(state) {
  return Boolean(state.record && (fingerprint(state.record.demand_snapshot) !== state.demand_key ||
    state.record.query !== state.query.trim() || state.record.ranking_query !== state.ranking_query.trim()));
}

export function papersForGroup(papers, group, order = 'original') {
  const selected = papers.filter(paper => paper.display_group === group);
  return selected.sort((left, right) => order === 'bge' && group !== 'unscored'
    ? right.raw_score - left.raw_score || left.original_rank - right.original_rank
    : left.original_rank - right.original_rank);
}

export function buildRetrievalExport(state, nowISO) {
  if (!state.record) throw new Error('请先完成一次论文检索。');
  return {...copy(state.record), schema_version: 'paper-search/3.0', exported_at: nowISO,
    display_rule_note: '分区阈值由用户指定，未经真实文献校准。展示分表示本次主题相关性排序，不是工业匹配概率或技术成功概率。'};
}
