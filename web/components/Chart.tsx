"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CandlestickData, ColorType, IChartApi, ISeriesApi, createChart } from "lightweight-charts";

import { alignDecisionMarkersToCandles } from "@/lib/decisionMarkers";
import { usePageSwipeLock } from "@/components/PageSwipeLockContext";
import { sanitizePnlLineSeries } from "@/lib/candleSeries";
import { round2 } from "@/lib/format";

export type ChartDecisionMarker = {
  timestamp: number;
  price: number;
  decision: "buy" | "sell" | "hold";
};

type TradeMarker = {
  timestamp: number;
  price: number;
  side: "buy" | "sell";
  pnl?: number;
};

type Props = {
  data: CandlestickData[];
  /** Executed trades — used for cumulative PnL line only. */
  trades?: TradeMarker[];
  /** Ensemble decision at each closed candle (buy / sell / hold). */
  decisions?: ChartDecisionMarker[];
  livePrice?: number | null;
  /** Shown above the chart (e.g. active Coinbase pair). */
  symbol?: string | null;
};

/** Buy=yellow, sell=green, hold=blue (per product spec). */
function decisionMarkerStyle(d: ChartDecisionMarker) {
  if (d.decision === "hold") {
    return {
      position: "inBar" as const,
      color: "#2563EB",
      shape: "circle" as const,
      text: "HOLD",
    };
  }
  if (d.decision === "sell") {
    return {
      position: "aboveBar" as const,
      color: "#22C55E",
      shape: "arrowDown" as const,
      text: "SELL",
    };
  }
  return {
    position: "belowBar" as const,
    color: "#EAB308",
    shape: "arrowUp" as const,
    text: "BUY",
  };
}

/** Min Unix seconds so we never plot 1970 or invalid `time` (avoids vertical connectors). */
const MIN_TRADE_TS = 1_000_000_000;

/** lightweight-charts requires monotonically increasing `time` on setData (trades may arrive out of order). */
function buildAscendingCumulativePnl(trades: TradeMarker[]): { time: number; value: number }[] {
  if (!trades.length) {
    return [];
  }
  const sorted = [...trades].sort((a, b) => {
    const ta = Number(a.timestamp);
    const tb = Number(b.timestamp);
    return ta - tb;
  });
  let cum = 0;
  const out: { time: number; value: number }[] = [];
  for (const m of sorted) {
    const t = Number(m.timestamp);
    if (!Number.isFinite(t) || t < MIN_TRADE_TS) {
      continue;
    }
    const leg = Number(m.pnl ?? 0);
    if (!Number.isFinite(leg)) {
      continue;
    }
    cum = round2(cum + leg);
    const prev = out[out.length - 1];
    if (prev && prev.time === t) {
      prev.value = cum;
    } else {
      out.push({ time: t, value: cum });
    }
  }
  return out;
}

/** Same ordering guarantee as PnL — candlestick setData must be time-ascending. */
function sortCandlesAscending(data: CandlestickData[]): CandlestickData[] {
  if (data.length <= 1) {
    return data;
  }
  const sorted = [...data].sort((a, b) => Number(a.time) - Number(b.time));
  const out: CandlestickData[] = [];
  for (const c of sorted) {
    const last = out[out.length - 1];
    if (last && Number(last.time) === Number(c.time)) {
      out[out.length - 1] = c;
    } else {
      out.push(c);
    }
  }
  return out;
}

