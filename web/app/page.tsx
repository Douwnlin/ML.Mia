"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { CandlestickData } from "lightweight-charts";

import type { AccountData, LatestDecisionPayload } from "@/components/FundControls";
import DashboardBuilderGate from "@/components/DashboardBuilderGate";
import { EMPTY_PORTFOLIO, mergeAccountIntoDashboardCache, parseHomeLikeCache } from "@/lib/dashboardPageCache";
import { mergeCandleSeries } from "@/lib/candleSeries";
import { apiClient } from "@/lib/apiClient";
import { DASHBOARD_CANDLE_LIMIT } from "@/lib/dashboardConstants";
import type {
  DecisionMarker,
  PortfolioData,
  TradeMarker,
  WidgetContext,
  WidgetType,
} from "@/components/widgets";
import { dedupeAndCapAssets, normalizeSelectedAssets } from "@/lib/selectedAssets";
import {
  mergeExecutionTimeframeFromStatus,
  normalizeExecutionTimeframe,
  type ExecutionTimeframe,
} from "@/lib/executionTimeframe";
import { normalizeDecisionMarkers } from "@/lib/decisionMarkers";
import { resolveWebSocketUrl } from "@/lib/backendPublicUrl";
import { isLocalDevHost } from "@/lib/isLocalDevHost";

const CHART_SYMBOL_KEY = "mia-chart-symbol-v1";
const SELECTED_ASSETS_KEY = "mia-selected-assets-v1";
const CHART_TIMEFRAME_KEY = "mia-chart-timeframe-v1";

