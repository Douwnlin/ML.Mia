import sqlite3
import json
from datetime import datetime, timezone
from pathlib import Path

from core.utils.rounding import round2, round6

DB_PATH = Path("runtime/mia.db")
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

def get_conn():
    return sqlite3.connect(DB_PATH, check_same_thread=False)

def init_db():
    conn = get_conn()
    c = conn.cursor()

    c.execute("""
    CREATE TABLE IF NOT EXISTS trades (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp TEXT,
        symbol TEXT,
        scenario TEXT,
        side TEXT,
        entry REAL,
        exit REAL,
        pnl REAL
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS equity (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp TEXT,
        equity REAL
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS status (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        timestamp TEXT,
        symbol TEXT,
        regime TEXT,
        bot_running INTEGER,
        kill_switch INTEGER,
        model_accuracy REAL,
        model_conf REAL
    )
    """)

    c.execute("""
    INSERT OR IGNORE INTO status (id, timestamp, symbol, regime, bot_running, kill_switch, model_accuracy, model_conf)
    VALUES (1, '', '', '', 0, 0, NULL, NULL)
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS sim_state (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        running INTEGER,
        symbol TEXT,
        symbols TEXT,
        timeframe TEXT,
        starting_capital REAL,
        equity REAL,
        peak_equity REAL,
        drawdown REAL,
        drawdown_mode TEXT,
        recovery_drawdown REAL,
        recovery_mode TEXT,
        volatility_snapshot TEXT,
        correlation_snapshot TEXT,
        risk_warning TEXT,
        max_pos_pct REAL,
        current_exposure REAL,
        brain_score REAL,
        brain_mode TEXT,
        brain_max_exposure REAL,
        brain_max_positions INTEGER,
        gain_pot REAL,
        profit_lock_triggered TEXT,
        last_lock_amount REAL,
        market_sentiment TEXT,
        news_risk_score REAL,
        news_positive_score REAL,
        auto_adjust_enabled INTEGER,
        cooldown_snapshot TEXT,
        execution_snapshot TEXT,
        execution_mode TEXT,
        execution_daily_count INTEGER,
        execution_daily_date TEXT,
        exchange_sync_snapshot TEXT,
        failsafe_snapshot TEXT,
        system_status TEXT,
        shutdown_reason TEXT,
        runtime_config TEXT,
        auto_response_snapshot TEXT,
        updated_at TEXT
    )
    """)

    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN timeframe TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN symbols TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN current_exposure REAL")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN peak_equity REAL")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN drawdown REAL")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN drawdown_mode TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN recovery_drawdown REAL")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN recovery_mode TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN volatility_snapshot TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN correlation_snapshot TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN risk_warning TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN brain_score REAL")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN brain_mode TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN brain_max_exposure REAL")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN brain_max_positions INTEGER")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN gain_pot REAL")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN profit_lock_triggered TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN last_lock_amount REAL")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN market_sentiment TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN news_risk_score REAL")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN news_positive_score REAL")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN auto_adjust_enabled INTEGER")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN cooldown_snapshot TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN execution_snapshot TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN execution_mode TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN execution_daily_count INTEGER")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN execution_daily_date TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN exchange_sync_snapshot TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN failsafe_snapshot TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN system_status TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN shutdown_reason TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN runtime_config TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_state ADD COLUMN auto_response_snapshot TEXT")
    except sqlite3.OperationalError:
        pass
    for _col in (
        "home_equity REAL",
        "home_starting_capital REAL",
        "home_gain_pot REAL",
        "home_peak_equity REAL",
    ):
        try:
            c.execute(f"ALTER TABLE sim_state ADD COLUMN {_col}")
        except sqlite3.OperationalError:
            pass

    c.execute("""
    INSERT OR IGNORE INTO sim_state (id, running, symbol, symbols, timeframe, starting_capital, equity, peak_equity, drawdown, drawdown_mode, recovery_drawdown, recovery_mode, volatility_snapshot, correlation_snapshot, risk_warning, max_pos_pct, current_exposure, brain_score, brain_mode, brain_max_exposure, brain_max_positions, gain_pot, profit_lock_triggered, last_lock_amount, market_sentiment, news_risk_score, news_positive_score, auto_adjust_enabled, cooldown_snapshot, execution_snapshot, execution_mode, execution_daily_count, execution_daily_date, exchange_sync_snapshot, failsafe_snapshot, system_status, shutdown_reason, runtime_config, auto_response_snapshot, updated_at, home_equity, home_starting_capital, home_gain_pot, home_peak_equity)
    VALUES (1, 1, 'BTC-USD', '["BTC-USD"]', '1m', 10000, 10000, 10000, 0, 'NORMAL', 0, 'NORMAL', '{}', '{}', '', 0.02, 0, 0, 'OFF', 0, 0, 0, '[]', 0, 'NEUTRAL', 0, 0, 1, '{}', '{}', 'SIM', 0, '', '{}', '{}', 'RUNNING', '', '{}', '{}', '', 10000, 10000, 0, 10000)
    """)

    c.execute(
        """
        UPDATE sim_state
        SET home_equity = equity,
            home_starting_capital = starting_capital,
            home_gain_pot = COALESCE(gain_pot, 0),
            home_peak_equity = COALESCE(peak_equity, equity)
        WHERE id = 1 AND home_equity IS NULL
        """
    )

    c.execute("""
    CREATE TABLE IF NOT EXISTS sim_trades (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp TEXT,
        symbol TEXT,
        scenario TEXT,
        strategy TEXT,
        side TEXT,
        entry REAL,
        exit REAL,
        gross_pnl REAL,
        fees REAL,
        pnl REAL
    )
    """)
    try:
        c.execute("ALTER TABLE sim_trades ADD COLUMN gross_pnl REAL")
    except sqlite3.OperationalError:
        pass

    c.execute("""
    CREATE TABLE IF NOT EXISTS orders (
        id TEXT,
        symbol TEXT,
        side TEXT,
        status TEXT,
        retries INTEGER,
        filled_price REAL,
        timestamp TEXT
    )
    """)
    try:
        c.execute("ALTER TABLE sim_trades ADD COLUMN fees REAL")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute("ALTER TABLE sim_trades ADD COLUMN features_json TEXT")
    except sqlite3.OperationalError:
        pass
    for _col, _typ in (
        ("max_price_after_entry", "REAL"),
        ("min_price_after_entry", "REAL"),
        ("mfe_pct", "REAL"),
        ("mae_pct", "REAL"),
        ("duration_sec", "REAL"),
        ("trade_grade", "TEXT"),
        ("market_regime", "TEXT"),
        ("execution_mode", "TEXT"),
    ):
        try:
            c.execute(f"ALTER TABLE sim_trades ADD COLUMN {_col} {_typ}")
        except sqlite3.OperationalError:
            pass

    c.execute("""
    CREATE TABLE IF NOT EXISTS sim_audit_trades (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp TEXT,
        symbol TEXT,
        action TEXT,
        size REAL,
        price REAL,
        value REAL,
        pnl REAL,
        entry_value REAL,
        scenario TEXT,
        strategy TEXT
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS replay_steps (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp TEXT,
        payload TEXT
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        type TEXT,
        amount REAL,
        timestamp TEXT
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS capital_snapshots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp TEXT,
        equity REAL,
        gain_pot REAL,
        base_capital REAL,
        ledger TEXT DEFAULT 'simulation'
    )
    """)
    try:
        c.execute("ALTER TABLE capital_snapshots ADD COLUMN ledger TEXT DEFAULT 'simulation'")
    except sqlite3.OperationalError:
        pass
    c.execute(
        "UPDATE capital_snapshots SET ledger = 'simulation' WHERE ledger IS NULL OR ledger = ''"
    )

    c.execute("""
    CREATE TABLE IF NOT EXISTS logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp TEXT,
        level TEXT,
        message TEXT
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS alerts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp TEXT,
        level TEXT,
        message TEXT,
        meta TEXT
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS user_alert_rules (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        rule_type TEXT,
        condition TEXT,
        value REAL,
        enabled INTEGER,
        created_at TEXT
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS response_memory (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        event_type TEXT,
        action_key TEXT,
        scenario TEXT,
        outcome REAL,
        created_at TEXT
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS meta_memory (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        symbol TEXT,
        scenario TEXT,
        strategy TEXT,
        pnl REAL,
        created_at TEXT
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS agent_learning_buckets (
        mode TEXT NOT NULL,
        strategy TEXT NOT NULL,
        symbol TEXT NOT NULL,
        regime TEXT NOT NULL,
        trades INTEGER NOT NULL DEFAULT 0,
        wins INTEGER NOT NULL DEFAULT 0,
        pnl_sum REAL NOT NULL DEFAULT 0,
        mfe_sum REAL NOT NULL DEFAULT 0,
        mae_sum REAL NOT NULL DEFAULT 0,
        last_updated TEXT,
        PRIMARY KEY (mode, strategy, symbol, regime)
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS agent_pwin_rows (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        mode TEXT NOT NULL,
        win INTEGER NOT NULL,
        features_json TEXT NOT NULL,
        created_at TEXT
    )
    """)

    c.execute("""
    CREATE INDEX IF NOT EXISTS idx_agent_pwin_rows_mode_id
    ON agent_pwin_rows(mode, id DESC)
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS agent_pwin_model (
        mode TEXT PRIMARY KEY,
        coef_json TEXT NOT NULL,
        intercept REAL NOT NULL,
        feature_dim INTEGER NOT NULL,
        sample_count INTEGER NOT NULL,
        accuracy REAL NOT NULL,
        brier REAL NOT NULL,
        last_trained_at TEXT
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS agent_rl_rows (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        mode TEXT NOT NULL,
        action INTEGER NOT NULL,
        reward REAL NOT NULL,
        features_json TEXT NOT NULL,
        created_at TEXT
    )
    """)

    c.execute("""
    CREATE INDEX IF NOT EXISTS idx_agent_rl_rows_mode_id
    ON agent_rl_rows(mode, id DESC)
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS agent_rl_model (
        mode TEXT PRIMARY KEY,
        weights_json TEXT NOT NULL,
        feature_dim INTEGER NOT NULL,
        sample_count INTEGER NOT NULL,
        last_trained_at TEXT
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS confidence_calibration_bucket (
        mode TEXT NOT NULL,
        bucket_idx INTEGER NOT NULL,
        n INTEGER NOT NULL DEFAULT 0,
        wins INTEGER NOT NULL DEFAULT 0,
        sum_raw REAL NOT NULL DEFAULT 0.0,
        PRIMARY KEY (mode, bucket_idx)
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS strategy_agent_stats (
        mode TEXT NOT NULL,
        agent_id TEXT NOT NULL,
        trades INTEGER NOT NULL DEFAULT 0,
        wins INTEGER NOT NULL DEFAULT 0,
        pnl_sum REAL NOT NULL DEFAULT 0.0,
        max_dd_proxy REAL NOT NULL DEFAULT 0.0,
        last_updated TEXT,
        PRIMARY KEY (mode, agent_id)
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS learning_activity (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        last_trade_processed TEXT,
        last_learning_update TEXT,
        last_pwin_trained TEXT,
        last_auto_config TEXT,
        pwin_updated_flag INTEGER NOT NULL DEFAULT 0,
        auto_config_triggered_flag INTEGER NOT NULL DEFAULT 0,
        updated_at TEXT
    )
    """)

    conn.commit()
    conn.close()


