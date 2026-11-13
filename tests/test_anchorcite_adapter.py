"""Offline citation diagnostics keep source checks distinct from lexical matches."""
from copy import deepcopy
import hashlib
import importlib
import json
from types import SimpleNamespace

import pytest


def module():
    try:
        return importlib.import_module('app.anchorcite_adapter')
    except ModuleNotFoundError:
        pytest.fail('The optional AnchorCite citation adapter is not implemented')


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def source():
    value = dict(provider='CNIPA重点产业专利信息服务平台',
        source_url='https://chinaip.cnipa.gov.cn/chinaip/index.html',
        retrieved_at='2026-10-22T00:00:00Z', query='散热', field='title', page=1, position=0,
        publication_number='CN119000001A', title='合成散热专利', status='available',
        claims=[dict(id='cl0001', number='1', text='前文。风冷散热。尾文。')],
        description=[dict(id='p0001', number=None, text='其他段落可支持不同结论。')],
        missing_sections=[], warnings=[])
    canonical = {key: value[key] for key in ('publication_number', 'title', 'status', 'claims', 'description')}
    value['source_hash'] = hashlib.sha256(json.dumps(canonical, ensure_ascii=False,
        separators=(',', ':')).encode()).hexdigest()
    return value


def units():
    return [dict(unit_id='u000001', section='claims', paragraph_id='cl0001', start=0, end=3, text='前文。'),
        dict(unit_id='u000002', section='claims', paragraph_id='cl0001', start=3, end=8, text='风冷散热。'),
        dict(unit_id='u000003', section='claims', paragraph_id='cl0001', start=8, end=11, text='尾文。'),
        dict(unit_id='u000004', section='description', paragraph_id='p0001', start=0, end=12, text='其他段落可支持不同结论。')]


def ref(new=True):
    value = dict(section='claims', paragraph_id='cl0001', quote='风冷散热。')
    if new:
        value['unit_id'] = 'u000002'
    return value


def evidence(new=True):
    return dict(schema_version='patent-evidence-card/1.1' if new else 'patent-evidence-card/1.0',
        publication_number='CN119000001A', title='合成散热专利', source_snapshot=source(),
        model_draft=dict(technical_points=[dict(text='风冷散热。', citations=[ref(new)])],
            conditions=[], limitations=[], **({'inferences': []} if new else {}),
            relevance=dict(level='unclear', text='需求适用性待确认。', citations=[]), open_questions=[]),
        **(dict(citation_method='source-unit-selection/1.0', source_units=units()) if new else {}),
        citation_check=dict(status='matched', citation_count=1))


def comparison():
    condition = dict(condition_id='c0001', text='现场没有供水。', category='constraint', requirement='mandatory')
    selected = dict(condition_id='c0001', status='insufficient', explanation='仅记载风冷，需要核对完整方案。',
        unit_ids=['u000002'], follow_up_question='是否有其他必需条件？')
    row = dict(condition=deepcopy(condition), status=selected['status'], explanation=selected['explanation'],
        citations=[ref()], follow_up_question=selected['follow_up_question'])
    return dict(schema_version='patent-condition-comparison/1.0', publication_number='CN119000001A',
        title='合成散热专利', source_snapshot=source(), source_units=units(),
        citation_method='source-unit-selection/1.0', need_context='降低运行温度', conditions=[condition],
        model_selection={'comparisons': [selected]}, comparisons=[row],
        citation_check=dict(status='matched', citation_count=1))


class LexicalOnly:
    pass


def native(quote='冷散', start=1, end=3, score=0.9):
    return SimpleNamespace(claim=quote, start_offset=start, end_offset=end, score=score, passage_idx=None)


def dependency(monkeypatch, callback):
    adapter = module()
    monkeypatch.setattr(adapter, '_load_anchorcite', lambda: (callback, LexicalOnly))
    return adapter


