"""Safe OpenAlex 429 classification and app-local cooldown; all HTTP is mocked."""
import asyncio
from datetime import datetime, timezone
from email.utils import format_datetime
import importlib
import json

import httpx
import pytest

from app.openalex import fetch_work_page
from app.paper_models import RetrievalError

NOW = datetime(2026, 10, 25, tzinfo=timezone.utc).timestamp()
BUDGET_HEADERS = {'X-RateLimit-Limit': '1000', 'X-RateLimit-Remaining': '0',
                  'X-RateLimit-Remaining-USD': '0', 'X-RateLimit-Cost-Required-USD': '0.001',
                  'X-RateLimit-Credits-Required': '10', 'X-RateLimit-Reset': '3600'}
BUDGET_BODY = {'error': 'Rate limit exceeded', 'message': 'Insufficient budget.',
               'dailyRemainingUsd': 0, 'prepaidRemainingUsd': 0, 'onetimeCreditsRemaining': 0,
               'costUsd': 0.001, 'creditsRequired': 10, 'creditsRemaining': 0}
EMPTY = {'meta': {'count': 0}, 'results': []}
PRIVATE = 'test-only-private-body-and-key'


class Clock:
    def __init__(self):
        self.now = NOW

    def __call__(self):
        return self.now


def access(**kwargs):
    try:
        module = importlib.import_module('app.openalex_access')
    except ModuleNotFoundError:
        pytest.fail('OpenAlexAccess has not been implemented')
    return module.OpenAlexAccess(**kwargs)


def adapter_error(headers=None, body=None):
    calls = []
    def upstream(request):
        calls.append(request)
        return httpx.Response(429, headers=headers, json=body or {'error': PRIVATE})
    async def check():
        with pytest.raises(RetrievalError) as caught:
            await fetch_work_page('public topic', transport=httpx.MockTransport(upstream),
                                  api_key=PRIVATE, clock=lambda: NOW)
        return caught.value
    error = asyncio.run(check())
    assert len(calls) == 1
    assert PRIVATE not in str(error) + json.dumps(error.diagnostics)
    assert PRIVATE not in str(calls[0].url)
    return error


def test_complete_explicit_budget_headers_classify_budget_and_expose_only_finite_recovery_fields():
    error = adapter_error(BUDGET_HEADERS)
    assert error.code == 'openalex_budget_exhausted' and error.status_code == 429
    assert error.diagnostics == {'rate_limit_kind': 'budget', 'retry_after_seconds': 3600,
                                 'resets_at': '2026-10-25T01:00:00Z'}
    assert '额度' in error.message


@pytest.mark.parametrize('changes', [
    {'X-RateLimit-Remaining-USD': None}, {'X-RateLimit-Remaining': None},
    {'X-RateLimit-Cost-Required-USD': None}, {'X-RateLimit-Reset': None},
    {'X-RateLimit-Limit': '0'}, {'X-RateLimit-Limit': 'NaN'},
    {'X-RateLimit-Remaining': '1'}, {'X-RateLimit-Remaining': '-1'},
    {'X-RateLimit-Remaining': '0.0'}, {'X-RateLimit-Remaining-USD': '0.001'},
    {'X-RateLimit-Cost-Required-USD': '0'}, {'X-RateLimit-Cost-Required-USD': 'NaN'},
    {'X-RateLimit-Reset': '0'}, {'X-RateLimit-Reset': '86401'},
    {'X-RateLimit-Reset': '1792886400'}, {'X-RateLimit-Reset': PRIVATE},
])
def test_missing_or_malformed_budget_proof_never_claims_daily_exhaustion(changes):
    headers = {**BUDGET_HEADERS, **changes}
    headers = {key: value for key, value in headers.items() if value is not None}
    error = adapter_error(headers, {'error': 'not_enough_credits', 'message': 'daily budget exhausted ' + PRIVATE})
    assert error.code == 'openalex_rate_limited'
    assert error.diagnostics == {'rate_limit_kind': 'rate_or_unknown', 'retry_after_seconds': None,
                                 'resets_at': None}


def test_explicit_numeric_budget_body_requires_corroborating_headers_and_can_supply_the_missing_cost():
    headers = {key: value for key, value in BUDGET_HEADERS.items()
               if key not in ['X-RateLimit-Cost-Required-USD', 'X-RateLimit-Credits-Required']}
    error = adapter_error(headers, BUDGET_BODY)
    assert error.code == 'openalex_budget_exhausted'
    assert error.diagnostics['retry_after_seconds'] == 3600
    assert adapter_error({}, BUDGET_BODY).code == 'openalex_rate_limited'


@pytest.mark.parametrize('changes', [{'dailyRemainingUsd': 1}, {'prepaidRemainingUsd': 1},
    {'onetimeCreditsRemaining': 1}, {'creditsRemaining': 1}, {'creditsRequired': 0},
    {'costUsd': 0.002}, {'creditsRequired': 11}, {'dailyRemainingUsd': True}])