def save_trade(trade: dict):
    conn = get_conn()
    c = conn.cursor()

    timestamp = trade.get("timestamp")
    if isinstance(timestamp, datetime):
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        timestamp = timestamp.isoformat()
    elif not isinstance(timestamp, str):
        timestamp = str(timestamp)

    c.execute("""
    INSERT INTO trades (timestamp, symbol, scenario, side, entry, exit, pnl)
    VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        timestamp,
        trade["symbol"],
        trade["scenario"],
        trade["side"],
        round2(trade["entry"]),
        round2(trade["exit"]),
        round2(trade["pnl"]),
    ))

    conn.commit()
    conn.close()


def save_equity(timestamp: str, equity: float):
    conn = get_conn()
    c = conn.cursor()

    c.execute("""
    INSERT INTO equity (timestamp, equity)
    VALUES (?, ?)
    """, (timestamp, round2(equity)))

    conn.commit()
    conn.close()


def save_status(snapshot: dict):
    conn = get_conn()
    c = conn.cursor()

    c.execute("""
    UPDATE status
    SET timestamp=?,
        symbol=?,
        regime=?,
        bot_running=?,
        kill_switch=?,
        model_accuracy=?,
        model_conf=?
    WHERE id=1
    """, (
        snapshot.get("timestamp", ""),
        snapshot.get("symbol", ""),
        snapshot.get("regime", ""),
        int(bool(snapshot.get("bot_running", False))),
        int(bool(snapshot.get("kill_switch", False))),
        snapshot.get("model_accuracy", None),
        snapshot.get("model_conf", None),
    ))

    conn.commit()
    conn.close()


def load_trades():
    conn = get_conn()
    c = conn.cursor()

    rows = c.execute("SELECT timestamp, symbol, scenario, side, entry, exit, pnl FROM trades").fetchall()
    conn.close()

    trades = []
    for r in rows:
        scenario = r[2]
        side = r[3]
        scenario_text = str(scenario or "")
        if "TREND" in scenario_text:
            strategy = "TREND"
        elif "RANGE" in scenario_text:
            strategy = "MR"
        else:
            strategy = "TREND" if side == "long" else "MR"
        trades.append(
            {
                "timestamp": r[0],
                "symbol": r[1],
                "scenario": scenario,
                "strategy": strategy,
                "side": side,
                "entry": r[4],
                "exit": r[5],
                "pnl": r[6],
            }
        )
    return trades


def load_equity():
    conn = get_conn()
    c = conn.cursor()

    rows = c.execute("SELECT timestamp, equity FROM equity").fetchall()
    conn.close()

    return [r[1] for r in rows]


def load_status():
    conn = get_conn()
    c = conn.cursor()
    row = c.execute("""
        SELECT timestamp, symbol, regime, bot_running, kill_switch, model_accuracy, model_conf
        FROM status WHERE id=1
    """).fetchone()
    conn.close()

    if not row:
        return {}

    return {
        "timestamp": row[0],
        "symbol": row[1],
        "regime": row[2],
        "bot_running": bool(row[3]),
        "kill_switch": bool(row[4]),
        "model_accuracy": row[5],
        "model_conf": row[6],
    }


def load_sim_state():
    conn = get_conn()
    c = conn.cursor()
    row = c.execute(
        "SELECT running, symbol, symbols, timeframe, starting_capital, equity, peak_equity, drawdown, drawdown_mode, recovery_drawdown, recovery_mode, volatility_snapshot, correlation_snapshot, risk_warning, max_pos_pct, current_exposure, brain_score, brain_mode, brain_max_exposure, brain_max_positions, gain_pot, profit_lock_triggered, last_lock_amount, market_sentiment, news_risk_score, news_positive_score, auto_adjust_enabled, cooldown_snapshot, execution_snapshot, execution_mode, execution_daily_count, execution_daily_date, exchange_sync_snapshot, failsafe_snapshot, system_status, shutdown_reason, runtime_config, auto_response_snapshot, updated_at, home_equity, home_starting_capital, home_gain_pot, home_peak_equity FROM sim_state WHERE id=1"
    ).fetchone()
    conn.close()
    if not row:
        return {}
    symbols = []
    if row[2]:
        try:
            symbols = json.loads(row[2])
        except (TypeError, json.JSONDecodeError):
            symbols = []
    if not symbols and row[1]:
        symbols = [row[1]]
    profit_lock_triggered = []
    if row[21]:
        try:
            profit_lock_triggered = [float(x) for x in json.loads(row[21])]
        except (TypeError, ValueError, json.JSONDecodeError):
            profit_lock_triggered = []
    volatility_snapshot = {}
    if row[11]:
        try:
            volatility_snapshot = json.loads(row[11])
        except (TypeError, ValueError, json.JSONDecodeError):
            volatility_snapshot = {}
    correlation_snapshot = {}
    if row[12]:
        try:
            correlation_snapshot = json.loads(row[12])
        except (TypeError, ValueError, json.JSONDecodeError):
            correlation_snapshot = {}
    cooldown_snapshot = {}
    if row[27]:
        try:
            cooldown_snapshot = json.loads(row[27])
        except (TypeError, ValueError, json.JSONDecodeError):
            cooldown_snapshot = {}
    execution_snapshot = {}
    if row[28]:
        try:
            execution_snapshot = json.loads(row[28])
        except (TypeError, ValueError, json.JSONDecodeError):
            execution_snapshot = {}
    exchange_sync_snapshot = {}
    if row[32]:
        try:
            exchange_sync_snapshot = json.loads(row[32])
        except (TypeError, ValueError, json.JSONDecodeError):
            exchange_sync_snapshot = {}
    failsafe_snapshot = {}
    if row[33]:
        try:
            failsafe_snapshot = json.loads(row[33])
        except (TypeError, ValueError, json.JSONDecodeError):
            failsafe_snapshot = {}
    runtime_config = {}
    if row[36]:
        try:
            runtime_config = json.loads(row[36])
        except (TypeError, ValueError, json.JSONDecodeError):
            runtime_config = {}
    auto_response_snapshot = {}
    if row[37]:
        try:
            auto_response_snapshot = json.loads(row[37])
        except (TypeError, ValueError, json.JSONDecodeError):
            auto_response_snapshot = {}
    return {
        "running": bool(row[0]),
        "symbol": row[1],
        "symbols": symbols,
        "timeframe": row[3],
        "starting_capital": row[4],
        "equity": row[5],
        "peak_equity": row[6] if row[6] is not None else row[5],
        "drawdown": row[7] if row[7] is not None else 0.0,
        "drawdown_mode": row[8] or "NORMAL",
        "recovery_drawdown": row[9] if row[9] is not None else 0.0,
        "recovery_mode": row[10] or "NORMAL",
        "volatility_snapshot": volatility_snapshot,
        "correlation_snapshot": correlation_snapshot,
        "risk_warning": row[13] or "",
        "max_pos_pct": row[14],
        "current_exposure": row[15] if row[15] is not None else 0.0,
        "brain_score": row[16] if row[16] is not None else 0.0,
        "brain_mode": row[17] or "OFF",
        "brain_max_exposure": row[18] if row[18] is not None else 0.0,
        "brain_max_positions": row[19] if row[19] is not None else 0,
        "gain_pot": row[20] if row[20] is not None else 0.0,
        "profit_lock_triggered": profit_lock_triggered,
        "last_lock_amount": row[22] if row[22] is not None else 0.0,
        "market_sentiment": row[23] or "NEUTRAL",
        "news_risk_score": row[24] if row[24] is not None else 0.0,
        "news_positive_score": row[25] if row[25] is not None else 0.0,
        "auto_adjust_enabled": bool(row[26]) if row[26] is not None else True,
        "cooldown_snapshot": cooldown_snapshot,
        "execution_snapshot": execution_snapshot,
        "execution_mode": (row[29] or "SIM"),
        "execution_daily_count": int(row[30] or 0),
        "execution_daily_date": str(row[31] or ""),
        "exchange_sync_snapshot": exchange_sync_snapshot,
        "failsafe_snapshot": failsafe_snapshot,
        "system_status": str(row[34] or "RUNNING"),
        "shutdown_reason": str(row[35] or ""),
        "runtime_config": runtime_config,
        "auto_response_snapshot": auto_response_snapshot,
        "updated_at": row[38],
        "home_equity": float(row[39]) if len(row) > 39 and row[39] is not None else None,
        "home_starting_capital": float(row[40]) if len(row) > 40 and row[40] is not None else None,
        "home_gain_pot": float(row[41]) if len(row) > 41 and row[41] is not None else None,
        "home_peak_equity": float(row[42]) if len(row) > 42 and row[42] is not None else None,
    }


def save_sim_state(
    running=None,
    symbol=None,
    symbols=None,
    timeframe=None,
    starting_capital=None,
    equity=None,
    peak_equity=None,
    drawdown=None,
    drawdown_mode=None,
    recovery_drawdown=None,
    recovery_mode=None,
    volatility_snapshot=None,
    correlation_snapshot=None,
    risk_warning=None,
    max_pos_pct=None,
    current_exposure=None,
    brain_score=None,
    brain_mode=None,
    brain_max_exposure=None,
    brain_max_positions=None,
    gain_pot=None,
    profit_lock_triggered=None,
    last_lock_amount=None,
    market_sentiment=None,
    news_risk_score=None,
    news_positive_score=None,
    auto_adjust_enabled=None,
    cooldown_snapshot=None,
    execution_snapshot=None,
    execution_mode=None,
    execution_daily_count=None,
    execution_daily_date=None,
    exchange_sync_snapshot=None,
    failsafe_snapshot=None,
    system_status=None,
    shutdown_reason=None,
    runtime_config=None,
    auto_response_snapshot=None,
    updated_at=None,
    home_equity=None,
    home_starting_capital=None,
    home_gain_pot=None,
    home_peak_equity=None,
):
    s = load_sim_state()
    running = s.get("running") if running is None else running
    current_symbols = s.get("symbols", [])
    if symbols is None:
        symbols = current_symbols
    if symbol is not None and not symbols:
        symbols = [symbol]
    if not symbols:
        symbols = [s.get("symbol", "BTC-USD")]
    symbols = [str(sym) for sym in symbols[:5]]
    symbol = symbols[0]
    timeframe = s.get("timeframe") if timeframe is None else timeframe
    starting_capital = s.get("starting_capital") if starting_capital is None else starting_capital
    equity = s.get("equity") if equity is None else equity
    peak_equity = s.get("peak_equity", equity) if peak_equity is None else peak_equity
    drawdown = s.get("drawdown", 0.0) if drawdown is None else drawdown
    drawdown_mode = s.get("drawdown_mode", "NORMAL") if drawdown_mode is None else drawdown_mode
    recovery_drawdown = s.get("recovery_drawdown", 0.0) if recovery_drawdown is None else recovery_drawdown
    recovery_mode = s.get("recovery_mode", "NORMAL") if recovery_mode is None else recovery_mode
    volatility_snapshot = s.get("volatility_snapshot", {}) if volatility_snapshot is None else volatility_snapshot
    correlation_snapshot = s.get("correlation_snapshot", {}) if correlation_snapshot is None else correlation_snapshot
    risk_warning = s.get("risk_warning", "") if risk_warning is None else risk_warning
    max_pos_pct = s.get("max_pos_pct") if max_pos_pct is None else max_pos_pct
    current_exposure = s.get("current_exposure", 0.0) if current_exposure is None else current_exposure
    brain_score = s.get("brain_score", 0.0) if brain_score is None else brain_score
    brain_mode = s.get("brain_mode", "OFF") if brain_mode is None else brain_mode
    brain_max_exposure = s.get("brain_max_exposure", 0.0) if brain_max_exposure is None else brain_max_exposure
    brain_max_positions = s.get("brain_max_positions", 0) if brain_max_positions is None else brain_max_positions
    gain_pot = s.get("gain_pot", 0.0) if gain_pot is None else gain_pot
    profit_lock_triggered = s.get("profit_lock_triggered", []) if profit_lock_triggered is None else profit_lock_triggered
    last_lock_amount = s.get("last_lock_amount", 0.0) if last_lock_amount is None else last_lock_amount
    market_sentiment = s.get("market_sentiment", "NEUTRAL") if market_sentiment is None else market_sentiment
    news_risk_score = s.get("news_risk_score", 0.0) if news_risk_score is None else news_risk_score
    news_positive_score = s.get("news_positive_score", 0.0) if news_positive_score is None else news_positive_score
    auto_adjust_enabled = s.get("auto_adjust_enabled", True) if auto_adjust_enabled is None else auto_adjust_enabled
    cooldown_snapshot = s.get("cooldown_snapshot", {}) if cooldown_snapshot is None else cooldown_snapshot
    execution_snapshot = s.get("execution_snapshot", {}) if execution_snapshot is None else execution_snapshot
    execution_mode = s.get("execution_mode", "SIM") if execution_mode is None else execution_mode
    execution_daily_count = s.get("execution_daily_count", 0) if execution_daily_count is None else execution_daily_count
    execution_daily_date = s.get("execution_daily_date", "") if execution_daily_date is None else execution_daily_date
    exchange_sync_snapshot = s.get("exchange_sync_snapshot", {}) if exchange_sync_snapshot is None else exchange_sync_snapshot
    failsafe_snapshot = s.get("failsafe_snapshot", {}) if failsafe_snapshot is None else failsafe_snapshot
    system_status = s.get("system_status", "RUNNING") if system_status is None else system_status
    shutdown_reason = s.get("shutdown_reason", "") if shutdown_reason is None else shutdown_reason
    runtime_config = s.get("runtime_config", {}) if runtime_config is None else runtime_config
    auto_response_snapshot = s.get("auto_response_snapshot", {}) if auto_response_snapshot is None else auto_response_snapshot
    updated_at = s.get("updated_at") if updated_at is None else updated_at
    home_equity = s.get("home_equity") if home_equity is None else home_equity
    if home_equity is None:
        home_equity = float(s.get("equity", 0.0) or 0.0)
    home_starting_capital = s.get("home_starting_capital") if home_starting_capital is None else home_starting_capital
    if home_starting_capital is None:
        home_starting_capital = float(s.get("starting_capital", 0.0) or 0.0)
    home_gain_pot = s.get("home_gain_pot") if home_gain_pot is None else home_gain_pot
    if home_gain_pot is None:
        home_gain_pot = float(s.get("gain_pot", 0.0) or 0.0)
    home_peak_equity = s.get("home_peak_equity") if home_peak_equity is None else home_peak_equity
    if home_peak_equity is None:
        home_peak_equity = float(home_equity)

    conn = get_conn()
    c = conn.cursor()
    c.execute("""
    UPDATE sim_state
    SET running=?, symbol=?, symbols=?, timeframe=?, starting_capital=?, equity=?, peak_equity=?, drawdown=?, drawdown_mode=?, recovery_drawdown=?, recovery_mode=?, volatility_snapshot=?, correlation_snapshot=?, risk_warning=?, max_pos_pct=?, current_exposure=?, brain_score=?, brain_mode=?, brain_max_exposure=?, brain_max_positions=?, gain_pot=?, profit_lock_triggered=?, last_lock_amount=?, market_sentiment=?, news_risk_score=?, news_positive_score=?, auto_adjust_enabled=?, cooldown_snapshot=?, execution_snapshot=?, execution_mode=?, execution_daily_count=?, execution_daily_date=?, exchange_sync_snapshot=?, failsafe_snapshot=?, system_status=?, shutdown_reason=?, runtime_config=?, auto_response_snapshot=?, updated_at=?, home_equity=?, home_starting_capital=?, home_gain_pot=?, home_peak_equity=?
    WHERE id=1
    """, (
        int(bool(running)),
        symbol,
        json.dumps(symbols),
        timeframe,
        float(starting_capital),
        float(equity),
        float(peak_equity),
        float(drawdown),
        str(drawdown_mode),
        float(recovery_drawdown),
        str(recovery_mode),
        json.dumps(volatility_snapshot),
        json.dumps(correlation_snapshot),
        str(risk_warning),
        float(max_pos_pct),
        float(current_exposure),
        float(brain_score),
        str(brain_mode),
        float(brain_max_exposure),
        int(brain_max_positions),
        float(gain_pot),
        json.dumps([float(x) for x in profit_lock_triggered]),
        float(last_lock_amount),
        str(market_sentiment),
        float(news_risk_score),
        float(news_positive_score),
        int(bool(auto_adjust_enabled)),
        json.dumps(cooldown_snapshot),
        json.dumps(execution_snapshot),
        str(execution_mode),
        int(execution_daily_count),
        str(execution_daily_date),
        json.dumps(exchange_sync_snapshot),
        json.dumps(failsafe_snapshot),
        str(system_status),
        str(shutdown_reason),
        json.dumps(runtime_config),
        json.dumps(auto_response_snapshot),
        updated_at,
        float(home_equity),
        float(home_starting_capital),
        float(home_gain_pot),
        float(home_peak_equity),
    ))
    ts = updated_at or datetime.now(timezone.utc).isoformat()
    c.execute(
        """
        INSERT INTO capital_snapshots (timestamp, equity, gain_pot, base_capital, ledger)
        VALUES (?, ?, ?, ?, ?)
        """,
        (ts, round2(equity), round2(gain_pot), round2(starting_capital), "simulation"),
    )
    c.execute(
        """
        INSERT INTO capital_snapshots (timestamp, equity, gain_pot, base_capital, ledger)
        VALUES (?, ?, ?, ?, ?)
        """,
        (ts, round2(home_equity), round2(home_gain_pot), round2(home_starting_capital), "home"),
    )
    for ledger in ("simulation", "home"):
        c.execute(
            """
            DELETE FROM capital_snapshots
            WHERE ledger = ? AND id NOT IN (
                SELECT id FROM (
                    SELECT id FROM capital_snapshots WHERE ledger = ? ORDER BY id DESC LIMIT 5000
                )
            )
            """,
            (ledger, ledger),
        )
    conn.commit()
    conn.close()


def insert_sim_trade(trade: dict):
    conn = get_conn()
    c = conn.cursor()
    fj = trade.get("features_json")
    if fj is not None and not isinstance(fj, str):
        fj = json.dumps(fj)
    _mpx = trade.get("max_price_after_entry")
    _mnx = trade.get("min_price_after_entry")
    _mfe = trade.get("mfe_pct")
    _mae = trade.get("mae_pct")
    _dur = trade.get("duration_sec")
    _tg = trade.get("trade_grade")
    _mr = trade.get("market_regime")
    _em = trade.get("execution_mode")
    try:
        c.execute(
            """
        INSERT INTO sim_trades (
            timestamp, symbol, scenario, strategy, side, entry, exit, gross_pnl, fees, pnl, features_json,
            max_price_after_entry, min_price_after_entry, mfe_pct, mae_pct, duration_sec,
            trade_grade, market_regime, execution_mode
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
            (
                trade.get("timestamp"),
                trade.get("symbol"),
                trade.get("scenario"),
                trade.get("strategy"),
                trade.get("side"),
                round6(trade.get("entry", 0.0)),
                round6(trade.get("exit", 0.0)),
                round2(trade.get("gross_pnl", trade.get("pnl", 0.0))),
                round2(trade.get("fees", 0.0)),
                round2(trade.get("pnl", 0.0)),
                fj,
                None if _mpx is None else round6(float(_mpx)),
                None if _mnx is None else round6(float(_mnx)),
                None if _mfe is None else float(_mfe),
                None if _mae is None else float(_mae),
                None if _dur is None else float(_dur),
                _tg,
                _mr,
                _em,
            ),
        )
    except sqlite3.OperationalError:
        try:
            c.execute("""
        INSERT INTO sim_trades (timestamp, symbol, scenario, strategy, side, entry, exit, gross_pnl, fees, pnl, features_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
                trade.get("timestamp"),
                trade.get("symbol"),
                trade.get("scenario"),
                trade.get("strategy"),
                trade.get("side"),
                round6(trade.get("entry", 0.0)),
                round6(trade.get("exit", 0.0)),
                round2(trade.get("gross_pnl", trade.get("pnl", 0.0))),
                round2(trade.get("fees", 0.0)),
                round2(trade.get("pnl", 0.0)),
                fj,
            ))
        except sqlite3.OperationalError:
            c.execute("""
        INSERT INTO sim_trades (timestamp, symbol, scenario, strategy, side, entry, exit, gross_pnl, fees, pnl)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
                trade.get("timestamp"),
                trade.get("symbol"),
                trade.get("scenario"),
                trade.get("strategy"),
                trade.get("side"),
                round6(trade.get("entry", 0.0)),
                round6(trade.get("exit", 0.0)),
                round2(trade.get("gross_pnl", trade.get("pnl", 0.0))),
                round2(trade.get("fees", 0.0)),
                round2(trade.get("pnl", 0.0)),
            ))
    conn.commit()
    conn.close()


