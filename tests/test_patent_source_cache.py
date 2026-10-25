"""Official-source reuse tests: synthetic snapshots or mocked official HTML only."""
import asyncio
import importlib
import json
from pathlib import Path

import httpx
import pytest

from app.cnipa import ENTRY, PROVIDER
from app.paper_models import RetrievalError
from app.patent_evidence import patent_source_hash
from app.patent_models import PatentFulltextInput


def service(**kwargs):
    try:
        module = importlib.import_module('app.patent_source_cache')
    except ModuleNotFoundError:
        pytest.fail('OfficialPatentSnapshots has not been implemented')
    return module.OfficialPatentSnapshots(**kwargs)


def body(number=1, **changes):
    data = dict(query='电机散热', field='title', page=1, position=0,
                publication_number=f'CN{119000000 + number}A')
    data.update(changes)
    return PatentFulltextInput.model_validate(data)


def source(location=None, text='1.一种公开合成散热结构。', *, unavailable=False):
    location = location or body()
    return dict(provider=PROVIDER, source_url=ENTRY, retrieved_at='2026-10-25T01:02:03+00:00',
        **location.model_dump(), title='合成散热结构', status='unavailable' if unavailable else 'available',
        claims=[] if unavailable else [dict(id='cl0001', number='0001', text=text)],
        description=[] if unavailable else [dict(id='p0001', number=None, text='说明书合成内容。')],
        missing_sections=['claims', 'description'] if unavailable else [], warnings=['合成测试，不是工程结论。'])


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class Fetcher:
    def __init__(self):
        self.calls = []
        self.text = '1.一种公开合成散热结构。'
        self.error = None
        self.unavailable = False

    async def __call__(self, location, transport=None):
        self.calls.append(location.model_dump())
        if self.error:
            raise self.error
        return source(location, self.text, unavailable=self.unavailable)


def test_official_snapshot_is_reused_by_hash_and_every_return_is_an_independent_copy():
    async def check():
        fetch = Fetcher()
        snapshots = service(fetcher=fetch)
        first = await snapshots.refresh(body())
        digest = patent_source_hash(first)
        first['claims'][0]['text'] = '不能污染服务器快照'
        second = await snapshots.resolve(body(), expected_hash=digest)
        second['warnings'].append('客户端修改')
        third = await snapshots.resolve(body(), expected_hash=digest)
        assert third == source()
        assert len(fetch.calls) == 1
        assert snapshots.diagnostics()['counts']['cache_hits'] == 2
        assert third['retrieved_at'] == '2026-10-25T01:02:03+00:00'
        await snapshots.aclose()
    asyncio.run(check())


def test_explicit_refresh_always_reads_official_source_and_replaces_the_prior_version():
    async def check():
        fetch = Fetcher()
        snapshots = service(fetcher=fetch)
        first = await snapshots.refresh(body())
        fetch.text = '2.官方新返回的另一结构。'
        second = await snapshots.refresh(body())
        assert patent_source_hash(first) != patent_source_hash(second)
        assert await snapshots.resolve(body(), expected_hash=patent_source_hash(second)) == second
        assert len(fetch.calls) == 2
        # An old expected hash cannot select an obsolete version. The consumer
        # receives the current official source and keeps its stage-specific rejection.
        assert await snapshots.resolve(body(), expected_hash=patent_source_hash(first)) == second
        assert len(fetch.calls) == 3
        await snapshots.aclose()
    asyncio.run(check())


def test_refresh_failure_invalidates_prior_snapshot_and_never_falls_back():
    async def check():
        fetch = Fetcher()
        snapshots = service(fetcher=fetch)
        first = await snapshots.refresh(body())
        fetch.error = RetrievalError('cnipa_timeout', '本次官方读取超时', 504)
        for action in (lambda: snapshots.refresh(body()),
                       lambda: snapshots.resolve(body(), expected_hash=patent_source_hash(first))):
            with pytest.raises(RetrievalError) as caught:
                await action()
            assert caught.value.code == 'cnipa_timeout'
        assert len(fetch.calls) == 3
        assert snapshots.diagnostics()['cache']['entries'] == 0
        await snapshots.aclose()
    asyncio.run(check())


