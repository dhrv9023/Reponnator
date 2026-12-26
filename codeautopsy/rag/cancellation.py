"""
rag/cancellation.py — stopping an answer that nobody is waiting for.

The endpoint puts a CancelToken in ``current``; asyncio.to_thread copies it to the worker thread.  Each stage calls ``check()`` before it
starts, and a call that can be aborted while it blocks registers ``on_cancel``.  Without a token (scripts, the report) nothing changes.
"""

from __future__ import annotations

import asyncio
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Awaitable, Callable, Optional


class Cancelled(BaseException):
    """The reader stopped the question.  Not an Exception: the fallbacks and retries on the way must not treat it as a failure."""


class CancelToken:
    def __init__(self) -> None:
        self._event, self._lock, self._callbacks = threading.Event(), threading.Lock(), []

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self) -> None:
        with self._lock:
            self._event.set()
            callbacks, self._callbacks = self._callbacks, []
        for callback in callbacks:
            callback()

    @contextmanager
    def on_cancel(self, callback: Callable[[], None]):
        """``callback`` runs once if the token is cancelled inside the block, at once if it already is."""
        with self._lock:
            late = self._event.is_set()
            if not late:
                self._callbacks.append(callback)
        if late:
            callback()
        try:
            yield
        finally:
            with self._lock:
                if callback in self._callbacks:
                    self._callbacks.remove(callback)


current: ContextVar[Optional[CancelToken]] = ContextVar("cancel_token", default=None)


def check() -> None:
    token = current.get()
    if token is not None and token.cancelled:
        raise Cancelled()


def run(token: CancelToken, call: Callable[[], Awaitable[Any]]) -> Any:
    """Run one asynchronous call to its end from a worker thread, or abort it when ``token`` is cancelled.

    Only the asynchronous client can be stopped while it waits: cancelling its task closes the connection, and Ollama stops
    generating when the connection of a request closes."""
    async def guarded():
        loop, task = asyncio.get_running_loop(), asyncio.current_task()

        def abort():
            try:
                loop.call_soon_threadsafe(task.cancel)
            except RuntimeError:                        # the loop has just closed: the call is over
                pass

        with token.on_cancel(abort):
            try:
                return await call()
            except asyncio.CancelledError:
                raise Cancelled() from None

    return asyncio.run(guarded())