def save_order(order: dict):
    conn = get_conn()
    c = conn.cursor()

    c.execute("""
        INSERT INTO orders (id, symbol, side, status, retries, filled_price, timestamp)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        order.get("exchange_id") or order.get("id"),
        order.get("symbol"),
        order.get("side"),
        order.get("status"),
        int(order.get("retries", 0)),
        order.get("filled_price"),
        order.get("timestamp") or datetime.now(timezone.utc).isoformat(),
    ))

    conn.commit()
    conn.close()


def load_sim_trades(limit=2000):
    conn = get_conn()
    c = conn.cursor()
    try:
        rows = c.execute("""
        SELECT timestamp, symbol, scenario, strategy, side, entry, exit, gross_pnl, fees, pnl, features_json,
               max_price_after_entry, min_price_after_entry, mfe_pct, mae_pct, duration_sec,
               trade_grade, market_regime, execution_mode
        FROM sim_trades
        ORDER BY id DESC
        LIMIT ?
    """, (limit,)).fetchall()
    except sqlite3.OperationalError:
        try:
            rows = c.execute("""
        SELECT timestamp, symbol, scenario, strategy, side, entry, exit, gross_pnl, fees, pnl, features_json
        FROM sim_trades
        ORDER BY id DESC
        LIMIT ?
    """, (limit,)).fetchall()
        except sqlite3.OperationalError:
            rows = c.execute("""
        SELECT timestamp, symbol, scenario, strategy, side, entry, exit, gross_pnl, fees, pnl
        FROM sim_trades
        ORDER BY id DESC
        LIMIT ?
    """, (limit,)).fetchall()
    conn.close()
    out = []
    for r in rows:
        item = {
            "timestamp": r[0],
            "symbol": r[1],
            "scenario": r[2],
            "strategy": r[3],
            "side": r[4],
            "entry": r[5],
            "exit": r[6],
            "gross_pnl": r[7] if r[7] is not None else r[9],
            "fees": r[8] if r[8] is not None else 0.0,
            "pnl": r[9],
        }
        if len(r) > 10 and r[10] is not None:
            item["features_json"] = r[10]
        if len(r) > 18:
            if r[11] is not None:
                item["max_price_after_entry"] = r[11]
            if r[12] is not None:
                item["min_price_after_entry"] = r[12]
            if r[13] is not None:
                item["mfe_pct"] = r[13]
            if r[14] is not None:
                item["mae_pct"] = r[14]
            if r[15] is not None:
                item["duration_sec"] = r[15]
            if r[16] is not None:
                item["trade_grade"] = r[16]
            if r[17] is not None:
                item["market_regime"] = r[17]
            if r[18] is not None:
                item["execution_mode"] = r[18]
        out.append(item)
    return out


def insert_sim_audit_trade(trade: dict):
    """Single execution leg (BUY/SELL) for terminal-style audit log."""
    conn = get_conn()
    c = conn.cursor()
    ts = trade.get("timestamp")
    if isinstance(ts, datetime):
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        ts = ts.isoformat()
    elif not isinstance(ts, str):
        ts = datetime.now(timezone.utc).isoformat()
    c.execute(
        """
        INSERT INTO sim_audit_trades (
            timestamp, symbol, action, size, price, value, pnl, entry_value, scenario, strategy
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            ts,
            str(trade.get("symbol", "")),
            str(trade.get("action", "")).upper(),
            round6(trade.get("size", 0.0) or 0.0),
            round2(trade.get("price", 0.0) or 0.0),
            round2(trade.get("value", 0.0) or 0.0),
            round2(trade.get("pnl", 0.0) or 0.0),
            round2(trade.get("entry_value", 0.0) or 0.0),
            trade.get("scenario"),
            trade.get("strategy"),
        ),
    )
    conn.commit()
    conn.close()