const HOME_WIDGETS: WidgetType[] = [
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

export default function HomePage() {
  const [data, setData] = useState<PortfolioData>(() => EMPTY_PORTFOLIO);
  const [candles, setCandles] = useState<CandlestickData[]>([]);
  const [markers, setMarkers] = useState<TradeMarker[]>([]);
  const [decisionMarkers, setDecisionMarkers] = useState<DecisionMarker[]>([]);
  const [latestDecision, setLatestDecision] = useState<LatestDecisionPayload | null>(null);
  const [livePrice, setLivePrice] = useState<number | null>(null);
  const [account, setAccount] = useState<AccountData | null>(null);
  const [chartSymbol, setChartSymbol] = useState("BTC-USD");
  const [selectedAssets, setSelectedAssets] = useState<string[]>(["BTC-USD"]);
  const [chartTimeframe, setChartTimeframe] = useState<ExecutionTimeframe>("1m");
  const [offline, setOffline] = useState(false);
  const markersRef = useRef(markers);
  markersRef.current = markers;
  const decisionMarkersRef = useRef(decisionMarkers);
  decisionMarkersRef.current = decisionMarkers;
  const latestDecisionRef = useRef(latestDecision);
  latestDecisionRef.current = latestDecision;
  const chartSymbolWsRef = useRef(chartSymbol);
  chartSymbolWsRef.current = chartSymbol;
  const homeWsRef = useRef<WebSocket | null>(null);
  const wsBase = (() => {
    const envWs = (process.env.NEXT_PUBLIC_WS_BASE_URL || "ws://localhost:8000").replace(/\/$/, "");
    if (typeof window === "undefined") {
      return envWs;
    }
    return resolveWebSocketUrl(envWs);
  })();
  const cacheKey = "mia-home-cache-v1";

  useLayoutEffect(() => {
    const storedChart = typeof window !== "undefined" ? localStorage.getItem(CHART_SYMBOL_KEY) : null;
    let parsedAssets: string[] | null = null;
    const rawAssets = typeof window !== "undefined" ? localStorage.getItem(SELECTED_ASSETS_KEY) : null;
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
    const chart = snapshot?.chartSymbol || storedChart || "BTC-USD";
    const rawList = snapshot?.selectedAssets?.length ? snapshot.selectedAssets : parsedAssets;
    const initialAssets = normalizeSelectedAssets(chart, rawList?.length ? rawList : [chart]);
    setChartSymbol(chart);
    setSelectedAssets(initialAssets);
    const storedTf =
      typeof window !== "undefined" ? localStorage.getItem(CHART_TIMEFRAME_KEY) : null;
    const initialTf = normalizeExecutionTimeframe(snapshot?.chartTimeframe || storedTf);
    setChartTimeframe(initialTf);
    if (typeof window !== "undefined") {
      localStorage.setItem(CHART_TIMEFRAME_KEY, initialTf);
    }
  }, [cacheKey]);

  const fetchData = useCallback(async () => {
    const sym = chartSymbol;
    try {
      const candleParams = {
        symbol: sym,
        timeframe: chartTimeframe,
        limit: DASHBOARD_CANDLE_LIMIT,
      };
      const [portfolioRes, candleRes, accountRes, tradeRes] = await Promise.all([
        apiClient.get<PortfolioData>("/portfolio"),
        apiClient.get<CandlestickData[]>("/candles", { params: candleParams }),
        apiClient.get<AccountData>("/account", { params: { scope: "home" } }),
        apiClient.get<TradeMarker[]>("/trades"),
      ]);
      const candlesData = candleRes.data;
      let nextLive: number | null = null;
      if (candlesData.length) {
        nextLive = Number(candlesData[candlesData.length - 1]?.close ?? 0);
      }
      const nextMarkers = tradeRes.data;
      setData(portfolioRes.data);
      setCandles(candlesData);
      setAccount(accountRes.data);
      setMarkers(nextMarkers);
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
        data: portfolioRes.data,
        candles: candlesData,
        markers: nextMarkers,
        decisionMarkers: nextDecisions,
        latestDecision: nextExplain,
        account: accountRes.data,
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
        setMarkers([]);
        setDecisionMarkers([]);
        setLatestDecision(null);
        setAccount(null);
        setLivePrice(null);
        return;
      }
      try {
        const snapshot = JSON.parse(cached) as {
          data?: PortfolioData;
          candles?: CandlestickData[];
          markers?: TradeMarker[];
          decisionMarkers?: DecisionMarker[];
          latestDecision?: LatestDecisionPayload | null;
          account?: AccountData;
          livePrice?: number | null;
          chartSymbol?: string;
          selectedAssets?: string[];
          chartTimeframe?: string;
        };
        setData(snapshot.data ?? { equity: [], trades: [], pnl: 0 });
        setCandles(snapshot.candles || []);
        setMarkers(snapshot.markers || []);
        setDecisionMarkers(snapshot.decisionMarkers || []);
        setLatestDecision(snapshot.latestDecision ?? null);
        setAccount(snapshot.account ?? null);
        setLivePrice(snapshot.livePrice ?? null);
        if (snapshot.chartSymbol) {
          setChartSymbol(snapshot.chartSymbol);
        }
        if (snapshot.selectedAssets?.length) {
          setSelectedAssets(normalizeSelectedAssets(snapshot.chartSymbol || "BTC-USD", snapshot.selectedAssets));
        }
        {
          const lsTf =
            typeof window !== "undefined" ? localStorage.getItem(CHART_TIMEFRAME_KEY) : null;
          setChartTimeframe(
            normalizeExecutionTimeframe(lsTf ?? snapshot.chartTimeframe ?? "1m"),
          );
        }
      } catch {
        setData({ equity: [], trades: [], pnl: 0 });
        setCandles([]);
        setMarkers([]);
        setDecisionMarkers([]);
        setLatestDecision(null);
        setAccount(null);
        setLivePrice(null);
      }
    }
  }, [chartSymbol, selectedAssets, chartTimeframe, cacheKey]);

  useEffect(() => {
    void fetchData();
  }, [fetchData]);

  useEffect(() => {
    const pollId = window.setInterval(() => void fetchData(), 5000);
    return () => clearInterval(pollId);
  }, [fetchData]);

  const onSelectedAssetsChange = useCallback(async (assets: string[]) => {
    const normalized = dedupeAndCapAssets(assets);
    setSelectedAssets(normalized);
    const nextChart = normalized.includes(chartSymbol) ? chartSymbol : normalized[0] ?? "BTC-USD";
    if (nextChart !== chartSymbol) {
      setChartSymbol(nextChart);
    }
    if (typeof window !== "undefined") {
      localStorage.setItem(SELECTED_ASSETS_KEY, JSON.stringify(normalized));
      localStorage.setItem(CHART_SYMBOL_KEY, nextChart);
    }
    try {
      await apiClient.post("/set-asset", { assets: normalized });
    } catch {
      // Bot sync optional for UI.
    }
  }, [chartSymbol]);

  const onChartSymbolChange = useCallback(
    (sym: string) => {
      if (!selectedAssets.includes(sym)) {
        return;
      }
      setChartSymbol(sym);
      if (typeof window !== "undefined") {
        localStorage.setItem(CHART_SYMBOL_KEY, sym);
      }
    },
    [selectedAssets],
  );

  const onChartTimeframeChange = useCallback(async (tf: ExecutionTimeframe) => {
    setChartTimeframe(tf);
    if (typeof window !== "undefined") {
      localStorage.setItem(CHART_TIMEFRAME_KEY, tf);
    }
    try {
      await apiClient.post("/timeframe", { timeframe: tf });
    } catch {
      // optional
    }
  }, []);

  useEffect(() => {
    const syncTf = async () => {
      try {
        const res = await apiClient.get<{ timeframe?: string }>("/status");
        const serverTf = normalizeExecutionTimeframe(res.data?.timeframe);
        const merged = mergeExecutionTimeframeFromStatus(CHART_TIMEFRAME_KEY, res.data?.timeframe);
        setChartTimeframe(merged);
        if (typeof window !== "undefined") {
          localStorage.setItem(CHART_TIMEFRAME_KEY, merged);
          if (merged !== serverTf) {
            void apiClient.post("/timeframe", { timeframe: merged }).catch(() => {});
          }
        }
      } catch {
        // keep local state
      }
    };
    void syncTf();
  }, []);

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

  useEffect(() => {
    const reconnectBaseMs = 1000;
    const reconnectMaxMs = 10000;
    let reconnectAttempt = 0;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let isUnmounting = false;
    let ws: WebSocket | null = null;

    const connect = () => {
      ws = new WebSocket(`${wsBase}/ws`);
      ws.onopen = () => {
        reconnectAttempt = 0;
        homeWsRef.current = ws;
        ws?.send("ready");
        ws?.send(JSON.stringify({ type: "chart", symbol: chartSymbolWsRef.current }));
      };
      ws.onmessage = (event) => {
        try {
          const payload = JSON.parse(event.data) as {
            type?: string;
            data?: LatestDecisionPayload;
            price?: number;
            trades?: Array<{ pnl?: number; timestamp?: string; entry?: number; side?: string }>;
            state?: { starting_capital?: number; execution_mode?: string };
            candles?: CandlestickData[];
          };
          if (payload.type === "decision" && payload.data && typeof payload.data === "object") {
            setLatestDecision(payload.data);
          }
          if (payload.type === "price" && typeof payload.price === "number") {
            setLivePrice(payload.price);
          }
          if (payload.candles?.length) {
            setCandles((prev) => mergeCandleSeries(prev, payload.candles as CandlestickData[]));
          }
          const execMode = String(payload.state?.execution_mode ?? "SIM").toUpperCase();
          if (payload.trades && payload.state && execMode === "SIM") {
            const pnl = payload.trades.reduce((acc, t) => acc + Number(t.pnl || 0), 0);
            const start = Number(payload.state.starting_capital || 0);
            const mapped = payload.trades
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
            setMarkers(mapped);
            setData({
              trades: payload.trades.map((t) => ({ pnl: Number(t.pnl || 0) })),
              pnl,
              equity: [start + pnl],
            });
          }
        } catch {
          // Ignore malformed websocket frames.
        }
      };
      ws.onerror = () => {
        ws?.close();
      };
      ws.onclose = () => {
        homeWsRef.current = null;
        if (isUnmounting) {
          return;
        }
        const delay = Math.min(reconnectBaseMs * 2 ** reconnectAttempt, reconnectMaxMs);
        reconnectAttempt += 1;
        reconnectTimer = setTimeout(connect, delay);
      };
    };

    connect();

    return () => {
      isUnmounting = true;
      if (reconnectTimer) {
        clearTimeout(reconnectTimer);
      }
      homeWsRef.current = null;
      ws?.close();
    };
  }, [wsBase]);

  useEffect(() => {
    const w = homeWsRef.current;
    if (w?.readyState === WebSocket.OPEN) {
      w.send(JSON.stringify({ type: "chart", symbol: chartSymbol }));
    }
  }, [chartSymbol]);

  const widgetContext: WidgetContext = {
    data,
    candles,
    markers,
    decisionMarkers,
    latestDecision,
    livePrice,
    account,
    isSim: false,
    fundsScope: "home",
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
  };

  return (
    <div className="flex min-h-0 w-full min-w-0 flex-1 flex-col">
      {offline ? (
        <div className="mb-3 shrink-0 rounded bg-yellow-700/80 p-2 text-center text-sm text-yellow-100">
          ⚠ Offline Mode (showing cached data)
        </div>
      ) : null}
      <DashboardBuilderGate storageKey="mia-home" initialWidgets={HOME_WIDGETS} context={widgetContext} />
    </div>
  );
}
