from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import json
import os
import urllib.parse
import urllib.request
from typing import Iterable


DEFAULT_BASE_URL = "https://api.exchange.coinbase.com"


def load_env(path: str = ".env") -> dict[str, str]:
    values: dict[str, str] = {}
    if not os.path.exists(path):
        return values

    with open(path, "r", encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip("'").strip('"')
            if key:
                values[key] = value

    for key, value in values.items():
        os.environ.setdefault(key, value)

    return values


def _isoformat(value: dt.datetime | str | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt.timezone.utc)
    return value.isoformat()


def _sign_request(
    secret: str, timestamp: str, method: str, request_path: str, body: str = ""
) -> str:
    key = base64.b64decode(secret)
    message = f"{timestamp}{method.upper()}{request_path}{body}"
    signature = hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()
    return base64.b64encode(signature).decode("utf-8")


def _build_headers(
    api_key: str | None,
    api_secret: str | None,
    api_passphrase: str | None,
    method: str,
    request_path: str,
    body: str = "",
) -> dict[str, str]:
    headers = {"Accept": "application/json"}
    if not (api_key and api_secret and api_passphrase):
        return headers

    timestamp = str(int(dt.datetime.now(dt.timezone.utc).timestamp()))
    signature = _sign_request(api_secret, timestamp, method, request_path, body)
    headers.update(
        {
            "CB-ACCESS-KEY": api_key,
            "CB-ACCESS-SIGN": signature,
            "CB-ACCESS-TIMESTAMP": timestamp,
            "CB-ACCESS-PASSPHRASE": api_passphrase,
        }
    )
    return headers


def fetch_coinbase_candles(
    product_id: str,
    granularity_seconds: int,
    start: dt.datetime | str | None = None,
    end: dt.datetime | str | None = None,
    base_url: str = DEFAULT_BASE_URL,
    env_path: str = ".env",
) -> list[dict[str, float]]:
    """
    Fetch Coinbase Exchange candles and return a list of OHLCV dicts.
    Reads API credentials from .env if present, but they are optional
    for the public candles endpoint.
    """
    load_env(env_path)
    api_key = os.getenv("COINBASE_API_KEY")
    api_secret = os.getenv("COINBASE_API_SECRET")
    api_passphrase = os.getenv("COINBASE_API_PASSPHRASE")

    params = {"granularity": str(granularity_seconds)}
    start_value = _isoformat(start)
    end_value = _isoformat(end)
    if start_value:
        params["start"] = start_value
    if end_value:
        params["end"] = end_value

    query = urllib.parse.urlencode(params)
    request_path = f"/products/{product_id}/candles?{query}"
    url = f"{base_url}{request_path}"
    headers = _build_headers(
        api_key, api_secret, api_passphrase, "GET", request_path
    )

    request = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(request, timeout=20) as response:
        payload = json.loads(response.read().decode("utf-8"))

    candles: list[dict[str, float]] = []
    for row in payload:
        timestamp, low, high, open_price, close, volume = row
        candles.append(
            {
                "timestamp": float(timestamp),
                "open": float(open_price),
                "high": float(high),
                "low": float(low),
                "close": float(close),
                "volume": float(volume),
            }
        )

    candles.sort(key=lambda item: item["timestamp"])
    return candles
