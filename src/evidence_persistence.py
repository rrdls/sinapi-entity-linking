"""Fail-stop notification and durable commits for campaign evidence."""

import os
from contextlib import contextmanager
from pathlib import Path

_failure_handler = None


def on_persistence_failure(handler):
    global _failure_handler
    _failure_handler = handler


def persistence_failed():
    if _failure_handler is not None:
        _failure_handler()


@contextmanager
def required_write():
    try:
        yield
    except (OSError, ValueError, TypeError, OverflowError, RecursionError):
        persistence_failed()
        raise


def sync_file(stream):
    if _failure_handler is not None:
        stream.flush()
        os.fsync(stream.fileno())


def sync_directory(path: Path):
    if _failure_handler is not None:
        descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
