"""
Write FastAPI OpenAPI schema to shared/openapi.json for TypeScript codegen.

Usage (repo root, PYTHONPATH=.):
  python scripts/export_openapi.py
Then:
  npm run contract:codegen
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "shared" / "openapi.json"


def main() -> int:
    sys.path.insert(0, str(ROOT))
    from backend.main import app

    OUT.parent.mkdir(parents=True, exist_ok=True)
    spec = app.openapi()
    OUT.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    print(f"Wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
