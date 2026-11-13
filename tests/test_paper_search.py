import copy
import json
import math

from fastapi.testclient import TestClient
import httpx
import pytest

from app.config import Settings
from app.main import create_app

REVISION = '953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e'


def work(i=1, **changes):
    item = dict(id=f'https://openalex.org/W{i}', title=f'Paper {i}', publication_year=2024,
                doi=f'https://doi.org/10.1234/p{i}', authorships=[{'author': {'display_name': 'A Researcher'}}],
                primary_location={'source': {'display_name': 'Journal'}},
                abstract_inverted_index={'Fan': [0], 'noise': [1], 'reduction': [2]})
    return item | changes


def upstream(items):
    return {'meta': {'count': 100}, 'results': items}


def scoring(ids, logits=None):
    logits = logits or [1.0] * len(ids)
    return dict(model='BAAI/bge-reranker-v2-m3', revision=REVISION, device='cuda:0', dtype='torch.float16',
                max_length=512, query_max_tokens=192, batch_size=3, duration_ms=12.5,
                scores=[dict(id=i, raw_score=s, tokens_before=3, tokens_after=3, truncated=False,
                             passage_used='Fan noise reduction', input_ids=[0, 10, 2]) for i, s in zip(ids, logits)])


def client_for(items=None, rerank=None, upstream_status=200, model_response=None):
    calls = {'openalex': [], 'reranker': [], 'deepseek': []}

    def oa(request):
        calls['openalex'].append(request)
        return httpx.Response(upstream_status, json=upstream(items if items is not None else [work()]))

    def rr(request):
        calls['reranker'].append(request)
        if callable(rerank):
            return rerank(request)
        if request.url.path == '/healthz':
            return httpx.Response(200, json=scoring([]) | {'status': 'ready'})
        ids = [p['id'] for p in json.loads(request.content)['papers']]
        return httpx.Response(200, json=copy.deepcopy(rerank) if rerank is not None else scoring(ids))

    def ds(request):
        calls['deepseek'].append(request)
        result = model_response or dict(query='fan noise reduction', explanation_zh='检索通风设备降噪研究',
                                       terms=[{'zh': '风机噪声', 'en': 'fan noise'}])
        return httpx.Response(200, json={'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(result)}}]})

    app = create_app(Settings(api_key='test-only-key'), transport=httpx.MockTransport(ds),
                     openalex_transport=httpx.MockTransport(oa), reranker_transport=httpx.MockTransport(rr))
    return TestClient(app), calls


def search(client, **changes):
    return client.post('/api/papers/search', json={'query': 'fan noise', 'ranking_query': '保留现有风机降低噪声'} | changes)


def test_api_retrieves_reranks_and_preserves_sources():
    client, calls = client_for()
    response = search(client)
    assert response.status_code == 200
    data = response.json()
    assert data['provider'] == 'OpenAlex' and data['reported_total'] == 100
    assert data['rerank']['status'] == 'succeeded'
    assert len(calls['openalex']) == len(calls['reranker']) == 1 and calls['deepseek'] == []
    query = calls['openalex'][0].url.params
    assert query['search'] == 'fan noise' and query['per_page'] == '100' and query['page'] == '1'
    assert '保留' not in str(calls['openalex'][0].url)
    paper = data['papers'][0]
    assert paper['abstract'] == 'Fan noise reduction'
    assert paper['authors'] == ['A Researcher'] and paper['venue'] == 'Journal'
    assert paper['source_url'] == 'https://openalex.org/W1'
    assert paper['raw_score'] == 1 and paper['score'] == math.tanh(.5)
    assert paper['display_group'] == 'recommended' and paper['rerank_rank'] == 1
    assert paper['input_ids'] == [0, 10, 2] and data['score_transform'] == 'tanh_half_logit_v1'


def test_deduplication_invalid_fields_and_unsafe_doi():
    rows = [work(), work(1), work(2, doi='10.1234/P1'), work(3, id='javascript:alert(1)'),
            work(4, title=' '), work(5, doi='javascript:alert(1)')]
    client, _ = client_for(rows)
    data = search(client).json()
    assert data['upstream_count'] == 6 and data['duplicate_count'] == 2 and data['invalid_count'] == 2
    assert [p['original_rank'] for p in data['papers']] == [1, 6]
    assert data['papers'][1]['doi'] is None


@pytest.mark.parametrize('index,status', [(None, 'missing'), ({}, 'empty'), ([], 'invalid_index'),
    ({'x': [True]}, 'invalid_index'), ({'x': [-1]}, 'invalid_index'), ({'x': [10000]}, 'invalid_index'),
    ({'x': [1]}, 'invalid_index'), ({'x': [0], 'y': [0]}, 'invalid_index'),
    ({'x': [0, 0]}, 'invalid_index'), ({'x' * 30001: [0]}, 'too_large')])
def test_bad_abstract_is_unscored_without_model_call(index, status):
    client, calls = client_for([work(abstract_inverted_index=index)])
    data = search(client).json()
    assert data['papers'][0]['abstract_status'] == status
    assert data['papers'][0]['raw_score'] is None and data['papers'][0]['score'] is None
    assert data['papers'][0]['display_group'] == 'unscored'
    assert data['rerank']['status'] == 'not_applicable' and data['rerank']['reason'] == 'no_abstracts'
    assert not calls['reranker']


def test_zero_results_does_not_call_local_model():
    client, calls = client_for([])
    data = search(client).json()
    assert data['papers'] == [] and data['rerank']['reason'] == 'no_candidates'
    assert not calls['reranker']


def test_missing_abstract_does_not_enter_scoring_request():
    client, calls = client_for([work(), work(2, abstract_inverted_index=None)])
    data = search(client).json()
    assert len(json.loads(calls['reranker'][0].content)['papers']) == 1
    assert data['papers'][1]['unscored_reason'] == 'missing'


@pytest.mark.parametrize('change', ['missing', 'duplicate', 'extra', 'version', 'nan', 'inf', 'tokens', 'truncated'])
def test_inconsistent_model_response_discards_all_scores(change):
    response = scoring(['https://openalex.org/W1', 'https://openalex.org/W2'])
    if change == 'missing': response['scores'].pop()
    if change == 'duplicate': response['scores'][1]['id'] = response['scores'][0]['id']
    if change == 'extra': response['scores'].append(response['scores'][0] | {'id': 'other'})
    if change == 'version': response['revision'] = 'different'
    if change == 'nan': response['scores'][0]['raw_score'] = float('nan')
    if change == 'inf': response['scores'][0]['raw_score'] = float('inf')
    if change == 'tokens': response['scores'][0]['tokens_after'] = 4
    if change == 'truncated': response['scores'][0]['truncated'] = True
    def rr(request):
        return httpx.Response(200, content=json.dumps(response))
    client, _ = client_for([work(), work(2)], rerank=rr)
    data = search(client).json()
    assert data['rerank']['status'] == 'failed'
    assert all(p['display_group'] == 'unscored' and p['raw_score'] is None and p['score'] is None for p in data['papers'])


@pytest.mark.parametrize('code,status', [('not_ready', 'unavailable'), ('busy', 'failed'), ('query_too_long', 'failed')])
def test_local_failure_retains_candidates_and_safe_error(code, status):
    client, calls = client_for(rerank=lambda request: httpx.Response(503, json={'error': {'code': code, 'message': 'test-only-key internal path'}}))
    response = search(client)
    assert response.status_code == 200
    data = response.json()
    assert len(data['papers']) == 1 and data['rerank']['status'] == status
    assert data['rerank']['metadata'] is None and 'test-only-key' not in response.text
    assert len(calls['reranker']) == 1


def test_saturated_display_values_do_not_change_raw_order():
    rr = scoring([f'https://openalex.org/W{i}' for i in range(1, 5)], [100, 101, -.00001, -2])
    client, _ = client_for([work(i) for i in range(1, 5)], rerank=rr)
    papers = search(client).json()['papers']
    assert papers[0]['score'] == papers[1]['score'] == 1
    assert papers[1]['rerank_rank'] == 1 and papers[0]['rerank_rank'] == 2
    assert papers[2]['display_group'] == 'supplementary' and papers[3]['display_group'] == 'below_threshold'


def test_zero_and_lower_boundary_groups():
    from app.retrieval import display_group, display_score
    assert display_score(0) == 0 and display_group(0) == 'recommended'
    assert display_group(-.5) == 'supplementary' and display_group(math.nextafter(-.5, -1)) == 'below_threshold'
    assert display_group(math.nextafter(0, -1)) == 'supplementary'
    assert display_group(-1) == 'below_threshold' and display_group(1) == 'recommended'
    assert all(display_score(x) <= display_score(y) for x, y in zip([-100, -1, 0, 1], [-1, 0, 1, 100]))


@pytest.mark.parametrize('changes', [{'query': ' '}, {'query': 'x' * 201}, {'ranking_query': ''}, {'ranking_query': '中' * 601}])
def test_input_validation_has_search_specific_message_and_no_calls(changes):
    client, calls = client_for()
    response = search(client, **changes)
    assert response.status_code == 422 and '6,000' not in response.text
    assert not calls['openalex'] and not calls['reranker']


def test_rate_limit_is_not_retried_or_exposed():
    client, calls = client_for(upstream_status=429)
    result = search(client)
    assert result.status_code == 429 and result.json()['error']['code'] == 'openalex_rate_limited'
    assert len(calls['openalex']) == 1 and not calls['reranker']


def test_search_plan_uses_only_explicit_need_and_is_optional():
    client, calls = client_for()
    body = {'problem': '降低噪声', 'goals': ['保留风量'], 'contexts': [], 'existing_conditions': [], 'constraints': ['不换风机']}
    result = client.post('/api/search-plans', json=body)
    assert result.status_code == 200 and result.json()['query'] == 'fan noise reduction'
    request = json.loads(calls['deepseek'][0].content)
    assert request['response_format'] == {'type': 'json_object'}
    assert json.loads(request['messages'][-1]['content']) == body
    assert len(calls['deepseek']) == 1 and not calls['openalex'] and not calls['reranker']
    assert client.post('/api/search-plans', json=body | {'open_questions': ['未知预算']}).status_code == 422


def test_search_plan_rejects_hallucinated_structure_and_does_not_retry():
    client, calls = client_for(model_response={'query': 'x' * 201, 'explanation_zh': 'x', 'terms': []})
    result = client.post('/api/search-plans', json={'problem': '降噪', 'goals': [], 'contexts': [], 'existing_conditions': [], 'constraints': []})
    assert result.status_code == 502 and len(calls['deepseek']) == 1


def test_untrusted_reranker_address_never_makes_external_request():
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={})
    app = create_app(Settings(reranker_base_url='https://untrusted.example/path'), reranker_transport=httpx.MockTransport(handler))
    response = TestClient(app).get('/api/retrieval-status')
    assert response.json()['status'] == 'unavailable' and calls == []


@pytest.mark.parametrize('mode,expected', [('timeout', 'openalex_timeout'), ('network', 'openalex_network'),
    ('malformed', 'openalex_invalid_response'), ('oversized', 'response_too_large')])
def test_upstream_faults_do_not_leak_or_retry(mode, expected, monkeypatch):
    from app import openalex
    calls = []
    def handler(request):
        calls.append(request)
        if mode == 'timeout': raise httpx.ReadTimeout('secret internal details')
        if mode == 'network': raise httpx.ConnectError('secret internal details')
        return httpx.Response(200, content=b'not json' if mode == 'malformed' else b'x' * 33)
    if mode == 'oversized': monkeypatch.setattr(openalex, 'MAX_RESPONSE_BYTES', 32)
    # Upstream error isolation must not open the live application's budget ledger.
    client = TestClient(create_app(Settings(), openalex_transport=httpx.MockTransport(handler)))
    response = search(client)
    assert response.status_code in (502, 504) and response.json()['error']['code'] == expected
    assert len(calls) == 1 and 'secret' not in response.text


def test_status_only_calls_loopback_and_validates_model_metadata():
    client, calls = client_for()
    assert client.get('/api/retrieval-status').json()['status'] == 'ready'
    assert len(calls['reranker']) == 1 and calls['reranker'][0].url.path == '/healthz'
    assert calls['openalex'] == calls['deepseek'] == []


def test_raw_score_mapping_is_independent_of_candidate_pool_and_ties_keep_original_order():
    client, _ = client_for([work(), work(2)], scoring(['https://openalex.org/W1', 'https://openalex.org/W2'], [1, 1]))
    papers = search(client).json()['papers']
    solo, _ = client_for([work()], scoring(['https://openalex.org/W1'], [1]))
    assert papers[0]['score'] == search(solo).json()['papers'][0]['score']
    assert [p['rerank_rank'] for p in papers] == [1, 2]


def test_local_model_connections_ignore_environment_proxy(monkeypatch):
    from app import retrieval
    original = httpx.AsyncClient
    calls = []
    def local_client(*args, **kwargs):
        calls.append(kwargs.get('trust_env'))
        return original(*args, **kwargs)
    monkeypatch.setattr(retrieval.httpx, 'AsyncClient', local_client)
    client, _ = client_for()
    assert client.get('/api/retrieval-status').json()['status'] == 'ready'
    assert calls == [False]


@pytest.mark.parametrize('choice', [None, 'bad', []])
def test_malformed_generation_choice_returns_safe_502(choice):
    def handler(request):
        return httpx.Response(200, json={'choices': [choice]})
    client = TestClient(create_app(Settings(api_key='test-only-key'), transport=httpx.MockTransport(handler)))
    response = client.post('/api/search-plans', json={'problem': '降噪', 'goals': [], 'contexts': [], 'existing_conditions': [], 'constraints': []})
    assert response.status_code == 502 and response.json()['error']['code'] == 'invalid_response'


@pytest.mark.parametrize('value,expected', [
    ('10.1234/fan#noise', 'https://doi.org/10.1234/fan%23noise'),
    ('https://doi.org/10.1234/fan%23noise', 'https://doi.org/10.1234/fan%23noise'),
    ('https://doi.org/10.1234/fan%3Fnoise', 'https://doi.org/10.1234/fan%3Fnoise'),
    ('https://doi.org/10.1234/fan%25noise', 'https://doi.org/10.1234/fan%25noise'),
])
def test_doi_url_escaping_is_applied_once_and_idempotent(value, expected):
    from app.openalex import normalized_doi
    assert normalized_doi(value) == expected
    assert normalized_doi(normalized_doi(value)) == expected