def test_inconsistent_or_invalid_budget_numbers_do_not_confirm_exhaustion(changes):
    assert adapter_error(BUDGET_HEADERS, {**BUDGET_BODY, **changes}).code == 'openalex_rate_limited'


def test_budget_proof_does_not_require_the_credits_used_header_to_exist_or_equal_zero():
    assert adapter_error({**BUDGET_HEADERS, 'X-RateLimit-Credits-Used': '10'}).code == 'openalex_budget_exhausted'


def test_recorded_d065_numeric_header_shape_is_recognized_without_an_added_credits_used_header():
    # Numeric shape copied from the saved single-request diagnostic, not a live call.
    headers = {**BUDGET_HEADERS, 'X-RateLimit-Reset': '40920', 'Retry-After': '40920'}
    error = adapter_error(headers, {'error': 'Rate limit exceeded',
                                   'message': 'Insufficient budget.', **BUDGET_BODY})
    assert error.code == 'openalex_budget_exhausted'
    assert error.diagnostics['retry_after_seconds'] == 40920
    assert error.diagnostics['resets_at'] == '2026-10-25T11:22:00Z'


@pytest.mark.parametrize('retry,seconds', [('12', 12), ('0', 0),
    (format_datetime(datetime.fromtimestamp(NOW + 90, timezone.utc), usegmt=True), 90)])
def test_rate_cooldown_uses_valid_bounded_retry_after(retry, seconds):
    error = adapter_error({'Retry-After': retry, 'X-RateLimit-Remaining': '500', 'X-RateLimit-Reset': '3600'})
    assert error.code == 'openalex_rate_limited'
    assert error.diagnostics['retry_after_seconds'] == seconds
    expected = datetime.fromtimestamp(NOW + seconds, timezone.utc).isoformat().replace('+00:00', 'Z')
    assert error.diagnostics['resets_at'] == expected


@pytest.mark.parametrize('retry', ['-1', '1.5', 'NaN', '86401', PRIVATE,
    format_datetime(datetime.fromtimestamp(NOW - 10, timezone.utc), usegmt=True),
    format_datetime(datetime.fromtimestamp(NOW + 86401, timezone.utc), usegmt=True)])
def test_invalid_retry_after_does_not_invent_a_recovery_time(retry):
    error = adapter_error({'Retry-After': retry})
    assert error.code == 'openalex_rate_limited'
    assert error.diagnostics['retry_after_seconds'] is None and error.diagnostics['resets_at'] is None


def test_oversized_429_body_is_bounded_discarded_and_not_reclassified_as_a_payload_failure():
    class Stream(httpx.AsyncByteStream):
        def __init__(self):
            self.chunks = 0
        async def __aiter__(self):
            for _ in range(100):
                self.chunks += 1
                yield (PRIVATE.encode() * 300)[:4096]
    stream = Stream()
    def upstream(request):
        return httpx.Response(429, stream=stream)
    async def check():
        with pytest.raises(RetrievalError) as caught:
            await fetch_work_page('public topic', transport=httpx.MockTransport(upstream), clock=lambda: NOW)
        assert caught.value.code == 'openalex_rate_limited'
        assert PRIVATE not in str(caught.value) + json.dumps(caught.value.diagnostics)
    asyncio.run(check())
    assert stream.chunks <= 3


@pytest.mark.parametrize('content', [b'[' * 3000 + b']' * 3000, b'\xff\xfe'], ids=['deep_json', 'invalid_utf'])
def test_nested_or_invalid_unicode_error_body_cannot_escape_safe_429_classification(content):
    def upstream(request):
        return httpx.Response(429, content=content)
    async def check():
        with pytest.raises(RetrievalError) as caught:
            await fetch_work_page('public topic', transport=httpx.MockTransport(upstream), clock=lambda: NOW)
        assert caught.value.code == 'openalex_rate_limited'
        assert caught.value.diagnostics['resets_at'] is None
    asyncio.run(check())


def test_snapshot_is_local_unknown_before_requests_and_configuration_never_reveals_the_key():
    calls = []
    source = access(transport=httpx.MockTransport(lambda r: calls.append(r)), api_key=PRIVATE, clock=Clock())
    first = source.snapshot()
    assert first == {'api_key_configured': True, 'state': 'unknown',
        'message': first['message'], 'retry_after_seconds': None, 'resets_at': None, 'last_checked_at': None}
    assert '尚未' in first['message'] and calls == []
    assert PRIVATE not in json.dumps(first)
    assert access(api_key=' ').snapshot()['api_key_configured'] is False


