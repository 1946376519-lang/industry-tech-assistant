import test from 'node:test';
import assert from 'node:assert/strict';
import {makeMultiFixture, relinkContext} from './fixtures/multi-patent-fixtures.mjs';

const api = await import('../app/static/multi-patent-source.mjs').catch(() => ({}));
async function verify(ctx, pub = ctx.visible_ids[0]) {
  assert.equal(typeof api.verifyMultiPatentBundle, 'function', '只读来源核对入口尚未实现');
  return api.verifyMultiPatentBundle(ctx, pub);
}
test('source_identity_and_unicode: copies the selected duplicate occurrence with composite identity without mutations', async () => {
  const ctx = await makeMultiFixture(5), before = structuredClone(ctx);
  for (const pub of ctx.visible_ids) {
    const bundle = await verify(ctx, pub);
    assert.equal(bundle.evidence_entry.run.schema_version, 'patent-evidence-card/1.1');
    const citation = bundle.evidence_entry.run.model_draft.technical_points[0].citations[0];
    assert.deepEqual([citation.publication_number, citation.unit_id, citation.start, citation.end, citation.quote],
      [pub, 'u000003', 7, 10, '重复。']);
    assert.equal(citation.source_hash, bundle.source_hash);
    assert.equal(bundle.comparison_revision.result.comparisons[0].citations[0].publication_number, pub);
  }
  assert.deepEqual(ctx, before);
});
const corruptions = [
  ['pub', (ctx,p) => { ctx.smart_state.record.evidence_cards[p].run.publication_number = 'CN999999999A'; }],
  ['provider', (ctx,p) => { ctx.smart_state.record.evidence_cards[p].run.source_snapshot.provider = '非官方'; }],
  ['url', (ctx,p) => { ctx.smart_state.record.evidence_cards[p].run.source_snapshot.source_url = 'https://example.test/'; }],
  ['hash', (ctx,p) => { ctx.smart_state.record.evidence_cards[p].run.source_snapshot.source_hash = '0'.repeat(64); }],
  ['units', (ctx,p) => { ctx.smart_state.record.evidence_cards[p].run.source_units.pop(); }],
  ['offset', (ctx,p) => { ctx.smart_state.record.evidence_cards[p].run.source_units[2].start = 4; }],
  ['quote', (ctx,p) => { ctx.smart_state.record.evidence_cards[p].run.model_draft.technical_points[0].citations[0].quote = '伪造。'; }],
  ['selection', (ctx,p) => { ctx.smart_state.record.condition_comparisons[p].entry.revision.result.model_selection.comparisons[0].unit_ids = ['u000001']; }],
  ['condition', (ctx,p) => { ctx.smart_state.record.condition_comparisons[p].entry.revision.result.conditions[0].text = '换了原句'; }],
  ['parent', (ctx,p) => { ctx.smart_state.record.condition_comparisons[p].entry.revision.parent_evidence.publication_number = 'CN999999999A'; }],
];
for (const [name, mutate] of corruptions) test(`rejects invalid_source: ${name}`, async () => {
  const ctx = await makeMultiFixture(), p = ctx.visible_ids[0]; mutate(ctx,p); relinkContext(ctx);
  await assert.rejects(verify(ctx,p), error => error.kind === 'invalid_source');
});
for (const field of ['query', 'field', 'page', 'position']) test(`source location drift is stale: ${field}`, async () => {
  const ctx = await makeMultiFixture(), p = ctx.visible_ids[0];
  ctx.smart_state.record.fulltexts_loaded[p][field] = {query:'其他',field:'abstract',page:2,position:4}[field];
  relinkContext(ctx);
  await assert.rejects(verify(ctx,p), error => error.kind === 'stale');
});
test('missing adopted comparison stays absent; a genuine older source is stale rather than damaged', async () => {
  const ctx = await makeMultiFixture(), p = ctx.visible_ids[0];
  delete ctx.smart_state.record.condition_comparisons[p];
  assert.equal((await verify(ctx,p)).comparison_revision, null);
  ctx.smart_state.record.fulltexts_loaded[p].claims[0].text = '新版正文。'; relinkContext(ctx);
  await assert.rejects(verify(ctx,p), error => error.kind === 'stale');
});
