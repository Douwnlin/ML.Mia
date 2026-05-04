/**
 * Domain types generated from the OpenAPI contract (`openapi.json` in this package / repo `shared/openapi.json`).
 * Regenerate: `npx openapi-typescript openapi.json -o src/generated/openapi.d.ts` from the `shared/` package directory.
 *
 * Do not hand-edit `src/generated/openapi.d.ts`.
 */

import type { components } from "./generated/openapi";

export type ExternalDecisionResponse = components["schemas"]["ExternalDecisionResponse"];
export type BotStatus = components["schemas"]["BotStatus"];
export type PortfolioResponse = components["schemas"]["PortfolioResponse"];
export type SimTradeResponse = components["schemas"]["SimTradeResponse"];
export type SimStateResponse = components["schemas"]["SimStateResponse"];
export type SimConfigUpdate = components["schemas"]["SimConfigUpdate"];
export type RuntimeConfigUpdate = components["schemas"]["RuntimeConfigUpdate"];
export type SimResetRequest = components["schemas"]["SimResetRequest"];
export type ActionResult = components["schemas"]["ActionResult"];

/** GET /decision — backend returns a structured object without a dedicated OpenAPI schema yet. */
export type LatestDecision = Record<string, unknown>;
