"""Self-learning: learned parts must pass an exam on unseen days, and a bad model never replaces a good one."""

from __future__ import annotations

import time

import numpy as np
import pandas as pd
import pytest

from core import learning
from core.config_runtime import default_runtime_config
from core.markets import CRYPTO
from core.swing_training import Study, after_last_gap, backtest, exam, graduate


def _panel(days=1500, seed=3):
    """Calm and wild phases that last for weeks: something a risk forecast can learn."""
    rng, idx, out = np.random.default_rng(seed), pd.date_range("2021-01-01", periods=days), {}
    wild = np.repeat(rng.choice([0.012, 0.05], days // 40 + 1), 40)[:days]
    for i, s in enumerate(("BTC-USD", "ETH-USD", "SOL-USD")):
        c = 100 * np.exp(np.cumsum(rng.normal(0.0008, wild * (1 + 0.2 * i))))
        spread = np.abs(rng.normal(0, wild))
        out[s] = pd.DataFrame({"open": c, "high": c * (1 + spread), "low": c * (1 - spread), "close": c, "volume": 1.0}, index=idx)
    return out


@pytest.fixture(scope="module")
def panel():
    return _panel()


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_exam_never_sees_later_days(panel):
    until = pd.Timestamp("2024-06-01")
    a = exam(Study(panel), until)
    later = {s: d.copy() for s, d in panel.items()}
    for d in later.values():
        d.loc[until:, ["open", "high", "low", "close"]] *= 7
    b = exam(Study(later), until)
    assert a["ml"] is not None and a["ml"] == pytest.approx(b["ml"])
    assert a["dip_skill"] == b["dip_skill"] and a["dips"] == b["dips"]


def test_failed_parts_are_switched_off(panel, monkeypatch):
    import core.swing_training as t

    study, day = Study(panel), pd.Timestamp("2024-06-01")
    monkeypatch.setattr(t, "exam", lambda s, u: {"size_with_ml": True, "use_dips": True})
    assert "dip" in graduate(study, day)[0]
    monkeypatch.setattr(t, "exam", lambda s, u: {"size_with_ml": False, "use_dips": False})
    b = graduate(study, day)[0]
    assert "dip" not in b and b["size_with_ml"] is False and "vol" in b
    r = backtest(panel, "2024-01-01", "2024-12-31", default_runtime_config(), examined=True)
    assert np.isfinite(r["total_return"])


def test_learned_model_is_used_and_a_bad_one_is_rejected(folder, panel, monkeypatch):
    came_with = learning.load_current("crypto")
    with monkeypatch.context() as m:
        m.setattr(learning, "load_current", lambda k: {"rows": 10})
        e = learning.learn(CRYPTO, panel)
    assert e["rejected"] is None and learning.learned_path("crypto").exists()
    mine = learning.load_current("crypto")
    assert mine["rows"] == e["rows"] != came_with["rows"] and mine["exam"]["until"] == e["until"]
    before = learning.learned_path("crypto").read_bytes()
    with monkeypatch.context() as m:
        m.setattr(learning, "load_current", lambda k: {"rows": 10_000_000})
        assert learning.learn(CRYPTO, panel)["rejected"] == "far fewer prices than last time"
    assert learning.learned_path("crypto").read_bytes() == before
    learning.learned_path("crypto").write_bytes(b"broken")
    assert learning.load_current("crypto")["rows"] == came_with["rows"]  # falls back to the model it came with
    assert [x["rejected"] for x in learning.history()] == [None, "far fewer prices than last time"]


def test_when_to_learn(folder, monkeypatch):
    monkeypatch.delenv("ALPACA_API_KEY", raising=False)
    now = time.time()
    assert learning.due(now)
    learning._record({"market": "crypto", "error": "no internet"})
    assert not learning.due(now + 3600) and learning.due(now + 25 * 3600)
    learning._record({"market": "crypto", "rejected": None})
    assert not learning.due(now + 20 * 86400) and learning.due(now + 31 * 86400)
    monkeypatch.setenv("ALPACA_API_KEY", "x")
    assert learning.due(now + 60)  # stocks have not been learned yet
    started = []
    monkeypatch.setattr(learning, "start", lambda: started.append(1))
    monkeypatch.setattr(learning, "_first_call", None)
    learning.tick(now)
    learning.tick(now + 200)
    assert not started
    learning.tick(now + 301)
    assert started


def test_history_starts_after_a_long_hole():
    days = [*pd.date_range("2020-01-01", periods=50), *pd.date_range("2023-07-14", periods=70)]
    d = pd.DataFrame({"close": 1.0}, index=pd.DatetimeIndex(days))
    assert len(after_last_gap(d)) == 70 and len(after_last_gap(d.iloc[:50])) == 50
