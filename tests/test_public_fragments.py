"""Offline public projections and unlabelled edits, using synthetic source fixtures."""
from copy import deepcopy
import hashlib
from importlib import import_module, util
import json

import pytest


def frozen_case(claims=None, description=None, publication='CN119000001A'):
    def rows(texts, prefix):
        return [dict(id=f'{prefix}{index}', number=str(index), text=text)
                for index, text in enumerate(texts, 1)]

    source = dict(provider='cnipa', source_url='https://chinaip.cnipa.gov.cn/chinaip/index.html',
        retrieved_at='2026-10-22T00:00:00+00:00', query='PRIVATE QUERY', field='title', page=1,
        position=0, publication_number=publication, title='合成公开夹具', status='available',
        claims=rows(['普通结构说明。'] if claims is None else claims, 'c'),
        description=rows([] if description is None else description, 'd'),
        missing_sections=[], warnings=['PRIVATE_WARNING'], notes='PRIVATE_SOURCE_NOTES')
    payload = {key: source[key] for key in ('publication_number', 'title', 'status', 'claims', 'description')}
    source['source_hash'] = hashlib.sha256(json.dumps(payload, ensure_ascii=False,
        separators=(',', ':')).encode()).hexdigest()
    return dict(case_id='case_' + publication, source_snapshot=source, need_snapshot='PRIVATE_NEED',
        ranking_query='PRIVATE_RANK', query='PRIVATE_QUERY', notes='PRIVATE_CASE_NOTES')


def build(cases, **kwargs):
    assert util.find_spec('evals.public_fragments') is not None, 'Public fragment builder is not implemented'
    return import_module('evals.public_fragments').build_public_fragments(cases, **kwargs)


def test_projects_only_public_fields_without_mutating_private_inputs():
    case = frozen_case(['  宽度为2毫米。\n'])
    original = deepcopy(case)
    result = build([case])
    assert set(result) == {'schema', 'source_summaries', 'fragments', 'rejections', 'limits'}
    assert 'PRIVATE_' not in json.dumps(result, ensure_ascii=False)
    assert case == original
    fragment = result['fragments'][0]
    assert fragment['publication_number'] == 'CN119000001A'
    assert fragment['title'] == '合成公开夹具'
    assert fragment['source_url'] == 'https://chinaip.cnipa.gov.cn/chinaip/index.html'
    assert fragment['retrieved_at'] == '2026-10-22T00:00:00+00:00'
    assert fragment['source_hash'] == case['source_snapshot']['source_hash']
    assert fragment['text'] == '  宽度为2毫米。\n'
    assert fragment['section'] == 'claims'
    assert fragment['paragraph_id'] == 'c1'
    assert fragment['number'] == '1'


def test_rejects_changed_paragraph_before_extracting_anything():
    case = frozen_case()
    case['source_snapshot']['claims'][0]['text'] = '篡改后的正文。'
    with pytest.raises(ValueError, match='Frozen source hash mismatch'):
        build([case])


@pytest.mark.parametrize(('key', 'value'), [
    ('title', '长' * 501), ('source_url', {'need_snapshot': 'PRIVATE_URL_VALUE'}),
    ('source_url', 'https://chinaip.cnipa.gov.cn/chinaip/index.html?need=PRIVATE_URL_QUERY'),
    ('source_url', 'https://user:PRIVATE_PASSWORD@chinaip.cnipa.gov.cn/chinaip/index.html'),
    ('retrieved_at', '长' * 101),
], ids=['long_title', 'nested_url', 'private_url_query', 'url_credentials', 'long_timestamp'])
def test_rejects_unbounded_or_private_url_metadata(key, value):
    case = frozen_case()
    case['source_snapshot'][key] = value
    if key == 'title':
        from app.patent_evidence import patent_source_hash
        case['source_snapshot']['source_hash'] = patent_source_hash(case['source_snapshot'])
    with pytest.raises(ValueError, match='public source metadata'):
        build([case])


@pytest.mark.parametrize('cases', [[], [frozen_case()] * 6])
def test_rejects_source_counts_outside_frozen_protocol(cases):
    with pytest.raises(ValueError):
        build(cases)


