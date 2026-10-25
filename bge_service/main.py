"""Single-process loopback HTTP adapter; start with ``python -m bge_service.main``.

Model path is supplied solely by BGE_MODEL_PATH (or create_app's trusted startup
argument). No request can select a model, runtime, precision or filesystem path.
"""

import asyncio
from collections import deque
from contextlib import asynccontextmanager
import os
import math
import threading
import time
from typing import Annotated

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictInt, StrictStr, StringConstraints, field_validator, model_validator
from starlette.exceptions import HTTPException

from .engine import (BATCH_SIZE, DEVICE, DTYPE, MAX_LENGTH, MODEL, QUERY_MAX_TOKENS, REVISION,
                     LocalBGEEngine, ModelOutOfMemoryError, QueryTooLongError)


MAX_BODY_BYTES = 4 * 1024 * 1024
METADATA = {"model": MODEL, "revision": REVISION, "device": DEVICE, "dtype": DTYPE,
            "max_length": MAX_LENGTH, "query_max_tokens": QUERY_MAX_TOKENS, "batch_size": BATCH_SIZE}


def error_response(code, status):
    messages = {
        "invalid_input": "输入无效：匹配需求最多600字符，1至30篇论文，标题最多2000字符，摘要最多30000字符。",
        "query_too_long": "匹配需求超过192 tokens，请缩短后重试。",
        "busy": "本地重排服务忙碌，请稍后重试。",
        "queue_timeout": "等待本地重排超时，请稍后主动重试。",
        "not_ready": "本地重排服务未就绪。",
        "out_of_memory": "本地重排显存不足。",
        "inference_failed": "本地重排未成功。",
    }
    return JSONResponse({"error": {"code": code, "message": messages[code]}}, status_code=status)


