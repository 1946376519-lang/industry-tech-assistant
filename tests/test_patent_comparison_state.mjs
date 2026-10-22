import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';

const comparison = await import('../app/static/patent-comparison-state.mjs').catch(() => null);
const clone = value => structuredClone(value);
const source = () => ({
  query: '尾翼', field: 'title', page: 1, position: 0,
  publication_number: 'CN105835964A', title: '可调尾翼', status: 'available',
  retrieved_at: '2026-10-22T10:00:00Z', provider: 'CNIPA重点产业专利信息服务平台',
  source_url: 'https://chinaip.cnipa.gov.cn/chinaip/index.html',
  claims: [{id: 'cl0001', number: '1', text: '😀首句；重复。重复。'}],
  description: [{id: 'p0001', number: '0001', text: '角度可调。'}],
  missing_sections: [], warnings: [],
});
const canonical = '{"publication_number":"CN105835964A","title":"可调尾翼","status":"available","claims":[{"id":"cl0001","number":"1","text":"😀首句；重复。重复。"}],"description":[{"id":"p0001","number":"0001","text":"角度可调。"}]}';
const hash = createHash('sha256').update(canonical).digest('hex');
const units = () => [
  {unit_id: 'u000001', section: 'claims', paragraph_id: 'cl0001', start: 0, end: 4, text: '😀首句；'},
  {unit_id: 'u000002', section: 'claims', paragraph_id: 'cl0001', start: 4, end: 7, text: '重复。'},
  {unit_id: 'u000003', section: 'claims', paragraph_id: 'cl0001', start: 7, end: 10, text: '重复。'},
  {unit_id: 'u000004', section: 'description', paragraph_id: 'p0001', start: 0, end: 5, text: '角度可调。'},
];
const context = () => ({
  demand: {problem: '提升下压力', goals: ['改善下压力'], contexts: ['道路车辆'],
    existing_conditions: ['已有风洞'], constraints: ['不增加重量'], open_questions: ['是否经济？']},
  record_identity: 'search-session-1', parent_pending: false, fulltext: source(),
  parent_run: {schema_version: 'patent-evidence-card/1.0', publication_number: 'CN105835964A',
    generated_at: '2026-10-22T10:01:00Z', need_snapshot: '原检索需求', ranking_query: '原排序词',
    source_snapshot: {...source(), source_hash: hash}, model_draft: {private: '旧模型解释不得发送'}},
});
function initial(ctx = context()) {
  assert.ok(comparison, '企业条件对照状态模块尚未实现');
  return comparison.loadComparisonConditions(comparison.createComparisonState(), ctx);
}
function confirmed(ctx = context()) {
  return comparison.confirmComparison(initial(ctx), ctx);
}
const apiConditions = () => [
  {condition_id: 'c0001', text: '改善下压力', category: 'goal', requirement: 'preference'},
  {condition_id: 'c0002', text: '道路车辆', category: 'context', requirement: 'context'},
  {condition_id: 'c0003', text: '已有风洞', category: 'existing', requirement: 'context'},
  {condition_id: 'c0004', text: '不增加重量', category: 'constraint', requirement: 'mandatory'},
];
function response(conditions = apiConditions(), need = '提升下压力') {
  const selections = conditions.map((condition, index) => ({condition_id: condition.condition_id,
    status: index === 0 ? 'consistent' : 'insufficient', explanation: '需结合工况核对。',
    unit_ids: index === 0 ? ['u000003'] : [], follow_up_question: index === 0 ? null : '工况是什么？'}));
  return {schema_version: 'patent-condition-comparison/1.0', publication_number: 'CN105835964A',
    title: '可调尾翼', model: 'deepseek-chat', provider_response_model: null,
    generated_at: '2026-10-22T10:02:00Z', need_context: need, conditions: clone(conditions),
    source_snapshot: {...source(), source_hash: hash}, source_units: units(),
    citation_method: 'source-unit-selection/1.0',
    acquisition_scope: {missing_sections: [], unverified_materials: ['附图', 'PDF', '法律状态', '工程试验'], warnings: []},
    model_selection: {comparisons: clone(selections).reverse()},
    comparisons: selections.map((selection, index) => ({condition: clone(conditions[index]),
      status: selection.status, explanation: selection.explanation,
      citations: selection.unit_ids.length ? [{unit_id: 'u000003', section: 'claims', paragraph_id: 'cl0001', quote: '重复。'}] : [],
      follow_up_question: selection.follow_up_question})),
    citation_check: {status: 'matched', citation_count: 1},
    usage: {prompt_tokens: 10, completion_tokens: 5, total_tokens: 15}, usage_status: 'reported',
    scope_note: '这里只对照本次取得的专利文字与用户确认条件；引用位置可核对，解释及工程效果仍需人工验证。'};
}
async function accepted(ctx = context()) {
  const pending = await comparison.beginComparison(confirmed(ctx), ctx, 1);
  return comparison.acceptComparison(pending, ctx, 1, response());
}

