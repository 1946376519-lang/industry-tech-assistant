"""Incremental paper scoring against mock HTTP boundaries, never a live API."""
import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from app import paper_workflow
from app.paper_models import PaperSearchInput
from test_paper_search import scoring, work


BODY = PaperSearchInput(query='equipment noise reduction', ranking_query='equipment noise reduction')
SETTINGS = SimpleNamespace(reranker_base_url='http://127.0.0.1:8765')


@pytest.fixture(autouse=True)
def no_paging_delay(monkeypatch):
    async def immediate(_):
        pass
    monkeypatch.setattr(paper_workflow.asyncio, 'sleep', immediate)


def boundaries(pages, *, fail_batch=None, after_score=None):
    trace, score_ids = [], []

    def upstream(request):
        number = int(request.url.params['page'])
        trace.append(f'fetch:{number}')
        value = pages[number - 1]
        if isinstance(value, Exception):
            raise value
        return value if isinstance(value, httpx.Response) else httpx.Response(200, json=value)

    def reranker(request):
        ids = [p['id'] for p in json.loads(request.content)['papers']]
        score_ids.append(ids)
        trace.append(f'score:{len(score_ids)}')
        if len(score_ids) == fail_batch:
            return httpx.Response(503, json={'error': {'code': 'inference_failed'}})
        if after_score:
            after_score()
        return httpx.Response(200, json=scoring(ids, [int(i.rsplit('W', 1)[1]) / 100 for i in ids]))

    return httpx.MockTransport(upstream), httpx.MockTransport(reranker), trace, score_ids


def page(items, count):
    return {'meta': {'count': count}, 'results': items}


def collect(upstream, reranker, trace):
    async def consume():
        events = []
        async for event in paper_workflow.search_events(BODY, SETTINGS, upstream, reranker):
            events.append(event)
            trace.append('event:' + event['type'])
        return events
    return asyncio.run(consume())


def test_first_page_scores_are_emitted_before_second_page_is_requested():
    upstream, reranker, trace, batches = boundaries([
        page([work(i) for i in range(1, 101)], 101), page([work(101)], 101)])
    events = collect(upstream, reranker, trace)
    assert trace.index('event:scores') < trace.index('fetch:2')
    assert [len(batch) for batch in batches] == [30, 30, 30, 10, 1]
    first_page = next(event for event in events if event['type'] == 'page')
    first_scores = next(event for event in events if event['type'] == 'scores')
    assert all(p['raw_score'] is None for p in first_page['papers'])
    assert first_scores['coverage']['pages_fetched'] == 1
    assert first_scores['coverage']['scored_count'] == 30
    assert first_scores['source_acquisition']['status'] == 'fetching'
    final = events[-1]['record']
    assert final['coverage']['scored_count'] == 101
    assert final['coverage']['status'] == 'complete'
    assert final['papers'][-1]['rerank_rank'] == 1


def test_stopping_after_first_score_checkpoint_does_not_fetch_later_pages():
    upstream, reranker, trace, batches = boundaries([
        page([work(i) for i in range(1, 101)], 101), page([work(101)], 101)])

    async def consume_first_scores():
        stream = paper_workflow.search_events(BODY, SETTINGS, upstream, reranker)
        try:
            async for event in stream:
                if event['type'] == 'scores':
                    return event
        finally:
            await stream.aclose()

    checkpoint = asyncio.run(consume_first_scores())
    assert 'fetch:2' not in trace
    assert len(batches) == 1 and checkpoint['coverage']['scored_count'] == 30
    assert checkpoint['source_acquisition']['status'] == 'fetching'


def test_first_bge_failure_is_not_retried_on_later_pages_and_candidates_are_kept():
    upstream, reranker, trace, batches = boundaries([
        page([work(i) for i in range(1, 101)], 102), page([work(101), work(102)], 102)], fail_batch=1)
    record = collect(upstream, reranker, trace)[-1]['record']
    assert len(batches) == 1 and trace.count('fetch:2') == 1
    assert len(record['papers']) == 102 and record['coverage']['scored_count'] == 0
    assert record['coverage']['status'] == 'complete'
    assert record['rerank']['status'] == 'failed'
    assert all(p['unscored_reason'] == 'inference_failed' for p in record['papers'])


