"""Bounded review checklists preserve partial results and copy canonical evidence."""
from copy import deepcopy
import importlib
import json

import pytest

from test_patent_evidence import draft, source


def module():
    try:
        return importlib.import_module('evals.batched_review')
    except ModuleNotFoundError:
        pytest.fail('Bounded source-unit review contract is not implemented')


def case():
    snapshot = source()
    snapshot['claims'][0]['text'] = ' \t甲😀。 \n乙!?尾 '
    snapshot['description'] = [dict(id='cl0001', number=None, text='说明；\n结尾')]
    return dict(case_id='private-case-label', need_snapshot='需求原文', ranking_query='排序查询',
                source_snapshot=snapshot, expected_answers={'technical_points:0': 'unsupported'},
                variant='private-variant-label')


def candidate():
    value = draft()
    reference = dict(section='claims', paragraph_id='cl0001', quote=' \t甲😀。')
    value['technical_points'] = [dict(text='首个技术主张', citations=[deepcopy(reference)]),
                                 dict(text='第二个技术主张', citations=[deepcopy(reference)])]
    value['conditions'] = [dict(text='原文明示条件', citations=[deepcopy(reference)])]
    value['limitations'] = [dict(text='原文明示局限', citations=[deepcopy(reference)])]
    value['inferences'] = [dict(text='已标明的推测，尚待验证。', citations=[deepcopy(reference)])]
    value['relevance'] = dict(level='unclear', text='关联尚不确定', citations=[])
    value['open_questions'] = ['不作为事实主张审查的问题']
    return value


def review(identifier='technical_points:0', **changes):
    value = dict(item_id=identifier, verdict='supported', reason='原文包含该内容。', unit_ids=['u000001'])
    value.update(changes)
    return value


def check(payload, identifiers=None):
    return module().validate_review_batch(payload, case(), candidate(),
                                          identifiers or ['technical_points:0', 'technical_points:1'])


def test_review_items_covers_each_claim_in_order_and_preserves_inferences_separately():
    value = candidate()
    result = module().review_items(value)
    assert [item['item_id'] for item in result] == [
        'technical_points:0', 'technical_points:1', 'conditions:0', 'limitations:0', 'inferences:0', 'relevance']
    assert result[4] == dict(item_id='inferences:0', finding=dict(
        text='已标明的推测，尚待验证。',
        citations=[dict(section='claims', paragraph_id='cl0001', quote=' \t甲😀。')]))
    assert 'open_questions' not in json.dumps(result, ensure_ascii=False)
    assert value == candidate()


def test_legacy_draft_without_inferences_still_gets_complete_deterministic_batches():
    value = candidate()
    value.pop('inferences')
    expected = [['technical_points:0', 'technical_points:1', 'conditions:0'], ['limitations:0', 'relevance']]
    assert module().build_review_batches(value) == expected
    assert module().build_review_batches(value) == expected


def test_batch_size_one_and_two_use_actual_ids_once_including_inferences():
    assert module().build_review_batches(candidate(), 2) == [
        ['technical_points:0', 'technical_points:1'], ['conditions:0', 'limitations:0'], ['inferences:0', 'relevance']]
    assert module().build_review_batches(candidate(), 1) == [
        ['technical_points:0'], ['technical_points:1'], ['conditions:0'], ['limitations:0'], ['inferences:0'], ['relevance']]


@pytest.mark.parametrize('size', [0, 4, -1, True, False, 1.0, '3', None])
def test_invalid_batch_size_cannot_expand_or_drop_the_checklist(size):
    with pytest.raises(ValueError):
        module().build_review_batches(candidate(), size)


def test_messages_expose_only_selected_findings_exact_checklist_and_one_source_registry():
    original_case, original_draft = case(), candidate()
    messages = module().review_batch_messages(original_case, original_draft, ['inferences:0', 'relevance'])
    assert [message['role'] for message in messages] == ['system', 'user']
    payload = json.loads(messages[1]['content'])
    assert set(payload) == {'need_snapshot', 'ranking_query', 'source_snapshot', 'source_units', 'expected_item_ids', 'items'}
    assert payload['expected_item_ids'] == ['inferences:0', 'relevance']
    assert [item['item_id'] for item in payload['items']] == ['inferences:0', 'relevance']
    assert payload['items'][0]['finding']['text'] == '已标明的推测，尚待验证。'
    assert payload['need_snapshot'] == '需求原文' and payload['ranking_query'] == '排序查询'
    assert payload['source_snapshot']['publication_number'] == 'CN119000001A'
    assert 'claims' not in payload['source_snapshot'] and 'description' not in payload['source_snapshot']
    assert payload['source_units'][0] == dict(unit_id='u000001', section='claims', paragraph_id='cl0001',
                                            start=0, end=5, text=' \t甲😀。')
    assert '首个技术主张' not in messages[1]['content'] and '原文明示条件' not in messages[1]['content']
    assert all(secret not in messages[1]['content'] for secret in (
        '不作为事实主张审查的问题', 'private-case-label', 'private-variant-label', 'expected_answers'))
    assert original_case == case() and original_draft == candidate()
    prompt = messages[0]['content']
    assert 'inferences' in prompt and 'conditions' in prompt and 'limitations' in prompt
    assert '推测' in prompt and '明示' in prompt and '工程' in prompt and '不可信' in prompt
    assert 'unit_ids' in prompt and 'expected_item_ids' in prompt