export default function Chart({
  data,
  trades = [],
  decisions = [],
  livePrice = null,
  symbol = null,
}: Props) {
  const { acquireChartSwipeLock, releaseChartSwipeLock } = usePageSwipeLock();
  const chartInteractionRef = useRef(false);

  const candleData = useMemo(() => sortCandlesAscending(data), [data]);
  const pnlData = useMemo(
    () => sanitizePnlLineSeries(buildAscendingCumulativePnl(trades)),
    [trades],
  );
  const candleMarkers = useMemo(() => {
    const aligned = alignDecisionMarkersToCandles(decisions, candleData);
    return aligned.map((d) => {
      const st = decisionMarkerStyle(d);
      return {
        time: d.timestamp as unknown as CandlestickData["time"],
        position: st.position,
        color: st.color,
        shape: st.shape,
        text: st.text,
      };
    });
  }, [decisions, candleData]);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleSeriesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const pnlSeriesRef = useRef<ISeriesApi<"Line"> | null>(null);
  const lastCandleRef = useRef<CandlestickData | null>(null);
  const [chartReady, setChartReady] = useState(false);
  const [hScroll, setHScroll] = useState<{ from: number; to: number; len: number } | null>(null);
  const sliderLockRef = useRef(false);

  /** Lock page swipe while interacting with the chart. Do not call setPointerCapture on this
   *  wrapper — it would steal pointer events from the library canvas and break pan/drag. */
  const onChartPointerDown = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      if (chartInteractionRef.current) {
        return;
      }
      chartInteractionRef.current = true;
      acquireChartSwipeLock();
      const pid = e.pointerId;
      const finish = (ev: PointerEvent) => {
        if (ev.pointerId !== pid) return;
        document.removeEventListener("pointerup", finish);
        document.removeEventListener("pointercancel", finish);
        chartInteractionRef.current = false;
        releaseChartSwipeLock();
      };
      document.addEventListener("pointerup", finish);
      document.addEventListener("pointercancel", finish);
    },
    [acquireChartSwipeLock, releaseChartSwipeLock],
  );

  useEffect(
    () => () => {
      if (chartInteractionRef.current) {
        chartInteractionRef.current = false;
        releaseChartSwipeLock();
      }
    },
    [releaseChartSwipeLock],
  );

  // One-time chart + series init; candle/PNL updates are applied in subsequent effects.
  useEffect(() => {
    if (!containerRef.current) {
      return;
    }

    const chart = createChart(containerRef.current, {
      width: containerRef.current.clientWidth,
      height: Math.max(200, Math.min(400, containerRef.current.clientHeight || 320)),
      layout: {
        background: { type: ColorType.Solid, color: "#0B0F1A" },
        textColor: "#cbd5e1",
      },
      grid: {
        vertLines: { color: "#1f2937" },
        horzLines: { color: "#1f2937" },
      },
      // mouseWheel scroll: zoom in/out (handleScale). Time-axis pan via drag or slider, not wheel
      // (keeps vertical wheel from panning the series horizontally).
      handleScroll: {
        mouseWheel: false,
        pressedMouseMove: true,
        horzTouchDrag: true,
        vertTouchDrag: false,
      },
      handleScale: {
        mouseWheel: true,
        pinch: true,
      },
      // OHLC (~1e4–1e5) and cumulative PnL (~±1e2) must not share one scale or candles collapse to a flat line.
      rightPriceScale: {
        borderColor: "#334155",
      },
      leftPriceScale: {
        visible: true,
        borderColor: "#334155",
      },
    });

    const candleSeries = chart.addCandlestickSeries({ priceScaleId: "right" });
    candleSeries.setData(candleData);
    candleSeriesRef.current = candleSeries;
    lastCandleRef.current = candleData.length ? candleData[candleData.length - 1] : null;

    const pnlSeries = chart.addLineSeries({
      priceScaleId: "left",
      color: "#3B82F6",
      lineWidth: 2,
      priceLineVisible: false,
      lastValueVisible: false,
    });
    pnlSeries.setData(pnlData as any);
    pnlSeriesRef.current = pnlSeries;

    candleSeries.setMarkers(candleMarkers as any);

    chartRef.current = chart;
    setChartReady(true);

    const handleResize = () => {
      if (!containerRef.current || !chartRef.current) {
        return;
      }
      const h = Math.max(200, Math.min(400, containerRef.current.clientHeight || 320));
      chartRef.current.applyOptions({
        width: containerRef.current.clientWidth,
        height: h,
      });
    };

    window.addEventListener("resize", handleResize);
    const ro = new ResizeObserver(handleResize);
    ro.observe(containerRef.current);

    return () => {
      setChartReady(false);
      ro.disconnect();
      window.removeEventListener("resize", handleResize);
      chart.remove();
      chartRef.current = null;
      candleSeriesRef.current = null;
      pnlSeriesRef.current = null;
      lastCandleRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- intentional mount-only; avoids recreating chart on every tick
  }, []);

  useEffect(() => {
    if (!chartReady || !chartRef.current) {
      return;
    }
    const ts = chartRef.current.timeScale();
    const sync = () => {
      const vr = ts.getVisibleLogicalRange();
      if (!vr || !candleData.length) {
        setHScroll(null);
        return;
      }
      setHScroll({ from: vr.from, to: vr.to, len: candleData.length });
    };
    ts.subscribeVisibleLogicalRangeChange(sync);
    sync();
    return () => {
      ts.unsubscribeVisibleLogicalRangeChange(sync);
    };
  }, [chartReady, candleData.length]);

  useEffect(() => {
    if (!candleSeriesRef.current) {
      return;
    }
    candleSeriesRef.current.setData(candleData);
    lastCandleRef.current = candleData.length ? candleData[candleData.length - 1] : null;
    candleSeriesRef.current.setMarkers(candleMarkers as any);
  }, [candleData, candleMarkers]);

  useEffect(() => {
    if (!pnlSeriesRef.current) {
      return;
    }
    pnlSeriesRef.current.setData(pnlData as any);
  }, [pnlData]);

  useEffect(() => {
    if (!chartReady || !chartRef.current) {
      return;
    }
    chartRef.current.applyOptions({
      leftPriceScale: { visible: pnlData.length > 0 },
    });
  }, [chartReady, pnlData.length]);

  useEffect(() => {
    if (!candleSeriesRef.current || !lastCandleRef.current || !livePrice || livePrice <= 0) {
      return;
    }
    const previous = lastCandleRef.current;
    if (typeof previous.time !== "number") {
      return;
    }
    const updatedCandle: CandlestickData = {
      time: previous.time,
      open: previous.open,
      high: Math.max(previous.high, livePrice),
      low: Math.min(previous.low, livePrice),
      close: livePrice,
    };
    candleSeriesRef.current.update(updatedCandle);
    lastCandleRef.current = updatedCandle;
  }, [livePrice]);

  return (
    <div className="flex h-full min-h-[200px] w-full flex-col" data-mia-no-page-swipe>
      {symbol ? (
        <p className="mb-1 shrink-0 text-xs font-medium text-gray-400" title="Active trading pair">
          {symbol}
        </p>
      ) : null}
      <p className="mb-1 shrink-0 text-[10px] leading-snug text-gray-500">
        <span className="text-gray-400">Ensemble (each closed candle)</span> —{" "}
        <span className="text-[#EAB308]">BUY</span> · <span className="text-[#22C55E]">SELL</span> ·{" "}
        <span className="text-[#2563EB]">HOLD</span>
        <span className="block text-gray-600">
          Not every signal is filled — gates/cooldowns apply. Blue PnL (left axis) uses realized closed fills; candles use the right price scale.
        </span>
      </p>
      <div
        className="min-h-[180px] w-full flex-1 touch-pan-y select-none"
        onPointerDown={onChartPointerDown}
      >
        <div ref={containerRef} className="h-full min-h-[180px] w-full" />
      </div>
      {(() => {
        if (!hScroll || hScroll.len <= 2) {
          return null;
        }
        const span = hScroll.to - hScroll.from;
        const maxFrom = Math.max(0, hScroll.len - span);
        if (maxFrom <= 0.01) {
          return null;
        }
        const v = Math.min(Math.max(0, hScroll.from), maxFrom);
        return (
          <div className="mt-1 shrink-0 px-0.5">
            <div className="mb-0.5 flex items-center justify-between text-[10px] text-gray-600">
              <span>Time range</span>
              <span className="tabular-nums text-gray-500">{Math.round(span)} bars visible</span>
            </div>
            <input
              type="range"
              aria-label="Scroll chart horizontally"
              className="h-2 w-full cursor-pointer appearance-none rounded bg-[#1a2235] accent-blue-500 [&::-webkit-slider-thumb]:h-3 [&::-webkit-slider-thumb]:w-3 [&::-webkit-slider-thumb]:cursor-grab [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:rounded-sm [&::-webkit-slider-thumb]:bg-slate-300 active:[&::-webkit-slider-thumb]:cursor-grabbing"
              min={0}
              max={maxFrom}
              step={0.01}
              value={v}
              onPointerDown={() => {
                if (!sliderLockRef.current) {
                  sliderLockRef.current = true;
                  acquireChartSwipeLock();
                }
              }}
              onPointerUp={() => {
                if (sliderLockRef.current) {
                  sliderLockRef.current = false;
                  releaseChartSwipeLock();
                }
              }}
              onPointerCancel={() => {
                if (sliderLockRef.current) {
                  sliderLockRef.current = false;
                  releaseChartSwipeLock();
                }
              }}
              onInput={(e) => {
                const chart = chartRef.current;
                if (!chart || !hScroll) {
                  return;
                }
                const w = hScroll.to - hScroll.from;
                const from = Number((e.target as HTMLInputElement).value);
                const clamped = Math.min(from, maxFrom);
                chart.timeScale().setVisibleLogicalRange({ from: clamped, to: clamped + w });
              }}
            />
          </div>
        );
      })()}
    </div>
  );
}