def test_known_budget_cooldown_is_shared_and_expiry_becomes_unknown_until_an_explicit_request():
    async def check():
        clock, calls = Clock(), []
        def upstream(request):
            calls.append(request)
            return httpx.Response(429, headers=BUDGET_HEADERS) if len(calls) == 1 else httpx.Response(200, json=EMPTY)
        source = access(transport=httpx.MockTransport(upstream), clock=clock)
        with pytest.raises(RetrievalError) as first:
            await source.fetch_page('topic one')
        assert first.value.code == 'openalex_budget_exhausted'
        initial = source.snapshot()
        clock.now += 60
        with pytest.raises(RetrievalError) as second:
            await source.fetch_page('topic two', page=3)
        assert second.value.code == 'openalex_budget_exhausted'
        assert second.value.diagnostics['retry_after_seconds'] == 3540
        assert len(calls) == 1
        assert source.snapshot()['last_checked_at'] == initial['last_checked_at']
        clock.now += 3540
        expired = source.snapshot()
        assert expired['state'] == 'unknown' and expired['resets_at'] is None
        assert expired['retry_after_seconds'] is None and len(calls) == 1
        payload, size = await source.fetch_page('topic three')
        assert payload == EMPTY and size > 0 and len(calls) == 2
        assert source.snapshot()['state'] == 'ready'
    asyncio.run(check())


def test_concurrent_waiter_rechecks_cooldown_after_the_first_request_is_rate_limited():
    async def check():
        entered, release = asyncio.Event(), asyncio.Event()
        calls = []
        async def upstream(request):
            calls.append(request)
            entered.set()
            await release.wait()
            return httpx.Response(429, headers={'Retry-After': '30'})
        source = access(transport=httpx.MockTransport(upstream), clock=Clock())
        first = asyncio.create_task(source.fetch_page('topic one'))
        await entered.wait()
        second = asyncio.create_task(source.fetch_page('topic two'))
        await asyncio.sleep(0)
        release.set()
        results = await asyncio.gather(first, second, return_exceptions=True)
        assert all(isinstance(e, RetrievalError) and e.code == 'openalex_rate_limited' for e in results)
        assert len(calls) == 1 and source.snapshot()['retry_after_seconds'] == 30
    asyncio.run(check())


def test_unknown_429_has_no_fabricated_reset_or_automatic_retry():
    async def check():
        calls = []
        def upstream(request):
            calls.append(request)
            return httpx.Response(429, text=PRIVATE)
        source = access(transport=httpx.MockTransport(upstream), clock=Clock())
        with pytest.raises(RetrievalError):
            await source.fetch_page('topic')
        state = source.snapshot()
        assert state['state'] == 'rate_limited'
        assert state['retry_after_seconds'] is None and state['resets_at'] is None
        assert len(calls) == 1
    asyncio.run(check())


def test_cooldown_state_is_app_local_even_with_the_same_key():
    async def check():
        calls = []
        def upstream(request):
            calls.append(request)
            return httpx.Response(429, headers=BUDGET_HEADERS) if len(calls) == 1 else httpx.Response(200, json=EMPTY)
        transport = httpx.MockTransport(upstream)
        first, second = access(transport=transport, api_key=PRIVATE), access(transport=transport, api_key=PRIVATE)
        with pytest.raises(RetrievalError):
            await first.fetch_page('topic')
        assert second.snapshot()['state'] == 'unknown'
        payload, size = await second.fetch_page('topic')
        assert payload == EMPTY and size > 0 and len(calls) == 2
        assert first.snapshot()['state'] == 'budget_exhausted'
    asyncio.run(check())


def test_nonrate_failure_is_sanitized_and_does_not_create_a_cooldown():
    async def check():
        calls = []
        def upstream(request):
            calls.append(request)
            return httpx.Response(403, text=PRIVATE) if len(calls) == 1 else httpx.Response(200, json=EMPTY)
        source = access(transport=httpx.MockTransport(upstream), api_key=PRIVATE, clock=Clock())
        with pytest.raises(RetrievalError) as caught:
            await source.fetch_page('topic')
        assert caught.value.code == 'openalex_authentication'
        state = source.snapshot()
        assert state['state'] == 'unavailable' and state['retry_after_seconds'] is None
        assert PRIVATE not in json.dumps(state)
        await source.fetch_page('topic')
        assert len(calls) == 2 and source.snapshot()['state'] == 'ready'
    asyncio.run(check())


def test_fetch_page_preserves_api_transport_parameters_payload_bytes_and_maximum_response_bound():
    async def check():
        calls = []
        def upstream(request):
            calls.append(request)
            return httpx.Response(200, json=EMPTY)
        source = access(transport=httpx.MockTransport(upstream), api_key=PRIVATE, clock=Clock())
        payload, size = await source.fetch_page('public topic', page=2, byte_limit=500)
        assert payload == EMPTY and size == len(httpx.Response(200, json=EMPTY).content)
        assert calls[0].url.params['page'] == '2' and calls[0].url.params['search'] == 'public topic'
        assert calls[0].headers['authorization'] == 'Bearer ' + PRIVATE
        assert PRIVATE not in str(calls[0].url) + json.dumps(payload) + json.dumps(source.snapshot())
        with pytest.raises(RetrievalError) as caught:
            await source.fetch_page('public topic', byte_limit=1)
        assert caught.value.code == 'response_too_large'
    asyncio.run(check())
