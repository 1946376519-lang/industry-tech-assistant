import test from 'node:test';
import assert from 'node:assert/strict';
import * as patent from '../app/static/patent-state.mjs';

const draft = () => ({problem: '降低风机噪声', goals: [{text: '60 分贝'}], open_questions: ['转速待确认']});
const entry = 'https://chinaip.cnipa.gov.cn/chinaip/index.html';
const item = (number = 'CN100A', page = 1, position = 0) => ({publication_number: number, title: '<风机>降噪', application_number: '2026100', applicants: ['申请人'], publication_date: '2026-01-01', application_date: '2025-01-01', ipc: ['F04D'], abstract: '完整摘要', source_rank: (page - 1) * 10 + position + 1, page, position, source_url: entry, fulltext_status: 'not_requested'});
const page = (number = 1, records = [item('CN100A', number)], extra = {}) => ({provider: 'CNIPA重点产业专利信息服务平台', source_url: entry, retrieved_at: '2026-10-20T01:00:00Z', query: '风机 降噪', field: 'title', page: number, page_size: 10, reported_total: 23, reported_pages: 3, has_next: number < 3, has_previous: number > 1, upstream_count: records.length, invalid_count: 0, duplicate_count: 0, records, warnings: [], ...extra});
const initial = () => patent.editPatentInput(patent.createPatentState(draft()), 'query', '风机 降噪');
const searched = () => {
  let state = patent.beginPatentSearch(initial());
  return patent.acceptPatentPage(state, state.request_id, page());
};
const detail = (extra = {}) => ({provider: 'CNIPA重点产业专利信息服务平台', source_url: entry, retrieved_at: '2026-10-20T02:00:00Z', query: '风机 降噪', field: 'title', page: 1, position: 0, publication_number: 'CN100A', title: '风机降噪', status: 'available', claims: [{id: 'claim-1', number: '1', text: '一种风机。'}], description: [{id: 'desc-1', number: '0001', text: '技术领域。'}], missing_sections: [], warnings: [], ...extra});

test('keyword validation rejects unsupported syntax and long Unicode input without changing it', () => {
  assert.equal(typeof patent.validatePatentInputs, 'function');
  assert.match(patent.validatePatentInputs(patent.createPatentState(draft())), /检索词/);
  assert.equal(patent.validatePatentInputs({...initial(), query: '😀'.repeat(100)}), null);
  assert.match(patent.validatePatentInputs({...initial(), query: '😀'.repeat(101)}), /100/);
  for (const symbol of ['<', '>', "'", '&', '\\', '/', '*', '#', '@', '+', '-', '?', '=', ';', '\n', '\t', '\u0000']) {
    assert.match(patent.validatePatentInputs({...initial(), query: `风${symbol}机`}), /字符|关键字/);
  }
  assert.match(patent.validatePatentInputs({...initial(), field: 'all'}), /字段/);
  const long = '长'.repeat(101);
  assert.equal(patent.editPatentInput(initial(), 'query', long).query, long);
});

test('search captures an independent card and query snapshot while preserving later input edits', () => {
  const card = draft();
  let state = patent.editPatentInput(patent.createPatentState(card), 'query', '风机 降噪');
  state = patent.beginPatentSearch(state);
  card.goals[0].text = '55 分贝';
  state = patent.editPatentInput(state, 'query', '振动');
  state = patent.editPatentInput(state, 'field', 'abstract');
  state = patent.acceptPatentPage(state, state.request_id, page());
  assert.equal(state.record.demand_snapshot.goals[0].text, '60 分贝');
  assert.deepEqual(state.record.query_snapshot, {query: '风机 降噪', field: 'title'});
  assert.equal(state.query, '振动');
  assert.equal(state.field, 'abstract');
  assert.equal(patent.isPatentRecordStale(state), true);
  assert.equal(state.pending, null);
});

test('failed fresh search keeps previous pages, fulltext and snapshot and ignores older responses', () => {
  let state = searched();
  const previous = state.record;
  state = patent.editPatentInput(state, 'query', '新检索');
  state = patent.beginPatentSearch(state);
  const firstId = state.request_id;
  state = patent.failPatentSearch(state, firstId, '服务不可用');
  assert.equal(state.record, previous);
  assert.equal(state.error, '服务不可用');
  state = patent.beginPatentSearch(state);
  assert.equal(patent.acceptPatentPage(state, firstId, page()), state);
});

