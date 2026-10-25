"""Production budget boundary tested with local transports and synthetic text only."""
import asyncio
from datetime import datetime, timezone, timedelta
import importlib
import json
import sqlite3
import subprocess
import sys

import httpx
import pytest

from app.config import Settings


URL = 'https://api.deepseek.com/chat/completions'


def module():
    return importlib.import_module('app.runtime_model_protection')


def settings(tmp_path, **extra):
    return Settings(runtime_protection_enabled=True, runtime_ledger_path=tmp_path/'runtime.sqlite3', **extra)


def payload(text='PRIVATE_BODY_SENTINEL'):
    return dict(model='deepseek-flash', messages=[dict(role='system', content='rules'),
        dict(role='user', content=text)], response_format={'type':'json_object'},
        thinking={'type':'disabled'}, max_tokens=4096)


def envelope(usage=None):
    return dict(model='deepseek-flash', choices=[dict(finish_reason='stop', message={'content':'PRIVATE_RESPONSE_SENTINEL'})],
        **({'usage':usage} if usage is not None else {}))


def usage():
    return dict(prompt_tokens=10, completion_tokens=20, total_tokens=30)


async def send(guard, body=None, url=URL):
    async with httpx.AsyncClient(transport=guard) as client:
        return await client.post(url, json=payload() if body is None else body,
            headers={'Authorization':'Bearer SECRET_KEY_SENTINEL'})


def test_reservation_commits_before_send_and_usage_releases_unused_reserve(tmp_path):
    async def scenario():
        config = settings(tmp_path)
        async def handler(request):
            with sqlite3.connect(config.runtime_ledger_path) as db:
                row = db.execute("SELECT status, charge_microcny, request_bytes FROM calls WHERE status='reserved'").fetchone()
            assert row == ('reserved', (len(request.content)+1024)*2+32768, len(request.content))
            return httpx.Response(200, json=envelope(usage()))
        guard = module().create_runtime_protection(config, httpx.MockTransport(handler))
        try:
            assert (await send(guard)).status_code == 200
            state = await guard.snapshot()
            assert state['attempts'] == 1 and state['charged_microcny'] == 180
            assert state['pricing']['basis'] == 'conservative_upper_estimate_not_invoice'
            # A successful rerun remains legitimate, and client-context close is harmless.
            assert (await send(guard)).status_code == 200
            assert (await guard.snapshot())['attempts'] == 2
        finally:
            await guard.close()
        for path in tmp_path.iterdir():
            raw = path.read_bytes()
            assert all(secret not in raw for secret in (b'PRIVATE_BODY_SENTINEL', b'PRIVATE_RESPONSE_SENTINEL', b'SECRET_KEY_SENTINEL', b'Authorization'))
    asyncio.run(scenario())


def test_unknown_outcome_survives_restart_and_blocks_budget_without_retry(tmp_path):
    async def scenario():
        count = 0
        async def handler(request):
            nonlocal count
            count += 1
            raise httpx.ConnectError('SECRET_KEY_SENTINEL private server details')
        config = settings(tmp_path, runtime_budget_cny='0.04')
        guard = module().create_runtime_protection(config, httpx.MockTransport(handler))
        response = await send(guard)
        assert response.status_code == 502 and 'SECRET_KEY_SENTINEL' not in response.text
        state = await guard.snapshot()
        assert state['records'][0]['status'] == 'unknown'
        assert state['charged_microcny'] == state['records'][0]['reserved_microcny']
        await guard.close()
        guard = module().create_runtime_protection(config, httpx.MockTransport(handler))
        try:
            with pytest.raises(module().RuntimeProtectionError, match='budget_limit'):
                await send(guard, payload('another request'))
            assert count == 1 and (await guard.snapshot())['attempts'] == 1
        finally:
            await guard.close()
    asyncio.run(scenario())


def test_budget_reserve_and_call_cap_refuse_before_transport(tmp_path):
    async def scenario():
        guard = module().create_runtime_protection(settings(tmp_path, runtime_budget_cny='0.001'),
            httpx.MockTransport(lambda request: pytest.fail('unreserved send')))
        try:
            with pytest.raises(module().RuntimeProtectionError, match='budget_limit'):
                await send(guard)
            assert (await guard.snapshot())['attempts'] == 0
        finally:
            await guard.close()
        guard = module().create_runtime_protection(settings(tmp_path, runtime_max_calls_per_day=1),
            httpx.MockTransport(lambda request: httpx.Response(200, json=envelope(usage()))))
        try:
            await send(guard)
            with pytest.raises(module().RuntimeProtectionError, match='attempt_limit'):
                await send(guard, payload('second'))
        finally:
            await guard.close()
    asyncio.run(scenario())


