"""Bounded, offline public-source projection; edits never receive semantic labels.

Callers must supply genuinely public frozen snapshots. Field allowlisting avoids
exporting enterprise requirements, but cannot certify that a supplied title or
paragraph is public. No settings, credentials, files or network are accessed here.
"""
from collections.abc import Sequence, Set
from decimal import Decimal, localcontext
import re
from urllib.parse import urlsplit

from app.paper_models import RetrievalError
from app.patent_evidence import SOURCE_FIELDS
from evals.run_patent_evidence import validate_cases


MAX_PARAGRAPH_CHARS = 3000
MAX_PARAGRAPH_NUMBER_CHARS = 100
_METADATA_LIMITS = dict(publication_number=32, title=500, source_url=2048,
                        retrieved_at=100, source_hash=64)
_NUMBER = re.compile(r'[0-9一二三四五六七八九十百千万零〇两]')
_QUANTITY = re.compile(
    r'[0-9一二三四五六七八九十百千万零〇两](?:[0-9.]*|)\s*'
    r'(?:毫米|厘米|微米|纳米|千米|米|摄氏度|分钟|小时|秒|千克|公斤|克|元|伏|安|瓦|帕|度|'
    r'mm|cm|nm|μm|µm|km|MPa|kPa|Pa|kg|kW|°C|℃|%|％|[mKsVAW])')
_COMPARISON = re.compile(r'不超过|不小于|不大于|不低于|不少于|不高于|大于|小于|至少|至多|范围|上限|下限')
_STATE = re.compile(r'无需|不需要|未开展|未进行|未测试|未试验|未验证|未证实|尚未|无法|不能|不得|没有|不采用|不包括')
_OPTIONAL = re.compile(r'优选|可选|可采用|可以采用')
# Deliberately narrow: no signed/scientific values, compound units, areas or volumes.
_LENGTH_EDIT = re.compile(
    r'(?<![A-Za-z0-9_.+,\-^×*/])(?P<value>[0-9]{1,12}(?:\.[0-9]{1,6})?)'
    r'[ \t]*(?:毫米|厘米|微米|纳米|米|mm|cm|μm|µm|nm|m)(?![A-Za-z0-9²³^/])')
# This fallback accepts only a direct, single negation. Reject other negatives,
# conditionals, quotations and reported speech rather than guessing their scope.
_NO_NEED_UNSAFE = re.compile(
    r'不|未|无|没|非|否|勿|难|避免|防止|免|如果|假如|假设|若|当|除非|只要|只有|'
    r'即使|是否|可能|也许|或许|认为|声称|宣称|所谓|表示|据称|例如|比如|'
    r'在[^。！？；\n]*时|[“”‘’「」『』\"\'？?]')


def _public_metadata(source):
    metadata = {key: source.get(key) for key in _METADATA_LIMITS}
    if any(not isinstance(value, str) or not value.strip() or len(value) > _METADATA_LIMITS[key]
           for key, value in metadata.items()):
        raise ValueError('Invalid public source metadata')
    url = urlsplit(metadata['source_url'])
    if (url.scheme != 'https' or not url.hostname or url.username is not None
            or url.password is not None or url.query or url.fragment):
        raise ValueError('Invalid public source metadata: require a public HTTPS locator without query or credentials')
    return metadata


def _tags(text):
    tags = []
    if _QUANTITY.search(text) or _NUMBER.search(text) and _COMPARISON.search(text):
        tags.append('numeric_or_comparison')
    if _STATE.search(text):
        tags.append('negation_or_evidence_state')
    if _OPTIONAL.search(text):
        tags.append('preferred_or_optional')
    return tags or ['other']


def _paragraph(section, row):
    return dict(section=section, paragraph_id=row['id'], number=row.get('number'), text=row['text'])


def _challenge(text):
    match = _LENGTH_EDIT.search(text)
    if match is not None:
        start, end = match.span('value')
        before = text[start:end]
        with localcontext() as context:
            context.prec = 28
            after = format(Decimal(before) + 1, 'f')
    else:
        before = next((word for word in ('至少', '优选') if word in text), None)
        if before is None:
            if (text.count('不需要') != 1 or '不需要的' in text
                    or _NO_NEED_UNSAFE.search(text.replace('不需要', '', 1))):
                return None
            before = '不需要'
        start = text.index(before)
        end = start + len(before)
        after = {'至少': '至多', '优选': '必须', '不需要': '需要'}[before]
    if text[start:end] != before:
        raise ValueError('Controlled edit does not match its source slice')
    return dict(claim_text=text[:start] + after + text[end:], expected_verdict=None,
        label_basis='unlabelled_controlled_edit',
        edit=dict(start=start, end=end, before=before, after=after))


def _exclusion_keys(exclude_paragraphs):
    if (not isinstance(exclude_paragraphs, (Sequence, Set))
            or isinstance(exclude_paragraphs, (str, bytes, bytearray))
            or len(exclude_paragraphs) > 2000):
        raise ValueError('exclude_paragraphs must contain at most 2000 paragraph keys')
    keys = set()
    for key in exclude_paragraphs:
        if (not isinstance(key, (list, tuple)) or len(key) != 3
                or any(not isinstance(value, str) or not value.strip() for value in key)
                or len(key[0]) > _METADATA_LIMITS['publication_number']
                or key[1] not in ('claims', 'description') or len(key[2]) > 100):
            raise ValueError('exclude_paragraphs must contain publication/section/paragraph triples')
        keys.add(tuple(key))
    return keys


