import { useState } from "react";
import {
  inspectTradingSignal,
  type SignalInspection,
  type SignalInspectionGate,
  type InspectTradingSignalParams,
} from "@workspace/api-client-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Microscope, ShieldCheck, ShieldAlert, ShieldOff, Loader2 } from "lucide-react";

type Mode = "live" | "paper";

function gateBadge(status: SignalInspectionGate["status"]) {
  if (status === "pass") {
    return (
      <Badge className="bg-emerald-500/10 text-emerald-500 hover:bg-emerald-500/20 gap-1">
        <ShieldCheck className="w-3 h-3" /> PASS
      </Badge>
    );
  }
  if (status === "block") {
    return (
      <Badge className="bg-red-500/10 text-red-500 hover:bg-red-500/20 gap-1">
        <ShieldAlert className="w-3 h-3" /> BLOCK
      </Badge>
    );
  }
  return (
    <Badge className="bg-muted text-muted-foreground hover:bg-muted gap-1">
      <ShieldOff className="w-3 h-3" /> N/A
    </Badge>
  );
}

function actionBadge(action: "BUY" | "SELL" | "HOLD") {
  const cls =
    action === "BUY"
      ? "bg-emerald-500/10 text-emerald-500 hover:bg-emerald-500/20"
      : action === "SELL"
      ? "bg-red-500/10 text-red-500 hover:bg-red-500/20"
      : "bg-amber-500/10 text-amber-500 hover:bg-amber-500/20";
  return <Badge className={cls}>{action}</Badge>;
}

