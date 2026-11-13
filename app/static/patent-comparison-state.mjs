import {PATENT_PROVIDER, PATENT_SOURCE} from './patent-state.mjs';
import {checkedEvidenceSource, evidenceManifest, evidenceSourceHash} from './patent-evidence-state.mjs';
import {evidenceSourceUnits, hasEvidenceText} from './evidence-units.mjs';

const SCHEMA = 'patent-condition-comparison/1.0';
const CATEGORIES = ['goal', 'context', 'existing', 'constraint', 'other'];
const REQUIREMENTS = ['mandatory', 'preference', 'context'];
const STATUS = ['consistent', 'conflict', 'insufficient'];
const FACTS = [
  ['goals', 'goal', 'preference'], ['contexts', 'context', 'context'],
  ['existing_conditions', 'existing', 'context'], ['constraints', 'constraint', 'mandatory'],
];
const UNVERIFIED = ['附图', 'PDF', '法律状态', '工程试验'];
const copy = value => structuredClone(value);
const same = (left, right) => JSON.stringify(left) === JSON.stringify(right);
const length = value => Array.from(value).length;
const fail = message => { throw Error(message); };
const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);

function text(value, label, max, empty = false) {
  if (typeof value !== 'string' || (!empty && !hasEvidenceText(value)) || length(value) > max) {
    fail(`${label}为空或长度超出限制（最多${max}字符）。`);
  }
  return value;
}

function exact(value, fields, label) {
  if (!object(value) || !same(Object.keys(value).sort(), [...fields].sort())) {
    fail(`${label}字段不完整或包含额外字段。`);
  }
  return value;
}

function strings(value, label, maxItems = 50, maxLength = 2000) {
  if (!Array.isArray(value) || value.length > maxItems) fail(`${label}数量不符合限制。`);
  return value.map(item => text(item, label, maxLength));
}

function condition(value) {
  exact(value, ['condition_id', 'text', 'category', 'requirement'], '条件');
  if (typeof value.condition_id !== 'string' || !/^c[0-9]{4}$/.test(value.condition_id)) fail('条件编号无效。');
  if (!CATEGORIES.includes(value.category) || !REQUIREMENTS.includes(value.requirement)) fail('条件类别或要求类型无效。');
  return {condition_id: value.condition_id, text: text(value.text, '条件原句', 300),
    category: value.category, requirement: value.requirement};
}

function inputFor(state) {
  if (!state.draft?.loaded) fail('请先从需求卡载入并核对条件。');
  const selected = state.draft.conditions.filter(item => item.selected);
  if (selected.length < 1 || selected.length > 8) fail('每次请选择1–8条条件，不会自动截断。');
  const conditions = selected.map(item => condition({condition_id: item.condition_id,
    text: item.text, category: item.category, requirement: item.requirement}));
  if (new Set(conditions.map(item => item.condition_id)).size !== conditions.length) fail('条件编号重复。');
  return {need_context: text(state.draft.need_context, '需求背景', 2000),
    conditions_confirmed: true, conditions};
}

function originsFor(state, input) {
  return Object.fromEntries(input.conditions.map(item => [item.condition_id,
    copy(state.draft.conditions.find(draft => draft.condition_id === item.condition_id).origin)]));
}

function route(source) {
  const query = text(source?.query, '来源检索词', 100);
  if (!['title', 'abstract'].includes(source.field) || !Number.isInteger(source.page) || source.page < 1
    || source.page > 500 || !Number.isInteger(source.position) || source.position < 0 || source.position > 9
    || !/^CN[0-9]{7,12}[A-Z][0-9]?$/.test(source.publication_number)) fail('正文来源位置无效。');
  return {query, field: source.field, page: source.page, position: source.position,
    publication_number: source.publication_number};
}

