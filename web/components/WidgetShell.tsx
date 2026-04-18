"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { CandlestickData } from "lightweight-charts";

import type { AccountData, LatestDecisionPayload } from "@/components/FundControls";
import DashboardBuilderGate from "@/components/DashboardBuilderGate";
import { EMPTY_PORTFOLIO, mergeAccountIntoDashboardCache, parseHomeLikeCache } from "@/lib/dashboardPageCache";
import { apiClient } from "@/lib/apiClient";
import { dedupeAndCapAssets, normalizeSelectedAssets } from "@/lib/selectedAssets";
import {
  mergeExecutionTimeframeFromStatus,
  normalizeExecutionTimeframe,
  type ExecutionTimeframe,
} from "@/lib/executionTimeframe";
import { normalizeDecisionMarkers } from "@/lib/decisionMarkers";
import { DASHBOARD_CANDLE_LIMIT } from "@/lib/dashboardConstants";
import { isLocalDevHost } from "@/lib/isLocalDevHost";
import type { DecisionMarker, PortfolioData, TradeMarker, WidgetType } from "@/components/widgets";

type SimOpenPosition = {
  symbol?: string;
  unrealized_pnl?: number;
  ml_exit?: { action?: string; confidence?: number; score?: number };
};

type SimPortfolio = {
  equity: number[];
  trades: Array<{ pnl?: number; timestamp?: string; entry?: number; side?: string }>;
  pnl: number;
  realized_pnl?: number;
  unrealized_pnl?: number;
  closed_trade_count?: number;
  open_position_count?: number;
  open_positions?: SimOpenPosition[];
};

type Props = {
  storageKey: string;
  isSim?: boolean;
  initialWidgets?: WidgetType[];
};

const DEFAULT_WIDGETS: WidgetType[] = [
  "chart",
  "asset_selector",
  "multi_tf_scanner",
  "account",
  "funds",
  "control",
  "remote",
  "performance_status",
  "core_runtime",
  "strategy_intelligence",
  "strategy_allocation",
  "strategy_ensemble",
  "auto_response",
  "brain",
  "capital",
  "pnl",
  "trade_log",
  "logs",
  "alert_center",
  "alert_rules",
  "alerts",
];

