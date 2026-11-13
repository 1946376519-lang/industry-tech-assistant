"""The numeric side diagnostic must never become a free-text patent judge."""
from copy import deepcopy
from importlib import import_module, util

import pytest

from evals.controlled_cases import build_controlled_cases


def assess(case):
    assert util.find_spec('evals.numeric_guard') is not None, 'Structured numeric guard is not implemented'
    return import_module('evals.numeric_guard').assess_numeric_case(case)


@pytest.mark.parametrize(('index', 'want'), [
    (0, 'supported'), (1, 'contradicted'), (2, 'supported'), (3, 'insufficient'),
    (4, 'supported'), (5, 'insufficient'), (6, 'contradicted'), (7, 'contradicted'),
    (8, 'insufficient'), (9, 'insufficient'), (10, 'supported'), (11, 'supported'),
    (12, 'supported'), (13, 'contradicted'), (14, 'supported'), (15, 'supported'),
    (16, 'supported'), (17, 'contradicted'), (18, 'supported'), (19, 'contradicted'),
    (20, 'insufficient'),
])
def test_existing_numeric_templates_have_independently_derived_results(index, want):
    case = build_controlled_cases()[index]
    before = deepcopy(case)
    assert assess(case) == dict(status='checked', rule_verdict=want, issues=[],
                                scope='structured_template_only')
    assert case == before


@pytest.mark.parametrize('label', ['supported', 'contradicted', 'insufficient', None, {'bad': []}])
def test_dataset_and_model_labels_never_determine_numeric_diagnostic(label):
    case = build_controlled_cases()[4]
    case['expected_verdict'] = label
    case['model_verdict'] = label
    assert assess(case)['rule_verdict'] == 'supported'
    del case['expected_verdict']
    del case['model_verdict']
    assert assess(case)['rule_verdict'] == 'supported'


@pytest.mark.parametrize(('field', 'before', 'after'), [
    ('source_text', '样片厚度', 'B板厚度'),
    ('claim_text', '样片厚度', 'B板厚度'),
    ('source_text', '本次同一试验', '另一次高温试验'),
    ('claim_text', '本次同一试验', '本次低负载试验'),
    ('source_text', '20毫米', '约20毫米'),
    ('claim_text', '10毫米', '约10毫米'),
    ('source_text', '不低于20毫米', '大于20毫米'),
    ('claim_text', '不超过40毫米', '小于40毫米'),
    ('source_text', '20毫米', '20微米'),
    ('claim_text', '40毫米', '40微米'),
    ('source_text', '。', '.'),
    ('claim_text', '。', '。 '),
])
def test_unbound_text_never_receives_a_rule_verdict(field, before, after):
    case = build_controlled_cases()[4]
    case[field] = case[field].replace(before, after)
    result = assess(case)
    assert result['status'] == 'needs_review' and result['rule_verdict'] is None
    assert result['issues'] and result['scope'] == 'structured_template_only'


def test_changed_oracle_cannot_reuse_the_original_text():
    case = build_controlled_cases()[4]
    case['oracle']['source']['low'] = '21'
    assert assess(case)['status'] == 'needs_review'
    assert assess(case)['rule_verdict'] is None


def test_comparison_symbols_are_not_parsed_as_chinese_template_text():
    case = build_controlled_cases()[4]
    case['source_text'] = '本次同一试验记录的样片厚度≥20毫米且≤30毫米。'
    assert assess(case)['status'] == 'needs_review'


@pytest.mark.parametrize(('field', 'value'), [
    ('origin', 'public_fragment'), ('origin', None),
    ('label_basis', 'controlled_template_rule'), ('label_basis', None),
])
def test_other_origins_and_label_contracts_are_not_applicable(field, value):
    case = build_controlled_cases()[0]
    case[field] = value
    result = assess(case)
    assert result['status'] == 'not_applicable'
    assert result['rule_verdict'] is None and result['issues']


def test_evidence_status_cases_are_outside_numeric_scope():
    for case in build_controlled_cases()[21:]:
        result = assess(case)
        assert result['status'] == 'not_applicable' and result['rule_verdict'] is None


@pytest.mark.parametrize('value', [None, [], 'text', 0, True, float('nan')])
def test_bad_case_types_return_review_without_raising(value):
    result = assess(value)
    assert result['status'] == 'needs_review' and result['rule_verdict'] is None


@pytest.mark.parametrize(('path', 'value'), [
    (('oracle',), None), (('oracle',), []), (('oracle',), {}),
    (('oracle', 'source'), None), (('oracle', 'claim'), []),
    (('oracle', 'source', 'low'), 20), (('oracle', 'source', 'low'), 'NaN'),
    (('oracle', 'source', 'high'), '1e3'), (('oracle', 'source', 'low_closed'), 1),
    (('oracle', 'claim', 'high_closed'), 'true'),
    (('oracle', 'source', 'unit'), []), (('oracle', 'source', 'unit'), '℃'),
    (('source_text',), None), (('claim_text',), ['text']),
])
def test_invalid_oracle_and_text_types_cannot_escape_as_rule_results(path, value):
    case = build_controlled_cases()[4]
    target = case
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    result = assess(case)
    assert result['status'] == 'needs_review' and result['rule_verdict'] is None
    assert result['issues']


@pytest.mark.parametrize('missing', ['low', 'high', 'low_closed', 'high_closed', 'unit'])
def test_interval_fields_must_be_explicit_instead_of_defaulted(missing):
    case = build_controlled_cases()[4]
    del case['oracle']['source'][missing]
    assert assess(case)['status'] == 'needs_review'


def test_missing_or_altered_shared_context_assumption_is_not_checked():
    case = build_controlled_cases()[4]
    del case['oracle']['assumption']
    assert assess(case)['status'] == 'needs_review'
    case['oracle']['assumption'] = 'different objects or approximate values'
    assert assess(case)['status'] == 'needs_review'


def test_unknown_interval_fields_are_not_silently_ignored():
    case = build_controlled_cases()[4]
    case['oracle']['source']['tolerance'] = '1'
    assert assess(case)['status'] == 'needs_review'


def test_fully_unbounded_and_empty_intervals_are_not_checked():
    case = build_controlled_cases()[4]
    case['oracle']['source'].update(low=None, high=None)
    assert assess(case)['status'] == 'needs_review'
    case['oracle']['source'].update(low='40', high='20')
    assert assess(case)['status'] == 'needs_review'


def test_money_and_length_are_never_compared_even_with_matching_numeric_values():
    case = build_controlled_cases()[0]
    case['oracle']['claim']['unit'] = '毫米'
    case['claim_text'] = '本次同一试验记录的样片厚度不超过200毫米。'
    result = assess(case)
    assert result['status'] == 'needs_review' and result['rule_verdict'] is None


def test_shared_decimal_context_does_not_change_rule_result():
    from decimal import localcontext
    with localcontext() as context:
        context.prec = 2
        result = assess(build_controlled_cases()[17])
    assert result['status'] == 'checked' and result['rule_verdict'] == 'contradicted'