def build_public_fragments(cases, per_source=3, *, exclude_paragraphs=(), diverse=False):
    """Select up to three distinct exact paragraphs per validated public patent.

    Numeric/comparison paragraphs precede evidence-state paragraphs, then optional
    embodiments, then other text. Ties preserve claims/description paragraph order.
    Oversized paragraphs or immediate context are rejected instead of truncated.
    Excerpt and edit offsets are Python Unicode code-point offsets, end-exclusive.
    Identity labels establish literal preservation only. Challenge labels stay null,
    including overlapping bounds and preference-to-necessity edits.
    Exclusion keys match only the main paragraph; exact original neighbor context
    is retained. Diverse selection first takes one paragraph per primary tag,
    then fills remaining slots in the existing priority order.
    """
    if type(per_source) is not int or not 1 <= per_source <= 3:
        raise ValueError('per_source must be an integer from 1 to 3')
    if type(diverse) is not bool:
        raise ValueError('diverse must be a boolean')
    excluded = _exclusion_keys(exclude_paragraphs)
    if not isinstance(cases, list) or not 1 <= len(cases) <= 5:
        raise ValueError('Expected 1–5 frozen public cases')
    for case in cases:
        if (not isinstance(case, dict) or not isinstance(case.get('source_snapshot'), dict)
                or not set(SOURCE_FIELDS).issubset(case['source_snapshot'])):
            raise ValueError('Invalid frozen public case shape')
    try:
        validated = validate_cases(cases)
    except RetrievalError as error:
        raise ValueError('Invalid frozen public source') from error
    summaries, fragments, rejections = [], [], []
    priorities = {'numeric_or_comparison': 0, 'negation_or_evidence_state': 1,
                  'preferred_or_optional': 2, 'other': 3}
    for case in sorted(validated, key=lambda value: value['source_snapshot']['publication_number']):
        source = case['source_snapshot']
        metadata = _public_metadata(source)
        candidates = []
        rejected_before = len(rejections)
        for section_order, section in enumerate(('claims', 'description')):
            rows = source[section]
            for index, row in enumerate(rows):
                if (metadata['publication_number'], section, row['id']) in excluded:
                    rejections.append(dict(publication_number=metadata['publication_number'],
                        section=section, paragraph_id=row['id'], reason='excluded_paragraph'))
                    continue
                previous = rows[index - 1] if index else None
                following = rows[index + 1] if index + 1 < len(rows) else None
                reason = None
                if len(row['text']) > MAX_PARAGRAPH_CHARS:
                    reason = 'paragraph_too_long'
                elif len(row.get('number') or '') > MAX_PARAGRAPH_NUMBER_CHARS:
                    reason = 'paragraph_metadata_too_long'
                elif any(neighbor is not None and len(neighbor['text']) > MAX_PARAGRAPH_CHARS
                         for neighbor in (previous, following)):
                    reason = 'context_too_long'
                elif any(neighbor is not None and len(neighbor.get('number') or '') > MAX_PARAGRAPH_NUMBER_CHARS
                         for neighbor in (previous, following)):
                    reason = 'context_metadata_too_long'
                if reason:
                    rejections.append(dict(publication_number=metadata['publication_number'],
                        section=section, paragraph_id=row['id'], reason=reason))
                    continue
                tags = _tags(row['text'])
                candidates.append((priorities[tags[0]], section_order, index, section, row,
                    dict(previous=_paragraph(section, previous) if previous else None,
                         next=_paragraph(section, following) if following else None), tags))
        seen_text, distinct = set(), []
        for candidate in sorted(candidates, key=lambda candidate: candidate[:3]):
            _, _, _, section, row, _, _ = candidate
            text = row['text']
            if text in seen_text:
                rejections.append(dict(publication_number=metadata['publication_number'],
                    section=section, paragraph_id=row['id'], reason='duplicate_text'))
                continue
            seen_text.add(text)
            distinct.append(candidate)
        selected = []
        if diverse:
            primary_tags = set()
            for index, candidate in enumerate(distinct):
                primary = candidate[-1][0]
                if primary not in primary_tags:
                    selected.append(index)
                    primary_tags.add(primary)
                    if len(selected) == per_source:
                        break
        for index in range(len(distinct)):
            if len(selected) == per_source:
                break
            if index not in selected:
                selected.append(index)
        for index in selected:
            _, _, _, section, row, context, tags = distinct[index]
            text = row['text']
            fragments.append(dict(fragment_id=f'pf{len(fragments) + 1:06d}', **metadata,
                **_paragraph(section, row), excerpt=dict(text=text, start=0, end=len(text)),
                context=context, selection_tags=tags,
                identity_case=dict(claim_text=text, expected_verdict='supported',
                                   label_basis='literal_identity_not_engineering_truth'),
                challenge_case=_challenge(text)))
        summaries.append(dict(**metadata, paragraph_count=len(source['claims']) + len(source['description']),
            selected_count=len(selected), rejected_count=len(rejections) - rejected_before))
    return dict(schema='public-patent-fragments/1.0', source_summaries=summaries, fragments=fragments,
        rejections=rejections, limits=dict(max_sources=5, per_source=per_source,
            max_paragraph_chars=MAX_PARAGRAPH_CHARS, max_context_neighbors=2,
            max_paragraph_number_chars=MAX_PARAGRAPH_NUMBER_CHARS,
            max_generated_claim_chars=MAX_PARAGRAPH_CHARS + 1,
            metadata_max_chars=dict(_METADATA_LIMITS), offset_unit='unicode_code_point',
            offset_end='exclusive', text_clipped=False, source_publication_verified=False,
            identity_label_scope='literal_preservation_only_not_engineering_truth',
            challenge_label_scope='unlabelled_requires_review',
            selection_scope='lexical_convenience_sample_not_random_or_expert_gold'))
