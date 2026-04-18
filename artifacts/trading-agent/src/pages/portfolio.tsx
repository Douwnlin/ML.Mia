import { useState } from "react";
import { useGetPortfolioOverview, useGetPositions, useGetPerformanceHistory } from "@workspace/api-client-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Skeleton } from "@/components/ui/skeleton";
import { Button } from "@/components/ui/button";
import { TrendingDown } from "lucide-react";
import { AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip as RechartsTooltip, ResponsiveContainer, Line } from "recharts";
import { SellDialog, type SellTarget } from "@/components/sell-dialog";

function formatCurrency(value: number) {
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(value);
}

function formatPercent(value: number) {
  return new Intl.NumberFormat("en-US", { style: "percent", minimumFractionDigits: 2 }).format(value / 100);
}

export default function Portfolio() {
  const { data: overview, isLoading: overviewLoading } = useGetPortfolioOverview();
  const { data: positions, isLoading: positionsLoading } = useGetPositions();
  const { data: performance, isLoading: performanceLoading } = useGetPerformanceHistory();
  const [sellOpen, setSellOpen] = useState(false);
  const [sellTarget, setSellTarget] = useState<SellTarget | null>(null);

  const openSell = (pos: { symbol: string; quantity: number; avgCost: number; currentPrice: number }) => {
    setSellTarget({ symbol: pos.symbol, quantity: pos.quantity, avgCost: pos.avgCost, currentPrice: pos.currentPrice });
    setSellOpen(true);
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Portfolio</h1>
        <p className="text-muted-foreground mt-1">Performance tracking and current holdings</p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Equity Curve</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="h-[350px] w-full">
              {performanceLoading ? <Skeleton className="h-full w-full" /> : (
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={performance}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#333" vertical={false} />
                    <XAxis dataKey="date" stroke="#888" tickFormatter={(val) => val.split('T')[0]} minTickGap={30} />
                    <YAxis stroke="#888" domain={['auto', 'auto']} tickFormatter={(val) => `$${(val/1000).toFixed(0)}k`} />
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
        </div>
      </div>

      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <CardTitle>Current Holdings</CardTitle>
            <Button
              size="sm"
              variant="outline"
              disabled={!positions || positions.length === 0}
              onClick={() => { setSellTarget(null); setSellOpen(true); }}
            >
              <TrendingDown className="w-3.5 h-3.5 mr-1" />
              Sell Holding
            </Button>
          </div>
        </CardHeader>
        <CardContent>
          {positionsLoading ? (
            <div className="space-y-4">
              {Array(3).fill(0).map((_, i) => <Skeleton key={i} className="h-12 w-full" />)}
            </div>
          ) : positions && positions.length > 0 ? (
            <div className="rounded-md border border-border">
              <Table>
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead>Symbol</TableHead>
                    <TableHead className="text-right">Quantity</TableHead>
                    <TableHead className="text-right">Avg Cost</TableHead>
                    <TableHead className="text-right">Current Price</TableHead>
                    <TableHead className="text-right">Market Value</TableHead>
                    <TableHead className="text-right">Unrealized PnL</TableHead>
                    <TableHead className="text-right">Action</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {positions.map((pos) => (
                    <TableRow key={pos.id}>
                      <TableCell className="font-bold">{pos.symbol}</TableCell>
                      <TableCell className="text-right font-mono">{pos.quantity}</TableCell>
                      <TableCell className="text-right font-mono">{formatCurrency(pos.avgCost)}</TableCell>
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
                        <Button size="sm" variant="outline" onClick={() => openSell(pos)}>
                          <TrendingDown className="w-3.5 h-3.5 mr-1" />
                          Sell
                        </Button>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          ) : (
            <div className="text-center py-10 text-muted-foreground">
              No open positions.
            </div>
          )}
        </CardContent>
      </Card>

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
    </div>
  );
}