@pytest.mark.parametrize('identifiers', [[], ['missing'], ['technical_points:0'] * 2,
    ['technical_points:0', 'technical_points:1', 'conditions:0', 'limitations:0'], 'relevance', [None]])
def test_invalid_caller_checklists_are_rejected_before_messages_or_validation(identifiers):
    with pytest.raises(ValueError):
        module().review_batch_messages(case(), candidate(), identifiers)
    with pytest.raises(ValueError):
        module().validate_review_batch({'reviews': []}, case(), candidate(), identifiers)


def test_valid_review_is_ordered_by_checklist_and_copies_unicode_source_without_repair():
    payload = dict(reviews=[review('technical_points:1', unit_ids=['u000004']), review()])
    result = check(json.dumps(payload, ensure_ascii=False))
    assert result == dict(status='completed', reviews=[
        dict(item_id='technical_points:0', verdict='supported', reason='原文包含该内容。',
             evidence=[dict(unit_id='u000001', section='claims', paragraph_id='cl0001', quote=' \t甲😀。')]),
        dict(item_id='technical_points:1', verdict='supported', reason='原文包含该内容。',
             evidence=[dict(unit_id='u000004', section='description', paragraph_id='cl0001', quote='说明；\n')])],
        unfinished=[], error=None)
    assert payload['reviews'][1]['unit_ids'] == ['u000001']


def test_missing_item_keeps_other_valid_review_and_reports_missing_without_inventing_verdict():
    result = check(dict(reviews=[review()]))
    assert result['status'] == 'incomplete' and result['error'] is None
    assert [row['item_id'] for row in result['reviews']] == ['technical_points:0']
    assert result['unfinished'] == [dict(item_id='technical_points:1', reason='missing')]


@pytest.mark.parametrize('changes', [dict(unit_ids=['nonexistent']), dict(unit_ids=[1]),
    dict(unit_ids=[]), dict(unit_ids=['u000001'] * 2), dict(unit_ids=['u000001'] * 4),
    dict(unit_ids='u000001'), dict(verdict='accurate'), dict(reason=' '), dict(reason=''),
    dict(reason='😀' * 1001), dict(reason=1)])
def test_invalid_known_review_does_not_discard_other_valid_reviews_or_repair_units(changes):
    result = check(dict(reviews=[review(**changes), review('technical_points:1')]))
    assert result['status'] == 'incomplete' and result['error'] is None
    assert [row['item_id'] for row in result['reviews']] == ['technical_points:1']
    assert result['unfinished'] == [dict(item_id='technical_points:0', reason='invalid_review')]


def test_reason_accepts_exact_1000_unicode_codepoints_and_preserves_whitespace():
    reason = ' ' + '😀' * 998 + '\n'
    result = check(dict(reviews=[review(reason=reason)]), ['technical_points:0'])
    assert result['status'] == 'completed' and result['reviews'][0]['reason'] == reason


def test_unclear_relevance_can_have_zero_units_and_non_unclear_cannot():
    result = check(dict(reviews=[review('relevance', verdict='unclear', unit_ids=[])]), ['relevance'])
    assert result == dict(status='completed', reviews=[dict(item_id='relevance', verdict='unclear',
                          reason='原文包含该内容。', evidence=[])], unfinished=[], error=None)
    result = check(dict(reviews=[review('relevance', verdict='unsupported', unit_ids=[])]), ['relevance'])
    assert result['reviews'] == [] and result['unfinished'] == [dict(item_id='relevance', reason='invalid_review')]


@pytest.mark.parametrize('payload', [
    dict(reviews=[review(), review()]),
    dict(reviews=[review(), review('inferences:0')]),
    dict(reviews=[review(), review('unknown')]),
    dict(reviews=[review(), review('technical_points:1', quote='模型编写的引文')]),
    dict(reviews=[review()], score=1),
    dict(reviews='not-a-list'),
    dict(reviews=[review(), None]),
    [], 'not JSON', '{"reviews":[],"reviews":[]}',
    '{"reviews":[{"item_id":"technical_points:0","item_id":"technical_points:1"}]}',
])
def test_malformed_batch_unknown_or_duplicate_ids_and_extra_fields_fail_whole_batch(payload):
    result = check(payload)
    assert result['status'] == 'incomplete' and result['reviews'] == [] and result['error']
    assert result['unfinished'] == [dict(item_id='technical_points:0', reason='invalid_review'),
                                    dict(item_id='technical_points:1', reason='invalid_review')]


def test_empty_model_batch_marks_every_expected_item_missing():
    result = check(dict(reviews=[]))
    assert result == dict(status='incomplete', reviews=[], unfinished=[
        dict(item_id='technical_points:0', reason='missing'),
        dict(item_id='technical_points:1', reason='missing')], error=None)


def test_known_item_with_missing_review_field_is_invalid_but_keeps_valid_peer():
    incomplete = review()
    incomplete.pop('reason')
    result = check(dict(reviews=[incomplete, review('technical_points:1')]))
    assert [row['item_id'] for row in result['reviews']] == ['technical_points:1']
    assert result['unfinished'] == [dict(item_id='technical_points:0', reason='invalid_review')]
