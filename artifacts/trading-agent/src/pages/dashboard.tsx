import { useQuery } from "@tanstack/react-query";
import {
  useGetPortfolioOverview,
  useGetAgentConfig,
  useHealthCheck,
  useWithdrawFunds,
  useSendFunds,
  useGetPositions,
  getGetPortfolioOverviewQueryKey,
  getGetPositionsQueryKey,
} from "@workspace/api-client-react";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { SellDialog, type SellTarget } from "@/components/sell-dialog";
import { Briefcase } from "lucide-react";
import { SymbolPicker } from "@/components/symbol-picker";
import { HeldFor } from "@/components/held-for";
import { ConcurrentTradesPicker } from "@/components/concurrent-trades-picker";
import { TradingViewChart } from "@/components/tradingview-chart";
import { InspectorOverview } from "@/components/inspector-overview";
import { Settings2 } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Link } from "wouter";
import {
  Activity, Play, Square, TrendingDown, TrendingUp, ArrowDownToLine, Send, AlertCircle
} from "lucide-react";
import { useAgentRunner } from "@/contexts/agent-runner-context";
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

type ModalType = "withdraw" | "send" | null;

export default function Dashboard() {
  const { toast } = useToast();
  const { format: formatCurrency, toUSD, currency } = useCurrency();
  const { data: portfolio, isLoading: portfolioLoading } = useGetPortfolioOverview({ query: { queryKey: getGetPortfolioOverviewQueryKey(), refetchInterval: 2000 } });
  const { data: watchlist, isLoading: watchlistLoading } = useQuery({
    queryKey: ["/api/market/symbols", "live"],
    queryFn: async () => {
      const res = await fetch(`${import.meta.env.BASE_URL}api/market/symbols?mode=live`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return res.json() as Promise<Array<{ symbol: string; name: string; currentPrice: number; change: number; changePercent: number; volume: number; signal: string }>>;
    },
    refetchInterval: 2000,
  });
  const { data: positions, isLoading: positionsLoading } = useGetPositions({ query: { queryKey: getGetPositionsQueryKey(), refetchInterval: 2000 } });
  const { data: config } = useGetAgentConfig();
  const { data: health } = useHealthCheck();

  const continuous = useAgentRunner("live");
  const withdrawFunds = useWithdrawFunds();
  const sendFunds = useSendFunds();

  const [pickerOpen, setPickerOpen] = useState(false);
  const [modal, setModal] = useState<ModalType>(null);
  const [amount, setAmount] = useState("");
  const [withdrawSource, setWithdrawSource] = useState<"total" | "secured">("secured");
  const [toAddress, setToAddress] = useState("");
  const [sellOpen, setSellOpen] = useState(false);
  const [sellTarget, setSellTarget] = useState<SellTarget | null>(null);
  const [chartSymbol, setChartSymbol] = useState<string | null>(null);

  const openSell = (pos: { symbol: string; quantity: number; avgCost: number; currentPrice: number }) => {
    setSellTarget({ symbol: pos.symbol, quantity: pos.quantity, avgCost: pos.avgCost, currentPrice: pos.currentPrice });
    setSellOpen(true);
  };

  const selectedSymbols = watchlist?.map(w => w.symbol) ?? [];

  const handleToggleAgent = () => continuous.toggle();

  const handleWithdraw = () => {
    const amt = parseFloat(amount);
    if (!amt || amt <= 0) return;
    const usdAmt = toUSD(amt);
    withdrawFunds.mutate({ data: { amount: usdAmt, mode: "live", source: withdrawSource } }, {
      onSuccess: (result) => {
        if (result.requiresCoinbase) {
          toast({ title: "Coinbase Required", description: result.message, variant: "destructive" });
        } else {
          toast({ title: "Withdrawal Initiated", description: result.message });
          setModal(null);
          setAmount("");
        }
      },
    });
  };

  const handleSend = () => {
    const amt = parseFloat(amount);
    if (!amt || amt <= 0) return;
    const usdAmt = toUSD(amt);
    sendFunds.mutate({ data: { amount: usdAmt, mode: "live", toAddress, asset: currency } }, {
      onSuccess: (result) => {
        if (result.requiresCoinbase) {
          toast({ title: "Coinbase Required", description: result.message, variant: "destructive" });
        } else {
          toast({ title: "Transfer Initiated", description: result.message });
          setModal(null);
          setAmount("");
          setToAddress("");
        }
      },
    });
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-3xl font-bold tracking-tight">Overview</h1>
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-bold uppercase tracking-wider bg-sky-400/10 text-sky-300 border border-sky-400/20">
              <Activity className="w-3.5 h-3.5" />
              Live Trading
            </span>
          </div>
          <p className="text-muted-foreground mt-1">Live market data and agent status</p>
        </div>

        <div className="flex items-center gap-3">
          <Button
            variant="outline"
            size="sm"
            className="border-sky-400/30 text-sky-300 hover:bg-sky-400/10 hover:text-sky-200"
            onClick={() => setModal("withdraw")}
          >
            <ArrowDownToLine className="w-4 h-4 mr-1.5" />
            Withdraw
          </Button>
          <Button
            variant="outline"
            size="sm"
            className="border-sky-400/30 text-sky-300 hover:bg-sky-400/10 hover:text-sky-200"
            onClick={() => setModal("send")}
          >
            <Send className="w-4 h-4 mr-1.5" />
            Send
          </Button>
          <div className="flex items-center gap-2 bg-card border border-border px-3 py-1.5 rounded-md">
            <span className="text-sm text-muted-foreground">Strategy:</span>
            <span className="text-sm font-semibold capitalize">{config?.strategy.replace("_", " ") || "Loading..."}</span>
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
                : "bg-sky-500 text-white hover:bg-sky-600 active:scale-95 transition-transform"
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
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        <Card className="border-t-[#f8fafc52] border-r-[#f8fafc52] border-b-[#f8fafc52] border-l-[#f8fafc52]">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-muted-foreground">Total Value</CardTitle>
          </CardHeader>
          <CardContent>
            {portfolioLoading ? <Skeleton className="h-8 w-32" /> : (
              <>
                <div className="text-2xl font-bold">{formatCurrency(portfolio?.totalValue || 0)}</div>
                <div className="text-xs text-muted-foreground mt-1">Cash: {formatCurrency(portfolio?.cashBalance || 0)}</div>
                <div className="text-xs text-emerald-400 mt-0.5" title="Realized profits set aside — not used for new trades">
                  🔒 Secured: {formatCurrency(portfolio?.securedEarnings || 0)}
                </div>
              </>
            )}
          </CardContent>
        </Card>

        <Card className="border-t-[#f8fafc52] border-r-[#f8fafc52] border-b-[#f8fafc52] border-l-[#f8fafc52]">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-muted-foreground">Day PnL</CardTitle>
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

        <Card className="border-t-[#f8fafc52] border-r-[#f8fafc52] border-b-[#f8fafc52] border-l-[#f8fafc52]">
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

        <Card className="border-t-[#f8fafc52] border-r-[#f8fafc52] border-b-[#f8fafc52] border-l-[#f8fafc52]">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-muted-foreground">Sharpe Ratio</CardTitle>
          </CardHeader>
          <CardContent>
            {portfolioLoading ? <Skeleton className="h-8 w-32" /> : (
              <>
                <div className="text-2xl font-bold">{portfolio?.sharpeRatio?.toFixed(2) || "0.00"}</div>
                <div className="text-xs text-muted-foreground mt-1 text-red-500">Max DD: {formatPercent(portfolio?.maxDrawdown || 0)}</div>
              </>
            )}
          </CardContent>
        </Card>
      </div>
      {selectedSymbols.length > 0 && (
        <Card className="mt-8 border-sky-400/20 overflow-hidden">
          <CardHeader className="pb-3">
            <div className="flex items-center justify-between flex-wrap gap-3">
              <div className="flex items-center gap-2">
                <Activity className="w-4 h-4 text-sky-300" />
                <CardTitle className="text-base">Live Chart</CardTitle>
                <span className="text-xs font-mono font-semibold px-2 py-0.5 rounded border uppercase tracking-wider bg-sky-400/10 text-sky-300 border-sky-400/20">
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
                          ? "bg-sky-400/15 text-sky-200 border-sky-400/40"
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
          <CardContent className="pt-0">
            <TradingViewChart symbol={chartSymbol ?? selectedSymbols[0]} height={500} />
          </CardContent>
        </Card>
      )}

      <InspectorOverview symbols={selectedSymbols} />

      <div className="flex items-center justify-between mt-8 mb-4">
        <h2 className="text-xl font-bold tracking-tight">
          Market Assets <span className="text-sm font-normal text-muted-foreground">({selectedSymbols.length}/6)</span>
        </h2>
        <div className="flex items-center gap-2">
          <ConcurrentTradesPicker available={selectedSymbols.length} accent="sky" />
          <Button
            variant="outline"
            size="sm"
            className="border-sky-400/30 text-sky-300 hover:bg-sky-400/10 hover:text-sky-200"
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
            <Card key={i} className="border-t-[#f8fafc52] border-r-[#f8fafc52] border-b-[#f8fafc52] border-l-[#f8fafc52]"><CardContent className="p-6"><Skeleton className="h-24 w-full" /></CardContent></Card>
          ))
          : watchlist?.map((item) => (
            <Link key={item.symbol} href={`/chart/${item.symbol}`}>
              <Card className="hover:border-sky-400/50 transition-colors cursor-pointer group border-t-[#f8fafc52] border-r-[#f8fafc52] border-b-[#f8fafc52] border-l-[#f8fafc52]">
                <CardContent className="p-5">
                  <div className="flex justify-between items-start mb-4">
                    <div>
                      <h3 className="font-bold text-lg group-hover:text-sky-300 transition-colors">{item.symbol}</h3>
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
      <Card className="border-sky-400/20 mt-2">
        <CardHeader className="pb-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Briefcase className="w-4 h-4 text-sky-300" />
              <CardTitle>Current Holdings</CardTitle>
              <span className="text-xs font-mono font-semibold px-2 py-0.5 rounded border uppercase tracking-wider bg-sky-400/10 text-sky-300 border-sky-400/20">
                Live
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
                className="border-sky-400/40 hover:bg-sky-400/10 hover:text-sky-300"
                disabled={!positions || positions.length === 0}
                onClick={() => { setSellTarget(null); setSellOpen(true); }}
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
              {Array(2).fill(0).map((_, i) => <Skeleton key={i} className="h-12 w-full" />)}
            </div>
          ) : !positions || positions.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-10 text-muted-foreground gap-2">
              <Briefcase className="w-8 h-8 opacity-20" />
              <p className="text-sm">No open positions</p>
              <p className="text-xs">Run the agent on any symbol to open a live position</p>
            </div>
          ) : (
            <div className="rounded-md border border-border">
              <Table>
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead>Symbol</TableHead>
                    <TableHead className="text-right">Quantity</TableHead>
                    <TableHead className="text-right">Avg Cost</TableHead>
                    <TableHead className="text-right">Invested</TableHead>
                    <TableHead className="text-right">Current Price</TableHead>
                    <TableHead className="text-right">Market Value</TableHead>
                    <TableHead className="text-right">Unrealized PnL</TableHead>
                    <TableHead className="text-right">Held For</TableHead>
                    <TableHead className="text-right">Action</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {positions.map((pos) => (
                    <TableRow key={pos.id}>
                      <TableCell className="font-bold">{pos.symbol}</TableCell>
                      <TableCell className="text-right font-mono">{parseFloat(pos.quantity.toFixed(8)).toString()}</TableCell>
                      <TableCell className="text-right font-mono">{formatCurrency(pos.avgCost)}</TableCell>
                      <TableCell className="text-right font-mono text-muted-foreground">{formatCurrency(pos.avgCost * pos.quantity)}</TableCell>
                      <TableCell className="text-right font-mono">{formatCurrency(pos.currentPrice)}</TableCell>
                      <TableCell className="text-right font-mono">{formatCurrency(pos.marketValue)}</TableCell>
                      <TableCell className="text-right font-mono">
                        <div className={pos.unrealizedPnl >= 0 ? 'text-emerald-500' : 'text-red-500'}>
                          {pos.unrealizedPnl >= 0 ? '+' : ''}{formatCurrency(pos.unrealizedPnl)}
                          <span className="ml-2 text-xs opacity-80">
                            ({pos.unrealizedPnlPercent >= 0 ? '+' : ''}{formatPercent(pos.unrealizedPnlPercent)})
                          </span>
                        </div>
                      </TableCell>
                      <TableCell className="text-right">
                        {pos.openedAt ? <HeldFor openedAt={pos.openedAt} /> : <span className="text-muted-foreground">—</span>}
                      </TableCell>
                      <TableCell className="text-right">
                        <Button
                          size="sm"
                          variant="outline"
                          className="border-sky-400/40 hover:bg-sky-400/10 hover:text-sky-300"
                          onClick={() => openSell(pos)}
                        >
                          <TrendingDown className="w-3.5 h-3.5 mr-1" />
                          Sell
                        </Button>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>

      <SymbolPicker
        open={pickerOpen}
        onOpenChange={setPickerOpen}
        initialSelected={selectedSymbols}
        accent="sky"
        mode="live"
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
        mode="live"
      />
      {/* Withdraw Modal */}
      <Dialog open={modal === "withdraw"} onOpenChange={(o) => !o && setModal(null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <ArrowDownToLine className="w-4 h-4" />
              Withdraw Real Funds
            </DialogTitle>
            <DialogDescription>
              Withdraw funds from your live trading account via Coinbase.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-4 pt-2">
            <div className="flex items-start gap-3 bg-amber-500/5 border border-amber-500/20 rounded-lg px-4 py-3 text-sm">
              <AlertCircle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
              <div>
                <p className="font-semibold text-amber-400">Coinbase integration required</p>
                <p className="text-muted-foreground mt-0.5">Connect your Coinbase account in Configuration to enable real fund withdrawals.</p>
              </div>
            </div>
            <div className="space-y-1.5">
              <Label>Withdraw From</Label>
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => setWithdrawSource("total")}
                  className={`rounded-md border px-3 py-2 text-left text-sm transition-colors ${
                    withdrawSource === "total"
                      ? "border-sky-400/60 bg-sky-400/10"
                      : "border-border bg-card hover:border-sky-400/30"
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
              <Input type="number" placeholder="0.00" value={amount} onChange={(e) => setAmount(e.target.value)} />
            </div>
            <div className="flex gap-2 justify-end">
              <Button variant="ghost" onClick={() => setModal(null)}>Close</Button>
              <Button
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
              <Send className="w-4 h-4" />
              Send Real Funds
            </DialogTitle>
            <DialogDescription>
              Send funds from your live trading account via Coinbase.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-4 pt-2">
            <div className="flex items-start gap-3 bg-amber-500/5 border border-amber-500/20 rounded-lg px-4 py-3 text-sm">
              <AlertCircle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
              <div>
                <p className="font-semibold text-amber-400">Coinbase integration required</p>
                <p className="text-muted-foreground mt-0.5">Connect your Coinbase account in Configuration to enable real fund transfers.</p>
              </div>
            </div>
            <div className="space-y-1.5">
              <Label>To Address</Label>
              <Input placeholder="0x... or wallet address" value={toAddress} onChange={(e) => setToAddress(e.target.value)} disabled />
            </div>
            <div className="space-y-1.5">
              <Label>Amount ({currency})</Label>
              <Input type="number" placeholder="0.00" value={amount} onChange={(e) => setAmount(e.target.value)} disabled />
            </div>
            <div className="flex gap-2 justify-end">
              <Button variant="ghost" onClick={() => setModal(null)}>Close</Button>
              <Button
                onClick={handleSend}
                disabled={sendFunds.isPending || !amount}
              >
                {sendFunds.isPending ? <Activity className="w-4 h-4 animate-spin mr-2" /> : null}
                Send
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
