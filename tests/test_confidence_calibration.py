"""Persistent confidence calibration: bins, isotonic, trade hook."""

from __future__ import annotations

import json

import pytest

from core.confidence_calibrator import (
    ISOTONIC_MIN_TOTAL,
    calibrate,
    clear_calibration_storage,
    observe,
    predicted_confidence_from_trade,
    record_calibration_observation_from_trade,
)


@pytest.fixture(autouse=True)
def _clean_calibration(monkeypatch, tmp_path):
    monkeypatch.setattr("core.persistence.DB_PATH", tmp_path / "calib.db")
    from core.persistence import init_db

    init_db()
    clear_calibration_storage()
    yield
    clear_calibration_storage()


def test_predicted_confidence_from_trade_features_json():
    t = {
        "pnl": 1.0,
        "features_json": json.dumps({"predicted_confidence": 0.72}),
    }
    assert abs(float(predicted_confidence_from_trade(t) or 0) - 0.72) < 1e-6


def test_record_observation_from_trade():
    t = {
        "pnl": 2.0,
        "predicted_confidence": 0.41,
        "execution_mode": "SIM",
    }
    record_calibration_observation_from_trade(t, "SIM")
    c = calibrate(0.41, mode="SIM")
    assert c["total_samples"] >= 1
    assert c["method"] in ("empirical_bin", "isotonic", "fallback_raw_insufficient_total")


def test_isotonic_kicks_in_with_enough_samples():
    clear_calibration_storage()
    # Spread samples across bins, then bulk in high-confidence bin
    for i in range(50):
        observe(0.05 + (i % 10) * 0.09, i % 3 != 0, mode="SIM")
    for _ in range(20):
        observe(0.85, True, mode="SIM")
    c = calibrate(0.85, mode="SIM")
    assert c["total_samples"] >= ISOTONIC_MIN_TOTAL
    assert c["method"] == "isotonic"