function sourceDetails(source) {
  const manifest = checkedEvidenceSource(source);
  if (source.provider !== PATENT_PROVIDER || source.source_url !== PATENT_SOURCE) fail('请使用已核对的官方专利正文。');
  const missing = ['claims', 'description'].filter(field => !manifest[field].length);
  const missingSections = strings(source.missing_sections, '原文缺失部分', 2, 20);
  if (!same([...missing].sort(), [...missingSections].sort())
    || new Set(missingSections).size !== missingSections.length
    || manifest.status !== (missing.length ? 'partial' : 'available')) fail('原文状态与缺失部分不一致。');
  return {route: route(source), manifest, missing_sections: missingSections,
    warnings: strings(source.warnings, '原文提醒')};
}

function parentIdentity(parent) {
  return {schema_version: parent.schema_version, publication_number: parent.publication_number,
    title: parent.title ?? parent.source_snapshot.title,
    generated_at: text(parent.generated_at, '父证据卡生成时间', 100),
    source_hash: parent.source_snapshot.source_hash,
    source_location: route(parent.source_snapshot),
    need_snapshot: parent.need_snapshot ?? null, ranking_query: parent.ranking_query ?? null};
}

function contextSnapshot(context) {
  if (!object(context?.demand)) fail('请先准备当前需求卡。');
  text(context.record_identity, '检索记录身份', 1000000);
  if (context.parent_pending) fail('父证据卡有待采用稿，请先采用或保留当前卡。');
  const parent = context.parent_run;
  if (!parent || !['patent-evidence-card/1.0', 'patent-evidence-card/1.1'].includes(parent.schema_version)) {
    fail('请先采用当前专利的证据卡，再生成企业条件对照。');
  }
  const loaded = sourceDetails(context.fulltext), parentSource = sourceDetails(parent.source_snapshot);
  if (parent.publication_number !== loaded.manifest.publication_number
    || !same(loaded, parentSource)
    || typeof parent.source_snapshot.source_hash !== 'string'
    || !/^[0-9a-f]{64}$/.test(parent.source_snapshot.source_hash)) {
    fail('当前正文与已采用证据卡的来源或位置不一致，请重新核对。');
  }
  return {demand_card_snapshot: copy(context.demand), record_identity: context.record_identity,
    parent_evidence: parentIdentity(parent), source: loaded};
}

export function comparisonAvailability(context) {
  try { contextSnapshot(context); return null; }
  catch (error) { return error.message; }
}

function fingerprint(state, context) {
  return JSON.stringify({draft: state.draft, context: contextSnapshot(context)});
}

function stillCurrent(state, context, expected) {
  if (!state.confirmed) return false;
  try { return fingerprint(state, context) === expected; }
  catch { return false; }
}

export function createComparisonState() {
  return {draft: {loaded: false, need_context: '', conditions: [], next_id: 1},
    confirmed: false, pending: null, entry: null, error: null};
}

export function loadComparisonConditions(state, context, replace = false) {
  if (state.draft.loaded && !replace) fail('已有条件草稿，请明确确认重新载入并替换。');
  if (!object(context?.demand)) fail('请先准备当前需求卡。');
  let next = state.draft.next_id;
  const conditions = [];
  for (const [field, category, requirement] of FACTS) {
    const items = context.demand[field] ?? [];
    if (!Array.isArray(items)) fail('需求卡事实条件格式无效。');
    items.forEach((item, index) => {
      const value = typeof item === 'string' ? item : item?.text;
      if (typeof value !== 'string') fail('需求卡条件须为文字。');
      if (next > 9999) fail('条件编号已达上限，请开始新的编辑会话。');
      conditions.push({condition_id: `c${String(next++).padStart(4, '0')}`, text: value,
        category, requirement, selected: false,
        origin: {field, index, original_text: value, edited: false}});
    });
  }
  if (conditions.length <= 8) conditions.forEach(item => { item.selected = true; });
  return {...state, draft: {loaded: true, need_context: context.demand.problem ?? '', conditions, next_id: next},
    confirmed: false, confirmation: null, error: null};
}

