import { db, agentConfigTable, parameterChangesTable } from "@workspace/db";
import { desc, eq } from "drizzle-orm";
import { logger } from "./logger.js";

let cachedFlags: { enabled: boolean; aggressiveness: number; loadedAt: number } | null = null;
const FLAGS_TTL_MS = 5_000;

async function loadFlags() {
  const now = Date.now();
  if (cachedFlags && now - cachedFlags.loadedAt < FLAGS_TTL_MS) return cachedFlags;
  const rows = await db.select().from(agentConfigTable).limit(1);
  const row = rows[0];
  cachedFlags = {
    enabled: row?.learningEnabled ?? true,
    aggressiveness: Math.max(0, Math.min(1, row?.learningAggressiveness ?? 0.5)),
    loadedAt: now,
  };
  return cachedFlags;
}

/** Force refresh on next read (call after config write). */
export function invalidateLearningFlags(): void {
  cachedFlags = null;
}

export async function isLearningEnabled(): Promise<boolean> {
  return (await loadFlags()).enabled;
}

export async function getLearningAggressiveness(): Promise<number> {
  return (await loadFlags()).aggressiveness;
}

export interface ParamChangeInput {
  scope: string;
  paramKey: string;
  oldValue: unknown;
  newValue: unknown;
  reason: string;
  source?: "auto" | "manual" | "system";
  metadata?: Record<string, unknown>;
}

/** Record a parameter change in the audit log. Best-effort; never throws. */
export async function recordParamChange(input: ParamChangeInput): Promise<void> {
  try {
    await db.insert(parameterChangesTable).values({
      scope: input.scope,
      paramKey: input.paramKey,
      oldValue: input.oldValue ?? null,
      newValue: input.newValue,
      reason: input.reason,
      source: input.source ?? "auto",
      metadata: input.metadata ?? {},
    });
  } catch (err) {
    logger.warn({ err, scope: input.scope, paramKey: input.paramKey }, "Failed to record param change");
  }
}

export async function listParamChanges(limit = 100, scope?: string) {
  const base = db.select().from(parameterChangesTable);
  const filtered = scope ? base.where(eq(parameterChangesTable.scope, scope)) : base;
  return filtered.orderBy(desc(parameterChangesTable.createdAt)).limit(limit);
}

export async function revertParamChange(id: number, reason = "manual revert"): Promise<{ ok: boolean; row?: typeof parameterChangesTable.$inferSelect }> {
  const rows = await db.select().from(parameterChangesTable).where(eq(parameterChangesTable.id, id)).limit(1);
  const row = rows[0];
  if (!row) return { ok: false };
  if (row.status === "reverted") return { ok: true, row };
  await db.update(parameterChangesTable)
    .set({ status: "reverted", revertedAt: new Date() })
    .where(eq(parameterChangesTable.id, id));
  // Log the revert as its own change (so the timeline is complete).
  // newValue is NOT NULL in schema, so coalesce nulls (first-time learned values had null oldValue).
  await recordParamChange({
    scope: row.scope,
    paramKey: row.paramKey,
    oldValue: row.newValue,
    newValue: row.oldValue ?? { reverted: true, restored: "default" },
    reason: `revert #${row.id}: ${reason}`,
    source: "manual",
    metadata: { revertOf: row.id, originalOldValueWasNull: row.oldValue === null },
  });
  return { ok: true, row };
}