@pytest.mark.parametrize('cases', [[None], [{}], [{'source_snapshot': None}]])
def test_malformed_case_shape_raises_value_error(cases):
    with pytest.raises(ValueError, match='frozen public'):
        build(cases)


def test_missing_source_input_field_raises_value_error():
    case = frozen_case()
    del case['source_snapshot']['query']
    with pytest.raises(ValueError, match='frozen public'):
        build([case])


def test_unavailable_source_is_value_error_at_public_module_boundary():
    case = frozen_case()
    case['source_snapshot']['status'] = 'unavailable'
    with pytest.raises(ValueError, match='frozen public'):
        build([case])


@pytest.mark.parametrize('per_source', [0, 4, True, 1.5, '2'])
def test_rejects_invalid_per_source_limit(per_source):
    with pytest.raises(ValueError):
        build([frozen_case()], per_source=per_source)


def test_selects_distinct_paragraphs_by_numeric_state_optional_priority():
    case = frozen_case(['普通说明。', '优选采用铜质散热片。', '未开展高负载试验。',
                        '厚度为2毫米。', '厚度为2毫米。'])
    result = build([case])
    assert [row['paragraph_id'] for row in result['fragments']] == ['c4', 'c3', 'c2']
    assert result['source_summaries'][0]['selected_count'] == 3
    assert any(row['reason'] == 'duplicate_text' and row['paragraph_id'] == 'c5'
               for row in result['rejections'])


def test_comparison_without_length_unit_has_numeric_selection_priority():
    result = build([frozen_case(['普通结构。', '未进行其他试验。', '成本不超过200元。'])], per_source=1)
    assert result['fragments'][0]['paragraph_id'] == 'c3'


def test_context_is_exact_immediate_same_section_neighbors():
    case = frozen_case(['权利要求与说明书不得混作邻居。'],
                       ['\n前段带空白。 ', '厚度为2毫米。', ' 后段😀。\r\n'])
    fragment = build([case], per_source=1)['fragments'][0]
    assert fragment['section'] == 'description'
    assert fragment['context'] == {
        'previous': dict(section='description', paragraph_id='d1', number='1', text='\n前段带空白。 '),
        'next': dict(section='description', paragraph_id='d3', number='3', text=' 后段😀。\r\n')}


def test_section_edges_have_no_cross_section_context():
    fragment = build([frozen_case(['厚度为2毫米。'], ['说明书另一段。'])], per_source=1)['fragments'][0]
    assert fragment['context'] == {'previous': None, 'next': None}


def test_preserves_missing_optional_paragraph_number_as_none():
    case = frozen_case(['宽度为2毫米。'])
    canonical = deepcopy(case['source_snapshot'])
    canonical['claims'][0]['number'] = None
    from app.patent_evidence import patent_source_hash
    case['source_snapshot']['source_hash'] = patent_source_hash(canonical)
    del case['source_snapshot']['claims'][0]['number']
    assert build([case])['fragments'][0]['number'] is None


def test_excerpt_offsets_and_identity_retain_non_bmp_and_whitespace():
    text = '\n😀厚度为2毫米。 第二句。\r\n'
    fragment = build([frozen_case([text])])['fragments'][0]
    excerpt = fragment['excerpt']
    assert text[excerpt['start']:excerpt['end']] == excerpt['text'] == text
    assert excerpt['start'] == 0 and excerpt['end'] == len(text)
    assert fragment['identity_case'] == dict(claim_text=text, expected_verdict='supported',
        label_basis='literal_identity_not_engineering_truth')


def test_skips_oversized_paragraph_and_adjacent_context_without_clipping():
    huge = '长' * 3001
    case = frozen_case([huge, '厚度为2毫米。', '边界段。', '可选采用铝片。'])
    result = build([case], per_source=3)
    assert [row['paragraph_id'] for row in result['fragments']] == ['c4', 'c3']
    assert {(row['paragraph_id'], row['reason']) for row in result['rejections']} >= {
        ('c1', 'paragraph_too_long'), ('c2', 'context_too_long')}
    assert huge not in json.dumps(result, ensure_ascii=False)


def test_accepts_exact_paragraph_length_limit():
    text = '宽度为2毫米。' + '文' * 2993
    assert len(text) == 3000
    assert build([frozen_case([text])])['fragments'][0]['text'] == text


