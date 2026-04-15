import { useGetPortfolioOverview, useGetWatchlist, useRunTradingAgent, useGetAgentConfig, useHealthCheck } from "@workspace/api-client-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Link } from "wouter";
import { Activity, Play, TrendingDown, TrendingUp, AlertCircle, Clock, Zap } from "lucide-react";
import { Skeleton } from "@/components/ui/skeleton";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { useToast } from "@/hooks/use-toast";
import { useState } from "react";

function formatCurrency(value: number) {
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(value);
}

function formatPercent(value: number) {
  return new Intl.NumberFormat("en-US", { style: "percent", minimumFractionDigits: 2 }).format(value / 100);
}

export default function Dashboard() {
  const { toast } = useToast();
  const { data: portfolio, isLoading: portfolioLoading } = useGetPortfolioOverview({ query: { refetchInterval: 30000 } });
  const { data: watchlist, isLoading: watchlistLoading } = useGetWatchlist({ query: { refetchInterval: 30000 } });
  const { data: config } = useGetAgentConfig();
  const { data: health } = useHealthCheck();
  
  const runAgent = useRunTradingAgent();
  const [selectedSymbol, setSelectedSymbol] = useState("AAPL");

  const handleRunAgent = () => {
    runAgent.mutate({ data: { symbol: selectedSymbol } }, {
      onSuccess: (result) => {
        toast({
          title: "Agent Execution Complete",
          description: `Action: ${result.action} | Confidence: ${Math.round(result.confidence * 100)}% | Reasoning: ${result.reasoning[0]}`,
          variant: "default",
        });
      },
      onError: () => {
        toast({
          title: "Execution Failed",
          description: "Failed to run the trading agent.",
          variant: "destructive",
        });
      }
    });
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">Trading Overview</h1>
          <p className="text-muted-foreground mt-1">Live market data and agent status</p>
        </div>
        
        <div className="flex items-center gap-4">
          <div className="flex items-center gap-2 bg-card border border-border px-3 py-1.5 rounded-md">
            <span className="text-sm text-muted-foreground">Strategy:</span>
            <span className="text-sm font-semibold capitalize">{config?.strategy.replace('_', ' ') || 'Loading...'}</span>
          </div>
          <div className="flex items-center gap-2 bg-card border border-border px-3 py-1.5 rounded-md">
            <span className="text-sm text-muted-foreground">Engine:</span>
            <div className="flex items-center gap-1.5">
              <div className={`w-2 h-2 rounded-full ${health?.status === 'ok' ? 'bg-emerald-500' : 'bg-red-500'}`} />
              <span className="text-sm font-semibold uppercase">{health?.status || 'Unknown'}</span>
            </div>
          </div>
          <div className="flex items-center gap-2 bg-card border border-border px-3 py-1.5 rounded-md">
             <select 
               className="bg-transparent text-sm border-none outline-none focus:ring-0"
               value={selectedSymbol}
               onChange={(e) => setSelectedSymbol(e.target.value)}
             >
               {watchlist?.map(w => (
                 <option key={w.symbol} value={w.symbol}>{w.symbol}</option>
               ))}
               {!watchlist && <option value="AAPL">AAPL</option>}
             </select>
          </div>
          <Button 
            onClick={handleRunAgent} 
            disabled={runAgent.isPending}
            className="bg-primary text-primary-foreground hover:bg-primary/90"
          >
            {runAgent.isPending ? (
              <Activity className="w-4 h-4 mr-2 animate-spin" />
            ) : (
              <Play className="w-4 h-4 mr-2 fill-current" />
            )}
            Run Agent
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-muted-foreground">Total Value</CardTitle>
          </CardHeader>
          <CardContent>
            {portfolioLoading ? <Skeleton className="h-8 w-32" /> : (
              <>
                <div className="text-2xl font-bold">{formatCurrency(portfolio?.totalValue || 0)}</div>
                <div className="text-xs text-muted-foreground mt-1">
                  Cash: {formatCurrency(portfolio?.cashBalance || 0)}
                </div>
              </>
            )}
          </CardContent>
        </Card>
        
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-muted-foreground">Day PnL</CardTitle>
          </CardHeader>
          <CardContent>
            {portfolioLoading ? <Skeleton className="h-8 w-32" /> : (
              <div className="flex items-end gap-2">
                <div className={`text-2xl font-bold ${(portfolio?.dayPnl || 0) >= 0 ? 'text-emerald-500' : 'text-red-500'}`}>
                  {(portfolio?.dayPnl || 0) >= 0 ? '+' : ''}{formatCurrency(portfolio?.dayPnl || 0)}
                </div>
                <div className={`text-sm mb-1 ${(portfolio?.dayPnlPercent || 0) >= 0 ? 'text-emerald-500' : 'text-red-500'}`}>
                  ({(portfolio?.dayPnlPercent || 0) >= 0 ? '+' : ''}{formatPercent(portfolio?.dayPnlPercent || 0)})
                </div>
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-muted-foreground">Win Rate</CardTitle>
          </CardHeader>
          <CardContent>
            {portfolioLoading ? <Skeleton className="h-8 w-32" /> : (
              <>
                <div className="text-2xl font-bold">{formatPercent(portfolio?.winRate || 0)}</div>
                <div className="text-xs text-muted-foreground mt-1">
                  Across {portfolio?.totalTrades || 0} trades
                </div>
              </>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-muted-foreground">Sharpe Ratio</CardTitle>
          </CardHeader>
          <CardContent>
            {portfolioLoading ? <Skeleton className="h-8 w-32" /> : (
              <>
                <div className="text-2xl font-bold">{portfolio?.sharpeRatio?.toFixed(2) || '0.00'}</div>
                <div className="text-xs text-muted-foreground mt-1 text-red-500">
                  Max DD: {formatPercent(portfolio?.maxDrawdown || 0)}
                </div>
              </>
            )}
          </CardContent>
        </Card>
      </div>

      <h2 className="text-xl font-bold mt-8 mb-4 tracking-tight">Active Signals & Watchlist</h2>
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {watchlistLoading ? (
          Array(3).fill(0).map((_, i) => (
            <Card key={i}><CardContent className="p-6"><Skeleton className="h-24 w-full" /></CardContent></Card>
          ))
        ) : (
          watchlist?.map((item) => (
            <Link key={item.symbol} href={`/chart/${item.symbol}`}>
              <Card className="hover:border-primary/50 transition-colors cursor-pointer group">
                <CardContent className="p-5">
                  <div className="flex justify-between items-start mb-4">
                    <div>
                      <h3 className="font-bold text-lg group-hover:text-primary transition-colors">{item.symbol}</h3>
                      <p className="text-xs text-muted-foreground">{item.name}</p>
                    </div>
                    <Badge variant={
                      item.signal === 'BUY' ? 'default' : 
                      item.signal === 'SELL' ? 'destructive' : 'secondary'
                    } className={
                      item.signal === 'BUY' ? 'bg-emerald-500/10 text-emerald-500 hover:bg-emerald-500/20' : 
                      item.signal === 'SELL' ? 'bg-red-500/10 text-red-500 hover:bg-red-500/20' : 
                      'bg-amber-500/10 text-amber-500 hover:bg-amber-500/20'
                    }>
                      {item.signal}
                    </Badge>
                  </div>
                  
                  <div className="flex justify-between items-end">
                    <div>
                      <div className="text-xl font-mono">{formatCurrency(item.currentPrice)}</div>
                      <div className={`text-xs flex items-center gap-1 font-mono mt-1 ${item.change >= 0 ? 'text-emerald-500' : 'text-red-500'}`}>
                        {item.change >= 0 ? <TrendingUp className="w-3 h-3" /> : <TrendingDown className="w-3 h-3" />}
                        {item.change > 0 ? '+' : ''}{item.change.toFixed(2)} ({item.changePercent > 0 ? '+' : ''}{item.changePercent.toFixed(2)}%)
                      </div>
                    </div>
                  </div>
                </CardContent>
              </Card>
            </Link>
          ))
        )}
      </div>
    </div>
  );
}
