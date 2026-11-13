"""Local-only batch recovery: synthetic candidates and a mocked loopback BGE boundary."""
import asyncio
from copy import deepcopy
import importlib
import json
from types import SimpleNamespace

import httpx
from pydantic import ValidationError
import pytest

from app.paper_models import RetrievalError


SETTINGS = SimpleNamespace(reranker_base_url='http://127.0.0.1:8765')
MAX_BODY = 4 * 1024 * 1024


def recovery_module():
    try:
        return importlib.import_module('app.paper_rerank')
    except ModuleNotFoundError:
        pytest.fail('Local paper rerank recovery has not been implemented')


@pytest.fixture
def recovery():
    return recovery_module()


def paper(rank=1, **changes):
    return dict(id=f'https://openalex.org/W{rank}', title=f'Synthetic cooling paper {rank}',
                abstract='A synthetic abstract for offline software checks.', original_rank=rank) | changes


def request_body(**changes):
    return dict(ranking_query='motor cooling', papers=[paper()]) | changes


def scores(ids, raw=None):
    raw = raw if raw is not None else [2.0] * len(ids)
    return dict(model='BAAI/bge-reranker-v2-m3',
        revision='953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e', device='cuda:0', dtype='torch.float16',
        max_length=512, query_max_tokens=192, batch_size=3, duration_ms=12.5,
        scores=[dict(id=identifier, raw_score=value, tokens_before=3, tokens_after=3,
                     truncated=False, passage_used='Synthetic original passage.', input_ids=[0, 10, 2])
                for identifier, value in zip(ids, raw)])


def invoke(recovery, payload, response=None, status=200):
    body = recovery.PaperRerankInput.model_validate(payload)
    before = deepcopy(body.model_dump())
    calls = []

    def loopback(request):
        calls.append(request)
        assert str(request.url) == 'http://127.0.0.1:8765/rerank'
        assert request.method == 'POST'
        value = response if response is not None else scores([p['id'] for p in payload['papers']])
        return httpx.Response(status, content=json.dumps(value), headers={'Content-Type': 'application/json'})

    try:
        result = asyncio.run(recovery.rerank_paper_batch(body, SETTINGS, httpx.MockTransport(loopback)))
    finally:
        assert body.model_dump() == before
    return result, calls


def test_one_local_call_returns_validated_scores_without_rewriting_candidate_text_or_claiming_new_source():
    recovery = recovery_module()
    payload = request_body(papers=[paper(2, title='  Original title  ', abstract=' Original abstract\n'), paper(1)])
    # Response order differs from input; results still bind to the requested IDs.
    result, calls = invoke(recovery, payload, scores([paper(1)['id'], paper(2)['id']], [-2.0, 2.0]))
    assert len(calls) == 1
    assert json.loads(calls[0].content) == payload
    assert set(result) == {'schema_version', 'status', 'scores', 'metadata', 'source_basis'}
    assert result['schema_version'] == 'paper-rerank-batch/1.0'
    assert result['status'] == 'succeeded'
    assert result['source_basis'] == 'reused_client_candidates'
    assert [row['id'] for row in result['scores']] == [paper(2)['id'], paper(1)['id']]
    assert [row['raw_score'] for row in result['scores']] == [2.0, -2.0]
    assert [row['score'] for row in result['scores']] == [0.7615941559557649, -0.7615941559557649]
    assert [row['display_group'] for row in result['scores']] == ['recommended', 'below_threshold']
    assert [row['rerank_rank'] for row in result['scores']] == [1, 2]
    assert all(row['unscored_reason'] is None for row in result['scores'])
    assert set(result['scores'][0]) == {'id', 'raw_score', 'score', 'display_group', 'rerank_rank',
        'unscored_reason', 'tokens_before', 'tokens_after', 'truncated', 'passage_used', 'input_ids'}
    assert result['metadata']['model'] == 'BAAI/bge-reranker-v2-m3'
    assert result['metadata']['duration_ms'] == 12.5


def test_thirty_candidates_are_scored_in_one_local_request_and_ties_follow_original_rank(recovery):
    payload = request_body(papers=[paper(i) for i in range(30, 0, -1)])
    result, calls = invoke(recovery, payload)
    assert len(calls) == 1 and len(result['scores']) == 30
    assert [row['rerank_rank'] for row in result['scores']] == list(range(30, 0, -1))


@pytest.mark.parametrize('change', [
    dict(ranking_query=' '), dict(ranking_query='x' * 601), dict(papers=[]),
    dict(papers=[paper(i) for i in range(1, 32)]), dict(papers=[paper(), paper()]),
    dict(papers=[paper(id=' ')]), dict(papers=[paper(title=' ')]),
    dict(papers=[paper(title='x' * 2001)]), dict(papers=[paper(abstract='')]),
    dict(papers=[paper(abstract='x' * 30001)]), dict(papers=[paper(original_rank=0)]),
    dict(papers=[paper(original_rank=True)]), dict(papers=[paper(raw_score=99.0)]),
    dict(papers=[paper(score=1.0)]), dict(provider='untrusted'),
])
def test_invalid_inputs_and_attempted_old_score_injection_are_rejected_before_scoring(recovery, change):
    with pytest.raises(ValidationError):
        recovery.PaperRerankInput.model_validate(request_body(**change))


def test_existing_text_limits_are_inclusive_and_original_input_is_preserved(recovery):
    payload = request_body(ranking_query='x' * 600,
                           papers=[paper(title='t' * 2000, abstract='a' * 30000)])
    result, calls = invoke(recovery, payload)
    assert result['status'] == 'succeeded' and json.loads(calls[0].content) == payload


