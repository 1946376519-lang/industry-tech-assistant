"""Offline safety checks for the evaluation-only bounded Flash client."""
import asyncio
import importlib
import json

import httpx
import pytest


def module():
    try:
        return importlib.import_module("evals.budget")
    except ModuleNotFoundError:
        pytest.fail("The durable bounded evaluation client is not implemented")


def envelope(content='{"answer":"公开示例"}', usage=None, reason="stop"):
    return {"id": "mock-completion", "object": "chat.completion", "model": "deepseek-flash",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": content},
                         "finish_reason": reason}],
            "usage": usage if usage is not None else {
                "prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30}}


@pytest.fixture
def clients(tmp_path):
    opened = []

    def make(handler=None, folder=None, **kwargs):
        transport = httpx.MockTransport(handler or (lambda request: httpx.Response(200, json=envelope())))
        client = module().BudgetedFlashClient(folder or tmp_path, transport=transport, **kwargs)
        opened.append(client)
        return client

    yield make
    for client in opened:
        client.close()


def run(client, task_id="case-0-baseline", stage="generate", messages=None):
    return asyncio.run(client.call(messages or [{"role": "user", "content": "返回 JSON。"}],
                                   task_id=task_id, stage=stage))


def test_reservation_is_durable_before_exact_fixed_request_and_valid_usage_settles(clients, tmp_path):
    observed = []

    def handler(request):
        ledger = json.loads((tmp_path / "budget-ledger.json").read_text(encoding="utf-8"))
        observed.append((request, ledger))
        return httpx.Response(200, json=envelope())

    client = clients(handler, api_key="offline-only-secret")
    result = run(client)
    request, before = observed[0]
    body = json.loads(request.content)
    assert str(request.url) == "https://api.deepseek.com/chat/completions"
    assert body["model"] == "deepseek-flash" and body["max_tokens"] == 4096
    assert body["thinking"] == {"type": "disabled"}
    assert body["response_format"] == {"type": "json_object"}
    assert before["calls"] == 1 and before["records"][0]["status"] == "reserved"
    expected_reservation = ((len(request.content) + 256) * 2 + 4096 * 8) / 1_000_000
    assert before["charged_upper_cny"] == pytest.approx(expected_reservation)
    assert result["ok"] and result["payload"] == {"answer": "公开示例"}
    assert result["cost_cny"] == pytest.approx(0.00018)
    assert client.snapshot()["charged_upper_cny"] == pytest.approx(0.00018)
    durable = (tmp_path / "budget-ledger.json").read_text(encoding="utf-8")
    assert "offline-only-secret" not in durable and "公开示例" not in durable


def test_provider_model_identity_is_retained_separately_from_requested_model(clients):
    response=envelope();response['model']='provider-returned-flash-version'
    client=clients(lambda request:httpx.Response(200,json=response))
    result=run(client)
    assert result.get('provider_response_model')=='provider-returned-flash-version'
    assert client.snapshot()['records'][0]['model']=='deepseek-flash'


def test_twenty_attempt_limit_includes_http_failures_and_no_retry(clients):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(429, text="RAW_PROVIDER_SECRET")

    client = clients(handler)
    for index in range(20):
        result = run(client, task_id=f"case-{index}")
        assert not result["ok"] and result["error"] == "rate_limited"
    with pytest.raises(module().BudgetError, match="call"):
        run(client, task_id="twenty-first")
    assert len(seen) == 20 and client.snapshot()["calls"] == 20
    assert "RAW_PROVIDER_SECRET" not in json.dumps(client.snapshot())


def test_budget_refusal_precedes_http_and_attempt_count(clients):
    seen = []
    client = clients(lambda request: seen.append(request), budget_cny=0.01)
    with pytest.raises(module().BudgetError, match="budget"):
        run(client)
    assert not seen and client.snapshot()["calls"] == 0


@pytest.mark.parametrize("failure,code", [(httpx.ConnectError, "network_error"),
                                          (httpx.ReadTimeout, "timeout")])
def test_network_failures_keep_reservation_and_safe_error(clients, failure, code):
    def handler(request):
        raise failure("DO_NOT_PERSIST_RAW_OR_KEY", request=request)

    client = clients(handler)
    result = run(client)
    assert not result["ok"] and result["error"] == code
    assert result["usage"] is None and result["cost_cny"] > 0.032768
    assert client.snapshot()["charged_upper_cny"] == result["cost_cny"]
    assert "DO_NOT_PERSIST_RAW_OR_KEY" not in json.dumps([result, client.snapshot()])


@pytest.mark.parametrize("usage", [None, {}, {"prompt_tokens": -1, "completion_tokens": 20, "total_tokens": 19},
    {"prompt_tokens": True, "completion_tokens": 20, "total_tokens": 21},
    {"prompt_tokens": 10.0, "completion_tokens": 20, "total_tokens": 30},
    {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 31}])
def test_missing_or_invalid_usage_retains_full_reservation(clients, usage):
    response = envelope()
    response["usage"] = usage
    client = clients(lambda request: httpx.Response(200, json=response))
    result = run(client)
    assert not result["ok"] and result["error"] == "invalid_usage"
    assert result["usage"] is None and result["cost_cny"] > 0.032768
    assert client.snapshot()["records"][0]["status"] == "uncertain"


def test_cache_hit_tokens_are_charged_at_conservative_noncache_peak(clients):
    usage = {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30,
             "prompt_cache_hit_tokens": 10, "prompt_cache_miss_tokens": 0}
    client = clients(lambda request: httpx.Response(200, json=envelope(usage=usage)))
    assert run(client)["cost_cny"] == pytest.approx(0.00018)


@pytest.mark.parametrize("usage", [
    {"prompt_tokens": 1_000_000, "completion_tokens": 20, "total_tokens": 1_000_020},
    {"prompt_tokens": 10, "completion_tokens": 4097, "total_tokens": 4107}])
def test_usage_exceeding_reserved_bounds_blocks_all_subsequent_calls(clients, usage):
    client = clients(lambda request: httpx.Response(200, json=envelope(usage=usage)))
    result = run(client)
    assert result["error"] == "usage_exceeds_reservation" and not result["ok"]
    assert client.snapshot()["halted"]
    with pytest.raises(module().BudgetError, match="halt"):
        run(client, task_id="next")


@pytest.mark.parametrize("content,reason", [('{"a":1,"a":2}', "stop"), ('{"a":NaN}', "stop"), ('{"a":1e999}', "stop"),
    ('[]', "stop"), ('```json\n{}\n```', "stop"), ('{"valid":true}', "length")])
def test_invalid_content_is_rejected_but_valid_usage_is_settled(clients, content, reason):
    client = clients(lambda request: httpx.Response(200, json=envelope(content, reason=reason)))
    result = run(client)
    assert result["error"] == "invalid_response" and result["payload"] is None
    assert result["usage"]["total_tokens"] == 30 and result["cost_cny"] == pytest.approx(0.00018)


def test_outer_duplicate_json_keys_are_not_silently_accepted(clients):
    raw = json.dumps(envelope())[:-1] + ',"usage":{"prompt_tokens":0,"completion_tokens":0,"total_tokens":0}}'
    client = clients(lambda request: httpx.Response(200, content=raw))
    result = run(client)
    assert result["error"] == "invalid_response" and result["cost_cny"] > 0.032768


def test_redirect_is_not_followed_and_response_body_is_not_exposed(clients):
    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(307, headers={"Location": "https://attacker.invalid/"}, text="RAW_SECRET")

    client = clients(handler)
    result = run(client)
    assert result["error"] == "http_error" and len(seen) == 1
    assert "RAW_SECRET" not in json.dumps([result, client.snapshot()])


def test_restart_preserves_uncertain_charge_and_refuses_same_task_stage(clients, tmp_path):
    client = clients(lambda request: httpx.Response(500))
    first = run(client)
    client.close()
    resumed = clients()
    assert resumed.snapshot()["calls"] == 1
    assert resumed.snapshot()["charged_upper_cny"] == first["cost_cny"]
    with pytest.raises(module().BudgetError, match="duplicate"):
        run(resumed)
    assert run(resumed, stage="judge")["ok"]
    assert resumed.snapshot()["calls"] == 2


def test_lock_collision_and_replacement_lock_are_protected(clients, tmp_path):
    client = clients()
    with pytest.raises(module().BudgetError, match="lock"):
        clients()
    lock = tmp_path / "budget-ledger.lock"
    lock.write_text('{"owner":"replacement"}', encoding="utf-8")
    client.close()
    assert lock.exists()


def test_corrupt_existing_ledger_is_never_reset_or_overwritten(clients, tmp_path):
    path = tmp_path / "budget-ledger.json"
    path.write_text('{"calls":0,"calls":1}', encoding="utf-8")
    original = path.read_bytes()
    with pytest.raises(module().BudgetError, match="ledger"):
        clients()
    assert path.read_bytes() == original


def test_payload_byte_limit_prevents_any_http_or_reservation(clients):
    seen = []
    client = clients(lambda request: seen.append(request))
    with pytest.raises(module().BudgetError, match="80000"):
        run(client, messages=[{"role": "user", "content": "汉" * 27_000}])
    assert not seen and client.snapshot()["calls"] == 0


@pytest.mark.parametrize("kwargs", [{"max_calls": 21}, {"budget_cny": 20.01},
                                     {"max_calls": True}, {"budget_cny": float("nan")}])
def test_hard_approval_limits_cannot_be_raised(clients, kwargs):
    with pytest.raises(module().BudgetError):
        clients(**kwargs)


def test_reopen_cannot_raise_original_limits(clients):
    client = clients(max_calls=1, budget_cny=0.5)
    run(client)
    client.close()
    reopened = clients()
    assert reopened.snapshot()["max_calls"] == 1 and reopened.snapshot()["budget_cny"] == 0.5
    with pytest.raises(module().BudgetError):
        run(reopened, task_id="next")


def test_concurrent_calls_cannot_race_past_cap(clients):
    client = clients(max_calls=1)

    async def invoke():
        return await asyncio.gather(client.call([{"role":"user","content":"JSON"}], task_id="one", stage="generate"),
                                    client.call([{"role":"user","content":"JSON"}], task_id="two", stage="generate"),
                                    return_exceptions=True)

    results = asyncio.run(invoke())
    assert sum(isinstance(x, module().BudgetError) for x in results) == 1
    assert client.snapshot()["calls"] == 1


def test_live_client_requires_explicit_key_and_no_host_model_override(tmp_path):
    with pytest.raises(module().BudgetError, match="key"):
        module().BudgetedFlashClient(tmp_path)
    with pytest.raises(TypeError):
        module().BudgetedFlashClient(tmp_path, api_key="x", base_url="https://other.invalid")
    with pytest.raises(TypeError):
        module().BudgetedFlashClient(tmp_path, api_key="x", model="deepseek-pro")


def test_moonshot_judge_has_separate_credentials_and_exact_reasoning_contract(tmp_path):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=envelope())

    client = module().BudgetedFlashClient(tmp_path, api_key="flash-private-key",
        transport=httpx.MockTransport(handler), moonshot_api_key="moon-private-key",
        judge_transport=httpx.MockTransport(handler), budget_cny=20)
    try:
        assert run(client)["ok"]
        result = run(client, stage="judge")
        assert result["ok"] and result["cost_cny"] == pytest.approx(0.0024)
        flash, judge = seen
        assert str(judge.url) == "https://api.moonshot.cn/v1/chat/completions"
        assert flash.headers["authorization"] == "Bearer flash-private-key"
        assert judge.headers["authorization"] == "Bearer moon-private-key"
        body = json.loads(judge.content)
        assert body["model"] == "kimi-k3" and body["max_completion_tokens"] == 12288
        assert body["reasoning_effort"] == "max" and "thinking" not in body and "max_tokens" not in body
        assert judge.extensions["timeout"]["read"] == 180
        state = client.snapshot()
        assert state["calls"] == 2 and state["budget_cny"] == 20
        assert [x["provider"] for x in state["records"]] == ["deepseek", "moonshot"]
        assert [x["model"] for x in state["records"]] == ["deepseek-flash", "kimi-k3"]
        assert all(secret not in json.dumps(state) for secret in ("flash-private-key", "moon-private-key"))
    finally:
        client.close()


