"""Phase 2: the old trader is out of reach, stricter exams, no vote for the confidence score."""

import subprocess
import sys

import core.persistence as p
from core import learning
from core.config_runtime import clamp_runtime_config
from core.execution import ExecutionModel
from core.execution_router import ExecutionRouter
from core.oms import OrderManager
from core.sim_exchange import SimPaperExchange
from core.swing_training import DIP_PASS, exam
from pipeline import paper_runner
from tests.test_swing_engine import _book, _decide, _daily, paper  # noqa: F401


def test_app_ships_without_the_old_trader(tmp_path):
    sys.path.insert(0, "desktop/windows")
    from build import copy_app

    copy_app(tmp_path, "0")
    assert not (tmp_path / "pipeline/sim_runner.py").exists() and not (tmp_path / "backend").exists()
    names = "desktop.app, desktop.server, desktop.replay, desktop.updater, pipeline.paper_runner, pipeline.live_runner, core.learning, core.swing_training, data.fund_candles, data.chart_data, execution.coinbase_live"
    run = subprocess.run([sys.executable, "-s", "-c", f"import {names}; print('ok')"], cwd=tmp_path, capture_output=True, text=True)
    assert run.stdout.strip().endswith("ok"), run.stderr


def test_paper_loop_trades_whatever_the_old_switch_says(paper, monkeypatch):  # noqa: F811
    p.update_runtime_config(lambda c: {**c, "swing_enabled": False, "live_session_running": True, "swing_edge_gate": "veto"})
    sim = SimPaperExchange()
    args = ExecutionModel(), ExecutionRouter("SIM", sim, OrderManager(sim, on_update=p.save_order)), sim, paper_runner.Alerts()
    assert paper_runner.paper_step(*args) and _book()["positions"]
    p.save_sim_state(running=False)
    assert not paper_runner.paper_step(*args)


def test_confidence_cannot_block_a_trade():
    assert "swing_edge_gate" not in clamp_runtime_config({"swing_edge_gate": "veto"})
    assert _decide(_daily(0.01), swing_edge_gate="veto").action == "BUY"


def test_new_exam_rules_mean_a_new_exam(monkeypatch):
    monkeypatch.delenv("ALPACA_API_KEY", raising=False)
    now = 1e9
    monkeypatch.setattr(learning, "history", lambda: [{"market": "crypto", "at": now - 60}])
    assert learning.due(now)
    monkeypatch.setattr(learning, "history", lambda: [{"market": "crypto", "at": now - 60, "rules": learning.RULES}])
    assert not learning.due(now)


def test_near_chance_is_not_a_pass():
    assert DIP_PASS >= 0.55 and exam.__doc__ and "55%" in exam.__doc__