@pytest.mark.parametrize('code,expected_status', [
    ('not_ready', 503), ('busy', 503), ('queue_timeout', 503),
    ('query_too_long', 422), ('timeout', 504), ('inference_failed', 502),
])
def test_local_failure_keeps_safe_code_and_never_returns_old_or_partial_scores(recovery, code, expected_status):
    body = recovery.PaperRerankInput.model_validate(request_body())
    before, calls = deepcopy(body.model_dump()), []

    def loopback(request):
        calls.append(request)
        return httpx.Response(503, json={'error': {'code': code, 'message': 'PRIVATE_RAW_PROVIDER_BODY'}})

    with pytest.raises(RetrievalError) as error:
        asyncio.run(recovery.rerank_paper_batch(body, SETTINGS, httpx.MockTransport(loopback)))
    assert error.value.code == code and error.value.status_code == expected_status
    assert 'PRIVATE_RAW_PROVIDER_BODY' not in error.value.message
    assert not hasattr(error.value, 'scores') and body.model_dump() == before
    assert len(calls) == 1


@pytest.mark.parametrize('mutate', [
    lambda result: result['scores'].pop(),
    lambda result: result['scores'][1].update(id=result['scores'][0]['id']),
    lambda result: result['scores'][1].update(id='UNKNOWN'),
    lambda result: result['scores'][1].update(raw_score=float('nan')),
    lambda result: result['scores'][1].update(tokens_after=2),
    lambda result: result.update(revision='wrong-revision'),
    lambda result: result.update(device='cpu'),
    lambda result: result.update(duration_ms=-1),
])
def test_incomplete_ids_or_metadata_reject_the_entire_batch_including_its_valid_prefix(recovery, mutate):
    payload = request_body(papers=[paper(1), paper(2)])
    response = scores([paper(1)['id'], paper(2)['id']])
    mutate(response)
    with pytest.raises(RetrievalError) as error:
        invoke(recovery, payload, response)
    assert error.value.code == 'invalid_response'


def test_non_loopback_configuration_cannot_call_any_transport(recovery):
    calls = []
    def forbidden(request):
        calls.append(request)
        raise AssertionError('No upstream or generative provider may be used')
    with pytest.raises(RetrievalError) as error:
        asyncio.run(recovery.rerank_paper_batch(
            recovery.PaperRerankInput.model_validate(request_body()),
            SimpleNamespace(reranker_base_url='https://untrusted.invalid'), httpx.MockTransport(forbidden)))
    assert error.value.code == 'not_ready' and calls == []


async def middleware_call(recovery, chunks, *, path='/api/papers/rerank', method='POST', headers=()):
    downstream, messages = [], []
    incoming = list(chunks)

    async def receive():
        assert incoming, 'Middleware read beyond the complete request'
        return incoming.pop(0)

    async def send(message):
        messages.append(message)

    async def app(scope, read, write):
        event = await read()
        downstream.append(event)
        await write({'type': 'http.response.start', 'status': 204, 'headers': []})
        await write({'type': 'http.response.body', 'body': b''})

    await recovery.PaperRerankBodyLimitMiddleware(app)(
        {'type': 'http', 'path': path, 'method': method, 'headers': list(headers)}, receive, send)
    return downstream, messages, incoming


def test_chunked_oversize_is_refused_before_json_parse_or_downstream(recovery):
    events = [dict(type='http.request', body=b'PRIVATE_MARKER' + b'x' * (MAX_BODY - 14), more_body=True),
              dict(type='http.request', body=b'xx', more_body=False)]
    downstream, messages, _ = asyncio.run(middleware_call(recovery, events))
    assert downstream == [] and messages[0]['status'] == 413
    body = b''.join(message.get('body', b'') for message in messages)
    assert b'PRIVATE_MARKER' not in body
    assert json.loads(body)['error']['code'] == 'paper_rerank_input_limit'


def test_declared_oversize_is_rejected_without_reading_the_body(recovery):
    downstream, messages, _ = asyncio.run(middleware_call(
        recovery, [], headers=[(b'content-length', str(MAX_BODY + 1).encode())]))
    assert downstream == [] and messages[0]['status'] == 413


@pytest.mark.parametrize('length', [b'-1', b'not-a-length'])
def test_invalid_declared_length_is_rejected_safely_before_reading(recovery, length):
    downstream, messages, _ = asyncio.run(middleware_call(
        recovery, [], headers=[(b'content-length', length)]))
    assert downstream == [] and messages[0]['status'] == 422
    body = b''.join(message.get('body', b'') for message in messages)
    assert json.loads(body)['error']['code'] == 'invalid_input'


def test_limit_is_inclusive_and_bounded_chunks_are_replayed_exactly(recovery):
    chunks = [dict(type='http.request', body=b'a' * (MAX_BODY - 1), more_body=True),
              dict(type='http.request', body=b'z', more_body=False)]
    downstream, messages, remaining = asyncio.run(middleware_call(recovery, chunks))
    assert messages[0]['status'] == 204 and remaining == []
    assert downstream == [dict(type='http.request', body=b'a' * (MAX_BODY - 1) + b'z', more_body=False)]


@pytest.mark.parametrize(('path', 'method'), [('/api/patents/routes', 'POST'), ('/api/papers/rerank', 'GET')])
def test_body_limit_does_not_intercept_other_routes_or_methods(recovery, path, method):
    event = dict(type='http.request', body=b'x' * (MAX_BODY + 1), more_body=False)
    downstream, messages, _ = asyncio.run(middleware_call(recovery, [event], path=path, method=method))
    assert downstream == [event] and messages[0]['status'] == 204


def test_disconnect_never_starts_scoring(recovery):
    downstream, messages, _ = asyncio.run(middleware_call(recovery, [dict(type='http.disconnect')]))
    assert downstream == messages == []
