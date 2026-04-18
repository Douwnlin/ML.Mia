from core.persistence import add_user_alert_rule, load_user_alert_rules, remove_user_alert_rule


def add_rule(rule: dict) -> dict:
    return add_user_alert_rule(
        rule_type=str(rule.get("type", "PNL")),
        condition=str(rule.get("condition", ">")),
        value=float(rule.get("value", 0.0) or 0.0),
        enabled=bool(rule.get("enabled", True)),
    )


def get_rules() -> list[dict]:
    return load_user_alert_rules()


def delete_rule(rule_id: int) -> bool:
    return remove_user_alert_rule(int(rule_id))


def _check(value: float, condition: str, target: float) -> bool:
    if condition == ">":
        return value > target
    if condition == ">=":
        return value >= target
    if condition == "<":
        return value < target
    if condition == "<=":
        return value <= target
    if condition == "==":
        return abs(value - target) < 1e-9
    if condition == "!=":
        return abs(value - target) >= 1e-9
    return False


def check_user_rules(state: dict) -> list[dict]:
    triggered: list[dict] = []
    for rule in get_rules():
        if not rule.get("enabled", True):
            continue
        rule_type = str(rule.get("type", "")).upper()
        condition = str(rule.get("condition", ">"))
        threshold = float(rule.get("value", 0.0) or 0.0)

        metric_value = None
        metric_name = ""
        if rule_type == "PNL":
            metric_value = float(state.get("pnl", 0.0) or 0.0)
            metric_name = "PnL"
        elif rule_type == "DRAWDOWN":
            metric_value = float(state.get("drawdown", 0.0) or 0.0)
            metric_name = "Drawdown"
        elif rule_type == "TRADE_COUNT":
            metric_value = float(state.get("trade_count", 0.0) or 0.0)
            metric_name = "Trade count"
        elif rule_type == "INACTIVITY_SEC":
            metric_value = float(state.get("time_since_trade", 0.0) or 0.0)
            metric_name = "Inactivity seconds"
        else:
            continue

        if metric_value is None:
            continue
        if _check(metric_value, condition, threshold):
            triggered.append(
                {
                    "rule_id": int(rule["id"]),
                    "message": f"User rule triggered: {metric_name} {condition} {threshold:g} (current {metric_value:.4f})",
                    "level": "WARNING",
                    "meta": {"rule_id": int(rule["id"]), "type": rule_type, "value": metric_value, "threshold": threshold},
                }
            )
    return triggered