def save_sim_leg_trade(trade: dict) -> None:
    """Alias for paper execution legs — same shape as insert_sim_audit_trade."""
    insert_sim_audit_trade(trade)


def load_sim_audit_trades(limit: int = 500) -> list[dict]:
    conn = get_conn()
    c = conn.cursor()
    rows = c.execute(
        """
        SELECT timestamp, symbol, action, size, price, value, pnl, entry_value, scenario, strategy
        FROM sim_audit_trades
        ORDER BY id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    conn.close()
    return [
        {
            "timestamp": r[0],
            "symbol": r[1],
            "action": r[2],
            "size": r[3],
            "price": r[4],
            "value": r[5],
            "pnl": r[6],
            "entry_value": r[7],
            "scenario": r[8],
            "strategy": r[9],
        }
        for r in rows
    ]


def load_orders(limit=20):
    conn = get_conn()
    c = conn.cursor()
    rows = c.execute("""
        SELECT id, symbol, side, status, retries, filled_price, timestamp
        FROM orders
        ORDER BY timestamp DESC
        LIMIT ?
    """, (limit,)).fetchall()
    conn.close()
    return [
        {
            "id": r[0],
            "symbol": r[1],
            "side": r[2],
            "status": r[3],
            "retries": r[4],
            "filled_price": r[5],
            "timestamp": r[6],
        }
        for r in rows
    ]


def reset_sim(starting_capital=10000, symbol="BTC-USD", symbols=None, max_pos_pct=0.02, timeframe="1m"):
    conn = get_conn()
    c = conn.cursor()
    c.execute("DELETE FROM sim_trades")
    try:
        c.execute("DELETE FROM sim_audit_trades")
    except sqlite3.OperationalError:
        pass
    c.execute("DELETE FROM meta_memory")
    conn.commit()
    conn.close()
    save_sim_state(
        running=False,
        symbol=symbol,
        symbols=symbols if symbols is not None else [symbol],
        timeframe=timeframe,
        starting_capital=starting_capital,
        equity=starting_capital,
        peak_equity=starting_capital,
        drawdown=0.0,
        drawdown_mode="NORMAL",
        recovery_drawdown=0.0,
        recovery_mode="NORMAL",
        volatility_snapshot={},
        correlation_snapshot={},
        risk_warning="",
        max_pos_pct=max_pos_pct,
        current_exposure=0.0,
        brain_score=0.0,
        brain_mode="OFF",
        brain_max_exposure=0.0,
        brain_max_positions=0,
        gain_pot=0.0,
        profit_lock_triggered=[],
        last_lock_amount=0.0,
        market_sentiment="NEUTRAL",
        news_risk_score=0.0,
        news_positive_score=0.0,
        auto_adjust_enabled=True,
        cooldown_snapshot={},
        execution_snapshot={},
        execution_mode="SIM",
        execution_daily_count=0,
        execution_daily_date="",
        exchange_sync_snapshot={},
        failsafe_snapshot={},
        system_status="RUNNING",
        shutdown_reason="",
        runtime_config={},
        auto_response_snapshot={},
        updated_at="",
        home_equity=starting_capital,
        home_starting_capital=starting_capital,
        home_gain_pot=0.0,
        home_peak_equity=starting_capital,
    )


def log_replay_step(step: dict, max_rows: int = 5000):
    conn = get_conn()
    c = conn.cursor()
    ts = str(step.get("time") or datetime.now(timezone.utc).isoformat())
    payload = json.dumps(step, default=str)
    c.execute(
        """
        INSERT INTO replay_steps (timestamp, payload)
        VALUES (?, ?)
        """,
        (ts, payload),
    )
    c.execute(
        """
        DELETE FROM replay_steps
        WHERE id NOT IN (
            SELECT id FROM replay_steps ORDER BY id DESC LIMIT ?
        )
        """,
        (max_rows,),
    )
    conn.commit()
    conn.close()


def load_replay_steps(limit: int = 1000):
    conn = get_conn()
    c = conn.cursor()
    rows = c.execute(
        """
        SELECT payload FROM (
            SELECT id, payload FROM replay_steps ORDER BY id DESC LIMIT ?
        )
        ORDER BY id ASC
        """,
        (limit,),
    ).fetchall()
    conn.close()
    output = []
    for row in rows:
        try:
            output.append(json.loads(row[0]))
        except Exception:
            continue
    return output


def clear_replay_steps():
    conn = get_conn()
    c = conn.cursor()
    c.execute("DELETE FROM replay_steps")
    conn.commit()
    conn.close()


def log_transaction(tx_type: str, amount: float, timestamp: str | None = None):
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """
        INSERT INTO transactions (type, amount, timestamp)
        VALUES (?, ?, ?)
        """,
        (
            str(tx_type),
            round2(amount),
            timestamp or datetime.now(timezone.utc).isoformat(),
        ),
    )
    conn.commit()
    conn.close()


def load_transactions(limit: int = 100):
    conn = get_conn()
    c = conn.cursor()
    rows = c.execute(
        """
        SELECT type, amount, timestamp
        FROM transactions
        ORDER BY id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    conn.close()
    return [
        {
            "type": str(row[0]),
            "amount": float(row[1] or 0.0),
            "timestamp": str(row[2]),
        }
        for row in rows
    ]


def load_capital_snapshots(limit: int = 2000, ledger: str = "simulation"):
    """ledger: `simulation` (paper) or `home` (live / Coinbase ledger)."""
    leg = (ledger or "simulation").strip().lower()
    if leg in ("live", "coinbase"):
        leg = "home"
    if leg not in ("simulation", "home"):
        leg = "simulation"
    conn = get_conn()
    c = conn.cursor()
    rows = c.execute(
        """
        SELECT timestamp, equity, gain_pot, base_capital
        FROM capital_snapshots
        WHERE ledger = ?
        ORDER BY id ASC
        LIMIT ?
        """,
        (leg, limit),
    ).fetchall()
    conn.close()
    return [
        {
            "time": row[0],
            "equity": float(row[1] or 0.0),
            "gain": float(row[2] or 0.0),
            "base": float(row[3] or 0.0),
        }
        for row in rows
    ]


def insert_log(message: str, level: str = "INFO", timestamp: str | None = None, max_rows: int = 5000):
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """
        INSERT INTO logs (timestamp, level, message)
        VALUES (?, ?, ?)
        """,
        (
            str(timestamp or datetime.now(timezone.utc).strftime("%H:%M:%S")),
            str(level or "INFO").upper(),
            str(message or ""),
        ),
    )
    c.execute(
        """
        DELETE FROM logs
        WHERE id NOT IN (
            SELECT id FROM logs ORDER BY id DESC LIMIT ?
        )
        """,
        (max(100, int(max_rows or 5000)),),
    )
    conn.commit()
    conn.close()