test('imports four fact groups without questions and keeps every item when selection exceeds eight', () => {
  const ctx = context(), state = initial(ctx);
  assert.deepEqual(state.draft.conditions.map(item => [item.condition_id, item.category, item.requirement, item.selected]),
    [['c0001', 'goal', 'preference', true], ['c0002', 'context', 'context', true],
      ['c0003', 'existing', 'context', true], ['c0004', 'constraint', 'mandatory', true]]);
  assert.deepEqual(state.draft.conditions[0].origin, {field: 'goals', index: 0, original_text: '改善下压力', edited: false});
  assert.equal(state.draft.need_context, '提升下压力');
  ctx.demand.goals = Array.from({length: 9}, (_, index) => `目标${index}`);
  const many = initial(ctx);
  assert.equal(many.draft.conditions.length, 12);
  assert.ok(many.draft.conditions.every(item => item.selected === false));
  assert.throws(() => comparison.confirmComparison(many, ctx), /1.?8|选择|条件/);
});

test('imports real rich demand-card facts verbatim including empty editable rows and freezes their source metadata', async () => {
  const ctx = context();
  ctx.demand.goals = [{text: '改善下压力', source_quote: '企业原句：改善下压力', origin: 'model'}];
  ctx.demand.contexts = [{text: '道路车辆', source_quote: null, origin: 'manual'}];
  ctx.demand.existing_conditions = [{text: '已有风洞', source_quote: '已有风洞', origin: 'model'}];
  ctx.demand.constraints = [{text: '', source_quote: null, origin: 'manual'}];
  let state = initial(ctx);
  assert.equal(state.draft.conditions.length, 4);
  assert.deepEqual(state.draft.conditions[0].origin,
    {field: 'goals', index: 0, original_text: '改善下压力', edited: false});
  assert.equal(state.draft.conditions[3].text, '');
  assert.throws(() => comparison.confirmComparison(state, ctx), /条件|为空/);
  state = comparison.editComparison(state, {type: 'item', id: 'c0004', field: 'text', value: '不增加重量'});
  state = await comparison.beginComparison(comparison.confirmComparison(state, ctx), ctx, 'rich');
  state = await comparison.acceptComparison(state, ctx, 'rich', response());
  assert.deepEqual(state.entry.revision.demand_card_snapshot.goals[0],
    {text: '改善下压力', source_quote: '企业原句：改善下压力', origin: 'model'});
  ctx.demand.goals[0].source_quote = '外层后来编辑';
  assert.equal(state.entry.revision.demand_card_snapshot.goals[0].source_quote, '企业原句：改善下压力');
});

test('editing preserves original source and stable IDs while reload requires explicit replacement', () => {
  const ctx = context(); let state = initial(ctx);
  state = comparison.editComparison(state, {type: 'item', id: 'c0001', field: 'text', value: ' 人工修改😀 '});
  assert.deepEqual(state.draft.conditions[0].origin, {field: 'goals', index: 0, original_text: '改善下压力', edited: true});
  state = comparison.editComparison(state, {type: 'remove', id: 'c0002'});
  state = comparison.editComparison(state, {type: 'add'});
  const last = state.draft.conditions.at(-1);
  assert.equal(last.condition_id, 'c0005');
  assert.equal(last.category, 'other'); assert.equal(last.requirement, 'context');
  assert.equal(last.origin.field, 'manual');
  ctx.demand.goals = ['变化的需求'];
  assert.throws(() => comparison.loadComparisonConditions(state, ctx), /替换|重新|已有/);
  assert.equal(state.draft.conditions[0].text, ' 人工修改😀 ');
  assert.equal(comparison.loadComparisonConditions(state, ctx, true).draft.conditions[0].text, '变化的需求');
});

