"""App-local immutable snapshots obtained only through the official CNIPA reader.

The cache is a short-lived provenance check, never a client import facility or a
fallback after an unsuccessful refresh. Counts refer to logical fulltext reads,
not to the three or four HTTP requests inside the existing official adapter.
"""
import asyncio
from collections import Counter, OrderedDict, deque
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import re
import time

from app.cnipa import ENTRY, PROVIDER, fetch_patent_fulltext
from app.paper_models import RetrievalError
from app.patent_evidence import SOURCE_FIELDS, patent_source_hash
from app.patent_models import PatentFulltextInput


ROUTE_FIELDS = ('query', 'field', 'page', 'position', 'publication_number')
TTL_SECONDS = 1800
MAX_ENTRIES = 32
MAX_BYTES = 8 * 1024 * 1024
MAX_ENTRY_BYTES = 512 * 1024
MAX_INFLIGHT = 8
MAX_CONCURRENCY = 2
MAX_EVENTS = 64


@dataclass(frozen=True)
class _Snapshot:
    data: bytes
    created: float
    digest: str


def _invalid():
    return RetrievalError('cnipa_invalid_response', '专利平台返回的来源或正文无法核对，请重新读取正文。')


def _location(body):
    # Only source coordinates can reach CNIPA, never demand or model fields.
    if not hasattr(body, 'model_dump'):
        raise _invalid()
    return PatentFulltextInput.model_validate(body.model_dump(include=set(ROUTE_FIELDS)))


def _route(body):
    return tuple(getattr(body, name) for name in ROUTE_FIELDS)


def _checked_bytes(value, body):
    if (not isinstance(value, dict) or set(value) != set(SOURCE_FIELDS)
            or value.get('provider') != PROVIDER or value.get('source_url') != ENTRY):
        raise _invalid()
    if any(value.get(name) != getattr(body, name) for name in ROUTE_FIELDS):
        raise RetrievalError('cnipa_identity_mismatch', '专利正文与本次官方读取位置或公开号不一致。', 409)
    if not isinstance(value['title'], str) or not value['title'].strip():
        raise _invalid()
    retrieved = value['retrieved_at']
    if not isinstance(retrieved, str) or not retrieved.strip() or len(retrieved) > 100:
        raise _invalid()
    try:
        datetime.fromisoformat(retrieved.replace('Z', '+00:00'))
    except ValueError:
        raise _invalid() from None
    missing = []
    for section in ('claims', 'description'):
        rows = value[section]
        if not isinstance(rows, list):
            raise _invalid()
        if not rows:
            missing.append(section)
        seen = set()
        for row in rows:
            if (not isinstance(row, dict) or set(row) != {'id', 'number', 'text'}
                    or not isinstance(row['id'], str) or not row['id'].strip() or row['id'] in seen
                    or not isinstance(row['text'], str) or not row['text'].strip()
                    or row['number'] is not None and not isinstance(row['number'], str)):
                raise _invalid()
            seen.add(row['id'])
    expected_status = 'unavailable' if len(missing) == 2 else 'partial' if missing else 'available'
    if (not isinstance(value['missing_sections'], list)
            or any(not isinstance(item, str) for item in value['missing_sections'])
            or sorted(value['missing_sections']) != sorted(missing)
            or value['status'] != expected_status
            or not isinstance(value['warnings'], list)
            or any(not isinstance(item, str) for item in value['warnings'])):
        raise _invalid()
    # Whole-result bytes are immutable; return copies by decoding them later.
    try:
        return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')
    except (ValueError, TypeError, UnicodeError):
        raise _invalid() from None


