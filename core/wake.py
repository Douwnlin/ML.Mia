"""Lets the window wake a sleeping trading loop, so a button works at once instead of at the next check."""

from __future__ import annotations

import threading

_bell = threading.Event()
_ending = threading.Event()


def wait(seconds: float) -> None:
    """Like time.sleep, but ends early on `now()`. After `stop()` it ends the loop's thread between two rounds."""
    if _bell.wait(max(0.0, seconds)):
        _bell.clear()
    if _ending.is_set():
        raise SystemExit


def now() -> None:
    _bell.set()


def stop() -> None:
    _ending.set()
    _bell.set()
