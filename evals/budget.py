"""Evaluation-only HTTP clients with shared, durable, conservative accounting.

No settings or environment files are loaded here. A caller must explicitly supply
credentials for live calls or inject a MockTransport for offline checks. Monetary
arithmetic uses integer micro-CNY. Costs are upper estimates, not provider bills.
"""
from __future__ import annotations

import asyncio
import copy
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_FLOOR
import json
import math
import os
from pathlib import Path
import re
import threading
import uuid

import httpx


class BudgetError(ValueError):
    """A safe preflight/persistence refusal; its message contains no provider data."""


_PROFILES = {
    "deepseek": {"provider": "deepseek", "model": "deepseek-flash",
        "url": "https://api.deepseek.com/chat/completions", "input_rate": 2,
        "output_rate": 8, "max_output_tokens": 4096, "timeout": 60},
    "moonshot": {"provider": "moonshot", "model": "kimi-k3",
        "url": "https://api.moonshot.cn/v1/chat/completions", "input_rate": 40,
        "output_rate": 100, "max_output_tokens": 12288, "timeout": 180},
}
_IDENTIFIER = re.compile(r"[A-Za-z0-9_.:-]{1,200}\Z")
_ERRORS = {None, "http_error", "network_error", "timeout", "invalid_response",
           "invalid_usage", "usage_exceeds_reservation", "interrupted",
           "provider_auth", "insufficient_balance", "rate_limited"}
_UNPAID_ARTIFACTS = {"cases.json", "preparation.json", "official-pricing.html",
                    "offline-public.json", "source-requests.json"}


def _strict_json(text):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result

    def finite(value):
        raise ValueError("nonfinite JSON number")

    def decimal_float(value):
        parsed = float(value)
        if not math.isfinite(parsed):
            raise ValueError("nonfinite JSON number")
        return parsed

    return json.loads(text, object_pairs_hook=unique, parse_constant=finite, parse_float=decimal_float)


def _integer(value):
    return type(value) is int and value >= 0


def _usage(value):
    if not isinstance(value, dict):
        return None
    names = ("prompt_tokens", "completion_tokens", "total_tokens")
    # Even absurd but syntactically valid provider integers must remain safe to
    # persist and report. These values already exceed either provider's bounds.
    if not all(_integer(value.get(name)) and value[name] <= 1_000_000_000 for name in names):
        return None
    if value["total_tokens"] != value["prompt_tokens"] + value["completion_tokens"]:
        return None
    result = {name: value[name] for name in names}
    details = value.get("completion_tokens_details")
    reasoning = value.get("reasoning_tokens")
    if isinstance(details, dict) and "reasoning_tokens" in details:
        reasoning = details["reasoning_tokens"]
    if reasoning is not None:
        if not _integer(reasoning) or reasoning > value["completion_tokens"]:
            return None
        result["reasoning_tokens"] = reasoning
    return result