export function editComparison(state, action) {
  const draft = copy(state.draft);
  if (!draft.loaded) fail('请先载入需求条件。');
  if (action.type === 'context') {
    if (typeof action.text !== 'string') fail('需求背景须为文字。');
    draft.need_context = action.text;
  } else if (action.type === 'add') {
    if (draft.next_id > 9999) fail('条件编号已达上限。');
    draft.conditions.push({condition_id: `c${String(draft.next_id++).padStart(4, '0')}`,
      text: '', category: 'other', requirement: 'context', selected: true,
      origin: {field: 'manual', index: null, original_text: '', edited: true}});
  } else if (action.type === 'remove' || action.type === 'item') {
    const item = draft.conditions.find(value => value.condition_id === action.id);
    if (!item) fail('找不到要修改的条件。');
    if (action.type === 'remove') draft.conditions = draft.conditions.filter(value => value.condition_id !== action.id);
    else {
      if (!['text', 'category', 'requirement', 'selected'].includes(action.field)) fail('未知条件编辑字段。');
      if (action.field === 'text' && typeof action.value !== 'string') fail('条件原句须为文字。');
      if (action.field === 'selected' && typeof action.value !== 'boolean') fail('条件选择须为布尔值。');
      if (action.field === 'category' && !CATEGORIES.includes(action.value)) fail('条件类别无效。');
      if (action.field === 'requirement' && !REQUIREMENTS.includes(action.value)) fail('要求类型无效。');
      item[action.field] = action.value;
      if (action.field === 'text') item.origin.edited = true;
    }
  } else fail('未知条件编辑操作。');
  return {...state, draft, confirmed: false, confirmation: null, error: null};
}

export function confirmComparison(state, context, checked = true) {
  if (!checked) return {...state, confirmed: false, confirmation: null};
  const input = inputFor(state), snapshot = contextSnapshot(context);
  return {...state, confirmed: true, error: null, confirmation: {
    fingerprint: fingerprint(state, context), confirmed_input: copy(input),
    condition_origins: originsFor(state, input), ...snapshot}};
}

export async function beginComparison(state, context, requestId) {
  if (state.pending) fail('已有条件对照请求正在执行。');
  if (state.entry?.pending_revision) fail('请先采用新稿或保留当前稿，再次生成。');
  if (!state.confirmed || !state.confirmation
    || !stillCurrent(state, context, state.confirmation.fingerprint)) fail('输入或来源已变化，请重新核对并确认条件。');
  const captured = state.confirmation.fingerprint, basis = copy(state.confirmation);
  const sourceHash = await evidenceSourceHash(context.fulltext);
  if (!stillCurrent(state, context, captured)) fail('核对期间输入或来源已变化，请重新确认。');
  if (sourceHash !== basis.parent_evidence.source_hash) fail('正文哈希与父证据卡不一致，请重新核对。');
  const payload = {...basis.source.route, expected_source_hash: sourceHash, ...copy(basis.confirmed_input)};
  return {...state, pending: {request_id: requestId, payload, fingerprint: captured, basis}, error: null};
}

export function comparisonPayload(state) {
  if (!state.pending) fail('没有待执行的条件对照请求。');
  return copy(state.pending.payload);
}

function checkedSelection(value, input, registry) {
  exact(value, ['comparisons'], '模型选择');
  if (!Array.isArray(value.comparisons) || value.comparisons.length !== input.conditions.length) {
    fail('模型选择的条件数量不一致。');
  }
  const expectedIds = new Set(input.conditions.map(item => item.condition_id)), seen = new Set();
  let totalLength = 0;
  const comparisons = value.comparisons.map(item => {
    exact(item, ['condition_id', 'status', 'explanation', 'unit_ids', 'follow_up_question'], '模型选择条目');
    if (!expectedIds.has(item.condition_id) || seen.has(item.condition_id)) fail('模型选择条件编号未知、遗漏或重复。');
    seen.add(item.condition_id);
    if (!STATUS.includes(item.status)) fail('模型初步对照状态无效。');
    const explanation = text(item.explanation, '对照理由', 200);
    const question = item.follow_up_question === null ? null : text(item.follow_up_question, '待补问题', 150);
    if (item.status === 'insufficient' && question === null) fail('信息不足条目必须提供待补问题。');
    if (!Array.isArray(item.unit_ids) || item.unit_ids.length > 3
      || (item.status !== 'insufficient' && item.unit_ids.length === 0)
      || new Set(item.unit_ids).size !== item.unit_ids.length
      || item.unit_ids.some(id => !registry.has(id))) fail('模型选择的引用单元无效、重复或数量不符。');
    totalLength += length(explanation) + (question === null ? 0 : length(question));
    return {condition_id: item.condition_id, status: item.status, explanation,
      unit_ids: [...item.unit_ids], follow_up_question: question};
  });
  if (totalLength > 1200) fail('对照理由与待补问题合计超过1200字符。');
  return {comparisons};
}

