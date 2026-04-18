"""
Telegram outbound: one bot token, multiple chat targets (DM + channel).

Env:
  TELEGRAM_BOT_TOKEN or TELEGRAM_TOKEN — Bot API token from @BotFather
  TELEGRAM_CHAT_ID — Optional. Comma-separated chat ids (private DMs, groups).
  TELEGRAM_CHANNEL_ID — Optional. Comma-separated channel / supergroup ids.
    Channels: add the bot as *administrator* with "Post messages", then use id
    like -1001234567890 (from @getidsbot / forwarded message / getUpdates).

If both CHAT_ID and CHANNEL_ID are set, the same message is sent to each target.
"""

from __future__ import annotations

import os
import requests


def _token() -> str:
    return (os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN") or "").strip()


def _split_ids(raw: str | None) -> list[str]:
    if not raw or not str(raw).strip():
        return []
    return [p.strip() for p in str(raw).split(",") if p.strip()]


def telegram_chat_targets() -> list[str]:
    """Unique chat ids to receive alerts (DM + channel)."""
    seen: set[str] = set()
    out: list[str] = []
    for part in _split_ids(os.getenv("TELEGRAM_CHAT_ID")) + _split_ids(os.getenv("TELEGRAM_CHANNEL_ID")):
        if part not in seen:
            seen.add(part)
            out.append(part)
    return out


def send_telegram_message(text: str, *, parse_mode: str | None = None) -> bool:
    """
    Send the same text to every configured Telegram chat/channel.
    Returns True if at least one send succeeded.
    """
    token = _token()
    targets = telegram_chat_targets()
    if not token or not targets:
        return False

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    ok_any = False
    for chat_id in targets:
        payload: dict = {"chat_id": chat_id, "text": text[:4096]}
        if parse_mode:
            payload["parse_mode"] = parse_mode
        try:
            res = requests.post(url, json=payload, timeout=12)
            ok_any = ok_any or bool(res.ok)
        except Exception:
            continue
    return ok_any


def telegram_configured() -> bool:
    return bool(_token() and telegram_chat_targets())
