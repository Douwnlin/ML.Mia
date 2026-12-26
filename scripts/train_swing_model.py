"""
Retrain the swing models. The ML risk forecast sets trade sizes only if it beats a plain baseline on
the last year, which the check model never saw; otherwise the plain figure is used.

    python scripts/train_swing_model.py                  # daily candles from the exchange
    python scripts/train_swing_model.py --csv-dir data/  # BTC-USD.csv, ETH-USD.csv, …
    python scripts/train_swing_model.py --market fund    # SPY, QQQ, IWM, GLD, SLV (needs Alpaca keys)
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

import joblib
import pandas as pd

os.environ.setdefault("OMP_NUM_THREADS", "1")  # tiny models: extra threads only slow them down
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.markets import CRYPTO, FUND, FUNDS  # noqa: E402
from core.swing_engine import FUND_MODEL_PATH, MODEL_PATH  # noqa: E402
from core.swing_training import (  # noqa: E402
    HOLDOUT_DAYS,
    fetch_fund_panel,
    fetch_panel,
    load_panel_csv,
    ml_sizing_earned,
    train_bundle,
    validate_vol,
)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv-dir")
    ap.add_argument("--market", choices=("crypto", "fund"), default="crypto")
    ap.add_argument("--out")
    args = ap.parse_args()

    kind = FUND if args.market == "fund" else CRYPTO
    if args.csv_dir:
        panel = load_panel_csv(args.csv_dir)
    else:
        panel = fetch_fund_panel() if kind is FUND else fetch_panel()
    if kind.context not in panel:
        print(f"{kind.context} history is required")
        return 1
    end = max(d.index[-1] for d in panel.values())
    check = validate_vol(panel, end - pd.Timedelta(days=HOLDOUT_DAYS), kind=kind)
    print(f"Risk forecast error, last {HOLDOUT_DAYS} days: ML {check['ml']:.3f} vs baseline {check['naive']:.3f}")
    earned = ml_sizing_earned(check)
    print("Trade sizes: " + ("ML forecast" if earned else "plain 30-day volatility (ML has not earned it)"))

    bundle = {**train_bundle(panel, kind=kind), "size_with_ml": earned, "holdout": {k: check[k] for k in ("ml", "naive")}}
    if kind is FUND:
        bundle["symbols"] = sorted(FUNDS)
    out = Path(args.out or (FUND_MODEL_PATH if kind is FUND else MODEL_PATH))
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(delete=False, dir=out.parent, suffix=".tmp") as tmp:
        joblib.dump(bundle, tmp)
    os.chmod(tmp.name, 0o644)
    os.replace(tmp.name, out)
    print(f"Saved {out} — {bundle['rows']} rows, {', '.join(bundle['symbols'])}, data to {bundle['data_end']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
