"""Resolve paths to repo-root shared JSON Schemas and OpenAPI spec (brain / Python services)."""

from __future__ import annotations

from pathlib import Path

_BACKEND_DIR = Path(__file__).resolve().parent
REPO_ROOT = _BACKEND_DIR.parent
SHARED_DIR = REPO_ROOT / "shared"
OPENAPI_PATH = SHARED_DIR / "openapi.json"
CONFIG_SCHEMA_PATH = SHARED_DIR / "config.schema.json"
DECISION_SCHEMA_PATH = SHARED_DIR / "decision.schema.json"


def load_shared_text(name: str) -> str:
    path = SHARED_DIR / name
    return path.read_text(encoding="utf-8")
