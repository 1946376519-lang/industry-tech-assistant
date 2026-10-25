"""Acceptance-only raw HTTP transport. No settings, credentials, or server startup.

Only the approved Flash profile can cross this boundary. Reservations are durable
before send; unknown outcomes retain their full reserve. Prices are conservative
upper estimates, not provider invoices. Never retries or resets a prior ledger.
"""
import asyncio
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import threading
import time
import uuid

import httpx

from evals.budget import _strict_json, _usage

URL='https://api.deepseek.com/chat/completions'
MAX_REQUEST=120000
MAX_RESPONSE=2*1024*1024
IDENTIFIER=re.compile(r'[A-Za-z0-9_.:-]{1,100}\Z')
ERRORS={'network_error','timeout','http_error','invalid_response','invalid_usage','response_limit','interrupted','usage_overshoot',None}

class GuardRefusal(Exception):
    """Safe failure suitable for an application HTTP 422 handler."""
    def __init__(self, code='refused'):
        allowed={'refused','profile','body_limit','arming','duplicate','attempt_limit','budget_limit','halted','lock','ledger','persistence','closed','usage_overshoot','response_limit'}
        self.code='budget_guard_'+(code if code in allowed else 'refused')
        self.message='本次请求被预算保护拒绝，未继续发送；请核对本地受保护账本与已批准阶段。'
        super().__init__(self.code)

def now(): return datetime.now(timezone.utc).isoformat().replace('+00:00','Z')
def sha(raw): return hashlib.sha256(raw).hexdigest()
def integer(value): return type(value) is int and value>=0
def contains(value, expected):
    if isinstance(value,dict): return any(contains(v,expected) for v in value.values())
    if isinstance(value,list): return any(contains(v,expected) for v in value)
    return type(value) is str and value==expected

