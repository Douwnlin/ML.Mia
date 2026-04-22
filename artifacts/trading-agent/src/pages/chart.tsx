import { useRoute } from "wouter";
import {
  useGetPriceHistory,
  useGetTradingSignal,
  useGetTechnicalIndicators,
  getGetPriceHistoryQueryKey,
  getGetTradingSignalQueryKey,
  getGetTechnicalIndicatorsQueryKey,
} from "@workspace/api-client-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Skeleton } from "@/components/ui/skeleton";
import { useState } from "react";
import { ComposedChart, Line, Bar, Cell, XAxis, YAxis, CartesianGrid, Tooltip as RechartsTooltip, ResponsiveContainer, Area, ReferenceLine } from "recharts";
import { Activity, BrainCircuit, Target, AlertTriangle } from "lucide-react";
import { useCurrency } from "@/contexts/currency-context";
import { DecisionInspector } from "@/components/decision-inspector";

export default function ChartView() {
  const { format: formatCurrencyGlobal } = useCurrency();
  const [, params] = useRoute("/chart/:symbol");
  const symbol = params?.symbol || "AAPL";
  const [period, setPeriod] = useState<"1d" | "5d" | "1mo" | "3mo">("1mo");

  const { data: priceData, isLoading: priceLoading } = useGetPriceHistory(
    { symbol, period },
    { query: { queryKey: getGetPriceHistoryQueryKey({ symbol, period }), enabled: !!symbol } }
  );

  const { data: signal, isLoading: signalLoading } = useGetTradingSignal(
    { symbol },
    { query: { queryKey: getGetTradingSignalQueryKey({ symbol }), enabled: !!symbol, refetchInterval: 2000 } }
  );

  const { data: indicators, isLoading: indicatorsLoading } = useGetTechnicalIndicators(
    { symbol },
    { query: { queryKey: getGetTechnicalIndicatorsQueryKey({ symbol }), enabled: !!symbol } }
  );

  const formatCurrency = (val: number) => formatCurrencyGlobal(val);

  return (
    <div className="space-y-6">
      <div className="flex justify-between items-start">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-3xl font-bold tracking-tight">{symbol}</h1>
            {signal && (
              <Badge className={
                signal.signal === 'BUY' ? 'bg-emerald-500/10 text-emerald-500 hover:bg-emerald-500/20 text-sm py-1' : 
                signal.signal === 'SELL' ? 'bg-red-500/10 text-red-500 hover:bg-red-500/20 text-sm py-1' : 
                'bg-amber-500/10 text-amber-500 hover:bg-amber-500/20 text-sm py-1'
              }>
                {signal.signal} SIGNAL
              </Badge>
            )}
          </div>
          <p className="text-muted-foreground mt-1">Deep analysis and technical indicators</p>
        </div>
        
        <Tabs value={period} onValueChange={(v) => setPeriod(v as any)}>
          <TabsList className="bg-card border border-border">
            <TabsTrigger value="1d">1D</TabsTrigger>
            <TabsTrigger value="5d">5D</TabsTrigger>
            <TabsTrigger value="1mo">1M</TabsTrigger>
            <TabsTrigger value="3mo">3M</TabsTrigger>
          </TabsList>
        </Tabs>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-4 gap-6">
        <div className="lg:col-span-3 space-y-6">
          <Card className="border-border">
            <CardHeader className="pb-2">
              <CardTitle className="text-sm font-medium">Price Action & Moving Averages</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="h-[400px] w-full">
                {priceLoading ? <Skeleton className="h-full w-full" /> : (
                  <ResponsiveContainer width="100%" height="100%">
                    <ComposedChart data={priceData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#333" vertical={false} />
                      <XAxis dataKey="date" stroke="#888" tickFormatter={(val) => val.split('T')[0]} minTickGap={30} />
                      <YAxis stroke="#888" domain={['auto', 'auto']} tickFormatter={formatCurrency} />
                      <RechartsTooltip 
                        contentStyle={{ backgroundColor: '#111', border: '1px solid #333', borderRadius: '6px' }}
                        itemStyle={{ color: '#fff' }}
                      />
                      <Area type="monotone" dataKey="close" fill="#2563eb10" stroke="none" />
                      <Line type="monotone" dataKey="close" stroke="#3b82f6" strokeWidth={2} dot={false} />
                      <Line type="monotone" dataKey="sma20" stroke="#f59e0b" strokeWidth={1} dot={false} strokeDasharray="4 4" />
                      <Line type="monotone" dataKey="sma50" stroke="#ec4899" strokeWidth={1} dot={false} strokeDasharray="4 4" />
                      <Line type="monotone" dataKey="bollingerUpper" stroke="#64748b" strokeWidth={1} dot={false} opacity={0.5} />
                      <Line type="monotone" dataKey="bollingerLower" stroke="#64748b" strokeWidth={1} dot={false} opacity={0.5} />
                    </ComposedChart>
                  </ResponsiveContainer>
                )}
              </div>
            </CardContent>
          </Card>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm font-medium">RSI (14)</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="h-[150px] w-full">
                  {priceLoading ? <Skeleton className="h-full w-full" /> : (
                    <ResponsiveContainer width="100%" height="100%">
                      <ComposedChart data={priceData}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#333" vertical={false} />
                        <XAxis dataKey="date" hide />
                        <YAxis stroke="#888" domain={[0, 100]} ticks={[30, 70]} />
                        <RechartsTooltip contentStyle={{ backgroundColor: '#111', border: '1px solid #333' }} />
                        <ReferenceLine y={70} stroke="#ef4444" strokeDasharray="3 3" />
                        <ReferenceLine y={30} stroke="#10b981" strokeDasharray="3 3" />
                        <Line type="monotone" dataKey="rsi" stroke="#a855f7" strokeWidth={2} dot={false} />
                      </ComposedChart>
                    </ResponsiveContainer>
                  )}
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm font-medium">MACD</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="h-[150px] w-full">
                  {priceLoading ? <Skeleton className="h-full w-full" /> : (
                    <ResponsiveContainer width="100%" height="100%">
                      <ComposedChart data={priceData}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#333" vertical={false} />
                        <XAxis dataKey="date" hide />
                        <YAxis stroke="#888" />
                        <RechartsTooltip contentStyle={{ backgroundColor: '#111', border: '1px solid #333' }} />
                        <Bar dataKey={(d: { macd?: number; macdSignal?: number }) => (d.macd || 0) - (d.macdSignal || 0)}>
                          {(priceData ?? []).map((d, i) => (
                            <Cell key={i} fill={((d.macd || 0) - (d.macdSignal || 0)) >= 0 ? '#10b981' : '#ef4444'} />
                          ))}
                        </Bar>
                        <Line type="monotone" dataKey="macd" stroke="#3b82f6" strokeWidth={1} dot={false} />
                        <Line type="monotone" dataKey="macdSignal" stroke="#f59e0b" strokeWidth={1} dot={false} />
                      </ComposedChart>
                    </ResponsiveContainer>
                  )}
                </div>
              </CardContent>
            </Card>
          </div>
        </div>

        <div className="space-y-6">
          <DecisionInspector symbol={symbol} />

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <BrainCircuit className="w-5 h-5 text-primary" />
                Agent Analysis
              </CardTitle>
            </CardHeader>
            <CardContent>
              {signalLoading ? <Skeleton className="h-48 w-full" /> : signal ? (
                <div className="space-y-6">
                  <div>
                    <div className="flex justify-between items-end mb-2">
                      <span className="text-sm font-medium">Confidence Score</span>
                      <span className="text-xl font-bold">{Math.round(signal.confidence * 100)}%</span>
                    </div>
                    <Progress value={signal.confidence * 100} className="h-2" indicatorColor={
                      signal.signal === 'BUY' ? 'bg-emerald-500' : 
                      signal.signal === 'SELL' ? 'bg-red-500' : 'bg-amber-500'
                    } />
                  </div>

                  <div>
                    <h4 className="text-sm font-medium mb-3 flex items-center gap-2">
                      <Target className="w-4 h-4 text-muted-foreground" />
                      Reasoning
                    </h4>
                    <ul className="space-y-3">
                      {signal.reasoning.map((reason: string, i: number) => (
                        <li key={i} className="text-sm text-muted-foreground bg-secondary/50 p-3 rounded-md border border-border/50">
                          {reason}
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>
              ) : (
                <div className="text-sm text-muted-foreground">No active signal available.</div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Activity className="w-5 h-5 text-primary" />
                Current Indicators
              </CardTitle>
            </CardHeader>
            <CardContent>
              {indicatorsLoading ? <Skeleton className="h-48 w-full" /> : indicators ? (
                <div className="space-y-4 font-mono text-sm">
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">RSI (14)</span>
                    <span className={indicators.rsi && indicators.rsi > 70 ? 'text-red-500' : indicators.rsi && indicators.rsi < 30 ? 'text-emerald-500' : ''}>
                      {indicators.rsi?.toFixed(2)}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">MACD</span>
                    <span>{indicators.macd?.toFixed(3)}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">SMA (20)</span>
                    <span>{indicators.sma20?.toFixed(2)}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">SMA (50)</span>
                    <span>{indicators.sma50?.toFixed(2)}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">Bollinger Upper</span>
                    <span>{indicators.bollingerUpper?.toFixed(2)}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">Bollinger Lower</span>
                    <span>{indicators.bollingerLower?.toFixed(2)}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">ATR</span>
                    <span>{indicators.atr?.toFixed(3)}</span>
                  </div>
                </div>
              ) : null}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