function checkedUsage(response) {
  if (response.usage === null) {
    if (response.usage_status !== 'unknown') fail('未知模型token用量状态不一致。');
    return null;
  }
  exact(response.usage, ['prompt_tokens', 'completion_tokens', 'total_tokens'], '模型token用量');
  const usage = response.usage;
  if (response.usage_status !== 'reported'
    || !Object.values(usage).every(value => Number.isSafeInteger(value) && value >= 0)
    || usage.total_tokens !== usage.prompt_tokens + usage.completion_tokens) fail('模型token用量不完整或总数不一致。');
  return {prompt_tokens: usage.prompt_tokens, completion_tokens: usage.completion_tokens, total_tokens: usage.total_tokens};
}

async function checkedResponse(response, pending) {
  exact(response, ['schema_version', 'publication_number', 'title', 'model', 'provider_response_model',
    'generated_at', 'need_context', 'conditions', 'source_snapshot', 'source_units', 'citation_method',
    'acquisition_scope', 'model_selection', 'comparisons', 'citation_check', 'usage', 'usage_status', 'scope_note'], '条件对照响应');
  const {payload, basis} = pending;
  if (response.schema_version !== SCHEMA || response.publication_number !== payload.publication_number
    || response.title !== basis.source.manifest.title || response.need_context !== payload.need_context) {
    fail('条件对照的专利身份或需求与本次请求不一致。');
  }
  if (!Array.isArray(response.conditions) || !same(response.conditions.map(condition), payload.conditions)) {
    fail('返回条件与本次确认的条件顺序或原句不一致。');
  }
  const rawSource = response.source_snapshot, details = sourceDetails(rawSource);
  if (!same(details, basis.source) || rawSource.source_hash !== payload.expected_source_hash
    || await evidenceSourceHash(rawSource) !== payload.expected_source_hash) fail('返回原文身份、位置或哈希不一致。');
  text(rawSource.retrieved_at, '原文读取时间', 100);
  if (response.citation_method !== 'source-unit-selection/1.0') fail('原文引用选择方式无效。');
  const expectedUnits = evidenceSourceUnits(details.manifest);
  if (!Array.isArray(response.source_units) || response.source_units.length !== expectedUnits.length) fail('原文单元清单不完整。');
  const sourceUnits = response.source_units.map(unit => {
    exact(unit, ['unit_id', 'section', 'paragraph_id', 'start', 'end', 'text'], '原文单元');
    return {unit_id: unit.unit_id, section: unit.section, paragraph_id: unit.paragraph_id,
      start: unit.start, end: unit.end, text: unit.text};
  });
  if (!same(sourceUnits, expectedUnits)) fail('原文单元编号、码点位置或文字与正文不一致。');
  exact(response.acquisition_scope, ['missing_sections', 'unverified_materials', 'warnings'], '采集范围');
  const scope = {missing_sections: response.acquisition_scope.missing_sections,
    unverified_materials: response.acquisition_scope.unverified_materials, warnings: response.acquisition_scope.warnings};
  if (!same(scope, {missing_sections: details.missing_sections, unverified_materials: UNVERIFIED, warnings: details.warnings})) {
    fail('采集与未核验范围不一致。');
  }
  const registry = new Map(sourceUnits.map(unit => [unit.unit_id, unit]));
  const selection = checkedSelection(response.model_selection, payload, registry);
  const selectedById = new Map(selection.comparisons.map(item => [item.condition_id, item]));
  if (!Array.isArray(response.comparisons) || response.comparisons.length !== payload.conditions.length) fail('对照条目数量不一致。');
  let citationCount = 0;
  const comparisons = response.comparisons.map((item, index) => {
    exact(item, ['condition', 'status', 'explanation', 'citations', 'follow_up_question'], '程序扩展对照');
    const expectedCondition = payload.conditions[index], selected = selectedById.get(expectedCondition.condition_id);
    if (!same(condition(item.condition), expectedCondition) || item.status !== selected.status
      || item.explanation !== selected.explanation || item.follow_up_question !== selected.follow_up_question) {
      fail('程序扩展对照与模型选择或确认条件不一致。');
    }
    if (!Array.isArray(item.citations) || item.citations.length !== selected.unit_ids.length) fail('扩展引用数量与模型选择不一致。');
    const citations = item.citations.map((citation, citationIndex) => {
      exact(citation, ['unit_id', 'section', 'paragraph_id', 'quote'], '扩展引用');
      const unit = registry.get(selected.unit_ids[citationIndex]);
      const expected = {unit_id: unit.unit_id, section: unit.section, paragraph_id: unit.paragraph_id, quote: unit.text};
      const clean = {unit_id: citation.unit_id, section: citation.section, paragraph_id: citation.paragraph_id, quote: citation.quote};
      if (!same(clean, expected)) fail('扩展引用与模型所选单元、段落或完整原文不一致。');
      citationCount++; return expected;
    });
    return {condition: copy(expectedCondition), status: selected.status, explanation: selected.explanation,
      citations, follow_up_question: selected.follow_up_question};
  });
  exact(response.citation_check, ['status', 'citation_count'], '引用核对');
  if (response.citation_check.status !== 'matched' || response.citation_check.citation_count !== citationCount) fail('引用核对数量不一致。');
  const usage = checkedUsage(response);
  return {schema_version: SCHEMA, publication_number: payload.publication_number, title: response.title,
    model: text(response.model, '模型名称', 200),
    provider_response_model: response.provider_response_model === null ? null : text(response.provider_response_model, '返回模型名称', 200),
    generated_at: text(response.generated_at, '生成时间', 100), need_context: payload.need_context,
    conditions: copy(payload.conditions), source_snapshot: copy(rawSource), source_units: sourceUnits,
    citation_method: 'source-unit-selection/1.0', acquisition_scope: copy(scope), model_selection: selection,
    comparisons, citation_check: {status: 'matched', citation_count: citationCount}, usage,
    usage_status: response.usage_status, scope_note: text(response.scope_note, '适用范围说明', 2000)};
}

