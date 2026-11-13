"""Per-app OpenAlex state and known cooldown. Status reads never contact upstream."""
import asyncio
from datetime import datetime, timezone
import math
import time

from app.openalex import fetch_work_page
from app.paper_models import RetrievalError


UNKNOWN_MESSAGE = '尚未确认文献库当前可用状态；状态查看不会发起检索。'
EXPIRED_MESSAGE = '此前等待时间已到，当前额度与可用性尚未重新确认；请主动检索。'


def _iso(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat().replace('+00:00', 'Z')


class OpenAlexAccess:
    def __init__(self, transport=None, api_key=None, clock=time.time):
        self._transport = transport
        self._api_key = api_key.strip() if isinstance(api_key, str) and api_key.strip() else None
        self._clock = clock
        self._lock = asyncio.Lock()
        self._state = 'unknown'
        self._message = UNKNOWN_MESSAGE
        self._until = None
        self._last_checked = None

    def _expire(self):
        if self._until is not None and self._clock() >= self._until:
            self._state, self._message, self._until = 'unknown', EXPIRED_MESSAGE, None

    def snapshot(self):
        self._expire()
        remaining = max(0, math.ceil(self._until - self._clock())) if self._until is not None else None
        return dict(api_key_configured=self._api_key is not None, state=self._state, message=self._message,
                    retry_after_seconds=remaining, resets_at=_iso(self._until) if self._until is not None else None,
                    last_checked_at=_iso(self._last_checked) if self._last_checked is not None else None)

    def _blocked_error(self):
        status = self.snapshot()
        if self._until is None:
            return None
        budget = self._state == 'budget_exhausted'
        return RetrievalError('openalex_budget_exhausted' if budget else 'openalex_rate_limited', self._message, 429,
            diagnostics=dict(rate_limit_kind='budget' if budget else 'rate_or_unknown',
                             retry_after_seconds=status['retry_after_seconds'], resets_at=status['resets_at']))

    async def fetch_page(self, query, page=1, byte_limit=None):
        # Different tabs/users cannot race through a known cooldown. A waiter
        # must check again after the preceding request has updated this state.
        async with self._lock:
            blocked = self._blocked_error()
            if blocked is not None:
                raise blocked
            try:
                result = await fetch_work_page(query, page, self._transport, byte_limit,
                                               api_key=self._api_key, clock=self._clock)
            except RetrievalError as error:
                self._last_checked = self._clock()
                self._message, self._until = error.message, None
                if error.code in ('openalex_budget_exhausted', 'openalex_rate_limited'):
                    self._state = 'budget_exhausted' if error.code == 'openalex_budget_exhausted' else 'rate_limited'
                    recovery = (error.diagnostics or {}).get('resets_at')
                    if recovery is not None:
                        self._until = datetime.fromisoformat(recovery.replace('Z', '+00:00')).timestamp()
                else:
                    self._state = 'unavailable'
                raise
            self._state, self._message, self._until = 'ready', '最近一次文献库请求成功；后续可用性以实际请求为准。', None
            self._last_checked = self._clock()
            return result
