"""Optional, offline lexical diagnostics for already validated patent citations.

Nothing imports AnchorCite until an explicit analysis request. Only the original
selected quotation is passed to the library, with an explicit lexical scorer.
Lexical candidates never establish semantic support or industrial suitability.
"""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import importlib
from importlib import metadata
import json
import math
from numbers import Real

from app.evidence_units import build_source_units
from app.paper_models import RetrievalError
from app.patent_comparison import check_source_metadata, selected_comparisons
from app.patent_comparison_models import PatentComparisonInput
from app.patent_evidence import check_source, checked_draft, patent_source_hash
from app.patent_models import PatentFulltextInput


VERSION = '0.1.0'
EVIDENCE_SCHEMAS = ('patent-evidence-card/1.0', 'patent-evidence-card/1.1')
COMPARISON_SCHEMA = 'patent-condition-comparison/1.0'
WARNINGS = (
    '本报告只做 AnchorCite 词法候选定位；词法分数不能表示主张获得支持。',
    'AnchorCite 0.1.0 基础分词主要针对英文，会丢弃汉字且按英文标点切句；中文结果须单独人工核对。',
    '未进行语义支持判断，semantic_status 为 not_evaluated；未加载语义模型。',
    '出处或词法候选均不证明企业条件成立、技术方案适用性或工程效果。',
    '仅分析当前稿的原选引用；不处理待采用稿、历史稿，不从全文重新寻找替代证据。',
)


class AnchorciteUnavailable(RuntimeError):
    """The explicitly required optional core dependency cannot be used."""


def _load_anchorcite():
    """Load a pinned core only; never resolve a default scorer or install extras."""
    try:
        if metadata.version('anchorcite') != VERSION:
            raise AnchorciteUnavailable('需要可选依赖 AnchorCite 0.1.0；未自动安装或下载模型。')
        package = importlib.import_module('anchorcite')
        if package.__version__ != VERSION:
            raise AnchorciteUnavailable('AnchorCite 包版本与所需 0.1.0 不一致。')
        return package.anchor_claim, package.LexicalScorer
    except AnchorciteUnavailable:
        raise
    except (ImportError, AttributeError, metadata.PackageNotFoundError) as exc:
        raise AnchorciteUnavailable('可选依赖 AnchorCite 0.1.0 不可用；未自动安装或下载模型。') from exc


def load_engine():
    """Return the pinned callable and an explicit lexical scorer, without models."""
    anchor_claim, lexical_scorer = _load_anchorcite()
    try:
        scorer = lexical_scorer()
    except Exception as exc:
        raise AnchorciteUnavailable('AnchorCite 词法组件不可用；未回退到语义模型。') from exc
    return anchor_claim, scorer, VERSION


