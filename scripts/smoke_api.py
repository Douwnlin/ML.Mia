import json
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


BASE = "http://localhost:8000"


def get(path: str):
    req = Request(f"{BASE}{path}", method="GET")
    with urlopen(req, timeout=10) as res:
        return json.loads(res.read().decode("utf-8"))


def post(path: str):
    req = Request(f"{BASE}{path}", method="POST")
    with urlopen(req, timeout=10) as res:
        return json.loads(res.read().decode("utf-8"))


def main() -> int:
    checks = [
        ("health", lambda: get("/health")),
        ("sim state", lambda: get("/sim/state")),
        ("metrics", lambda: get("/metrics?days=30")),
        ("orders", lambda: get("/orders?limit=5")),
        ("sim start", lambda: post("/sim/start")),
        ("sim stop", lambda: post("/sim/stop")),
    ]
    for label, fn in checks:
        payload = fn()
        print(f"[OK] {label}: {type(payload).__name__}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (HTTPError, URLError, TimeoutError) as exc:
        print(f"[FAIL] API smoke test failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
