"""Offline service contract tests; never import Torch or load model weights."""

import asyncio
import copy
import importlib
import threading
from contextlib import contextmanager
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient


MODEL = "BAAI/bge-reranker-v2-m3"
REVISION = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"
METADATA = {
    "model": MODEL, "revision": REVISION, "device": "cuda:0", "dtype": "float16",
    "max_length": 512, "query_max_tokens": 192, "batch_size": 3,
}
REQUEST = {
    "ranking_query": "quiet fan",
    "papers": [{"id": "W1", "title": "Fan", "abstract": "Noise control", "original_rank": 1}],
}


def modules():
    try:
        return importlib.import_module("bge_service.main"), importlib.import_module("bge_service.engine")
    except ModuleNotFoundError as exc:
        pytest.fail(f"Independent BGE service is missing: {exc.name}")


def row(paper):
    return {"id": paper["id"], "raw_score": -2.5, "tokens_before": 7, "tokens_after": 7,
            "truncated": False, "passage_used": "Fan\nNoise control", "input_ids": [0, 10, 2, 2, 20, 21, 2]}


class FakeEngine:
    def rerank(self, ranking_query, papers):
        return [row(paper) for paper in papers]


def client(engine=None):
    main, _ = modules()
    return TestClient(main.create_app(engine=engine or FakeEngine()))


def assert_error(response, status, code):
    assert response.status_code == status
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message"}
    assert body["error"]["code"] == code
    assert "SECRET" not in response.text
    assert "C:\\" not in response.text


def test_success_is_raw_logit_with_fixed_metadata_and_evidence():
    with client() as api:
        assert api.get("/healthz").json() == {"status": "ready", **METADATA}
        response = api.post("/rerank", json=REQUEST)
    assert response.status_code == 200
    body = response.json()
    assert {key: body[key] for key in METADATA} == METADATA
    assert body["scores"] == [row(REQUEST["papers"][0])]
    assert body["duration_ms"] >= 0
    assert "score" not in body["scores"][0]


@pytest.mark.parametrize("change", [
    {"ranking_query": " "}, {"ranking_query": "x" * 601}, {"ranking_query": 3},
    {"papers": []}, {"papers": REQUEST["papers"] * 31}, {"unexpected": "SECRET"},
    {"papers": [dict(REQUEST["papers"][0], title="x" * 2001)]},
    {"papers": [dict(REQUEST["papers"][0], abstract="x" * 30001)]},
    {"papers": [dict(REQUEST["papers"][0], abstract=" ")]},
    {"papers": [dict(REQUEST["papers"][0], original_rank=True)]},
    {"papers": [dict(REQUEST["papers"][0], original_rank=0)]},
    {"papers": [dict(REQUEST["papers"][0], id="")]},
    {"papers": [dict(REQUEST["papers"][0], unknown="SECRET")]},
    {"papers": REQUEST["papers"] * 2},
])
def test_strict_input_rejects_invalid_batch_without_echo(change):
    payload = copy.deepcopy(REQUEST)
    payload.update(change)
    with client() as api:
        assert_error(api.post("/rerank", json=payload), 422, "invalid_input")


def test_body_limit_checks_actual_bytes_and_rejects_malformed_json():
    with client() as api:
        assert_error(api.post("/rerank", content=b" " * (4 * 1024 * 1024 + 1)), 413, "invalid_input")
        assert_error(api.post("/rerank", content=b'{"SECRET":'), 422, "invalid_input")


def test_unconfigured_or_corrupt_local_assets_are_unavailable(monkeypatch, tmp_path):
    main, _ = modules()
    monkeypatch.delenv("BGE_MODEL_PATH", raising=False)
    for path in (None, str(tmp_path / "SECRET-missing-model")):
        with TestClient(main.create_app(model_path=path)) as api:
            assert api.get("/healthz").json() == {"status": "unavailable", **METADATA}
            assert_error(api.post("/rerank", json=REQUEST), 503, "not_ready")


def test_startup_loads_configured_engine_once(monkeypatch):
    main, engine_module = modules()
    calls = []

    def load(path):
        calls.append(path)
        return FakeEngine()

    monkeypatch.setenv("BGE_MODEL_PATH", "SECRET-configured-local-path")
    monkeypatch.setattr(engine_module.LocalBGEEngine, "load", load)
    with TestClient(main.create_app()) as api:
        assert api.post("/rerank", json=REQUEST).status_code == 200
        assert api.post("/rerank", json=REQUEST).status_code == 200
    assert calls == ["SECRET-configured-local-path"]


