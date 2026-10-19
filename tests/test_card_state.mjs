import test from 'node:test';
import assert from 'node:assert/strict';
import {createState, setInputText, hasCardContent, editCard, applyModelRun, buildExport} from '../app/static/card-state.mjs';

const now = '2026-10-19T00:00:00Z';
function modelRun() {
  return {
    source_text: '设备噪声高，目标低于60分贝。', model: 'deepseek-flash', generated_at: now,
    model_draft: {problem: '降低设备噪声', goals: [{text: '低于60分贝', source_quote: '低于60分贝'}],
      contexts: [], existing_conditions: [], constraints: [], open_questions: ['使用环境是什么？']}
  };
}

test('manual card exports without an AI run', () => {
  const state = editCard(createState(), {field: 'problem', action: 'set', text: '降低设备噪声'});
  const result = buildExport(state, now);
  assert.equal(result.mode, 'manual');
  assert.equal(result.model_run, null);
  assert.equal(result.schema_version, '1.0');
  assert.equal(result.current_draft.problem, '降低设备噪声');
  assert.equal(result.edited_by_user, true);
  assert.equal(result.input_text, '');
});

test('blank problem prevents exporting an incomplete card', () => {
  assert.throws(() => buildExport(createState(), now), /技术问题/);
  assert.throws(() => buildExport(editCard(createState(), {field: 'problem', action: 'set', text: '  '}), now), /技术问题/);
});

test('manual entries can be added changed and removed without changing old state', () => {
  const empty = createState();
  const added = editCard(empty, {field: 'goals', action: 'add', text: '低于60分贝'});
  const changed = editCard(added, {field: 'goals', action: 'set', index: 0, text: '低于55分贝'});
  assert.deepEqual(changed.current_draft.goals, [{text: '低于55分贝', source_quote: null, origin: 'manual'}]);
  assert.equal(empty.current_draft.goals.length, 0);
  assert.equal(added.current_draft.goals[0].text, '低于60分贝');
  assert.equal(editCard(changed, {field: 'goals', action: 'remove', index: 0}).current_draft.goals.length, 0);
});

test('questions support addition edits and deletion as strings', () => {
  let state = editCard(createState(), {field: 'open_questions', action: 'add', text: '什么环境？'});
  state = editCard(state, {field: 'open_questions', action: 'set', index: 0, text: '室内还是室外？'});
  assert.deepEqual(state.current_draft.open_questions, ['室内还是室外？']);
  assert.deepEqual(editCard(state, {field: 'open_questions', action: 'remove', index: 0}).current_draft.open_questions, []);
});

test('applied AI data keeps an independent original draft', () => {
  const run = modelRun();
  const applied = applyModelRun(setInputText(createState(), run.source_text), run);
  assert.equal(applied.edited_by_user, false);
  assert.equal(applied.current_draft.goals[0].origin, 'model');
  const edited = editCard(applied, {field: 'goals', action: 'set', index: 0, text: '低于55分贝'});
  assert.equal(edited.edited_by_user, true);
  assert.deepEqual(edited.current_draft.goals[0], {text: '低于55分贝', source_quote: null, origin: 'manual'});
  assert.equal(edited.model_run.model_draft.goals[0].text, '低于60分贝');
  assert.equal(run.model_draft.goals[0].text, '低于60分贝');
  assert.equal(applied.current_draft.goals[0].text, '低于60分贝');
});

test('changing description keeps model input snapshot and modification flag', () => {
  const applied = applyModelRun(createState(), modelRun());
  const changed = setInputText(applied, '现在换一个需求');
  const exported = buildExport(changed, now);
  assert.equal(exported.input_text, '现在换一个需求');
  assert.equal(exported.model_run.source_text, '设备噪声高，目标低于60分贝。');
  assert.equal(exported.edited_by_user, false);
  assert.equal(exported.mode, 'ai_assisted');
});

test('card content detection ignores empty editing rows', () => {
  assert.equal(hasCardContent(createState()), false);
  assert.equal(hasCardContent(editCard(createState(), {field: 'goals', action: 'add', text: '  '})), false);
  assert.equal(hasCardContent(editCard(createState(), {field: 'open_questions', action: 'add', text: '预算多少？'})), true);
});

test('reverting an AI item by hand still marks it manual', () => {
  let state = applyModelRun(createState(), modelRun());
  state = editCard(state, {field: 'goals', action: 'set', index: 0, text: '低于55分贝'});
  state = editCard(state, {field: 'goals', action: 'set', index: 0, text: '低于60分贝'});
  assert.equal(state.edited_by_user, true);
  assert.equal(state.current_draft.goals[0].origin, 'manual');
  assert.equal(state.current_draft.goals[0].source_quote, null);
});

test('deleting an AI item and adding a manual item preserves model draft', () => {
  let state = applyModelRun(createState(), modelRun());
  state = editCard(state, {field: 'goals', action: 'remove', index: 0});
  state = editCard(state, {field: 'contexts', action: 'add', text: '室内'});
  assert.equal(state.edited_by_user, true);
  assert.equal(state.model_run.model_draft.goals.length, 1);
  assert.deepEqual(state.current_draft.contexts[0], {text: '室内', source_quote: null, origin: 'manual'});
});

test('new successful AI run replaces draft and resets editing flag', () => {
  let state = applyModelRun(createState(), modelRun());
  state = editCard(state, {field: 'problem', action: 'set', text: '人工修改'});
  const nextRun = modelRun(); nextRun.source_text = '新的输入'; nextRun.model_draft.problem = '新问题';
  const replaced = applyModelRun(state, nextRun);
  assert.equal(replaced.edited_by_user, false);
  assert.equal(replaced.model_run.source_text, '新的输入');
  assert.equal(replaced.current_draft.problem, '新问题');
  assert.equal(state.current_draft.problem, '人工修改');
});
