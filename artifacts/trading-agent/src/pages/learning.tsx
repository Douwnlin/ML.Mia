import { useState, useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";
import { Brain, TrendingUp, TrendingDown, Sparkles, RefreshCw, Trash2, Database, Activity, Undo2, Target } from "lucide-react";
import { useToast } from "@/hooks/use-toast";

const API_BASE = `${import.meta.env.BASE_URL}api`;

type Mode = "all" | "paper" | "live";

interface MemoryEntry {
  strategy: string;
  symbol: string;
  regime: string;
  mode: string;
  wins: number;
  losses: number;
  sampleCount: number;
  totalPnl: number;
  totalPnlPct: number;
  winRate: number;
  avgPnlPct: number;
  expectancy: number;
}

interface LearningStats {
  mode: string;
  totalWins: number;
  totalLosses: number;
  totalSamples: number;
  totalPnl: number;
  winRate: number;
  memoryEntries: number;
  byStrategy: Array<{ strategy: string; wins: number; losses: number; samples: number; pnl: number; winRate: number }>;
  byRegime: Array<{ regime: string; wins: number; losses: number; samples: number; pnl: number; winRate: number }>;
  bySymbol: Array<{ symbol: string; wins: number; losses: number; samples: number; pnl: number; winRate: number; avgPnl: number; bestStrategy: string; bestStrategyWinRate: number }>;
}

interface Lesson {
  id: number;
  symbol: string;
  strategy: string;
  regime: string;
  mode: string;
  outcome: string;
  entryPrice: number;
  exitPrice: number;
  pnl: number;
  pnlPct: number;
  holdSeconds: number;
  lesson: string;
  createdAt: string;
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, init);
  if (!res.ok) throw new Error(await res.text());
  return res.json() as Promise<T>;
}

const REGIME_COLORS: Record<string, string> = {
  bullish_trend: "bg-emerald-500/10 text-emerald-400 border-emerald-500/30",
  bearish_trend: "bg-red-500/10 text-red-400 border-red-500/30",
  range_bound: "bg-blue-500/10 text-blue-400 border-blue-500/30",
  volatile: "bg-amber-500/10 text-amber-400 border-amber-500/30",
  unknown: "bg-slate-500/10 text-slate-400 border-slate-500/30",
};

function winRateColor(rate: number): string {
  if (rate >= 0.65) return "text-emerald-400";
  if (rate >= 0.5) return "text-emerald-300";
  if (rate >= 0.35) return "text-amber-400";
  return "text-red-400";
}

