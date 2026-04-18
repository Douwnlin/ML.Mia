/**
 * Dashboard layout persistence. Named widget layouts are per `storageKey` (see {@link savedLayoutsCatalogKey});
 * API response caches (e.g. mia-home-cache-v1) are separate.
 */

/**
 * Legacy: one shared catalog for all pages (caused Home + Simulation to overwrite each other).
 * Still read once for migration into {@link savedLayoutsCatalogKey}.
 */
export const MIA_DASHBOARD_SAVED_LAYOUTS_KEY = "mia-dashboard-saved-layouts";

/** Per-page layout catalog (`storageKey` = e.g. `mia-home`, `mia-sim`) — isolates Live vs Simulation dashboards. */
export function savedLayoutsCatalogKey(storageKey: string): string {
  return `${storageKey}-dashboard-saved-layouts`;
}

/**
 * Legacy global “which named layout is selected” — superseded by per-page keys from
 * {@link activeLayoutStorageKey}. Still read once for migration when a page has no
 * per-page selection yet.
 */
export const MIA_DASHBOARD_ACTIVE_LAYOUT_KEY = "mia-dashboard-active-layout";

/** Per-page: which named layout from the shared catalog this route uses (e.g. mia-home-active-layout). */
export function activeLayoutStorageKey(storageKey: string): string {
  return `${storageKey}-active-layout`;
}

/**
 * Resolved preferred layout name for this page: per-page key first, then legacy global key.
 */
export function readActiveLayoutNameForPage(storageKey: string): string | null {
  if (typeof window === "undefined") {
    return null;
  }
  try {
    const perPage = localStorage.getItem(activeLayoutStorageKey(storageKey));
    if (perPage) {
      return perPage;
    }
    const global = localStorage.getItem(MIA_DASHBOARD_ACTIVE_LAYOUT_KEY);
    if (global) {
      return global;
    }
  } catch {
    // ignore
  }
  return null;
}

const LEGACY_SAVED_SUFFIX = "-saved-layouts";
const LEGACY_ACTIVE_SUFFIX = "-active-layout";

/** When migrating, prefer this order when multiple per-page legacy maps exist. */
const LEGACY_PREFIX_PRIORITY = [
  "mia-home",
  "mia-strategy",
  "mia-sim",
  "mia-settings",
] as const;

function nonEmptySavedLayoutsJson(raw: string | null): string | null {
  if (!raw) {
    return null;
  }
  try {
    const parsed = JSON.parse(raw) as unknown;
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed) && Object.keys(parsed as object).length > 0) {
      return raw;
    }
  } catch {
    // ignore
  }
  return null;
}

/** First non-empty legacy `mia-*-saved-layouts` blob, for migration to global keys. */
export function loadLegacySavedLayoutsRaw(): string | null {
  for (const prefix of LEGACY_PREFIX_PRIORITY) {
    const hit = nonEmptySavedLayoutsJson(localStorage.getItem(`${prefix}${LEGACY_SAVED_SUFFIX}`));
    if (hit) {
      return hit;
    }
  }
  for (let i = 0; i < localStorage.length; i++) {
    const k = localStorage.key(i);
    if (!k || !k.endsWith(LEGACY_SAVED_SUFFIX) || !k.startsWith("mia-")) {
      continue;
    }
    if (k === MIA_DASHBOARD_SAVED_LAYOUTS_KEY) {
      continue;
    }
    const hit = nonEmptySavedLayoutsJson(localStorage.getItem(k));
    if (hit) {
      return hit;
    }
  }
  return null;
}

/** Scan legacy per-route keys (first hit wins). Prefer {@link readActiveLayoutNameForPage} for hydration. */
export function loadLegacyActiveLayoutName(): string | null {
  for (const prefix of LEGACY_PREFIX_PRIORITY) {
    const v = localStorage.getItem(`${prefix}${LEGACY_ACTIVE_SUFFIX}`);
    if (v) {
      return v;
    }
  }
  return null;
}

/**
 * Keys used by DashboardBuilder per page (storageKey = e.g. mia-home).
 * Does not remove API response caches (e.g. mia-home-cache-v1).
 */
const DASHBOARD_KEY =
  /^(mia-dashboard-(saved-layouts|active-layout)|mia-[a-z0-9-]+-(widgets|layout|saved-layouts|active-layout|edit-mode|dashboard-saved-layouts))$/;

export function clearAllMiaDashboardLayoutKeys(): void {
  if (typeof window === "undefined") {
    return;
  }
  try {
    const keys: string[] = [];
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (k && DASHBOARD_KEY.test(k)) {
        keys.push(k);
      }
    }
    keys.forEach((k) => localStorage.removeItem(k));
  } catch {
    // ignore
  }
}
