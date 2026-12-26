import logging
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Body, HTTPException, Query

from analysis.capital_curve import build_capital_curve_from_trades
from backend.api.schemas import ActionResponse, BotStatus, PortfolioResponse
from backend.services.account_service import deposit_funds, get_account_overview, reconcile_account_metrics, withdraw_funds
from backend.services.debug_service import export_state
from backend.services.decision_service import build_latest_decision
from backend.services.analytics_service import get_analytics_snapshot
from backend.db.queries import load_trades
from backend.services.metrics_service import (
    get_portfolio_data,
    get_sim_portfolio_data,
    get_sim_trade_markers,
    get_trade_markers,
    scenario_heatmap,
)
from backend.services.trading_service import (
    get_execution_mode,
    get_status,
    set_execution_mode,
    start_bot,
    stop_bot,
    sync_exchange_state,
)
from core.config_runtime import clamp_runtime_config
from core.persistence import load_capital_snapshots, load_sim_state, load_sim_trades, save_sim_state
from core.logger import get_alerts, get_logs
from core.telegram_notify import send_telegram_message, telegram_configured
from core.replay import clear_replay, get_replay
from core.user_alerts import add_rule, delete_rule, get_rules
from core.execution_timeframe import ALLOWED_EXECUTION_TIMEFRAMES, candle_timeframe_for_data, normalize_execution_timeframe
from core.restart_pipeline import restart_pipeline
from core.runtime_health import get_runtime_health_snapshot
from core.system_control import apply_control_action, get_control_state, get_system_state, toggle_safe_mode
from core.markets import MAX_SYMBOLS
from data.candles import load_ohlcv
from core.scanner_runtime import run_scan_markets as run_scan_markets_core
from data.coinbase_markets import top_performing_spot_markets
from data.coinbase_price import get_last_price as coinbase_last_price

logger = logging.getLogger(__name__)

router = APIRouter()


def _runtime_health_fallback(error: str) -> dict[str, object]:
    """Never 500: dashboard polls this every 2s; return empty health + diagnostic."""
    from core.runtime_health import CORE_RUNTIME_ROWS, FRESH_ONLINE_MS, STALE_MS

    functions: list[dict[str, object]] = []
    for key, group in CORE_RUNTIME_ROWS:
        functions.append(
            {
                "name": key,
                "group": group,
                "status": "OFFLINE",
                "lastCalled": 0,
                "success": True,
                "error": None,
                "latency": None,
            }
        )
    return {
        "functions": functions,
        "pipeline": "ERROR",
        "stale_ms": STALE_MS,
        "fresh_online_ms": FRESH_ONLINE_MS,
        "now_ms": int(time.time() * 1000),
        "snapshot_error": error,
        "stability_score": 0,
        "stability_simple_score": 0,
        "stability_mode": "HALT",
    }


def _exchange_symbol(symbol: str) -> str:
    return symbol.replace("-", "/")


@router.get("/status", response_model=BotStatus)
def status() -> BotStatus:
    return BotStatus(**get_status())


@router.get("/portfolio", response_model=PortfolioResponse)
def portfolio() -> PortfolioResponse:
    return PortfolioResponse(**get_portfolio_data())


@router.post("/trade/start", response_model=ActionResponse)
def start() -> ActionResponse:
    start_bot()
    return ActionResponse(message="Bot started")


@router.post("/trade/stop", response_model=ActionResponse)
def stop() -> ActionResponse:
    stop_bot()
    return ActionResponse(message="Bot stopped")


@router.get("/execution/mode")
def execution_mode() -> dict:
    return get_execution_mode()


@router.post("/execution/mode")
def execution_mode_set(payload: dict) -> dict:
    mode = str(payload.get("mode", "SIM"))
    try:
        return set_execution_mode(mode)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/execution/sync")
def execution_sync() -> dict:
    try:
        return sync_exchange_state()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/chart/decisions")
def chart_decisions(symbol: str = Query("BTC-USD", description="Pair e.g. BTC-USD")) -> list[dict]:
    """Per-candle ensemble decision (buy / sell / hold) for chart markers; stored in runtime_config by sim_runner."""
    state = load_sim_state()
    rc = state.get("runtime_config") or {}
    raw = rc.get("chart_decisions") or []
    if not isinstance(raw, list):
        return []
    sym = str(symbol).strip().replace("/", "-")
    out = [x for x in raw if isinstance(x, dict) and str(x.get("symbol", "")).replace("/", "-") == sym]
    # One marker per bar: last wins (avoids stacked labels if storage had duplicates).
    by_ts: dict[int, dict] = {}
    for x in out:
        try:
            ts = int(float(x.get("timestamp") or 0))
        except (TypeError, ValueError):
            continue
        by_ts[ts] = x
    ordered = [by_ts[k] for k in sorted(by_ts.keys())]
    return ordered[-200:]


