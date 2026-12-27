"""Shared test setup."""

import pytest


@pytest.fixture(autouse=True)
def _no_learning_process(monkeypatch):
    """Tests move the clock forward by weeks; that must not start MIA's monthly learning for real."""
    from core import backup, learning

    if monkeypatch is not None:
        monkeypatch.setattr(learning, "start", lambda: False)
        monkeypatch.setattr(backup, "tick", lambda now=None: None)