def test_selected_citation_only_mapping_and_no_semantic_claim(monkeypatch):
    record = evidence()
    original = deepcopy(record)
    def anchor(claim, text, *, scorer):
        assert isinstance(scorer, LexicalOnly)
        assert text == '风冷散热。'
        assert '其他段落' not in text
        return native()
    result = dependency(monkeypatch, anchor).analyze_record(record)
    assert record == original
    assert result['schema_version'] == 'anchorcite-citation-diagnostics/1.0'
    assert result['input'] == dict(record_schema='patent-evidence-card/1.1',
        publication_number='CN119000001A', source_hash=record['source_snapshot']['source_hash'],
        record_hash=digest(record), scope='current_selected_citations')
    assert result['engine'] == dict(name='anchorcite', version='0.1.0', scorer='LexicalScorer',
        semantic_status='not_evaluated', models_loaded=False)
    assert result['summary'] == dict(statement_count=2, original_citation_count=1,
        candidate_span_count=1, items_without_citations=1, semantic_checked_count=0)
    item = result['items'][0]
    assert item['statement_id'] == 'technical_points.0'
    assert item['semantic_status'] == 'not_evaluated' and item['semantic_verdict'] is None
    assert item['citations'][0]['source_reference'] == ref()
    assert item['citations'][0]['candidate'] == dict(quote='冷散', start=1, end=3,
        paragraph_start=4, paragraph_end=6, lexical_score=0.9)
    assert item['citations'][0]['location_status'] == 'located'
    assert result['items'][1]['statement_id'] == 'relevance'
    assert result['items'][1]['citations'] == []
    assert any('not_run' in warning for warning in result['warnings'])
    assert any('中文' in warning for warning in result['warnings'])
    assert any('语义' in warning for warning in result['warnings'])
    assert any('适用性' in warning for warning in result['warnings'])
    item['citations'][0]['source_reference']['quote'] = 'changed'
    assert record == original


@pytest.mark.parametrize('envelope', ['run', 'revision', 'direct'])
def test_reads_current_comparison_and_preserves_condition_relation(monkeypatch, envelope):
    record = comparison()
    wrapped = ({'run': record, 'pending_run': {'invalid': True}, 'history': [{'invalid': True}]}
        if envelope == 'run' else {'revision': {'result': record}, 'pending_revision': {'invalid': True},
            'history': [{'invalid': True}]} if envelope == 'revision' else record)
    result = dependency(monkeypatch, lambda *args, **kwargs: None).analyze_record(wrapped)
    assert result['input']['record_hash'] == digest(record)
    item = result['items'][0]
    assert item['statement_id'] == 'conditions.c0001'
    for value in ('现场没有供水。', 'constraint', 'mandatory', 'insufficient', '仅记载风冷'):
        assert value in item['claim_text']
    assert item['citations'][0]['location_status'] == 'no_anchor'
    assert item['citations'][0]['candidate'] is None
    assert item['semantic_verdict'] is None


def test_legacy_repeated_quotation_reports_ambiguous_paragraph_position(monkeypatch):
    record = evidence(False)
    record['source_snapshot']['claims'][0]['text'] = '风冷散热。风冷散热。'
    from app.patent_evidence import patent_source_hash
    record['source_snapshot']['source_hash'] = patent_source_hash(record['source_snapshot'])
    result = dependency(monkeypatch, lambda *args, **kwargs: native()).analyze_record(record)
    citation = result['items'][0]['citations'][0]
    assert citation['candidate']['paragraph_start'] is None
    assert citation['candidate']['paragraph_end'] is None
    assert any('歧义' in warning for warning in citation['warnings'])


@pytest.mark.parametrize('anchor', [native(start=-1), native(end=8), native(start=3, end=3),
    native(quote='invented'), native(score=float('nan')), native(score=float('inf')),
    native(score=1.1), native(score=-0.1), native(score=True), native(start=True),
    SimpleNamespace(claim='冷散')])
def test_untrusted_library_spans_and_scores_are_errors(monkeypatch, anchor):
    result = dependency(monkeypatch, lambda *args, **kwargs: anchor).analyze_record(evidence())
    citation = result['items'][0]['citations'][0]
    assert citation['location_status'] == 'error' and citation['candidate'] is None
    assert citation['warnings']
    assert result['summary']['candidate_span_count'] == 0


