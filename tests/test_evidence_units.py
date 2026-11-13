"""Canonical source units retain source code points, boundaries and exact text."""
import importlib

import pytest


def build(snapshot):
    try:
        module = importlib.import_module('app.evidence_units')
    except ModuleNotFoundError:
        pytest.fail('Canonical source-unit construction is not implemented')
    return module.build_source_units(snapshot)


def test_sentence_units_preserve_unicode_offsets_and_whitespace_in_source_order():
    snapshot = dict(claims=[dict(id='same', number='ignored', text=' \t甲😀。 \n乙!?尾 ')],
                    description=[dict(id='same', number=None, text='说明；\n结尾')])
    assert build(snapshot) == [
        dict(unit_id='u000001', section='claims', paragraph_id='same', start=0, end=5, text=' \t甲😀。'),
        dict(unit_id='u000002', section='claims', paragraph_id='same', start=7, end=10, text='乙!?'),
        dict(unit_id='u000003', section='claims', paragraph_id='same', start=10, end=12, text='尾 '),
        dict(unit_id='u000004', section='description', paragraph_id='same', start=0, end=4, text='说明；\n'),
        dict(unit_id='u000005', section='description', paragraph_id='same', start=4, end=6, text='结尾'),
    ]


def test_long_sentence_splits_at_500_code_points_without_losing_emoji_or_source():
    snapshot = dict(claims=[dict(id='c1', text='😀' * 501 + '。')], description=[])
    assert build(snapshot) == [
        dict(unit_id='u000001', section='claims', paragraph_id='c1', start=0, end=500, text='😀' * 500),
        dict(unit_id='u000002', section='claims', paragraph_id='c1', start=500, end=502, text='😀。'),
    ]


def test_units_never_join_paragraphs_and_omit_only_whitespace_segments():
    snapshot = dict(claims=[dict(id='c0', text=' \n\t'), dict(id='c1', text='甲'),
                            dict(id='c2', text='乙！'), dict(id='c3', text='终' * 500)], description=[])
    assert build(snapshot) == [
        dict(unit_id='u000001', section='claims', paragraph_id='c1', start=0, end=1, text='甲'),
        dict(unit_id='u000002', section='claims', paragraph_id='c2', start=0, end=2, text='乙！'),
        dict(unit_id='u000003', section='claims', paragraph_id='c3', start=0, end=500, text='终' * 500),
    ]