@pytest.mark.parametrize('change', [{'model':'other'}, {'thinking':{'type':'enabled'}},
    {'max_tokens':8192}, {'tools':[]}, {'stream':True}, {'messages':[]}])
def test_actual_raw_http_profile_is_enforced_before_charge(tmp_path, change):
    async def scenario():
        guard = module().create_runtime_protection(settings(tmp_path),
            httpx.MockTransport(lambda request: pytest.fail('profile escaped boundary')))
        try:
            body = payload(); body.update(change)
            with pytest.raises(module().RuntimeProtectionError, match='profile'):
                await send(guard, body)
            with pytest.raises(module().RuntimeProtectionError, match='profile'):
                await send(guard, url=URL+'?api_key=SECRET_KEY_SENTINEL')
            assert (await guard.snapshot())['attempts'] == 0
        finally:
            await guard.close()
    asyncio.run(scenario())


def test_concurrency_waits_with_one_active_and_rejects_inflight_duplicate(tmp_path):
    async def scenario():
        entered = asyncio.Event(); release = asyncio.Event(); active = peak = 0
        async def handler(request):
            nonlocal active, peak
            active += 1; peak = max(peak, active); entered.set()
            await release.wait(); active -= 1
            return httpx.Response(200, json=envelope(usage()))
        guard = module().create_runtime_protection(settings(tmp_path), httpx.MockTransport(handler))
        first = asyncio.create_task(send(guard)); await entered.wait()
        try:
            with pytest.raises(module().RuntimeProtectionError, match='duplicate'):
                await send(guard)
            second = asyncio.create_task(send(guard, payload('second')))
            await asyncio.sleep(0.02)
            state = await guard.snapshot()
            assert state['inflight'] == 1 and state['queued'] == 1 and state['attempts'] == 1
            release.set(); await asyncio.gather(first, second)
            assert peak == 1 and (await guard.snapshot())['attempts'] == 2
        finally:
            release.set(); await first; await guard.close()
    asyncio.run(scenario())


def test_queue_bound_timeout_and_cancelled_waiter_never_reserve(tmp_path):
    async def scenario():
        entered = asyncio.Event(); release = asyncio.Event()
        async def handler(request):
            entered.set(); await release.wait()
            return httpx.Response(200, json=envelope(usage()))
        config = settings(tmp_path, runtime_queue_limit=1, runtime_queue_timeout_s=0.05)
        guard = module().create_runtime_protection(config, httpx.MockTransport(handler))
        first = asyncio.create_task(send(guard)); await entered.wait()
        waiter = asyncio.create_task(send(guard, payload('waiter'))); await asyncio.sleep(0.01)
        try:
            with pytest.raises(module().RuntimeProtectionError, match='queue_full'):
                await send(guard, payload('overflow'))
            with pytest.raises(module().RuntimeProtectionError, match='queue_timeout'):
                await waiter
            waiter = asyncio.create_task(send(guard, payload('cancelled'))); await asyncio.sleep(0.01)
            waiter.cancel()
            with pytest.raises(asyncio.CancelledError): await waiter
            state = await guard.snapshot()
            assert state['queued'] == 0 and state['attempts'] == 1
        finally:
            release.set(); await first; await guard.close()
    asyncio.run(scenario())


def test_cancelled_call_keeps_reserve_and_unknown_duplicate_cooldown(tmp_path):
    async def scenario():
        entered = asyncio.Event()
        async def handler(request):
            entered.set(); await asyncio.Event().wait()
        guard = module().create_runtime_protection(settings(tmp_path), httpx.MockTransport(handler))
        call = asyncio.create_task(send(guard)); await entered.wait(); call.cancel()
        with pytest.raises(asyncio.CancelledError): await call
        state = await guard.snapshot()
        assert state['records'][0]['status'] == 'unknown' and state['inflight'] == 0
        assert state['charged_microcny'] == state['records'][0]['reserved_microcny']
        await guard.close()
        guard = module().create_runtime_protection(settings(tmp_path),
            httpx.MockTransport(lambda request: pytest.fail('duplicate after restart')))
        try:
            with pytest.raises(module().RuntimeProtectionError, match='duplicate'):
                await send(guard)
        finally:
            await guard.close()
    asyncio.run(scenario())


@pytest.mark.parametrize('bad_usage', [None, {'prompt_tokens':True,'completion_tokens':1,'total_tokens':2},
    {'prompt_tokens':1,'completion_tokens':1,'total_tokens':999}])
def test_missing_or_malformed_usage_retains_reservation(tmp_path, bad_usage):
    async def scenario():
        guard = module().create_runtime_protection(settings(tmp_path),
            httpx.MockTransport(lambda request:httpx.Response(200,json=envelope(bad_usage))))
        try:
            assert (await send(guard)).status_code == 200
            row = (await guard.snapshot())['records'][0]
            assert row['status'] == 'unknown' and row['usage'] is None
            assert row['charge_microcny'] == row['reserved_microcny']
        finally:
            await guard.close()
    asyncio.run(scenario())


