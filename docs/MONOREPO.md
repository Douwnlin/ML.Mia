# MIA monorepo layout

## Directories

| Path | Role |
|------|------|
| **`shared/`** | TypeScript: OpenAPI-derived types (`src/generated/openapi.d.ts`), Zod parsers, constants. Single contract surface for the Replit / web UI. |
| **`web/`** | Vite + React UI. Imports only `@mia/shared` for API shapes and validation. |
| **Repo root** | Python backend (`core/`, `pipeline/`, `api/`, nested `backend/` FastAPI app, etc.). `PYTHONPATH` stays the repository root (see `Dockerfile.api`). |

A full physical move of all Python packages under a top-level `backend/` folder would require updating imports, Docker, and CI; the **contract** for the UI is still centralized in `shared/openapi.json` generated from FastAPI.

## Contract workflow

1. Change Pydantic models / routes in Python.
2. Regenerate the spec and TS types:

```bash
npm run contract
```

This runs `python scripts/export_openapi.py` then `openapi-typescript`.

3. If Zod parsers in `shared/src/schemas.ts` no longer match, **`npm run typecheck`** or the web app’s runtime `safeParse` will fail — update Zod to match the new OpenAPI component shapes.

## Brain / sim parameters (UI ↔ API)

- **`GET /sim/state`** returns **`runtime_config`** (clamped brain/risk/TP-SL/RL dict) and **`execution_mode`**.
- **`PUT /sim/runtime-config`** accepts `{ "patch": { ... } }` — shallow merge into persisted `runtime_config`, then **`clamp_runtime_config`** (`core/config_runtime.py`).
- **`PUT /sim/config`** accepts optional **`runtime_config`** alongside symbols / capital — same merge when provided.
- **`POST /api/external/decision`** `config` object keys are documented in `core/external_decision_config.py`; `shared/src/brain-keys.ts` lists the stable snake_case names after clamp.

The Git branch **`origin/replit-ui`** is a separate Replit artifact lineage (unrelated history). This monorepo’s **`web/`** is the supported UI; sync is via **`npm run contract`** and the routes above, not by merging that branch.

## npm

From repo root:

```bash
npm install
cd shared && npx tsc --noEmit
cd ../web && npx tsc --noEmit
npm run dev:web
```

`@mia/web` depends on `@mia/shared` via `file:../shared` so older npm versions without `workspace:*` still link correctly.

Ensure the API is listening on port 8000 (or adjust `web/vite.config.ts` proxy).
