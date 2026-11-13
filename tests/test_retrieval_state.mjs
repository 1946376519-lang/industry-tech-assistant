import test from 'node:test';
import assert from 'node:assert/strict';
import * as retrieval from '../app/static/retrieval-state.mjs';

const draft = () => ({problem: '降低风机噪声', goals: [{text: '低于60分贝', source_quote: null, origin: 'manual'}], contexts: [{text: '室内'}], existing_conditions: [{text: '保留主机'}], constraints: [{text: '每台200元'}], open_questions: ['转速待确认']});
const response = (papers = []) => ({provider: 'OpenAlex', retrieved_at: '2026-10-20T01:00:00Z', query: 'fan noise', ranking_query: '降低风机噪声', reported_total: 100, upstream_count: papers.length, invalid_count: 0, duplicate_count: 0, papers, rerank: {status: 'succeeded', metadata: {model: 'BAAI/bge-reranker-v2-m3', revision: 'fixed'}}, score_transform: 'tanh_half_logit_v1', thresholds: {recommended: {lower: 0, upper: 1}}});

test('paper ranking follows the query while demand snapshots retain all known conditions', () => {
  assert.equal(typeof retrieval.createRetrievalState, 'function');
  assert.deepEqual(retrieval.knownDemand(draft()), {problem: '降低风机噪声', goals: ['低于60分贝'], contexts: ['室内'], existing_conditions: ['保留主机'], constraints: ['每台200元']});
  assert.equal(retrieval.defaultRankingQuery(draft()), '降低风机噪声');
  const pending = retrieval.beginSearch(retrieval.editInput(retrieval.createRetrievalState(draft()), 'query', 'fan noise')).pending;
  assert.equal(pending.ranking_query, 'fan noise');
  assert.equal(pending.demand_snapshot.constraints[0].text, '每台200元');
  assert.equal(pending.demand_snapshot.goals[0].text, '低于60分贝');
  const long = draft(); long.problem = '长'.repeat(700);
  let state = retrieval.createRetrievalState(long);
  assert.equal(state.ranking_query, '');
  assert.equal(state.demand.problem, '长'.repeat(700));
  state = retrieval.editInput(state, 'ranking_query', long.problem);
  assert.equal(state.ranking_query, '长'.repeat(700));
  assert.match(retrieval.validateInputs({...state, query: 'fan'}), /600/);
});

test('core problem whitespace is trimmed without silently clipping a long problem', () => {
  assert.equal(retrieval.defaultRankingQuery({...draft(), problem: '  恢复工业网络通信  '}), '恢复工业网络通信');
  assert.equal(retrieval.defaultRankingQuery({...draft(), problem: '长'.repeat(700)}), '长'.repeat(700));
});

test('paper default topic survives card changes while manual ranking and model query need review', () => {
  let state = retrieval.editInput(retrieval.createRetrievalState(draft()), 'query', 'fan noise');
  const changed = draft(); changed.problem = '减少振动';
  state = retrieval.syncDemand(state, changed);
  assert.equal(state.ranking_query, 'fan noise');
  state = retrieval.editInput(state, 'ranking_query', '人工匹配需求');
  state = retrieval.applySearchPlan(state, {query: 'vibration', explanation_zh: '按对象检索', terms: [{zh: '振动', en: 'vibration'}], model: 'deepseek', generated_at: '2026-10-20'});
  const next = retrieval.syncDemand(state, draft());
  assert.equal(next.ranking_query, '人工匹配需求');
  assert.equal(next.query, 'vibration');
  assert.equal(next.ranking_review_needed, true);
  assert.equal(next.plan_review_needed, true);
});

test('search fixes an independent demand snapshot and ignores cancelled or older responses', () => {
  const card = draft();
  let state = retrieval.editInput(retrieval.createRetrievalState(card), 'query', '  fan noise  ');
  state = retrieval.beginSearch(state);
  const oldId = state.request_id;
  card.goals[0].text = '55分贝';
  assert.equal(state.pending.demand_snapshot.goals[0].text, '低于60分贝');
  state = retrieval.cancelSearch(state, '超时');
  assert.equal(retrieval.acceptSearch(state, oldId, response()), state);
  state = retrieval.beginSearch(state);
  assert.equal(retrieval.acceptSearch(state, oldId, response()), state);
  state = retrieval.acceptSearch(state, state.request_id, response());
  assert.equal(state.record.query, 'fan noise');
  assert.equal(state.record.demand_snapshot.goals[0].text, '低于60分贝');
});

