"""Paths to repo-root shared OpenAPI + JSON Schemas (parallel to `core.contract_json_schema`)."""

from __future__ import annotations

from pathlib import Path

_BACKEND_DIR = Path(__file__).resolve().parent
REPO_ROOT = _BACKEND_DIR.parent
SHARED_DIR = REPO_ROOT / "shared"
OPENAPI_PATH = SHARED_DIR / "openapi.json"
CONFIG_SCHEMA_PATH = SHARED_DIR / "config.schema.json"
DECISION_SCHEMA_PATH = SHARED_DIR / "decision.schema.json"
