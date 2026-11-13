"""Independent arithmetic side diagnostic for bound synthetic templates only.

This module does not extract quantities from prose, correct a model answer, or
judge a real patent. Oracle values are trusted structured test inputs only after
their complete canonical source and claim sentences match the supplied text.
Nothing here creates model input or reads expected/model verdicts.
"""
from evals.controlled_cases import Interval, UNITS, _description, interval_relation


_INTERVAL_FIELDS = frozenset(('low', 'high', 'low_closed', 'high_closed', 'unit'))
_ORACLE_FIELDS = frozenset(('source', 'claim', 'assumption'))
_ASSUMPTION = 'same object, trial and measurement; exact values, no approximation'


def _result(status, issues=(), verdict=None):
    return dict(status=status, rule_verdict=verdict, issues=list(issues),
                scope='structured_template_only')


def _interval(parameters):
    if type(parameters) is not dict or set(parameters) != _INTERVAL_FIELDS:
        return None
    if (type(parameters['unit']) is not str or parameters['unit'] not in UNITS
            or UNITS[parameters['unit']][0] not in ('length', 'cost')
            or type(parameters['low_closed']) is not bool
            or type(parameters['high_closed']) is not bool
            or any(value is not None and type(value) is not str
                   for value in (parameters['low'], parameters['high']))
            or parameters['low'] is None and parameters['high'] is None):
        return None
    try:
        return Interval(**parameters)
    except (ValueError, TypeError, ArithmeticError):
        return None


def _canonical_text(interval):
    subject = '每台新增材料费用' if UNITS[interval.unit][0] == 'cost' else '样片厚度'
    return '本次同一试验记录的' + subject + _description(interval) + '。'


def assess_numeric_case(case):
    """Return a rule verdict only for complete, literally bound exact templates.

    Origin and label_basis select the declared test contract; neither is a truth
    label. Unsupported origins/contracts are not applicable. Malformed eligible
    inputs, changed text, mixed dimensions and approximate prose need review.
    No input fields are modified and diagnostics never echo arbitrary source text.
    """
    if type(case) is not dict:
        return _result('needs_review', ('invalid_case_type',))
    if type(case.get('origin')) is not str or case['origin'] != 'synthetic_controlled':
        return _result('not_applicable', ('outside_synthetic_controlled_origin',))
    if type(case.get('label_basis')) is not str or case['label_basis'] != 'exact_interval_rule':
        return _result('not_applicable', ('outside_exact_interval_contract',))
    oracle = case.get('oracle')
    if type(oracle) is not dict or set(oracle) != _ORACLE_FIELDS:
        return _result('needs_review', ('incomplete_or_unknown_oracle_fields',))
    if type(oracle['assumption']) is not str or oracle['assumption'] != _ASSUMPTION:
        return _result('needs_review', ('unbound_measurement_assumption',))
    source, claim = _interval(oracle['source']), _interval(oracle['claim'])
    issues = []
    if source is None:
        issues.append('invalid_source_interval')
    if claim is None:
        issues.append('invalid_claim_interval')
    if issues:
        return _result('needs_review', issues)
    if UNITS[source.unit][0] != UNITS[claim.unit][0]:
        return _result('needs_review', ('different_measurement_dimensions',))
    for name, interval in (('source_text', source), ('claim_text', claim)):
        if type(case.get(name)) is not str or case[name] != _canonical_text(interval):
            issues.append(name + '_does_not_match_structured_template')
    if issues:
        return _result('needs_review', issues)
    try:
        verdict = interval_relation(source, claim)
    except (ValueError, TypeError, ArithmeticError):
        return _result('needs_review', ('numeric_computation_not_available',))
    return _result('checked', verdict=verdict)