export function DecisionInspector({ symbol }: { symbol: string }) {
  const [mode, setMode] = useState<Mode>("live");
  const [data, setData] = useState<SignalInspection | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function fetchInspection() {
    setLoading(true);
    setError(null);
    try {
      const params: InspectTradingSignalParams = { symbol, mode };
      const result = await inspectTradingSignal(params);
      setData(result);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to fetch decision");
      setData(null);
    } finally {
      setLoading(false);
    }
  }

  return (
    <Card data-testid="card-decision-inspector">
      <CardHeader>
        <div className="flex items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-2">
            <Microscope className="w-5 h-5 text-primary" />
            Decision Inspector
          </CardTitle>
          <Tabs value={mode} onValueChange={(v) => setMode(v as Mode)}>
            <TabsList className="bg-card border border-border h-8">
              <TabsTrigger value="live" className="text-xs px-2 py-0.5" data-testid="tab-mode-live">Live</TabsTrigger>
              <TabsTrigger value="paper" className="text-xs px-2 py-0.5" data-testid="tab-mode-paper">Paper</TabsTrigger>
            </TabsList>
          </Tabs>
        </div>
        <p className="text-xs text-muted-foreground mt-1">
          Preview MIA's next decision for {symbol} — runs the full pipeline (no DB writes).
        </p>
      </CardHeader>
      <CardContent className="space-y-4">
        <Button
          onClick={fetchInspection}
          disabled={loading}
          className="w-full"
          data-testid="button-get-current-signal"
        >
          {loading ? (
            <>
              <Loader2 className="w-4 h-4 mr-2 animate-spin" /> Computing…
            </>
          ) : (
            <>Get current signal</>
          )}
        </Button>

        {error && (
          <div
            className="text-sm text-red-500 bg-red-500/10 border border-red-500/20 rounded-md p-3"
            data-testid="text-inspector-error"
          >
            {error}
          </div>
        )}

        {data && (
          <div className="space-y-4" data-testid="container-inspection-result">
            <div className="grid grid-cols-2 gap-3 text-sm">
              <div className="bg-secondary/40 rounded-md p-3 border border-border/50">
                <div className="text-xs text-muted-foreground mb-1">Raw signal</div>
                <div className="flex items-center gap-2">
                  {actionBadge(data.signal)}
                  <span className="text-xs text-muted-foreground">
                    {Math.round(data.confidence * 100)}%
                  </span>
                </div>
              </div>
              <div className="bg-secondary/40 rounded-md p-3 border border-border/50">
                <div className="text-xs text-muted-foreground mb-1">Final action</div>
                <div className="flex items-center gap-2" data-testid="text-final-action">
                  {actionBadge(data.finalAction)}
                  {data.finalAction !== data.signal && (
                    <span className="text-xs text-red-500">gated</span>
                  )}
                </div>
              </div>
              <div className="bg-secondary/40 rounded-md p-3 border border-border/50">
                <div className="text-xs text-muted-foreground mb-1">p(win)</div>
                <div className="font-mono text-base" data-testid="text-pwin">
                  {data.pwinModelExists ? data.pwin.toFixed(2) : "—"}
                  {!data.pwinModelExists && (
                    <span className="text-xs text-muted-foreground ml-2">untrained</span>
                  )}
                </div>
              </div>
              <div className="bg-secondary/40 rounded-md p-3 border border-border/50">
                <div className="text-xs text-muted-foreground mb-1">Trade grade</div>
                <div className="font-mono text-base" data-testid="text-trade-grade">
                  {data.tradeGrade ?? "—"}
                </div>
              </div>
              <div className="bg-secondary/40 rounded-md p-3 border border-border/50">
                <div className="text-xs text-muted-foreground mb-1">Entry quality</div>
                <div className="font-mono text-sm">
                  {data.entryQuality != null ? data.entryQuality.toFixed(2) : "—"}
                </div>
              </div>
              <div className="bg-secondary/40 rounded-md p-3 border border-border/50">
                <div className="text-xs text-muted-foreground mb-1">Position size</div>
                <div className="font-mono text-sm">
                  {data.positionSize != null
                    ? `${(data.positionSize * 100).toFixed(0)}%`
                    : "—"}
                </div>
              </div>
              <div className="bg-secondary/40 rounded-md p-3 border border-border/50">
                <div className="text-xs text-muted-foreground mb-1">Regime</div>
                <div className="font-mono text-xs">{data.regime}</div>
              </div>
              <div className="bg-secondary/40 rounded-md p-3 border border-border/50">
                <div className="text-xs text-muted-foreground mb-1">Predicted next regime</div>
                <div className="font-mono text-xs">
                  {data.predictedNextRegime ?? "—"}
                  {data.predictedNextRegime && (
                    <span className="text-muted-foreground ml-2">
                      {(data.predictedNextRegimeProb * 100).toFixed(0)}%
                    </span>
                  )}
                </div>
              </div>
              <div className="bg-secondary/40 rounded-md p-3 border border-border/50">
                <div className="text-xs text-muted-foreground mb-1">Take profit</div>
                <div className="font-mono text-sm">
                  {data.takeProfitPct != null ? `${data.takeProfitPct}%` : "—"}
                </div>
              </div>
              <div className="bg-secondary/40 rounded-md p-3 border border-border/50">
                <div className="text-xs text-muted-foreground mb-1">Stop loss</div>
                <div className="font-mono text-sm">
                  {data.stopLossPct != null ? `${data.stopLossPct}%` : "—"}
                </div>
              </div>
            </div>

            <div className="text-xs text-muted-foreground">
              Strategy: <span className="text-foreground font-mono">{data.strategy}</span> ·
              TP/SL source: <span className="text-foreground">{data.tpSlSource}</span>
            </div>

            <div>
              <div className="text-sm font-medium mb-2">Gate checks</div>
              <ul className="space-y-2" data-testid="list-gates">
                {data.gates.map((g) => (
                  <li
                    key={g.name}
                    className="flex items-start justify-between gap-3 text-sm bg-secondary/40 border border-border/50 rounded-md p-3"
                    data-testid={`gate-${g.name.toLowerCase().replace(/\s+/g, "-")}`}
                  >
                    <div>
                      <div className="font-medium">{g.name}</div>
                      <div className="text-xs text-muted-foreground mt-0.5">{g.detail}</div>
                    </div>
                    {gateBadge(g.status)}
                  </li>
                ))}
              </ul>
            </div>

            {data.reasoning.length > 0 && (
              <div>
                <div className="text-sm font-medium mb-2">Reasoning</div>
                <ul className="space-y-2">
                  {data.reasoning.map((r, i) => (
                    <li
                      key={i}
                      className="text-xs text-muted-foreground bg-secondary/30 p-2 rounded-md border border-border/30 font-mono"
                    >
                      {r}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
