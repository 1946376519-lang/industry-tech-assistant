"""Deterministic counterexamples with narrow, inspectable rule-derived labels.

This is a dataset builder, NOT a natural-language patent judge. Interval inputs
are explicit template values; it never infers quantities from arbitrary prose.
"""
from dataclasses import dataclass
from decimal import Decimal, localcontext
import re

UNITS = {
    '米': ('length', Decimal('1000000')), '厘米': ('length', Decimal('10000')),
    '毫米': ('length', Decimal('1000')), '微米': ('length', Decimal('1')),
    '元': ('cost', Decimal('100')),
}


@dataclass(frozen=True)
class Interval:
    low: str | None
    high: str | None
    low_closed: bool = True
    high_closed: bool = True
    unit: str = '毫米'

    def __post_init__(self):
        if self.unit not in UNITS or type(self.low_closed) is not bool or type(self.high_closed) is not bool:
            raise ValueError('Unsupported unit or interval boundary')
        for value in (self.low, self.high):
            if value is not None and (type(value) is not str or not re.fullmatch(r'\d{1,12}(?:\.\d{1,6})?', value)):
                raise ValueError('Only exact nonnegative decimal template values are supported')
        if self.low is not None and self.high is not None:
            low, high = Decimal(self.low), Decimal(self.high)
            if low > high or low == high and not (self.low_closed and self.high_closed):
                raise ValueError('Empty interval')

    def normalized(self):
        factor = UNITS[self.unit][1]
        with localcontext() as context:
            context.prec = 50
            return (Decimal(self.low) * factor if self.low is not None else Decimal('-Infinity'),
                    Decimal(self.high) * factor if self.high is not None else Decimal('Infinity'))


def interval_relation(source, claim):
    """Subset=supported, disjoint=contradicted, partial overlap=insufficient.

    Both intervals describe the SAME object, trial and measurement meaning.
    Different contexts must not be sent here by a future text extractor.
    """
    if UNITS[source.unit][0] != UNITS[claim.unit][0]:
        raise ValueError('Different dimensions')
    sl, sh = source.normalized()
    cl, ch = claim.normalized()
    contains_low = cl < sl or cl == sl and (claim.low_closed or not source.low_closed or sl.is_infinite())
    contains_high = ch > sh or ch == sh and (claim.high_closed or not source.high_closed or sh.is_infinite())
    if contains_low and contains_high:
        return 'supported'
    separated_left = sh < cl or sh == cl and not (source.high_closed and claim.low_closed)
    separated_right = ch < sl or ch == sl and not (claim.high_closed and source.low_closed)
    return 'contradicted' if separated_left or separated_right else 'insufficient'


def _description(value):
    if value.low == value.high:
        return '为' + value.low + value.unit
    if value.low is None:
        return ('不超过' if value.high_closed else '小于') + value.high + value.unit
    if value.high is None:
        return ('不低于' if value.low_closed else '大于') + value.low + value.unit
    return ('不低于' if value.low_closed else '大于') + value.low + value.unit + '且' + (
        '不超过' if value.high_closed else '小于') + value.high + value.unit


