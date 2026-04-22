import numpy as np


class PortfolioBrain:

    def __init__(self):
        self.max_positions = 5
        self.base_exposure = 0.10  # 10%
        self.min_confidence = 0.7

    # ---------- MARKET CONDITIONS ----------
    def assess_market_quality(self, scenarios, confidences):
        """
        scenarios: list of current regimes
        confidences: list of model confidences
        """
        avg_conf = np.mean(confidences) if confidences else 0

        trending = sum(1 for s in scenarios if "TREND" in str(s))
        trend_ratio = trending / len(scenarios) if scenarios else 0

        # Score 0 -> 1
        score = (avg_conf * 0.6) + (trend_ratio * 0.4)

        return float(score)

    # ---------- RISK MODE ----------
    def risk_mode(self, score):
        if score > 0.7:
            return "AGGRESSIVE"
        elif score > 0.5:
            return "NORMAL"
        elif score > 0.3:
            return "DEFENSIVE"
        else:
            return "OFF"

    # ---------- EXPOSURE ----------
    def allowed_exposure(self, mode):
        if mode == "AGGRESSIVE":
            return self.base_exposure * 1.5
        elif mode == "NORMAL":
            return self.base_exposure
        elif mode == "DEFENSIVE":
            return self.base_exposure * 0.5
        else:
            return 0.0

    # ---------- POSITION LIMIT ----------
    def allowed_positions(self, mode):
        if mode == "AGGRESSIVE":
            return self.max_positions
        elif mode == "NORMAL":
            return int(self.max_positions * 0.7)
        elif mode == "DEFENSIVE":
            return int(self.max_positions * 0.4)
        else:
            return 0

    # ---------- POSITION SIZING ----------
    def size_position(self, equity, max_exposure, confidence, open_positions, capital_multiplier: float = 1.0):
        if confidence < self.min_confidence:
            return 0

        remaining = max_exposure - sum(p["size_usd"] for p in open_positions.values())

        if remaining <= 0:
            return 0

        # Confidence-weighted sizing × multi-strategy capital allocator
        cm = float(max(0.2, min(1.35, capital_multiplier)))
        size = equity * (confidence * 0.02) * cm

        return float(min(size, remaining))

    def adaptive_size(self, equity, base_size, weight):
        return float(equity * base_size * weight)

    # ---------- FINAL DECISION ----------
    def approve_trade(
        self,
        symbol,
        confidence,
        positions,
        mode,
        max_positions,
        *,
        rotation_active: set[str] | None = None,
    ):
        if mode == "OFF":
            return False

        if len(positions) >= max_positions:
            return False

        if confidence < self.min_confidence:
            return False

        if rotation_active is not None:
            sym = str(symbol or "").strip().replace("/", "-")
            if sym and sym not in rotation_active:
                return False

        return True