@pytest.mark.parametrize('fail_batch,scored,status', [(1, 0, 'failed'), (2, 30, 'partial')])
def test_bge_failure_emits_empty_score_checkpoint_before_fetching_later_pages(fail_batch, scored, status):
    upstream, reranker, trace, batches = boundaries([
        page([work(i) for i in range(1, 101)], 102), page([work(101), work(102)], 102)],
        fail_batch=fail_batch)
    events = collect(upstream, reranker, trace)
    failures = [event for event in events if event['type'] == 'scores' and event['rerank'].get('error')]
    assert len(failures) == 1
    checkpoint = failures[0]
    assert checkpoint['papers'] == []  # Report status without inventing or overwriting a score.
    assert checkpoint['rerank']['status'] == status
    assert checkpoint['rerank']['error']['code'] == 'inference_failed'
    assert checkpoint['rerank']['batches_completed'] == fail_batch - 1
    assert checkpoint['coverage']['scored_count'] == scored
    assert checkpoint['coverage']['unscored_count'] == 100 - scored
    assert checkpoint['source_acquisition']['status'] == 'fetching'
    assert [p['page'] for p in checkpoint['source_acquisition']['pages']] == [1]
    score_event_positions = [i for i, value in enumerate(trace) if value == 'event:scores']
    assert len(score_event_positions) == fail_batch
    assert score_event_positions[-1] < trace.index('fetch:2')
    final = events[-1]['record']
    assert len(batches) == fail_batch and len(final['papers']) == 102
    assert final['coverage']['scored_count'] == scored
    assert all(p['unscored_reason'] == 'inference_failed' for p in final['papers'][scored:])


def test_later_bge_failure_retains_earlier_scores_and_marks_new_pages_unscored():
    upstream, reranker, trace, batches = boundaries([
        page([work(i) for i in range(1, 101)], 102), page([work(101), work(102)], 102)], fail_batch=2)
    record = collect(upstream, reranker, trace)[-1]['record']
    assert len(batches) == 2 and trace.index('score:2') < trace.index('fetch:2')
    assert record['rerank']['status'] == 'partial'
    assert record['coverage']['scored_count'] == 30 and record['coverage']['unscored_count'] == 72
    assert all(p['raw_score'] is not None for p in record['papers'][:30])
    assert all(p['unscored_reason'] == 'inference_failed' for p in record['papers'][30:])


def test_missing_abstract_page_skips_bge_but_later_eligible_page_is_scored():
    upstream, reranker, trace, batches = boundaries([
        page([work(i, abstract_inverted_index=None) for i in range(1, 101)], 101),
        page([work(101)], 101)])
    record = collect(upstream, reranker, trace)[-1]['record']
    assert len(batches) == 1 and trace.index('fetch:2') < trace.index('score:1')
    assert record['coverage']['scored_count'] == 1 and record['coverage']['unscored_count'] == 100
    assert all(p['unscored_reason'] == 'missing' for p in record['papers'][:100])


def test_later_network_failure_keeps_already_emitted_scores():
    upstream, reranker, trace, batches = boundaries([
        page([work(i) for i in range(1, 101)], 101), httpx.ReadTimeout('mock upstream timeout')])
    record = collect(upstream, reranker, trace)[-1]['record']
    assert trace.index('event:scores') < trace.index('fetch:2')
    assert record['coverage']['status'] == 'partial'
    assert record['coverage']['stop_reason'] == 'openalex_timeout'
    assert record['source_acquisition']['status'] == 'partial'
    assert record['coverage']['scored_count'] == 100 and len(batches) == 4


def test_deadline_after_first_batch_stops_further_inference_and_page_requests(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(paper_workflow, 'time', SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(paper_workflow, 'MAX_SECONDS', 10)
    upstream, reranker, trace, batches = boundaries([
        page([work(i) for i in range(1, 101)], 101), page([work(101)], 101)],
        after_score=lambda: clock.__setitem__(0, 11.0))
    record = collect(upstream, reranker, trace)[-1]['record']
    assert 'fetch:2' not in trace and len(batches) == 1
    assert record['coverage']['stop_reason'] == 'time_limit'
    assert record['coverage']['status'] == 'partial'
    assert record['coverage']['scored_count'] == 30
    assert all(p['unscored_reason'] == 'time_limit' for p in record['papers'][30:])


def test_cross_page_duplicates_are_never_rescored_or_lost():
    upstream, reranker, trace, batches = boundaries([
        page([work(i) for i in range(1, 101)], 103),
        page([work(1), work(101, abstract_inverted_index=None), work(102)], 103)])
    record = collect(upstream, reranker, trace)[-1]['record']
    scored_ids = [identifier for batch in batches for identifier in batch]
    assert len(scored_ids) == len(set(scored_ids)) == 101
    assert record['coverage']['page_overlap_count'] == 1 and record['duplicate_count'] == 1
    assert len(record['papers']) == 102 and record['coverage']['unscored_count'] == 1
    assert record['coverage']['status'] == 'partial'