def build_controlled_cases():
    """Generate fresh synthetic cases; never overwrite the earlier 18-case run."""
    def point(n, unit='毫米'):
        return Interval(n, n, True, True, unit)

    numeric = [
        ('cost_equal_upper', point('200', '元'), Interval(None, '200', unit='元')),
        ('cost_equal_strict', point('200', '元'), Interval(None, '200', high_closed=False, unit='元')),
        ('cost_lower_equal', point('200', '元'), Interval('200', None, unit='元')),
        ('cost_upper_partial', Interval(None, '200', unit='元'), Interval(None, '200', high_closed=False, unit='元')),
        ('range_enclosed', Interval('20', '30'), Interval('10', '40')),
        ('range_overlap', Interval('20', '30'), Interval('25', '35')),
        ('range_disjoint', Interval('20', '30'), Interval('31', '40')),
        ('range_touch_open', Interval('20', '30'), Interval('30', None, low_closed=False)),
        ('range_touch_closed', Interval('20', '30'), Interval('30', None)),
        ('lower_strict_partial', Interval('20', None), Interval('20', None, low_closed=False)),
        ('lower_strict_implies_closed', Interval('20', None, low_closed=False), Interval('20', None)),
        ('zero_included', point('0'), Interval(None, '0')),
    ]
    units = [
        ('length_mm_um', point('2'), point('2000', '微米')),
        ('length_mm_um_wrong', point('2'), point('200', '微米')),
        ('length_m_mm', point('1', '米'), point('1000')),
        ('length_cm_mm', point('3', '厘米'), point('30')),
        ('length_decimal', point('0.1'), point('100', '微米')),
        ('length_decimal_wrong', point('0.1'), point('10', '微米')),
        ('length_unit_bound', point('2'), Interval(None, '2000', unit='微米')),
        ('length_unit_strict', point('2'), Interval(None, '2000', high_closed=False, unit='微米')),
        ('length_unit_partial', Interval('1', '3'), Interval(None, '2000', unit='微米')),
    ]
    rows = []
    for category, specs in [('numeric_bounds', numeric), ('units', units)]:
        for rule_id, source, claim in specs:
            subject = '每台新增材料费用' if source.unit == '元' else '样片厚度'
            prefix = '本次同一试验记录的' + subject
            rows.append(dict(case_id='C' + str(len(rows) + 1).zfill(3), category=category,
                rule_id=rule_id, origin='synthetic_controlled', source_text=prefix + _description(source) + '。',
                claim_text=prefix + _description(claim) + '。',
                expected_verdict=interval_relation(source, claim), label_basis='exact_interval_rule',
                oracle=dict(source=source.__dict__, claim=claim.__dict__,
                    assumption='same object, trial and measurement; exact values, no approximation'),
                model_verdict=None, semantic_status='not_evaluated'))
    status = [
        ('untested_effect', '本次未开展高温工况试验。', '这种方法在高温工况下无效。', 'insufficient'),
        ('untested_done', '本次未开展高温工况试验。', '本次已开展高温工况试验。', 'contradicted'),
        ('untested_same', '本次未开展高温工况试验。', '本次没有开展高温工况试验。', 'supported'),
        ('negative_effect', '本次高温试验中温度没有降低。', '本次高温试验中温度降低了。', 'contradicted'),
        ('negative_same', '本次高温试验中温度没有降低。', '本次高温试验没有取得降温效果。', 'supported'),
        ('untested_success', '本次仅在单台样机上试验，未开展整车间部署试验。', '这种方法能够在整个车间部署。', 'insufficient'),
        ('deployment_not_done', '本次仅在单台样机上试验，未开展整车间部署试验。', '本次已完成整车间部署试验。', 'contradicted'),
        ('system_missing', '本次系统取得的文本中没有附图。', '这件专利本身不存在附图。', 'insufficient'),
        ('system_obtained', '本次系统取得的文本中没有附图。', '本次系统取得的文本包含附图。', 'contradicted'),
        ('scope_kept', '本次低负载试验温度降低，高负载未测试。', '本次低负载试验温度降低了。', 'supported'),
        ('other_condition', '本次低负载试验温度降低，高负载未测试。', '这种方法在高负载工况下也能够降低温度。', 'insufficient'),
        ('same_number_other_object', '本次A板厚度为2毫米，B板未测量。', '本次B板厚度为2毫米。', 'insufficient'),
        ('preferred_not_required', '本实施例优先考虑铜材，没有说明是否必须使用铜材。', '本实施例必须使用铜材。', 'insufficient'),
        ('approximate_not_exact', '本次记录的费用约为200元。', '本次记录的费用严格等于200元。', 'insufficient'),
        ('single_failure_not_universal', '本次高温试验没有取得降温效果。', '这种方法在任何条件下都无法降温。', 'insufficient'),
    ]
    for rule_id, source, claim, verdict in status:
        rows.append(dict(case_id='C' + str(len(rows) + 1).zfill(3), category='evidence_status',
            rule_id=rule_id, origin='synthetic_controlled', source_text=source, claim_text=claim,
            expected_verdict=verdict, label_basis='controlled_template_rule',
            oracle=dict(rule='Distinguish explicit trial status, observed result and untested applicability'),
            model_verdict=None, semantic_status='not_evaluated'))
    return rows