def test_bounds_paragraph_numbers_and_neighbor_metadata_without_clipping():
    case = frozen_case(['宽度为2毫米。', '普通段落。', '末段。'])
    case['source_snapshot']['claims'][0]['number'] = '1' * 101
    from app.patent_evidence import patent_source_hash
    case['source_snapshot']['source_hash'] = patent_source_hash(case['source_snapshot'])
    result = build([case])
    assert [row['paragraph_id'] for row in result['fragments']] == ['c3']
    assert {(row['paragraph_id'], row['reason']) for row in result['rejections']} == {
        ('c1', 'paragraph_metadata_too_long'), ('c2', 'context_metadata_too_long')}


def test_output_is_deterministic_even_if_source_list_order_changes():
    first = frozen_case(['宽度为2毫米。'], publication='CN119000001A')
    second = frozen_case(['高度为3毫米。'], publication='CN119000002A')
    assert build([second, first]) == build([first, second])
    assert len(build([first, second], per_source=1)['fragments']) == 2


@pytest.mark.parametrize(('text', 'claim', 'before', 'after'), [
    ('厚度为2毫米，优选铜材。', '厚度为3毫米，优选铜材。', '2', '3'),
    ('间距为2.50mm。', '间距为3.50mm。', '2.50', '3.50'),
    ('至少设置两个接口。', '至多设置两个接口。', '至少', '至多'),
    ('优选采用铜质散热片。', '必须采用铜质散热片。', '优选', '必须'),
])
def test_controlled_challenges_are_unlabelled_and_exact_single_edits(text, claim, before, after):
    fragment = build([frozen_case([text])])['fragments'][0]
    challenge = fragment['challenge_case']
    assert challenge['claim_text'] == claim
    assert challenge['expected_verdict'] is None
    assert challenge['label_basis'] == 'unlabelled_controlled_edit'
    edit = challenge['edit']
    assert edit['before'] == before and edit['after'] == after
    assert text[edit['start']:edit['end']] == before
    assert text[:edit['start']] + after + text[edit['end']:] == claim
    assert fragment['text'] == text and fragment['identity_case']['claim_text'] == text


def test_challenge_numeric_edit_is_independent_of_process_decimal_precision():
    from decimal import localcontext
    with localcontext() as context:
        context.prec = 2
        challenge = build([frozen_case(['间距为2.50mm。'])])['fragments'][0]['challenge_case']
    assert challenge['claim_text'] == '间距为3.50mm。'


@pytest.mark.parametrize('text', ['普通结构说明。', '面积为2mm²。', '速度为2mm/s。', '数量为1e2mm。',
                                 '长度为1,000mm。', '长度为1×10^2mm。'])
def test_no_challenge_when_no_safe_length_or_word_edit_exists(text):
    assert build([frozen_case([text])])['fragments'][0]['challenge_case'] is None


def test_exclusion_uses_publication_section_and_paragraph_id_without_removing_context():
    first = frozen_case(['厚度为2毫米。', '未开展高负载试验。'],
                        ['宽度为3毫米。'], publication='CN119000001A')
    second = frozen_case(['厚度为4毫米。'], publication='CN119000002A')
    original = deepcopy([first, second])
    result = build([first, second], exclude_paragraphs=[('CN119000001A', 'claims', 'c1')])
    selected = {(r['publication_number'], r['section'], r['paragraph_id']) for r in result['fragments']}
    assert selected == {('CN119000001A', 'description', 'd1'),
                        ('CN119000001A', 'claims', 'c2'), ('CN119000002A', 'claims', 'c1')}
    assert next(r for r in result['fragments'] if r['paragraph_id'] == 'c2')['context']['previous']['text'] == '厚度为2毫米。'
    assert any(r['reason'] == 'excluded_paragraph' and r['publication_number'] == 'CN119000001A'
               and r['section'] == 'claims' and r['paragraph_id'] == 'c1' for r in result['rejections'])
    assert [first, second] == original
    assert 'PRIVATE_' not in json.dumps(result, ensure_ascii=False)


