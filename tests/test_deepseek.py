import asyncio
import copy
import json

import httpx
import pytest

from app.config import Settings
from app.deepseek import GenerationError, generate_card
from app.models import validate_model_draft

SOURCE = "降低设备噪声至60分贝以下，不更换主机。"


def draft():
    return {"problem": "降低设备噪声", "goals": [{"text": "60分贝以下", "source_quote": "60分贝以下"}],
            "contexts": [], "existing_conditions": [], "constraints": [{"text": "不更换主机", "source_quote": "不更换主机"}],
            "open_questions": ["使用环境是什么？"]}


def completion(content, reason="stop"):
    return {"id": "test-completion", "object": "chat.completion", "model": "provider-model-name",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": reason}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30}}


def test_success_preserves_user_conditions_and_request_contract():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=completion(json.dumps(draft(), ensure_ascii=False)))

    result = asyncio.run(generate_card(SOURCE, Settings(api_key="test-only-key"), httpx.MockTransport(handler)))
    assert result.source_text == SOURCE
    assert result.model == "deepseek-flash"
    assert result.model_draft.goals[0].text == "60分贝以下"
    assert result.model_draft.constraints[0].source_quote == "不更换主机"
    assert result.generated_at.endswith("Z")
    assert len(calls) == 1
    request = calls[0]
    assert str(request.url) == "https://api.deepseek.com/chat/completions"
    body = json.loads(request.content)
    assert body["model"] == "deepseek-flash"
    assert body["response_format"] == {"type": "json_object"}
    assert body["thinking"] == {"type": "disabled"}
    assert body["max_tokens"] == 4096
    assert body["messages"][-1]["content"] == SOURCE
    assert "JSON" in body["messages"][0]["content"]
    assert request.extensions["timeout"]["read"] == 60


@pytest.mark.parametrize("mutation", ["wrong_type", "missing_field", "extra_field", "invented_quote", "empty_quote", "blank_quote"])
def test_invalid_model_draft_is_rejected(mutation):
    data = copy.deepcopy(draft())
    if mutation == "wrong_type":
        data["problem"] = 123
    elif mutation == "missing_field":
        del data["constraints"]
    elif mutation == "extra_field":
        data["model"] = "invented"
    else:
        data["goals"][0]["source_quote"] = {"invented_quote": "不存在的条件", "empty_quote": "", "blank_quote": " "}[mutation]
    with pytest.raises(ValueError):
        validate_model_draft(data, SOURCE)


@pytest.mark.parametrize("payload", [
    completion(""), completion(None), completion("{"), completion("```json\n{}\n```"),
    completion(json.dumps(draft()), "length"), completion("[]"), {"choices": []},
    completion(json.dumps({**draft(), "goals": [{"text": "降噪", "source_quote": "虚构"}]})),
])
def test_invalid_response_is_never_adopted(payload):
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=payload))
    with pytest.raises(GenerationError) as error:
        asyncio.run(generate_card(SOURCE, Settings(api_key="test-only-key"), transport))
    assert error.value.code == "invalid_response"


@pytest.mark.parametrize("status,code,http_status", [(401, "provider_auth", 502), (402, "insufficient_balance", 502),
                                                    (429, "rate_limited", 429), (500, "invalid_response", 502)])
def test_provider_errors_are_sanitized_and_never_retried(status, code, http_status):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(status, text="RAW_PROVIDER_ERROR test-only-key")

    with pytest.raises(GenerationError) as error:
        asyncio.run(generate_card(SOURCE, Settings(api_key="test-only-key"), httpx.MockTransport(handler)))
    assert error.value.code == code
    assert error.value.status_code == http_status
    assert "test-only-key" not in str(error.value)
    assert "RAW_PROVIDER_ERROR" not in str(error.value)
    assert len(calls) == 1


@pytest.mark.parametrize("exception,code", [(httpx.ReadTimeout, "timeout"), (httpx.ConnectError, "network_error")])
def test_network_failure_is_sanitized(exception, code):
    def handler(request):
        raise exception("test-only-key RAW_PROVIDER_ERROR", request=request)

    with pytest.raises(GenerationError) as error:
        asyncio.run(generate_card(SOURCE, Settings(api_key="test-only-key"), httpx.MockTransport(handler)))
    assert error.value.code == code
    assert "test-only-key" not in str(error.value)
