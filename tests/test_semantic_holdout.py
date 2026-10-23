import importlib
from collections import Counter


def test_holdout_is_new_balanced_unrun_material_with_context_preserved():
    m=importlib.import_module('evals.semantic_holdout')
    from evals.controlled_cases import build_controlled_cases
    previous={(c['source_text'],c['claim_text']) for c in build_controlled_cases()}
    held=m.build_holdout_cases()
    assert len(held)==24 and len({c['case_id'] for c in held})==24
    assert Counter(c['category'] for c in held)==dict(numeric_bounds=8,units=8,evidence_status=8)
    assert Counter(c['expected_verdict'] for c in held)==dict(supported=8,contradicted=8,insufficient=8)
    assert not previous.intersection((c['source_text'],c['claim_text']) for c in held)
    assert all(c['model_verdict'] is None and c['semantic_status']=='not_evaluated' for c in held)
    assert held==m.build_holdout_cases()


def test_key_holdout_expected_relations_are_not_derived_from_model_answers():
    held={c['case_id']:c for c in importlib.import_module('evals.semantic_holdout').build_holdout_cases()}
    assert held['H001']['expected_verdict']=='supported'
    assert held['H002']['expected_verdict']=='insufficient'
    assert held['H005']['expected_verdict']=='contradicted'
    assert held['H017']['expected_verdict']=='insufficient'
    assert held['H018']['expected_verdict']=='contradicted'