class GuardedFlashTransport(httpx.AsyncBaseTransport):
    def __init__(self, output_dir, transport=None, max_attempts=7, budget_microcny=2_000_000):
        if type(max_attempts) is not int or not 1<=max_attempts<=7 or type(budget_microcny) is not int or not 1<=budget_microcny<=2_000_000:
            raise GuardRefusal('budget_limit')
        self._dir=Path(output_dir);self._dir.mkdir(parents=True,exist_ok=True)
        self._ledger=self._dir/'ledger.json';self._lock=self._dir/'guard.lock'
        self._owner=uuid.uuid4().hex;self._mutex=threading.Lock();self._closed=False;self._inflight=0;self._last_digest=None
        self._transport=transport
        try:
            with self._lock.open('x',encoding='utf8') as stream:
                json.dump(dict(owner=self._owner,pid=os.getpid(),created_at=now()),stream);stream.flush();os.fsync(stream.fileno())
        except OSError: raise GuardRefusal('lock') from None
        try:
            if self._ledger.exists():
                raw=self._ledger.read_bytes();self._state=_strict_json(raw.decode('utf8'));self._validate_state()
                history=sorted((self._dir/'ledger-history').glob('*.json'))
                if not history or history[-1].read_bytes()!=raw: raise GuardRefusal('ledger')
                self._last_digest=sha(raw)
                self._state['max_attempts']=min(max_attempts,self._state['max_attempts'])
                self._state['budget_microcny']=min(budget_microcny,self._state['budget_microcny'])
                if len(self._state['records'])>self._state['max_attempts'] or sum(r['charge_microcny'] for r in self._state['records'])>self._state['budget_microcny']:
                    self._state['halted']=True
            else:
                if any(p.name not in {'guard.lock','active-stage.json'} or not p.is_file() for p in self._dir.iterdir()): raise GuardRefusal('ledger')
                self._state=dict(schema_version='guarded-live-acceptance/1.0',ledger_id=uuid.uuid4().hex,revision=-1,
                    created_at=now(),max_attempts=max_attempts,budget_microcny=budget_microcny,
                    pricing=dict(input_microcny_per_token=2,output_microcny_per_token=8,checked_on='2026-10-25',
                        source='https://api-docs.deepseek.com/quick_start/pricing',basis='conservative_upper_estimate'),halted=False,records=[])
            self._write()
        except BaseException:
            if self._owns_lock(): self._lock.unlink(missing_ok=True)
            raise
        if self._transport is None: self._transport=httpx.AsyncHTTPTransport(retries=0,trust_env=False)

    def _owns_lock(self):
        try: return _strict_json(self._lock.read_text(encoding='utf8')).get('owner')==self._owner
        except (OSError,ValueError,AttributeError): return False

    def _validate_state(self):
        try:
            state=self._state
            if state['schema_version']!='guarded-live-acceptance/1.0' or not re.fullmatch('[0-9a-f]{32}',state['ledger_id']): raise ValueError()
            if not integer(state['revision']) or type(state['max_attempts']) is not int or not 1<=state['max_attempts']<=7: raise ValueError()
            if type(state['budget_microcny']) is not int or not 1<=state['budget_microcny']<=2_000_000 or type(state['halted']) is not bool: raise ValueError()
            if state['pricing']!=dict(input_microcny_per_token=2,output_microcny_per_token=8,checked_on='2026-10-25',source='https://api-docs.deepseek.com/quick_start/pricing',basis='conservative_upper_estimate'): raise ValueError()
            records=state['records'];stages=set();hashes=set()
            if not isinstance(records,list) or len(records)>7: raise ValueError()
            for row in records:
                if not IDENTIFIER.fullmatch(row['stage']) or row['stage'] in stages or row['body_sha256'] in hashes: raise ValueError()
                stages.add(row['stage']);hashes.add(row['body_sha256'])
                if not re.fullmatch('[0-9a-f]{64}',row['body_sha256']) or not re.fullmatch('[0-9a-f]{32}',row['request_id']): raise ValueError()
                if not integer(row['request_bytes']) or not 1<=row['request_bytes']<=MAX_REQUEST: raise ValueError()
                reserve=(row['request_bytes']+1024)*2+4096*8
                if row['reserved_microcny']!=reserve or not integer(row['charge_microcny']) or row['error'] not in ERRORS: raise ValueError()
                if row['status'] in ('reserved','unknown'):
                    if row['usage'] is not None or row['charge_microcny']!=reserve: raise ValueError()
                    if row['error']=='usage_overshoot' and not state['halted']: raise ValueError()
                elif row['status'] in ('settled','halted'):
                    usage=_usage(row['usage'])
                    if usage is None: raise ValueError()
                    cost=usage['prompt_tokens']*2+usage['completion_tokens']*8
                    overshot=usage['prompt_tokens']>row['request_bytes']+1024 or usage['completion_tokens']>4096 or cost>reserve
                    if row['status']!=('halted' if overshot else 'settled') or row['charge_microcny']!=(max(reserve,cost) if overshot else cost): raise ValueError()
                    if overshot and not state['halted']: raise ValueError()
                else: raise ValueError()
                request=self._dir/'requests'/(row['request_id']+'.json')
                if not request.is_file() or sha(request.read_bytes())!=row['body_sha256']: raise ValueError()
        except (KeyError,ValueError,TypeError,OSError,AttributeError): raise GuardRefusal('ledger') from None

    def _write_file(self,path,raw):
        with path.open('xb') as stream: stream.write(raw);stream.flush();os.fsync(stream.fileno())

    def _write(self):
        if not self._owns_lock(): raise GuardRefusal('lock')
        temporary=self._dir/('.ledger-'+uuid.uuid4().hex+'.tmp')
        try:
            if self._last_digest is not None and (not self._ledger.exists() or sha(self._ledger.read_bytes())!=self._last_digest): raise OSError()
            self._state['revision']+=1
            raw=json.dumps(self._state,ensure_ascii=False,separators=(',',':'),sort_keys=True,allow_nan=False).encode('utf8')
            history=self._dir/'ledger-history';history.mkdir(exist_ok=True)
            self._write_file(history/f'{self._state["revision"]:06d}-{self._owner}.json',raw)
            self._write_file(temporary,raw);os.replace(temporary,self._ledger);self._last_digest=sha(raw)
        except (OSError,ValueError,TypeError):
            self._state['halted']=True;raise GuardRefusal('persistence') from None
        finally: temporary.unlink(missing_ok=True)

    def snapshot(self):
        with self._mutex:
            return dict(deepcopy(self._state),attempts=len(self._state['records']),charged_microcny=sum(r['charge_microcny'] for r in self._state['records']))

    def _preflight(self,request,raw):
        if request.method!='POST' or str(request.url)!=URL: raise GuardRefusal('profile')
        if not raw or len(raw)>MAX_REQUEST: raise GuardRefusal('body_limit')
        try:
            payload=_strict_json(raw.decode('utf8'))
            if set(payload)!={'model','messages','response_format','thinking','max_tokens'} or payload['model']!='deepseek-flash' or payload['response_format']!={'type':'json_object'} or payload['thinking']!={'type':'disabled'} or type(payload['max_tokens']) is not int or payload['max_tokens']!=4096: raise ValueError()
            messages=payload['messages']
            if not isinstance(messages,list) or len(messages)!=2: raise ValueError()
            for value,role in zip(messages,('system','user')):
                if set(value)!={'role','content'} or value['role']!=role or not isinstance(value['content'],str) or not value['content'].strip(): raise ValueError()
            user=_strict_json(messages[1]['content'])
            if not isinstance(user,dict): raise ValueError()
        except (ValueError,UnicodeError,TypeError,KeyError,RecursionError): raise GuardRefusal('profile') from None
        try:
            path=self._dir/'active-stage.json'
            if path.stat().st_size>4096: raise ValueError()
            arm=_strict_json(path.read_text(encoding='utf8'))
            if set(arm)-{'stage','kind','source_id'} or not IDENTIFIER.fullmatch(arm['stage']): raise ValueError()
            if arm['kind']=='analysis':
                if not isinstance(arm.get('source_id'),str) or not arm['source_id'].strip() or not contains(user,arm['source_id']): raise ValueError()
            elif arm['kind']=='route':
                if not isinstance(user.get('references'),list) or not user['references'] or not isinstance(user.get('readings'),list) or not user['readings']: raise ValueError()
            else: raise ValueError()
        except (OSError,ValueError,KeyError,TypeError,RecursionError): raise GuardRefusal('arming') from None
        return arm

    async def handle_async_request(self,request):
        raw=bytearray()
        async for chunk in request.stream:
            raw.extend(chunk)
            if len(raw)>MAX_REQUEST: raise GuardRefusal('body_limit')
        raw=bytes(raw);arm=self._preflight(request,raw);body_hash=sha(raw)
        with self._mutex:
            if self._closed: raise GuardRefusal('closed')
            if self._state['halted']: raise GuardRefusal('halted')
            records=self._state['records']
            if any(row['stage']==arm['stage'] or row['body_sha256']==body_hash for row in records): raise GuardRefusal('duplicate')
            if len(records)>=self._state['max_attempts']: raise GuardRefusal('attempt_limit')
            reserve=(len(raw)+1024)*2+4096*8
            if sum(r['charge_microcny'] for r in records)+reserve>self._state['budget_microcny']: raise GuardRefusal('budget_limit')
            request_id=uuid.uuid4().hex;folder=self._dir/'requests';folder.mkdir(exist_ok=True)
            try: self._write_file(folder/(request_id+'.json'),raw)
            except OSError: raise GuardRefusal('persistence') from None
            record=dict(request_id=request_id,stage=arm['stage'],kind=arm['kind'],source_id=arm.get('source_id'),
                body_sha256=body_hash,request_bytes=len(raw),reserved_microcny=reserve,charge_microcny=reserve,
                created_at=now(),status='reserved',error=None,usage=None,http_status=None,elapsed_ms=None)
            records.append(record);self._write();self._inflight+=1
        response=None;content=bytearray();usage=None;error=None;status=None;started=time.perf_counter();interrupted=False
        try:
            async with asyncio.timeout(60):
                forwarded=httpx.Request(request.method,request.url,headers=request.headers,content=raw,extensions=request.extensions)
                response=await self._transport.handle_async_request(forwarded);status=response.status_code
                if status==200:
                    async for chunk in response.aiter_bytes():
                        if len(content)+len(chunk)>MAX_RESPONSE: error='response_limit';break
                        content.extend(chunk)
                else: error='http_error'
                await response.aclose()
            if status==200 and error is None:
                folder=self._dir/'responses';folder.mkdir(exist_ok=True)
                self._write_file(folder/(request_id+'.json'),bytes(content))
                try:
                    envelope=_strict_json(bytes(content).decode('utf8'))
                    if not isinstance(envelope,dict): raise ValueError()
                    raw_usage=envelope.get('usage');usage=_usage(raw_usage)
                    if usage is None:
                        error='invalid_usage'
                        if isinstance(raw_usage,dict) and any(integer(raw_usage.get(key)) and raw_usage[key]>bound
                                for key,bound in (('prompt_tokens',len(raw)+1024),('completion_tokens',4096))):
                            error='usage_overshoot'
                except (ValueError,UnicodeError,TypeError,RecursionError): error='invalid_response'
        except (httpx.TimeoutException,TimeoutError): error='timeout'
        except asyncio.CancelledError: error='interrupted';interrupted=True
        except Exception: error='network_error'
        finally:
            if response is not None:
                try: await response.aclose()
                except Exception: pass
            with self._mutex:
                self._inflight-=1
                if usage is not None:
                    cost=usage['prompt_tokens']*2+usage['completion_tokens']*8
                    overshot=usage['prompt_tokens']>len(raw)+1024 or usage['completion_tokens']>4096 or cost>reserve
                    if overshot: self._state['halted']=True;error='usage_overshoot'
                    record.update(usage=usage,status='halted' if overshot else 'settled',charge_microcny=max(cost,reserve) if overshot else cost)
                else:
                    record['status']='unknown'
                    if error=='usage_overshoot': self._state['halted']=True
                record.update(error=error,http_status=status,elapsed_ms=round((time.perf_counter()-started)*1000,3));self._write()
        if interrupted: raise asyncio.CancelledError()
        if error in ('usage_overshoot','response_limit'): raise GuardRefusal(error)
        if error in ('network_error','timeout','http_error','invalid_response'):
            return httpx.Response(504 if error=='timeout' else status if error=='http_error' else 502,
                json={'error':{'code':'guard_'+error,'message':'受保护请求未取得可采用响应；调用额度已记录。'}},request=request)
        return httpx.Response(status or 502,content=bytes(content),headers={'content-type':'application/json'},request=request)

    async def aclose(self):
        """Application clients share this transport; their context exits must not reset it."""

    async def close(self):
        with self._mutex:
            if self._closed: return
            if self._inflight: raise GuardRefusal('lock')
            self._closed=True
        try: await self._transport.aclose()
        finally:
            if self._owns_lock(): self._lock.unlink(missing_ok=True)
