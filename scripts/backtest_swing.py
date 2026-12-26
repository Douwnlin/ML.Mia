"""
Walk-forward backtest of the swing engine, after costs.

    python scripts/backtest_swing.py --csv-dir data/ --start 2025-01-01 --end 2026-12-19
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.config_runtime import default_runtime_config  # noqa: E402
from core.swing_training import backtest, fetch_panel, load_panel_csv  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv-dir")
    ap.add_argument("--start", default="2025-01-01")
    ap.add_argument("--end", required=True)
    ap.add_argument("--cost", type=float, default=0.0057, help="fee + slippage per side")
    args = ap.parse_args()

    panel = load_panel_csv(args.csv_dir) if args.csv_dir else fetch_panel()
    r = backtest(panel, args.start, args.end, default_runtime_config(), cost=args.cost)
    print(f"{args.start} to {args.end}, {args.cost:.2%} cost per side")
    print(f"  MIA swing     {r['total_return']:+.1%} total, {r['annual_return']:+.1%} a year")
    print(f"  Worst drop    {r['max_drawdown']:.1%}   Sharpe {r['sharpe']:.2f}")
    print(f"  Trades        {len(r['trades'])}, {r['win_rate']:.0%} won")
    print(f"  Buy and hold  {r['hold_return']:+.1%} total, worst drop {r['hold_max_drawdown']:.1%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
