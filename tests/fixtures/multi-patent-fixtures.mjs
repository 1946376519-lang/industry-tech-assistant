import {createHash} from 'node:crypto';
import {createSmartState} from '../../app/static/patent-smart-state.mjs';
import {beginEvidence, acceptEvidence} from '../../app/static/patent-evidence-state.mjs';
import {evidenceSourceUnits} from '../../app/static/evidence-units.mjs';
import {createComparisonState, loadComparisonConditions, confirmComparison, beginComparison,
  acceptComparison} from '../../app/static/patent-comparison-state.mjs';

const clone = value => structuredClone(value);
export async function makeMultiFixture(count = 3) {
  const demand = {problem: '降低电机温度', goals: ['降低温度'], contexts: ['连续运行'],
    existing_conditions: [], constraints: ['现场无供水'], open_questions: ['需要测量负载']};
  let smart = createSmartState(demand);
  smart.queries = [{query: '电机散热', field: 'title'}];
  smart.record = {need_snapshot: smart.need, ranking_query: smart.ranking_query,
    query_snapshot: clone(smart.queries), demand_snapshot: clone(demand), records: [],
    fulltexts_loaded: {}, evidence_cards: {}, condition_comparisons: {}};
  const contexts = {}, record_identity = 'synthetic-search-session-1';
  for (let i = 0; i < count; i++) {
    const pub = `CN10583596${i}A`;
    const origin = {query: '电机散热', field: 'title', page: 1, position: i,
      source_rank: i + 1, retrieved_at: '2026-10-23T01:00:00Z'};
    const source = {...origin, publication_number: pub, title: `合成散热装置${i + 1}`,
      status: 'available', provider: 'CNIPA重点产业专利信息服务平台',
      source_url: 'https://chinaip.cnipa.gov.cn/chinaip/index.html',
      claims: [{id: 'cl0001', number: '1', text: '😀首句；重复。重复。'}],
      description: [{id: 'p0001', number: '0001', text: '采用风冷。'}], missing_sections: [], warnings: []};
    smart.record.records.push({publication_number: pub, title: source.title, origins: [origin],
      display_group: 'recommended', score: 0.5});
    smart.record.fulltexts_loaded[pub] = source;
    const manifest = {publication_number: pub, title: source.title, status: source.status,
      claims: source.claims, description: source.description};
    const hash = createHash('sha256').update(JSON.stringify(manifest)).digest('hex');
    const units = evidenceSourceUnits(manifest);
    const citation = {unit_id: 'u000003', section: 'claims', paragraph_id: 'cl0001', quote: '重复。'};
    const scope = {missing_sections: [], unverified_materials: ['附图', 'PDF', '法律状态', '工程试验'], warnings: []};
    const evidence = {schema_version: 'patent-evidence-card/1.1', publication_number: pub,
      title: source.title, model: 'synthetic-model', generated_at: '2026-10-23T01:01:00Z',
      need_snapshot: smart.need, ranking_query: smart.ranking_query,
      source_snapshot: {...source, source_hash: hash}, source_units: units,
      citation_method: 'source-unit-selection/1.0', acquisition_scope: scope,
      model_draft: {technical_points: [{text: '原文重复句示例', citations: [citation]}],
        conditions: [], limitations: [], inferences: [],
        relevance: {level: 'unclear', text: '合成材料仅作软件验证。', citations: []}, open_questions: ['需试验核对。']},
      citation_check: {status: 'matched', citation_count: 1}, usage: {prompt_tokens: 10, completion_tokens: 5, total_tokens: 15},
      scope_note: '合成软件测试，不能证明实际工程效果。'};
    smart = await acceptEvidence(await beginEvidence(smart, pub, `e${i}`), `e${i}`, evidence);
    const ctx = {demand: clone(demand), record_identity, parent_pending: false,
      parent_run: smart.record.evidence_cards[pub].run, fulltext: source};
    let comparison = loadComparisonConditions(createComparisonState(), ctx);
    comparison = await beginComparison(confirmComparison(comparison, ctx), ctx, `c${i}`);
    const conditions = clone(comparison.pending.payload.conditions);
    const selections = conditions.map((condition, j) => ({condition_id: condition.condition_id,
      status: ['consistent', 'conflict', 'insufficient'][j], explanation: `合成判断${j + 1}`,
      unit_ids: j < 2 ? ['u000003'] : [], follow_up_question: j === 2 ? '供水条件需核对。' : null}));
    const response = {schema_version: 'patent-condition-comparison/1.0', publication_number: pub,
      title: source.title, model: 'synthetic-model', provider_response_model: null,
      generated_at: '2026-10-23T01:02:00Z', need_context: comparison.pending.payload.need_context,
      conditions, source_snapshot: {...source, source_hash: hash}, source_units: units,
      citation_method: 'source-unit-selection/1.0', acquisition_scope: scope,
      model_selection: {comparisons: selections}, comparisons: selections.map((selection, j) => ({
        condition: conditions[j], status: selection.status, explanation: selection.explanation,
        citations: selection.unit_ids.length ? [clone(citation)] : [], follow_up_question: selection.follow_up_question})),
      citation_check: {status: 'matched', citation_count: 2}, usage: evidence.usage,
      usage_status: 'reported', scope_note: evidence.scope_note};
    comparison = await acceptComparison(comparison, ctx, `c${i}`, response);
    smart.record.condition_comparisons[pub] = comparison;
    contexts[pub] = ctx;
  }
  return {smart_state: smart, record_identity, comparison_contexts: contexts,
    visible_ids: smart.record.records.map(row => row.publication_number)};
}

export function relinkContext(ctx) {
  for (const pub of ctx.visible_ids) {
    ctx.comparison_contexts[pub] = {demand: ctx.smart_state.demand, record_identity: ctx.record_identity,
      parent_pending: Boolean(ctx.smart_state.record.evidence_cards[pub]?.pending_run),
      parent_run: ctx.smart_state.record.evidence_cards[pub]?.run,
      fulltext: ctx.smart_state.record.fulltexts_loaded[pub]};
  }
  return ctx;
}
