# `@mia/shared`

- **`openapi.json`** — exported from FastAPI (`npm run contract:export`).
- **`config.schema.json`** — JSON Schema (draft 2020-12) for `POST /api/external/decision` `config`; validated in Python (`core/contract_json_schema.py`); bad types for known keys are dropped, then `clamp` applies.
- **`decision.schema.json`** — JSON Schema for the external decision response; optional runtime check after `validate_external_decision`.
- **`src/generated/openapi.d.ts`** — generated TypeScript types (`npm run contract:codegen`). Do not edit by hand.
- **`src/types.ts`** — friendly re-exports of `components["schemas"]`.
- **`src/schemas.ts`** — Zod parsers for runtime validation in the browser.
- **`src/config-schema.ts`** — Zod for sim config payloads.
- **`src/constants.ts`** — route paths and enums.

When the API changes, refresh the contract from the repo root: `npm run contract`, and keep **`config.schema.json` / `decision.schema.json`** aligned with `core/external_decision_config.py` and `api/schemas/external.py`.
