import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def transport_with_calls(status=200):
    calls = []

    def handler(request):
        calls.append(request)
        content = {"problem": "减少噪声", "goals": [], "contexts": [], "existing_conditions": [], "constraints": [], "open_questions": []}
        return httpx.Response(status, json={"choices": [{"message": {"content": json.dumps(content)}, "finish_reason": "stop"}]})

    return httpx.MockTransport(handler), calls


@pytest.mark.parametrize("body", [{"text": ""}, {"text": "  \n"}, {"text": 123}, {}, {"text": "甲" * 6001}])
def test_invalid_input_never_calls_provider(body):
    transport, calls = transport_with_calls()
    with TestClient(create_app(Settings(api_key="test-only-key"), transport)) as client:
        response = client.post("/api/demand-cards", json=body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_input"
    assert "甲甲甲" not in response.text
    assert calls == []


def test_exact_input_limit_accepts_6000_characters():
    transport, calls = transport_with_calls()
    with TestClient(create_app(Settings(api_key="test-only-key"), transport)) as client:
        response = client.post("/api/demand-cards", json={"text": "甲" * 6000})
    assert response.status_code == 200
    data = response.json()
    assert data["source_text"] == "甲" * 6000
    assert data["model"] == "deepseek-flash"
    assert data["model_draft"]["goals"] == []
    assert len(calls) == 1


def test_no_key_means_no_provider_call():
    transport, calls = transport_with_calls()
    with TestClient(create_app(Settings(), transport)) as client:
        response = client.post("/api/demand-cards", json={"text": "降低噪声"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "not_configured"
    assert calls == []


def test_api_provider_error_does_not_expose_credentials():
    def handler(request):
        return httpx.Response(401, text="test-only-key RAW_PROVIDER_ERROR")

    with TestClient(create_app(Settings(api_key="test-only-key"), httpx.MockTransport(handler))) as client:
        response = client.post("/api/demand-cards", json={"text": "降低噪声"})
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "provider_auth"
    assert "test-only-key" not in response.text
    assert "RAW_PROVIDER_ERROR" not in response.text