def test_ttl_uses_monotonic_creation_time_and_hits_do_not_extend_it():
    async def check():
        fetch, clock = Fetcher(), Clock()
        snapshots = service(fetcher=fetch, clock=clock)
        initial = await snapshots.refresh(body())
        clock.now += 1799
        await snapshots.resolve(body(), expected_hash=patent_source_hash(initial))
        assert len(fetch.calls) == 1
        clock.now += 1
        fetch.error = RetrievalError('cnipa_timeout', '官方读取超时', 504)
        with pytest.raises(RetrievalError):
            await snapshots.resolve(body(), expected_hash=patent_source_hash(initial))
        assert len(fetch.calls) == 2
        assert snapshots.diagnostics()['cache']['entries'] == 0
        assert snapshots.diagnostics()['counts']['cache_expirations'] == 1
        await snapshots.aclose()
    asyncio.run(check())


@pytest.mark.parametrize('changes', [dict(query='风冷'), dict(field='abstract'), dict(page=2),
                                    dict(position=1), dict(publication_number='CN119000002A')])
def test_route_and_publication_identity_must_match_not_only_the_source_hash(changes):
    async def check():
        fetch = Fetcher()
        snapshots = service(fetcher=fetch)
        first = await snapshots.refresh(body())
        changed = body(**changes)
        await snapshots.resolve(changed, expected_hash=patent_source_hash(first))
        assert len(fetch.calls) == 2
        assert fetch.calls[-1] == changed.model_dump()
        await snapshots.aclose()
    asyncio.run(check())


def test_unavailable_official_result_is_returned_without_being_cached():
    async def check():
        fetch = Fetcher()
        fetch.unavailable = True
        snapshots = service(fetcher=fetch)
        first = await snapshots.refresh(body())
        assert first['status'] == 'unavailable'
        await snapshots.resolve(body(), expected_hash=patent_source_hash(first))
        assert len(fetch.calls) == 2
        assert snapshots.diagnostics()['cache']['entries'] == 0
        await snapshots.aclose()
    asyncio.run(check())


def test_oversized_official_result_is_not_truncated_or_cached():
    async def check():
        fetch = Fetcher()
        fetch.text = '研' * 180000
        snapshots = service(fetcher=fetch)
        first = await snapshots.refresh(body())
        assert len(first['claims'][0]['text']) == 180000
        await snapshots.resolve(body(), expected_hash=patent_source_hash(first))
        assert len(fetch.calls) == 2
        assert snapshots.diagnostics()['cache']['bytes'] == 0
        assert snapshots.diagnostics()['counts']['cache_skipped_oversized'] == 2
        await snapshots.aclose()
    asyncio.run(check())


def test_lru_count_limit_and_hits_preserve_the_most_recently_used_entry():
    async def check():
        fetch = Fetcher()
        snapshots = service(fetcher=fetch)
        for n in range(1, 33):
            await snapshots.refresh(body(n))
        await snapshots.resolve(body(1), expected_hash=patent_source_hash(source(body(1))))
        await snapshots.refresh(body(33))
        assert snapshots.diagnostics()['cache']['entries'] == 32
        await snapshots.resolve(body(1), expected_hash=patent_source_hash(source(body(1))))
        assert len(fetch.calls) == 33
        await snapshots.resolve(body(2), expected_hash=patent_source_hash(source(body(2))))
        assert len(fetch.calls) == 34
        await snapshots.aclose()
    asyncio.run(check())


def test_total_byte_limit_evicts_without_exceeding_eight_mib():
    async def check():
        fetch = Fetcher()
        fetch.text = '研' * 160000
        snapshots = service(fetcher=fetch)
        for n in range(1, 20):
            await snapshots.refresh(body(n))
            assert snapshots.diagnostics()['cache']['bytes'] <= 8 * 1024 * 1024
        assert snapshots.diagnostics()['cache']['entries'] < 19
        assert snapshots.diagnostics()['counts']['cache_evictions'] > 0
        await snapshots.aclose()
    asyncio.run(check())


