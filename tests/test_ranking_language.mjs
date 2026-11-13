import test from 'node:test';
import assert from 'node:assert/strict';

// Permit the first red run to report the missing behaviour as an assertion.
const helpers = await import('../app/static/ranking-language.mjs').catch(error => {
  if (error.code !== 'ERR_MODULE_NOT_FOUND') throw error;
  return {};
});
const detect = text => {
  assert.equal(typeof helpers.detectRankingScript, 'function', 'ranking script diagnostic is missing');
  return helpers.detectRankingScript(text);
};
const diagnose = (query, records) => {
  assert.equal(typeof helpers.diagnoseRankingLanguages, 'function', 'ranking language diagnostic is missing');
  return helpers.diagnoseRankingLanguages(query, records);
};

test('short acronyms, numbers and empty inputs do not become a language mismatch', () => {
  for (const text of ['', '  ', 'PLC', 'AI', '60 dB', '192 512', null, undefined]) {
    assert.equal(detect(text), 'undetermined', String(text));
    assert.equal(diagnose(text, [{id: 'zh', title: '工业电机散热结构'}]).mismatch_count, 0);
  }
});

test('meaningful Han and Latin text is distinguished while bilingual text remains mixed', () => {
  assert.equal(detect('工业电机散热'), 'han');
  assert.equal(detect('motor cooling structure'), 'latin');
  assert.equal(detect('PLC工业网络通信冗余'), 'han');
  assert.equal(detect('工业电机散热 motor cooling'), 'mixed');
});

test('English topic identifies Chinese passages without changing their scores or order', () => {
  const records = [
    {publication_number: 'CN1', title: '一种电机冷却结构', abstract: '通过风道与风扇带走电机产生的热量。', score: -.99, raw_score: -10},
    {id: 'W2', title: 'Motor cooling structure', abstract: 'Air flow removes heat from the motor.', score: .8, raw_score: 2.2},
  ];
  const before = structuredClone(records);
  const result = diagnose('motor cooling structure', records);
  assert.equal(result.query_script, 'latin');
  assert.deepEqual(result.candidate_counts, {han: 1, latin: 1, mixed: 0, undetermined: 0});
  assert.equal(result.mismatch_count, 1);
  assert.deepEqual(result.mismatch_ids, ['CN1']);
  assert.match(result.message, /英文.*中文/);
  assert.deepEqual(records, before);
});

test('Chinese topic identifies English papers regardless of their source provider', () => {
  const result = diagnose('工业以太网网络冗余', [
    {id: 'english', provider: 'CNIPA', title: 'Ethernet redundant communication', abstract: 'A redundant communication protocol.'},
    {id: 'chinese', provider: 'OpenAlex', title: '工业以太网冗余通信技术', abstract: null},
  ]);
  assert.equal(result.mismatch_count, 1);
  assert.deepEqual(result.mismatch_ids, ['english']);
  assert.match(result.message, /中文.*英文/);
});

test('candidate title and abstract jointly contribute to mixed script diagnostics', () => {
  const result = diagnose('motor cooling structure', [
    {id: 'bilingual', title: 'Motor cooling structure', abstract: '工业电机通过风道散热。'},
    {id: 'acronym', title: 'PLC', abstract: '通过网络冗余降低通信故障。'},
    {id: 'unknown', title: 'PLC', abstract: '192 512'},
  ]);
  assert.deepEqual(result.candidate_counts, {han: 1, latin: 0, mixed: 1, undetermined: 1});
  assert.equal(result.mismatch_count, 1);
  assert.deepEqual(result.mismatch_ids, ['acronym']);
});

test('mixed topic and same script candidates do not suggest a translation error', () => {
  const mixed = diagnose('工业电机散热 motor cooling', [{title: '工业电机风冷结构'}, {title: 'Motor cooling structure'}]);
  assert.equal(mixed.query_script, 'mixed');
  assert.equal(mixed.mismatch_count, 0);
  assert.equal(mixed.message, '');
  const same = diagnose('motor cooling structure', [{title: 'Heat transfer optimization'}]);
  assert.equal(same.mismatch_count, 0);
  assert.equal(same.message, '');
});

test('absent or malformed candidate text is ignored without aborting result rendering', () => {
  const result = diagnose('motor cooling structure', [null, {}, {title: 12, abstract: false}]);
  assert.deepEqual(result.candidate_counts, {han: 0, latin: 0, mixed: 0, undetermined: 3});
  assert.equal(result.mismatch_count, 0);
  assert.deepEqual(result.mismatch_ids, []);
  assert.equal(result.message, '');
  assert.equal(diagnose('motor cooling structure').mismatch_count, 0);
});
