"""
Shared JSON Schema contracts in `shared/*.schema.json` (UI + brain).

- `config.schema.json` — POST /api/external/decision `config` (typed keys; unknown keys pass through).
- `decision.schema.json` — response shape (for CI / optional runtime checks).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_SCHEMA_DIR = Path(__file__).resolve().parent.parent / "shared"

_CONFIG_CACHE: dict[str, Any] | None = None
_DECISION_CACHE: dict[str, Any] | None = None

try:
    from jsonschema import Draft202012Validator
    from jsonschema.exceptions import ValidationError
except ImportError:  # pragma: no cover - dev dependency
    Draft202012Validator = None
    ValidationError = Exception


def _read_json(name: str) -> dict[str, Any]:
    p = _SCHEMA_DIR / name
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def get_config_json_schema() -> dict[str, Any]:
    global _CONFIG_CACHE
    if _CONFIG_CACHE is None:
        _CONFIG_CACHE = _read_json("config.schema.json")
    return _CONFIG_CACHE


def get_decision_json_schema() -> dict[str, Any]:
    global _DECISION_CACHE
    if _DECISION_CACHE is None:
        _DECISION_CACHE = _read_json("decision.schema.json")
    return _DECISION_CACHE


def coalesce_external_config(raw: Any) -> tuple[dict[str, Any], list[str]]:
    """
    Drop config keys that fail JSON Schema type/range for documented properties.
    Unknown keys are kept (pass-through to `clamp`, which ignores them).
    """
    if raw is None:
        return {}, []
    if not isinstance(raw, dict):
        return {}, [f"config: expected object, got {type(raw).__name__}"]

    if Draft202012Validator is None:
        return dict(raw), [
            "jsonschema package not installed; install jsonschema to enforce shared/config.schema.json"
        ]

    schema = get_config_json_schema()
    defs = schema.get("$defs") or {}
    props = schema.get("properties") or {}

    def _resolved_property_schema(prop: dict[str, Any]) -> dict[str, Any]:
        ref = prop.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/$defs/"):
            name = ref.rsplit("/", 1)[-1]
            if name in defs:
                return defs[name]
        return prop

    out: dict[str, Any] = {}
    errors: list[str] = []
    for k, v in raw.items():
        if k not in props:
            out[k] = v
            continue
        prop_schema = _resolved_property_schema(props[k])
        sub = {
            "type": "object",
            "properties": {k: prop_schema},
            "required": [k],
            "additionalProperties": False,
        }
        try:
            Draft202012Validator(sub).validate({k: v})
            out[k] = v
        except ValidationError as e:
            errors.append(f"{k}: {e.message}")
    return out, errors


def assert_decision_matches_contract(d: dict[str, Any], *, log_only: bool = True) -> list[str]:
    """
    Optional check that output matches `shared/decision.schema.json`.
    Never raises: returns list of validation messages (empty if ok or jsonschema missing).
    """
    if Draft202012Validator is None:
        return []
    try:
        Draft202012Validator(get_decision_json_schema()).validate(d)
    except ValidationError as e:
        msg = f"decision response schema drift: {e.message}"
        if log_only:
            logger.debug(msg)
        return [msg]
    return []
