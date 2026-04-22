import { useState, useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Label } from "@/components/ui/label";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Shuffle, RefreshCw, CheckCircle2, XCircle, Sparkles, RotateCcw } from "lucide-react";
import { useToast } from "@/hooks/use-toast";

const API_BASE = `${import.meta.env.BASE_URL}api`;

type Mode = "paper" | "live";

interface RotationStat {
  symbol: string;
  trades: number;
  wins: number;
  winRate: number;
  meanPnl: number;
  sumPnl: number;
  lossStreak: number;
  drawdownPct: number;
  rawScore: number;
  score: number;
  active: boolean;
  exploration: boolean;
}
interface RotationDisabled { symbol: string; until: number; reason: string }
interface RotationSnapshot {
  mode: string;
  enabled: boolean;
  generatedAt: number;
  active: string[];
  exploration: string | null;
  disabled: RotationDisabled[];
  stats: RotationStat[];
}
interface RotationConfig {
  assetRotationEnabled: boolean;
  assetRotationMaxActive: number;
  assetRotationCoreSlots: number;
  assetRotationIntervalSec: number;
  assetRotationDisableCooldownSec: number;
  assetRotationLossStreak: number;
  assetRotationDrawdownPct: number;
  assetRotationStickyBonus: number;
  assetRotationLookbackTrades: number;
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, init);
  if (!res.ok) throw new Error(await res.text());
  return res.json() as Promise<T>;
}

