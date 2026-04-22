import { useQuery } from "@tanstack/react-query";
import {
  useGetSimulatorOverview,
  useGetSimulatorPositions,
  useGetAgentConfig,
  useHealthCheck,
  useWithdrawFunds,
  useSendFunds,
  useResetSimulator,
  getGetSimulatorOverviewQueryKey,
  getGetSimulatorPositionsQueryKey,
} from "@workspace/api-client-react";
import { useQueryClient } from "@tanstack/react-query";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Link } from "wouter";
import {
  Activity, Play, Square, TrendingDown, TrendingUp, ArrowDownToLine, Send, FlaskConical, Briefcase, Settings2, RotateCcw
} from "lucide-react";
import { useAgentRunner } from "@/contexts/agent-runner-context";
import { SymbolPicker } from "@/components/symbol-picker";
import { ConcurrentTradesPicker } from "@/components/concurrent-trades-picker";
import { TradingViewChart } from "@/components/tradingview-chart";
import { SellDialog, type SellTarget } from "@/components/sell-dialog";
import { HeldFor } from "@/components/held-for";
import { Skeleton } from "@/components/ui/skeleton";
import { Badge } from "@/components/ui/badge";
import { useToast } from "@/hooks/use-toast";
import { useCurrency } from "@/contexts/currency-context";
import { useState } from "react";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";


function formatPercent(value: number) {
  return new Intl.NumberFormat("en-US", { style: "percent", minimumFractionDigits: 2 }).format(value / 100);
}

function formatQty(qty: number) {
  if (!Number.isFinite(qty)) return "0";
  return parseFloat(qty.toFixed(8)).toString();
}

type ModalType = "withdraw" | "send" | null;

