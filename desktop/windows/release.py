"""Makes the automatic update: python3 desktop/windows/release.py, then commit and push desktop/release.

Raise VERSION in desktop/server.py first. When a change needs other libraries or another Python, also raise
NATIVE in desktop/boot.py and send the user a new installer (build.py); installed copies then skip the update.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from build import ROOT, copy_app


def main() -> int:
    version = re.search(r'VERSION = "([\d.]+)"', (ROOT / "desktop/server.py").read_text()).group(1)
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "desktop/release"
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        app = Path(tmp)
        copy_app(app, version)
        with zipfile.ZipFile(out / "mia-app.zip", "w") as z:
            for f in sorted(p for p in app.rglob("*") if p.is_file()):
                entry = zipfile.ZipInfo(f.relative_to(app).as_posix(), (2026, 1, 1, 0, 0, 0))
                z.writestr(entry, f.read_bytes(), zipfile.ZIP_DEFLATED, 9)
        native = json.loads((app / "version.json").read_text())["native"]
    data = (out / "mia-app.zip").read_bytes()
    facts = {"version": version, "native": native, "sha256": hashlib.sha256(data).hexdigest()}
    (out / "update.json").write_text(json.dumps(facts, indent=1) + "\n")
    print(version, round(len(data) / 1e6, 2), "MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
