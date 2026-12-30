"""Shared test setup."""

import pytest


@pytest.fixture(autouse=True)
def _no_learning_process(monkeypatch):
    """Tests move the clock forward by weeks; that must not start MIA's monthly learning for real."""
    from core import backup, learning, phone, self_check, trial

    if monkeypatch is not None:
        monkeypatch.setattr(learning, "start", lambda: False)
        monkeypatch.setattr(backup, "tick", lambda now=None: None)
        monkeypatch.setattr(self_check, "tick", lambda *_: None)
        monkeypatch.setattr(trial, "save", lambda _r: None)
        monkeypatch.setattr(phone, "_settings", lambda: {})
