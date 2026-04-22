import {
  externalDecisionResponseSchema,
  paths,
  portfolioResponseSchema,
  type ExternalDecisionResponse,
  type PortfolioResponse,
} from "@mia/shared";
import { useEffect, useState } from "react";

async function fetchJson(url: string, init?: RequestInit): Promise<unknown> {
  const r = await fetch(url, init);
  if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
  return r.json();
}

export default function App() {
  const [health, setHealth] = useState<string>("…");
  const [decision, setDecision] = useState<ExternalDecisionResponse | null>(null);
  const [portfolio, setPortfolio] = useState<PortfolioResponse | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const h = await fetchJson(paths.externalHealth);
        if (!cancelled) setHealth(JSON.stringify(h));
        const dec = await fetchJson(paths.externalDecision, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            symbol: "BTC-USD",
            price: 1,
            indicators: { rsi: 50, macd: 0, macdSignal: 0 },
          }),
        });
        const parsed = externalDecisionResponseSchema.safeParse(dec);
        if (!parsed.success) {
          throw new Error(`External decision contract mismatch: ${parsed.error.message}`);
        }
        if (!cancelled) setDecision(parsed.data);

        const port = await fetchJson(paths.portfolio);
        const p2 = portfolioResponseSchema.safeParse(port);
        if (!p2.success) {
          throw new Error(`Portfolio contract mismatch: ${p2.error.message}`);
        }
        if (!cancelled) setPortfolio(p2.data);
      } catch (e) {
        if (!cancelled) setErr(e instanceof Error ? e.message : String(e));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div style={{ fontFamily: "system-ui", padding: "1.5rem", maxWidth: 720 }}>
      <h1>MIA</h1>
      <p>UI consumes <code>@mia/shared</code> types + Zod — API drift fails typecheck or runtime parse.</p>
      <h2>External health</h2>
      <pre>{health}</pre>
      <h2>POST {paths.externalDecision}</h2>
      {decision && (
        <pre>
          {JSON.stringify(
            {
              signal: decision.signal,
              confidence: decision.confidence,
              entryQuality: decision.entryQuality,
              tradeGrade: decision.tradeGrade,
              positionSize: decision.positionSize,
              tp: decision.tp,
              sl: decision.sl,
              version: decision.version,
            },
            null,
            2
          )}
        </pre>
      )}
      <h2>GET {paths.portfolio}</h2>
      {portfolio && (
        <pre>
          {JSON.stringify(
            {
              pnl: portfolio.pnl,
              closed_trade_count: portfolio.closed_trade_count,
              open_position_count: portfolio.open_position_count,
            },
            null,
            2
          )}
        </pre>
      )}
      {err && (
        <p style={{ color: "crimson" }}>
          {err} (start API on :8000 or check Vite proxy)
        </p>
      )}
    </div>
  );
}
