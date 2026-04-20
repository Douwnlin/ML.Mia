import { createContext, useContext, useEffect, useState, ReactNode, useMemo, useCallback } from "react";

export type CurrencyCode =
  | "USD" | "EUR" | "GBP" | "JPY" | "CAD" | "AUD"
  | "CHF" | "CNY" | "INR" | "KRW" | "MXN" | "BRL" | "SGD" | "HKD" | "NZD";

export const CURRENCY_OPTIONS: { code: CurrencyCode; label: string; symbol: string }[] = [
  { code: "USD", label: "US Dollar", symbol: "$" },
  { code: "EUR", label: "Euro", symbol: "€" },
  { code: "GBP", label: "British Pound", symbol: "£" },
  { code: "JPY", label: "Japanese Yen", symbol: "¥" },
  { code: "CAD", label: "Canadian Dollar", symbol: "CA$" },
  { code: "AUD", label: "Australian Dollar", symbol: "A$" },
  { code: "CHF", label: "Swiss Franc", symbol: "CHF" },
  { code: "CNY", label: "Chinese Yuan", symbol: "¥" },
  { code: "INR", label: "Indian Rupee", symbol: "₹" },
  { code: "KRW", label: "South Korean Won", symbol: "₩" },
  { code: "MXN", label: "Mexican Peso", symbol: "MX$" },
  { code: "BRL", label: "Brazilian Real", symbol: "R$" },
  { code: "SGD", label: "Singapore Dollar", symbol: "S$" },
  { code: "HKD", label: "Hong Kong Dollar", symbol: "HK$" },
  { code: "NZD", label: "New Zealand Dollar", symbol: "NZ$" },
];

const FALLBACK_RATES: Record<CurrencyCode, number> = {
  USD: 1, EUR: 0.92, GBP: 0.79, JPY: 154, CAD: 1.37, AUD: 1.52,
  CHF: 0.89, CNY: 7.24, INR: 83.4, KRW: 1370, MXN: 17.1, BRL: 5.05,
  SGD: 1.34, HKD: 7.82, NZD: 1.66,
};

const STORAGE_KEY = "mia-currency";
const RATES_CACHE_KEY = "mia-currency-rates";
const CACHE_TTL_MS = 15 * 60 * 1000; // 15 minutes

type CurrencyContextValue = {
  currency: CurrencyCode;
  setCurrency: (code: CurrencyCode) => void;
  rates: Record<CurrencyCode, number>;
  ratesLoading: boolean;
  ratesError: string | null;
  ratesUpdatedAt: number | null;
  format: (usdValue: number, opts?: { decimals?: number; compact?: boolean }) => string;
  convert: (usdValue: number) => number;
  toUSD: (localValue: number) => number;
  symbol: string;
};

const CurrencyContext = createContext<CurrencyContextValue | null>(null);

export function CurrencyProvider({ children }: { children: ReactNode }) {
  const [currency, setCurrencyState] = useState<CurrencyCode>(() => {
    if (typeof window === "undefined") return "GBP";
    const stored = window.localStorage.getItem(STORAGE_KEY) as CurrencyCode | null;
    return stored && FALLBACK_RATES[stored] ? stored : "GBP";
  });

  const initialCache = (() => {
    if (typeof window === "undefined") return null;
    try {
      const cached = window.localStorage.getItem(RATES_CACHE_KEY);
      if (cached) {
        const parsed = JSON.parse(cached) as { ts: number; rates: Record<CurrencyCode, number> };
        if (parsed?.rates?.USD && typeof parsed.ts === "number") return parsed;
      }
    } catch {}
    return null;
  })();
  const cacheFresh = initialCache !== null && Date.now() - initialCache.ts < CACHE_TTL_MS;

  const [rates, setRates] = useState<Record<CurrencyCode, number>>(
    initialCache?.rates ?? FALLBACK_RATES,
  );
  const [ratesLoading, setRatesLoading] = useState(false);
  const [ratesError, setRatesError] = useState<string | null>(null);
  const [ratesUpdatedAt, setRatesUpdatedAt] = useState<number | null>(initialCache?.ts ?? null);

  const setCurrency = useCallback((code: CurrencyCode) => {
    setCurrencyState(code);
    try { window.localStorage.setItem(STORAGE_KEY, code); } catch {}
  }, []);

  useEffect(() => {
    if (cacheFresh) return;
    let cancelled = false;
    async function loadRates() {
      setRatesLoading(true);
      setRatesError(null);
      try {
        const res = await fetch("https://open.er-api.com/v6/latest/USD");
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        if (data?.result !== "success" || !data?.rates) {
          throw new Error("Invalid rate data");
        }
        const filtered: Record<string, number> = { USD: 1 };
        for (const opt of CURRENCY_OPTIONS) {
          if (typeof data.rates[opt.code] === "number") {
            filtered[opt.code] = data.rates[opt.code];
          } else {
            filtered[opt.code] = FALLBACK_RATES[opt.code];
          }
        }
        if (cancelled) return;
        setRates(filtered as Record<CurrencyCode, number>);
        setRatesUpdatedAt(Date.now());
        try {
          window.localStorage.setItem(
            RATES_CACHE_KEY,
            JSON.stringify({ ts: Date.now(), rates: filtered }),
          );
        } catch {}
      } catch (err) {
        if (cancelled) return;
        setRatesError(err instanceof Error ? err.message : "Failed to load rates");
      } finally {
        if (!cancelled) setRatesLoading(false);
      }
    }
    loadRates();
    return () => { cancelled = true; };
  }, []);

  const value = useMemo<CurrencyContextValue>(() => {
    const convert = (usdValue: number) => {
      const rate = rates[currency] ?? 1;
      return usdValue * rate;
    };
    const format = (usdValue: number, opts?: { decimals?: number; compact?: boolean }) => {
      const converted = convert(usdValue);
      const decimals = opts?.decimals ?? (currency === "JPY" || currency === "KRW" ? 0 : 2);
      try {
        return new Intl.NumberFormat("en-US", {
          style: "currency",
          currency,
          minimumFractionDigits: decimals,
          maximumFractionDigits: decimals,
          notation: opts?.compact ? "compact" : "standard",
        }).format(converted);
      } catch {
        const opt = CURRENCY_OPTIONS.find((c) => c.code === currency);
        return `${opt?.symbol ?? ""}${converted.toFixed(decimals)}`;
      }
    };
    const toUSD = (localValue: number) => {
      const rate = rates[currency] ?? 1;
      return rate ? localValue / rate : localValue;
    };
    const symbol = CURRENCY_OPTIONS.find((c) => c.code === currency)?.symbol ?? "$";
    return { currency, setCurrency, rates, ratesLoading, ratesError, ratesUpdatedAt, format, convert, toUSD, symbol };
  }, [currency, rates, ratesLoading, ratesError, ratesUpdatedAt, setCurrency]);

  return <CurrencyContext.Provider value={value}>{children}</CurrencyContext.Provider>;
}

export function useCurrency() {
  const ctx = useContext(CurrencyContext);
  if (!ctx) throw new Error("useCurrency must be used within CurrencyProvider");
  return ctx;
}
