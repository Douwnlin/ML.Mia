import time
from datetime import datetime, timezone

from core.config_runtime import clamp_runtime_config
from core.logger import log_event
from core.response_decay import apply_decay
from core.response_memory import log_response
from core.scenario_responses import apply_scenario_response


class AutoResponseEngine:
    def __init__(self):
        self.active_responses: list[dict] = []
        self.last_applied: dict = {}
        self._last_event_ts: dict[str, float] = {}
        self._dedupe_seconds = 300.0
        self._pending_learning: list[dict] = []

    def _record(self, event_type: str, action: str, scenario: str, learning_source: str) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        row = {"time": now_iso, "event": event_type, "action": action, "scenario": scenario, "learning_source": learning_source}
        self.active_responses.append(row)
        if len(self.active_responses) > 200:
            self.active_responses = self.active_responses[-200:]
        self.last_applied = dict(row)
        log_event(
            f"Auto-response: {event_type} -> {action} ({learning_source})",
            "WARNING",
            meta={"event": event_type, "action": action, "scenario": scenario, "learning_source": learning_source},
        )

    def _apply_action(self, action_key: str, event_type: str, scenario: str, config: dict) -> tuple[dict, str]:
        out = clamp_runtime_config(config)
        et = str(event_type or "").upper()
        # Drawdown critical path: never use learned "pause_trading" — scenario handler is authoritative.
        if et == "CRITICAL_DRAWDOWN":
            out, tag = apply_scenario_response("CRITICAL_DRAWDOWN", scenario, out)
            desc = {
                "critical_risk_tighten": "Critical drawdown: tighten entries, shrink size (trading continues)",
            }.get(tag, "Critical drawdown adjustment")
            return clamp_runtime_config(out), desc
        key = str(action_key or "").lower()
        action_desc = ""
        if key in {"reduce_size", "reduce_size_light", "reduce_size_strong"}:
            mult = 0.6 if key == "reduce_size" else 0.7 if key == "reduce_size_light" else 0.5
            out["size_multiplier"] = float(out["size_multiplier"] * mult)
            action_desc = "Reduced position size"
        elif key == "increase_cooldown":
            out["cooldown"] = int(max(out["cooldown"], 600))
            action_desc = "Cooldown increased"
        elif key == "tighten_entries":
            out["confidence_threshold"] = float(out["confidence_threshold"] + 0.1)
            action_desc = "Tightened entry rules"
        elif key == "pause_trading":
            out["trading_enabled"] = False
            action_desc = "Trading paused"
        else:
            out, key = apply_scenario_response(event_type, scenario, out)
            action_desc = "Scenario-based adjustment"
        return clamp_runtime_config(out), action_desc

    def handle(self, event: dict, state: dict, config: dict, scenario: str = "UNKNOWN", best_action: str | None = None) -> dict:
        event_type = str(event.get("type", "")).upper()
        if not event_type:
            return clamp_runtime_config(config)
        now = time.time()
        last_ts = float(self._last_event_ts.get(event_type, 0.0))
        if now - last_ts < self._dedupe_seconds:
            return clamp_runtime_config(config)

        base_cfg = clamp_runtime_config(config)
        learning_source = "historical" if best_action else "scenario_default"
        action_key = best_action or ""
        out, action_desc = self._apply_action(action_key, event_type, scenario, base_cfg)
        if action_desc:
            self._last_event_ts[event_type] = now
            self._record(event_type, action_desc, scenario, learning_source)
            self._pending_learning.append(
                {
                    "time": now,
                    "event": event_type,
                    "action": action_key or "scenario_default",
                    "scenario": str(scenario or "UNKNOWN").upper(),
                    "baseline_pnl": float(state.get("pnl_total", 0.0) or 0.0),
                }
            )
            if len(self._pending_learning) > 300:
                self._pending_learning = self._pending_learning[-300:]
        return out

    def recover(self, config: dict) -> dict:
        return apply_decay(config)

    def evaluate_learning(self, current_pnl: float) -> list[dict]:
        now = time.time()
        matured: list[dict] = []
        pending: list[dict] = []
        for row in self._pending_learning:
            if now - float(row["time"]) < 120.0:
                pending.append(row)
                continue
            outcome = float(current_pnl) - float(row.get("baseline_pnl", 0.0) or 0.0)
            log_response(
                event=str(row.get("event", "")),
                action=str(row.get("action", "")),
                outcome=outcome,
                scenario=str(row.get("scenario", "UNKNOWN")),
            )
            matured.append(
                {
                    "event": row.get("event", ""),
                    "action": row.get("action", ""),
                    "scenario": row.get("scenario", "UNKNOWN"),
                    "outcome": outcome,
                }
            )
        self._pending_learning = pending
        return matured