def _now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class BudgetedFlashClient:
    """Flash generation, optionally independent Kimi judging, under one ledger.

    Defaults preserve the Flash-only ¥5 mode. Explicit Moonshot credentials or an
    injected judge transport enable Kimi K3 for the judge stage. All modes share
    the hard approved ceilings of 20 attempts and ¥20. No automatic retries occur.
    """

    def __init__(self, output_dir, api_key=None, transport=None, max_calls=20,
                 budget_cny=5, moonshot_api_key=None, judge_transport=None,
                 judge_model="kimi-k3"):
        if type(max_calls) is not int or not 1 <= max_calls <= 20:
            raise BudgetError("max_calls must be between 1 and 20")
        try:
            money = Decimal(str(budget_cny))
            if not money.is_finite() or not Decimal(0) < money <= Decimal(20):
                raise InvalidOperation
            budget_micro = int((money * 1_000_000).to_integral_value(rounding=ROUND_FLOOR))
            if budget_micro <= 0:
                raise InvalidOperation
        except (InvalidOperation, ValueError, TypeError):
            raise BudgetError("budget must be positive and no greater than 20 CNY") from None
        if judge_model != "kimi-k3":
            raise BudgetError("judge model must be kimi-k3")
        if not api_key and not isinstance(transport, httpx.MockTransport):
            raise BudgetError("an explicit DeepSeek API key is required for live calls")
        enabled = moonshot_api_key is not None or judge_transport is not None
        if enabled and not moonshot_api_key and not isinstance(judge_transport, httpx.MockTransport):
            raise BudgetError("an explicit Moonshot API key is required for live judge calls")
        for key in (api_key, moonshot_api_key):
            if key is not None and (not isinstance(key, str) or not key.strip() or "\n" in key or "\r" in key):
                raise BudgetError("invalid explicit API key")
        self._keys = {"deepseek": api_key, "moonshot": moonshot_api_key}
        self._transports = {"deepseek": transport, "moonshot": judge_transport}
        self._judge_provider = "moonshot" if enabled else "deepseek"
        self._mutex = threading.Lock()
        self._closed = False
        self._inflight = 0
        self._owner = uuid.uuid4().hex
        self._output = Path(output_dir)
        self._output.mkdir(parents=True, exist_ok=True)
        self._ledger_path = self._output / "budget-ledger.json"
        self._lock_path = self._output / "budget-ledger.lock"
        try:
            with self._lock_path.open("x", encoding="utf-8") as stream:
                json.dump({"owner": self._owner, "pid": os.getpid(), "created_at": _now()}, stream)
                stream.flush()
                os.fsync(stream.fileno())
        except FileExistsError:
            raise BudgetError("budget ledger lock already exists; inspect the interrupted run") from None
        except OSError:
            raise BudgetError("budget ledger lock could not be created") from None
        try:
            if self._ledger_path.exists():
                self._state = self._read_ledger()
                # Lower limits may tighten an old run; reopening never raises them.
                self._state["max_calls"] = min(self._state["max_calls"], max_calls)
                self._state["budget_microcny"] = min(self._state["budget_microcny"], budget_micro)
                self._write_ledger()
            else:
                if any(path != self._lock_path and (not path.is_file() or path.name not in _UNPAID_ARTIFACTS)
                       for path in self._output.iterdir()):
                    raise BudgetError("missing budget ledger in a nonempty output folder")
                self._state = {"schema_version": 1, "created_at": _now(), "max_calls": max_calls,
                    "budget_microcny": budget_micro, "judge_provider": self._judge_provider,
                    "rates_checked_on": "2026-10-21", "cost_basis": "conservative_upper_estimate",
                    "halted": False, "records": []}
                self._write_ledger()
        except BaseException:
            self.close()
            raise

    @property
    def ledger(self):
        return self.snapshot()

    def snapshot(self):
        with self._mutex:
            return self._snapshot_unlocked()

    def _snapshot_unlocked(self):
        state = copy.deepcopy(self._state)
        state["calls"] = len(state["records"])
        state["budget_cny"] = state["budget_microcny"] / 1_000_000
        state["charged_upper_cny"] = sum(x["charge_microcny"] for x in state["records"]) / 1_000_000
        return state

    def _owns_lock(self):
        try:
            return _strict_json(self._lock_path.read_text(encoding="utf-8")).get("owner") == self._owner
        except (OSError, ValueError, AttributeError):
            return False

    def _write_ledger(self):
        if not self._owns_lock():
            raise BudgetError("budget ledger lock ownership was lost")
        temporary = self._output / (".budget-ledger-" + uuid.uuid4().hex + ".tmp")
        try:
            encoded = json.dumps(self._snapshot_unlocked(), ensure_ascii=False, allow_nan=False,
                                 separators=(",", ":"), sort_keys=True).encode("utf-8")
            with temporary.open("xb") as stream:
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self._ledger_path)
        except (OSError, ValueError, TypeError):
            self._state["halted"] = True
            raise BudgetError("budget ledger persistence failed; no subsequent calls allowed") from None
        finally:
            temporary.unlink(missing_ok=True)

    def _read_ledger(self):
        try:
            state = _strict_json(self._ledger_path.read_text(encoding="utf-8"))
            if not isinstance(state, dict) or state.get("schema_version") != 1:
                raise ValueError
            if state.get("judge_provider") != self._judge_provider:
                raise ValueError
            if type(state.get("max_calls")) is not int or not 1 <= state["max_calls"] <= 20:
                raise ValueError
            if not _integer(state.get("budget_microcny")) or not 0 < state["budget_microcny"] <= 20_000_000:
                raise ValueError
            if type(state.get("halted")) is not bool or not isinstance(state.get("records"), list):
                raise ValueError
            if len(state["records"]) > 20:
                raise ValueError
            identities, request_ids = set(), set()
            halted = state["halted"]
            for record in state["records"]:
                identity = (record["task_id"], record["stage"])
                if not _IDENTIFIER.fullmatch(record["task_id"]) or record["stage"] not in {"generate", "judge"}:
                    raise ValueError
                if identity in identities or record["request_id"] in request_ids:
                    raise ValueError
                identities.add(identity)
                request_ids.add(record["request_id"])
                if not re.fullmatch(r"[0-9a-f]{32}", record["request_id"]):
                    raise ValueError
                provider = "deepseek" if record["stage"] == "generate" else self._judge_provider
                profile = _PROFILES[provider]
                if any(record.get(name) != profile[name] for name in ("provider", "model", "input_rate", "output_rate", "max_output_tokens")):
                    raise ValueError
                allowance = record["input_token_allowance"]
                if not _integer(allowance) or not 256 <= allowance <= 80256:
                    raise ValueError
                reserved = allowance * profile["input_rate"] + profile["max_output_tokens"] * profile["output_rate"]
                if record.get("reserved_microcny") != reserved or not _integer(record.get("charge_microcny")):
                    raise ValueError
                if record.get("error") not in _ERRORS:
                    raise ValueError
                status = record.get("status")
                if status in {"reserved", "uncertain"}:
                    if record.get("usage") is not None or record["charge_microcny"] != reserved:
                        raise ValueError
                    halted = halted or record.get("error") == "usage_exceeds_reservation"
                elif status in {"settled", "halted"}:
                    usage = _usage(record.get("usage"))
                    if usage is None:
                        raise ValueError
                    actual = usage["prompt_tokens"] * profile["input_rate"] + usage["completion_tokens"] * profile["output_rate"]
                    exceeded = (usage["prompt_tokens"] > allowance or usage["completion_tokens"] > profile["max_output_tokens"] or actual >= reserved)
                    if exceeded != (status == "halted") or record["charge_microcny"] != (max(reserved, actual) if exceeded else actual):
                        raise ValueError
                    halted = halted or exceeded
                else:
                    raise ValueError
            total = sum(record["charge_microcny"] for record in state["records"])
            if state.get("calls") != len(state["records"]) or state.get("charged_upper_cny") != total / 1_000_000:
                raise ValueError
            if state.get("budget_cny") != state["budget_microcny"] / 1_000_000:
                raise ValueError
            state["halted"] = halted
            return state
        except (OSError, UnicodeError, ValueError, TypeError, KeyError, AttributeError):
            raise BudgetError("existing budget ledger is invalid; accounting was not reset") from None

    def close(self):
        with self._mutex:
            if self._closed:
                return
            if self._inflight:
                raise BudgetError("cannot close budget ledger with active calls")
            if self._owns_lock():
                self._lock_path.unlink(missing_ok=True)
            self._closed = True

    def _reserve(self, body, task_id, stage, profile):
        with self._mutex:
            if self._closed:
                raise BudgetError("budget client is closed")
            if self._state["halted"]:
                raise BudgetError("budget client is halted")
            if not self._owns_lock():
                raise BudgetError("budget ledger lock ownership was lost")
            records = self._state["records"]
            if any(x["task_id"] == task_id and x["stage"] == stage for x in records):
                raise BudgetError("duplicate task stage already consumed an attempt")
            if len(records) >= self._state["max_calls"]:
                raise BudgetError("model call attempt limit reached")
            allowance = len(body) + 256
            reserved = allowance * profile["input_rate"] + profile["max_output_tokens"] * profile["output_rate"]
            if sum(x["charge_microcny"] for x in records) + reserved > self._state["budget_microcny"]:
                raise BudgetError("budget cannot cover conservative request reservation")
            record = {"request_id": uuid.uuid4().hex, "task_id": task_id, "stage": stage,
                "created_at": _now(), "status": "reserved", "error": None, "usage": None,
                "input_token_allowance": allowance, "reserved_microcny": reserved, "charge_microcny": reserved,
                **{name: profile[name] for name in ("provider", "model", "input_rate", "output_rate", "max_output_tokens")}}
            records.append(record)
            self._write_ledger()
            self._inflight += 1
            return record

    async def call(self, messages, *, task_id, stage):
        if not isinstance(task_id, str) or not _IDENTIFIER.fullmatch(task_id):
            raise BudgetError("task_id must be a short stable public identifier")
        if not isinstance(stage, str) or stage not in {"generate", "judge"}:
            raise BudgetError("stage must be generate or judge")
        if not isinstance(messages, list) or not messages:
            raise BudgetError("messages must be a nonempty list")
        if not all(isinstance(message, dict) and set(message) == {"role", "content"}
                   and isinstance(message["role"], str)
                   and message["role"] in {"system", "user", "assistant"}
                   and isinstance(message["content"], str) for message in messages):
            raise BudgetError("messages must contain text roles and content only")
        provider = "deepseek" if stage == "generate" else self._judge_provider
        profile = _PROFILES[provider]
        payload = {"model": profile["model"], "messages": messages, "response_format": {"type": "json_object"}}
        if provider == "deepseek":
            payload.update(thinking={"type": "disabled"}, max_tokens=4096)
        else:
            payload.update(reasoning_effort="max", max_completion_tokens=12288)
        try:
            body = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        except (ValueError, UnicodeError, TypeError):
            raise BudgetError("messages cannot be encoded safely") from None
        if len(body) > 80000:
            raise BudgetError("serialized request body exceeds 80000 UTF-8 bytes")
        record = self._reserve(body, task_id, stage, profile)
        error, usage, parsed, response_model = None, None, None, None
        try:
            headers = {"Content-Type": "application/json"}
            if self._keys[provider]:
                headers["Authorization"] = "Bearer " + self._keys[provider]
            raw = bytearray()
            # httpx's timeout bounds individual I/O waits. This additionally
            # bounds the full HTTP exchange, including a slow/dripping stream.
            async with asyncio.timeout(profile["timeout"]):
                async with httpx.AsyncClient(transport=self._transports[provider], trust_env=False,
                        follow_redirects=False, timeout=httpx.Timeout(profile["timeout"])) as client:
                    async with client.stream("POST", profile["url"], content=body, headers=headers) as response:
                        status_code = response.status_code
                        if status_code == 200:
                            async for chunk in response.aiter_bytes(chunk_size=16384):
                                if len(raw) + len(chunk) > 256000:
                                    error = "invalid_response"
                                    break
                                raw.extend(chunk)
            if status_code != 200:
                error = {401: "provider_auth", 403: "provider_auth", 402: "insufficient_balance",
                         429: "rate_limited"}.get(status_code, "http_error")
            elif error is None:
                try:
                    envelope = _strict_json(raw.decode("utf-8"))
                    if not isinstance(envelope, dict):
                        raise ValueError
                except (ValueError, UnicodeError):
                    error = "invalid_response"
                else:
                    identity = envelope.get('model')
                    if isinstance(identity, str) and re.fullmatch(r'[A-Za-z0-9_./:-]{1,200}', identity):
                        response_model = identity
                    raw_usage = envelope.get("usage")
                    usage = _usage(raw_usage)
                    if usage is None:
                        error = "invalid_usage"
                        if isinstance(raw_usage, dict) and any(
                                _integer(raw_usage.get(name)) and raw_usage[name] > bound
                                for name, bound in (("prompt_tokens", record["input_token_allowance"]),
                                                    ("completion_tokens", profile["max_output_tokens"]))):
                            error = "usage_exceeds_reservation"
                    else:
                        try:
                            choices = envelope["choices"]
                            if not isinstance(choices, list) or len(choices) != 1:
                                raise ValueError
                            choice = choices[0]
                            if choice["finish_reason"] != "stop":
                                raise ValueError
                            content = choice["message"]["content"]
                            if not isinstance(content, str):
                                raise ValueError
                            parsed = _strict_json(content)
                            if not isinstance(parsed, dict):
                                raise ValueError
                        except (KeyError, TypeError, ValueError):
                            error, parsed = "invalid_response", None
        except (httpx.TimeoutException, TimeoutError):
            error = "timeout"
        except httpx.RequestError:
            error = "network_error"
        except Exception:
            # Transport/decoder exceptions may embed request headers or provider
            # bodies. Preserve the reservation and expose only this safe code.
            error = "network_error"
        except BaseException:
            with self._mutex:
                record.update(status="uncertain", error="interrupted")
                self._inflight -= 1
                self._write_ledger()
            raise
        with self._mutex:
            self._inflight -= 1
            if usage is not None:
                actual = usage["prompt_tokens"] * profile["input_rate"] + usage["completion_tokens"] * profile["output_rate"]
                exceeded = (usage["prompt_tokens"] > record["input_token_allowance"]
                            or usage["completion_tokens"] > profile["max_output_tokens"]
                            or actual >= record["reserved_microcny"])
                if exceeded:
                    self._state["halted"] = True
                    error, parsed = "usage_exceeds_reservation", None
                record.update(usage=usage, status="halted" if exceeded else "settled",
                              charge_microcny=max(actual, record["reserved_microcny"]) if exceeded else actual)
            else:
                record["status"] = "uncertain"
                if error == "usage_exceeds_reservation":
                    self._state["halted"] = True
            record["error"] = error
            self._write_ledger()
        return {"request_id": record["request_id"], "ok": error is None, "payload": parsed,
                "error": error, "usage": usage, "cost_cny": record["charge_microcny"] / 1_000_000,
                "provider_response_model": response_model}
