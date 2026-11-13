"""Shared production Flash boundary; SQLite stores accounting metadata only.

Daily limits reset at China midnight. The estimate deliberately prices every
input byte as a token (plus 1024 framing tokens) and all 4096 output tokens at
2/8 CNY per million. This is an upper planning estimate, never a provider bill.
One OS-lock owner is supported per local ledger; use one backend worker.
"""
import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import time
import uuid

import httpx

from app.config import Settings


URL = 'https://api.deepseek.com/chat/completions'
MAX_REQUEST = 120_000
MAX_RESPONSE = 2 * 1024 * 1024
CHINA = timezone(timedelta(hours=8))
PRICING = dict(input_microcny_per_token=2, output_microcny_per_token=8,
    checked_on='2026-10-25', source='https://api-docs.deepseek.com/quick_start/pricing',
    basis='conservative_upper_estimate_not_invoice')
ERRORS = {None, 'http_error', 'network_error', 'timeout', 'interrupted',
    'invalid_usage', 'invalid_response', 'response_limit', 'usage_overshoot'}


class RuntimeProtectionError(Exception):
    """Fixed messages only: never include provider exceptions or request values."""
    def __init__(self, reason='ledger'):
        allowed = {'budget_limit','attempt_limit','duplicate','queue_full','queue_timeout',
            'profile','body_limit','ledger','halted','closed','usage_overshoot','response_limit','configuration'}
        reason = reason if reason in allowed else 'ledger'
        self.code = 'model_runtime_' + reason
        self.status_code = 429 if reason in {'budget_limit','attempt_limit','duplicate','queue_full','queue_timeout'} else 503
        self.message = '模型调用保护已暂停本次请求；请查看本机费用与调用状态。'
        super().__init__(self.code)


def _now():
    return datetime.now(timezone.utc)


def _day(value):
    return value.astimezone(CHINA).date().isoformat()


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False, ensure_ascii=True)


def _strict_json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result: raise ValueError('duplicate key')
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=pairs,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError('nonfinite')))


def _usage(value):
    if not isinstance(value, dict): return None
    keys = ('prompt_tokens','completion_tokens','total_tokens')
    if any(type(value.get(key)) is not int or value[key] < 0 for key in keys): return None
    if value['total_tokens'] != value['prompt_tokens'] + value['completion_tokens']: return None
    return {key:value[key] for key in keys}


