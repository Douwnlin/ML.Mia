import numpy as np

def regime_weights(regime_stats: dict):
    """
    regime_stats example:
    {
        "trend": {"avg_pnl": 1.2, "win_rate": 0.58},
        "range": {"avg_pnl": -0.1, "win_rate": 0.45}
    }
    """
    scores = {}
    for r, s in regime_stats.items():
        scores[r] = max(0, s["avg_pnl"] * s["win_rate"])

    total = sum(scores.values())
    if total == 0:
        return {r: 1 / len(scores) for r in scores}

    return {r: v / total for r, v in scores.items()}
