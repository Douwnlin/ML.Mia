import { db, parameterOverridesTable } from "@workspace/db";
import { and, eq, gt, isNull, or } from "drizzle-orm";
import { logger } from "./logger.js";

export interface OverrideRow {
  id: number;
  scope: string;
  paramKey: string;
  pinnedValue: unknown;
  pinnedUntil: Date | null;
  reason: string;
  createdAt: Date;
}

interface CacheEntry { rows: OverrideRow[]; loadedAt: number }
const CACHE_TTL_MS = 3_000;
let cache: CacheEntry | null = null;

async function loadAll(): Promise<OverrideRow[]> {
  const now = Date.now();
  if (cache && now - cache.loadedAt < CACHE_TTL_MS) return cache.rows;
  const rows = await db.select().from(parameterOverridesTable).where(
    or(isNull(parameterOverridesTable.pinnedUntil), gt(parameterOverridesTable.pinnedUntil, new Date())),
  );
  cache = { rows: rows as OverrideRow[], loadedAt: now };
  return cache.rows;
}

export function invalidateOverridesCache(): void { cache = null; }

/** Returns the override row for (scope, paramKey) if active, else null. */
export async function getOverride(scope: string, paramKey: string): Promise<OverrideRow | null> {
  const rows = await loadAll();
  return rows.find(r => r.scope === scope && r.paramKey === paramKey) ?? null;
}

/** True if the optimizer should skip writing this param (an active override exists). */
export async function isOverridden(scope: string, paramKey: string): Promise<boolean> {
  return (await getOverride(scope, paramKey)) !== null;
}

export async function setOverride(opts: {
  scope: string;
  paramKey: string;
  pinnedValue: unknown;          // pass undefined to "skip-only" (still creates row but with null value)
  pinnedUntilMs?: number | null; // null = forever, undefined = forever
  reason: string;
}): Promise<OverrideRow> {
  const pinnedUntil = opts.pinnedUntilMs == null ? null : new Date(opts.pinnedUntilMs);
  // Upsert by unique (scope, paramKey)
  const existing = await db.select().from(parameterOverridesTable)
    .where(and(eq(parameterOverridesTable.scope, opts.scope), eq(parameterOverridesTable.paramKey, opts.paramKey)))
    .limit(1);
  let row: OverrideRow;
  if (existing.length > 0) {
    const [r] = await db.update(parameterOverridesTable)
      .set({ pinnedValue: opts.pinnedValue ?? null, pinnedUntil, reason: opts.reason })
      .where(eq(parameterOverridesTable.id, existing[0].id))
      .returning();
    row = r as OverrideRow;
  } else {
    const [r] = await db.insert(parameterOverridesTable)
      .values({ scope: opts.scope, paramKey: opts.paramKey, pinnedValue: opts.pinnedValue ?? null, pinnedUntil, reason: opts.reason })
      .returning();
    row = r as OverrideRow;
  }
  invalidateOverridesCache();
  logger.info({ scope: opts.scope, paramKey: opts.paramKey, pinnedUntil }, "Parameter override set");
  return row;
}

export async function clearOverride(scope: string, paramKey: string): Promise<boolean> {
  const r = await db.delete(parameterOverridesTable)
    .where(and(eq(parameterOverridesTable.scope, scope), eq(parameterOverridesTable.paramKey, paramKey)))
    .returning();
  invalidateOverridesCache();
  return r.length > 0;
}

export async function listOverrides(): Promise<OverrideRow[]> {
  return loadAll();
}
