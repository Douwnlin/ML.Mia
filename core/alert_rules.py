def should_alert(event: dict) -> bool:
    level = str(event.get("level", "INFO") or "INFO").upper()
    if level in {"CRITICAL", "ERROR", "WARNING"}:
        return True
    if level == "TRADE":
        size = float((event.get("meta") or {}).get("size", 0.0) or 0.0)
        return size > 50.0
    return False
