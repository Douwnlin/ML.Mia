"use client";

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { CandlestickData } from "lightweight-charts";

import type { AccountData, LatestDecisionPayload } from "@/components/FundControls";
import DashboardBuilderGate from "@/components/DashboardBuilderGate";
import { mergeAccountIntoDashboardCache, parseHomeLikeCache } from "@/lib/dashboardPageCache";
import { apiClient } from "@/lib/apiClient";
import type { DecisionMarker, WidgetType } from "@/components/widgets";
import { dedupeAndCapAssets, normalizeSelectedAssets } from "@/lib/selectedAssets";
import {
  mergeExecutionTimeframeFromStatus,
  normalizeExecutionTimeframe,
  type ExecutionTimeframe,
} from "@/lib/executionTimeframe";
import { normalizeDecisionMarkers } from "@/lib/decisionMarkers";
import { DASHBOARD_CANDLE_LIMIT } from "@/lib/dashboardConstants";
import { mergeCandleSeries } from "@/lib/candleSeries";
import { resolveWebSocketUrl } from "@/lib/backendPublicUrl";
import { isLocalDevHost } from "@/lib/isLocalDevHost";
import type { AuditTradeRow } from "@/components/TradeAuditLog";
import { LivePortfolioProvider } from "@/hooks/useLivePortfolio";

const CHART_SYMBOL_KEY = "mia-sim-chart-symbol-v1";
const SELECTED_ASSETS_KEY = "mia-sim-selected-assets-v1";
const CHART_TIMEFRAME_KEY = "mia-sim-chart-timeframe-v1";

type SimPortfolio = {
  equity: number[];
  trades: Array<{ pnl?: number; timestamp?: string; entry?: number; side?: string }>;
  pnl: number;
  realized_pnl?: number;
  unrealized_pnl?: number;
  closed_trade_count?: number;
  open_position_count?: number;
  cash?: number;
  invested?: number;
  gain_pot?: number;
  audit_trades?: AuditTradeRow[];
};