test('confirmation validates all selected conditions without truncating Unicode text and edits revoke it', () => {
  const ctx = context(); let state = confirmed(ctx);
  assert.equal(state.confirmed, true);
  for (const action of [{type: 'context', text: '修改背景'}, {type: 'item', id: 'c0001', field: 'selected', value: false},
    {type: 'item', id: 'c0001', field: 'category', value: 'other'}, {type: 'add'}, {type: 'remove', id: 'c0001'}]) {
    assert.equal(comparison.editComparison(state, action).confirmed, false);
  }
  state = comparison.editComparison(state, {type: 'item', id: 'c0001', field: 'text', value: '😀'.repeat(300)});
  assert.equal(comparison.confirmComparison(state, ctx).confirmed, true);
  state = comparison.editComparison(state, {type: 'item', id: 'c0001', field: 'text', value: '😀'.repeat(301)});
  assert.throws(() => comparison.confirmComparison(state, ctx), /长度|300|限制/);
  assert.throws(() => comparison.confirmComparison(comparison.createComparisonState(), ctx), /载入|整理|条件/);
});

test('availability compares adopted parent identity, source, route and official provenance for both old card versions', async () => {
  for (const version of ['patent-evidence-card/1.0', 'patent-evidence-card/1.1']) {
    const ctx = context(); ctx.parent_run.schema_version = version;
    assert.equal(comparison.comparisonAvailability(ctx), null);
    const state = await comparison.beginComparison(confirmed(ctx), ctx, version);
    assert.equal(state.pending.request_id, version);
  }
  for (const mutate of [ctx => ctx.parent_pending = true, ctx => ctx.parent_run = null,
    ctx => ctx.fulltext.claims[0].text = '同公开号而正文不同', ctx => ctx.fulltext.position = 1,
    ctx => ctx.fulltext.provider = '非官方', ctx => ctx.fulltext.publication_number = 'CN9999999A']) {
    const ctx = context(); mutate(ctx);
    assert.equal(typeof comparison.comparisonAvailability(ctx), 'string');
  }
});

test('request contains only server API fields and freezes confirmed origins, parent and demand', async () => {
  const ctx = context(), state = await comparison.beginComparison(confirmed(ctx), ctx, 9);
  assert.deepEqual(comparison.comparisonPayload(state), {query: '尾翼', field: 'title', page: 1, position: 0,
    publication_number: 'CN105835964A', expected_source_hash: hash, need_context: '提升下压力',
    conditions_confirmed: true, conditions: apiConditions()});
  const payload = comparison.comparisonPayload(state); payload.conditions[0].text = '污染';
  assert.equal(comparison.comparisonPayload(state).conditions[0].text, '改善下压力');
  const changed = context(); changed.demand.problem = '新需求';
  await assert.rejects(() => comparison.beginComparison(confirmed(ctx), changed, 10), /变化|重新|确认/);
});

test('accepts shuffled raw selection while preserving input order and repeated non-BMP source locations', async () => {
  const state = await accepted();
  assert.equal(state.pending, null);
  assert.deepEqual(state.entry.revision.result.conditions, apiConditions());
  assert.equal(state.entry.revision.result.model_selection.comparisons[0].condition_id, 'c0004');
  assert.equal(state.entry.revision.result.source_units[2].start, 7);
  assert.equal(state.entry.revision.result.comparisons[0].citations[0].unit_id, 'u000003');
  assert.equal(state.entry.revision.parent_evidence.need_snapshot, '原检索需求');
  assert.equal(state.entry.revision.demand_card_snapshot.problem, '提升下压力');
  assert.deepEqual(state.entry.revision.condition_origins.c0001, {field: 'goals', index: 0, original_text: '改善下压力', edited: false});
});

test('rejects whole responses with invalid source registry, scope, expanded citation or model-selection correspondence', async () => {
  const ctx = context(), pending = await comparison.beginComparison(confirmed(ctx), ctx, 1);
  const mutations = [r => r.source_units[2].start = 4, r => r.source_units.reverse(),
    r => r.source_units[0].unexpected = true, r => r.source_snapshot.position = 1,
    r => r.source_snapshot.source_hash = '0'.repeat(64), r => r.source_snapshot.claims[0].text = '变化',
    r => r.acquisition_scope.unverified_materials = [], r => r.acquisition_scope.warnings = ['编造'],
    r => r.comparisons[0].citations[0].unit_id = 'u000002',
    r => r.comparisons[0].citations[0].quote = '重复', r => r.comparisons[0].explanation = '擅改解释',
    r => r.model_selection.comparisons[3].unit_ids = ['u999999'],
    r => r.model_selection.comparisons.push(clone(r.model_selection.comparisons[0])),
    r => r.model_selection.comparisons[0].condition_id = 'c9999',
    r => r.model_selection.comparisons[0].extra = '伪字段', r => r.conditions.reverse(),
    r => r.comparisons[0].condition.text = '擅改条件', r => r.citation_check.citation_count = 2,
    r => r.need_context = '不同需求', r => r.citation_method = 'model-quote'];
  for (const mutate of mutations) {
    const run = response(); mutate(run);
    await assert.rejects(() => comparison.acceptComparison(pending, ctx, 1, run));
    assert.equal(pending.entry, null);
  }
});

