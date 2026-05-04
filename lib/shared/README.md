# `@mia/shared`

- **`openapi.json`** — exported from FastAPI (`npm run contract:export`).
- **`src/generated/openapi.d.ts`** — generated TypeScript types (`npm run contract:codegen`). Do not edit by hand.
- **`src/types.ts`** — friendly re-exports of `components["schemas"]`.
- **`src/schemas.ts`** — Zod parsers for runtime validation in the browser.
- **`src/config-schema.ts`** — Zod for sim config payloads.
- **`src/constants.ts`** — route paths and enums.

When the API changes, refresh the contract from the repo root: `npm run contract`.
