"""Exercise actual adapters/workflow against controlled external HTTP boundaries."""
import json

from fastapi.testclient import TestClient
import httpx
import pytest

from app.main import create_app
from app.config import Settings
from test_paper_search import work, scoring


def page_data(items, count):
    return {'meta': {'count': count}, 'results': items}


def paged_client(pages, *, fail_batch=None):
    calls = {'openalex': [], 'reranker': [], 'deepseek': []}

    def oa(request):
        calls['openalex'].append(request)
        page = int(request.url.params.get('page', 1))
        value = pages[page - 1]
        return value if isinstance(value, httpx.Response) else httpx.Response(200, json=value)

    def rr(request):
        calls['reranker'].append(request)
        if len(calls['reranker']) == fail_batch:
            return httpx.Response(503, json={'error': {'code': 'inference_failed', 'message': 'private secret'}})
        ids = [p['id'] for p in json.loads(request.content)['papers']]
        return httpx.Response(200, json=scoring(ids, [int(i.rsplit('W', 1)[1]) / 100 for i in ids]))

    def ds(request):
        calls['deepseek'].append(request)
        raise AssertionError('Pagination must not call DeepSeek')

    app = create_app(Settings(), transport=httpx.MockTransport(ds),
                     openalex_transport=httpx.MockTransport(oa), reranker_transport=httpx.MockTransport(rr))
    return TestClient(app), calls


def run_search(client, *, stream=False):
    return client.post('/api/papers/search', json={'query': 'public grinding example', 'ranking_query': '设备降温'},
                       headers={'Accept': 'application/x-ndjson'} if stream else {})


def test_pages_deduplicate_globally_and_rank_across_multiple_local_batches():
    first = [work(i) for i in range(1, 101)]
    second = [work(1)] + [work(i) for i in range(101, 134)] + [work(134, abstract_inverted_index=None)]
    client, calls = paged_client([page_data(first, 135), page_data(second, 135)])
    response = run_search(client)
    assert response.status_code == 200
    data = response.json()
    assert len(data['papers']) == 134 and data['upstream_count'] == 135
    assert data['duplicate_count'] == 1 and data['papers'][-2]['original_rank'] == 134
    assert [r.url.params['page'] for r in calls['openalex']] == ['1', '2']
    assert all(r.url.params['per_page'] == '100' and 'sample' not in r.url.params for r in calls['openalex'])
    assert [len(json.loads(r.content)['papers']) for r in calls['reranker']] == [30, 30, 30, 10, 30, 3]
    assert data['papers'][-2]['rerank_rank'] == 1 and data['papers'][0]['rerank_rank'] == 133
    assert data['coverage']['status'] == 'partial' and data['coverage']['stop_reason'] == 'page_overlap'
    assert data['coverage']['fetched_count'] == 135 and data['coverage']['remaining_reported'] is None
    assert data['coverage']['scored_count'] == 133 and data['coverage']['unscored_count'] == 1
    assert calls['deepseek'] == []
    assert all('设备' not in str(r.url) for r in calls['openalex'])


def test_later_rate_limit_preserves_and_scores_fetched_candidates_without_retry():
    client, calls = paged_client([page_data([work(i) for i in range(1, 101)], 905),
                                 httpx.Response(429, text='private secret')])
    data = run_search(client).json()
    assert len(calls['openalex']) == 2 and len(data['papers']) == 100
    assert data['coverage']['status'] == 'partial'
    assert data['coverage']['stop_reason'] == 'openalex_rate_limited'
    assert data['coverage']['remaining_reported'] == 805 and data['coverage']['scored_count'] == 100
    assert data['rerank']['status'] == 'succeeded' and 'private secret' not in json.dumps(data)


def test_failed_later_scoring_batch_keeps_validated_earlier_scores():
    client, calls = paged_client([page_data([work(i) for i in range(1, 66)], 65)], fail_batch=2)
    data = run_search(client).json()
    assert len(calls['reranker']) == 2
    assert data['coverage']['status'] == 'complete'
    assert data['rerank']['status'] == 'partial'
    assert data['coverage']['scored_count'] == 30 and data['coverage']['unscored_count'] == 35
    assert data['papers'][29]['rerank_rank'] == 1
    assert all(p['score'] is None and p['unscored_reason'] == 'inference_failed' for p in data['papers'][30:])
    assert 'private secret' not in json.dumps(data)


@pytest.mark.parametrize('later_count,reason', [(101, 'count_changed'), (200, 'count_mismatch')])
def test_changed_or_inconsistent_count_never_claims_complete(later_count, reason):
    client, _ = paged_client([page_data([work(i) for i in range(1, 101)], 200),
                             page_data([work(101)], later_count)])
    data = run_search(client).json()
    assert data['coverage']['status'] == 'partial' and data['coverage']['stop_reason'] == reason
    assert data['coverage']['reported_total_initial'] == 200
    assert data['coverage']['reported_total_latest'] == later_count