@router.get("/candles")
def candles(symbol: str = "BTC-USD", timeframe: str = "1m", limit: int = 300) -> list[dict]:
    raw = (timeframe or "1m").strip().lower()
    if raw == "auto":
        tf = candle_timeframe_for_data(load_sim_state())
    else:
        tf = normalize_execution_timeframe(timeframe)
    df = load_ohlcv(symbol=_exchange_symbol(symbol), timeframe=tf, limit=limit)
    if df is None or df.empty:
        return []
    rows = []
    for item in df.to_dict("records"):
        ts = item["timestamp"]
        rows.append(
            {
                "time": int(ts.timestamp()),
                "open": float(item["open"]),
                "high": float(item["high"]),
                "low": float(item["low"]),
                "close": float(item["close"]),
                "volume": float(item["volume"]),
            }
        )
    return rows


@router.get("/trades")
def trades() -> list[dict]:
    """Live / exchange `trades` table — Home chart markers."""
    return get_trade_markers()


@router.get("/sim/trades")
def sim_trades_markers() -> list[dict]:
    """Paper `sim_trades` — optional chart markers aligned with simulation ledger."""
    return get_sim_trade_markers()


@router.get("/heatmap")
def heatmap() -> dict[str, dict[str, float]]:
    return scenario_heatmap()


@router.get("/decision")
def decision(symbol: str | None = Query(None, description="Chart pair (e.g. BTC-USD); aligns with /chart/decisions")) -> dict:
    return build_latest_decision(symbol=symbol)


@router.get("/debug/state")
def debug_state() -> dict:
    return export_state()


@router.get("/sim/portfolio", response_model=PortfolioResponse)
def sim_portfolio() -> PortfolioResponse:
    return PortfolioResponse(**get_sim_portfolio_data())


@router.post("/assets")
def set_assets(assets: list[str]) -> dict[str, object]:
    cleaned = [str(a).strip() for a in assets if str(a).strip()]
    if not cleaned:
        raise HTTPException(status_code=400, detail="At least one asset is required.")
    selected = cleaned[:MAX_SYMBOLS]
    save_sim_state(symbols=selected)
    return {"status": "ok", "assets": selected}


@router.get("/markets")
def get_markets(
    limit: int = Query(200, ge=1, le=500, description="Max spot pairs; ranked by 24h % change (all quotes)."),
) -> list[str]:
    try:
        return top_performing_spot_markets(limit=limit)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Markets unavailable: {exc}") from exc


@router.get("/scanner/multi-tf")
def get_multi_tf_scanner() -> list[dict]:
    """Last multi-TF intelligence snapshot (from sim loop runtime_config)."""
    state = load_sim_state()
    rc = state.get("runtime_config") or {}
    raw = rc.get("multi_tf_scanner")
    return raw if isinstance(raw, list) else []


@router.get("/runtime-health")
def runtime_health() -> dict[str, object]:
    """Core pipeline observability (strict allowlist in core/runtime_health.py)."""
    try:
        return get_runtime_health_snapshot()
    except Exception as exc:
        logger.exception("runtime-health snapshot failed")
        return _runtime_health_fallback(str(exc))


@router.get("/system-state")
def system_state() -> dict[str, object]:
    return get_system_state()


@router.get("/control-state")
def control_state() -> dict[str, object]:
    return get_control_state()


@router.post("/control-action")
def control_action(payload: dict) -> dict[str, object]:
    name = str(payload.get("name") or "").strip()
    action = str(payload.get("action") or "").strip()
    if not name or not action:
        raise HTTPException(status_code=400, detail="name and action are required.")
    try:
        return apply_control_action(name, action)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/toggle-safe-mode")
def toggle_safe_mode_endpoint() -> dict[str, object]:
    try:
        return toggle_safe_mode()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/restart-pipeline")
def restart_pipeline_endpoint(payload: dict | None = Body(default=None)) -> dict[str, object]:
    body = payload if isinstance(payload, dict) else {}
    reset_sim = bool(body.get("reset_sim", False))
    return restart_pipeline(reset_sim_state=reset_sim)


@router.post("/system-scan")
def system_scan() -> dict[str, str]:
    """Build debug report, write `mia_scan_report.txt` at project root, return text for clipboard."""
    from core.system_scanner import run_system_scan

    try:
        return run_system_scan()
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Failed to write scan report: {exc}") from exc


@router.get("/markets/scan")
def scan_markets(
    limit: int = Query(5, ge=1, le=5, description="Top N by 24h quote volume (max 5 for dashboard)"),
    include_rotation: bool = Query(False, description="Include asset_rotation snapshot from sim state (UI)"),
) -> dict[str, object]:
    """Auto-select most liquid spot pairs (Coinbase 24h quote volume)."""
    try:
        return run_scan_markets_core(limit=limit, include_rotation=include_rotation)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Scan failed: {exc}") from exc