export default function WidgetShell({ storageKey, isSim = false, initialWidgets = DEFAULT_WIDGETS }: Props) {
  const [data, setData] = useState<PortfolioData>(() => EMPTY_PORTFOLIO);
  const [candles, setCandles] = useState<CandlestickData[]>([]);
  const [markers, setMarkers] = useState<TradeMarker[]>([]);
  const [decisionMarkers, setDecisionMarkers] = useState<DecisionMarker[]>([]);
  const [latestDecision, setLatestDecision] = useState<LatestDecisionPayload | null>(null);
  const [account, setAccount] = useState<AccountData | null>(null);
  const [livePrice, setLivePrice] = useState<number | null>(null);
  const [chartSymbol, setChartSymbol] = useState("BTC-USD");
  const [selectedAssets, setSelectedAssets] = useState<string[]>(["BTC-USD"]);
  const [chartTimeframe, setChartTimeframe] = useState<ExecutionTimeframe>("1m");
  const [offline, setOffline] = useState(false);
  const cacheKey = `${storageKey}-cache-v1`;
  const chartLocalKey = `${storageKey}-chart-symbol-v1`;
  const selectedAssetsKey = `${storageKey}-selected-assets-v1`;
  const chartTimeframeKey = `${storageKey}-chart-timeframe-v1`;
  const decisionMarkersRef = useRef(decisionMarkers);
  decisionMarkersRef.current = decisionMarkers;
  const latestDecisionRef = useRef(latestDecision);
  latestDecisionRef.current = latestDecision;

  useLayoutEffect(() => {
    let parsedAssets: string[] | null = null;
    const rawAssets = typeof window !== "undefined" ? localStorage.getItem(selectedAssetsKey) : null;
    if (rawAssets) {
      try {
        const p = JSON.parse(rawAssets) as unknown;
        if (Array.isArray(p)) {
          parsedAssets = p.map((x) => String(x).trim());
        }
      } catch {
        parsedAssets = null;
      }
    }
    const snapshot = parseHomeLikeCache(localStorage.getItem(cacheKey));
    if (snapshot?.data) {
      setData(snapshot.data);
      setCandles(snapshot.candles || []);
      setMarkers(snapshot.markers || []);
      setDecisionMarkers(snapshot.decisionMarkers || []);
      setLatestDecision(snapshot.latestDecision ?? null);
      setAccount(snapshot.account ?? null);
      setLivePrice(snapshot.livePrice ?? null);
    }
    const stored = typeof window !== "undefined" ? localStorage.getItem(chartLocalKey) : null;
    const chart = snapshot?.chartSymbol || stored || "BTC-USD";
    const rawList = snapshot?.selectedAssets?.length ? snapshot.selectedAssets : parsedAssets;
    const initialAssets = normalizeSelectedAssets(chart, rawList?.length ? rawList : [chart]);
    setChartSymbol(chart);
    setSelectedAssets(initialAssets);
    const storedTf =
      typeof window !== "undefined" ? localStorage.getItem(chartTimeframeKey) : null;
    const initialTf = normalizeExecutionTimeframe(snapshot?.chartTimeframe || storedTf);
    setChartTimeframe(initialTf);
    if (typeof window !== "undefined") {
      localStorage.setItem(chartTimeframeKey, initialTf);
    }
  }, [cacheKey, chartLocalKey, selectedAssetsKey, chartTimeframeKey]);

  const fetchData = useCallback(async () => {
    const sym = chartSymbol;
    try {
      const candleParams = {
        symbol: sym,
        timeframe: chartTimeframe,
        limit: DASHBOARD_CANDLE_LIMIT,
      };
      const critical: Promise<{ data: unknown }>[] = [
        isSim ? apiClient.get<SimPortfolio>("/sim/portfolio") : apiClient.get<PortfolioData>("/portfolio"),
        apiClient.get<CandlestickData[]>("/candles", { params: candleParams }),
        apiClient.get<AccountData>("/account", { params: { scope: isSim ? "simulation" : "home" } }),
      ];
      if (!isSim) {
        critical.push(apiClient.get<TradeMarker[]>("/trades"));
      }
      const crit = await Promise.all(critical);
      const portfolioRes = crit[0] as { data: SimPortfolio | PortfolioData };
      const candleRes = crit[1] as { data: CandlestickData[] };
      const accountRes = crit[2] as { data: AccountData };
      const tradeResHome =
        !isSim && crit[3] ? (crit[3] as { data: TradeMarker[] }) : ({ data: [] as TradeMarker[] } as { data: TradeMarker[] });

      let derivedMarkers: TradeMarker[] = [];
      let normalizedData: PortfolioData;
      if (isSim) {
        const simData = portfolioRes.data as SimPortfolio;
        derivedMarkers = (simData.trades || [])
          .map((t) => {
            if (!t.timestamp || !t.entry) {
              return null;
            }
            const ts = Date.parse(String(t.timestamp));
            if (Number.isNaN(ts)) {
              return null;
            }
            const sideRaw = String(t.side || "").toLowerCase();
            return {
              timestamp: Math.floor(ts / 1000),
              price: Number(t.entry),
              side: (sideRaw === "long" || sideRaw === "buy" ? "buy" : "sell") as "buy" | "sell",
              pnl: Number(t.pnl || 0),
            };
          })
          .filter((item): item is TradeMarker => Boolean(item));
        normalizedData = {
          equity: simData.equity || [],
          pnl: Number(simData.pnl || 0),
          trades: (simData.trades || []).map((t) => ({ pnl: Number(t.pnl || 0) })),
          realized_pnl: simData.realized_pnl,
          unrealized_pnl: simData.unrealized_pnl,
          closed_trade_count: simData.closed_trade_count,
          open_position_count: simData.open_position_count,
          open_positions: Array.isArray(simData.open_positions) ? simData.open_positions : [],
        };
      } else {
        normalizedData = portfolioRes.data as PortfolioData;
        derivedMarkers = tradeResHome.data || [];
      }
      const candlesData = candleRes.data;
      let nextLive: number | null = null;
      if (candlesData.length) {
        const last = candlesData[candlesData.length - 1];
        nextLive = last ? Number(last.close) : null;
      }
      setData(normalizedData);
      setCandles(candlesData);
      setAccount(accountRes.data);
      setMarkers(derivedMarkers);
      setOffline(false);

      const [decisionsRes, decisionExplainRes, priceRes] = await Promise.allSettled([
        apiClient.get<unknown[]>("/chart/decisions", { params: { symbol: sym } }),
        apiClient.get<LatestDecisionPayload>("/decision", { params: { symbol: sym } }),
        apiClient.get<{ price: number }>("/price", { params: { symbol: sym } }),
      ]);
      const nextDecisions =
        decisionsRes.status === "fulfilled"
          ? normalizeDecisionMarkers(decisionsRes.value.data)
          : decisionMarkersRef.current;
      const nextExplain =
        decisionExplainRes.status === "fulfilled" ? decisionExplainRes.value.data : latestDecisionRef.current;
      if (priceRes.status === "fulfilled" && typeof priceRes.value.data.price === "number") {
        nextLive = priceRes.value.data.price;
      }
      setDecisionMarkers(nextDecisions);
      setLatestDecision(nextExplain);
      setLivePrice(nextLive);
      const snapshot = {
        data: normalizedData,
        candles: candlesData,
        account: accountRes.data,
        markers: derivedMarkers,
        decisionMarkers: nextDecisions,
        latestDecision: nextExplain,
        livePrice: nextLive,
        chartSymbol: sym,
        selectedAssets,
        chartTimeframe,
      };
      localStorage.setItem(cacheKey, JSON.stringify(snapshot));
    } catch {
      setOffline(true);
      const cached = localStorage.getItem(cacheKey);
      if (!cached) {
        setData({ equity: [], trades: [], pnl: 0 });
        setCandles([]);
        setAccount(null);
        setMarkers([]);
        setDecisionMarkers([]);
        setLatestDecision(null);
        setLivePrice(null);
        return;
      }
      try {
        const snapshot = JSON.parse(cached) as {
          data?: PortfolioData;
          candles?: CandlestickData[];
          account?: AccountData;
          markers?: TradeMarker[];
          decisionMarkers?: DecisionMarker[];
          latestDecision?: LatestDecisionPayload | null;
          livePrice?: number | null;
          chartSymbol?: string;
          selectedAssets?: string[];
          chartTimeframe?: string;
        };
        if (snapshot.data) {
          setData(snapshot.data);
        }
        setCandles(snapshot.candles || []);
        setAccount(snapshot.account || null);
        setMarkers(snapshot.markers || []);
        setDecisionMarkers(snapshot.decisionMarkers || []);
        setLatestDecision(snapshot.latestDecision ?? null);
        setLivePrice(snapshot.livePrice ?? null);
        if (snapshot.chartSymbol) {
          setChartSymbol(snapshot.chartSymbol);
        }
        if (snapshot.selectedAssets?.length) {
          setSelectedAssets(normalizeSelectedAssets(snapshot.chartSymbol || "BTC-USD", snapshot.selectedAssets));
        }
        {
          const lsTf =
            typeof window !== "undefined" ? localStorage.getItem(chartTimeframeKey) : null;
          setChartTimeframe(
            normalizeExecutionTimeframe(lsTf ?? snapshot.chartTimeframe ?? "1m"),
          );
        }
      } catch {
        // Ignore malformed cache payload.
      }
    }
  }, [cacheKey, chartSymbol, selectedAssets, chartTimeframe, chartTimeframeKey, isSim]);

  useEffect(() => {
    void fetchData();
  }, [fetchData]);

  useEffect(() => {
    const pollId = window.setInterval(() => void fetchData(), 5000);
    return () => clearInterval(pollId);
  }, [fetchData]);

  useEffect(() => {
    if (isLocalDevHost()) {
      setOffline(false);
      return;
    }
    const onlineHandler = () => setOffline(false);
    const offlineHandler = () => setOffline(true);
    window.addEventListener("online", onlineHandler);
    window.addEventListener("offline", offlineHandler);
    return () => {
      window.removeEventListener("online", onlineHandler);
      window.removeEventListener("offline", offlineHandler);
    };
  }, []);

  const onSelectedAssetsChange = useCallback(
    async (assets: string[]) => {
      const normalized = dedupeAndCapAssets(assets);
      setSelectedAssets(normalized);
      const nextChart = normalized.includes(chartSymbol) ? chartSymbol : normalized[0] ?? "BTC-USD";
      if (nextChart !== chartSymbol) {
        setChartSymbol(nextChart);
      }
      if (typeof window !== "undefined") {
        localStorage.setItem(selectedAssetsKey, JSON.stringify(normalized));
        localStorage.setItem(chartLocalKey, nextChart);
      }
      try {
        await apiClient.post("/set-asset", { assets: normalized });
      } catch {
        // optional
      }
    },
    [chartLocalKey, chartSymbol, selectedAssetsKey],
  );

  const onChartSymbolChange = useCallback(
    (sym: string) => {
      if (!selectedAssets.includes(sym)) {
        return;
      }
      setChartSymbol(sym);
      if (typeof window !== "undefined") {
        localStorage.setItem(chartLocalKey, sym);
      }
    },
    [chartLocalKey, selectedAssets],
  );

  const onChartTimeframeChange = useCallback(
    async (tf: ExecutionTimeframe) => {
      setChartTimeframe(tf);
      if (typeof window !== "undefined") {
        localStorage.setItem(chartTimeframeKey, tf);
      }
      try {
        await apiClient.post("/timeframe", { timeframe: tf });
      } catch {
        // optional
      }
    },
    [chartTimeframeKey],
  );

  useEffect(() => {
    const syncTf = async () => {
      try {
        const res = await apiClient.get<{ timeframe?: string }>("/status");
        const serverTf = normalizeExecutionTimeframe(res.data?.timeframe);
        const merged = mergeExecutionTimeframeFromStatus(chartTimeframeKey, res.data?.timeframe);
        setChartTimeframe(merged);
        if (typeof window !== "undefined") {
          localStorage.setItem(chartTimeframeKey, merged);
          if (merged !== serverTf) {
            void apiClient.post("/timeframe", { timeframe: merged }).catch(() => {});
          }
        }
      } catch {
        // keep local
      }
    };
    void syncTf();
  }, [chartTimeframeKey]);

  return (
    <div className="flex min-h-0 w-full min-w-0 flex-1 flex-col">
      {offline ? (
        <div className="mb-3 shrink-0 rounded bg-yellow-700/80 p-2 text-center text-sm text-yellow-100">
          ⚠ Offline Mode (showing cached data)
        </div>
      ) : null}
      <DashboardBuilderGate
        storageKey={storageKey}
        initialWidgets={initialWidgets}
        context={{
          data,
          candles,
          markers,
          decisionMarkers,
          latestDecision,
          livePrice,
          account,
          isSim,
          fundsScope: isSim ? "simulation" : "home",
          chartSymbol,
          selectedAssets,
          onSelectedAssetsChange,
          onChartSymbolChange,
          chartTimeframe,
          effectiveExecutionTimeframe: account?.effective_timeframe ?? null,
          onChartTimeframeChange,
          onAccountUpdated: (next) => {
            setAccount(next);
            mergeAccountIntoDashboardCache(cacheKey, next);
          },
        }}
      />
    </div>
  );
}