test('requires exact usage status and complete nonnegative integer token counts', async () => {
  const ctx = context(), pending = await comparison.beginComparison(confirmed(ctx), ctx, 1);
  const unknown = response(); unknown.usage = null; unknown.usage_status = 'unknown';
  assert.equal((await comparison.acceptComparison(pending, ctx, 1, unknown)).entry.revision.result.usage, null);
  for (const mutate of [r => r.usage.total_tokens++, r => r.usage.prompt_tokens = -1,
    r => r.usage.completion_tokens = 1.5, r => delete r.usage.total_tokens,
    r => r.usage.extra = 0, r => r.usage_status = 'unknown', r => r.usage = null,
    r => delete r.usage_status]) {
    const run = response(); mutate(run);
    await assert.rejects(() => comparison.acceptComparison(pending, ctx, 1, run), /用量|token|usage|字段/);
  }
});

test('rejects missing questions, zero or duplicate references, unknown statuses and aggregate text overflow', async () => {
  const ctx = context(), pending = await comparison.beginComparison(confirmed(ctx), ctx, 1);
  for (const mutate of [r => r.model_selection.comparisons[0].follow_up_question = null,
    r => r.model_selection.comparisons[3].unit_ids = [],
    r => r.model_selection.comparisons[3].unit_ids = ['u000003', 'u000003'],
    r => r.model_selection.comparisons[0].status = 'passed',
    r => r.model_selection.comparisons[0].explanation = '',
    r => r.model_selection.comparisons[0].explanation = '字'.repeat(201),
    r => r.model_selection.comparisons.forEach(item => {item.explanation = '字'.repeat(200); item.follow_up_question = '问'.repeat(150);})]) {
    const run = response(); mutate(run);
    await assert.rejects(() => comparison.acceptComparison(pending, ctx, 1, run));
  }
});

test('late request IDs and changed demand, source, parent or draft cannot adopt responses', async () => {
  const ctx = context(), pending = await comparison.beginComparison(confirmed(ctx), ctx, 1);
  assert.equal(await comparison.acceptComparison(pending, ctx, 2, response()), pending);
  for (const mutate of [value => value.demand.problem = '新需求', value => value.record_identity = 'another-session',
    value => value.parent_run.generated_at = 'later', value => value.fulltext.claims[0].text = '已改变',
    value => value.parent_pending = true]) {
    const latest = context(); mutate(latest);
    assert.equal(await comparison.acceptComparison(pending, latest, 1, response()), pending);
  }
  const edited = comparison.editComparison(pending, {type: 'context', text: '用户新背景'});
  assert.equal(await comparison.acceptComparison(edited, ctx, 1, response()), edited);
});

async function duringHash(operation, change, hashNumber = 1) {
  const subtle = globalThis.crypto.subtle, original = subtle.digest.bind(subtle);
  let release, entered;
  const gate = new Promise(resolve => { release = resolve; });
  const started = new Promise(resolve => { entered = resolve; });
  let calls = 0;
  Object.defineProperty(subtle, 'digest', {configurable: true, value: async (...args) => {
    if (++calls === hashNumber) {entered(); await gate;}
    return original(...args);
  }});
  try {
    const result = operation(); await started; change(); release(); return await result;
  } finally {delete subtle.digest;}
}

test('begin rechecks live context and draft after asynchronous hashing', async () => {
  const ctx = context(), state = confirmed(ctx);
  await assert.rejects(() => duringHash(() => comparison.beginComparison(state, ctx, 1),
    () => {ctx.demand.problem = '核对期间变化';}), /变化|确认/);
  assert.equal(state.pending, null);
});