test('next page uses stored query and original raw positions despite current edits', () => {
  let state = searched();
  state = patent.editPatentInput(state, 'query', '新的检索词');
  state = patent.editPatentInput(state, 'field', 'abstract');
  state = patent.beginPatentNextPage(state);
  assert.deepEqual(patent.patentSearchPayload(state), {query: '风机 降噪', field: 'title', page: 2});
  state = patent.acceptPatentPage(state, state.request_id, page(2, [item('CN100A', 2, 0), item('CN200A', 2, 4)]));
  assert.deepEqual(state.record.records.map(record => record.publication_number), ['CN100A', 'CN200A']);
  assert.equal(state.record.records[1].position, 4);
  assert.equal(state.record.records[1].source_rank, 15);
  assert.equal(state.record.received_pages.length, 2);
  assert.equal(state.record.current_page, 2);
  assert.equal(state.record.duplicate_count, 1);
});

test('response query, field, page and record coordinates must match the pending request', () => {
  for (const wrong of [page(2), page(1, undefined, {query: '别的词'}), page(1, undefined, {field: 'abstract'}), page(1, [item('CN100A', 2)]), page(1, [item('CN100A', 1, 10)]), page(1, [{...item(), source_rank: 12}])]) {
    let state = patent.beginPatentSearch(initial());
    assert.throws(() => patent.acceptPatentPage(state, state.request_id, wrong), /不一致|位置|页/);
    assert.equal(state.record, null);
  }
});

test('repeated source pages cannot increase fetched pages or replace prior records', () => {
  let state = patent.beginPatentNextPage(searched());
  const previous = state.record;
  assert.throws(() => patent.acceptPatentPage(state, state.request_id, page()), /页/);
  assert.throws(() => patent.acceptPatentPage(state, state.request_id, page(2, [item('CN100A', 2)])), /重复|新增/);
  assert.equal(state.record, previous);
});

test('received page navigation stays local and does not start any request', () => {
  let state = patent.beginPatentNextPage(searched());
  state = patent.acceptPatentPage(state, state.request_id, page(2, [item('CN200A', 2)]));
  const id = state.request_id;
  state = patent.viewPatentPage(state, 1);
  assert.equal(state.record.current_page, 1);
  assert.equal(state.request_id, id);
  assert.equal(state.pending, null);
  assert.throws(() => patent.viewPatentPage(state, 3), /未获取/);
});

test('count changes retain both reported totals and warn without claiming coverage', () => {
  let state = patent.beginPatentNextPage(searched());
  state = patent.acceptPatentPage(state, state.request_id, page(2, [item('CN200A', 2)], {reported_total: 19, reported_pages: 2, has_next: false}));
  assert.equal(state.record.reported_total_initial, 23);
  assert.equal(state.record.reported_total_latest, 19);
  assert.equal(state.record.count_changed, true);
  assert.match(state.record.warnings.join(' '), /变化|取全/);
  assert.equal(state.record.records.length, 2);
});

test('source page resource cap blocks a 501st request and has-next false blocks advance', () => {
  const state = searched();
  assert.throws(() => patent.beginPatentNextPage({...state, record: {...state.record, received_pages: Array.from({length: 500}, (_, i) => ({page: i + 1})), has_next: true}}), /500|上限/);
  assert.throws(() => patent.beginPatentNextPage({...state, record: {...state.record, has_next: false}}), /下一页/);
});

test('card changes mark received records stale without mutating the original snapshot', () => {
  const state = searched();
  const changed = draft(); changed.problem = '减少振动';
  const next = patent.syncPatentDemand(state, changed);
  assert.equal(patent.isPatentRecordStale(next), true);
  assert.equal(next.record.demand_snapshot.problem, '降低风机噪声');
});

test('fulltext payload uses the selected original record instead of edited input', () => {
  let state = searched();
  state = patent.editPatentInput(state, 'query', '别的词');
  state = patent.beginPatentFulltext(state, 'CN100A');
  assert.deepEqual(patent.patentFulltextPayload(state), {query: '风机 降噪', field: 'title', page: 1, position: 0, publication_number: 'CN100A'});
  state = patent.acceptPatentFulltext(state, state.fulltext_request_id, detail());
  assert.equal(state.record.fulltexts_loaded.CN100A.claims[0].number, '1');
  assert.equal(state.record.fulltexts_loaded.CN100A.description[0].id, 'desc-1');
  assert.equal(state.record.records[0].fulltext_status, 'available');
});

