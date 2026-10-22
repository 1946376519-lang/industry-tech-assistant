"""Catch inclusive-boundary, conversion and evidence-status regressions."""
import importlib
import json

import pytest


def module():
    return importlib.import_module('evals.controlled_cases')


@pytest.mark.parametrize('source,claim,want', [
    (('200', '200', True, True, '元'), (None, '200', True, True, '元'), 'supported'),
    (('200', '200', True, True, '元'), (None, '200', True, False, '元'), 'contradicted'),
    ((None, '200', True, True, '元'), (None, '200', True, False, '元'), 'insufficient'),
    (('2', '2', True, True, '毫米'), ('2000', '2000', True, True, '微米'), 'supported'),
    (('2', '2', True, True, '毫米'), ('20', '20', True, True, '毫米'), 'contradicted'),
    (('20', '30', True, True, '毫米'), ('10', '40', True, True, '毫米'), 'supported'),
    (('20', '30', True, True, '毫米'), ('25', '35', True, True, '毫米'), 'insufficient'),
    (('20', '30', True, True, '毫米'), ('30', None, False, True, '毫米'), 'contradicted'),
    (('20', None, True, True, '毫米'), ('20', None, False, True, '毫米'), 'insufficient'),
    (('0.1', '0.1', True, True, '毫米'), ('100', '100', True, True, '微米'), 'supported'),
])
def test_interval_relation_has_exact_independently_derived_results(source, claim, want):
    m = module()
    assert m.interval_relation(m.Interval(*source), m.Interval(*claim)) == want


@pytest.mark.parametrize('args', [
    ('2', '1', True, True, '毫米'), ('2', '2', False, True, '毫米'),
    ('NaN', '3', True, True, '毫米'), ('1', '3', True, True, '℃'),
    ('1', '3', True, True, '%'), ('约2', '3', True, True, '毫米'),
    ('1e100', None, True, True, '毫米'), ('1', '3', 1, True, '毫米'),
])
def test_ambiguous_or_unsupported_quantities_are_not_silently_labelled(args):
    with pytest.raises(ValueError):
        module().Interval(*args)


def test_money_and_length_cannot_be_compared():
    m = module()
    with pytest.raises(ValueError):
        m.interval_relation(m.Interval('2', '2', True, True, '元'), m.Interval('2', '2', True, True, '毫米'))


def test_process_decimal_precision_cannot_merge_distinct_measurements():
    from decimal import localcontext
    m = module()
    with localcontext() as context:
        context.prec = 2
        assert m.interval_relation(m.Interval('2.50', '2.50'),
                                   m.Interval('2501', '2501', unit='微米')) == 'contradicted'


def test_generated_cases_separate_oracle_from_model_results_and_preserve_old_cases():
    from pathlib import Path
    old = Path('evals/semantic_stage_cases.json').read_bytes()
    rows = module().build_controlled_cases()
    ids = [r['case_id'] for r in rows]
    assert len(rows) >= 30 and len(ids) == len(set(ids))
    assert {'numeric_bounds', 'units', 'evidence_status'} == {r['category'] for r in rows}
    assert {r['expected_verdict'] for r in rows} == {'supported', 'contradicted', 'insufficient'}
    for row in rows:
        assert row['origin'] == 'synthetic_controlled'
        assert row['model_verdict'] is None and row['semantic_status'] == 'not_evaluated'
        assert row['source_text'] and row['claim_text'] and row['rule_id']
        assert row['label_basis'] != 'expert_annotation'
        assert json.dumps(row, ensure_ascii=False)
    known = {r['rule_id']: r for r in rows}
    assert known['cost_equal_upper']['expected_verdict'] == 'supported'
    assert known['length_mm_um']['expected_verdict'] == 'supported'
    assert known['untested_effect']['expected_verdict'] == 'insufficient'
    assert known['untested_done']['expected_verdict'] == 'contradicted'
    assert known['negative_effect']['expected_verdict'] == 'contradicted'
    assert known['same_number_other_object']['expected_verdict'] == 'insufficient'
    assert known['preferred_not_required']['expected_verdict'] == 'insufficient'
    assert known['approximate_not_exact']['expected_verdict'] == 'insufficient'
    assert known['single_failure_not_universal']['expected_verdict'] == 'insufficient'
    assert Path('evals/semantic_stage_cases.json').read_bytes() == old
