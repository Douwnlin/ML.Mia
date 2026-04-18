import asyncio
import hashlib
import json
from datetime import datetime, timezone

from core.persistence import load_orders, load_sim_state, load_sim_trades


def _snapshot() -> dict:
    return {
        "type": "live_snapshot",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "state": load_sim_state(),
        "trades": load_sim_trades(limit=50),
        "orders": load_orders(limit=50),
    }


def _fingerprint(payload: dict) -> str:
    body = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(body).hexdigest()


async def live_state_stream(poll_seconds: float = 2.0):
    last_hash = ""
    while True:
        payload = _snapshot()
        current_hash = _fingerprint(payload)
        if current_hash != last_hash:
            last_hash = current_hash
            yield payload
        await asyncio.sleep(poll_seconds)