def load_logs(limit: int = 100):
    safe_limit = max(1, min(int(limit), 500))
    conn = get_conn()
    c = conn.cursor()
    rows = c.execute(
        """
        SELECT timestamp, level, message
        FROM (
            SELECT id, timestamp, level, message
            FROM logs
            ORDER BY id DESC
            LIMIT ?
        )
        ORDER BY id ASC
        """,
        (safe_limit,),
    ).fetchall()
    conn.close()
    return [
        {
            "time": str(row[0] or ""),
            "level": str(row[1] or "INFO").upper(),
            "message": str(row[2] or ""),
        }
        for row in rows
    ]


def clear_logs_table():
    conn = get_conn()
    c = conn.cursor()
    c.execute("DELETE FROM logs")
    conn.commit()
    conn.close()


def insert_alert(message: str, level: str = "INFO", meta: dict | None = None, timestamp: str | None = None, max_rows: int = 2000):
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """
        INSERT INTO alerts (timestamp, level, message, meta)
        VALUES (?, ?, ?, ?)
        """,
        (
            str(timestamp or datetime.now(timezone.utc).strftime("%H:%M:%S")),
            str(level or "INFO").upper(),
            str(message or ""),
            json.dumps(meta or {}, default=str),
        ),
    )
    c.execute(
        """
        DELETE FROM alerts
        WHERE id NOT IN (
            SELECT id FROM alerts ORDER BY id DESC LIMIT ?
        )
        """,
        (max(100, int(max_rows or 2000)),),
    )
    conn.commit()
    conn.close()