export async function acceptComparison(state, context, requestId, response) {
  const pending = state.pending;
  if (!pending || pending.request_id !== requestId || !stillCurrent(state, context, pending.fingerprint)) return state;
  const currentHash = await evidenceSourceHash(context.fulltext);
  if (!stillCurrent(state, context, pending.fingerprint) || state.pending !== pending) return state;
  if (currentHash !== pending.payload.expected_source_hash) fail('当前正文哈希已变化，请重新核对。');
  const result = await checkedResponse(response, pending);
  if (!stillCurrent(state, context, pending.fingerprint) || state.pending !== pending) return state;
  const basis = pending.basis;
  const revision = {result, confirmed_input: copy(basis.confirmed_input),
    condition_origins: copy(basis.condition_origins), parent_evidence: copy(basis.parent_evidence),
    demand_card_snapshot: copy(basis.demand_card_snapshot), record_identity: basis.record_identity};
  const entry = state.entry ? {...state.entry, pending_revision: revision}
    : {revision, review_notes: '', history: [], pending_revision: null, notes_need_review: false};
  return {...state, pending: null, entry, error: null};
}

export function failComparison(state, requestId, message) {
  if (!state.pending || state.pending.request_id !== requestId) return state;
  return {...state, pending: null, error: String(message)};
}