@pytest.mark.parametrize('exclusions', [
    None, 'CN119000001A', {'publication_number': 'CN119000001A'},
    [('CN119000001A', 'claims')], [('CN119000001A', 'claims', 1)],
    [('', 'claims', 'c1')], [('CN119000001A', 'other', 'c1')],
    [('CN119000001A', 'claims', '')],
    [('CN119000001A', 'claims', f'c{i}') for i in range(2001)],
], ids=['none', 'string', 'mapping', 'short_key', 'nonstring_id', 'empty_publication',
        'invalid_section', 'empty_id', 'too_many'])
def test_rejects_malformed_or_excessive_exclusions(exclusions):
    with pytest.raises(ValueError, match='exclude_paragraphs'):
        build([frozen_case()], exclude_paragraphs=exclusions)


@pytest.mark.parametrize('exclusions', [
    [('CN119000001A', 'claims', 'c1')],
    {('CN119000001A', 'claims', 'c1')},
    (('CN119000001A', 'claims', 'c1'),),
])
def test_excluding_every_paragraph_returns_no_replacement(exclusions):
    result = build([frozen_case()], exclude_paragraphs=exclusions, diverse=True)
    assert result['fragments'] == []
    assert result['source_summaries'][0]['selected_count'] == 0


def test_diverse_selection_prioritizes_each_primary_tag_then_fills_in_original_order():
    case = frozen_case(['厚度为2毫米。', '宽度为3毫米。', '未开展高负载试验。'])
    assert [r['paragraph_id'] for r in build([case])['fragments']] == ['c1', 'c2', 'c3']
    result = build([case], diverse=True)
    assert [r['paragraph_id'] for r in result['fragments']] == ['c1', 'c3', 'c2']
    assert [r['selection_tags'][0] for r in result['fragments']] == [
        'numeric_or_comparison', 'negation_or_evidence_state', 'numeric_or_comparison']


def test_diversity_is_per_source_and_multi_tag_paragraphs_only_use_one_slot():
    case = frozen_case(['优选厚度为2毫米且不需要供水。', '宽度为3毫米。',
                        '未开展高负载试验。', '优选采用铜材。'])
    other = frozen_case(['长度为4毫米。', '高度为5毫米。', '无需供水。'], publication='CN119000002A')
    result = build([other, case], diverse=True)
    selected = [(r['publication_number'], r['paragraph_id']) for r in result['fragments']]
    assert selected == [('CN119000001A', 'c1'), ('CN119000001A', 'c3'), ('CN119000001A', 'c4'),
                        ('CN119000002A', 'c1'), ('CN119000002A', 'c3'), ('CN119000002A', 'c2')]
    assert result == build([case, other], diverse=True)


@pytest.mark.parametrize('diverse', [None, 0, 1, 'true'])
def test_diverse_must_be_a_boolean(diverse):
    with pytest.raises(ValueError, match='diverse'):
        build([frozen_case()], diverse=diverse)


def test_single_direct_no_need_challenge_preserves_unicode_offsets_and_null_label():
    text = '\n😀该装置不需要外接水源。\r\n'
    fragment = build([frozen_case([text])])['fragments'][0]
    challenge = fragment['challenge_case']
    assert challenge is not None
    assert challenge['claim_text'] == '\n😀该装置需要外接水源。\r\n'
    assert challenge['expected_verdict'] is None
    edit = challenge['edit']
    assert edit == dict(start=5, end=8, before='不需要', after='需要')
    assert text[edit['start']:edit['end']] == edit['before']
    assert fragment['text'] == fragment['identity_case']['claim_text'] == text


@pytest.mark.parametrize('text', [
    '该装置并非不需要外接水源。', '该装置并不是完全不需要外接水源。',
    '该装置未必不需要外接水源。', '该装置不一定不需要外接水源。',
    '该装置不需要不供水。', '该装置不需要未处理的水。',
    '该装置不需要外接水源，也不需要外接气源。',
    '如果该装置不需要水，则采用风冷。', '该装置在不需要水时可切换模式。',
    '报告声称该装置不需要外接水源。', '该装置“不需要”外接水源。',
    '应去掉不需要的部件。', '该装置不需要外接水源吗？', '该装置不需要外接水源?',
])
def test_unsafe_no_need_scope_does_not_receive_a_negation_challenge(text):
    assert build([frozen_case([text])])['fragments'][0]['challenge_case'] is None