def load_alerts(limit: int = 100):
    safe_limit = max(1, min(int(limit), 500))
    conn = get_conn()
    c = conn.cursor()
    rows = c.execute(
        """
        SELECT timestamp, level, message, meta
        FROM (
            SELECT id, timestamp, level, message, meta
            FROM alerts
            ORDER BY id DESC
            LIMIT ?
        )
        ORDER BY id ASC
        """,
        (safe_limit,),
    ).fetchall()
    conn.close()
    output = []
    for row in rows:
        meta = {}
        try:
            meta = json.loads(row[3] or "{}")
        except Exception:
            meta = {}
        output.append(
            {
                "time": str(row[0] or ""),
                "level": str(row[1] or "INFO").upper(),
                "message": str(row[2] or ""),
                "meta": meta,
            }
        )
    return output


def clear_alerts_table():
    conn = get_conn()
    c = conn.cursor()
    c.execute("DELETE FROM alerts")
    conn.commit()
    conn.close()


def add_user_alert_rule(rule_type: str, condition: str, value: float, enabled: bool = True):
    conn = get_conn()
    c = conn.cursor()
    created_at = datetime.now(timezone.utc).isoformat()
    c.execute(
        """
        INSERT INTO user_alert_rules (rule_type, condition, value, enabled, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            str(rule_type or "").upper(),
            str(condition or ">"),
            float(value),
            int(bool(enabled)),
            created_at,
        ),
    )
    rule_id = int(c.lastrowid)
    conn.commit()
    conn.close()
    return {
        "id": rule_id,
        "type": str(rule_type or "").upper(),
        "condition": str(condition or ">"),
        "value": float(value),
        "enabled": bool(enabled),
        "created_at": created_at,
    }


def load_user_alert_rules():
    conn = get_conn()
    c = conn.cursor()
    rows = c.execute(
        """
        SELECT id, rule_type, condition, value, enabled, created_at
        FROM user_alert_rules
        ORDER BY id ASC
        """
    ).fetchall()
    conn.close()
    return [
        {
            "id": int(row[0]),
            "type": str(row[1] or "").upper(),
            "condition": str(row[2] or ">"),
            "value": float(row[3] or 0.0),
            "enabled": bool(row[4]),
            "created_at": str(row[5] or ""),
        }
        for row in rows
    ]


def remove_user_alert_rule(rule_id: int) -> bool:
    conn = get_conn()
    c = conn.cursor()
    c.execute("DELETE FROM user_alert_rules WHERE id = ?", (int(rule_id),))
    deleted = c.rowcount > 0
    conn.commit()
    conn.close()
    return deleted


def insert_response_memory(event_type: str, action_key: str, scenario: str, outcome: float):
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """
        INSERT INTO response_memory (event_type, action_key, scenario, outcome, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            str(event_type or "").upper(),
            str(action_key or "").lower(),
            str(scenario or "UNKNOWN").upper(),
            float(outcome or 0.0),
            datetime.now(timezone.utc).isoformat(),
        ),
    )
    c.execute(
        """
        DELETE FROM response_memory
        WHERE id NOT IN (
            SELECT id FROM response_memory ORDER BY id DESC LIMIT 5000
        )
        """
    )
    conn.commit()
    conn.close()


