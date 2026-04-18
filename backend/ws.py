import asyncio
import hashlib
import json
from datetime import datetime, timezone

from fastapi import WebSocket

from backend.services.decision_service import build_latest_decision
from core.runtime_health import record_heartbeat, traced_async
from core.system_control import is_function_disabled
from core.execution_timeframe import candle_timeframe_for_data
from core.persistence import load_orders, load_sim_audit_trades, load_sim_state, load_sim_trades
from data.candles import load_ohlcv


clients: set[WebSocket] = set()
# Per-connection UI chart focus (id(websocket) -> pair like BTC-USD)
client_chart_symbols: dict[int, str] = {}
last_decision_fingerprint_by_client: dict[int, str] = {}


def _exchange_symbol(symbol: str) -> str:
    return symbol.replace("-", "/")


def _default_chart_symbol() -> str:
    state = load_sim_state()
    sym = str(state.get("symbol") or "BTC-USD").strip()
    return sym.replace("/", "-")


def _portfolio_snapshot(state: dict) -> dict:
    """Cash / invested / gain_pot for WebSocket clients (sim ledger)."""
    equity_f = float(state.get("equity", 0.0) or 0.0)
    gain_pot_f = float(state.get("gain_pot", 0.0) or 0.0)
    exposure = float(state.get("current_exposure", 0.0) or 0.0)
    cash = max(0.0, equity_f - exposure)
    return {
        "cash": cash,
        "invested": exposure,
        "gain_pot": gain_pot_f,
        "equity": equity_f,
    }


def _snapshot() -> dict:
    state = load_sim_state()
    symbol = state.get("symbol", "BTC-USD")
    timeframe = candle_timeframe_for_data(state)
    candles = []
    try:
        df = load_ohlcv(symbol=_exchange_symbol(symbol), timeframe=timeframe, limit=120)
        candles = [
            {
                "time": int(item["timestamp"].timestamp()),
                "open": float(item["open"]),
                "high": float(item["high"]),
                "low": float(item["low"]),
                "close": float(item["close"]),
                "volume": float(item["volume"]),
            }
            for item in df.to_dict("records")
        ]
    except Exception:
        candles = []

    return {
        "type": "live_update",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "state": state,
        "trades": load_sim_trades(limit=100),
        "orders": load_orders(limit=50),
        "candles": candles,
        "portfolio": _portfolio_snapshot(state),
        "audit_trades": load_sim_audit_trades(limit=100),
    }


def _fingerprint(payload: dict) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _parse_chart_symbol_message(raw: str) -> str | None:
    try:
        msg = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(msg, dict):
        return None
    if str(msg.get("type", "")).lower() != "chart":
        return None
    s = str(msg.get("symbol", "")).strip().replace("/", "-")
    return s or None


async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    clients.add(websocket)
    wid = id(websocket)
    try:
        while True:
            raw = await websocket.receive_text()
            sym = _parse_chart_symbol_message(raw)
            if sym:
                client_chart_symbols[wid] = sym
                last_decision_fingerprint_by_client.pop(wid, None)
    except Exception:
        pass
    finally:
        clients.discard(websocket)
        client_chart_symbols.pop(wid, None)
        last_decision_fingerprint_by_client.pop(wid, None)


async def broadcast(data: dict):
    stale: list[WebSocket] = []
    for client in clients:
        try:
            await client.send_json(data)
        except Exception:
            stale.append(client)
    for client in stale:
        clients.discard(client)


@traced_async("broadcast_decisions_per_client")
async def broadcast_decisions_per_client():
    """Each client gets build_latest_decision(symbol=their chart focus)."""
    if is_function_disabled("broadcast_decisions_per_client"):
        return
    stale: list[WebSocket] = []
    for client in list(clients):
        wid = id(client)
        sym = client_chart_symbols.get(wid) or _default_chart_symbol()
        decision = {"type": "decision", "data": build_latest_decision(symbol=sym)}
        fp = _fingerprint(decision)
        if last_decision_fingerprint_by_client.get(wid) == fp:
            continue
        last_decision_fingerprint_by_client[wid] = fp
        try:
            await client.send_json(decision)
        except Exception:
            stale.append(client)
    for client in stale:
        wid = id(client)
        clients.discard(client)
        client_chart_symbols.pop(wid, None)
        last_decision_fingerprint_by_client.pop(wid, None)


@traced_async("broadcast_loop")
async def broadcast_loop(poll_seconds: float = 2.0):
    last_hash = ""
    while True:
        if is_function_disabled("broadcast_loop"):
            record_heartbeat("broadcast_loop", latency_ms=0.0)
            await asyncio.sleep(poll_seconds)
            continue
        payload = _snapshot()
        current_hash = _fingerprint(payload)
        if current_hash != last_hash:
            last_hash = current_hash
            await broadcast(payload)
        await broadcast_decisions_per_client()
        record_heartbeat("broadcast_loop", latency_ms=0.0)
        await asyncio.sleep(poll_seconds)