export default function Simulator() {
  const { format: formatCurrency, toUSD, currency } = useCurrency();
  const { toast } = useToast();
  const { data: portfolio, isLoading: portfolioLoading } = useGetSimulatorOverview({
    query: { queryKey: getGetSimulatorOverviewQueryKey(), refetchInterval: 2000 },
  });
  const { data: positions, isLoading: positionsLoading } = useGetSimulatorPositions({
    query: { queryKey: getGetSimulatorPositionsQueryKey(), refetchInterval: 2000 },
  });
  const { data: watchlist, isLoading: watchlistLoading } = useQuery({
    queryKey: ["/api/market/symbols", "paper"],
    queryFn: async () => {
      const res = await fetch(`${import.meta.env.BASE_URL}api/market/symbols?mode=paper`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return res.json() as Promise<Array<{ symbol: string; name: string; currentPrice: number; change: number; changePercent: number; volume: number; signal: string }>>;
    },
    refetchInterval: 2000,
  });
  const { data: config } = useGetAgentConfig();
  const { data: health } = useHealthCheck();
  const continuous = useAgentRunner("paper");
  const withdrawFunds = useWithdrawFunds();
  const sendFunds = useSendFunds();
  const resetSimulator = useResetSimulator();
  const queryClient = useQueryClient();
  const [resetOpen, setResetOpen] = useState(false);

  const handleReset = () => {
    if (continuous.isRunning) continuous.toggle();
    resetSimulator.mutate(undefined, {
      onSuccess: (result) => {
        toast({ title: "Simulator Reset", description: result.message });
        queryClient.invalidateQueries({ queryKey: getGetSimulatorOverviewQueryKey() });
        queryClient.invalidateQueries({ queryKey: getGetSimulatorPositionsQueryKey() });
        setResetOpen(false);
      },
      onError: (err: any) => {
        toast({ title: "Reset failed", description: err?.message ?? "Unknown error", variant: "destructive" });
      },
    });
  };

  const [pickerOpen, setPickerOpen] = useState(false);
  const [sellOpen, setSellOpen] = useState(false);
  const [sellTarget, setSellTarget] = useState<SellTarget | null>(null);
  const [chartSymbol, setChartSymbol] = useState<string | null>(null);
  const [modal, setModal] = useState<ModalType>(null);
  const [amount, setAmount] = useState("");
  const [withdrawSource, setWithdrawSource] = useState<"total" | "secured">("secured");
  const [toAddress, setToAddress] = useState("");
  const [sendMode, setSendMode] = useState<"topup" | "external">("topup");

  const selectedSymbols = watchlist?.map(w => w.symbol) ?? [];

  const handleToggleAgent = () => continuous.toggle();

  const handleWithdraw = () => {
    const amt = parseFloat(amount);
    if (!amt || amt <= 0) return;
    const usdAmt = toUSD(amt);
    withdrawFunds.mutate({ data: { amount: usdAmt, mode: "paper", source: withdrawSource } }, {
      onSuccess: (result) => {
        toast({ title: "Paper Withdrawal", description: result.message });
        queryClient.invalidateQueries({ queryKey: getGetSimulatorOverviewQueryKey() });
        queryClient.invalidateQueries({ queryKey: getGetSimulatorPositionsQueryKey() });
        setModal(null);
        setAmount("");
      },
      onError: (err: any) => {
        toast({ title: "Withdrawal failed", description: err?.message ?? "Unknown error", variant: "destructive" });
      },
    });
  };

  const handleSend = () => {
    const amt = parseFloat(amount);
    if (!amt || amt <= 0) return;
    const dest = sendMode === "topup" ? "paper-total" : toAddress;
    const usdAmt = toUSD(amt);
    sendFunds.mutate({ data: { amount: usdAmt, mode: "paper", toAddress: dest, asset: currency } }, {
      onSuccess: (result) => {
        toast({
          title: sendMode === "topup" ? "Paper Top-up" : "Paper Transfer",
          description: result.message,
        });
        queryClient.invalidateQueries({ queryKey: getGetSimulatorOverviewQueryKey() });
        setModal(null);
        setAmount("");
        setToAddress("");
      },
      onError: (err: any) => {
        toast({
          title: "Transfer failed",
          description: err?.message ?? "Unknown error",
          variant: "destructive",
        });
      },
    });
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-3xl font-bold tracking-tight">Simulator</h1>
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-bold uppercase tracking-wider bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
              <FlaskConical className="w-3.5 h-3.5" />
              Paper Trading
            </span>
          </div>
          <p className="text-muted-foreground mt-1">Real market data · Paper funds · Risk-free simulation</p>
        </div>

        <div className="flex items-center gap-3">
          <Button
            variant="outline"
            size="sm"
            className="border-amber-500/30 text-amber-400 hover:bg-amber-500/10 hover:text-amber-300"
            onClick={() => setResetOpen(true)}
          >
            <RotateCcw className="w-4 h-4 mr-1.5" />
            Reset
          </Button>
          <Button
            variant="outline"
            size="sm"
            className="border-emerald-500/30 text-emerald-400 hover:bg-emerald-500/10 hover:text-emerald-300"
            onClick={() => setModal("withdraw")}
          >
            <ArrowDownToLine className="w-4 h-4 mr-1.5" />
            Withdraw
          </Button>
          <Button
            variant="outline"
            size="sm"
            className="border-emerald-500/30 text-emerald-400 hover:bg-emerald-500/10 hover:text-emerald-300"
            onClick={() => setModal("send")}
          >
            <Send className="w-4 h-4 mr-1.5" />
            Send
          </Button>
          <div className="flex items-center gap-2 bg-card border border-border px-3 py-1.5 rounded-md">
            <span className="text-sm text-muted-foreground">Strategy:</span>
            <span className="text-sm font-semibold capitalize">{config?.strategy?.replace("_", " ") || "Loading..."}</span>
          </div>
          <div className="flex items-center gap-2 bg-card border border-border px-3 py-1.5 rounded-md">
            <span className="text-sm text-muted-foreground">Engine:</span>
            <div className="flex items-center gap-1.5">
              <div className={`w-2 h-2 rounded-full ${health?.status === "ok" ? "bg-emerald-500" : "bg-red-500"}`} />
              <span className="text-sm font-semibold uppercase">{health?.status || "Unknown"}</span>
            </div>
          </div>
          <Button
            onClick={handleToggleAgent}
            disabled={selectedSymbols.length === 0}
            className={
              continuous.isRunning
                ? "bg-red-500 text-white hover:bg-red-600 shadow-[0_0_0_3px_rgba(239,68,68,0.18)]"
                : "bg-emerald-600 text-white hover:bg-emerald-700 active:scale-95 transition-transform"
            }
          >
            {continuous.isRunning ? (
              <>
                <Square className="w-3.5 h-3.5 mr-1.5 fill-current" />
                Stop
              </>
            ) : (
              <>
                <Play className="w-4 h-4 mr-2 fill-current" />
                Run
              </>
            )}
          </Button>
        </div>
      </div>
      {/* Stats */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        <Card className="border-emerald-500/20">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-muted-foreground">Paper Total Value</CardTitle>
          </CardHeader>
          <CardContent>
            {portfolioLoading ? <Skeleton className="h-8 w-32" /> : (
              <>
                <div className="text-2xl font-bold">{formatCurrency(portfolio?.totalValue || 0)}</div>
                <div className="text-xs text-muted-foreground mt-1">
                  Cash: {formatCurrency(portfolio?.cashBalance || 0)}
                </div>
                <div className="text-xs text-emerald-400 mt-0.5" title="Realized profits set aside — not used for new trades">
                  🔒 Secured: {formatCurrency(portfolio?.securedEarnings || 0)}
                </div>
              </>
            )}
          </CardContent>
        </Card>

        <Card className="border-emerald-500/20">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-muted-foreground">Paper Day PnL</CardTitle>
          </CardHeader>
          <CardContent>
            {portfolioLoading ? <Skeleton className="h-8 w-32" /> : (
              <div className="flex items-end gap-2">
                <div className={`text-2xl font-bold ${(portfolio?.dayPnl || 0) >= 0 ? "text-emerald-500" : "text-red-500"}`}>
                  {(portfolio?.dayPnl || 0) >= 0 ? "+" : ""}{formatCurrency(portfolio?.dayPnl || 0)}
                </div>
                <div className={`text-sm mb-1 ${(portfolio?.dayPnlPercent || 0) >= 0 ? "text-emerald-500" : "text-red-500"}`}>
                  ({(portfolio?.dayPnlPercent || 0) >= 0 ? "+" : ""}{formatPercent(portfolio?.dayPnlPercent || 0)})
                </div>
              </div>
            )}
          </CardContent>
        </Card>

        <Card className="border-emerald-500/20">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-muted-foreground">Win Rate</CardTitle>
          </CardHeader>
          <CardContent>
            {portfolioLoading ? <Skeleton className="h-8 w-32" /> : (
              <>
                <div className="text-2xl font-bold">{formatPercent(portfolio?.winRate || 0)}</div>
                <div className="text-xs text-muted-foreground mt-1">
                  <span className="text-emerald-400 font-mono">{portfolio?.wins ?? 0}W</span>
                  <span className="mx-1">/</span>
                  <span className="text-red-400 font-mono">{portfolio?.losses ?? 0}L</span>
                </div>
              </>
            )}
          </CardContent>
        </Card>

        <Card className="border-emerald-500/20">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-muted-foreground">Sharpe Ratio</CardTitle>
          </CardHeader>
          <CardContent>
            {portfolioLoading ? <Skeleton className="h-8 w-32" /> : (
              <>
                <div className="text-2xl font-bold">{portfolio?.sharpeRatio?.toFixed(2) || "0.00"}</div>
                <div className="text-xs text-muted-foreground mt-1 text-red-500">
                  Max DD: {formatPercent(portfolio?.maxDrawdown || 0)}
                </div>
              </>
            )}
          </CardContent>
        </Card>
      </div>
      {/* Live Chart */}
      {selectedSymbols.length > 0 && (
        <Card className="mt-8 border-emerald-500/20 overflow-hidden">
          <CardHeader className="pb-3">
            <div className="flex items-center justify-between flex-wrap gap-3">
              <div className="flex items-center gap-2">
                <Activity className="w-4 h-4 text-emerald-400" />
                <CardTitle className="text-base">Live Chart</CardTitle>
                <span className="text-xs font-mono font-semibold px-2 py-0.5 rounded border uppercase tracking-wider bg-emerald-500/10 text-emerald-400 border-emerald-500/20">
                  TradingView
                </span>
              </div>
              <div className="flex items-center gap-1.5 flex-wrap">
                {selectedSymbols.map((sym) => {
                  const active = (chartSymbol ?? selectedSymbols[0]) === sym;
                  return (
                    <button
                      key={sym}
                      type="button"
                      onClick={() => setChartSymbol(sym)}
                      className={`px-3 py-1 rounded-md text-xs font-mono font-semibold transition-colors border ${
                        active
                          ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/40"
                          : "bg-transparent text-muted-foreground border-border hover:bg-muted/50"
                      }`}
                    >
                      {sym}
                    </button>
                  );
                })}
              </div>
            </div>
          </CardHeader>
          <CardContent className="p-6 pt-0 pb-[24px]">
            <TradingViewChart symbol={chartSymbol ?? selectedSymbols[0]} height={500} />
          </CardContent>
        </Card>
      )}
      {/* Watchlist */}
      <div className="flex items-center justify-between mt-8 mb-4">
        <h2 className="text-xl font-bold tracking-tight">
          Market Assets <span className="text-sm font-normal text-muted-foreground">({selectedSymbols.length}/6)</span>
        </h2>
        <div className="flex items-center gap-2">
          <ConcurrentTradesPicker available={selectedSymbols.length} accent="emerald" />
          <Button
            variant="outline"
            size="sm"
            className="border-emerald-500/30 text-emerald-400 hover:bg-emerald-500/10 hover:text-emerald-300"
            onClick={() => setPickerOpen(true)}
            disabled={continuous.isRunning}
            title={continuous.isRunning ? "Stop the agent before changing assets" : undefined}
          >
            <Settings2 className="w-4 h-4 mr-1.5" />
            Manage Assets
          </Button>
        </div>
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {watchlistLoading
          ? Array(3).fill(0).map((_, i) => (
            <Card key={i}><CardContent className="p-6"><Skeleton className="h-24 w-full" /></CardContent></Card>
          ))
          : watchlist?.map((item) => (
            <Link key={item.symbol} href={`/chart/${item.symbol}`}>
              <Card className="hover:border-emerald-500/50 transition-colors cursor-pointer group border-emerald-500/10">
                <CardContent className="p-5">
                  <div className="flex justify-between items-start mb-4">
                    <div>
                      <h3 className="font-bold text-lg group-hover:text-emerald-400 transition-colors">{item.symbol}</h3>
                      <p className="text-xs text-muted-foreground">{item.name}</p>
                    </div>
                    <Badge className={
                      item.signal === "BUY" ? "bg-emerald-500/10 text-emerald-500 hover:bg-emerald-500/20" :
                      item.signal === "SELL" ? "bg-red-500/10 text-red-500 hover:bg-red-500/20" :
                      "bg-amber-500/10 text-amber-500 hover:bg-amber-500/20"
                    }>
                      {item.signal}
                    </Badge>
                  </div>
                  <div className="flex justify-between items-end">
                    <div>
                      <div className="text-xl font-mono">{formatCurrency(item.currentPrice)}</div>
                      <div className={`text-xs flex items-center gap-1 font-mono mt-1 ${item.change >= 0 ? "text-emerald-500" : "text-red-500"}`}>
                        {item.change >= 0 ? <TrendingUp className="w-3 h-3" /> : <TrendingDown className="w-3 h-3" />}
                        {item.change > 0 ? "+" : ""}{item.change.toFixed(2)} ({item.changePercent > 0 ? "+" : ""}{item.changePercent.toFixed(2)}%)
                      </div>
                    </div>
                  </div>
                </CardContent>
              </Card>
            </Link>
          ))}
      </div>
      {/* Current Holdings */}
      <Card className="border-emerald-500/20">
        <CardHeader className="pb-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Briefcase className="w-4 h-4 text-emerald-400" />
              <CardTitle>Current Holdings</CardTitle>
              <span className="text-xs font-mono font-semibold px-2 py-0.5 rounded border uppercase tracking-wider bg-emerald-500/10 text-emerald-400 border-emerald-500/20">
                Paper
              </span>
            </div>
            <div className="flex items-center gap-3">
              {positions && positions.length > 0 && (
                <span className="text-sm text-muted-foreground">
                  {positions.length} open position{positions.length !== 1 ? "s" : ""}
                </span>
              )}
              <Button
                size="sm"
                variant="outline"
                className="border-emerald-500/40 hover:bg-emerald-500/10 hover:text-emerald-400"
                disabled={!positions || positions.length === 0}
                onClick={() => {
                  setSellTarget(null);
                  setSellOpen(true);
                }}
              >
                <TrendingDown className="w-3.5 h-3.5 mr-1" />
                Sell Holding
              </Button>
            </div>
          </div>
        </CardHeader>
        <CardContent>
          {positionsLoading ? (
            <div className="space-y-3">
              {Array(2).fill(0).map((_, i) => <Skeleton key={i} className="h-16 w-full" />)}
            </div>
          ) : !positions || positions.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-10 text-muted-foreground gap-2">
              <Briefcase className="w-8 h-8 opacity-20" />
              <p className="text-sm">No paper positions yet</p>
              <p className="text-xs">Run the paper agent on any symbol to open a simulated position</p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border text-xs text-muted-foreground uppercase tracking-wider">
                    <th className="text-left pb-3 font-medium">Symbol</th>
                    <th className="text-right pb-3 font-medium">Qty</th>
                    <th className="text-right pb-3 font-medium">Avg Cost</th>
                    <th className="text-right pb-3 font-medium">Invested</th>
                    <th className="text-right pb-3 font-medium">Current Price</th>
                    <th className="text-right pb-3 font-medium">Market Value</th>
                    <th className="text-right pb-3 font-medium">Unrealized PnL</th>
                    <th className="text-right pb-3 font-medium">Held For</th>
                    <th className="text-right pb-3 font-medium">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {positions.map((pos) => (
                    <tr key={pos.id} className="hover:bg-emerald-500/5 transition-colors">
                      <td className="py-3">
                        <span className="font-bold text-foreground">{pos.symbol}</span>
                      </td>
                      <td className="text-right py-3 font-mono">{formatQty(pos.quantity)}</td>
                      <td className="text-right py-3 font-mono text-muted-foreground">{formatCurrency(pos.avgCost)}</td>
                      <td className="text-right py-3 font-mono text-muted-foreground">{formatCurrency(pos.avgCost * pos.quantity)}</td>
                      <td className="text-right py-3 font-mono">{formatCurrency(pos.currentPrice)}</td>
                      <td className="text-right py-3 font-mono font-semibold">{formatCurrency(pos.marketValue)}</td>
                      <td className="text-right py-3">
                        <div className={`font-mono font-semibold ${pos.unrealizedPnl >= 0 ? "text-emerald-500" : "text-red-500"}`}>
                          {pos.unrealizedPnl >= 0 ? "+" : ""}{formatCurrency(pos.unrealizedPnl)}
                        </div>
                        <div className={`text-xs font-mono ${pos.unrealizedPnlPercent >= 0 ? "text-emerald-500" : "text-red-500"}`}>
                          {pos.unrealizedPnlPercent >= 0 ? "+" : ""}{pos.unrealizedPnlPercent.toFixed(2)}%
                        </div>
                      </td>
                      <td className="text-right py-3">
                        {pos.openedAt ? <HeldFor openedAt={pos.openedAt} /> : <span className="text-muted-foreground">—</span>}
                      </td>
                      <td className="text-right py-3">
                        <Button
                          size="sm"
                          variant="outline"
                          className="border-emerald-500/40 hover:bg-emerald-500/10 hover:text-emerald-400"
                          onClick={() => {
                            setSellTarget({
                              symbol: pos.symbol,
                              quantity: pos.quantity,
                              avgCost: pos.avgCost,
                              currentPrice: pos.currentPrice,
                            });
                            setSellOpen(true);
                          }}
                        >
                          <TrendingDown className="w-3.5 h-3.5 mr-1" />
                          Sell
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
                {positions.length > 0 && (
                  <tfoot>
                    <tr className="border-t border-border">
                      <td colSpan={3} className="pt-3 text-xs text-muted-foreground uppercase tracking-wider font-medium">Total</td>
                      <td className="pt-3 text-right font-mono font-bold text-muted-foreground">
                        {formatCurrency(positions.reduce((s, p) => s + p.avgCost * p.quantity, 0))}
                      </td>
                      <td className="pt-3" />
                      <td className="pt-3 text-right font-mono font-bold">
                        {formatCurrency(positions.reduce((s, p) => s + p.marketValue, 0))}
                      </td>
                      <td className="pt-3 text-right">
                        <span className={`font-mono font-bold ${positions.reduce((s, p) => s + p.unrealizedPnl, 0) >= 0 ? "text-emerald-500" : "text-red-500"}`}>
                          {positions.reduce((s, p) => s + p.unrealizedPnl, 0) >= 0 ? "+" : ""}
                          {formatCurrency(positions.reduce((s, p) => s + p.unrealizedPnl, 0))}
                        </span>
                      </td>
                    </tr>
                  </tfoot>
                )}
              </table>
            </div>
          )}
        </CardContent>
      </Card>
      <SymbolPicker
        open={pickerOpen}
        onOpenChange={setPickerOpen}
        initialSelected={selectedSymbols}
        accent="emerald"
        mode="paper"
        locked={continuous.isRunning}
      />
      <SellDialog
        open={sellOpen}
        onOpenChange={setSellOpen}
        target={sellTarget}
        holdings={positions?.map(p => ({
          symbol: p.symbol,
          quantity: p.quantity,
          avgCost: p.avgCost,
          currentPrice: p.currentPrice,
        }))}
        mode="paper"
      />
      {/* Reset Confirmation Modal */}
      <Dialog open={resetOpen} onOpenChange={(o) => !o && setResetOpen(false)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <RotateCcw className="w-4 h-4 text-amber-400" />
              Reset Paper Simulator
            </DialogTitle>
            <DialogDescription>
              This will permanently delete all paper trades, positions, and secured earnings,
              and reset your paper cash balance.
              {continuous.isRunning && " The agent will also be stopped."}
            </DialogDescription>
          </DialogHeader>
          <div className="flex gap-2 justify-end pt-2">
            <Button variant="ghost" onClick={() => setResetOpen(false)} disabled={resetSimulator.isPending}>Cancel</Button>
            <Button
              onClick={handleReset}
              disabled={resetSimulator.isPending}
              className="bg-amber-600 text-white hover:bg-amber-700"
            >
              {resetSimulator.isPending ? "Resetting..." : "Reset Everything"}
            </Button>
          </div>
        </DialogContent>
      </Dialog>

      {/* Withdraw Modal */}
      <Dialog open={modal === "withdraw"} onOpenChange={(o) => !o && setModal(null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <ArrowDownToLine className="w-4 h-4 text-emerald-400" />
              Withdraw Paper Funds
            </DialogTitle>
            <DialogDescription>
              Simulate a withdrawal from your paper account. No real money is moved.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-4 pt-2">
            <div className="space-y-1.5">
              <Label>Withdraw From</Label>
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => setWithdrawSource("total")}
                  className={`rounded-md border px-3 py-2 text-left text-sm transition-colors ${
                    withdrawSource === "total"
                      ? "border-emerald-400/60 bg-emerald-400/10"
                      : "border-border bg-card hover:border-emerald-400/30"
                  }`}
                >
                  <div className="font-medium">Total Value</div>
                  <div className="text-xs text-muted-foreground mt-0.5">{formatCurrency(portfolio?.totalValue || 0)}</div>
                </button>
                <button
                  type="button"
                  onClick={() => setWithdrawSource("secured")}
                  className={`rounded-md border px-3 py-2 text-left text-sm transition-colors ${
                    withdrawSource === "secured"
                      ? "border-emerald-400/60 bg-emerald-400/10"
                      : "border-border bg-card hover:border-emerald-400/30"
                  }`}
                >
                  <div className="font-medium">🔒 Secured</div>
                  <div className="text-xs text-muted-foreground mt-0.5">{formatCurrency(portfolio?.securedEarnings || 0)}</div>
                </button>
              </div>
            </div>
            <div className="space-y-1.5">
              <Label>Amount ({currency})</Label>
              <Input
                type="number"
                placeholder="0.00"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
              />
            </div>
            <div className="flex gap-2 justify-end">
              <Button variant="ghost" onClick={() => setModal(null)}>Cancel</Button>
              <Button
                className="bg-emerald-600 hover:bg-emerald-700 text-white"
                onClick={handleWithdraw}
                disabled={withdrawFunds.isPending || !amount}
              >
                {withdrawFunds.isPending ? <Activity className="w-4 h-4 animate-spin mr-2" /> : null}
                Withdraw
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
      {/* Send Modal */}
      <Dialog open={modal === "send"} onOpenChange={(o) => !o && setModal(null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Send className="w-4 h-4 text-emerald-400" />
              Send Paper Funds
            </DialogTitle>
            <DialogDescription>
              {sendMode === "topup"
                ? "Top up your paper total — adds simulated funds straight into your paper balance."
                : "Simulate a transfer to an external address. No real money is moved."}
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-4 pt-2">
            <div className="grid grid-cols-2 gap-2">
              <Button
                type="button"
                variant={sendMode === "topup" ? "default" : "outline"}
                className={sendMode === "topup" ? "bg-emerald-600 hover:bg-emerald-700 text-white" : ""}
                onClick={() => setSendMode("topup")}
              >
                Top up Paper Total
              </Button>
              <Button
                type="button"
                variant={sendMode === "external" ? "default" : "outline"}
                onClick={() => setSendMode("external")}
              >
                External Transfer
              </Button>
            </div>
            <div className="bg-emerald-500/5 border border-emerald-500/20 rounded-lg px-4 py-3 text-sm space-y-1">
              <div>
                <span className="text-muted-foreground">Paper total: </span>
                <span className="font-bold text-emerald-400">{formatCurrency(portfolio?.totalValue || 0)}</span>
              </div>
              <div>
                <span className="text-muted-foreground">Cash available: </span>
                <span className="font-bold text-emerald-400">{formatCurrency(portfolio?.cashBalance || 0)}</span>
              </div>
            </div>
            {sendMode === "external" && (
              <div className="space-y-1.5">
                <Label>To Address</Label>
                <Input
                  placeholder="0x... or wallet address"
                  value={toAddress}
                  onChange={(e) => setToAddress(e.target.value)}
                />
              </div>
            )}
            <div className="space-y-1.5">
              <Label>Amount ({currency})</Label>
              <Input
                type="number"
                placeholder="0.00"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
              />
              {sendMode === "topup" && (
                <p className="text-xs text-muted-foreground">
                  This amount will be added to your paper total value and made available as cash for trading.
                </p>
              )}
            </div>
            <div className="flex gap-2 justify-end">
              <Button variant="ghost" onClick={() => setModal(null)}>Cancel</Button>
              <Button
                className="bg-emerald-600 hover:bg-emerald-700 text-white"
                onClick={handleSend}
                disabled={
                  sendFunds.isPending ||
                  !amount ||
                  (sendMode === "external" && !toAddress.trim())
                }
              >
                {sendFunds.isPending ? <Activity className="w-4 h-4 animate-spin mr-2" /> : null}
                {sendMode === "topup" ? "Add to Paper Total" : "Send"}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
