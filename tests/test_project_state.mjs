import test from 'node:test';
import assert from 'node:assert/strict';
import {makeBriefFixture} from './fixtures/brief-fixtures.mjs';
import {buildIndustryBrief, briefIsStale} from '../app/static/industry-brief.mjs';
import {multiMatrixIsStale} from '../app/static/multi-patent-state.mjs';
import {routesIsStale} from '../app/static/candidate-routes-state.mjs';

const mod = await import('../app/static/project-state.mjs').catch(() => ({}));

test('project roundtrip preserves route, matrix and brief source identity and frozen state', async () => {
  assert.equal(typeof mod.encodeProject, 'function', 'project encoder must exist');
  const source = Object.freeze({id:'real-paper-id', paragraphs:Object.freeze([{id:'a1',text:'公开摘要'}])});
  const matrix = Object.freeze({source});
  const entry = {identity:{matrix}, source};
  const original = {state:{record:{source}}, matrix, routes:{entry}, brief:{identity:{entry}}};
  const packet = await mod.encodeProject(original);
  const copy = await mod.decodeProject(JSON.stringify(packet));
  assert.equal(copy.matrix.source, copy.state.record.source);
  assert.equal(copy.routes.entry.identity.matrix, copy.matrix);
  assert.equal(copy.brief.identity.entry, copy.routes.entry);
  assert.ok(Object.isFrozen(copy.matrix));
  assert.ok(Object.isFrozen(copy.matrix.source.paragraphs));
  assert.ok(!Object.isFrozen(copy.routes.entry));
  assert.deepEqual(copy, original);
});

test('real accepted matrix routes and brief keep freshness after file roundtrip',async()=>{
  const {state,context}=await makeBriefFixture();
  const brief=buildIndustryBrief(state,context,'2026-10-25T01:00:00Z');
  const saved=await mod.decodeProject(JSON.stringify(await mod.encodeProject({state,context,brief})));
  assert.equal(multiMatrixIsStale(saved.context.multi_state,saved.context.multi_context).stale,false);
  assert.equal(routesIsStale(saved.state.entry,saved.context).stale,false);
  assert.equal(briefIsStale(saved.brief,saved.state,saved.context).stale,false);
});

test('malformed, corrupted, oversized and pending project graphs are rejected before restore', async () => {
  assert.equal(typeof mod.decodeProject, 'function', 'project decoder must exist');
  const packet = await mod.encodeProject({state:{pending:null, value:'kept'}});
  const changed = structuredClone(packet); changed.graph.nodes[1].entries.push(['bad','changed']);
  await assert.rejects(() => mod.decodeProject(JSON.stringify(changed)), /校验/);
  await assert.rejects(() => mod.decodeProject('{bad json'), /文件/);
  await assert.rejects(() => mod.encodeProject({state:{pending:{request_id:1}}}), /进行中/);
  await assert.rejects(() => mod.encodeProject({api_key:'must never be exported'}), /配置|凭据/);
  await assert.rejects(() => mod.encodeProject(JSON.parse('{"__proto__":{}}')), /字段/);
  await assert.rejects(() => mod.encodeProject({value:new Date()}), /普通/);
  await assert.rejects(() => mod.encodeProject({text:'x'.repeat(2_000_001)}), /上限/);
});

test('transactional restore validates all controllers before changing current project and makes no API calls', async () => {
  assert.equal(typeof mod.restoreProjectTransaction, 'function', 'transactional restore must exist');
  let a='current-a', b='current-b', calls=0;
  const controllers={a:{validateProject:v=>assert.equal(typeof v,'string'), captureProject:()=>a,restoreProject:v=>{a=v;}},
    b:{validateProject:v=>assert.equal(typeof v,'string'),captureProject:()=>b,restoreProject:v=>{b=v;}}};
  const savedFetch=globalThis.fetch; globalThis.fetch=()=>{calls++;throw Error('No API expected');};
  try {
    await assert.rejects(()=>mod.restoreProjectTransaction({a:'next-a',b:7},controllers));
    assert.equal(a,'current-a'); assert.equal(b,'current-b');
    await mod.restoreProjectTransaction({a:'next-a',b:'next-b'},controllers);
    assert.equal(a,'next-a'); assert.equal(b,'next-b'); assert.equal(calls,0);
    controllers.b.restoreProject=v=>{if(v==='broken')throw Error('render failed');b=v;};
    await assert.rejects(()=>mod.restoreProjectTransaction({a:'changed',b:'broken'},controllers));
    assert.equal(a,'next-a'); assert.equal(b,'next-b');
    await assert.rejects(()=>mod.restoreProjectTransaction({a:'last-a',b:'last-b'},controllers,()=>{throw Error('final view failed');}));
    assert.equal(a,'next-a');assert.equal(b,'next-b');
  } finally {globalThis.fetch=savedFetch;}
});
