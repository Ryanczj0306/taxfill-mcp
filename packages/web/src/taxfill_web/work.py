"""Work that takes longer than an answer should: reading a PDF, downloading a blank form.

One piece at a time, and nothing else waits for it: not another request, and not Ctrl+C. It ends when the page that
asked has been closed, because nobody would see what comes of it."""
from __future__ import annotations

import asyncio
import contextlib
import threading
from collections.abc import Awaitable, Callable
from typing import TypeVar

from fastapi import Request

from taxfill_web.errors import ApiError

T = TypeVar("T")
MAX_WAITING = 3  # beside the one at work


async def in_thread(work: Callable[[], T], stop: Callable[[], None] | None = None) -> T:
    """``work()`` in a thread of its own, which the end of the app does not wait for. ``stop`` ends the work early; without
    it, work that nobody waits for any more is left to itself."""
    loop = asyncio.get_running_loop()
    done: asyncio.Future[T] = loop.create_future()

    def settle(result: T | None, error: BaseException | None) -> None:
        if done.cancelled():
            return
        done.set_result(result) if error is None else done.set_exception(error)  # type: ignore[arg-type]

    def run() -> None:
        result, error = None, None
        try:
            result = work()
        except Exception as exc:  # noqa: BLE001 - it is raised where the result is awaited
            error = exc
        with contextlib.suppress(RuntimeError):  # the app has ended, and its loop with it
            loop.call_soon_threadsafe(settle, result, error)

    threading.Thread(target=run, daemon=True).start()
    try:
        return await asyncio.shield(done)
    except asyncio.CancelledError:
        if stop is not None:
            stop()
            await asyncio.wait({done}, timeout=1)
        if not done.cancel():
            done.exception()  # read, or asyncio would print it
        raise


async def _closed(request: Request) -> None:
    """Until the page has gone. The body has been read, so nothing else can come."""
    while (await request.receive())["type"] != "http.disconnect":
        pass


class LongWork:
    def __init__(self) -> None:
        self._turn = asyncio.Lock()
        self._jobs: set[asyncio.Future] = set()

    def stop(self) -> None:
        """The app ends: nobody waits any more. Called in its event loop."""
        for job in self._jobs:
            job.cancel()

    async def _in_turn(self, work: Callable[[], Awaitable[T]]) -> T:
        async with self._turn:
            return await work()

    async def run(self, request: Request, work: Callable[[], Awaitable[T]]) -> T:
        """What ``work`` gives, when its turn has come. 503 ``too_busy`` when several are waiting already."""
        if len(self._jobs) > MAX_WAITING:
            raise ApiError(503, "too_busy")
        job, closed = asyncio.ensure_future(self._in_turn(work)), asyncio.ensure_future(_closed(request))
        self._jobs.add(job)
        try:
            await asyncio.wait({job, closed}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            closed.cancel()
            job.cancel()  # changes nothing once it is done
            self._jobs.discard(job)
        if not job.done() or job.cancelled():
            raise ApiError(503, "too_busy")  # the page has gone or the app ends: nobody reads this
        return job.result()