def test_same_route_refresh_and_resolve_share_one_official_read_with_separate_return_objects():
    async def check():
        entered, release = asyncio.Event(), asyncio.Event()
        calls = []
        async def fetch(location, transport=None):
            calls.append(location)
            entered.set()
            await release.wait()
            return source(location)
        snapshots = service(fetcher=fetch)
        first = asyncio.create_task(snapshots.refresh(body()))
        await entered.wait()
        second = asyncio.create_task(snapshots.resolve(body(), expected_hash=patent_source_hash(source())))
        await asyncio.sleep(0)
        release.set()
        a, b = await asyncio.gather(first, second)
        assert a == b and a is not b and a['claims'] is not b['claims']
        assert len(calls) == 1
        assert snapshots.diagnostics()['counts']['singleflight_joins'] == 1
        await snapshots.aclose()
    asyncio.run(check())


def test_refresh_does_not_join_a_completed_read_whose_cleanup_callback_is_still_queued():
    async def check():
        fetch = Fetcher()
        snapshots = service(fetcher=fetch)
        first = asyncio.create_task(snapshots.refresh(body()))
        # The official-read task is queued before the second refresh, but its
        # done callback is queued after it. Only an actually running read may join.
        await asyncio.sleep(0)
        second = asyncio.create_task(snapshots.refresh(body()))
        await asyncio.gather(first, second)
        assert len(fetch.calls) == 2
        await snapshots.aclose()
    asyncio.run(check())


def test_source_reader_gets_only_route_fields_and_bad_hash_never_reaches_it():
    async def check():
        from app.patent_evidence_models import PatentEvidenceInput
        fetch = Fetcher()
        snapshots = service(fetcher=fetch)
        extended = PatentEvidenceInput(**body().model_dump(), ranking_query='不会发给专利源站的企业需求',
                                      need_snapshot='企业内容', expected_source_hash='0' * 64)
        await snapshots.refresh(extended)
        assert fetch.calls == [body().model_dump()]
        with pytest.raises(RetrievalError):
            await snapshots.resolve(extended, expected_hash='invalid')
        assert len(fetch.calls) == 1
        await snapshots.aclose()
    asyncio.run(check())


def test_cancelling_one_waiter_does_not_cancel_the_other_or_corrupt_the_cache():
    async def check():
        entered, release = asyncio.Event(), asyncio.Event()
        calls = []
        async def fetch(location, transport=None):
            calls.append(location)
            entered.set()
            await release.wait()
            return source(location)
        snapshots = service(fetcher=fetch)
        first = asyncio.create_task(snapshots.refresh(body()))
        await entered.wait()
        second = asyncio.create_task(snapshots.refresh(body()))
        await asyncio.sleep(0)
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        release.set()
        result = await second
        assert result == source()
        await snapshots.resolve(body(), expected_hash=patent_source_hash(result))
        assert len(calls) == 1
        await snapshots.aclose()
    asyncio.run(check())


def test_concurrency_two_inflight_eight_and_ninth_route_is_rejected_without_starting_fetch():
    async def check():
        release, two_entered = asyncio.Event(), asyncio.Event()
        active = peak = calls = 0
        async def fetch(location, transport=None):
            nonlocal active, peak, calls
            active += 1
            calls += 1
            peak = max(peak, active)
            if active == 2:
                two_entered.set()
            try:
                await release.wait()
                return source(location)
            finally:
                active -= 1
        snapshots = service(fetcher=fetch)
        tasks = [asyncio.create_task(snapshots.refresh(body(n))) for n in range(1, 9)]
        await two_entered.wait()
        assert snapshots.diagnostics()['inflight'] == 8 and calls == 2
        with pytest.raises(RetrievalError) as caught:
            await snapshots.refresh(body(9))
        assert caught.value.status_code == 503
        assert calls == 2
        release.set()
        assert len(await asyncio.gather(*tasks)) == 8
        assert peak == 2
        await snapshots.aclose()
    asyncio.run(check())


