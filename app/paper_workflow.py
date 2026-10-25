"""Paginated, bounded retrieval and validated sequential local reranking.

Events are resumable client checkpoints, not persistent server jobs. Only a
query is sent to OpenAlex. No operation here calls a generative model.
"""
import asyncio
import copy
from datetime import datetime, timezone
import hashlib
import json
import time

from app.openalex import PAGE_SIZE, MAX_RESPONSE_BYTES, fetch_work_page, normalize_works
from app.paper_models import RetrievalError
from app.retrieval import THRESHOLDS, TRANSFORM, rerank_papers

MAX_RECORDS = 5000
MAX_FETCH_BYTES = 64 * 1024 * 1024
MAX_SECONDS = 600
LOCAL_REQUEST_SIZE = 30
SCORE_FIELDS = ('id', 'raw_score', 'score', 'display_group', 'rerank_rank', 'unscored_reason',
                'tokens_before', 'tokens_after', 'truncated', 'passage_used', 'input_ids')


def now():
    return datetime.now(timezone.utc).isoformat()


def refresh_coverage(record):
    coverage = record['coverage']
    papers = record['papers']
    coverage.update(fetched_count=record['upstream_count'], valid_count=len(papers),
                    invalid_count=record['invalid_count'], duplicate_count=record['duplicate_count'],
                    eligible_count=sum(p['abstract_status'] == 'available' for p in papers),
                    scored_count=sum(p['raw_score'] is not None for p in papers))
    coverage['unscored_count'] = len(papers) - coverage['scored_count']
    coverage['remaining_reported'] = (None if coverage['reported_total_initial'] is None or coverage.get('page_overlap_count') else
                                      max(0, coverage['reported_total_max'] - record['upstream_count']))
    return dict(coverage)


def rank_scored(record):
    scored = sorted((p for p in record['papers'] if p['raw_score'] is not None),
                    key=lambda p: (-p['raw_score'], p['original_rank']))
    for rank, paper in enumerate(scored, 1):
        paper['rerank_rank'] = rank