@pytest.mark.parametrize("kind,code,status", [
    ("query", "query_too_long", 422), ("oom", "out_of_memory", 503),
    ("other", "inference_failed", 500),
])
def test_failure_is_sanitized_and_next_task_can_run(kind, code, status):
    _, engine_module = modules()

    class FailOnce(FakeEngine):
        failed = False

        def rerank(self, ranking_query, papers):
            if not self.failed:
                self.failed = True
                error = {"query": engine_module.QueryTooLongError, "oom": engine_module.ModelOutOfMemoryError,
                         "other": RuntimeError}[kind]
                raise error("SECRET C:\\private\\model")
            return super().rerank(ranking_query, papers)

    with client(FailOnce()) as api:
        assert_error(api.post("/rerank", json=REQUEST), status, code)
        assert api.post("/rerank", json=REQUEST).status_code == 200


@pytest.mark.parametrize("mutation", [
    {"raw_score": float("nan")}, {"raw_score": float("inf")}, {"raw_score": float("-inf")},
    {"raw_score": True}, {"tokens_after": 8}, {"tokens_before": 6}, {"truncated": True},
    {"input_ids": [-1] * 7}, {"input_ids": [True] * 7}, {"input_ids": [1] * 513},
    {"id": "EXTRA"}, {"secret": "SECRET"},
])
def test_malformed_engine_output_fails_whole_batch(mutation):
    class BadEngine(FakeEngine):
        def rerank(self, ranking_query, papers):
            return [dict(row(papers[0]), **mutation)]

    with client(BadEngine()) as api:
        assert_error(api.post("/rerank", json=REQUEST), 500, "inference_failed")


@pytest.mark.parametrize("output", [[], [row(REQUEST["papers"][0])] * 2])
def test_missing_or_duplicate_engine_ids_fail_whole_batch(output):
    class BadEngine(FakeEngine):
        def rerank(self, ranking_query, papers):
            return output

    with client(BadEngine()) as api:
        assert_error(api.post("/rerank", json=REQUEST), 500, "inference_failed")


def test_busy_is_immediate_and_cancellation_does_not_release_running_gpu_task():
    main, _ = modules()
    started, release = threading.Event(), threading.Event()

    class BlockingEngine(FakeEngine):
        def rerank(self, ranking_query, papers):
            started.set()
            assert release.wait(5), "test did not release worker"
            return super().rerank(ranking_query, papers)

    async def scenario():
        app = main.create_app(engine=BlockingEngine(), max_waiting=0)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local") as api:
                first = asyncio.create_task(api.post("/rerank", json=REQUEST))
                try:
                    assert await asyncio.to_thread(started.wait, 2)
                    assert_error(await asyncio.wait_for(api.post("/rerank", json=REQUEST), 0.5), 503, "busy")
                    first.cancel()
                    with pytest.raises(asyncio.CancelledError):
                        await first
                    assert_error(await api.post("/rerank", json=REQUEST), 503, "busy")
                finally:
                    release.set()
                for _ in range(100):
                    response = await api.post("/rerank", json=REQUEST)
                    if response.status_code == 200:
                        break
                    await asyncio.sleep(0.01)
                assert response.status_code == 200

    asyncio.run(scenario())


class Encoded(dict):
    def __init__(self, ids, sequence_ids):
        super().__init__(input_ids=ids, attention_mask=[1] * len(ids))
        self._sequences = sequence_ids

    def sequence_ids(self):
        return self._sequences


class CharacterTokenizer:
    """Controlled tokenizer whose tokens expose exactly which passage survives."""
    def __call__(self, text, text_pair=None, *, add_special_tokens=True, truncation=False,
                 max_length=None, padding=False, return_attention_mask=True):
        first = [ord(char) + 10 for char in text]
        if text_pair is None:
            return {"input_ids": first}
        second = [ord(char) + 10 for char in text_pair]
        if truncation:
            assert truncation == "only_second"
            assert max_length == 512
            second = second[:max_length - len(first) - 4]
        return Encoded([0, *first, 2, 2, *second, 2],
                       [None, *([0] * len(first)), None, None, *([1] * len(second)), None])

    def decode(self, ids, *, skip_special_tokens, clean_up_tokenization_spaces):
        return "".join(chr(value - 10) for value in ids)