def _same_json(left, right):
    # Python equality otherwise treats boolean offsets as the integers 0 and 1.
    options = dict(ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return json.dumps(left, **options) == json.dumps(right, **options)


def _current_record(record):
    if not isinstance(record, dict):
        raise ValueError('输入须为当前证据卡或条件对照 JSON 对象。')
    if 'run' in record:
        record = record['run']
    elif 'revision' in record:
        revision = record['revision']
        if not isinstance(revision, dict):
            raise ValueError('当前条件对照版本无效。')
        record = revision.get('result')
    if not isinstance(record, dict):
        raise ValueError('缺少当前稿。')
    return deepcopy(record)


def _checked_record(record):
    """Reuse production provenance and selection contracts without fetching data."""
    schema = record.get('schema_version')
    if schema not in (*EVIDENCE_SCHEMAS, COMPARISON_SCHEMA):
        raise ValueError('不支持的当前稿版本。')
    raw_source = record['source_snapshot']
    if not isinstance(raw_source, dict):
        raise ValueError('来源快照无效。')
    route = PatentFulltextInput.model_validate({key: raw_source[key]
        for key in ('query', 'field', 'page', 'position', 'publication_number')})
    source = check_source(raw_source, route)
    check_source_metadata(source)
    source_hash = patent_source_hash(source)
    if raw_source.get('source_hash') != source_hash:
        raise ValueError('来源快照哈希不匹配。')
    if (record.get('publication_number') != source['publication_number']
            or record.get('title') != source['title']):
        raise ValueError('当前稿专利身份与来源不一致。')
    units = build_source_units(source)
    registry = {unit['unit_id']: unit for unit in units}
    if schema != EVIDENCE_SCHEMAS[0]:
        if record.get('citation_method') != 'source-unit-selection/1.0' or not _same_json(record.get('source_units'), units):
            raise ValueError('原文单元或引用选择方式与规范来源不一致。')
    items = []
    if schema in EVIDENCE_SCHEMAS:
        draft, count = checked_draft(record['model_draft'], source)
        if schema == EVIDENCE_SCHEMAS[1] and 'inferences' not in record['model_draft']:
            raise ValueError('新版证据卡须明确保存推测条目。')
        for group in ('technical_points', 'conditions', 'limitations', 'inferences'):
            for index, finding in enumerate(draft.get(group, [])):
                references = record['model_draft'][group][index]['citations']
                items.append((f'{group}.{index}', group, finding['text'], references))
        relevance = draft['relevance']
        items.append(('relevance', 'relevance', relevance['text'], record['model_draft']['relevance']['citations']))
        if schema == EVIDENCE_SCHEMAS[1] and any(ref.get('unit_id') is None
                for _, _, _, refs in items for ref in refs):
            raise ValueError('新版证据卡的引用须包含原文单元编号。')
    else:
        body = PatentComparisonInput.model_validate(dict(**route.model_dump(), expected_source_hash=source_hash,
            need_context=record['need_context'], conditions_confirmed=True, conditions=record['conditions']))
        _, comparisons, count = selected_comparisons(record['model_selection'], body, units)
        if not _same_json(record['comparisons'], comparisons):
            raise ValueError('条件对照扩展与原始模型选择不一致。')
        for row in comparisons:
            condition = row['condition']
            claim = (f"条件：{condition['text']}\n类别：{condition['category']}；要求：{condition['requirement']}\n"
                f"模型初步状态：{row['status']}\n理由：{row['explanation']}")
            items.append((f"conditions.{condition['condition_id']}", 'condition_comparison', claim, row['citations']))
    check = record.get('citation_check')
    if (not isinstance(check, dict) or check.get('status') != 'matched'
            or type(check.get('citation_count')) is not int or check['citation_count'] != count):
        raise ValueError('原引用核对状态或数量不一致。')
    return source, source_hash, registry, items


def _candidate(native, reference, source, registry):
    quote = reference['quote']
    start, end, score = native.start_offset, native.end_offset, native.score
    if (type(start) is not int or type(end) is not int or not 0 <= start < end <= len(quote)
            or not isinstance(native.claim, str) or native.claim != quote[start:end]
            or isinstance(score, bool) or not isinstance(score, Real)
            or not math.isfinite(score) or not 0 <= score <= 1):
        raise ValueError('Invalid lexical candidate span or score')
    warnings = []
    if reference.get('unit_id') is not None:
        base = registry[reference['unit_id']]['start']
    else:
        paragraph = next(row['text'] for row in source[reference['section']]
            if row['id'] == reference['paragraph_id'])
        base = paragraph.find(quote)
        if paragraph.find(quote, base + 1) != -1:
            base = None
            warnings.append('旧版引用在指定段落中多次出现，位置存在歧义，未选择第一处。')
    return dict(quote=native.claim, start=start, end=end,
        paragraph_start=None if base is None else base + start,
        paragraph_end=None if base is None else base + end, lexical_score=float(score)), warnings


def analyze_record(record):
    """Return a new diagnostics sidecar, preserving the supplied current record."""
    try:
        current = _current_record(record)
        record_hash = hashlib.sha256(json.dumps(current, ensure_ascii=False, sort_keys=True,
            separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()
        source, source_hash, registry, statements = _checked_record(current)
    except (KeyError, TypeError, RetrievalError, RecursionError) as exc:
        raise ValueError('当前稿或原引用未通过来源结构核对。') from exc
    anchor_claim, scorer, _ = load_engine()
    items, span_count, citation_count, uncited = [], 0, 0, 0
    for identifier, kind, claim, references in statements:
        citations = []
        for reference in references:
            citation_count += 1
            result = dict(source_reference=deepcopy(reference), location_status='no_anchor', candidate=None, warnings=[])
            try:
                native = anchor_claim(claim, reference['quote'], scorer=scorer)
                if native is not None:
                    result['candidate'], result['warnings'] = _candidate(native, reference, source, registry)
                    result['location_status'] = 'located'
                    span_count += 1
                else:
                    result['warnings'].append('原选引用中未得到词法候选；这不等于主张不受支持。')
            except Exception:
                result.update(location_status='error', candidate=None,
                    warnings=['词法定位异常或返回位置/分数无效；原引用保留，未作语义判断。'])
            citations.append(result)
        uncited += not references
        items.append(dict(statement_id=identifier, kind=kind, claim_text=claim,
            semantic_status='not_evaluated', semantic_verdict=None, citations=citations))
    warnings = list(WARNINGS)
    if uncited:
        warnings.append('无原选引用的条目定位为 not_run，未调用定位器，也未制造不支持结论。')
    return dict(schema_version='anchorcite-citation-diagnostics/1.0',
        created_at=datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
        engine=dict(name='anchorcite', version=VERSION, scorer='LexicalScorer',
            semantic_status='not_evaluated', models_loaded=False),
        input=dict(record_schema=current['schema_version'], publication_number=current['publication_number'],
            source_hash=source_hash, record_hash=record_hash, scope='current_selected_citations'),
        items=items, summary=dict(statement_count=len(items), original_citation_count=citation_count,
            candidate_span_count=span_count, items_without_citations=uncited, semantic_checked_count=0), warnings=warnings)