@router.get("/markets/rotation")
def asset_rotation_status() -> dict[str, object]:
    """Active rotation set, scores, disabled assets (from persisted runtime_config)."""
    st = load_sim_state()
    rc = clamp_runtime_config(st.get("runtime_config") or {})
    return {
        "asset_rotation": rc.get("asset_rotation"),
        "asset_rotation_enabled": bool(rc.get("asset_rotation_enabled")),
        "symbols": st.get("symbols") or [],
        "symbol": st.get("symbol"),
    }


@router.get("/price")
def get_spot_price(symbol: str = Query("BTC-USD", description="e.g. BTC-USD")) -> dict[str, object]:
    try:
        return {"symbol": symbol, "price": coinbase_last_price(symbol)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/timeframe")
def set_timeframe_endpoint(payload: dict) -> dict[str, object]:
    """Persist execution candle timeframe for sim_runner + chart (1m / 5m / 15m / auto)."""
    raw = str(payload.get("timeframe", "")).strip()
    if raw not in ALLOWED_EXECUTION_TIMEFRAMES and raw != "10m":
        raise HTTPException(status_code=400, detail="timeframe must be one of: 1m, 5m, 15m, auto")
    tf = normalize_execution_timeframe(raw)
    save_sim_state(timeframe=tf)
    return {"status": "ok", "timeframe": tf}


@router.post("/set-asset")
def set_asset_endpoint(payload: dict) -> dict[str, object]:
    """Set bot + chart symbol(s). Single symbol or up to MAX_SYMBOLS (same rule as /assets)."""
    raw_assets = payload.get("assets")
    if isinstance(raw_assets, list) and len(raw_assets) > 0:
        cleaned: list[str] = []
        for a in raw_assets[:MAX_SYMBOLS]:
            s = str(a).strip().replace("/", "-")
            if s:
                cleaned.append(s)
        if not cleaned:
            raise HTTPException(status_code=400, detail="Invalid assets list")
        save_sim_state(symbols=cleaned)
        return {"status": "ok", "assets": cleaned}
    symbol = str(payload.get("symbol", "")).strip()
    if not symbol:
        raise HTTPException(status_code=400, detail="symbol or assets required")
    normalized = symbol.replace("/", "-")
    save_sim_state(symbols=[normalized])
    return {"status": "ok", "assets": [normalized]}


@router.get("/account")
def account(scope: str = Query("simulation", description="home or simulation")) -> dict:
    s = (scope or "simulation").lower().strip()
    if s not in ("home", "simulation", "live"):
        raise HTTPException(status_code=400, detail="scope must be home or simulation")
    return get_account_overview("home" if s in ("home", "live") else "simulation")


@router.get("/analytics/metrics")
def analytics_metrics(limit: int = Query(2000, ge=10, le=10000)) -> dict[str, object]:
    """Aggregated PnL, win rate, Sharpe proxy, strategy breakdown; last 50 trades for UI."""
    return get_analytics_snapshot(limit=limit)


@router.get("/capital_curve")
def capital_curve(
    scope: str = Query(
        "simulation",
        description="`home` = live Coinbase ledger; `simulation` = paper / fictional funds.",
    ),
) -> list[dict]:
    s = (scope or "simulation").lower().strip()
    if s in ("live", "coinbase"):
        s = "home"
    if s not in ("home", "simulation"):
        raise HTTPException(status_code=400, detail="scope must be home or simulation")
    if s == "home":
        snapshots = load_capital_snapshots(limit=5000, ledger="home")
        if snapshots:
            return snapshots
        state = load_sim_state()
        base_capital = float(state.get("home_starting_capital", 0.0) or 0.0)
        trades = load_trades()
        return build_capital_curve_from_trades(base_capital=base_capital, trades=trades)
    snapshots = load_capital_snapshots(limit=5000, ledger="simulation")
    if snapshots:
        return snapshots
    state = load_sim_state()
    base_capital = float(state.get("starting_capital", 0.0) or 0.0)
    trades = load_sim_trades(limit=5000)
    return build_capital_curve_from_trades(base_capital=base_capital, trades=trades)


@router.post("/deposit")
def deposit(payload: dict) -> dict:
    amount = float(payload.get("amount", 0.0) or 0.0)
    if amount <= 0:
        raise HTTPException(status_code=400, detail="Deposit amount must be positive.")
    scope = str(payload.get("scope", "simulation") or "simulation")
    return deposit_funds(amount, scope=scope)


@router.post("/withdraw")
def withdraw(payload: dict) -> dict:
    amount = float(payload.get("amount", 0.0) or 0.0)
    if amount <= 0:
        raise HTTPException(status_code=400, detail="Withdrawal amount must be positive.")
    source = str(payload.get("source", "gains") or "gains")
    scope = str(payload.get("scope", "simulation") or "simulation")
    try:
        return withdraw_funds(amount, source=source, scope=scope)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/reconcile-metrics")
def reconcile_metrics(scope: str = "simulation") -> dict:
    """Recompute drawdown / peak / recovery from balances + withdrawal counters (fixes stale DB after bugs or old runs)."""
    return reconcile_account_metrics(scope=scope)


@router.post("/account/display-currency")
def set_display_currency(payload: dict) -> dict[str, object]:
    """
    Persist UI display currency for API-scaled money fields. Book remains USD for *-USD strategies.
    Body: { "currency": "GBP" } or { "display_currency": "GBP", "display_fx_per_usd": 0.79 }
    Omit display_fx_per_usd to use env DISPLAY_FX_PER_USD or built-in table.
    """
    s = load_sim_state()
    rc = dict(s.get("runtime_config") or {})
    cur = str(payload.get("currency") or payload.get("display_currency") or "GBP").strip().upper()
    rc["display_currency"] = cur[:3] if len(cur) >= 3 else "GBP"
    if "display_fx_per_usd" in payload:
        fx = payload.get("display_fx_per_usd")
        if fx is None:
            rc.pop("display_fx_per_usd", None)
        else:
            rc["display_fx_per_usd"] = float(fx)
    rc = clamp_runtime_config(rc)
    save_sim_state(runtime_config=rc, updated_at=datetime.now(timezone.utc).isoformat())
    return {
        "ok": True,
        "display_currency": rc.get("display_currency"),
        "display_fx_per_usd": rc.get("display_fx_per_usd"),
    }


@router.post("/account/clear-failsafe-errors")
def clear_failsafe_errors() -> dict[str, object]:
    """Persist errors=0 and bump a nonce so the sim worker resets its in-memory FailSafeEngine counter."""
    s = load_sim_state()
    rc = dict(s.get("runtime_config") or {})
    try:
        rc["failsafe_errors_clear_nonce"] = int(rc.get("failsafe_errors_clear_nonce") or 0) + 1
    except (TypeError, ValueError):
        rc["failsafe_errors_clear_nonce"] = 1
    fs = dict(s.get("failsafe_snapshot") or {})
    fs["errors"] = 0
    save_sim_state(
        failsafe_snapshot=fs,
        runtime_config=rc,
        updated_at=datetime.now(timezone.utc).isoformat(),
    )
    return {"ok": True, "failsafe_errors_clear_nonce": rc["failsafe_errors_clear_nonce"], "failsafe_snapshot": fs}


@router.get("/auto-adjust/status")
def auto_adjust_status() -> dict[str, bool]:
    state = load_sim_state()
    return {"enabled": bool(state.get("auto_adjust_enabled", True))}


@router.post("/auto-adjust/toggle")
def auto_adjust_toggle(enabled: bool) -> dict[str, bool]:
    save_sim_state(auto_adjust_enabled=bool(enabled))
    return {"enabled": bool(enabled)}


@router.get("/replay")
def replay(limit: int = 1000) -> list[dict]:
    safe_limit = max(1, min(int(limit), 5000))
    return get_replay(limit=safe_limit)


@router.get("/logs")
def logs(limit: int = 100) -> list[dict]:
    return get_logs(limit=limit)


@router.get("/alerts")
def alerts(limit: int = 100) -> list[dict]:
    return get_alerts(limit=limit)


@router.post("/integrations/telegram/test")
def telegram_test() -> dict[str, str]:
    """Verify TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID / TELEGRAM_CHANNEL_ID from server env."""
    if not telegram_configured():
        raise HTTPException(
            status_code=400,
            detail="Telegram not configured. Set TELEGRAM_BOT_TOKEN (or TELEGRAM_TOKEN) and TELEGRAM_CHAT_ID and/or TELEGRAM_CHANNEL_ID on the API host.",
        )
    ok = send_telegram_message("Mia: Telegram test — alert channel is connected.")
    if not ok:
        raise HTTPException(
            status_code=502,
            detail="Telegram API rejected the message. Check the token, add the bot to the channel as admin, and verify chat/channel ids.",
        )
    return {"status": "ok", "message": "Test message sent."}


@router.get("/alert-rules")
def alert_rules_get() -> list[dict]:
    return get_rules()


@router.post("/alert-rules")
def alert_rules_add(payload: dict) -> dict:
    try:
        return add_rule(payload)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/alert-rules/{rule_id}")
def alert_rules_delete(rule_id: int) -> dict:
    if not delete_rule(rule_id):
        raise HTTPException(status_code=404, detail="Rule not found.")
    return {"status": "ok", "id": int(rule_id)}


@router.delete("/replay")
def replay_clear() -> dict[str, str]:
    clear_replay()
    return {"status": "ok"}