def test_shared_budget_keeps_moonshot_uncertainty_and_refuses_next_request(tmp_path):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(500, text="SECRET")

    options = dict(transport=httpx.MockTransport(handler), judge_transport=httpx.MockTransport(handler), budget_cny=1.5)
    client = module().BudgetedFlashClient(tmp_path, **options)
    result = run(client, stage="judge")
    assert result["error"] == "http_error" and result["cost_cny"] > 1.2288
    client.close()
    reopened = module().BudgetedFlashClient(tmp_path, **options)
    try:
        assert reopened.snapshot()["charged_upper_cny"] == result["cost_cny"]
        with pytest.raises(module().BudgetError, match="budget"):
            run(reopened, task_id="next", stage="judge")
        assert len(seen) == 1
    finally:
        reopened.close()


def test_moonshot_reasoning_text_is_never_used_as_answer(tmp_path):
    response = envelope(None)
    response["choices"][0]["message"]["reasoning_content"] = '{"fake":"reasoning"}'
    client = module().BudgetedFlashClient(tmp_path, transport=httpx.MockTransport(lambda r: httpx.Response(500)),
        judge_transport=httpx.MockTransport(lambda r: httpx.Response(200, json=response)), budget_cny=20)
    try:
        result = run(client, stage="judge")
        assert result["error"] == "invalid_response" and result["payload"] is None
        assert "reasoning" not in json.dumps(client.snapshot())
    finally:
        client.close()