def test_library_exception_does_not_destroy_original_or_claim_unsupported(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError('private upstream content')
    record = evidence()
    result = dependency(monkeypatch, fail).analyze_record(record)
    assert result['items'][0]['citations'][0]['location_status'] == 'error'
    assert 'private upstream content' not in json.dumps(result)
    assert result['items'][0]['semantic_verdict'] is None


@pytest.mark.parametrize('mutate', [
    lambda r: r['source_snapshot'].update(source_hash='0' * 64),
    lambda r: r['source_snapshot'].update(provider='untrusted'),
    lambda r: r['source_snapshot'].update(missing_sections=['claims']),
    lambda r: r.update(publication_number='CN199999999A'),
    lambda r: r['source_units'][1].update(start=0),
    lambda r: r['source_units'].reverse(),
    lambda r: r['model_draft']['technical_points'][0]['citations'][0].update(quote='假的引用'),
    lambda r: r.update(schema_version='unknown/1.0'),
    lambda r: r.update(citation_check={'status': 'matched', 'citation_count': 20}),
    lambda r: r.update(extra=float('nan')),
])
def test_invalid_input_rejected_before_loading_optional_dependency(monkeypatch, mutate):
    adapter = module()
    def forbidden():
        pytest.fail('invalid records must not load AnchorCite')
    monkeypatch.setattr(adapter, '_load_anchorcite', forbidden)
    record = evidence(); mutate(record)
    with pytest.raises(ValueError):
        adapter.analyze_record(record)


@pytest.mark.parametrize('mutate', [
    lambda r: r['comparisons'][0].update(explanation='改写的理由'),
    lambda r: r['comparisons'][0]['condition'].update(text='改写的条件'),
    lambda r: r['model_selection']['comparisons'][0].update(unit_ids=['u999999']),
    lambda r: r['comparisons'][0]['citations'][0].update(unit_id='u000003'),
])
def test_comparison_expansion_must_equal_validated_original_selection(monkeypatch, mutate):
    record = comparison(); mutate(record)
    adapter = dependency(monkeypatch, lambda *args, **kwargs: None)
    with pytest.raises(ValueError):
        adapter.analyze_record(record)


def test_missing_dependency_has_explicit_unavailable_error(monkeypatch):
    adapter = module()
    def missing():
        raise adapter.AnchorciteUnavailable('AnchorCite 0.1.0 is unavailable')
    monkeypatch.setattr(adapter, '_load_anchorcite', missing)
    with pytest.raises(adapter.AnchorciteUnavailable):
        adapter.analyze_record(evidence())


def test_real_core_runs_without_semantic_model_and_keeps_chinese_limits():
    adapter = module()
    pytest.importorskip('anchorcite')
    result = adapter.analyze_record(evidence())
    assert result['engine']['models_loaded'] is False
    assert all(item['semantic_verdict'] is None for item in result['items'])
    assert result['summary']['semantic_checked_count'] == 0


def test_public_engine_loader_returns_explicit_lexical_instance(monkeypatch):
    adapter = dependency(monkeypatch, lambda *args, **kwargs: None)
    anchor, scorer, version = adapter.load_engine()
    assert callable(anchor) and isinstance(scorer, LexicalOnly) and version == '0.1.0'


@pytest.mark.parametrize('missing', [False, True])
def test_dependency_missing_or_wrong_distribution_version_is_unavailable(monkeypatch, missing):
    adapter = module()
    def version(name):
        if missing:
            raise adapter.metadata.PackageNotFoundError(name)
        return '0.2.0'
    monkeypatch.setattr(adapter.metadata, 'version', version)
    with pytest.raises(adapter.AnchorciteUnavailable):
        adapter.load_engine()


def test_source_units_reject_boolean_offsets_instead_of_treating_them_as_integers(monkeypatch):
    record = evidence(); record['source_units'][0]['start'] = False
    adapter = dependency(monkeypatch, lambda *args, **kwargs: None)
    with pytest.raises(ValueError):
        adapter.analyze_record(record)


def test_legacy_original_reference_is_preserved_even_with_explicit_null_unit_id(monkeypatch):
    record = evidence(False)
    record['model_draft']['technical_points'][0]['citations'][0]['unit_id'] = None
    result = dependency(monkeypatch, lambda *args, **kwargs: native()).analyze_record(record)
    citation = result['items'][0]['citations'][0]
    assert citation['source_reference'] == record['model_draft']['technical_points'][0]['citations'][0]
    assert citation['candidate']['paragraph_start'] == 4


def test_nonbmp_paragraph_offsets_use_codepoints(monkeypatch):
    record = evidence()
    record['source_snapshot']['claims'][0]['text'] = '😀序。风冷散热。'
    from app.patent_evidence import patent_source_hash
    record['source_snapshot']['source_hash'] = patent_source_hash(record['source_snapshot'])
    record['source_units'] = [dict(unit_id='u000001', section='claims', paragraph_id='cl0001',
        start=0, end=3, text='😀序。'), units()[1],
        dict(unit_id='u000003', section='description', paragraph_id='p0001',
            start=0, end=12, text='其他段落可支持不同结论。')]
    result = dependency(monkeypatch, lambda *args, **kwargs: native()).analyze_record(record)
    candidate = result['items'][0]['citations'][0]['candidate']
    assert candidate['paragraph_start'] == 4 and candidate['paragraph_end'] == 6


def test_insufficient_comparison_without_citations_stays_unchecked(monkeypatch):
    record = comparison()
    record['model_selection']['comparisons'][0]['unit_ids'] = []
    record['comparisons'][0]['citations'] = []
    record['citation_check']['citation_count'] = 0
    def forbidden(*args, **kwargs):
        pytest.fail('no original citation must not invoke the locator')
    result = dependency(monkeypatch, forbidden).analyze_record(record)
    assert result['items'][0]['citations'] == []
    assert result['items'][0]['semantic_verdict'] is None
    assert result['summary'] == dict(statement_count=1, original_citation_count=0,
        candidate_span_count=0, items_without_citations=1, semantic_checked_count=0)
