/** Client-side money rounding (display + safe comparisons). Mirrors `core.utils.rounding.round2`. */
export function round2(n: number): number {
  if (!Number.isFinite(n)) {
    return 0;
  }
  return Math.round(n * 100) / 100;
}

/**
 * Fiat / ledger amounts in GBP (product default). Always 2 decimal places — no float leaks in UI.
 */
export function formatCurrency(value: number, currency = "GBP"): string {
  if (!Number.isFinite(value)) {
    return "—";
  }
  return new Intl.NumberFormat("en-GB", {
    style: "currency",
    currency,
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(round2(value));
}

/** Same as formatCurrency but shows + for positive (e.g. unrealized PnL line). Zero is unsigned. */
export function formatSignedCurrency(value: number, currency = "GBP"): string {
  if (!Number.isFinite(value)) {
    return "—";
  }
  return new Intl.NumberFormat("en-GB", {
    style: "currency",
    currency,
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
    signDisplay: "exceptZero",
  }).format(round2(value));
}

/** Plain fixed 2-decimal number (no £) for labels that already include a symbol. */
export function formatMoneyPlain(value: number): string {
  if (!Number.isFinite(value)) {
    return "—";
  }
  return round2(value).toLocaleString("en-GB", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

/** Crypto / base-asset size — up to 6 dp, trimmed trailing zeros. */
export function formatCryptoSize(value: number): string {
  if (!Number.isFinite(value)) {
    return "—";
  }
  const s = Number(value).toLocaleString("en-GB", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 6,
  });
  return s;
}
