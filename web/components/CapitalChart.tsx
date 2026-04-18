"use client";

import { useEffect, useState } from "react";
import dynamic from "next/dynamic";

import { apiClient } from "@/lib/apiClient";

const Plot = dynamic(() => import("react-plotly.js"), { ssr: false }) as any;

type CapitalPoint = {
  time: string | number;
  equity: number;
  gain: number;
  base: number;
};

export default function CapitalChart({ fundsScope }: { fundsScope: "home" | "simulation" }) {
  const [points, setPoints] = useState<CapitalPoint[]>([]);

  useEffect(() => {
    const fetchCurve = async () => {
      try {
        const res = await apiClient.get<CapitalPoint[]>("/capital_curve", {
          params: { scope: fundsScope },
        });
        setPoints(Array.isArray(res.data) ? res.data : []);
      } catch {
        setPoints([]);
      }
    };
    void fetchCurve();
    const intervalId = setInterval(() => void fetchCurve(), 5000);
    return () => clearInterval(intervalId);
  }, [fundsScope]);

  const times = points.map((d) => d.time);
  const ledgerLabel =
    fundsScope === "home" ? "Live ledger (Coinbase-linked capital)" : "Paper ledger (simulation only)";

  return (
    <div className="min-h-0 w-full min-w-0" data-mia-no-page-swipe>
    <p className="mb-2 text-xs text-gray-500">{ledgerLabel}</p>
    <Plot
      data={[
        {
          x: times,
          y: points.map((d) => d.equity),
          type: "scatter",
          mode: "lines",
          name: "Equity",
          line: { color: "#3B82F6", width: 3 },
          customdata: points.map((d) => (((d.equity - d.base) / (d.base || 1)) * 100).toFixed(2)),
          hovertemplate: "Equity: £%{y:.2f}<br>Above base: %{customdata}%<extra></extra>",
        },
        {
          x: times,
          y: points.map((d) => d.base),
          type: "scatter",
          mode: "lines",
          name: "Base Capital",
          line: { color: "#A1A1AA", dash: "dot" },
          hovertemplate: "Base: £%{y:.2f}<extra></extra>",
        },
        {
          x: times,
          y: points.map((d) => d.gain),
          type: "scatter",
          mode: "lines",
          name: "Gain Pot",
          line: { color: "#22C55E", width: 3 },
          hovertemplate: "Gain pot: £%{y:.2f}<extra></extra>",
        },
      ]}
      layout={{
        paper_bgcolor: "#0B0F1A",
        plot_bgcolor: "#0B0F1A",
        font: { color: "#fff" },
        margin: { t: 20, l: 40, r: 20, b: 40 },
        legend: { orientation: "h" },
      }}
      style={{ width: "100%", height: "300px" }}
      config={{ displayModeBar: false, responsive: true }}
      useResizeHandler
    />
    </div>
  );
}
