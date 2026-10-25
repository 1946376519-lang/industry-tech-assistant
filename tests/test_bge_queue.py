"""Bounded software queue checks with fake GPU work; no Torch/model assets."""
import asyncio
import threading

import httpx
import pytest

from bge_service.main import create_app
from test_bge_service import REQUEST, FakeEngine, assert_error


class ControlledEngine(FakeEngine):
    def __init__(self):
        self.started = threading.Event()
        self.release = threading.Event()
        self.calls = []
        self.running = 0
        self.max_running = 0

    def rerank(self, ranking_query, papers):
        self.running += 1
        self.max_running = max(self.max_running, self.running)
        self.calls.append(ranking_query)
        try:
            if ranking_query == 'first':
                self.started.set()
                assert self.release.wait(5), 'test did not release worker'
            return super().rerank(ranking_query, papers)
        finally:
            self.running -= 1


def request(query):
    return dict(REQUEST, ranking_query=query)


async def wait_for_start(engine):
    assert await asyncio.to_thread(engine.started.wait, 2)


def test_five_waiters_run_in_order_without_overlapping_gpu_and_sixth_waiter_is_busy():
    async def scenario():
        engine = ControlledEngine()
        app = create_app(engine=engine, queue_wait_seconds=2)
        tasks = []
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://local') as api:
                try:
                    tasks.append(asyncio.create_task(api.post('/rerank', json=request('first'))))
                    await wait_for_start(engine)
                    for i in range(5):
                        tasks.append(asyncio.create_task(api.post('/rerank', json=request(f'wait{i}'))))
                        await asyncio.sleep(.01)
                    assert all(not task.done() for task in tasks)
                    assert_error(await asyncio.wait_for(api.post('/rerank', json=request('excess')), .5), 503, 'busy')
                finally:
                    engine.release.set()
                responses = await asyncio.gather(*tasks)
                assert all(response.status_code == 200 for response in responses)
        assert engine.calls == ['first', 'wait0', 'wait1', 'wait2', 'wait3', 'wait4']
        assert engine.max_running == 1

    asyncio.run(scenario())


def test_wait_timeout_does_not_release_cancelled_running_inference():
    async def scenario():
        engine = ControlledEngine()
        app = create_app(engine=engine, queue_wait_seconds=.05)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://local') as api:
                first = asyncio.create_task(api.post('/rerank', json=request('first')))
                try:
                    await wait_for_start(engine)
                    first.cancel()
                    with pytest.raises(asyncio.CancelledError):
                        await first
                    response = await asyncio.wait_for(api.post('/rerank', json=request('expired')), .5)
                    assert_error(response, 503, 'queue_timeout')
                    assert engine.calls == ['first']
                finally:
                    engine.release.set()
                response = await asyncio.wait_for(api.post('/rerank', json=request('after')), 1)
                assert response.status_code == 200
        assert engine.calls == ['first', 'after'] and engine.max_running == 1

    asyncio.run(scenario())


def test_cancelled_waiter_frees_capacity_and_is_never_sent_to_engine():
    async def scenario():
        engine = ControlledEngine()
        app = create_app(engine=engine, max_waiting=1, queue_wait_seconds=2)
        tasks = []
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://local') as api:
                try:
                    first = asyncio.create_task(api.post('/rerank', json=request('first')))
                    tasks.append(first)
                    await wait_for_start(engine)
                    cancelled = asyncio.create_task(api.post('/rerank', json=request('cancelled')))
                    await asyncio.sleep(.01)
                    cancelled.cancel()
                    with pytest.raises(asyncio.CancelledError):
                        await cancelled
                    replacement = asyncio.create_task(api.post('/rerank', json=request('replacement')))
                    tasks.append(replacement)
                    await asyncio.sleep(.01)
                    assert not replacement.done()
                finally:
                    engine.release.set()
                assert all(response.status_code == 200 for response in await asyncio.gather(*tasks))
        assert engine.calls == ['first', 'replacement'] and engine.max_running == 1

    asyncio.run(scenario())
