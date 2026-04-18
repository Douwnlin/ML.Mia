from backend.db.database import get_conn


def load_trades():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT timestamp, symbol, scenario, side, entry, exit, pnl
        FROM trades
        ORDER BY id DESC
        LIMIT 1000
        """
    )
    rows = cur.fetchall()
    conn.close()
    rows.reverse()
    return [
        {
            "timestamp": r[0],
            "symbol": r[1],
            "scenario": r[2],
            "side": r[3],
            "entry": float(r[4] or 0.0),
            "exit": float(r[5] or 0.0),
            "pnl": float(r[6] or 0.0),
        }
        for r in rows
    ]


def load_equity():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT equity
        FROM equity
        ORDER BY id ASC
        """
    )
    rows = cur.fetchall()
    conn.close()
    return [float(r[0] or 0.0) for r in rows]