def test_pair_preparation_preserves_complete_query_and_reports_real_retained_passage():
    _, engine_module = modules()
    query = "q" * 192
    papers = [{"id": "W1", "title": "T", "abstract": "a" * 400, "original_rank": 1}]
    prepared = engine_module.prepare_pairs(CharacterTokenizer(), query, papers)
    evidence = prepared[0].evidence
    assert evidence == {"id": "W1", "tokens_before": 598, "tokens_after": 512, "truncated": True,
                        "passage_used": "T\n" + "a" * 314,
                        "input_ids": [0, *([123] * 192), 2, 2, 94, 20, *([107] * 314), 2]}
    assert prepared[0].features["input_ids"] == evidence["input_ids"]


def test_pair_preparation_rejects_query_over_192_tokens_without_truncation():
    _, engine_module = modules()
    with pytest.raises(engine_module.QueryTooLongError):
        engine_module.prepare_pairs(CharacterTokenizer(), "q" * 193, REQUEST["papers"])


def test_local_asset_check_requires_every_fixed_revision_file(tmp_path):
    _, engine_module = modules()
    with pytest.raises(engine_module.ModelUnavailableError):
        engine_module.verify_model_assets(tmp_path)
    (tmp_path / "config.json").write_text("SECRET-invalid-content", encoding="utf-8")
    with pytest.raises(engine_module.ModelUnavailableError):
        engine_module.verify_model_assets(tmp_path)


def test_invalid_utf8_body_uses_sanitized_error_contract():
    with client() as api:
        assert_error(api.post("/rerank", content=b"\xffSECRET", headers={"content-type": "application/json"}),
                     422, "invalid_input")


def test_body_limit_also_rejects_streamed_bytes_without_content_length():
    main, _ = modules()

    async def scenario():
        async def body():
            for _ in range(5):
                yield b" " * (1024 * 1024)

        app = main.create_app(engine=FakeEngine())
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local") as api:
                assert_error(await api.post("/rerank", content=body()), 413, "invalid_input")

    asyncio.run(scenario())


class FakeTensor:
    def __init__(self, values, runtime):
        self.values = values
        self.runtime = runtime

    def to(self, device):
        assert device == "cuda:0"
        self.runtime.transfers += 1
        return self

    def reshape(self, _):
        return self

    def float(self):
        return self

    def cpu(self):
        return self

    def tolist(self):
        return self.values


class FakeRuntime:
    class OutOfMemoryError(RuntimeError):
        pass

    def __init__(self, *, sync_oom=False):
        self.entered = False
        self.transfers = 0
        self.syncs = 0
        self.sync_oom = sync_oom
        self.cuda = SimpleNamespace(synchronize=self.synchronize, OutOfMemoryError=self.OutOfMemoryError)

    @contextmanager
    def inference_mode(self):
        self.entered = True
        try:
            yield
        finally:
            self.entered = False

    def synchronize(self, device):
        assert device == "cuda:0"
        self.syncs += 1
        if self.sync_oom:
            raise self.OutOfMemoryError("SECRET GPU synchronization error")


def offline_engine(*, sync_oom=False, forward_oom=False):
    _, engine_module = modules()
    runtime = FakeRuntime(sync_oom=sync_oom)
    batches = []

    class Tokenizer(CharacterTokenizer):
        def pad(self, features, *, padding, return_tensors):
            assert padding is True and return_tensors == "pt"
            return {"input_ids": FakeTensor([item["input_ids"] for item in features], runtime)}

    def model(*, input_ids, return_dict):
        assert runtime.entered and return_dict is True
        batches.append(len(input_ids.values))
        if forward_oom:
            raise runtime.OutOfMemoryError("SECRET forward failure")
        return SimpleNamespace(logits=FakeTensor([-2.5] * len(input_ids.values), runtime))

    return engine_module.LocalBGEEngine(Tokenizer(), model, runtime), runtime, batches


def test_real_engine_adapter_batches_three_and_synchronizes_cuda_before_return():
    engine, runtime, batches = offline_engine()
    papers = [dict(REQUEST["papers"][0], id=f"W{index}", original_rank=index) for index in range(1, 8)]
    scores = engine.rerank(REQUEST["ranking_query"], papers)
    assert batches == [3, 3, 1]
    assert runtime.transfers == 3
    assert runtime.syncs >= 1
    assert len(scores) == 7
    assert scores[0]["raw_score"] == -2.5
    assert scores[0]["passage_used"] == "Fan\nNoise control"


@pytest.mark.parametrize("sync_oom,forward_oom", [(True, False), (False, True)])
def test_gpu_oom_during_forward_or_sync_preserves_public_error(sync_oom, forward_oom):
    engine, runtime, _ = offline_engine(sync_oom=sync_oom, forward_oom=forward_oom)
    with client(engine) as api:
        assert_error(api.post("/rerank", json=REQUEST), 503, "out_of_memory")
    assert runtime.syncs >= 1