async def search_events(body, settings, openalex_transport=None, reranker_transport=None, *, page_fetcher=None):
    started = time.monotonic()
    deadline = started + MAX_SECONDS
    record = dict(provider='OpenAlex', retrieved_at=now(), query=body.query, ranking_query=body.ranking_query,
                  source_acquisition={'status': 'fetching', 'cache_status': 'not_used', 'pages': []},
                  reported_total=None, upstream_count=0, invalid_count=0, duplicate_count=0, papers=[],
                  score_transform=TRANSFORM, thresholds=copy.deepcopy(THRESHOLDS),
                  rerank={'status': 'not_applicable', 'reason': 'not_run', 'error': None, 'metadata': None,
                          'batches_completed': 0},
                  coverage={'status': 'running', 'stage': 'fetching', 'stop_reason': None,
                            'paging': 'basic', 'page_size': PAGE_SIZE, 'pages_fetched': 0,
                            'reported_total_initial': None, 'reported_total_latest': None,
                            'reported_total_max': 0, 'count_changed': False, 'page_overlap_count': 0, 'processed_response_bytes': 0,
                            'limits': {'max_records': MAX_RECORDS, 'max_fetch_bytes': MAX_FETCH_BYTES,
                                       'max_seconds': MAX_SECONDS}})
    c = record['coverage']
    yield {'type': 'start', 'record': copy.deepcopy(record)}
    seen_ids, seen_dois, page_signatures, observed_ids = set(), set(), set(), set()
    page_number = 1
    fetch_error = None
    total_duration = 0
    batches = 0
    score_failure = None
    while True:
        if record['upstream_count'] + PAGE_SIZE > MAX_RECORDS:
            c['stop_reason'] = 'record_limit'
            break
        remaining_bytes = MAX_FETCH_BYTES - c['processed_response_bytes']
        if remaining_bytes <= 0:
            c['stop_reason'] = 'byte_limit'
            break
        try:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError()
            request = (page_fetcher(body.query, page_number, byte_limit=remaining_bytes)
                       if page_fetcher is not None else
                       fetch_work_page(body.query, page_number, openalex_transport, remaining_bytes,
                                       api_key=getattr(settings, 'openalex_api_key', None)))
            payload, size = await asyncio.wait_for(request, timeout=remaining)
        except TimeoutError:
            c['stop_reason'] = 'time_limit'
            break
        except RetrievalError as error:
            if not c['pages_fetched']:
                record['source_acquisition']['status'] = 'failed'
                detail = {'code': error.code, 'message': error.message, 'status_code': error.status_code}
                if error.diagnostics is not None:
                    detail['diagnostics'] = copy.deepcopy(error.diagnostics)
                yield {'type': 'error', 'error': detail,
                       'source_acquisition': copy.deepcopy(record['source_acquisition'])}
                return
            c['stop_reason'] = ('byte_limit' if error.code == 'response_too_large' and remaining_bytes < MAX_RESPONSE_BYTES
                                else error.code)
            fetch_error = {'code': error.code, 'message': error.message}
            if error.diagnostics is not None:
                fetch_error['diagnostics'] = copy.deepcopy(error.diagnostics)
            break
        record['source_acquisition']['pages'].append({'page': page_number, 'acquired_at': now()})
        # A repeated DOI may describe separate records; a repeated source ID
        # means basic paging no longer establishes unique coverage. Track raw
        # IDs even for records rejected by metadata validation.
        for item in payload['results']:
            identifier = item.get('id') if isinstance(item, dict) else None
            if isinstance(identifier, str):
                if identifier in observed_ids:
                    c['page_overlap_count'] += 1
                observed_ids.add(identifier)
        normalized = normalize_works(payload, offset=record['upstream_count'], seen_ids=seen_ids, seen_dois=seen_dois)
        count = normalized['reported_total']
        if c['reported_total_initial'] is None:
            c['reported_total_initial'] = count
        c['count_changed'] = c['count_changed'] or count != c['reported_total_initial']
        c['reported_total_latest'] = record['reported_total'] = count
        c['reported_total_max'] = max(c['reported_total_max'], count)
        c['processed_response_bytes'] += size
        c['pages_fetched'] += 1
        for name in ('upstream_count', 'invalid_count', 'duplicate_count'):
            record[name] += normalized[name]
        page_papers = normalized['papers']
        if score_failure:
            for paper in page_papers:
                if paper['abstract_status'] == 'available':
                    paper['unscored_reason'] = score_failure
        record['papers'].extend(page_papers)
        fingerprint = hashlib.sha256(json.dumps([p.get('id') if isinstance(p, dict) else None
                                                 for p in payload['results']], ensure_ascii=False).encode()).digest()
        repeated = bool(payload['results']) and fingerprint in page_signatures
        page_signatures.add(fingerprint)
        reached = record['upstream_count'] >= count
        short = normalized['upstream_count'] < PAGE_SIZE
        if repeated:
            c['stop_reason'] = 'repeated_page'
        elif short or reached:
            c['stop_reason'] = ('count_changed' if c['count_changed'] else
                                'page_overlap' if c['page_overlap_count'] else
                                'exhausted' if record['upstream_count'] == count else 'count_mismatch')
            c['completion_basis'] = 'short_page' if short else 'reported_count'
        if c['stop_reason']:
            record['source_acquisition']['status'] = ('partial' if c['stop_reason'] != 'exhausted' else
                                                     'no_results' if count == 0 else 'succeeded')
        yield {'type': 'page', 'papers': copy.deepcopy(page_papers), 'coverage': refresh_coverage(record),
               'source_acquisition': copy.deepcopy(record['source_acquisition']),
               'totals': {key: record[key] for key in ('reported_total', 'upstream_count', 'invalid_count', 'duplicate_count')}}
        # Make each acquired page useful before waiting for the next page.
        # A failed local scoring attempt is not automatically retried on later
        # pages; retrieval continues and those candidates remain unscored.
        eligible = [p for p in page_papers if p['abstract_status'] == 'available']
        if eligible and score_failure is None:
            c['stage'] = 'scoring'
            for start in range(0, len(eligible), LOCAL_REQUEST_SIZE):
                batch = eligible[start:start + LOCAL_REQUEST_SIZE]
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    outcome = {'status': 'failed', 'error': {'code': 'time_limit',
                               'message': '达到本次运行时限，已获取记录和评分保留。'}, 'metadata': None}
                else:
                    try:
                        outcome = await asyncio.wait_for(
                            rerank_papers(batch, body.ranking_query, settings, reranker_transport),
                            timeout=remaining)
                    except TimeoutError:
                        outcome = {'status': 'failed', 'error': {'code': 'time_limit',
                                   'message': '达到本次运行时限，已获取记录和评分保留。'}, 'metadata': None}
                if outcome['status'] == 'succeeded':
                    batches += 1
                    total_duration += outcome['metadata']['duration_ms']
                    record['rerank'] = outcome | {'batches_completed': batches,
                                                 'metadata': outcome['metadata'] | {'duration_ms': total_duration}}
                    yield {'type': 'scores',
                           'papers': [{key: p[key] for key in SCORE_FIELDS} for p in batch],
                           'rerank': copy.deepcopy(record['rerank']), 'coverage': refresh_coverage(record),
                           'source_acquisition': copy.deepcopy(record['source_acquisition'])}
                else:
                    previous_meta = record['rerank']['metadata']
                    record['rerank'] = outcome | {'status': 'partial' if batches else outcome['status'],
                                                 'batches_completed': batches, 'metadata': previous_meta}
                    score_failure = (outcome.get('error') or {}).get('code', 'not_run')
                    for paper in eligible[start:]:
                        paper['unscored_reason'] = score_failure
                    # Publish failure immediately using the existing checkpoint
                    # contract; no score value is fabricated or overwritten.
                    yield {'type': 'scores', 'papers': [],
                           'rerank': copy.deepcopy(record['rerank']), 'coverage': refresh_coverage(record),
                           'source_acquisition': copy.deepcopy(record['source_acquisition'])}
                    break
        if c['stop_reason']:
            break
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            c['stop_reason'] = 'time_limit'
            break
        c['stage'] = 'fetching'
        page_number += 1
        # Keep public keyless paging within its request-rate allowance while
        # never sleeping beyond the total acquisition/scoring deadline.
        await asyncio.sleep(min(1.05, remaining))

    if not c['pages_fetched']:
        record['source_acquisition']['status'] = 'failed'
        yield {'type': 'error', 'error': {'code': c['stop_reason'], 'message': '本次运行已达处理上限，尚未取得新页面，原有结果保留。', 'status_code': 504},
               'source_acquisition': copy.deepcopy(record['source_acquisition'])}
        return
    c['status'] = 'complete' if c['stop_reason'] == 'exhausted' else 'partial'
    record['source_acquisition']['status'] = ('partial' if c['status'] == 'partial' else
                                             'no_results' if record['reported_total'] == 0 else 'succeeded')
    if fetch_error:
        c['error'] = fetch_error
    if not any(p['abstract_status'] == 'available' for p in record['papers']):
        record['rerank']['reason'] = 'no_candidates' if not record['papers'] else 'no_abstracts'
    rank_scored(record)
    c.update(stage='done', operation_complete=True, finished_at=now(), duration_ms=(time.monotonic() - started) * 1000)
    refresh_coverage(record)
    yield {'type': 'complete', 'record': record}
