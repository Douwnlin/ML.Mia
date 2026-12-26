"""
Retrain the swing models and replace ml/swing_model.pkl — only if they still beat a plain baseline
on the last year, which the check model never saw.

    python scripts/train_swing_model.py                  # daily candles from the exchange
    python scripts/train_swing_model.py --csv-dir data/  # BTC-USD.csv, ETH-USD.csv, …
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

from core.swing_engine import BTC, MODEL_PATH  # noqa: E402
from core.swing_training import HOLDOUT_DAYS, fetch_panel, load_panel_csv, train_bundle, validate_vol  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv-dir")
    ap.add_argument("--out", default=str(MODEL_PATH))
    args = ap.parse_args()

    panel = load_panel_csv(args.csv_dir) if args.csv_dir else fetch_panel()
    if BTC not in panel:
        print("BTC-USD history is required")
        return 1
    end = max(d.index[-1] for d in panel.values())
    check = validate_vol(panel, end - pd.Timedelta(days=HOLDOUT_DAYS))
    print(f"Risk forecast error, last {HOLDOUT_DAYS} days: ML {check['ml']:.3f} vs baseline {check['naive']:.3f}")
    if not check["ml_better"]:
        print("Not better than the baseline: keeping the current model")
        return 2

    bundle = {**train_bundle(panel), "holdout": {k: check[k] for k in ("ml", "naive")}}
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(delete=False, dir=out.parent, suffix=".tmp") as tmp:
        joblib.dump(bundle, tmp)
    os.chmod(tmp.name, 0o644)
    os.replace(tmp.name, out)
    print(f"Saved {out} — {bundle['rows']} rows, {', '.join(bundle['symbols'])}, data to {bundle['data_end']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