type TradeMarker = { timestamp: number; price: number; side: "buy" | "sell"; pnl: number };
const SIM_WIDGETS: WidgetType[] = [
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

/** Paper trading / simulation — shared brain with Home, separate sim execution & ledger (`/sim/*` API). */
export default function SimulationPage() {
  const [data, setData] = useState<SimPortfolio | null>(null);
  const [candles, setCandles] = useState<CandlestickData[]>([]);
  const [markers, setMarkers] = useState<TradeMarker[]>([]);
  const [decisionMarkers, setDecisionMarkers] = useState<DecisionMarker[]>([]);
  const [latestDecision, setLatestDecision] = useState<LatestDecisionPayload | null>(null);
  const [account, setAccount] = useState<AccountData | null>(null);
  const [simPrice, setSimPrice] = useState<number | null>(null);
  const [chartSymbol, setChartSymbol] = useState("BTC-USD");
  const [selectedAssets, setSelectedAssets] = useState<string[]>(["BTC-USD"]);
  const [chartTimeframe, setChartTimeframe] = useState<ExecutionTimeframe>("1m");
  const [offline, setOffline] = useState(false);
  const cacheKey = "mia-sim-cache-v1";
  const decisionMarkersRef = useRef(decisionMarkers);
  decisionMarkersRef.current = decisionMarkers;
  const latestDecisionRef = useRef(latestDecision);
  latestDecisionRef.current = latestDecision;
  const chartSymbolWsRef = useRef(chartSymbol);
  chartSymbolWsRef.current = chartSymbol;
  const simWsRef = useRef<WebSocket | null>(null);
  const wsBase = (() => {
    const envWs = (process.env.NEXT_PUBLIC_WS_BASE_URL || "ws://localhost:8000").replace(/\/$/, "");
    if (typeof window === "undefined") {
      return envWs;
    }
    return resolveWebSocketUrl(envWs);
  })();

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
      setData(snapshot.data as SimPortfolio);
      setCandles(snapshot.candles || []);
      setMarkers(snapshot.markers || []);
      setDecisionMarkers(snapshot.decisionMarkers || []);
      setLatestDecision(snapshot.latestDecision ?? null);
      setAccount(snapshot.account ?? null);
      setSimPrice(snapshot.simPrice ?? snapshot.livePrice ?? null);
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
      const [portfolioRes, candleRes, accountRes] = await Promise.all([
        apiClient.get<SimPortfolio>("/sim/portfolio"),
        apiClient.get<CandlestickData[]>("/candles", { params: candleParams }),
        apiClient.get<AccountData>("/account", { params: { scope: "simulation" } }),
      ]);
      const mapped = (portfolioRes.data.trades || [])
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
      const nextMarkers = mapped;
      const candlesData = candleRes.data;
      let nextSim: number | null = null;
      if (candlesData.length) {
        const last = candlesData[candlesData.length - 1];
        nextSim = last ? Number(last.close) : null;
      }
      setData(portfolioRes.data);
      setCandles(candlesData);
      setAccount(accountRes.data);
      setMarkers(nextMarkers);
      setSimPrice(nextSim);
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
        nextSim = priceRes.value.data.price;
      }
      setDecisionMarkers(nextDecisions);
      setLatestDecision(nextExplain);
      setSimPrice(nextSim);
      const snapshot = {
        data: portfolioRes.data,
        candles: candlesData,
        account: accountRes.data,
        markers: nextMarkers,
        decisionMarkers: nextDecisions,
        latestDecision: nextExplain,
        simPrice: nextSim,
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
        setSimPrice(null);
        return;
      }
      try {
        const snapshot = JSON.parse(cached) as {
          data?: SimPortfolio;
          candles?: CandlestickData[];
          account?: AccountData;
          markers?: TradeMarker[];
          decisionMarkers?: DecisionMarker[];
          latestDecision?: LatestDecisionPayload | null;
          simPrice?: number | null;
          chartSymbol?: string;
          selectedAssets?: string[];
          chartTimeframe?: string;
        };
        setData(snapshot.data ?? { equity: [], trades: [], pnl: 0 });
        setCandles(snapshot.candles || []);
        setAccount(snapshot.account ?? null);
        setMarkers(snapshot.markers || []);
        setDecisionMarkers(snapshot.decisionMarkers || []);
        setLatestDecision(snapshot.latestDecision ?? null);
        setSimPrice(snapshot.simPrice ?? null);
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
        setAccount(null);
        setMarkers([]);
        setDecisionMarkers([]);
        setLatestDecision(null);
        setSimPrice(null);
      }
    }
  }, [chartSymbol, selectedAssets, chartTimeframe, cacheKey]);

  const livePortfolio = useMemo(() => {
    if (!data) {
      return null;
    }
    return {
      cash: data.cash ?? 0,
      invested: data.invested ?? 0,
      gainPot: data.gain_pot ?? 0,
      pnl: data.pnl ?? 0,
    };
  }, [data]);

  useEffect(() => {
    void fetchData();
  }, [fetchData]);

  useEffect(() => {
    const id = setInterval(() => void fetchData(), 5000);
    return () => clearInterval(id);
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
      // optional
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
        // keep local
      }
    };
    void syncTf();
  }, []);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let attempt = 0;
    let unmount = false;
    const connect = () => {
      ws = new WebSocket(`${wsBase}/ws`);
      ws.onopen = () => {
        attempt = 0;
        simWsRef.current = ws;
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
            state?: { starting_capital?: number; equity?: number; gain_pot?: number; current_exposure?: number };
            candles?: CandlestickData[];
            portfolio?: { cash?: number; invested?: number; gain_pot?: number; equity?: number };
            audit_trades?: AuditTradeRow[];
          };
          if (payload.type === "decision" && payload.data && typeof payload.data === "object") {
            setLatestDecision(payload.data);
          }
          if (payload.type === "price" && typeof payload.price === "number") {
            setSimPrice(payload.price);
          }
          if (payload.candles?.length) {
            setCandles((prev) => mergeCandleSeries(prev, payload.candles as CandlestickData[]));
          }
          const applyPortfolio = (base: SimPortfolio): SimPortfolio => {
            const next = { ...base };
            if (payload.portfolio) {
              const p = payload.portfolio;
              if (typeof p.cash === "number") next.cash = p.cash;
              if (typeof p.invested === "number") next.invested = p.invested;
              if (typeof p.gain_pot === "number") next.gain_pot = p.gain_pot;
            }
            if (payload.audit_trades?.length) {
              next.audit_trades = payload.audit_trades;
            }
            return next;
          };

          if (payload.trades && payload.state) {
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
            setData((prev) =>
              applyPortfolio({
                ...(prev ?? { equity: [], trades: [], pnl: 0 }),
                trades: payload.trades!.map((t) => ({ pnl: Number(t.pnl || 0) })),
                pnl,
                equity: [start + pnl],
              }),
            );
          } else if (payload.portfolio || payload.audit_trades) {
            setData((prev) => applyPortfolio({ ...(prev ?? { equity: [], trades: [], pnl: 0 }) }));
          }
        } catch {
          // ignore
        }
      };
      ws.onerror = () => ws?.close();
      ws.onclose = () => {
        simWsRef.current = null;
        if (unmount) {
          return;
        }
        const delay = Math.min(1000 * 2 ** attempt, 10000);
        attempt += 1;
        reconnectTimer = setTimeout(connect, delay);
      };
    };
    connect();
    return () => {
      unmount = true;
      if (reconnectTimer) {
        clearTimeout(reconnectTimer);
      }
      simWsRef.current = null;
      ws?.close();
    };
  }, [wsBase]);

  useEffect(() => {
    const w = simWsRef.current;
    if (w?.readyState === WebSocket.OPEN) {
      w.send(JSON.stringify({ type: "chart", symbol: chartSymbol }));
    }
  }, [chartSymbol]);

  return (
    <div className="flex min-h-0 w-full min-w-0 flex-1 flex-col">
      {offline ? (
        <div className="mb-3 shrink-0 rounded bg-yellow-700/80 p-2 text-center text-sm text-yellow-100">
          ⚠ Offline Mode (showing cached data)
        </div>
      ) : null}
      <LivePortfolioProvider value={livePortfolio}>
        <DashboardBuilderGate
          storageKey="mia-sim"
          initialWidgets={SIM_WIDGETS}
          context={{
            data,
            candles,
            markers,
            decisionMarkers,
            latestDecision,
            livePrice: simPrice,
            account,
            isSim: true,
            fundsScope: "simulation",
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
      </LivePortfolioProvider>
    </div>
  );
}