test('accept rechecks live context and draft after asynchronous hashing', async () => {
  for (const mutate of [(ctx, state) => ctx.demand.problem = '核对期间变化',
    (ctx, state) => ctx.fulltext.claims[0].text = '同ID不同正文',
    (ctx, state) => ctx.parent_run.generated_at = '换版',
    (ctx, state) => state.draft.conditions[0].text = '核对期间编辑']) {
    const ctx = context(), pending = await comparison.beginComparison(confirmed(ctx), ctx, 1);
    assert.equal(await duringHash(() => comparison.acceptComparison(pending, ctx, 1, response()),
      () => mutate(ctx, pending)), pending);
    assert.equal(pending.entry, null);
  }
});

test('accept rechecks live context after response-source validation also yields to hashing', async () => {
  const ctx = context(), pending = await comparison.beginComparison(confirmed(ctx), ctx, 1);
  const unchanged = await duringHash(() => comparison.acceptComparison(pending, ctx, 1, response()),
    () => {ctx.parent_run.generated_at = '响应校验期间换版';}, 2);
  assert.equal(unchanged, pending);
  assert.equal(unchanged.entry, null);
});

test('selects exactly eight of an untruncated list and accepts eight insufficient rows with no citations', async () => {
  const ctx = context();
  ctx.demand = {problem: '核对八条条件', goals: Array.from({length: 9}, (_, index) => `目标${index + 1}`),
    contexts: [], existing_conditions: [], constraints: [], open_questions: ['不属于事实']};
  let state = initial(ctx);
  for (let index = 1; index <= 8; index++) {
    state = comparison.editComparison(state, {type: 'item', id: `c000${index}`, field: 'selected', value: true});
  }
  const ninth = comparison.editComparison(state, {type: 'item', id: 'c0009', field: 'selected', value: true});
  assert.throws(() => comparison.confirmComparison(ninth, ctx), /1.?8|选择/);
  state = await comparison.beginComparison(comparison.confirmComparison(state, ctx), ctx, 8);
  const conditions = Array.from({length: 8}, (_, index) => ({condition_id: `c000${index + 1}`,
    text: `目标${index + 1}`, category: 'goal', requirement: 'preference'}));
  const run = response(conditions, '核对八条条件');
  for (const item of run.model_selection.comparisons) {
    item.status = 'insufficient'; item.unit_ids = []; item.follow_up_question = '需要哪些工况？';
  }
  for (const item of run.comparisons) {
    item.status = 'insufficient'; item.citations = []; item.follow_up_question = '需要哪些工况？';
  }
  run.citation_check.citation_count = 0;
  const done = await comparison.acceptComparison(state, ctx, 8, run);
  assert.equal(done.entry.revision.result.comparisons.length, 8);
  assert.equal(done.entry.revision.result.citation_check.citation_count, 0);
  assert.equal(done.entry.revision.confirmed_input.conditions.at(-1).condition_id, 'c0008');
});

test('partial sources preserve missing sections and warnings while source and input limits block generation', async () => {
  const ctx = context();
  ctx.fulltext.status = 'partial'; ctx.fulltext.description = [];
  ctx.fulltext.missing_sections = ['description']; ctx.fulltext.warnings = ['说明书尚未取得'];
  const partialCanonical = '{"publication_number":"CN105835964A","title":"可调尾翼","status":"partial","claims":[{"id":"cl0001","number":"1","text":"😀首句；重复。重复。"}],"description":[]}';
  const partialHash = createHash('sha256').update(partialCanonical).digest('hex');
  ctx.parent_run.source_snapshot = {...clone(ctx.fulltext), source_hash: partialHash};
  const pending = await comparison.beginComparison(confirmed(ctx), ctx, 'partial');
  const run = response(); run.source_snapshot = {...clone(ctx.fulltext), source_hash: partialHash};
  run.source_units = units().slice(0, 3);
  run.acquisition_scope.missing_sections = ['description']; run.acquisition_scope.warnings = ['说明书尚未取得'];
  const done = await comparison.acceptComparison(pending, ctx, 'partial', run);
  assert.equal(done.entry.revision.result.source_snapshot.status, 'partial');
  assert.deepEqual(done.entry.revision.result.acquisition_scope.warnings, ['说明书尚未取得']);
  const tooLong = context(); tooLong.fulltext.claims[0].text = '字'.repeat(40001);
  assert.equal(typeof comparison.comparisonAvailability(tooLong), 'string');
  const tooMany = context();
  tooMany.fulltext.claims = Array.from({length: 400}, (_, index) => ({id: `p${index}`, number: null, text: '字'}));
  assert.equal(typeof comparison.comparisonAvailability(tooMany), 'string');
  let state = initial(context());
  state = comparison.editComparison(state, {type: 'context', text: '😀'.repeat(2001)});
  assert.throws(() => comparison.confirmComparison(state, context()), /长度|2000|限制/);
  state = comparison.editComparison(state, {type: 'context', text: '   '});
  assert.throws(() => comparison.confirmComparison(state, context()), /为空|背景/);
});

