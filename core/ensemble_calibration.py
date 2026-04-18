class EnsembleCalibrationEngine:
    def __init__(self, window: int = 40):
        self.window = max(10, int(window))
        self._rows: list[dict] = []
        self.buy_threshold = 0.18
        self.sell_threshold = -0.14
        self.disagreement_threshold = 1.85

    def _push(self, row: dict) -> None:
        self._rows.append(row)
        if len(self._rows) > self.window:
            self._rows = self._rows[-self.window :]

    def record(self, action: str, pnl: float) -> None:
        side = str(action or "").upper()
        if side not in {"BUY", "SELL"}:
            return
        self._push({"action": side, "pnl": float(pnl or 0.0), "hit": float(pnl or 0.0) > 0.0})
        self._retune()

    def _retune(self) -> None:
        if len(self._rows) < 10:
            return
        all_hits = sum(1 for r in self._rows if r.get("hit")) / max(1, len(self._rows))
        buy_rows = [r for r in self._rows if r.get("action") == "BUY"]
        sell_rows = [r for r in self._rows if r.get("action") == "SELL"]
        buy_hits = (sum(1 for r in buy_rows if r.get("hit")) / max(1, len(buy_rows))) if buy_rows else all_hits
        sell_hits = (sum(1 for r in sell_rows if r.get("hit")) / max(1, len(sell_rows))) if sell_rows else all_hits

        # Poor hit-rate -> stricter thresholds and stricter disagreement hold rule.
        # Strong hit-rate -> looser thresholds and allow wider disagreement.
        if buy_hits < 0.45:
            self.buy_threshold = min(0.40, self.buy_threshold + 0.02)
        elif buy_hits > 0.60:
            self.buy_threshold = max(0.12, self.buy_threshold - 0.02)

        if sell_hits < 0.45:
            self.sell_threshold = max(-0.40, self.sell_threshold - 0.02)
        elif sell_hits > 0.60:
            self.sell_threshold = min(-0.12, self.sell_threshold + 0.02)

        if all_hits < 0.45:
            self.disagreement_threshold = max(1.1, self.disagreement_threshold - 0.05)
        elif all_hits > 0.60:
            self.disagreement_threshold = min(1.9, self.disagreement_threshold + 0.05)

    def thresholds(self) -> dict:
        return {
            "buy_threshold": float(self.buy_threshold),
            "sell_threshold": float(self.sell_threshold),
            "disagreement_threshold": float(self.disagreement_threshold),
        }

    def snapshot(self) -> dict:
        rows = self._rows[-self.window :]
        total = len(rows)
        wins = sum(1 for r in rows if r.get("hit"))
        return {
            "window": self.window,
            "samples": total,
            "hit_rate": (wins / total) if total else 0.0,
            "thresholds": self.thresholds(),
        }
