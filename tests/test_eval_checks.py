"""Pure evaluation contracts; synthetic statements make provenance limits visible."""
from copy import deepcopy
import importlib
import json

import pytest

from test_patent_evidence import source, draft


def checks():
    try:
        return importlib.import_module('evals.evidence_checks')
    except ModuleNotFoundError:
        pytest.fail('Pure evidence evaluation checks are not implemented')


def case():
    value = source()
    value['claims'][0]['text'] = '仅当温度达到80℃时，风机才启动。风机不降低湿度。'
    value['description'][1]['text'] = '本合成装置采用风机。其工作条件为温度达到80℃。'
    return dict(case_id='synthetic-conditional', source_snapshot=value,
                need_snapshot='需要在80℃启动风机', ranking_query='温度触发风机')


def candidate():
    value = draft()
    reference = dict(section='claims', paragraph_id='cl0001', quote='仅当温度达到80℃时，风机才启动。')
    value['technical_points'][0] = dict(text='风机仅在温度达到80℃时启动。', citations=[reference])
    value['relevance'] = dict(level='indirect', text='与温度触发有关，具体设备适用性尚需确认。', citations=[deepcopy(reference)])
    return value


def judgment():
    reference = candidate()['technical_points'][0]['citations'][0]
    return dict(reviews=[dict(item_id=item, verdict='supported', reason='原文明确写出温度条件。', evidence=[deepcopy(reference)])
                         for item in ('technical_points:0', 'relevance')])


def test_generation_variants_keep_identical_source_and_only_remove_metadata_guard():
    module = checks()
    current = module.generation_messages(case(), 'current')
    baseline = module.generation_messages(case(), 'baseline')
    assert [row['role'] for row in current] == ['system', 'user']
    assert current[1] == baseline[1]
    assert json.loads(current[1]['content']) == {name: case()[name] for name in ('need_snapshot', 'ranking_query', 'source_snapshot')}
    assert '不是专利原文明示的局限' in current[0]['content']
    assert '不是专利原文明示的局限' not in baseline[0]['content']
    with pytest.raises(ValueError):
        module.generation_messages(case(), 'unknown')


def test_valid_generation_counts_citations_without_claiming_semantic_validity():
    result = checks().check_generated(candidate(), case())
    assert result == dict(valid=True, draft=candidate(), citation_count=2, error=None, semantic_risk_flags=[])


@pytest.mark.parametrize('mutation', [
    lambda d: d['technical_points'][0]['citations'][0].update(paragraph_id='p0002'),
    lambda d: d['technical_points'][0]['citations'][0].update(section='description'),
    lambda d: d['technical_points'][0]['citations'][0].update(quote='仅当温度达到81℃时，风机才启动。'),
    lambda d: d['technical_points'][0]['citations'][0].update(quote=''),
    lambda d: d['technical_points'][0].update(citations=[]),
    lambda d: d['technical_points'][0].update(text='x' * 501),
    lambda d: d.update(extra=True),
])
def test_generation_rejects_entire_draft_on_schema_or_reference_failure(mutation):
    value = candidate()
    mutation(value)
    result = checks().check_generated(value, case())
    assert result['valid'] is False and result['draft'] is None
    assert result['citation_count'] == 0 and result['error']


def test_generation_strict_loader_rejects_duplicate_keys():
    encoded = json.dumps(candidate(), ensure_ascii=False)
    encoded = encoded[:-1] + ',"limitations":[]}'
    assert checks().check_generated(encoded, case())['valid'] is False


def test_acquisition_warning_in_limitations_is_a_review_flag_not_a_semantic_verdict():
    value = candidate()
    value['limitations'] = [dict(text='未获取附图、PDF或法律状态。', citations=deepcopy(value['technical_points'][0]['citations']))]
    result = checks().check_generated(value, case())
    assert result['valid'] is True
    assert result['semantic_risk_flags'] == ['acquisition_metadata_in_limitations:0']