class RuntimeModelProtection(httpx.AsyncBaseTransport):
    def __init__(self, settings: Settings, transport=None):
        try:
            budget = Decimal(str(settings.runtime_budget_cny)) * 1_000_000
            if not budget.is_finite() or budget != budget.to_integral_value() or not 0 < budget <= 1_000_000_000:
                raise ValueError()
            if type(settings.runtime_max_calls_per_day) is not int or not 1 <= settings.runtime_max_calls_per_day <= 1000:
                raise ValueError()
            if type(settings.runtime_queue_limit) is not int or not 0 <= settings.runtime_queue_limit <= 100:
                raise ValueError()
            if isinstance(settings.runtime_queue_timeout_s, bool) or not math.isfinite(settings.runtime_queue_timeout_s) or not 0 < settings.runtime_queue_timeout_s <= 300:
                raise ValueError()
        except (ValueError, TypeError, InvalidOperation):
            raise RuntimeProtectionError('configuration') from None
        self._budget = int(budget)
        self._max_calls = settings.runtime_max_calls_per_day
        self._queue_limit = settings.runtime_queue_limit
        self._queue_timeout = settings.runtime_queue_timeout_s
        self._condition = asyncio.Condition()
        self._active = False
        self._queued = 0
        self._pending = set()
        self._closed = False
        self._db = None
        self._lock = None
        self._digest = None
        self._transport = transport
        try:
            path = Path(settings.runtime_ledger_path).resolve()
            path.parent.mkdir(parents=True, exist_ok=True)
            lock_path = path.with_name(path.name + '.lock')
            had_lock = lock_path.exists()
            existed = path.exists()
            self._lock = lock_path.open('a+b')
            if self._lock.seek(0, 2) == 0:
                self._lock.write(b'1'); self._lock.flush()
            self._lock.seek(0)
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(self._lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            if had_lock and not existed: raise ValueError('missing ledger')
            self._db = sqlite3.connect(path, timeout=1, isolation_level=None, check_same_thread=False)
            self._db.row_factory = sqlite3.Row
            self._db.execute('PRAGMA journal_mode=DELETE')
            self._db.execute('PRAGMA synchronous=FULL')
            if not existed:
                self._db.executescript('''
                    BEGIN IMMEDIATE;
                    CREATE TABLE metadata (id INTEGER PRIMARY KEY CHECK(id=1), schema_version TEXT NOT NULL, halted INTEGER NOT NULL, digest TEXT NOT NULL);
                    CREATE TABLE days (day TEXT PRIMARY KEY, budget_microcny INTEGER NOT NULL, max_calls INTEGER NOT NULL);
                    CREATE TABLE calls (request_id TEXT PRIMARY KEY, day TEXT NOT NULL, body_sha256 TEXT NOT NULL,
                        request_bytes INTEGER NOT NULL, reserved_microcny INTEGER NOT NULL, charge_microcny INTEGER NOT NULL,
                        created_at TEXT NOT NULL, status TEXT NOT NULL, error TEXT, usage TEXT, http_status INTEGER, elapsed_ms INTEGER);
                    INSERT INTO metadata VALUES(1,'model-runtime/1.0',0,'');
                    COMMIT;
                ''')
                self._write_digest()
            self._verify()
            with self._transaction():
                # An OS lock cannot outlive its process: these are abandoned sends.
                self._db.execute("UPDATE calls SET status='unknown', error='interrupted' WHERE status='reserved'")
                self._write_digest()
            if self._transport is None:
                self._transport = httpx.AsyncHTTPTransport(retries=0, trust_env=False)
        except (OSError, ValueError, sqlite3.Error):
            self._dispose()
            raise RuntimeProtectionError('ledger') from None
        except BaseException:
            self._dispose(); raise

    def _dispose(self):
        if self._db is not None: self._db.close(); self._db = None
        # Closing the descriptor releases the OS lock even following a crash.
        if self._lock is not None: self._lock.close(); self._lock = None

    def _transaction(self):
        from contextlib import contextmanager
        @contextmanager
        def transaction():
            try:
                self._db.execute('BEGIN IMMEDIATE')
                yield
                self._db.execute('COMMIT')
            except BaseException:
                if self._db.in_transaction: self._db.execute('ROLLBACK')
                raise
        return transaction()

    def _state(self):
        metadata = self._db.execute('SELECT * FROM metadata').fetchall()
        if len(metadata) != 1 or metadata[0]['schema_version'] != 'model-runtime/1.0' or metadata[0]['halted'] not in (0,1):
            raise ValueError('metadata')
        return dict(halted=metadata[0]['halted'],
            days=[dict(row) for row in self._db.execute('SELECT * FROM days ORDER BY day')],
            calls=[dict(row) for row in self._db.execute('SELECT * FROM calls ORDER BY request_id')])

    def _state_digest(self, state):
        return hashlib.sha256(_json(state).encode('ascii')).hexdigest()

    def _write_digest(self):
        digest = self._state_digest(self._state())
        self._db.execute('UPDATE metadata SET digest=? WHERE id=1', (digest,))
        self._digest = digest

    def _verify(self):
        try:
            state = self._state()
            digest = self._state_digest(state)
            stored = self._db.execute('SELECT digest FROM metadata WHERE id=1').fetchone()[0]
            if digest != stored or self._digest is not None and digest != self._digest: raise ValueError('digest')
            for day in state['days']:
                datetime.fromisoformat(day['day'])
                if type(day['budget_microcny']) is not int or not 0 < day['budget_microcny'] <= 1_000_000_000: raise ValueError('budget')
                if type(day['max_calls']) is not int or not 1 <= day['max_calls'] <= 1000: raise ValueError('calls')
            for row in state['calls']:
                n = row['request_bytes']
                if type(n) is not int or not 1 <= n <= MAX_REQUEST: raise ValueError('bytes')
                reserve = (n+1024)*2 + 4096*8
                if row['reserved_microcny'] != reserve or row['error'] not in ERRORS: raise ValueError('reserve')
                if row['day'] != _day(datetime.fromisoformat(row['created_at'])): raise ValueError('day')
                if row['status'] in {'reserved','unknown'}:
                    if row['usage'] is not None or row['charge_microcny'] != reserve: raise ValueError('unknown')
                elif row['status'] in {'settled','halted'}:
                    usage = _usage(_strict_json(row['usage']))
                    if usage is None: raise ValueError('usage')
                    cost = usage['prompt_tokens']*2 + usage['completion_tokens']*8
                    overshot = usage['prompt_tokens'] > n+1024 or usage['completion_tokens'] > 4096 or cost > reserve
                    if row['status'] != ('halted' if overshot else 'settled') or row['charge_microcny'] != (max(cost,reserve) if overshot else cost): raise ValueError('charge')
                    if overshot and not state['halted']: raise ValueError('halted')
                else: raise ValueError('status')
            self._digest = digest
            return state
        except (ValueError, KeyError, TypeError, sqlite3.Error, UnicodeError, RecursionError):
            raise RuntimeProtectionError('ledger') from None

    def _reserve(self, raw, body_hash):
        try:
            with self._transaction():
                state = self._verify()
                if state['halted']: raise RuntimeProtectionError('halted')
                now = _now(); day = _day(now)
                if state['days'] and day < max(row['day'] for row in state['days']): raise RuntimeProtectionError('ledger')
                current = next((row for row in state['days'] if row['day']==day), None)
                budget = min(self._budget, current['budget_microcny']) if current else self._budget
                limit = min(self._max_calls, current['max_calls']) if current else self._max_calls
                rows = [row for row in state['calls'] if row['day']==day]
                if any(row['body_sha256']==body_hash and row['status'] in {'reserved','unknown'}
                        and (now-datetime.fromisoformat(row['created_at'])).total_seconds() < 120 for row in rows):
                    raise RuntimeProtectionError('duplicate')
                if len(rows) >= limit: raise RuntimeProtectionError('attempt_limit')
                reserve = (len(raw)+1024)*2 + 4096*8
                if sum(row['charge_microcny'] for row in rows)+reserve > budget: raise RuntimeProtectionError('budget_limit')
                self._db.execute('INSERT INTO days VALUES(?,?,?) ON CONFLICT(day) DO UPDATE SET budget_microcny=excluded.budget_microcny,max_calls=excluded.max_calls', (day,budget,limit))
                request_id = uuid.uuid4().hex
                self._db.execute('INSERT INTO calls VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                    (request_id,day,body_hash,len(raw),reserve,reserve,now.isoformat(),'reserved',None,None,None,None))
                # Bounded retention: at most 31 local-day buckets, 1000 calls/day.
                cutoff = (now.astimezone(CHINA).date()-timedelta(days=30)).isoformat()
                self._db.execute('DELETE FROM calls WHERE day<?', (cutoff,))
                self._db.execute('DELETE FROM days WHERE day<?', (cutoff,))
                self._write_digest()
                return request_id, reserve
        except sqlite3.Error:
            raise RuntimeProtectionError('ledger') from None

    def _settle(self, request_id, usage, error, status, elapsed_ms, overshot):
        try:
            with self._transaction():
                self._verify()
                row = self._db.execute('SELECT * FROM calls WHERE request_id=?',(request_id,)).fetchone()
                charge = row['reserved_microcny']
                kind = 'unknown'
                if usage is not None:
                    cost = usage['prompt_tokens']*2 + usage['completion_tokens']*8
                    charge = max(charge,cost) if overshot else cost
                    kind = 'halted' if overshot else 'settled'
                if overshot: self._db.execute('UPDATE metadata SET halted=1 WHERE id=1')
                self._db.execute('UPDATE calls SET status=?,charge_microcny=?,error=?,usage=?,http_status=?,elapsed_ms=? WHERE request_id=?',
                    (kind,charge,error,_json(usage) if usage else None,status,elapsed_ms,request_id))
                self._write_digest()
        except sqlite3.Error:
            raise RuntimeProtectionError('ledger') from None

    def _preflight(self, request, raw):
        if request.method != 'POST' or str(request.url) != URL: raise RuntimeProtectionError('profile')
        if not raw or len(raw) > MAX_REQUEST: raise RuntimeProtectionError('body_limit')
        try:
            body = _strict_json(raw.decode('utf8'))
            if set(body) != {'model','messages','response_format','thinking','max_tokens'} or body['model'] != 'deepseek-flash': raise ValueError()
            if body['response_format'] != {'type':'json_object'} or body['thinking'] != {'type':'disabled'} or type(body['max_tokens']) is not int or body['max_tokens'] != 4096: raise ValueError()
            messages = body['messages']
            if not isinstance(messages,list) or len(messages) != 2: raise ValueError()
            for item, role in zip(messages, ('system','user')):
                if set(item) != {'role','content'} or item['role'] != role or not isinstance(item['content'],str) or not item['content'].strip(): raise ValueError()
        except (ValueError,TypeError,KeyError,UnicodeError,RecursionError):
            raise RuntimeProtectionError('profile') from None

    async def _acquire(self, body_hash):
        async with self._condition:
            if self._closed: raise RuntimeProtectionError('closed')
            if body_hash in self._pending: raise RuntimeProtectionError('duplicate')
            if self._active and self._queued >= self._queue_limit: raise RuntimeProtectionError('queue_full')
            self._pending.add(body_hash)
            waiting = self._active
            if waiting: self._queued += 1
            try:
                if waiting:
                    try:
                        await asyncio.wait_for(self._condition.wait_for(lambda: not self._active or self._closed), self._queue_timeout)
                    except TimeoutError:
                        raise RuntimeProtectionError('queue_timeout') from None
                if self._closed: raise RuntimeProtectionError('closed')
                self._active = True
            except BaseException:
                self._pending.discard(body_hash); raise
            finally:
                if waiting: self._queued -= 1

    async def _release(self, body_hash):
        async with self._condition:
            self._active = False
            self._pending.discard(body_hash)
            self._condition.notify_all()

    async def handle_async_request(self, request):
        raw = bytearray()
        async for chunk in request.stream:
            raw.extend(chunk)
            if len(raw) > MAX_REQUEST: raise RuntimeProtectionError('body_limit')
        raw = bytes(raw); self._preflight(request,raw)
        body_hash = hashlib.sha256(raw).hexdigest()
        await self._acquire(body_hash)
        try:
            request_id, reserve = self._reserve(raw,body_hash)
            response = None; content = bytearray(); status = None; error = None; usage = None
            overshot = False; cancelled = False; started = time.perf_counter()
            try:
                async with asyncio.timeout(90):
                    forwarded = httpx.Request(request.method,request.url,headers=request.headers,content=raw,extensions=request.extensions)
                    response = await self._transport.handle_async_request(forwarded)
                    status = response.status_code
                    if status == 200:
                        async for chunk in response.aiter_bytes():
                            if len(content)+len(chunk) > MAX_RESPONSE:
                                error = 'response_limit'; break
                            content.extend(chunk)
                    else: error = 'http_error'
                if status == 200 and error is None:
                    try:
                        envelope = _strict_json(bytes(content).decode('utf8'))
                        candidate = envelope.get('usage') if isinstance(envelope,dict) else None
                        usage = _usage(candidate)
                        if isinstance(candidate,dict):
                            overshot = any(type(candidate.get(key)) is int and candidate[key] > maximum
                                for key,maximum in (('prompt_tokens',len(raw)+1024),('completion_tokens',4096)))
                        if usage is not None:
                            overshot = overshot or usage['prompt_tokens']*2 + usage['completion_tokens']*8 > reserve
                        if usage is None: error = 'invalid_usage'
                    except (ValueError,TypeError,UnicodeError,RecursionError): error = 'invalid_response'
            except (httpx.TimeoutException,TimeoutError): error = 'timeout'
            except asyncio.CancelledError: error = 'interrupted'; cancelled = True
            except Exception: error = 'network_error'
            finally:
                if overshot: error = 'usage_overshoot'
                try:
                    self._settle(request_id,usage,error,status,int((time.perf_counter()-started)*1000),overshot)
                finally:
                    if response is not None:
                        try: await response.aclose()
                        except Exception: pass
            if cancelled: raise asyncio.CancelledError()
            if overshot: raise RuntimeProtectionError('usage_overshoot')
            if error == 'response_limit': raise RuntimeProtectionError('response_limit')
            if status == 200 and error not in {'network_error','timeout','interrupted'}:
                return httpx.Response(200,content=bytes(content),headers={'Content-Type':'application/json'})
            return httpx.Response(status if status and 400 <= status <= 599 else 502,
                json={'error':{'code':'model_runtime_upstream_unknown','message':'模型服务未完成请求，费用预留已保留。'}})
        finally:
            await self._release(body_hash)

    async def snapshot(self):
        async with self._condition:
            if self._closed: raise RuntimeProtectionError('closed')
            state = self._verify(); day = _day(_now())
            current = next((row for row in state['days'] if row['day']==day),None)
            records = [dict(row,usage=_strict_json(row['usage']) if row['usage'] else None)
                for row in state['calls'] if row['day']==day]
            charged = sum(row['charge_microcny'] for row in records)
            budget = min(self._budget,current['budget_microcny']) if current else self._budget
            return dict(enabled=True,schema_version='model-runtime/1.0',day_local=day,timezone='Asia/Shanghai',
                budget_microcny=budget,charged_microcny=charged,remaining_microcny=max(0,budget-charged),
                attempts=len(records),max_calls_per_day=min(self._max_calls,current['max_calls']) if current else self._max_calls,
                inflight=int(self._active),queued=self._queued,concurrency_limit=1,queue_limit=self._queue_limit,
                halted=bool(state['halted']),pricing=dict(PRICING),records=records)

    async def aclose(self):
        """Per-call AsyncClient contexts share this owner until app shutdown."""

    async def close(self):
        async with self._condition:
            if self._closed: return
            self._closed = True
            self._condition.notify_all()
            await self._condition.wait_for(lambda: not self._active)
        try:
            if self._transport is not None: await self._transport.aclose()
        finally:
            self._dispose()


def create_runtime_protection(settings: Settings, transport=None):
    return RuntimeModelProtection(settings, transport)