def test_repeated_full_page_stops_without_silent_duplicate_completion():
    rows = [work(i) for i in range(1, 101)]
    client, calls = paged_client([page_data(rows, 400), page_data(rows, 400)])
    data = run_search(client).json()
    assert len(calls['openalex']) == 2 and len(data['papers']) == 100
    assert data['coverage']['status'] == 'partial' and data['coverage']['stop_reason'] == 'repeated_page'


def test_reordered_overlapping_pages_cannot_be_reported_as_complete():
    rows = [work(i, abstract_inverted_index=None) for i in range(1, 101)]
    client, calls = paged_client([page_data(rows, 200), page_data(list(reversed(rows)), 200)])
    data = run_search(client).json()
    assert len(calls['openalex']) == 2 and len(data['papers']) == 100
    assert data['coverage']['status'] == 'partial'
    assert data['coverage']['stop_reason'] == 'page_overlap'
    assert data['coverage']['page_overlap_count'] == 100
    assert data['coverage']['remaining_reported'] is None


def test_runtime_record_limit_is_explicit_and_does_not_discard_fetched_papers(monkeypatch):
    from app import paper_workflow
    monkeypatch.setattr(paper_workflow, 'MAX_RECORDS', 100)
    client, calls = paged_client([page_data([work(i) for i in range(1, 101)], 905)])
    data = run_search(client).json()
    assert len(calls['openalex']) == 1 and data['coverage']['stop_reason'] == 'record_limit'
    assert data['coverage']['limits']['max_records'] == 100
    assert data['coverage']['fetched_count'] == data['coverage']['scored_count'] == 100


def test_raw_count_accounts_for_invalid_and_cross_page_doi_duplicates():
    rows = [work(i) for i in range(1, 101)]
    client, _ = paged_client([page_data(rows, 103),
                             page_data([work(101, doi='10.1234/P1'), work(102, title=' '), work(103)], 103)])
    data = run_search(client).json()
    assert data['upstream_count'] == 103
    assert data['duplicate_count'] == data['invalid_count'] == 1
    assert len(data['papers']) == 101 and data['papers'][-1]['original_rank'] == 103
    assert data['coverage']['status'] == 'complete'


def test_stream_contains_pages_then_validated_batches_and_final_coverage():
    client, _ = paged_client([page_data([work(i) for i in range(1, 34)], 33)])
    response = run_search(client, stream=True)
    assert response.headers['content-type'].startswith('application/x-ndjson')
    events = [json.loads(line) for line in response.text.splitlines()]
    assert [e['type'] for e in events] == ['start', 'page', 'scores', 'scores', 'complete']
    assert len(events[1]['papers']) == 33 and len(events[2]['papers']) == 30
    assert events[2]['coverage']['scored_count'] == 30
    assert events[-1]['record']['coverage']['scored_count'] == 33


def test_first_page_error_keeps_safe_http_error_for_json_and_error_event_for_stream():
    for stream in (False, True):
        client, calls = paged_client([httpx.Response(429, text='private secret')])
        response = run_search(client, stream=stream)
        if stream:
            assert json.loads(response.text.splitlines()[-1])['type'] == 'error'
        else:
            assert response.status_code == 429
        assert len(calls['openalex']) == 1 and not calls['reranker']
        assert 'private secret' not in response.text


def test_empty_query_result_is_complete_without_scoring():
    client, calls = paged_client([page_data([], 0)])
    data = run_search(client).json()
    assert data['coverage']['status'] == 'complete' and data['coverage']['scored_count'] == 0
    assert not calls['reranker']


def test_runtime_expiry_before_any_page_returns_error_without_external_calls(monkeypatch):
    from app import paper_workflow
    monkeypatch.setattr(paper_workflow, 'MAX_SECONDS', 0)
    client, calls = paged_client([])
    response = run_search(client)
    assert response.status_code == 504 and response.json()['error']['code'] == 'time_limit'
    assert not calls['openalex'] and not calls['reranker']


def test_cumulative_byte_limit_preserves_previous_page(monkeypatch):
    from app import paper_workflow
    first = page_data([work(i) for i in range(1, 101)], 905)
    encoded_size = len(httpx.Response(200, json=first).content)
    monkeypatch.setattr(paper_workflow, 'MAX_FETCH_BYTES', encoded_size+10)
    client, calls = paged_client([first, page_data([work(101)], 905)])
    data = run_search(client).json()
    assert data['coverage']['stop_reason'] == 'byte_limit'
    assert len(data['papers']) == 100 and data['coverage']['scored_count'] == 100
    assert len(calls['openalex']) == 2
