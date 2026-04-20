// Tiny server-side FX cache used so paper-mode dollar amounts can be expressed
// as round numbers in GBP (e.g. starting paper cash = exactly £100).
// We cache the live USD→GBP rate for 15 minutes and fall back to 0.79 on
// network failure.

const CACHE_TTL_MS = 15 * 60 * 1000;
const FALLBACK_USD_TO_GBP = 0.79;

let cachedRate: number = FALLBACK_USD_TO_GBP;
let cachedAt = 0;
let inflight: Promise<number> | null = null;

async function fetchRate(): Promise<number> {
  try {
    const res = await fetch("https://open.er-api.com/v6/latest/USD");
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json() as { result?: string; rates?: Record<string, number> };
    if (data?.result === "success" && typeof data.rates?.GBP === "number") {
      return data.rates.GBP;
    }
    throw new Error("invalid rate payload");
  } catch {
    return FALLBACK_USD_TO_GBP;
  }
}

export async function getUsdToGbpRate(): Promise<number> {
  const now = Date.now();
  if (now - cachedAt < CACHE_TTL_MS && cachedRate > 0) return cachedRate;
  if (inflight) return inflight;
  inflight = fetchRate().then(r => {
    cachedRate = r > 0 ? r : FALLBACK_USD_TO_GBP;
    cachedAt = Date.now();
    inflight = null;
    return cachedRate;
  });
  return inflight;
}

/** Returns the USD amount that equals £`gbp` at the current cached rate. */
export async function gbpToUsd(gbp: number): Promise<number> {
  const rate = await getUsdToGbpRate();
  return gbp / rate;
}

/** Synchronous variant using whatever rate was last cached (or fallback). */
export function gbpToUsdSync(gbp: number): number {
  return gbp / (cachedRate || FALLBACK_USD_TO_GBP);
}

/** Trigger a refresh in the background. Safe to call on boot. */
export function warmFxCache(): void {
  void getUsdToGbpRate();
}
