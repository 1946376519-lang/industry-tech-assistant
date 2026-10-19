from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_page_and_assets_work_without_a_key():
    with TestClient(create_app(Settings())) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert "技术需求卡" in response.text
        for path in ("/static/styles.css", "/static/app.mjs", "/static/card-state.mjs"):
            asset = client.get(path)
            assert asset.status_code == 200
        assert "javascript" in client.get("/static/app.mjs").headers["content-type"]
        assert client.get("/healthz").json() == {"status": "ok"}


def test_config_status_only_exposes_public_configuration():
    with TestClient(create_app(Settings(api_key="test-only-key"))) as client:
        response = client.get("/api/config-status")
        assert response.json() == {"configured": True, "model": "deepseek-flash"}
        assert "test-only-key" not in response.text
    with TestClient(create_app(Settings())) as client:
        assert client.get("/api/config-status").json()["configured"] is False


def test_example_placeholder_is_not_a_configured_key():
    with TestClient(create_app(Settings(api_key="your_api_key_here"))) as client:
        assert client.get("/api/config-status").json()["configured"] is False
