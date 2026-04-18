import {
  useGetPortfolioOverview,
  useGetWatchlist,
  useRunTradingAgentAll,
  useGetAgentConfig,
  useHealthCheck,
  useWithdrawFunds,
  useSendFunds,
} from "@workspace/api-client-react";
import { SymbolPicker } from "@/components/symbol-picker";
import { Settings2 } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Link } from "wouter";
import {
  Activity, Play, TrendingDown, TrendingUp, ArrowDownToLine, Send, AlertCircle
} from "lucide-react";
import { Skeleton } from "@/components/ui/skeleton";
import { Badge } from "@/components/ui/badge";
import { useToast } from "@/hooks/use-toast";
import { useState } from "react";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

function formatCurrency(value: number) {
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(value);
}

function formatPercent(value: number) {
  return new Intl.NumberFormat("en-US", { style: "percent", minimumFractionDigits: 2 }).format(value / 100);
}

type ModalType = "withdraw" | "send" | null;

export default function Dashboard() {
  const { toast } = useToast();
  const { data: portfolio, isLoading: portfolioLoading } = useGetPortfolioOverview({ query: { refetchInterval: 30000 } });
  const { data: watchlist, isLoading: watchlistLoading } = useGetWatchlist({ query: { refetchInterval: 30000 } });
  const { data: config } = useGetAgentConfig();
  const { data: health } = useHealthCheck();

  const runAgent = useRunTradingAgentAll();
  const withdrawFunds = useWithdrawFunds();
  const sendFunds = useSendFunds();

  const [pickerOpen, setPickerOpen] = useState(false);
  const [modal, setModal] = useState<ModalType>(null);
  const [amount, setAmount] = useState("");
  const [toAddress, setToAddress] = useState("");

  const selectedSymbols = watchlist?.map(w => w.symbol) ?? [];

  const handleRunAgent = () => {
    runAgent.mutate(undefined, {
      onSuccess: (result) => {
        const summary = result.trades.map(t => `${t.symbol}: ${t.action}`).join(" · ");
        toast({
          title: `Live Agent Ran on ${result.symbols.length} asset${result.symbols.length > 1 ? "s" : ""}`,
          description: `${result.executed} executed${result.executed > 0 ? " — " : ""}${summary}`,
        });
      },
      onError: () => {
        toast({ title: "Execution Failed", description: "Failed to run the trading agent.", variant: "destructive" });
      },
    });
  };

  const handleWithdraw = () => {
    const amt = parseFloat(amount);
    if (!amt || amt <= 0) return;
    withdrawFunds.mutate({ data: { amount: amt, mode: "live" } }, {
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
    sendFunds.mutate({ data: { amount: amt, mode: "live", toAddress } }, {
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
            onClick={handleRunAgent}
            disabled={runAgent.isPending || selectedSymbols.length === 0}
            className="bg-sky-500 text-white hover:bg-sky-600"
          >
            {runAgent.isPending ? <Activity className="w-4 h-4 mr-2 animate-spin" /> : <Play className="w-4 h-4 mr-2 fill-current" />}
            Run Agent ({selectedSymbols.length})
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
                <div className="text-xs text-muted-foreground mt-1">Across {portfolio?.totalTrades || 0} trades</div>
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
      <div className="flex items-center justify-between mt-8 mb-4">
        <h2 className="text-xl font-bold tracking-tight">
          Market Assets <span className="text-sm font-normal text-muted-foreground">({selectedSymbols.length}/5)</span>
        </h2>
        <Button
          variant="outline"
          size="sm"
          className="border-sky-400/30 text-sky-300 hover:bg-sky-400/10 hover:text-sky-200"
          onClick={() => setPickerOpen(true)}
        >
          <Settings2 className="w-4 h-4 mr-1.5" />
          Manage Assets
        </Button>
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
      <SymbolPicker
        open={pickerOpen}
        onOpenChange={setPickerOpen}
        initialSelected={selectedSymbols}
        accent="sky"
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
              <Label>Amount (USD)</Label>
              <Input type="number" placeholder="0.00" value={amount} onChange={(e) => setAmount(e.target.value)} disabled />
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
              <Label>Amount (USD)</Label>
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