test('fulltext identity mismatches are rejected and failed refresh retains cached text', () => {
  let state = patent.beginPatentFulltext(searched(), 'CN100A');
  for (const wrong of [{publication_number: 'CN999A'}, {query: '别的词'}, {field: 'abstract'}, {page: 2}, {position: 1}]) {
    assert.throws(() => patent.acceptPatentFulltext(state, state.fulltext_request_id, detail(wrong)), /不一致/);
  }
  state = patent.acceptPatentFulltext(state, state.fulltext_request_id, detail());
  const cached = state.record.fulltexts_loaded.CN100A;
  state = patent.beginPatentFulltext(state, 'CN100A');
  const oldId = state.fulltext_request_id;
  state = patent.failPatentFulltext(state, oldId, '身份已变化，请重新检索');
  assert.equal(state.record.fulltexts_loaded.CN100A, cached);
  assert.match(state.fulltext_errors.CN100A, /身份已变化/);
  state = patent.beginPatentFulltext(state, 'CN100A');
  assert.equal(patent.acceptPatentFulltext(state, oldId, detail()), state);
});

test('partial and unavailable fulltext retain missing section reasons honestly', () => {
  let state = patent.beginPatentFulltext(searched(), 'CN100A');
  state = patent.acceptPatentFulltext(state, state.fulltext_request_id, detail({status: 'partial', description: [], missing_sections: ['description'], warnings: ['说明书不可用']}));
  assert.equal(state.record.fulltexts_loaded.CN100A.status, 'partial');
  assert.deepEqual(state.record.fulltexts_loaded.CN100A.missing_sections, ['description']);
  state = patent.beginPatentFulltext(state, 'CN100A');
  state = patent.acceptPatentFulltext(state, state.fulltext_request_id, detail({status: 'unavailable', claims: [], description: [], missing_sections: ['claims', 'description']}));
  assert.equal(state.record.fulltexts_loaded.CN100A.status, 'partial');
  assert.match(state.fulltext_errors.CN100A, /不可用/);
});

test('source paragraphs without a number keep their null number and original identifier', () => {
  let state = patent.beginPatentFulltext(searched(), 'CN100A');
  state = patent.acceptPatentFulltext(state, state.fulltext_request_id, detail({description: [{id: 'description-1', number: null, text: '未编号说明书段落。'}]}));
  assert.deepEqual(state.record.fulltexts_loaded.CN100A.description[0], {id: 'description-1', number: null, text: '未编号说明书段落。'});
});

test('export retains page count evidence, snapshots, cached sections, errors and only approved data', () => {
  let state = patent.beginPatentSearch(initial());
  state = patent.acceptPatentPage(state, state.request_id, page(1, [{...item(), html: '<script>x</script>', access_token: 'secret', source_url: 'javascript:alert(1)'}], {credentials: 'secret'}));
  state = patent.beginPatentFulltext(state, 'CN100A');
  state = patent.acceptPatentFulltext(state, state.fulltext_request_id, detail({raw_html: '<p>x</p>', token: 'secret'}));
  state = patent.beginPatentNextPage(state);
  state = patent.failPatentSearch(state, state.request_id, '上游暂不可用');
  const exported = patent.buildPatentExport(state, '2026-10-20T03:00:00Z');
  assert.equal(exported.schema_version, 'cnipa-patent-search/1.0');
  assert.equal(exported.received_pages.length, 1);
  assert.equal(exported.records.length, 1);
  assert.equal(exported.count_metadata.received_unique_records, 1);
  assert.equal(exported.count_metadata.reported_total_latest, 23);
  assert.equal(exported.fulltexts_loaded.CN100A.claims[0].text, '一种风机。');
  assert.match(exported.errors.join(' '), /上游暂不可用/);
  assert.equal(exported.records[0].source_url, entry);
  assert.doesNotMatch(JSON.stringify(exported), /secret|raw_html|access_token|<script>/);
  exported.demand_snapshot.problem = '改变';
  assert.equal(state.record.demand_snapshot.problem, '降低风机噪声');
});
