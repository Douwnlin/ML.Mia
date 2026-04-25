"""Shared JSON Schema contracts: config coalescing + decision shape check."""

from __future__ import annotations

import pytest

from core.contract_json_schema import assert_decision_matches_contract, coalesce_external_config
from core.external_decision_config import prepare_external_request_payload


def test_coalesce_drops_invalid_typed_known_key():
    raw = {"maxPositionSize": "not-a-number", "max_position_size": 0.5}
    out, err = coalesce_external_config(raw)
    assert "maxPositionSize" in err[0] or "maxPositionSize" in "".join(err)
    assert out.get("max_position_size") == 0.5


def test_coalesce_passes_unknown_keys():
    raw = {"fooBar": 123, "maxPositionSize": 0.8}
    out, err = coalesce_external_config(raw)
    assert out.get("fooBar") == 123
    assert out.get("maxPositionSize") == 0.8
    assert not err


def test_prepare_then_clamp_roundtrip():
    p, ext, e = prepare_external_request_payload(
        {
            "symbol": "BTC-USD",
            "config": {"maxPositionSize": 0.9, "blockBuys": True},
        }
    )
    assert p["config"]["maxPositionSize"] == 0.9
    assert ext["max_position_size"] == 0.9
    assert ext["block_buys"] is True
    assert not e


def test_assert_decision_contract_sample():
    d = {
        "signal": "WAIT",
        "confidence": 0.0,
        "pwin": 0.5,
        "regime": "",
        "entryQuality": 0.0,
        "tradeGrade": "C",
        "positionSize": 0.0,
        "tp": 0.0,
        "sl": 0.02,
        "reasoning": ["ok"],
        "metadata": {
            "pwin": 0.5,
            "regime": "",
            "config_used": {},
            "strategy_agent": "",
        },
        "version": "1.1",
    }
    assert assert_decision_matches_contract(d) == []


@pytest.mark.skipif(
    __import__("importlib.util").util.find_spec("jsonschema") is None,
    reason="jsonschema optional",
)
def test_non_object_config():
    out, err = coalesce_external_config("bad")
    assert out == {}
    assert err