def test_judge_request_is_separate_blind_review_and_excludes_questions_as_claims():
    value = case()
    value.update(variant='current', expected_answers={'technical_points:0': 'supported'})
    candidate_value = candidate()
    candidate_value['open_questions'] = ['是否能降低湿度？']
    messages = checks().judge_messages(value, candidate_value)
    user = json.loads(messages[1]['content'])
    assert set(user) == {'need_snapshot', 'ranking_query', 'source_snapshot', 'items'}
    assert [item['item_id'] for item in user['items']] == ['technical_points:0', 'relevance']
    assert '是否能降低湿度' not in messages[1]['content']
    assert 'expected_answers' not in messages[1]['content'] and 'variant' not in messages[1]['content']
    assert '否定' in messages[0]['content'] and '因果' in messages[0]['content']


def test_judge_preserves_valid_review_and_requires_all_known_ids():
    module = checks()
    assert module.validate_judgment(judgment(), case(), candidate()) == judgment()
    value = candidate()
    value['conditions'] = [dict(text='达到80℃。', citations=deepcopy(value['technical_points'][0]['citations']))]
    with pytest.raises(ValueError):
        module.validate_judgment(judgment(), case(), value)


@pytest.mark.parametrize('mutation', [
    lambda d: d['reviews'].pop(),
    lambda d: d['reviews'].append(deepcopy(d['reviews'][0])),
    lambda d: d['reviews'][0].update(item_id='open_questions:0'),
    lambda d: d['reviews'][0].update(verdict='accurate'),
    lambda d: d['reviews'][0].update(evidence=[]),
    lambda d: d['reviews'][0].update(reason='x' * 1001),
    lambda d: d['reviews'][0].update(reason=' '),
    lambda d: d['reviews'][0].update(score=.99),
    lambda d: d['reviews'][0]['evidence'][0].update(quote='温度达到81℃'),
    lambda d: d['reviews'][0]['evidence'][0].update(paragraph_id='p0002'),
    lambda d: d['reviews'][0]['evidence'][0].update(section='description'),
    lambda d: d['reviews'][0].update(evidence=[deepcopy(d['reviews'][0]['evidence'][0])] * 4),
    lambda d: d.update(accuracy=.99),
])
def test_judge_validation_fails_whole_response_without_repairs(mutation):
    value = judgment()
    mutation(value)
    with pytest.raises(ValueError):
        checks().validate_judgment(value, case(), candidate())


def test_judge_unclear_can_have_no_evidence_but_unsupported_must_cite_source():
    value = judgment()
    value['reviews'][0].update(verdict='unclear', evidence=[])
    assert checks().validate_judgment(value, case(), candidate()) == value
    value['reviews'][0]['verdict'] = 'unsupported'
    with pytest.raises(ValueError):
        checks().validate_judgment(value, case(), candidate())


def test_judge_strict_json_loader_rejects_duplicate_keys():
    encoded = json.dumps(judgment(), ensure_ascii=False)
    encoded = encoded[:-1] + ',"reviews":[]}'
    with pytest.raises(ValueError):
        checks().validate_judgment(encoded, case(), candidate())


def test_offline_mutations_are_deterministic_and_expose_true_quote_false_claim_blindspot():
    module = checks()
    original_case, original_draft = case(), candidate()
    result = module.run_offline_checks(original_case, original_draft)
    assert result == module.run_offline_checks(original_case, original_draft)
    assert original_case == case() and original_draft == candidate()
    assert result['structural_valid'] is True and result['citation_count'] == 2
    assert len(result['source_hash']) == 64
    names = {item['name'] for item in result['mutations']}
    assert {'wrong_paragraph_id', 'wrong_section', 'reordered_quote', 'punctuation_change', 'number_change',
            'empty_quote', 'duplicate_json_key', 'missing_references', 'oversize_quote'} <= names
    assert all(item['expected_rejection'] and item['observed_rejection'] and item['passed'] for item in result['mutations'])
    assert result['summary']['mutation_count'] == len(result['mutations'])
    assert result['summary']['rejection_count'] == len(result['mutations'])
    assert {item['name'] for item in result['semantic_counterexamples']} == {'false_claim_true_quote', 'negation_change_true_quote'}
    assert all(item['structural_acceptance'] and item['requires_human_review'] for item in result['semantic_counterexamples'])
    assert all(isinstance(item['citations'], list) for item in result['semantic_counterexamples'])