def test_judge_model_cannot_be_substituted(tmp_path):
    with pytest.raises(module().BudgetError, match="model"):
        module().BudgetedFlashClient(tmp_path, transport=httpx.MockTransport(lambda r: None),
            judge_transport=httpx.MockTransport(lambda r: None), judge_model="other")


def test_missing_ledger_with_existing_run_artifact_is_never_silently_recreated(clients, tmp_path):
    (tmp_path / "results.json").write_text('{"results":[]}', encoding="utf-8")
    with pytest.raises(module().BudgetError, match="ledger"):
        clients()
    assert not (tmp_path / "budget-ledger.json").exists()


def test_failed_reservation_write_makes_no_http_request(clients, monkeypatch):
    seen = []
    client = clients(lambda request: seen.append(request))

    def fail(*args, **kwargs):
        raise OSError("private filesystem detail")

    monkeypatch.setattr(module().os, "replace", fail)
    with pytest.raises(module().BudgetError, match="ledger"):
        run(client)
    assert not seen


def test_only_known_unpaid_preflight_artifacts_may_precede_initial_ledger(clients, tmp_path):
    for name in ("cases.json", "preparation.json", "official-pricing.html", "offline-public.json", "source-requests.json"):
        (tmp_path / name).write_text("{}", encoding="utf-8")
    client = clients()
    assert client.snapshot()["calls"] == 0