class BodyLimitMiddleware:
    """Enforce byte limit before JSON parsing, including chunked request bodies."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] != "/rerank" or scope["method"] != "POST":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers", []))
        if b"content-length" in headers:
            try:
                length = int(headers[b"content-length"])
                if length < 0:
                    raise ValueError
            except ValueError:
                return await error_response("invalid_input", 422)(scope, receive, send)
            if length > MAX_BODY_BYTES:
                return await error_response("invalid_input", 413)(scope, receive, send)
        body = bytearray()
        while True:
            event = await receive()
            if event["type"] == "http.disconnect":
                return
            body.extend(event.get("body", b""))
            if len(body) > MAX_BODY_BYTES:
                return await error_response("invalid_input", 413)(scope, receive, send)
            if not event.get("more_body", False):
                break
        delivered = False

        async def bounded_receive():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, bounded_receive, send)


Nonempty = Annotated[str, StringConstraints(strict=True, min_length=1)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PaperInput(StrictModel):
    id: Nonempty
    title: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=2000)]
    abstract: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=30000)]
    original_rank: Annotated[StrictInt, Field(ge=1)]

    @field_validator("id", "title", "abstract")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("nonblank text required")
        return value


class RerankInput(StrictModel):
    ranking_query: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=600)]
    papers: Annotated[list[PaperInput], Field(min_length=1, max_length=30)]

    @field_validator("ranking_query")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("nonblank text required")
        return value

    @model_validator(mode="after")
    def unique_ids(self):
        ids = [paper.id for paper in self.papers]
        if len(set(ids)) != len(ids):
            raise ValueError("paper IDs must be unique")
        return self


class ScoreOutput(StrictModel):
    id: StrictStr
    raw_score: Annotated[StrictFloat, Field(allow_inf_nan=False)]
    tokens_before: Annotated[StrictInt, Field(ge=1)]
    tokens_after: Annotated[StrictInt, Field(ge=1, le=MAX_LENGTH)]
    truncated: StrictBool
    passage_used: Nonempty
    input_ids: Annotated[list[Annotated[StrictInt, Field(ge=0)]], Field(min_length=1, max_length=MAX_LENGTH)]

    @model_validator(mode="after")
    def coherent_evidence(self):
        if self.tokens_before < self.tokens_after or self.tokens_after != len(self.input_ids):
            raise ValueError("inconsistent token evidence")
        if self.truncated != (self.tokens_before > self.tokens_after):
            raise ValueError("inconsistent truncation evidence")
        return self


def create_app(engine=None, model_path=None, *, max_waiting=5, queue_wait_seconds=20.0):
    if type(max_waiting) is not int or not 0 <= max_waiting <= 5:
        raise ValueError('max_waiting must be an integer from 0 to 5')
    if (type(queue_wait_seconds) not in (int, float) or not math.isfinite(queue_wait_seconds)
            or not 0 < queue_wait_seconds <= 30):
        raise ValueError('queue_wait_seconds must be finite and between 0 and 30')
    busy = threading.Lock()
    active_tasks = set()
    waiting = deque()
    closing = False

    def wake_next():
        # Run only on the event loop. New arrivals cannot jump these waiters.
        while waiting:
            waiter = waiting[0]
            if waiter.done():
                waiting.popleft()
            elif busy.acquire(blocking=False):
                waiting.popleft()
                waiter.set_result(True)
                return
            else:
                return

    @asynccontextmanager
    async def lifespan(app):
        nonlocal closing
        app.state.engine = engine
        path = model_path if model_path is not None else os.environ.get("BGE_MODEL_PATH")
        if app.state.engine is None and path:
            try:
                app.state.engine = await asyncio.to_thread(LocalBGEEngine.load, path)
            except Exception:
                app.state.engine = None
        try:
            yield
        finally:
            closing = True
            while waiting:
                waiter = waiting.popleft()
                if not waiter.done():
                    waiter.set_result(False)
            if active_tasks:
                await asyncio.gather(*active_tasks, return_exceptions=True)

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.engine = engine
    app.add_middleware(BodyLimitMiddleware)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, exc):
        return error_response("invalid_input", 422)

    @app.exception_handler(HTTPException)
    async def malformed_http_input(request, exc):
        # Starlette classifies invalid UTF8 as a body-parser HTTP 400 before
        # Pydantic validation; keep that path inside the same safe contract.
        return error_response("invalid_input", 422 if exc.status_code == 400 else exc.status_code)

    @app.get("/healthz")
    async def healthz():
        return {"status": "ready" if app.state.engine is not None else "unavailable", **METADATA}

    def run(payload, loop):
        started = time.perf_counter()
        try:
            papers = [paper.model_dump() for paper in payload.papers]
            values = app.state.engine.rerank(payload.ranking_query, papers)
            if not isinstance(values, list) or len(values) != len(papers):
                raise ValueError("incomplete scores")
            scores = [ScoreOutput.model_validate(value) for value in values]
            ids = [score.id for score in scores]
            if len(set(ids)) != len(ids) or set(ids) != {paper["id"] for paper in papers}:
                raise ValueError("mismatched scores")
            return JSONResponse({**METADATA, "duration_ms": (time.perf_counter() - started) * 1000,
                                 "scores": [score.model_dump() for score in scores]})
        except QueryTooLongError:
            return error_response("query_too_long", 422)
        except ModelOutOfMemoryError:
            return error_response("out_of_memory", 503)
        except Exception:
            return error_response("inference_failed", 500)
        finally:
            # This runs in the worker after inference, even if its HTTP caller
            # has been cancelled. An asyncio finally here would release early.
            busy.release()
            loop.call_soon_threadsafe(wake_next)

    @app.post("/rerank")
    async def rerank(payload: RerankInput):
        if app.state.engine is None or closing:
            return error_response("not_ready", 503)
        if waiting or not busy.acquire(blocking=False):
            if len(waiting) >= max_waiting:
                return error_response("busy", 503)
            waiter = asyncio.get_running_loop().create_future()
            waiting.append(waiter)
            try:
                if not await asyncio.wait_for(waiter, queue_wait_seconds):
                    return error_response("not_ready", 503)
            except (TimeoutError, asyncio.CancelledError) as error:
                # Cancellation can arrive just after promotion. Return its
                # reserved slot here only if no inference worker was started.
                if waiter.done() and not waiter.cancelled() and waiter.result():
                    busy.release()
                    wake_next()
                else:
                    waiter.cancel()
                    if waiter in waiting:
                        waiting.remove(waiter)
                if isinstance(error, asyncio.CancelledError):
                    raise
                return error_response("queue_timeout", 503)
        task = asyncio.create_task(asyncio.to_thread(run, payload, asyncio.get_running_loop()))
        active_tasks.add(task)
        task.add_done_callback(active_tasks.discard)
        return await asyncio.shield(task)

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("bge_service.main:app", host="127.0.0.1", port=8765, workers=1, reload=False)
