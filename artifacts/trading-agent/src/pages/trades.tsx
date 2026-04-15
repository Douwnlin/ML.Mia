import { useGetTradeHistory } from "@workspace/api-client-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Skeleton } from "@/components/ui/skeleton";
import { format } from "date-fns";

function formatCurrency(value: number) {
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(value);
}

export default function Trades() {
  const { data: trades, isLoading } = useGetTradeHistory({ limit: 100 });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Trade History</h1>
        <p className="text-muted-foreground mt-1">Log of all executed algorithmic trades</p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Execution Log</CardTitle>
        </CardHeader>
        <CardContent>
          {isLoading ? (
            <div className="space-y-4">
              {Array(5).fill(0).map((_, i) => <Skeleton key={i} className="h-12 w-full" />)}
            </div>
          ) : trades && trades.length > 0 ? (
            <div className="rounded-md border border-border">
              <Table>
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead>Time</TableHead>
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
