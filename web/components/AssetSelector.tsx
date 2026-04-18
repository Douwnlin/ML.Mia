"use client";

import { useEffect, useState } from "react";

import { apiClient } from "@/lib/apiClient";
import { FALLBACK_COINBASE_MARKETS } from "@/lib/fallbackMarkets";
import { MAX_DASHBOARD_ASSETS, toggleAssetInList } from "@/lib/selectedAssets";

type Props = {
  chartSymbol: string;
  selectedAssets: string[];
  onSelectedAssetsChange: (assets: string[]) => void;
  onChartSymbolChange: (symbol: string) => void;
};

const btnPress =
  "rounded-md px-2 py-2 text-left text-sm text-gray-200 transition-all duration-150 ease-out will-change-transform touch-manipulation active:scale-[0.99] active:brightness-95";

export default function AssetSelector({
  chartSymbol,
  selectedAssets,
  onSelectedAssetsChange,
  onChartSymbolChange,
}: Props) {
  const [assets, setAssets] = useState<string[]>([]);
  const [search, setSearch] = useState("");
  const [error, setError] = useState("");
  const [atCapHint, setAtCapHint] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [scanError, setScanError] = useState("");

  useEffect(() => {
    let cancelled = false;
    apiClient
      .get<string[]>("/markets", { params: { limit: 300 } })
      .then((res) => {
        if (cancelled) return;
        const data = res.data;
        const list = Array.isArray(data) ? data.filter((s) => typeof s === "string" && s.trim()) : [];
        if (list.length > 0) {
          setAssets(list);
          setError("");
          return;
        }
        setAssets([...FALLBACK_COINBASE_MARKETS.slice(0, 50)]);
        setError(
          Array.isArray(data) && data.length === 0
            ? "API returned no markets (empty list). Using offline Coinbase list."
            : "Unexpected /markets response — not a JSON array. Using offline Coinbase list.",
        );
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          const ax = err as {
            message?: string;
            response?: { status?: number; data?: { detail?: unknown } };
          };
          const rawDetail = ax.response?.data?.detail;
          const detail =
            typeof rawDetail === "string"
              ? rawDetail
              : rawDetail != null
                ? JSON.stringify(rawDetail)
                : "";
          const base = ax.response ? `(HTTP ${ax.response?.status ?? "?"}) ` : "";
          const hint =
            ax.message?.includes("Network Error") || ax.message?.includes("ECONNREFUSED")
              ? ` Is the API running on port 8000? Proxy: ${typeof window !== "undefined" ? window.location.origin : ""}/api/backend`
              : "";
          setError(
            `${base}${detail ? `Could not load markets: ${detail}` : `Could not load markets.${hint ? ` —${hint}` : ""}`} Using offline list.`,
          );
          setAssets([...FALLBACK_COINBASE_MARKETS.slice(0, 50)]);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const filtered = assets.filter((a) => a.toLowerCase().includes(search.toLowerCase()));

  const handleToggleRow = (symbol: string) => {
    if (!selectedAssets.includes(symbol) && selectedAssets.length >= MAX_DASHBOARD_ASSETS) {
      setAtCapHint(true);
      window.setTimeout(() => setAtCapHint(false), 2000);
      return;
    }
    setAtCapHint(false);
    onSelectedAssetsChange(toggleAssetInList(selectedAssets, symbol));
  };

  const handleRemoveChip = (symbol: string) => {
    onSelectedAssetsChange(toggleAssetInList(selectedAssets, symbol));
  };

  const handleAutoScan = async () => {
    setScanError("");
    setScanning(true);
    try {
      const res = await apiClient.get<{ assets: string[] }>("/markets/scan", {
        params: { limit: MAX_DASHBOARD_ASSETS },
      });
      const next = res.data?.assets;
      if (!Array.isArray(next) || next.length === 0) {
        setScanError("No assets returned");
        return;
      }
      onSelectedAssetsChange(next);
      onChartSymbolChange(next[0]);
    } catch {
      setScanError("Auto-scan failed — check API / network");
    } finally {
      setScanning(false);
    }
  };

  return (
    <div className="rounded-xl border border-gray-800 bg-[#121826] p-3">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="text-sm text-gray-400">Assets (Coinbase)</p>
          <p className="text-xs text-gray-500">
            List: Coinbase <span className="text-gray-400">spot</span> markets (all pairs), ranked by 24h % change.
            Up to {MAX_DASHBOARD_ASSETS} on the bot — POST /set-asset.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void handleAutoScan()}
          disabled={scanning || assets.length === 0}
          className="shrink-0 rounded-md border border-violet-600/60 bg-violet-950/40 px-3 py-1.5 text-xs font-medium text-violet-100 transition hover:bg-violet-900/50 disabled:cursor-not-allowed disabled:opacity-50"
          title={`Pick the top ${MAX_DASHBOARD_ASSETS} pairs by 24h quote volume (liquidity)`}
        >
          {scanning ? "Scanning…" : "Auto-scan"}
        </button>
      </div>
      <p className="mb-2 text-xs text-gray-500">
        Tap a row to add/remove; tap a chip name to move the chart. Search filters this list. Auto-scan uses top
        liquidity by 24h volume.
      </p>
      <div className="mb-3 flex flex-wrap gap-2">
        {selectedAssets.map((sym) => {
          const isChart = sym === chartSymbol;
          return (
            <div
              key={sym}
              className={`flex items-center gap-1 rounded-md border px-2 py-1 text-xs ${
                isChart ? "border-blue-500/80 bg-[#1e3a5f]/50 text-white" : "border-gray-700 bg-[#0B0F1A] text-gray-200"
              }`}
            >
              <button
                type="button"
                className="max-w-[140px] truncate font-medium hover:underline"
                title="Show chart for this pair"
                onClick={() => onChartSymbolChange(sym)}
              >
                {sym}
              </button>
              {isChart ? (
                <span className="shrink-0 rounded bg-blue-600/40 px-1 text-[10px] uppercase text-blue-100">Chart</span>
              ) : null}
              <button
                type="button"
                className="shrink-0 rounded px-1 text-gray-400 hover:bg-gray-800 hover:text-white"
                title="Remove from list"
                aria-label={`Remove ${sym}`}
                onClick={() => handleRemoveChip(sym)}
              >
                ×
              </button>
            </div>
          );
        })}
      </div>
      <p className="mb-2 text-xs text-gray-500">
        Chart: <span className="text-green-400">{chartSymbol}</span> · {selectedAssets.length}/{MAX_DASHBOARD_ASSETS}{" "}
        selected
      </p>
      <input
        type="search"
        placeholder="Search…"
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        className="mb-3 w-full rounded bg-[#0B0F1A] p-2 text-sm text-white outline-none ring-1 ring-gray-700 focus:ring-gray-500"
        aria-label="Search markets"
      />
      {error ? <p className="mb-2 text-xs text-red-400">{error}</p> : null}
      {scanError ? <p className="mb-2 text-xs text-red-400">{scanError}</p> : null}
      {atCapHint ? (
        <p className="mb-2 text-xs text-amber-400">Maximum {MAX_DASHBOARD_ASSETS} assets — remove one to add another.</p>
      ) : null}
      <p className="mb-1 text-xs text-gray-500">
        {search.trim()
          ? `${filtered.length} match${filtered.length === 1 ? "" : "es"}`
          : `${assets.length} ${assets.length === 1 ? "market" : "markets"} loaded`}
      </p>
      <div className="max-h-64 overflow-y-auto rounded border border-gray-800">
        {filtered.length === 0 && assets.length > 0 ? (
          <p className="p-3 text-xs text-gray-500">No markets match your search.</p>
        ) : null}
        {filtered.map((symbol) => {
          const selected = selectedAssets.includes(symbol);
          const isChart = symbol === chartSymbol;
          return (
            <div key={symbol} className="flex items-stretch border-b border-gray-800/80 last:border-b-0">
              <button
                type="button"
                onClick={() => handleToggleRow(symbol)}
                className={`min-w-0 flex-1 ${btnPress} ${
                  selected ? "bg-[#1e3a5f]/40 text-white" : "hover:bg-[#1A2235]"
                }`}
              >
                <span className="flex items-center gap-2">
                  <span
                    className={`inline-flex h-4 w-4 shrink-0 items-center justify-center rounded border text-[10px] ${
                      selected ? "border-green-500 bg-green-600/30 text-green-200" : "border-gray-600 text-transparent"
                    }`}
                    aria-hidden
                  >
                    ✓
                  </span>
                  <span className="truncate">{symbol}</span>
                  {isChart && selected ? (
                    <span className="shrink-0 text-[10px] uppercase text-blue-300">chart</span>
                  ) : null}
                </span>
              </button>
            </div>
          );
        })}
      </div>
      {assets.length === 0 && !error ? <p className="mt-2 text-xs text-gray-500">Loading…</p> : null}
    </div>
  );
}