class OfficialPatentSnapshots:
    def __init__(self, transport=None, fetcher=None, clock=time.monotonic):
        self._transport = transport
        self._fetcher = fetcher if fetcher is not None else fetch_patent_fulltext
        self._clock = clock
        self._entries = OrderedDict()
        self._bytes = 0
        self._inflight = {}
        self._semaphore = asyncio.Semaphore(MAX_CONCURRENCY)
        self._active = 0
        self._closed = False
        self._counts = Counter({name: 0 for name in (
            'official_reads_started', 'official_reads_succeeded', 'official_reads_failed',
            'cache_hits', 'cache_misses', 'refresh_requests', 'cache_invalidations',
            'cache_expirations', 'cache_evictions', 'cache_skipped_oversized',
            'cache_skipped_unavailable', 'singleflight_joins', 'busy_rejections',
            'waiter_cancellations', 'fetch_cancellations')})
        self._events = deque(maxlen=MAX_EVENTS)

    def _event(self, kind, number, *, digest=None, reason=None, age=None):
        item = dict(event=kind, publication_number=number,
                    at=datetime.now(timezone.utc).isoformat())
        if digest is not None:
            item['source_hash'] = digest
        if reason is not None:
            item['reason'] = reason
        if age is not None:
            item['age_seconds'] = max(0.0, age)
        self._events.append(item)

    def _ensure_open(self):
        if self._closed:
            raise RetrievalError('cnipa_snapshot_closed', '正文快照服务已关闭，请重新启动服务。', 503)

    def _remove(self, key):
        self._bytes -= len(self._entries.pop(key).data)

    def _prune(self):
        now = self._clock()
        for key, item in list(self._entries.items()):
            if now - item.created >= TTL_SECONDS:
                self._remove(key)
                self._counts['cache_expirations'] += 1
                self._event('expired', key[0][-1], digest=item.digest, reason='ttl')

    def _invalidate(self, route):
        for key in list(self._entries):
            if key[0] == route:
                self._remove(key)
                self._counts['cache_invalidations'] += 1
                self._event('invalidated', route[-1], digest=key[1], reason='official_refresh')

    def _store(self, route, data, digest):
        self._prune()
        value = json.loads(data)
        if value['status'] == 'unavailable':
            self._counts['cache_skipped_unavailable'] += 1
            self._event('not_cached', route[-1], digest=digest, reason='unavailable')
            return
        if len(data) > MAX_ENTRY_BYTES:
            self._counts['cache_skipped_oversized'] += 1
            self._event('not_cached', route[-1], digest=digest, reason='entry_byte_limit')
            return
        while self._entries and (len(self._entries) >= MAX_ENTRIES or self._bytes + len(data) > MAX_BYTES):
            oldest = next(iter(self._entries))
            self._remove(oldest)
            self._counts['cache_evictions'] += 1
            self._event('evicted', oldest[0][-1], digest=oldest[1], reason='capacity')
        self._entries[(route, digest)] = _Snapshot(data=data, created=self._clock(), digest=digest)
        self._bytes += len(data)

    async def _fetch(self, body, route):
        async with self._semaphore:
            self._active += 1
            self._counts['official_reads_started'] += 1
            self._event('official_read_started', route[-1])
            try:
                result = await self._fetcher(body, transport=self._transport)
                data = _checked_bytes(result, body)
                digest = patent_source_hash(json.loads(data))
                self._ensure_open()
                self._store(route, data, digest)
                self._counts['official_reads_succeeded'] += 1
                self._event('official_read_succeeded', route[-1], digest=digest)
                return data
            except asyncio.CancelledError:
                self._counts['fetch_cancellations'] += 1
                self._event('official_read_cancelled', route[-1], reason='cancelled')
                raise
            except Exception as error:
                self._counts['official_reads_failed'] += 1
                code = getattr(error, 'code', None)
                reason = code if isinstance(code, str) and re.fullmatch(r'[a-z_]{1,80}', code) else 'source_read_failed'
                self._event('official_read_failed', route[-1], reason=reason)
                raise
            finally:
                self._active -= 1

    def _done(self, route, task):
        if self._inflight.get(route) is task:
            del self._inflight[route]
        # A disconnected sole waiter must not leave an unobserved exception.
        if not task.cancelled():
            task.exception()

    async def _official(self, body, route):
        self._ensure_open()
        task = self._inflight.get(route)
        if task is not None and task.done():
            self._done(route, task)
            task = None
        if task is not None:
            self._counts['singleflight_joins'] += 1
        else:
            if len(self._inflight) >= MAX_INFLIGHT:
                self._counts['busy_rejections'] += 1
                self._event('busy', route[-1], reason='inflight_limit')
                raise RetrievalError('cnipa_snapshot_busy', '当前官方正文读取任务较多，请稍后主动重试。', 503)
            self._invalidate(route)
            task = asyncio.create_task(self._fetch(body, route))
            self._inflight[route] = task
            task.add_done_callback(lambda completed: self._done(route, completed))
        try:
            data = await asyncio.shield(task)
        except asyncio.CancelledError:
            self._counts['waiter_cancellations'] += 1
            raise
        return json.loads(data)

    async def refresh(self, body):
        self._ensure_open()
        location = _location(body)
        route = _route(location)
        self._counts['refresh_requests'] += 1
        self._prune()
        self._invalidate(route)
        return await self._official(location, route)

    async def resolve(self, body, *, expected_hash):
        self._ensure_open()
        location = _location(body)
        if not isinstance(expected_hash, str) or not re.fullmatch(r'[0-9a-f]{64}', expected_hash):
            raise _invalid()
        self._prune()
        route = _route(location)
        key = (route, expected_hash)
        entry = self._entries.get(key)
        if entry is not None:
            self._entries.move_to_end(key)
            self._counts['cache_hits'] += 1
            self._event('verified_snapshot_reuse', route[-1], digest=entry.digest, age=self._clock() - entry.created)
            return json.loads(entry.data)
        self._counts['cache_misses'] += 1
        # A mismatch is not repaired here: existing generation checks compare
        # the returned current source hash and issue their stage-specific error.
        return await self._official(location, route)

    def diagnostics(self):
        self._prune()
        return dict(count_unit='logical_official_fulltext_reads', counts=dict(self._counts),
            events=[dict(item) for item in self._events], cache=dict(entries=len(self._entries), bytes=self._bytes),
            inflight=len(self._inflight), active=self._active, closed=self._closed,
            limits=dict(ttl_seconds=TTL_SECONDS, entries=MAX_ENTRIES, total_bytes=MAX_BYTES,
                        entry_bytes=MAX_ENTRY_BYTES, inflight=MAX_INFLIGHT, concurrency=MAX_CONCURRENCY,
                        events=MAX_EVENTS))

    async def aclose(self):
        self._closed = True
        tasks = list(self._inflight.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._inflight.clear()
        self._entries.clear()
        self._bytes = 0