export default function Learning() {
  const [mode, setMode] = useState<Mode>(() => {
    if (typeof window === "undefined") return "all";
    const saved = window.localStorage.getItem("mia-learning-mode");
    return saved === "paper" || saved === "live" || saved === "all" ? saved : "all";
  });
  useEffect(() => {
    try { window.localStorage.setItem("mia-learning-mode", mode); } catch { /* ignore */ }
  }, [mode]);
  const queryClient = useQueryClient();
  const { toast } = useToast();

  const { data: stats, isLoading: statsLoading } = useQuery<LearningStats>({
    queryKey: ["learning-stats", mode],
    queryFn: () => fetchJson<LearningStats>(`/learning/stats?mode=${mode}`),
    refetchInterval: 5000,
  });

  const { data: memory, isLoading: memLoading } = useQuery<{ entries: MemoryEntry[] }>({
    queryKey: ["learning-memory", mode],
    queryFn: () => fetchJson<{ entries: MemoryEntry[] }>(`/learning/memory?mode=${mode}`),
    refetchInterval: 5000,
  });

  const { data: lessonsData } = useQuery<{ lessons: Lesson[] }>({
    queryKey: ["learning-lessons", mode],
    queryFn: () => fetchJson<{ lessons: Lesson[] }>(`/learning/lessons?mode=${mode}&limit=100`),
    refetchInterval: 5000,
  });

  const backfillMut = useMutation({
    mutationFn: () => fetchJson<{ importedFromTrades: number }>(`/learning/backfill`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode }),
    }),
    onSuccess: (d) => {
      toast({ title: "Backfill complete", description: `Imported ${d.importedFromTrades} historical trades into ${mode} memory` });
      queryClient.invalidateQueries({ queryKey: ["learning-stats", mode] });
      queryClient.invalidateQueries({ queryKey: ["learning-memory", mode] });
    },
  });

  const resetMut = useMutation({
    mutationFn: () => fetchJson(`/learning/reset`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode }),
    }),
    onSuccess: () => {
      toast({ title: "Memory reset", description: `${mode} learning memory wiped — agent starts learning fresh` });
      queryClient.invalidateQueries({ queryKey: ["learning-stats", mode] });
      queryClient.invalidateQueries({ queryKey: ["learning-memory", mode] });
      queryClient.invalidateQueries({ queryKey: ["learning-lessons", mode] });
    },
  });

  const { data: changesData, refetch: refetchChanges } = useQuery<{ changes: Array<{
    id: number; scope: string; paramKey: string; oldValue: unknown; newValue: unknown;
    reason: string; source: string; status: string; createdAt: string; revertedAt: string | null;
  }> }>({
    queryKey: ["learning-changes"],
    queryFn: () => fetch(`${API_BASE}/learning/changes?limit=30`).then(r => r.json()),
    refetchInterval: 15000,
  });
  const revertMut = useMutation({
    mutationFn: (id: number) => fetch(`${API_BASE}/learning/changes/${id}/revert`, { method: "POST" }).then(r => r.json()),
    onSuccess: () => { toast({ title: "Change reverted" }); refetchChanges(); },
  });

  const { data: exitStats, refetch: refetchExitStats } = useQuery<{
    buckets: Array<{
      key: string; grade: string; regime: string; count: number;
      tp: number; sl: number; source: "learned" | "fallback";
      candidateTp: number | null; candidateSl: number | null;
      candidateExpectancy: number | null;
      holdoutExpectancy: number | null; holdoutBaseline: number | null;
      previousTp: number | null; previousSl: number | null;
      deltaTpPct: number | null; deltaSlPct: number | null;
      reverted: boolean; confidence: number;
      winRate: number; expectancy: number;
      avgMfe: number; avgMae: number;
    }>;
    minSamplesForLearned: number;
  }>({
    queryKey: ["learning-exit-stats"],
    queryFn: () => fetchJson(`/learning/exit-stats`),
    refetchInterval: 15000,
  });
  const refreshExitMut = useMutation({
    mutationFn: () => fetch(`${API_BASE}/learning/refresh`, { method: "POST" }).then(r => r.json()),
    onSuccess: () => { toast({ title: "Calibration recomputed" }); refetchExitStats(); },
  });

  const winRatePct = stats ? (stats.winRate * 100).toFixed(1) : "—";
  const targetGap = stats ? (100 - stats.winRate * 100).toFixed(1) : "—";

  return (
    <div className="p-6 space-y-6 max-w-[1600px] mx-auto" data-testid="page-learning">
      <div className="flex items-start justify-between flex-wrap gap-4">
        <div>
          <h1 className="text-3xl font-bold flex items-center gap-3">
            <Brain className="w-8 h-8 text-primary" />
            Self-Learning Engine
          </h1>
          <p className="text-muted-foreground mt-1">
            MIA learns from every closed trade. Each strategy/symbol/regime combination builds memory — winning patterns get reinforced, losing patterns get suppressed.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Tabs value={mode} onValueChange={(v) => setMode(v as Mode)}>
            <TabsList>
              <TabsTrigger value="all">All</TabsTrigger>
              <TabsTrigger value="paper">Paper</TabsTrigger>
              <TabsTrigger value="live">Live</TabsTrigger>
            </TabsList>
          </Tabs>
          <Button size="sm" variant="outline" onClick={() => backfillMut.mutate()} disabled={backfillMut.isPending}>
            <Database className="w-4 h-4 mr-2" />
            Backfill from history
          </Button>
          <Button size="sm" variant="outline" onClick={() => {
            if (confirm(`Wipe all ${mode} learning memory? The agent will start learning from scratch.`)) resetMut.mutate();
          }}>
            <Trash2 className="w-4 h-4 mr-2" />
            Reset memory
          </Button>
        </div>
      </div>

      <Card data-testid="card-learning-activity">
        <CardHeader className="pb-3">
          <div className="flex items-center justify-between">
            <div>
              <CardTitle className="flex items-center gap-2"><Activity className="w-5 h-5 text-primary" /> Learning Activity</CardTitle>
              <CardDescription>What MIA changed automatically, why, and when. Revert any change to roll back to the previous value.</CardDescription>
            </div>
            <Button size="sm" variant="outline" onClick={() => refetchChanges()}>
              <RefreshCw className="w-4 h-4 mr-2" /> Refresh
            </Button>
          </div>
        </CardHeader>
        <CardContent>
          {!changesData ? (
            <Skeleton className="h-32 w-full" />
          ) : changesData.changes.length === 0 ? (
            <div className="text-sm text-muted-foreground py-6 text-center">No automatic changes yet — they'll appear here as MIA re-tunes parameters from new trade outcomes.</div>
          ) : (
            <div className="overflow-auto max-h-[420px] rounded-md border border-border/50">
              <Table>
                <TableHeader className="sticky top-0 bg-card z-10">
                  <TableRow>
                    <TableHead>When</TableHead>
                    <TableHead>Scope</TableHead>
                    <TableHead>Parameter</TableHead>
                    <TableHead>Change</TableHead>
                    <TableHead>Reason</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead className="text-right">Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {changesData.changes.map((c) => {
                    const fmt = (v: unknown) => v === null || v === undefined ? "—" : (typeof v === "object" ? JSON.stringify(v) : String(v));
                    return (
                      <TableRow key={c.id} data-testid={`row-change-${c.id}`}>
                        <TableCell className="text-xs whitespace-nowrap">{new Date(c.createdAt).toLocaleString()}</TableCell>
                        <TableCell><Badge variant="outline">{c.scope}</Badge></TableCell>
                        <TableCell className="font-mono text-xs">{c.paramKey}</TableCell>
                        <TableCell className="text-xs">
                          <span className="text-muted-foreground">{fmt(c.oldValue)}</span>
                          <span className="mx-2">→</span>
                          <span className="font-medium">{fmt(c.newValue)}</span>
                        </TableCell>
                        <TableCell className="text-xs max-w-[280px]">{c.reason}</TableCell>
                        <TableCell>
                          {c.status === "reverted"
                            ? <Badge variant="secondary">Reverted</Badge>
                            : <Badge variant="default" className="bg-emerald-500/15 text-emerald-400 border-emerald-500/30">Applied</Badge>}
                        </TableCell>
                        <TableCell className="text-right">
                          {c.status === "applied" && c.source === "auto" && (
                            <Button size="sm" variant="ghost" disabled={revertMut.isPending}
                              onClick={() => { if (confirm("Revert this change?")) revertMut.mutate(c.id); }}
                              data-testid={`button-revert-${c.id}`}>
                              <Undo2 className="w-3.5 h-3.5 mr-1" /> Revert
                            </Button>
                          )}
                        </TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>

      <Card data-testid="card-tpsl-calibration">
        <CardHeader className="pb-3">
          <div className="flex items-center justify-between">
            <div>
              <CardTitle className="flex items-center gap-2"><Target className="w-5 h-5 text-primary" /> TP/SL Calibration</CardTitle>
              <CardDescription>
                MIA grid-searches the optimal TP×SL per (grade, regime) on every {25} closed trades, validates on the newest 30% as a holdout, smooths with EMA(α=0.3), and caps each step at ±10%. Reverts if the candidate worsens holdout expectancy.
              </CardDescription>
            </div>
            <Button size="sm" variant="outline" onClick={() => refreshExitMut.mutate()} disabled={refreshExitMut.isPending}>
              <RefreshCw className="w-4 h-4 mr-2" /> Recompute
            </Button>
          </div>
        </CardHeader>
        <CardContent>
          {!exitStats ? (
            <Skeleton className="h-32 w-full" />
          ) : exitStats.buckets.length === 0 ? (
            <p className="text-sm text-muted-foreground">No closed trades yet. TP/SL will start learning once trades close.</p>
          ) : (
            <div className="rounded-md border overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Grade × Regime</TableHead>
                    <TableHead className="text-right">Samples</TableHead>
                    <TableHead className="text-right">Applied TP / SL</TableHead>
                    <TableHead className="text-right">Candidate (raw)</TableHead>
                    <TableHead className="text-right">Δ vs Previous</TableHead>
                    <TableHead className="text-right">Holdout Exp. vs Baseline</TableHead>
                    <TableHead className="text-right">Confidence</TableHead>
                    <TableHead>Status</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {exitStats.buckets.map((b) => {
                    const pct = (v: number | null) => v === null ? "—" : `${(v * 100).toFixed(1)}%`;
                    const exp = (v: number | null) => v === null ? "—" : `${v >= 0 ? "+" : ""}${v.toFixed(3)}%`;
                    return (
                      <TableRow key={b.key} data-testid={`row-tpsl-${b.key}`}>
                        <TableCell>
                          <div className="flex items-center gap-2">
                            <Badge variant="outline">{b.grade}</Badge>
                            <Badge variant="outline" className={REGIME_COLORS[b.regime] ?? REGIME_COLORS.unknown}>{b.regime}</Badge>
                          </div>
                        </TableCell>
                        <TableCell className="text-right tabular-nums">{b.count}</TableCell>
                        <TableCell className="text-right tabular-nums">
                          <span className="text-emerald-400">{b.tp.toFixed(2)}%</span>
                          {" / "}
                          <span className="text-red-400">{b.sl.toFixed(2)}%</span>
                        </TableCell>
                        <TableCell className="text-right tabular-nums text-muted-foreground">
                          {b.candidateTp === null ? "—" : `${b.candidateTp.toFixed(2)}% / ${b.candidateSl?.toFixed(2)}%`}
                        </TableCell>
                        <TableCell className="text-right tabular-nums text-xs">
                          {b.deltaTpPct === null ? "—" : (
                            <span className={b.deltaTpPct >= 0 ? "text-emerald-400" : "text-red-400"}>
                              TP {b.deltaTpPct >= 0 ? "+" : ""}{(b.deltaTpPct * 100).toFixed(1)}%
                            </span>
                          )}
                          {" "}
                          {b.deltaSlPct === null ? "" : (
                            <span className={b.deltaSlPct <= 0 ? "text-emerald-400" : "text-red-400"}>
                              SL {b.deltaSlPct >= 0 ? "+" : ""}{(b.deltaSlPct * 100).toFixed(1)}%
                            </span>
                          )}
                        </TableCell>
                        <TableCell className="text-right tabular-nums text-xs">
                          <span className={(b.holdoutExpectancy ?? 0) >= (b.holdoutBaseline ?? 0) ? "text-emerald-400" : "text-red-400"}>
                            {exp(b.holdoutExpectancy)}
                          </span>
                          <span className="text-muted-foreground"> vs {exp(b.holdoutBaseline)}</span>
                        </TableCell>
                        <TableCell className="text-right tabular-nums">{pct(b.confidence)}</TableCell>
                        <TableCell>
                          {b.source === "fallback" ? (
                            <Badge variant="outline" className="text-amber-400 border-amber-500/30">fallback</Badge>
                          ) : b.reverted ? (
                            <Badge variant="outline" className="text-amber-400 border-amber-500/30">reverted</Badge>
                          ) : (
                            <Badge variant="outline" className="text-emerald-400 border-emerald-500/30">learned</Badge>
                          )}
                        </TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Overall Win Rate ({mode})</CardDescription>
            <CardTitle className={`text-3xl ${stats ? winRateColor(stats.winRate) : ""}`}>{winRatePct}{stats ? "%" : ""}</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-xs text-muted-foreground">
              {stats ? `${stats.totalWins}W / ${stats.totalLosses}L over ${stats.totalSamples} closed trades` : "—"}
            </p>
            <p className="text-xs text-muted-foreground mt-1">
              Gap to 100%: <span className="font-semibold text-foreground">{targetGap}{stats ? "%" : ""}</span>
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Memory Entries</CardDescription>
            <CardTitle className="text-3xl">{stats?.memoryEntries ?? "—"}</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-xs text-muted-foreground">
              Distinct (strategy × symbol × regime) patterns the agent has learned
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Cumulative Realized PnL</CardDescription>
            <CardTitle className={`text-3xl ${stats && stats.totalPnl >= 0 ? "text-emerald-400" : "text-red-400"}`}>
              {stats ? `$${stats.totalPnl.toFixed(2)}` : "—"}
            </CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-xs text-muted-foreground">From all trades the engine has remembered</p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Status</CardDescription>
            <CardTitle className="text-lg flex items-center gap-2">
              <Sparkles className="w-5 h-5 text-primary" />
              {stats && stats.totalSamples >= 5 ? "Adaptive" : "Bootstrapping"}
            </CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-xs text-muted-foreground">
              {stats && stats.totalSamples >= 5
                ? "Agent is using memory to bias signals. Losing patterns suppressed; winning patterns boosted."
                : `Need ${5 - (stats?.totalSamples ?? 0)} more closed trades before memory takes over`}
            </p>
          </CardContent>
        </Card>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <CardTitle>By Strategy</CardTitle>
            <CardDescription>Which strategies are winning?</CardDescription>
          </CardHeader>
          <CardContent>
            {statsLoading ? <Skeleton className="h-32" /> : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Strategy</TableHead>
                    <TableHead className="text-right">W/L</TableHead>
                    <TableHead className="text-right">Win Rate</TableHead>
                    <TableHead className="text-right">PnL</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {(stats?.byStrategy ?? []).length === 0 && (
                    <TableRow><TableCell colSpan={4} className="text-center text-muted-foreground">No data yet</TableCell></TableRow>
                  )}
                  {(stats?.byStrategy ?? []).map(s => (
                    <TableRow key={s.strategy}>
                      <TableCell className="font-mono text-xs">{s.strategy}</TableCell>
                      <TableCell className="text-right font-mono text-xs">{s.wins}/{s.losses}</TableCell>
                      <TableCell className={`text-right font-mono text-xs ${winRateColor(s.winRate)}`}>{(s.winRate * 100).toFixed(1)}%</TableCell>
                      <TableCell className={`text-right font-mono text-xs ${s.pnl >= 0 ? "text-emerald-400" : "text-red-400"}`}>${s.pnl.toFixed(2)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>By Market Regime</CardTitle>
            <CardDescription>Where the agent thrives or struggles</CardDescription>
          </CardHeader>
          <CardContent>
            {statsLoading ? <Skeleton className="h-32" /> : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Regime</TableHead>
                    <TableHead className="text-right">W/L</TableHead>
                    <TableHead className="text-right">Win Rate</TableHead>
                    <TableHead className="text-right">PnL</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {(stats?.byRegime ?? []).length === 0 && (
                    <TableRow><TableCell colSpan={4} className="text-center text-muted-foreground">No data yet</TableCell></TableRow>
                  )}
                  {(stats?.byRegime ?? []).map(r => (
                    <TableRow key={r.regime}>
                      <TableCell><Badge variant="outline" className={REGIME_COLORS[r.regime] ?? ""}>{r.regime}</Badge></TableCell>
                      <TableCell className="text-right font-mono text-xs">{r.wins}/{r.losses}</TableCell>
                      <TableCell className={`text-right font-mono text-xs ${winRateColor(r.winRate)}`}>{(r.winRate * 100).toFixed(1)}%</TableCell>
                      <TableCell className={`text-right font-mono text-xs ${r.pnl >= 0 ? "text-emerald-400" : "text-red-400"}`}>${r.pnl.toFixed(2)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Asset Performance Comparison</CardTitle>
          <CardDescription>Which symbols MIA trades best — ranked by total realized PnL. Includes best-performing strategy per asset.</CardDescription>
        </CardHeader>
        <CardContent>
          {statsLoading ? <Skeleton className="h-32" /> : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Rank</TableHead>
                    <TableHead>Symbol</TableHead>
                    <TableHead className="text-right">Trades</TableHead>
                    <TableHead className="text-right">W / L</TableHead>
                    <TableHead className="text-right">Win Rate</TableHead>
                    <TableHead className="text-right">Avg PnL</TableHead>
                    <TableHead className="text-right">Total PnL</TableHead>
                    <TableHead>Best Strategy</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {(stats?.bySymbol ?? []).length === 0 && (
                    <TableRow><TableCell colSpan={8} className="text-center text-muted-foreground py-6">No data yet — trade at least one symbol to compare.</TableCell></TableRow>
                  )}
                  {(stats?.bySymbol ?? []).map((s, i) => (
                    <TableRow key={s.symbol}>
                      <TableCell className="font-mono text-xs text-muted-foreground">#{i + 1}</TableCell>
                      <TableCell className="font-mono font-semibold">{s.symbol}</TableCell>
                      <TableCell className="text-right font-mono text-xs">{s.samples}</TableCell>
                      <TableCell className="text-right font-mono text-xs">{s.wins}/{s.losses}</TableCell>
                      <TableCell className={`text-right font-mono text-xs font-semibold ${winRateColor(s.winRate)}`}>{(s.winRate * 100).toFixed(1)}%</TableCell>
                      <TableCell className={`text-right font-mono text-xs ${s.avgPnl >= 0 ? "text-emerald-400" : "text-red-400"}`}>${s.avgPnl.toFixed(2)}</TableCell>
                      <TableCell className={`text-right font-mono text-xs font-semibold ${s.pnl >= 0 ? "text-emerald-400" : "text-red-400"}`}>${s.pnl.toFixed(2)}</TableCell>
                      <TableCell>
                        {s.bestStrategy ? (
                          <div className="flex items-center gap-2">
                            <Badge variant="outline" className="font-mono text-xs">{s.bestStrategy}</Badge>
                            <span className={`font-mono text-xs ${winRateColor(s.bestStrategyWinRate)}`}>{(s.bestStrategyWinRate * 100).toFixed(0)}%</span>
                          </div>
                        ) : <span className="text-muted-foreground text-xs">—</span>}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Strategy Memory Matrix</CardTitle>
          <CardDescription>Each row is a (strategy × symbol × regime) the agent has experienced. Higher win rates = strategy gets boosted on next signal.</CardDescription>
        </CardHeader>
        <CardContent>
          {memLoading ? <Skeleton className="h-64" /> : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Symbol</TableHead>
                    <TableHead>Strategy</TableHead>
                    <TableHead>Regime</TableHead>
                    <TableHead className="text-right">Trades</TableHead>
                    <TableHead className="text-right">W/L</TableHead>
                    <TableHead className="text-right">Win Rate</TableHead>
                    <TableHead className="text-right">Avg PnL %</TableHead>
                    <TableHead className="text-right">Best</TableHead>
                    <TableHead className="text-right">Worst</TableHead>
                    <TableHead className="text-right">Total PnL</TableHead>
                    <TableHead className="text-right">Status</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {(memory?.entries ?? []).length === 0 && (
                    <TableRow><TableCell colSpan={11} className="text-center text-muted-foreground py-8">
                      No memory yet. Run the agent or backfill from trade history to start learning.
                    </TableCell></TableRow>
                  )}
                  {(memory?.entries ?? []).map((e, i) => {
                    const status = e.sampleCount < 5 ? { txt: "Exploring", cls: "bg-slate-500/10 text-slate-400 border-slate-500/30" }
                      : e.winRate >= 0.65 ? { txt: "Boosted", cls: "bg-emerald-500/10 text-emerald-400 border-emerald-500/30" }
                      : e.winRate < 0.30 ? { txt: "Suppressed", cls: "bg-red-500/10 text-red-400 border-red-500/30" }
                      : { txt: "Neutral", cls: "bg-blue-500/10 text-blue-400 border-blue-500/30" };
                    return (
                      <TableRow key={i}>
                        <TableCell className="font-mono font-semibold">{e.symbol}</TableCell>
                        <TableCell className="font-mono text-xs">{e.strategy}</TableCell>
                        <TableCell><Badge variant="outline" className={REGIME_COLORS[e.regime] ?? ""}>{e.regime}</Badge></TableCell>
                        <TableCell className="text-right font-mono text-xs">{e.sampleCount}</TableCell>
                        <TableCell className="text-right font-mono text-xs">{e.wins}/{e.losses}</TableCell>
                        <TableCell className={`text-right font-mono text-xs font-semibold ${winRateColor(e.winRate)}`}>{(e.winRate * 100).toFixed(0)}%</TableCell>
                        <TableCell className={`text-right font-mono text-xs ${e.avgPnlPct >= 0 ? "text-emerald-400" : "text-red-400"}`}>{e.avgPnlPct.toFixed(2)}%</TableCell>
                        <TableCell className="text-right font-mono text-xs text-emerald-400">+{Math.max(0, e.totalPnl > 0 ? e.totalPnl : 0).toFixed(2)}</TableCell>
                        <TableCell className="text-right font-mono text-xs text-red-400">{Math.min(0, e.totalPnl < 0 ? e.totalPnl : 0).toFixed(2)}</TableCell>
                        <TableCell className={`text-right font-mono text-xs ${e.totalPnl >= 0 ? "text-emerald-400" : "text-red-400"}`}>${e.totalPnl.toFixed(2)}</TableCell>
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
          <CardTitle className="flex items-center gap-2">
            <RefreshCw className="w-4 h-4" /> Recent Lessons
          </CardTitle>
          <CardDescription>Auto-generated reflection after every closed trade — the "diary" the agent uses to learn.</CardDescription>
        </CardHeader>
        <CardContent>
          <div className="space-y-2 max-h-[500px] overflow-y-auto">
            {(lessonsData?.lessons ?? []).length === 0 && (
              <p className="text-sm text-muted-foreground text-center py-8">No lessons yet. They appear after the agent closes its first trade.</p>
            )}
            {(lessonsData?.lessons ?? []).map(l => (
              <div key={l.id} className="border border-border rounded-md p-3 hover-elevate">
                <div className="flex items-start justify-between gap-3 flex-wrap">
                  <div className="flex items-center gap-2 flex-wrap">
                    {l.outcome === "WIN" ? <TrendingUp className="w-4 h-4 text-emerald-400" /> : l.outcome === "LOSS" ? <TrendingDown className="w-4 h-4 text-red-400" /> : <RefreshCw className="w-4 h-4 text-slate-400" />}
                    <span className="font-mono text-sm font-semibold">{l.symbol}</span>
                    <Badge variant="outline" className="text-xs">{l.strategy}</Badge>
                    <Badge variant="outline" className={`text-xs ${REGIME_COLORS[l.regime] ?? ""}`}>{l.regime}</Badge>
                    <Badge variant="outline" className={`text-xs ${l.outcome === "WIN" ? "bg-emerald-500/10 text-emerald-400 border-emerald-500/30" : l.outcome === "LOSS" ? "bg-red-500/10 text-red-400 border-red-500/30" : ""}`}>
                      {l.outcome}
                    </Badge>
                  </div>
                  <div className="text-xs text-muted-foreground font-mono">
                    <span className={l.pnl >= 0 ? "text-emerald-400" : "text-red-400"}>${l.pnl.toFixed(2)} ({l.pnlPct.toFixed(2)}%)</span>
                    <span className="mx-2">·</span>
                    <span>{new Date(l.createdAt).toLocaleString()}</span>
                  </div>
                </div>
                <p className="text-sm mt-2 text-foreground/90">{l.lesson}</p>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
