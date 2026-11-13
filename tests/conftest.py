import asyncio
from contextlib import contextmanager
import json
import random
import socket
import threading
import time

import httpx
import pytest
import uvicorn

from app.config import Settings
from app.main import create_app


def _bind_browser_socket():
    """Reserve a browser-safe private port without releasing it before serving."""
    for port in random.sample(range(49152, 65536), 100):
        sock = socket.socket()
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            sock.close()
        else:
            return sock
    raise RuntimeError("No free private port found for the local browser test server")


@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        instance = playwright.chromium.launch(channel="chrome", headless=True)
        yield instance
        instance.close()


@pytest.fixture
def page(browser):
    context = browser.new_context(accept_downloads=True)
    page = context.new_page()
    page.set_default_timeout(3000)
    yield page
    context.close()


@pytest.fixture
def app_server():
    @contextmanager
    def serve(key=True, behavior="success", delay=0, view="all"):
        """Legacy flows use the public continuous view; view=None exercises production defaults."""
        if view not in (None, "all"):
            raise ValueError("Browser server view must be None or the public 'all' view")
        calls = []

        async def handler(request):
            calls.append(request)
            if delay:
                await asyncio.sleep(delay)
            if behavior == "error":
                return httpx.Response(401, text="test-only-key RAW_PROVIDER_ERROR")
            source = json.loads(request.content)["messages"][-1]["content"]
            goal = source if behavior == "untrusted" else "低于60分贝"
            draft = {"problem": "降低设备噪声", "goals": [{"text": goal, "source_quote": goal}],
                     "contexts": [], "existing_conditions": [], "constraints": [], "open_questions": ["使用环境是什么？"]}
            content = "{" if behavior == "invalid" else json.dumps(draft, ensure_ascii=False)
            return httpx.Response(200, json={"choices": [{"message": {"content": content}, "finish_reason": "stop"}]})

        app = create_app(Settings(api_key="test-only-key" if key else None), httpx.MockTransport(handler))
        with _bind_browser_socket() as sock:
            port = sock.getsockname()[1]
            server = uvicorn.Server(uvicorn.Config(app, log_level="error", lifespan="off"))
            thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
            thread.start()
            try:
                deadline = time.monotonic() + 8
                while not server.started and thread.is_alive() and time.monotonic() < deadline:
                    time.sleep(0.02)
                if not server.started:
                    raise RuntimeError("Local test server did not start")
                yield f"http://127.0.0.1:{port}" + ("/#all" if view == "all" else ""), calls
            finally:
                server.should_exit = True
                thread.join(timeout=5)
    return serve
