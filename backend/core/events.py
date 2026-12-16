"""
Progress events for a request being answered, used to stream responses.

A request that wants events installs a sink with `listen()`; everything else
calls `emit()`, which does nothing when nobody listens. The sink may raise
`Cancelled` (for instance when the client has gone away): the exception then
travels up through generation and aborts the request before anything is saved.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Optional

Sink = Callable[[str, dict], None]

_sink: ContextVar[Optional[Sink]] = ContextVar("rag_event_sink", default=None)


class Cancelled(BaseException):
    """
    The listener no longer wants the answer: stop work and save nothing.

    A BaseException, like KeyboardInterrupt, so that the many `except Exception`
    fallbacks on the way (reranker, embeddings, planner) cannot swallow it.
    """


@contextmanager
def listen(sink: Sink) -> Iterator[None]:
    token = _sink.set(sink)
    try:
        yield
    finally:
        _sink.reset(token)


def listening() -> bool:
    return _sink.get() is not None


def emit(event: str, **data) -> None:
    sink = _sink.get()
    if sink is not None:
        sink(event, data)


def status(stage: str, detail: Optional[str] = None) -> None:
    """stage: retrieving | searching | generating"""
    if detail:
        emit("status", stage=stage, detail=detail)
    else:
        emit("status", stage=stage)