def test_overbound_usage_halts_new_calls_even_if_usage_total_is_malformed(tmp_path):
    async def scenario():
        guard = module().create_runtime_protection(settings(tmp_path), httpx.MockTransport(lambda request:
            httpx.Response(200,json=envelope(dict(prompt_tokens=999999,completion_tokens=1,total_tokens=1)))))
        try:
            with pytest.raises(module().RuntimeProtectionError, match='usage_overshoot'):
                await send(guard)
            assert (await guard.snapshot())['halted'] is True
            with pytest.raises(module().RuntimeProtectionError, match='halted'):
                await send(guard, payload('next'))
        finally:
            await guard.close()
    asyncio.run(scenario())


def test_ledger_tamper_and_second_owner_fail_closed(tmp_path):
    async def scenario():
        config = settings(tmp_path)
        guard = module().create_runtime_protection(config,
            httpx.MockTransport(lambda request:httpx.Response(200,json=envelope(usage()))))
        with pytest.raises(module().RuntimeProtectionError, match='ledger'):
            module().create_runtime_protection(config, httpx.MockTransport(lambda request:pytest.fail('second owner')))
        await send(guard)
        with sqlite3.connect(config.runtime_ledger_path) as db:
            db.execute('UPDATE calls SET charge_microcny=0')
        try:
            with pytest.raises(module().RuntimeProtectionError, match='ledger'):
                await send(guard, payload('next'))
        finally:
            await guard.close()
        with pytest.raises(module().RuntimeProtectionError, match='ledger'):
            module().create_runtime_protection(config, httpx.MockTransport(lambda request:pytest.fail('tampered restart')))
    asyncio.run(scenario())


def test_beijing_midnight_resets_daily_limit_and_allows_previous_unknown_body(tmp_path, monkeypatch):
    async def scenario():
        clock = datetime(2026,10,25,15,59,tzinfo=timezone.utc)
        monkeypatch.setattr(module(), '_now', lambda: clock)
        guard = module().create_runtime_protection(settings(tmp_path, runtime_max_calls_per_day=1),
            httpx.MockTransport(lambda request:httpx.Response(200,json=envelope())))
        try:
            await send(guard)
            clock += timedelta(minutes=1)
            await send(guard)
            state = await guard.snapshot()
            assert state['day_local'] == '2026-10-26' and state['timezone'] == 'Asia/Shanghai' and state['attempts'] == 1
        finally:
            await guard.close()
    asyncio.run(scenario())


def test_shared_client_close_is_noop_but_final_close_closes_delegate_once(tmp_path):
    async def scenario():
        class Delegate(httpx.AsyncBaseTransport):
            closed = 0
            async def handle_async_request(self, request):
                return httpx.Response(200, json=envelope(usage()))
            async def aclose(self): self.closed += 1
        delegate = Delegate(); guard = module().create_runtime_protection(settings(tmp_path), delegate)
        await send(guard); await send(guard)
        assert delegate.closed == 0
        await guard.close(); await guard.close()
        assert delegate.closed == 1
        with pytest.raises(module().RuntimeProtectionError, match='closed'):
            await send(guard)
    asyncio.run(scenario())


def test_runtime_defaults_enable_protection_only_for_environment_loading(monkeypatch, tmp_path):
    import app.config as config
    monkeypatch.setattr(config, 'load_dotenv', lambda *a, **kw: None)
    for key in ('DEEPSEEK_API_KEY','OPENALEX_API_KEY','MODEL_RUNTIME_PROTECTION_ENABLED',
            'MODEL_RUNTIME_DAILY_BUDGET_CNY','MODEL_RUNTIME_LEDGER_PATH'):
        monkeypatch.delenv(key, raising=False)
    assert getattr(Settings(), 'runtime_protection_enabled', None) is False
    loaded = config.load_settings()
    assert loaded.runtime_protection_enabled is True and loaded.runtime_budget_cny == '2'
    monkeypatch.setenv('MODEL_RUNTIME_DAILY_BUDGET_CNY','0.5')
    monkeypatch.setenv('MODEL_RUNTIME_LEDGER_PATH',str(tmp_path/'chosen.sqlite3'))
    monkeypatch.setenv('OPENALEX_API_KEY','OPENALEX_SECRET_SENTINEL')
    loaded = config.load_settings()
    assert loaded.runtime_budget_cny == '0.5' and loaded.runtime_ledger_path == tmp_path/'chosen.sqlite3'
    assert loaded.openalex_api_key == 'OPENALEX_SECRET_SENTINEL' and 'OPENALEX_SECRET_SENTINEL' not in repr(loaded)


