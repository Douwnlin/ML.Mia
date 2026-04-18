from collections import defaultdict

from core.persistence import insert_response_memory, load_response_memory


def log_response(event: str, action: str, outcome: float, scenario: str = "UNKNOWN") -> None:
    insert_response_memory(event_type=event, action_key=action, scenario=scenario, outcome=outcome)


def get_best_response(event: str, scenario: str = "UNKNOWN") -> str | None:
    scoped = load_response_memory(event_type=event, scenario=scenario, limit=500)
    if not scoped:
        scoped = load_response_memory(event_type=event, limit=500)
    if not scoped:
        return None
    buckets: dict[str, list[float]] = defaultdict(list)
    for row in scoped:
        buckets[str(row["action"])].append(float(row["outcome"]))
    best_action = None
    best_score = float("-inf")
    for action, outcomes in buckets.items():
        avg = sum(outcomes) / max(1, len(outcomes))
        if avg > best_score:
            best_score = avg
            best_action = action
    return best_action


def best_response_summary(event: str, scenario: str = "UNKNOWN") -> dict:
    action = get_best_response(event, scenario)
    if not action:
        return {"event": event, "scenario": scenario, "action": None, "score": 0.0}
    rows = load_response_memory(event_type=event, scenario=scenario, limit=500)
    if not rows:
        rows = load_response_memory(event_type=event, limit=500)
    outcomes = [float(r["outcome"]) for r in rows if str(r["action"]) == action]
    score = float(sum(outcomes) / max(1, len(outcomes)))
    return {"event": event, "scenario": scenario, "action": action, "score": score}