test('revision bases and pending-version exports never reuse mutable editor, demand or response objects', async () => {
  const ctx = context(), run = response();
  let state = await comparison.beginComparison(confirmed(ctx), ctx, 1);
  state = await comparison.acceptComparison(state, ctx, 1, run);
  run.comparisons[0].explanation = '修改服务器对象';
  ctx.demand.goals[0] = '修改需求卡';
  assert.equal(state.entry.revision.result.comparisons[0].explanation, '需结合工况核对。');
  assert.equal(state.entry.revision.demand_card_snapshot.goals[0], '改善下压力');
  state = comparison.confirmComparison(state, ctx);
  state = await comparison.beginComparison(state, ctx, 2);
  state = await comparison.acceptComparison(state, ctx, 2, response());
  const exported = comparison.buildComparisonExport(state, ctx, 'download');
  assert.equal(exported.revision.demand_card_snapshot.goals[0], '改善下压力');
  assert.equal(exported.pending_revision.demand_card_snapshot.goals[0], '修改需求卡');
  exported.pending_revision.condition_origins.c0001.original_text = '污染';
  assert.equal(state.entry.pending_revision.condition_origins.c0001.original_text, '改善下压力');
});

test('regeneration, adoption and exports keep each revision basis and notes independent', async () => {
  const ctx = context(); let state = comparison.setComparisonNotes(await accepted(ctx), '第一版人工备注');
  state = comparison.editComparison(state, {type: 'item', id: 'c0001', field: 'text', value: '修改目标'});
  state = comparison.confirmComparison(state, ctx);
  state = await comparison.beginComparison(state, ctx, 2);
  const conditions = apiConditions(); conditions[0].text = '修改目标';
  state = await comparison.acceptComparison(state, ctx, 2, response(conditions));
  assert.equal(state.entry.revision.condition_origins.c0001.edited, false);
  assert.equal(state.entry.pending_revision.condition_origins.c0001.edited, true);
  assert.equal(comparison.comparisonIsStale(state, ctx), true);
  await assert.rejects(() => comparison.beginComparison(state, ctx, 3), /待采用|采用|保留/);
  const kept = comparison.keepComparison(state);
  assert.equal(kept.entry.pending_revision, null);
  assert.equal(kept.entry.revision.result.conditions[0].text, '改善下压力');
  state = comparison.adoptComparison(state);
  assert.equal(state.entry.revision.result.conditions[0].text, '修改目标');
  assert.equal(state.entry.history[0].revision.result.conditions[0].text, '改善下压力');
  assert.equal(state.entry.history[0].review_notes, '第一版人工备注');
  assert.equal(state.entry.notes_need_review, true);
  assert.equal(comparison.comparisonIsStale(state, ctx), false);
  ctx.demand.problem = '外部需求又变化';
  const exported = comparison.buildComparisonExport(state, ctx, 'now');
  assert.equal(exported.schema_version, 'patent-condition-comparison/1.0'); assert.equal(exported.stale, true);
  assert.equal(exported.revision.confirmed_input.conditions[0].text, '修改目标');
  assert.equal(exported.history[0].revision.demand_card_snapshot.problem, '提升下压力');
  exported.history[0].revision.result.conditions[0].text = '导出污染';
  assert.equal(state.entry.history[0].revision.result.conditions[0].text, '改善下压力');
});

test('failed generation preserves current revision and notes; notes obey code-point limit', async () => {
  const ctx = context(); let state = comparison.setComparisonNotes(await accepted(ctx), '😀'.repeat(10000));
  state = await comparison.beginComparison(state, ctx, 2);
  assert.equal(comparison.failComparison(state, 99, '过时失败'), state);
  const failed = comparison.failComparison(state, 2, '安全失败文案');
  assert.equal(failed.pending, null); assert.equal(failed.error, '安全失败文案');
  assert.equal(failed.entry.revision.result.conditions[0].text, '改善下压力');
  assert.equal(Array.from(failed.entry.review_notes).length, 10000);
  assert.throws(() => comparison.setComparisonNotes(state, '😀'.repeat(10001)), /限制|长度|10000/);
});
