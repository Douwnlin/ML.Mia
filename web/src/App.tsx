import {
  actionResultSchema,
  EXTERNAL_DECISION_CONFIG_KEYS,
  externalDecisionResponseSchema,
  paths,
  portfolioResponseSchema,
  RUNTIME_CONFIG_HINT_KEYS,
  runtimeConfigUpdateSchema,
  simStateResponseSchema,
  type ExternalDecisionResponse,
  type PortfolioResponse,
  type SimStateResponse,
} from "@mia/shared";
import { useCallback, useEffect, useState } from "react";

async function fetchJson(url: string, init?: RequestInit): Promise<unknown> {
  const r = await fetch(url, init);
  if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
  return r.json();
}

const pre = { margin: "0.5rem 0", fontSize: "0.85rem", opacity: 0.9 } as const;
const btn = {
  marginRight: "0.5rem",
  marginBottom: "0.5rem",
  padding: "0.35rem 0.65rem",
  cursor: "pointer",
} as const;
const textarea = {
  width: "100%",
  minHeight: 140,
  fontFamily: "ui-monospace, monospace",
  fontSize: "0.8rem",
} as const;

export default function App() {
  const [health, setHealth] = useState<string>("…");
  const [sim, setSim] = useState<SimStateResponse | null>(null);
  const [decision, setDecision] = useState<ExternalDecisionResponse | null>(null);
  const [portfolio, setPortfolio] = useState<PortfolioResponse | null>(null);
  const [learningPwin, setLearningPwin] = useState<unknown>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const [runtimePatchJson, setRuntimePatchJson] = useState<string>('{\n  "risk_per_trade_pct": 0.01,\n  "tpsl_adaptive_enabled": false\n}');
  const [externalConfigJson, setExternalConfigJson] = useState<string>(
    '{\n  "multiAgentEnabled": true,\n  "multiAgentMode": "best",\n  "minConfidenceToBuyPaper": 0.0\n}'
  );
  const [decisionSymbol, setDecisionSymbol] = useState("BTC-USD");
  const [decisionPrice, setDecisionPrice] = useState("65000");

  const refreshAll = useCallback(async () => {
    setErr(null);
    const h = await fetchJson(paths.externalHealth);
    setHealth(JSON.stringify(h));

    const st = await fetchJson(paths.simState);
    const sp = simStateResponseSchema.safeParse(st);
    if (!sp.success) throw new Error(`Sim state contract mismatch: ${sp.error.message}`);
    setSim(sp.data);

    const port = await fetchJson(paths.portfolio);
    const p2 = portfolioResponseSchema.safeParse(port);
    if (!p2.success) throw new Error(`Portfolio contract mismatch: ${p2.error.message}`);
    setPortfolio(p2.data);

    try {
      const pw = await fetchJson(`${paths.learningPwinSummary}?mode=SIM`);
      setLearningPwin(pw);
    } catch {
      setLearningPwin(null);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        await refreshAll();
        const dec = await fetchJson(paths.externalDecision, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            symbol: "BTC-USD",
            price: 65000,
            indicators: { rsi: 50, macd: 0, macdSignal: 0 },
          }),
        });
        const parsed = externalDecisionResponseSchema.safeParse(dec);
        if (!parsed.success) {
          throw new Error(`External decision contract mismatch: ${parsed.error.message}`);
        }
        if (!cancelled) setDecision(parsed.data);
      } catch (e) {
        if (!cancelled) setErr(e instanceof Error ? e.message : String(e));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [refreshAll]);

  async function applyRuntimePatch() {
    setBusy("runtime");
    setErr(null);
    try {
      let patch: Record<string, unknown>;
      try {
        patch = JSON.parse(runtimePatchJson) as Record<string, unknown>;
      } catch {
        throw new Error("Runtime patch: invalid JSON");
      }
      const body = runtimeConfigUpdateSchema.parse({ patch });
      const res = await fetchJson(paths.simRuntimeConfig, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const ar = actionResultSchema.safeParse(res);
      if (!ar.success) throw new Error(`ActionResult mismatch: ${ar.error.message}`);
      setSim(ar.data.state);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  }

  async function runExternalDecision() {
    setBusy("decision");
    setErr(null);
    try {
      let cfg: Record<string, unknown> | undefined;
      try {
        const o = JSON.parse(externalConfigJson) as unknown;
        cfg = typeof o === "object" && o !== null && !Array.isArray(o) ? (o as Record<string, unknown>) : undefined;
      } catch {
        throw new Error("External config: invalid JSON");
      }
      const price = Number(decisionPrice);
      if (!Number.isFinite(price) || price <= 0) throw new Error("Price must be a positive number");

      const dec = await fetchJson(paths.externalDecision, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          symbol: decisionSymbol.trim() || "BTC-USD",
          price,
          indicators: { rsi: 52, macd: 0.01, macdSignal: 0.005 },
          config: cfg,
        }),
      });
      const parsed = externalDecisionResponseSchema.safeParse(dec);
      if (!parsed.success) throw new Error(parsed.error.message);
      setDecision(parsed.data);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div style={{ fontFamily: "system-ui, sans-serif", padding: "1.25rem", maxWidth: 920 }}>
      <h1 style={{ marginTop: 0 }}>MIA — Replit UI</h1>
      <p style={pre}>
        Contract-first: types and Zod from <code>@mia/shared</code> (run <code>npm run contract</code> after Python API
        changes). Adjust <strong>runtime_config</strong> (sim brain) and <strong>external decision config</strong> (per-request
        overlays) below.
      </p>

      <div style={{ marginBottom: "1rem" }}>
        <button type="button" style={btn} onClick={() => refreshAll().catch((e) => setErr(String(e)))}>
          Refresh sim / portfolio / learning
        </button>
        {busy && <span style={{ fontSize: "0.85rem" }}>Working: {busy}…</span>}
      </div>

      <h2>External health</h2>
      <pre style={{ fontSize: "0.8rem", overflow: "auto" }}>{health}</pre>

      <h2>Sim state — runtime brain config</h2>
      {sim && (
        <>
          <p style={pre}>
            <strong>execution_mode</strong>: {sim.execution_mode} · <strong>brain_mode</strong>: {sim.brain_mode} ·{" "}
            <strong>equity</strong>: {sim.equity}
          </p>
          <pre style={{ ...textarea, minHeight: 200, overflow: "auto" }}>
            {JSON.stringify(sim.runtime_config ?? {}, null, 2)}
          </pre>
          <p style={pre}>
            Hint keys (subset): {RUNTIME_CONFIG_HINT_KEYS.join(", ")}
          </p>
        </>
      )}

      <h3>PUT {paths.simRuntimeConfig} — merge patch</h3>
      <textarea
        style={textarea}
        value={runtimePatchJson}
        onChange={(e) => setRuntimePatchJson(e.target.value)}
        spellCheck={false}
      />
      <div>
        <button type="button" style={btn} onClick={() => void applyRuntimePatch()} disabled={busy !== null}>
          Apply runtime patch
        </button>
      </div>

      <h2>POST {paths.externalDecision}</h2>
      <div style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem", alignItems: "center", marginBottom: "0.5rem" }}>
        <label>
          Symbol{" "}
          <input value={decisionSymbol} onChange={(e) => setDecisionSymbol(e.target.value)} style={{ width: 120 }} />
        </label>
        <label>
          Price{" "}
          <input value={decisionPrice} onChange={(e) => setDecisionPrice(e.target.value)} style={{ width: 100 }} />
        </label>
      </div>
      <p style={pre}>
        Config keys (snake_case after server clamp; camelCase accepted in JSON): {EXTERNAL_DECISION_CONFIG_KEYS.join(", ")}
      </p>
      <textarea
        style={textarea}
        value={externalConfigJson}
        onChange={(e) => setExternalConfigJson(e.target.value)}
        spellCheck={false}
      />
      <div>
        <button type="button" style={btn} onClick={() => void runExternalDecision()} disabled={busy !== null}>
          Run decision
        </button>
      </div>

      {decision && (
        <>
          <h3>Last decision</h3>
          <pre style={{ fontSize: "0.8rem", overflow: "auto" }}>
            {JSON.stringify(
              {
                signal: decision.signal,
                confidence: decision.confidence,
                entryQuality: decision.entryQuality,
                tradeGrade: decision.tradeGrade,
                positionSize: decision.positionSize,
                tp: decision.tp,
                sl: decision.sl,
                metadata: decision.metadata,
                version: decision.version,
              },
              null,
              2
            )}
          </pre>
        </>
      )}

      <h2>GET {paths.portfolio}</h2>
      {portfolio && (
        <pre style={{ fontSize: "0.8rem", overflow: "auto" }}>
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

      <h2>Learning — GET {paths.learningPwinSummary}</h2>
      <pre style={{ fontSize: "0.8rem", overflow: "auto" }}>
        {learningPwin ? JSON.stringify(learningPwin, null, 2) : "(unavailable or API only)"}
      </pre>

      <h2>API paths reference</h2>
      <pre style={{ fontSize: "0.75rem", overflow: "auto" }}>{JSON.stringify(paths, null, 2)}</pre>

      {err && (
        <p style={{ color: "crimson", marginTop: "1rem" }}>
          {err} — start API on :8000 or check Vite proxy (<code>web/vite.config.ts</code>).
        </p>
      )}
    </div>
  );
}