def test_process_crash_recovers_abandoned_reservation_without_releasing_money(tmp_path):
    script = '''
import asyncio, os, sys
from pathlib import Path
import httpx
from app.config import Settings
from app.runtime_model_protection import create_runtime_protection
async def crashed(request):
    os._exit(0)
async def run():
    guard=create_runtime_protection(Settings(runtime_ledger_path=Path(sys.argv[1])), httpx.MockTransport(crashed))
    async with httpx.AsyncClient(transport=guard) as client:
        await client.post('https://api.deepseek.com/chat/completions', json={
            'model':'deepseek-flash','messages':[{'role':'system','content':'rules'},{'role':'user','content':'synthetic'}],
            'response_format':{'type':'json_object'},'thinking':{'type':'disabled'},'max_tokens':4096})
asyncio.run(run())
'''
    config = settings(tmp_path)
    crashed = subprocess.run([sys.executable,'-c',script,str(config.runtime_ledger_path)], capture_output=True, timeout=15)
    assert crashed.returncode == 0, crashed.stderr.decode('utf8',errors='replace')
    with sqlite3.connect(config.runtime_ledger_path) as db:
        before = db.execute('SELECT status,charge_microcny FROM calls').fetchone()
    assert before[0] == 'reserved' and before[1] > 32768
    async def scenario():
        guard = module().create_runtime_protection(config,
            httpx.MockTransport(lambda request:pytest.fail('recovery must not send')))
        try:
            state = await guard.snapshot()
            assert state['records'][0]['status'] == 'unknown'
            assert state['records'][0]['error'] == 'interrupted' and state['charged_microcny'] == before[1]
        finally:
            await guard.close()
    asyncio.run(scenario())


def test_response_bound_refuses_and_preserves_full_reservation(tmp_path):
    async def scenario():
        guard = module().create_runtime_protection(settings(tmp_path),
            httpx.MockTransport(lambda request:httpx.Response(200,content=b'x'*(2*1024*1024+1))))
        try:
            with pytest.raises(module().RuntimeProtectionError,match='response_limit'):
                await send(guard)
            row = (await guard.snapshot())['records'][0]
            assert row['error'] == 'response_limit' and row['status'] == 'unknown'
            assert row['charge_microcny'] == row['reserved_microcny']
        finally:
            await guard.close()
    asyncio.run(scenario())


@pytest.mark.parametrize('config_change', [dict(runtime_budget_cny='NaN'),dict(runtime_budget_cny='Infinity'),
    dict(runtime_budget_cny='0'),dict(runtime_budget_cny='-1'),dict(runtime_budget_cny='0.0000001'),
    dict(runtime_max_calls_per_day=True),dict(runtime_queue_limit=-1),dict(runtime_queue_timeout_s=float('nan'))])
def test_invalid_limits_fail_before_creating_a_ledger(tmp_path, config_change):
    with pytest.raises(module().RuntimeProtectionError,match='configuration'):
        module().create_runtime_protection(settings(tmp_path,**config_change),
            httpx.MockTransport(lambda request:pytest.fail('invalid configuration')))
    assert not (tmp_path/'runtime.sqlite3').exists()


def test_failed_settlement_still_closes_provider_stream(tmp_path):
    async def scenario():
        config = settings(tmp_path)
        class Stream(httpx.AsyncByteStream):
            closed = False
            async def __aiter__(self):
                # Simulate integrity failure during a response that is cut short.
                with sqlite3.connect(config.runtime_ledger_path) as db:
                    db.execute('UPDATE calls SET charge_microcny=0')
                yield b'x'*(2*1024*1024+1)
            async def aclose(self): self.closed = True
        stream = Stream()
        guard = module().create_runtime_protection(config,
            httpx.MockTransport(lambda request:httpx.Response(200,stream=stream)))
        try:
            with pytest.raises(module().RuntimeProtectionError,match='ledger'):
                await send(guard)
            assert stream.closed is True
        finally:
            await guard.close()
    asyncio.run(scenario())


def test_one_shot_request_bytes_are_forwarded_exactly(tmp_path):
    async def scenario():
        raw = json.dumps(payload('synthetic one shot'),ensure_ascii=False).encode('utf8')
        class Once(httpx.AsyncByteStream):
            read = False
            async def __aiter__(self):
                assert not self.read
                self.read = True
                yield raw
        async def handler(request):
            assert await request.aread() == raw
            return httpx.Response(200,json=envelope(usage()))
        guard = module().create_runtime_protection(settings(tmp_path),httpx.MockTransport(handler))
        try:
            async with httpx.AsyncClient(transport=guard) as client:
                assert (await client.post(URL,content=Once())).status_code == 200
            assert (await guard.snapshot())['charged_microcny'] == 180
        finally:
            await guard.close()
    asyncio.run(scenario())
