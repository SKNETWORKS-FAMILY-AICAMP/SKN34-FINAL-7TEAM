"""Observe provider receipts inside a single review run, including invalid model output."""
from contextlib import contextmanager
from contextvars import ContextVar

_listener = ContextVar("caife_usage_listener", default=None)


@contextmanager
def observe_usage(callback):
    token = _listener.set(callback)
    try:
        yield
    finally:
        _listener.reset(token)


def record_response(document):
    listener = _listener.get()
    if listener:
        listener(document)
