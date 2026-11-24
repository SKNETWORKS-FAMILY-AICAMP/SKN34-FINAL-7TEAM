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

_request_guard = ContextVar("caife_request_guard", default=None)


@contextmanager
def guard_requests(callback):
    token = _request_guard.set(callback)
    try:
        yield
    finally:
        _request_guard.reset(token)


def before_request(body):
    guard = _request_guard.get()
    if guard:
        guard(body)