export function comparisonIsStale(state, context) {
  if (!state.entry) return false;
  try {
    const revision = state.entry.revision, snapshot = contextSnapshot(context), input = inputFor(state);
    return !same(revision.confirmed_input, input) || !same(revision.condition_origins, originsFor(state, input))
      || !same(revision.demand_card_snapshot, snapshot.demand_card_snapshot)
      || revision.record_identity !== snapshot.record_identity
      || !same(revision.parent_evidence, snapshot.parent_evidence)
      || !same(evidenceManifest(revision.result.source_snapshot), snapshot.source.manifest)
      || !same(revision.result.acquisition_scope, {missing_sections: snapshot.source.missing_sections,
        unverified_materials: UNVERIFIED, warnings: snapshot.source.warnings});
  } catch { return true; }
}

function entryFor(state) {
  if (!state.entry) fail('该专利尚无可用的条件对照。');
  return state.entry;
}

export function setComparisonNotes(state, value) {
  text(value, '人工备注', 10000, true);
  return {...state, entry: {...entryFor(state), review_notes: value}};
}

export function adoptComparison(state) {
  const entry = entryFor(state);
  if (!entry.pending_revision) fail('没有待采用的条件对照新稿。');
  return {...state, entry: {...entry, revision: copy(entry.pending_revision), pending_revision: null,
    history: [...entry.history, {revision: copy(entry.revision), review_notes: entry.review_notes,
      notes_need_review: Boolean(entry.notes_need_review)}], notes_need_review: Boolean(entry.review_notes)}};
}

export function keepComparison(state) {
  return {...state, entry: {...entryFor(state), pending_revision: null}};
}

export function buildComparisonExport(state, context, nowISO) {
  return {schema_version: SCHEMA, exported_at: nowISO, stale: comparisonIsStale(state, context), ...copy(entryFor(state))};
}

// Read-only validation of an adopted revision, including its original expanded citations.
export async function checkComparisonRevisionForReuse(revision, context) {
  try {
    const frozen = copy(revision), result = frozen.result, input = frozen.confirmed_input;
    exact(input, ['need_context', 'conditions_confirmed', 'conditions'], '冻结确认输入');
    if (input.conditions_confirmed !== true || input.need_context !== result.need_context
      || !same(input.conditions, result.conditions)) fail('冻结确认条件与采用结果不一致。');
    if (!Array.isArray(input.conditions) || input.conditions.length < 1 || input.conditions.length > 8
      || new Set(input.conditions.map(item => item.condition_id)).size !== input.conditions.length) fail('冻结条件数量或ID无效。');
    const source = sourceDetails(result.source_snapshot), parent = frozen.parent_evidence;
    if (!parent || parent.publication_number !== result.publication_number || parent.title !== result.title
      || parent.source_hash !== result.source_snapshot.source_hash || !same(parent.source_location, source.route)) {
      fail('冻结父证据身份与采用来源不一致。');
    }
    text(frozen.record_identity, '冻结检索身份', 1000000);
    if (!object(frozen.demand_card_snapshot) || !object(frozen.condition_origins)
      || !same(Object.keys(frozen.condition_origins).sort(), input.conditions.map(item => item.condition_id).sort())) {
      fail('冻结需求或条件来源不完整。');
    }
    const basis = {...frozen, source};
    const payload = {...source.route, ...copy(input), expected_source_hash: await evidenceSourceHash(result.source_snapshot)};
    const checked = await checkedResponse(result, {basis, payload});
    const current = contextSnapshot({...context, parent_pending: false});
    if (!same(frozen.parent_evidence, current.parent_evidence)
      || !same(frozen.demand_card_snapshot, current.demand_card_snapshot)
      || frozen.record_identity !== current.record_identity || !same(source, current.source)) {
      throw Object.assign(Error('采用条件对照与当前需求、父卡或来源版本不同。'), {kind: 'stale'});
    }
    return {...frozen, result: checked};
  } catch (error) { if (!error.kind) error.kind = 'invalid_source'; throw error; }
}