function fmtPct(n: number, d = 1) { return `${(n * 100).toFixed(d)}%`; }
function fmtAbsPct(n: number, d = 1) { return `${n.toFixed(d)}%`; }
function fmtCountdown(untilMs: number): string {
  const ms = untilMs - Date.now();
  if (ms <= 0) return "ready";
  const s = Math.floor(ms / 1000);
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ${s % 60}s`;
  const h = Math.floor(m / 60);
  return `${h}h ${m % 60}m`;
}

export default function Rotation() {
  const [mode, setMode] = useState<Mode>(() => {
    if (typeof window === "undefined") return "paper";
    const saved = window.localStorage.getItem("mia-rotation-mode");
    return saved === "live" ? "live" : "paper";
  });
  useEffect(() => { try { window.localStorage.setItem("mia-rotation-mode", mode); } catch { /* ignore */ } }, [mode]);

  const [, setTick] = useState(0);
  useEffect(() => { const id = setInterval(() => setTick(t => t + 1), 1000); return () => clearInterval(id); }, []);

  const queryClient = useQueryClient();
  const { toast } = useToast();

  const { data: snap, isLoading } = useQuery<{ snapshot: RotationSnapshot }>({
    queryKey: ["rotation-snapshot", mode],
    queryFn: () => fetchJson<{ snapshot: RotationSnapshot }>(`/asset-rotation/snapshot?mode=${mode}`),
    refetchInterval: 5000,
  });

  const { data: cfg } = useQuery<RotationConfig>({
    queryKey: ["trading-config"],
    queryFn: () => fetchJson<RotationConfig>(`/trading/config`),
    refetchInterval: 10000,
  });

  const [edits, setEdits] = useState<Partial<RotationConfig>>({});
  const merged: RotationConfig | undefined = cfg ? { ...cfg, ...edits } : undefined;

  const refreshMut = useMutation({
    mutationFn: () => fetchJson(`/asset-rotation/refresh`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode }),
    }),
    onSuccess: () => {
      toast({ title: "Rotation refreshed", description: `${mode} snapshot recomputed from latest trades` });
      queryClient.invalidateQueries({ queryKey: ["rotation-snapshot", mode] });
    },
  });

  const resetMut = useMutation({
    mutationFn: () => fetchJson<{ cleared: string[] }>(`/asset-rotation/reset-disabled`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode }),
    }),
    onSuccess: (data) => {
      const n = data?.cleared?.length ?? 0;
      toast({
        title: n > 0 ? `Cleared ${n} cooldown${n === 1 ? "" : "s"}` : "Nothing to clear",
        description: n > 0
          ? `Re-enabled: ${data.cleared.join(", ")}. Symbols still tripping the rules will re-disable on next sweep.`
          : `No symbols were on cooldown in ${mode} mode.`,
      });
      queryClient.invalidateQueries({ queryKey: ["rotation-snapshot", mode] });
    },
  });

  const saveMut = useMutation({
    mutationFn: (body: Partial<RotationConfig>) => fetchJson(`/trading/config`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
    onSuccess: () => {
      toast({ title: "Rotation settings saved" });
      setEdits({});
      queryClient.invalidateQueries({ queryKey: ["trading-config"] });
      queryClient.invalidateQueries({ queryKey: ["rotation-snapshot", mode] });
    },
  });

  const snapshot = snap?.snapshot;
  const dirty = Object.keys(edits).length > 0;

  return (
    <div className="p-6 space-y-6 max-w-[1600px] mx-auto" data-testid="page-rotation">
      <div className="flex items-start justify-between flex-wrap gap-4">
        <div>
          <h1 className="text-3xl font-bold flex items-center gap-3">
            <Shuffle className="w-8 h-8 text-primary" />
            Dynamic Asset Rotation
          </h1>
          <p className="text-muted-foreground mt-1">
            MIA scores each selected symbol from recent SELL outcomes and only allows BUYs on the top performers.
            Bad performers are auto-disabled with a cooldown. One exploration slot keeps testing the rest.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Tabs value={mode} onValueChange={(v) => setMode(v as Mode)}>
            <TabsList>
              <TabsTrigger value="paper">Paper</TabsTrigger>
              <TabsTrigger value="live">Live</TabsTrigger>
            </TabsList>
          </Tabs>
          <Button size="sm" variant="outline" onClick={() => refreshMut.mutate()} disabled={refreshMut.isPending}>
            <RefreshCw className="w-4 h-4 mr-2" />
            Refresh now
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              const n = snapshot?.disabled?.length ?? 0;
              if (n === 0) { resetMut.mutate(); return; }
              if (confirm(`Re-enable all ${n} symbol(s) currently on cooldown in ${mode} mode?\n\nNote: Any that still trip the loss-streak / drawdown rules will be re-disabled on the next sweep.`)) {
                resetMut.mutate();
              }
            }}
            disabled={resetMut.isPending}
            data-testid="button-reset-cooldowns"
          >
            <RotateCcw className="w-4 h-4 mr-2" />
            Reset cooldowns
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Status ({mode})</CardDescription>
            <CardTitle className="text-lg flex items-center gap-2">
              {snapshot?.enabled
                ? <><CheckCircle2 className="w-5 h-5 text-emerald-400" />Active</>
                : <><XCircle className="w-5 h-5 text-muted-foreground" />Disabled</>}
            </CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-xs text-muted-foreground">
              {snapshot?.enabled
                ? "BUY gating is on — only active symbols below can open positions."
                : "All selected symbols are eligible to BUY (rotation off)."}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Active symbols</CardDescription>
            <CardTitle className="text-3xl">{snapshot?.active.length ?? "—"}</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="flex flex-wrap gap-1">
              {(snapshot?.active ?? []).map(s => (
                <Badge key={s} variant="outline" className="bg-emerald-500/10 text-emerald-400 border-emerald-500/30 font-mono">
                  {s}{snapshot?.exploration === s ? " ★" : ""}
                </Badge>
              ))}
              {snapshot && snapshot.active.length === 0 && <span className="text-xs text-muted-foreground">none</span>}
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Disabled (cooldown)</CardDescription>
            <CardTitle className="text-3xl">{snapshot?.disabled.length ?? "—"}</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="space-y-1">
              {(snapshot?.disabled ?? []).slice(0, 3).map(d => (
                <div key={d.symbol} className="text-xs flex items-center gap-2">
                  <Badge variant="outline" className="bg-red-500/10 text-red-400 border-red-500/30 font-mono">{d.symbol}</Badge>
                  <span className="font-mono text-muted-foreground">{fmtCountdown(d.until)}</span>
                </div>
              ))}
              {snapshot && snapshot.disabled.length === 0 && <span className="text-xs text-muted-foreground">none</span>}
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Last refresh</CardDescription>
            <CardTitle className="text-lg flex items-center gap-2">
              <Sparkles className="w-5 h-5 text-primary" />
              {snapshot ? `${Math.max(0, Math.floor((Date.now() - snapshot.generatedAt) / 1000))}s ago` : "—"}
            </CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-xs text-muted-foreground">
              Auto-recomputes every {cfg?.assetRotationIntervalSec ?? "—"}s. Refresh runs at the start of every multi-symbol sweep.
            </p>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Per-symbol score breakdown</CardTitle>
          <CardDescription>
            Score = winRate + tanh(meanPnl) − drawdown − lossStreak (+ sticky bonus if currently active).
            Min-max normalised to [0,1]. Top {cfg?.assetRotationCoreSlots ?? "—"} are core; one extra slot is exploration (★).
          </CardDescription>
        </CardHeader>
        <CardContent>
          {isLoading ? <Skeleton className="h-48" /> : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Symbol</TableHead>
                    <TableHead className="text-right">Trades</TableHead>
                    <TableHead className="text-right">W/L</TableHead>
                    <TableHead className="text-right">Win Rate</TableHead>
                    <TableHead className="text-right">Mean PnL %</TableHead>
                    <TableHead className="text-right">Sum PnL %</TableHead>
                    <TableHead className="text-right">Loss streak</TableHead>
                    <TableHead className="text-right">Drawdown</TableHead>
                    <TableHead className="text-right">Score</TableHead>
                    <TableHead className="text-right">Status</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {(snapshot?.stats ?? []).length === 0 && (
                    <TableRow><TableCell colSpan={10} className="text-center text-muted-foreground py-6">
                      No selected symbols yet — pick assets on Dashboard / Simulator first.
                    </TableCell></TableRow>
                  )}
                  {(snapshot?.stats ?? []).slice().sort((a, b) => b.score - a.score).map(s => {
                    const dis = snapshot?.disabled.find(d => d.symbol === s.symbol);
                    const status = dis
                      ? { txt: `Disabled · ${fmtCountdown(dis.until)}`, cls: "bg-red-500/10 text-red-400 border-red-500/30" }
                      : s.exploration
                        ? { txt: "Exploration ★", cls: "bg-amber-500/10 text-amber-400 border-amber-500/30" }
                        : s.active
                          ? { txt: "Active", cls: "bg-emerald-500/10 text-emerald-400 border-emerald-500/30" }
                          : { txt: "Benched", cls: "bg-slate-500/10 text-slate-400 border-slate-500/30" };
                    return (
                      <TableRow key={s.symbol}>
                        <TableCell className="font-mono font-semibold">{s.symbol}</TableCell>
                        <TableCell className="text-right font-mono text-xs">{s.trades}</TableCell>
                        <TableCell className="text-right font-mono text-xs">{s.wins}/{Math.max(0, s.trades - s.wins)}</TableCell>
                        <TableCell className="text-right font-mono text-xs">{s.trades > 0 ? fmtPct(s.winRate, 0) : "—"}</TableCell>
                        <TableCell className={`text-right font-mono text-xs ${s.meanPnl >= 0 ? "text-emerald-400" : "text-red-400"}`}>{s.trades > 0 ? fmtAbsPct(s.meanPnl * 100, 2) : "—"}</TableCell>
                        <TableCell className={`text-right font-mono text-xs ${s.sumPnl >= 0 ? "text-emerald-400" : "text-red-400"}`}>{s.trades > 0 ? fmtAbsPct(s.sumPnl * 100, 2) : "—"}</TableCell>
                        <TableCell className={`text-right font-mono text-xs ${s.lossStreak > 0 ? "text-red-400" : ""}`}>{s.lossStreak}</TableCell>
                        <TableCell className={`text-right font-mono text-xs ${s.drawdownPct > 0 ? "text-red-400" : ""}`}>{fmtAbsPct(s.drawdownPct, 1)}</TableCell>
                        <TableCell className="text-right font-mono text-xs font-semibold">{s.score.toFixed(3)}</TableCell>
                        <TableCell className="text-right"><Badge variant="outline" className={status.cls}>{status.txt}</Badge></TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Rotation settings</CardTitle>
          <CardDescription>These apply to both paper and live modes. Defaults are conservative.</CardDescription>
        </CardHeader>
        <CardContent>
          {!cfg ? <Skeleton className="h-32" /> : (
            <div className="space-y-6">
              <div className="flex items-center justify-between">
                <div>
                  <Label>Enable dynamic asset rotation</Label>
                  <p className="text-xs text-muted-foreground mt-1">When OFF, all selected symbols are eligible. When ON, only active symbols can open new BUYs.</p>
                </div>
                <Switch
                  checked={!!merged?.assetRotationEnabled}
                  onCheckedChange={(v) => setEdits(e => ({ ...e, assetRotationEnabled: v }))}
                  data-testid="toggle-rotation-enabled"
                />
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                <NumberField label="Core slots" hint="Top N symbols always allowed to BUY"
                  value={merged?.assetRotationCoreSlots} onChange={(n) => setEdits(e => ({ ...e, assetRotationCoreSlots: n }))} min={1} max={6} />
                <NumberField label="Max active" hint="Hard cap on active symbols (incl. exploration)"
                  value={merged?.assetRotationMaxActive} onChange={(n) => setEdits(e => ({ ...e, assetRotationMaxActive: n }))} min={1} max={6} />
                <NumberField label="Refresh interval (s)" hint="How often the snapshot recomputes"
                  value={merged?.assetRotationIntervalSec} onChange={(n) => setEdits(e => ({ ...e, assetRotationIntervalSec: n }))} min={10} max={3600} />
                <NumberField label="Lookback trades" hint="How many recent SELLs per symbol to score on"
                  value={merged?.assetRotationLookbackTrades} onChange={(n) => setEdits(e => ({ ...e, assetRotationLookbackTrades: n }))} min={3} max={200} />
                <NumberField label="Loss-streak disable" hint="Auto-disable after N consecutive losses"
                  value={merged?.assetRotationLossStreak} onChange={(n) => setEdits(e => ({ ...e, assetRotationLossStreak: n }))} min={1} max={20} />
                <NumberField label="Drawdown disable %" hint="Auto-disable when peak-to-trough loss reaches this"
                  value={merged?.assetRotationDrawdownPct} onChange={(n) => setEdits(e => ({ ...e, assetRotationDrawdownPct: n }))} min={1} max={100} step={0.5} />
                <NumberField label="Cooldown (s)" hint="How long a disabled symbol stays out"
                  value={merged?.assetRotationDisableCooldownSec} onChange={(n) => setEdits(e => ({ ...e, assetRotationDisableCooldownSec: n }))} min={60} max={86400} />
                <NumberField label="Sticky bonus" hint="Score bump for currently-active symbols (reduces churn)"
                  value={merged?.assetRotationStickyBonus} onChange={(n) => setEdits(e => ({ ...e, assetRotationStickyBonus: n }))} min={0} max={1} step={0.01} />
              </div>

              <div className="flex items-center gap-2">
                <Button onClick={() => saveMut.mutate(edits)} disabled={!dirty || saveMut.isPending} data-testid="button-save-rotation">
                  {saveMut.isPending ? "Saving…" : "Save settings"}
                </Button>
                <Button variant="ghost" onClick={() => setEdits({})} disabled={!dirty}>Reset changes</Button>
              </div>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function NumberField({
  label, hint, value, onChange, min, max, step,
}: { label: string; hint: string; value: number | undefined; onChange: (n: number) => void; min?: number; max?: number; step?: number }) {
  return (
    <div className="space-y-1">
      <Label>{label}</Label>
      <Input
        type="number"
        value={value ?? ""}
        min={min}
        max={max}
        step={step ?? 1}
        onChange={(e) => {
          const n = Number(e.target.value);
          if (Number.isFinite(n)) onChange(n);
        }}
      />
      <p className="text-xs text-muted-foreground">{hint}</p>
    </div>
  );
}