def load_response_memory(event_type: str | None = None, scenario: str | None = None, limit: int = 500):
    safe_limit = max(1, min(int(limit), 5000))
    conn = get_conn()
    c = conn.cursor()
    if event_type and scenario:
        rows = c.execute(
            """
            SELECT event_type, action_key, scenario, outcome, created_at
            FROM response_memory
            WHERE event_type = ? AND scenario = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (str(event_type).upper(), str(scenario).upper(), safe_limit),
        ).fetchall()
    elif event_type:
        rows = c.execute(
            """
            SELECT event_type, action_key, scenario, outcome, created_at
            FROM response_memory
            WHERE event_type = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (str(event_type).upper(), safe_limit),
        ).fetchall()
    else:
        rows = c.execute(
            """
            SELECT event_type, action_key, scenario, outcome, created_at
            FROM response_memory
            ORDER BY id DESC
            LIMIT ?
            """,
            (safe_limit,),
        ).fetchall()
    conn.close()
    rows.reverse()
    return [
        {
            "event": str(row[0] or ""),
            "action": str(row[1] or ""),
            "scenario": str(row[2] or "UNKNOWN"),
            "outcome": float(row[3] or 0.0),
            "created_at": str(row[4] or ""),
        }
        for row in rows
    ]


def insert_meta_trade(symbol: str, scenario: str, strategy: str, pnl: float):
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """
        INSERT INTO meta_memory (symbol, scenario, strategy, pnl, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            str(symbol or ""),
            str(scenario or "").upper(),
            str(strategy or "").upper(),
            round2(pnl or 0.0),
            datetime.now(timezone.utc).isoformat(),
        ),
    )
    c.execute(
        """
        DELETE FROM meta_memory
        WHERE id NOT IN (
            SELECT id FROM meta_memory ORDER BY id DESC LIMIT 10000
        )
        """
    )
    conn.commit()
    conn.close()


def load_meta_trades(symbol: str | None = None, scenario: str | None = None, limit: int = 2000):
    safe_limit = max(1, min(int(limit), 10000))
    conn = get_conn()
    c = conn.cursor()
    if symbol and scenario:
        rows = c.execute(
            """
            SELECT symbol, scenario, strategy, pnl, created_at
            FROM meta_memory
            WHERE symbol = ? AND scenario = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (str(symbol), str(scenario).upper(), safe_limit),
        ).fetchall()
    elif symbol:
        rows = c.execute(
            """
            SELECT symbol, scenario, strategy, pnl, created_at
            FROM meta_memory
            WHERE symbol = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (str(symbol), safe_limit),
        ).fetchall()
    else:
        rows = c.execute(
            """
            SELECT symbol, scenario, strategy, pnl, created_at
            FROM meta_memory
            ORDER BY id DESC
            LIMIT ?
            """,
            (safe_limit,),
        ).fetchall()
    conn.close()
    rows.reverse()
    return [
        {
            "symbol": str(row[0] or ""),
            "scenario": str(row[1] or ""),
            "strategy": str(row[2] or ""),
            "pnl": float(row[3] or 0.0),
            "created_at": str(row[4] or ""),
        }
        for row in rows
    ]