test('input edits mark previous results stale and failed searches preserve their old snapshot', () => {
  let state = retrieval.editInput(retrieval.createRetrievalState(draft()), 'query', 'fan noise');
  state = retrieval.beginSearch(state);
  state = retrieval.acceptSearch(state, state.request_id, response());
  assert.equal(retrieval.isRecordStale(state), false);
  state = retrieval.editInput(state, 'query', 'fan vibration');
  assert.equal(retrieval.isRecordStale(state), true);
  state = retrieval.beginSearch(state);
  const oldRecord = state.record;
  state = retrieval.failSearch(state, state.request_id, '检索失败');
  assert.equal(state.record, oldRecord);
  assert.equal(state.record.query, 'fan noise');
  state = retrieval.beginSearch(state);
  state = retrieval.acceptSearch(state, state.request_id, response([]));
  assert.equal(state.record.papers.length, 0);
  assert.equal(state.record.query, 'fan vibration');
});

test('grouping uses backend labels and same-set order uses raw score even when display scores tie', () => {
  const papers = [
    {id: 'a', display_group: 'recommended', original_rank: 1, raw_score: 40, score: 1, rerank_rank: 2},
    {id: 'b', display_group: 'recommended', original_rank: 2, raw_score: 50, score: 1, rerank_rank: 1},
    {id: 'c', display_group: 'supplementary', original_rank: 3, raw_score: -0.00001, score: -0.000005},
    {id: 'd', display_group: 'below_threshold', original_rank: 4, raw_score: -2, score: -0.76},
    {id: 'e', display_group: 'unscored', original_rank: 5, raw_score: null, score: null},
  ];
  assert.deepEqual(retrieval.papersForGroup(papers, 'recommended', 'bge').map(p => p.id), ['b', 'a']);
  assert.deepEqual(retrieval.papersForGroup(papers, 'recommended', 'original').map(p => p.id), ['a', 'b']);
  assert.deepEqual(retrieval.papersForGroup(papers, 'supplementary', 'bge').map(p => p.id), ['c']);
  assert.deepEqual(retrieval.papersForGroup(papers, 'unscored').map(p => p.id), ['e']);
});

test('complete export retains hidden low scores and full abstracts independently of later edits', () => {
  const papers = [{id: 'low', display_group: 'below_threshold', abstract: '完整摘要', passage_used: '评分片段', input_ids: [1, 2], raw_score: -2, score: -0.76}];
  let state = retrieval.editInput(retrieval.createRetrievalState(draft()), 'query', 'fan noise');
  state = retrieval.beginSearch(state);
  state = retrieval.acceptSearch(state, state.request_id, response(papers));
  const changed = draft(); changed.problem = '新问题';
  state = retrieval.syncDemand(state, changed);
  const exported = retrieval.buildRetrievalExport(state, '2026-10-20T02:00:00Z');
  assert.equal(exported.schema_version, 'paper-search/3.0');
  assert.equal(exported.demand_snapshot.problem, '降低风机噪声');
  assert.equal(exported.papers[0].id, 'low');
  assert.equal(exported.papers[0].abstract, '完整摘要');
  assert.equal(exported.ranking_query_origin, 'default');
  exported.papers[0].abstract = '改变';
  assert.equal(state.record.papers[0].abstract, '完整摘要');
});

test('validation counts Unicode characters and rejects blank or long input without silent clipping', () => {
  const state = retrieval.createRetrievalState(draft());
  assert.match(retrieval.validateInputs(state), /检索词/);
  assert.equal(retrieval.validateInputs({...state, query: '😀'.repeat(200), ranking_query: '😀'.repeat(600)}), null);
  assert.match(retrieval.validateInputs({...state, query: 'x'.repeat(201)}), /200/);
  assert.match(retrieval.validateInputs({...state, query: 'x', ranking_query: ' '}), /匹配需求/);
});
