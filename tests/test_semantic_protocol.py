"""Check protocol integrity without pretending lexical hints prove semantics."""
import importlib
import json
from copy import deepcopy

import pytest


def module():
    return importlib.import_module('evals.semantic_protocol')


def cases():
    return [dict(case_id='H001', claim_text='待核主张', source_units=[dict(unit_id='H001_main', text='真实原文')],
                 expected_verdict='supported', oracle={'secret':'not sent'}, category='not sent')]


def row(**updates):
    return dict(dict(case_id='H001', verdict='supported', reason='原文支持。', unit_ids=['H001_main'],
                     evidence_relation='entails'), **updates)


def test_messages_hide_labels_and_oracles_for_both_variants():
    for variant in ('baseline', 'revised'):
        messages = module().review_messages(cases(), variant)
        body = json.loads(messages[1]['content'])
        assert body == {'items':[dict(case_id='H001',claim_text='待核主张',source_units=[dict(unit_id='H001_main',text='真实原文')])]}


def test_revised_relation_and_verdict_mismatch_keeps_raw_answer_and_requires_review():
    result = module().validate_reviews({'reviews':[row(verdict='contradicted')]}, cases(), 'revised')['H001']
    assert not result['valid'] and result['error']=='relation_verdict_mismatch'
    assert result['raw_model_verdict']=='contradicted' and result['evidence_relation']=='entails'
    assert result['model_verdict'] is None


def test_valid_revised_output_copies_only_selected_original_text():
    original=cases()
    result = module().validate_reviews({'reviews':[row()]}, original, 'revised')['H001']
    assert result['valid'] and result['model_verdict']=='supported'
    assert result['copied_evidence']==[dict(unit_id='H001_main',text='真实原文')]
    assert original==cases()


@pytest.mark.parametrize('reason,verdict,flag', [
    ('原文不能推出该结论。','contradicted','reason_suggests_missing_evidence'),
    ('原文可推出这个范围。','insufficient','reason_suggests_entailment'),
    ('不仅不能推出，原文还有明确反例。','contradicted','reason_suggests_missing_evidence'),
])
def test_reason_hints_are_review_flags_and_never_correct_or_reject_answers(reason,verdict,flag):
    payload=row(reason=reason,verdict=verdict)
    payload.pop('evidence_relation')
    result=module().validate_reviews({'reviews':[payload]},cases(),'baseline')['H001']
    assert result['valid'] and result['model_verdict']==verdict
    assert flag in result['flags'] and result['needs_review']


def test_missing_and_duplicate_items_are_incomplete_without_losing_other_valid_items():
    others=cases()+[dict(case_id='H002',claim_text='另一题',source_units=[dict(unit_id='H002_main',text='另一原文')])]
    result=module().validate_reviews({'reviews':[row()]},others,'revised')
    assert result['H001']['valid'] and result['H002']['error']=='missing_item'
    result=module().validate_reviews({'reviews':[row(),row()]},others,'revised')
    assert result['H001']['error']=='duplicate_item'


@pytest.mark.parametrize('updates', [
    {'unit_ids':['H002_main']}, {'unit_ids':['H001_main','H001_main']}, {'unit_ids':[]},
    {'reason':'字'*201}, {'verdict':[]}, {'evidence_relation':'unknown'},
])
def test_bad_revised_items_are_never_scored(updates):
    result=module().validate_reviews({'reviews':[row(**updates)]},cases(),'revised')['H001']
    assert not result['valid'] and result['model_verdict'] is None


def test_prepared_units_cannot_be_shared_across_cases():
    other=deepcopy(cases()[0]);other['case_id']='H002'
    with pytest.raises(ValueError):
        module().review_messages(cases()+[other],'revised')


def test_unknown_item_invalidates_batch_scope():
    result=module().validate_reviews({'reviews':[row(case_id='X')]},cases(),'revised')['H001']
    assert result['error']=='batch_scope_violation' and not result['valid']
