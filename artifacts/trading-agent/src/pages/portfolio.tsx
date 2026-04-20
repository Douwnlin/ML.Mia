import { useGetPortfolioOverview, useGetTradeHistory } from "@workspace/api-client-react";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip as RechartsTooltip, ResponsiveContainer } from "recharts";
import { format } from "date-fns";
import { useCurrency } from "@/contexts/currency-context";


function formatPercent(value: number) {
  return new Intl.NumberFormat("en-US", { style: "percent", minimumFractionDigits: 2 }).format(value / 100);
}

type EquityPoint = { date: string; portfolioValue: number; benchmarkValue: number; dailyReturn: number };

export default function Portfolio() {
  const { format: formatCurrency } = useCurrency();
  const [equityMode, setEquityModeState] = useState<"live" | "paper">(() => {
    if (typeof window === "undefined") return "live";
    const stored = window.localStorage.getItem("mia-equity-mode");
    return stored === "paper" || stored === "live" ? stored : "live";
  });
  const setEquityMode = (mode: "live" | "paper") => {
    setEquityModeState(mode);
    try { window.localStorage.setItem("mia-equity-mode", mode); } catch {}
  };
  const { data: overview, isLoading: overviewLoading } = useGetPortfolioOverview();
  const { data: performance, isLoading: performanceLoading } = useQuery<EquityPoint[]>({
    queryKey: ["portfolio-performance", equityMode],
    queryFn: async () => {
      const base = import.meta.env.BASE_URL;
      const res = await fetch(`${base}api/portfolio/performance?mode=${equityMode}`);
      if (!res.ok) throw new Error("Failed to load equity curve");
      return res.json();
    },
    refetchInterval: 60_000,
  });
  const { data: trades, isLoading: tradesLoading } = useGetTradeHistory({ limit: 100, mode: "all" });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Portfolio</h1>
        <p className="text-muted-foreground mt-1">Performance tracking and current holdings</p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <Card className="lg:col-span-2">
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle>
              Equity Curve
              <span className="ml-2 text-xs font-normal text-muted-foreground uppercase tracking-wide">
                {equityMode === "live" ? "Live" : "Simulator"}
              </span>
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="h-[350px] w-full">
              {performanceLoading ? <Skeleton className="h-full w-full" /> : (
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={performance}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#333" vertical={false} />
                    <XAxis
                      dataKey="date"
                      stroke="#888"
                      tickFormatter={(val) => format(new Date(val), "HH:mm")}
                      minTickGap={40}
                    />
                    <YAxis stroke="#888" domain={['auto', 'auto']} tickFormatter={(val) => formatCurrency(val, { compact: true, decimals: 0 })} />
                    <RechartsTooltip 
                      contentStyle={{ backgroundColor: '#111', border: '1px solid #333', borderRadius: '6px' }}
                      formatter={(value: number) => formatCurrency(value)}
                    />
                    <Area type="monotone" dataKey="portfolioValue" name="Portfolio" stroke="#3b82f6" fill="#3b82f620" strokeWidth={2} />
                  </AreaChart>
                </ResponsiveContainer>
              )}
            </div>
          </CardContent>
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm font-medium text-muted-foreground">Total Unrealized PnL</CardTitle>
            </CardHeader>
            <CardContent>
              {overviewLoading ? <Skeleton className="h-8 w-32" /> : (
                <div className="flex items-end gap-2">
                  <div className={`text-3xl font-bold ${(overview?.totalPnl || 0) >= 0 ? 'text-emerald-500' : 'text-red-500'}`}>
                    {(overview?.totalPnl || 0) >= 0 ? '+' : ''}{formatCurrency(overview?.totalPnl || 0)}
                  </div>
                  <div className={`text-base mb-1 ${(overview?.totalPnlPercent || 0) >= 0 ? 'text-emerald-500' : 'text-red-500'}`}>
                    ({(overview?.totalPnlPercent || 0) >= 0 ? '+' : ''}{formatPercent(overview?.totalPnlPercent || 0)})
                  </div>
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm font-medium text-muted-foreground">Risk Metrics</CardTitle>
            </CardHeader>
            <CardContent>
              {overviewLoading ? <Skeleton className="h-24 w-full" /> : (
                <div className="space-y-4">
                  <div>
                    <div className="flex justify-between text-sm mb-1">
                      <span className="text-muted-foreground">Max Drawdown</span>
                      <span className="font-mono text-red-500">{formatPercent(overview?.maxDrawdown || 0)}</span>
                    </div>
                    <div className="w-full bg-secondary h-1.5 rounded-full overflow-hidden">
                      <div className="bg-red-500 h-full" style={{ width: `${Math.min(Math.abs(overview?.maxDrawdown || 0) * 100, 100)}%` }} />
                    </div>
                  </div>
                  <div className="flex justify-between text-sm border-t border-border pt-3">
                    <span className="text-muted-foreground">Sharpe Ratio</span>
                    <span className="font-mono font-bold text-primary">{overview?.sharpeRatio?.toFixed(2)}</span>
                  </div>
                  <div className="flex justify-between text-sm">
                    <span className="text-muted-foreground">Open Positions</span>
                    <span className="font-mono">{overview?.openPositions}</span>
                  </div>
                </div>
              )}
            </CardContent>
          </Card>

          <div className="grid grid-cols-2 gap-3">
            <Button
              type="button"
              size="lg"
              variant={equityMode === "live" ? "default" : "outline"}
              onClick={() => setEquityMode("live")}
              className={`h-14 text-base font-semibold ${equityMode === "live" ? "bg-sky-500 hover:bg-sky-500/90 text-white" : "border-sky-500/40 text-sky-400 hover:bg-sky-500/10"}`}
              data-testid="button-equity-mode-live"
            >
              LIVE
            </Button>
            <Button
              type="button"
              size="lg"
              variant={equityMode === "paper" ? "default" : "outline"}
              onClick={() => setEquityMode("paper")}
              className={`h-14 text-base font-semibold ${equityMode === "paper" ? "bg-emerald-500 hover:bg-emerald-500/90 text-white" : "border-emerald-500/40 text-emerald-400 hover:bg-emerald-500/10"}`}
              data-testid="button-equity-mode-sim"
            >
              SIM
            </Button>
          </div>
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Trade Log</CardTitle>
        </CardHeader>
        <CardContent>
          {tradesLoading ? (
            <div className="space-y-4">
              {Array(5).fill(0).map((_, i) => <Skeleton key={i} className="h-12 w-full" />)}
            </div>
          ) : trades && trades.length > 0 ? (
            <div className="rounded-md border border-border">
              <Table>
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead>Time</TableHead>
                    <TableHead>Mode</TableHead>
                    <TableHead>Symbol</TableHead>
                    <TableHead>Action</TableHead>
                    <TableHead className="text-right">Price</TableHead>
                    <TableHead className="text-right">Quantity</TableHead>
                    <TableHead className="text-right">PnL</TableHead>
                    <TableHead>Confidence</TableHead>
                    <TableHead>Strategy / Reason</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {trades.map((trade) => (
                    <TableRow key={trade.id}>
                      <TableCell className="text-muted-foreground font-mono text-xs">
                        {format(new Date(trade.timestamp), "MMM d, HH:mm:ss")}
                      </TableCell>
                      <TableCell>
                        <Badge variant="outline" className={
                          trade.mode === 'live'
                            ? 'border-sky-400/50 text-sky-400 font-mono text-[10px]'
                            : 'border-emerald-500/50 text-emerald-500 font-mono text-[10px]'
                        }>
                          {trade.mode === 'live' ? 'LIVE' : 'SIM'}
                        </Badge>
                      </TableCell>
                      <TableCell className="font-bold">{trade.symbol}</TableCell>
                      <TableCell>
                        <Badge variant="outline" className={
                          trade.action === 'BUY' ? 'border-emerald-500/50 text-emerald-500' :
                          trade.action === 'SELL' ? 'border-red-500/50 text-red-500' :
                          'border-amber-500/50 text-amber-500'
                        }>
                          {trade.action}
                        </Badge>
                      </TableCell>
                      <TableCell className="text-right font-mono">{formatCurrency(trade.price)}</TableCell>
                      <TableCell className="text-right font-mono">{trade.quantity}</TableCell>
                      <TableCell className={`text-right font-mono ${!trade.pnl ? '' : trade.pnl >= 0 ? 'text-emerald-500' : 'text-red-500'}`}>
                        {trade.pnl != null ? `${trade.pnl >= 0 ? '+' : ''}${formatCurrency(trade.pnl)}` : '-'}
                      </TableCell>
                      <TableCell>
                        <div className="flex items-center gap-2">
                          <div className="w-16 h-1.5 bg-secondary rounded-full overflow-hidden">
                            <div
                              className={`h-full ${trade.confidence > 0.7 ? 'bg-emerald-500' : trade.confidence > 0.4 ? 'bg-amber-500' : 'bg-red-500'}`}
                              style={{ width: `${trade.confidence * 100}%` }}
                            />
                          </div>
                          <span className="text-xs text-muted-foreground">{Math.round(trade.confidence * 100)}%</span>
                        </div>
                      </TableCell>
                      <TableCell className="max-w-[250px] truncate text-xs text-muted-foreground" title={trade.reasoning}>
                        <span className="font-semibold text-foreground mr-2 capitalize">{trade.strategy.replace('_', ' ')}:</span>
                        {trade.reasoning}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          ) : (
            <div className="text-center py-10 text-muted-foreground">
              No trades executed yet.
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