def test_close_cancels_running_and_queued_reads_clears_bytes_and_prevents_new_work():
    async def check():
        entered, release = asyncio.Event(), asyncio.Event()
        async def fetch(location, transport=None):
            if location.publication_number == body(1).publication_number:
                return source(location)
            entered.set()
            await release.wait()
            return source(location)
        snapshots = service(fetcher=fetch)
        await snapshots.refresh(body())
        tasks = [asyncio.create_task(snapshots.refresh(body(n))) for n in range(2, 7)]
        await entered.wait()
        await snapshots.aclose()
        results = await asyncio.gather(*tasks, return_exceptions=True)
        assert all(isinstance(r, asyncio.CancelledError) for r in results)
        diagnostics = snapshots.diagnostics()
        assert diagnostics['closed'] and diagnostics['inflight'] == 0 and diagnostics['active'] == 0
        assert diagnostics['cache']['entries'] == 0 and diagnostics['cache']['bytes'] == 0
        with pytest.raises(RetrievalError) as caught:
            await snapshots.refresh(body())
        assert caught.value.status_code == 503
        await snapshots.aclose()
    asyncio.run(check())


@pytest.mark.parametrize('change', [dict(publication_number='CN119000009A'), dict(query='另一路'),
    dict(provider='非官方'), dict(source_url='https://untrusted.invalid'), dict(missing_sections=['claims'])])
def test_inconsistent_official_adapter_result_is_never_cached(change):
    async def check():
        async def fetch(location, transport=None):
            return {**source(location), **change}
        snapshots = service(fetcher=fetch)
        with pytest.raises(RetrievalError):
            await snapshots.refresh(body())
        assert snapshots.diagnostics()['cache']['entries'] == 0
        await snapshots.aclose()
    asyncio.run(check())


def test_diagnostics_are_bounded_copied_and_never_include_source_query_headers_or_error_messages():
    async def check():
        fetch = Fetcher()
        snapshots = service(fetcher=fetch)
        first = await snapshots.refresh(body(query='不得记录的检索词'))
        for _ in range(80):
            await snapshots.resolve(body(query='不得记录的检索词'), expected_hash=patent_source_hash(first))
        fetch.error = RetrievalError('cnipa_timeout', '不得记录的错误原文 Bearer private-secret')
        with pytest.raises(RetrievalError):
            await snapshots.refresh(body(query='不得记录的检索词'))
        diagnostics = snapshots.diagnostics()
        assert len(diagnostics['events']) <= 64
        encoded = json.dumps(diagnostics, ensure_ascii=False)
        for forbidden in ['不得记录的检索词', '不得记录的错误原文', 'private-secret', 'Authorization', first['claims'][0]['text']]:
            assert forbidden not in encoded
        diagnostics['counts']['cache_hits'] = -1
        diagnostics['events'].clear()
        assert snapshots.diagnostics()['counts']['cache_hits'] == 80
        assert snapshots.diagnostics()['events']
        await snapshots.aclose()
    asyncio.run(check())


def test_instances_do_not_share_server_snapshots():
    async def check():
        a, b = Fetcher(), Fetcher()
        one, two = service(fetcher=a), service(fetcher=b)
        first = await one.refresh(body())
        await two.resolve(body(), expected_hash=patent_source_hash(first))
        assert len(a.calls) == len(b.calls) == 1
        await one.aclose()
        await two.aclose()
    asyncio.run(check())


def test_default_fetcher_preserves_the_existing_official_route_and_returns_original_timestamp():
    async def check():
        fixtures = Path(__file__).parent / 'fixtures' / 'cnipa'
        paths = []
        def official(request):
            paths.append(request.url.path)
            name = {'/chinaip/index.html': 'entry.html', '/search!doOverviewSearch4Index.action': 'results.html',
                    '/search!doDetailSearch.action': 'detail.html'}[request.url.path]
            return httpx.Response(200, text=(fixtures / name).read_text(encoding='utf-8'))
        snapshots = service(transport=httpx.MockTransport(official))
        location = body(publication_number='CN119000001A')
        first = await snapshots.refresh(location)
        second = await snapshots.resolve(location, expected_hash=patent_source_hash(first))
        assert second == first
        assert paths == ['/chinaip/index.html', '/search!doOverviewSearch4Index.action', '/search!doDetailSearch.action']
        await snapshots.aclose()
    asyncio.run(check())
