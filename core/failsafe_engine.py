import os


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        return int(float(raw))
    except ValueError:
        return default


def _inactivity_limit_seconds(execution_mode: str) -> int:
    """Avoid shutdown from 'no trades' when filters were overly strict; SIM looser than LIVE."""
    default = 14400 if execution_mode.upper() != "LIVE" else 7200
    return max(600, _env_int("FAILSAFE_INACTIVITY_SECONDS", default))


class FailSafeEngine:
    def __init__(self, errors: int = 0):
        self.errors = int(errors)
        self._last_decay_ts: float = 0.0
        self._hydrated_from_db: bool = False

    def hydrate_from_snapshot_once(self, snapshot: dict | None) -> None:
        """
        Apply persisted error count once per process (not every poll).
        Avoids re-inflating from DB each tick while still restoring after worker restart.
        """
        if self._hydrated_from_db:
            return
        self._hydrated_from_db = True
        if not isinstance(snapshot, dict):
            return
        try:
            self.errors = int(snapshot.get("errors", 0) or 0)
        except (TypeError, ValueError):
            self.errors = 0
        self.errors = max(0, self.errors)

    def reset_after_recovery(self) -> None:
        """Call after auto-recover or explicit healthy reset so failsafe can clear."""
        self.errors = 0
        self._hydrated_from_db = True

    def decay_errors(self, *, now_ts: float, interval_sec: float = 60.0, factor: float = 0.8) -> None:
        """Gradually reduce error count when the loop stays healthy (run ~once per minute)."""
        if interval_sec <= 0 or factor <= 0:
            return
        if self._last_decay_ts <= 0:
            self._last_decay_ts = float(now_ts)
            return
        if now_ts - self._last_decay_ts < float(interval_sec):
            return
        self._last_decay_ts = float(now_ts)
        self.errors = max(0, int(self.errors * float(factor)))

    def auto_clear_if_over_threshold(self) -> bool:
        """
        When errors exceed FAILSAFE_ERROR_AUTO_CLEAR_ABOVE (default 10), reset to 0.
        Set env to 0 to disable. Use after hydrate and from log_error so stale DB counts clear.
        """
        limit = _env_int("FAILSAFE_ERROR_AUTO_CLEAR_ABOVE", 10)
        if limit <= 0:
            return False
        if self.errors > limit:
            self.errors = 0
            return True
        return False

    def check(
        self,
        *,
        drawdown: float,
        trade_count: int,
        inactivity_seconds: float,
        data_feed_ok: bool,
        max_volatility: float,
        execution_mode: str = "SIM",
    ) -> str | None:
        """
        drawdown is passed in as a negative fraction (e.g. -0.12 for 12% underwater from peak).

        SIM/SANDBOX: only hard-stop on data-feed loss or repeated errors — never on drawdown /
        inactivity / vol / trade count (those are risk-mode handled). Use Stop in the UI to halt.

        LIVE: same soft defaults; set FAILSAFE_LIVE_STRICT=1 to enable legacy automatic shutdowns
        (drawdown, overtrading, inactivity, volatility). Drawdown kill-switch additionally requires
        FAILSAFE_SHUTDOWN_ON_DRAWDOWN=1.
        """
        mode = execution_mode.upper()
        sim_like = mode in {"SIM", "SANDBOX"}

        if sim_like:
            if not bool(data_feed_ok):
                return "SHUTDOWN: DATA FEED FAILURE"
            if self.errors > 5:
                return "SHUTDOWN: TOO MANY ERRORS"
            return None

        strict = _env_int("FAILSAFE_LIVE_STRICT", 0) == 1
        if not strict:
            if not bool(data_feed_ok):
                return "SHUTDOWN: DATA FEED FAILURE"
            if self.errors > 5:
                return "SHUTDOWN: TOO MANY ERRORS"
            return None

        dd = float(drawdown)
        if _env_int("FAILSAFE_SHUTDOWN_ON_DRAWDOWN", 0) == 1:
            max_dd = _env_float("FAILSAFE_MAX_DRAWDOWN", 0.25)
            if dd <= -max_dd or dd >= max_dd:
                return "SHUTDOWN: MAX DRAWDOWN"
        if self.errors > 5:
            return "SHUTDOWN: TOO MANY ERRORS"
        max_daily = _env_int("FAILSAFE_MAX_DAILY_TRADES", 25)
        if int(trade_count) > max_daily:
            return "SHUTDOWN: OVERTRADING"
        if float(inactivity_seconds) > float(_inactivity_limit_seconds(execution_mode)):
            return "SHUTDOWN: NO ACTIVITY (POSSIBLE FREEZE)"
        if not bool(data_feed_ok):
            return "SHUTDOWN: DATA FEED FAILURE"
        vol_limit = _env_float("FAILSAFE_MAX_VOLATILITY", 0.06)
        if float(max_volatility) > vol_limit:
            return "SHUTDOWN: EXTREME MARKET VOLATILITY"
        return None

    def log_error(self) -> None:
        self.errors += 1
        self.auto_clear_if_over_threshold()


def failsafe_trigger_cooldown_ok(last_trigger_ts: float, *, now_ts: float, cooldown_sec: float) -> bool:
    if cooldown_sec <= 0:
        return True
    return (float(now_ts) - float(last_trigger_ts)) >= float(cooldown_sec)
