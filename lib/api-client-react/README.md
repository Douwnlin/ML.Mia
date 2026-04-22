# @workspace/api-client-react

React Query hooks generated from `lib/api-spec/openapi.yaml` by Orval.

## How consumers see fresh types

This package is **source-only** — its `package.json` `exports` field points
straight at `./src/index.ts`:

```json
"exports": { ".": "./src/index.ts" }
```

Combined with the workspace's `moduleResolution: bundler` and
`customConditions: ["workspace"]` settings, every consumer (Vite app, `tsc`,
the IDE language server) resolves imports directly to the generated TypeScript
sources. There is **no `dist/` build step** and no `composite` TypeScript
project reference, so the generated hooks cannot drift out of sync with their
`.d.ts` shadow.

## Regenerating after the OpenAPI spec changes

```sh
pnpm --filter @workspace/api-spec run codegen
```

Orval rewrites `src/generated/`. Because consumers read from source, the new
hooks and types are visible immediately — no rebuild required.

## Type-checking

```sh
pnpm --filter @workspace/api-client-react run typecheck
```

This is also covered by the root `pnpm typecheck`, which fans out to every
package under `lib/` and `artifacts/`.