@pytest.mark.parametrize("status,code", [(401, "provider_auth"), (403, "provider_auth"),
    (402, "insufficient_balance"), (429, "rate_limited"), (500, "http_error")])
def test_status_errors_have_stable_safe_codes_and_consume_attempt(clients, status, code):
    client = clients(lambda request: httpx.Response(status, text="DO_NOT_EXPOSE_KEY"))
    result = run(client)
    assert result["error"] == code and client.snapshot()["calls"] == 1
    assert "DO_NOT_EXPOSE_KEY" not in json.dumps([result, client.snapshot()])


def test_unexpected_transport_exception_is_sanitized_and_reservation_preserved(clients):
    def handler(request):
        raise RuntimeError("PRIVATE_SECRET")

    client = clients(handler)
    result = run(client)
    assert result["error"] == "network_error" and result["cost_cny"] > 0.032768
    assert "PRIVATE_SECRET" not in json.dumps([result, client.snapshot()])


def test_reopened_ledger_recomputes_and_rejects_understated_aggregate(clients, tmp_path):
    client = clients(lambda request: httpx.Response(500))
    run(client)
    client.close()
    ledger = tmp_path / "budget-ledger.json"
    state = json.loads(ledger.read_text(encoding="utf-8"))
    state["charged_upper_cny"] = 0
    ledger.write_text(json.dumps(state), encoding="utf-8")
    with pytest.raises(module().BudgetError, match="ledger"):
        clients()


def test_total_http_deadline_stops_transport_that_never_returns(clients, monkeypatch):
    async def handler(request):
        await asyncio.sleep(0.04)
        return httpx.Response(200, json=envelope())

    monkeypatch.setitem(module()._PROFILES["deepseek"], "timeout", 0.005)
    client = clients(handler)
    result = run(client)
    assert result["error"] == "timeout" and result["usage"] is None
    assert client.snapshot()["calls"] == 1 and result["cost_cny"] > 0.032768


def test_oversized_streamed_response_is_rejected_before_json_parse(clients):
    content = '{"large":"' + "x" * 260_000 + '"}'
    client = clients(lambda request: httpx.Response(200, json=envelope(content)))
    result = run(client)
    assert result["error"] == "invalid_response" and result["payload"] is None
    assert result["usage"] is None and result["cost_cny"] > 0.032768


def test_impossible_integer_usage_durably_halts_without_float_overflow(clients):
    enormous = 10 ** 1000
    usage = {"prompt_tokens": enormous, "completion_tokens": 1, "total_tokens": enormous + 1}
    client = clients(lambda request: httpx.Response(200, json=envelope(usage=usage)))
    result = run(client)
    assert result["error"] == "usage_exceeds_reservation" and client.snapshot()["halted"]
    client.close()
    resumed = clients()
    with pytest.raises(module().BudgetError, match="halt"):
        run(resumed, task_id="next")


@pytest.mark.parametrize("messages,stage", [([{"role": [], "content": "JSON"}], "generate"),
    ([{"role": "user", "content": "JSON"}], [])])
def test_unhashable_untrusted_input_is_a_safe_preflight_refusal(clients, messages, stage):
    client = clients()
    with pytest.raises(module().BudgetError):
        run(client, messages=messages, stage=stage)
    assert client.snapshot()["calls"] == 0
