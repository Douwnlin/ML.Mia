import { useGetAgentConfig, useUpdateAgentConfig, useGetSystemHealth, getGetAgentConfigQueryKey, getGetSystemHealthQueryKey, type AgentConfig, type UpdateAgentConfigBody } from "@workspace/api-client-react";
import { useQueryClient } from "@tanstack/react-query";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Label } from "@/components/ui/label";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import { Input } from "@/components/ui/input";
import { useToast } from "@/hooks/use-toast";
import { Skeleton } from "@/components/ui/skeleton";
import { Save, ExternalLink, AlertCircle, CheckCircle2, RefreshCw, Activity, Wifi, WifiOff, AlertTriangle, Link2, Lock } from "lucide-react";
import { useState, useEffect } from "react";

type StatusLevel = "online" | "offline" | "degraded" | "unknown";

function StatusIcon({ status }: { status: StatusLevel }) {
  if (status === "online") return <Wifi className="w-4 h-4 text-emerald-400" />;
  if (status === "offline") return <WifiOff className="w-4 h-4 text-red-400" />;
  if (status === "degraded") return <AlertTriangle className="w-4 h-4 text-amber-400" />;
  return <Activity className="w-4 h-4 text-slate-400" />;
}

function StatusBadge({ status }: { status: StatusLevel }) {
  const styles: Record<StatusLevel, string> = {
    online: "bg-emerald-500/10 text-emerald-400 border-emerald-500/20",
    offline: "bg-red-500/10 text-red-400 border-red-500/20",
    degraded: "bg-amber-500/10 text-amber-400 border-amber-500/20",
    unknown: "bg-slate-500/10 text-slate-400 border-slate-500/20",
  };
  return (
    <span className={`text-xs font-mono font-semibold px-2 py-0.5 rounded border uppercase tracking-wider ${styles[status]}`}>
      {status}
    </span>
  );
}

export default function Config() {
  const { toast } = useToast();
  const qc = useQueryClient();
  const { data: config, isLoading } = useGetAgentConfig();
  const updateConfig = useUpdateAgentConfig();
  const invalidateConfig = () => qc.invalidateQueries({ queryKey: getGetAgentConfigQueryKey() });
  const { data: systemHealth, isLoading: healthLoading, refetch: refetchHealth, isFetching: healthFetching } =
    useGetSystemHealth({ query: { queryKey: getGetSystemHealthQueryKey(), refetchInterval: 5000 } });

  const [formData, setFormData] = useState<AgentConfig | null>(null);
  const [coinbaseKey, setCoinbaseKey] = useState("");
  const [coinbaseSecret, setCoinbaseSecret] = useState("");
  const [coinbaseSaving, setCoinbaseSaving] = useState(false);

  useEffect(() => {
    if (config) {
      setFormData(config);
    }
  }, [config]);

  const handleSaveCoinbase = () => {
    setCoinbaseSaving(true);
    updateConfig.mutate(
      { data: { coinbaseApiKey: coinbaseKey || null, coinbaseApiSecret: coinbaseSecret || null } },
      {
        onSuccess: () => {
          toast({ title: "Coinbase Credentials Saved", description: "Your API key and secret have been stored." });
          setCoinbaseKey("");
          setCoinbaseSecret("");
          setCoinbaseSaving(false);
          invalidateConfig();
        },
        onError: () => {
          toast({ title: "Save Failed", description: "Could not save Coinbase credentials.", variant: "destructive" });
          setCoinbaseSaving(false);
        },
      }
    );
  };

  const handleDisconnectCoinbase = () => {
    updateConfig.mutate(
      { data: { coinbaseApiKey: null, coinbaseApiSecret: null } },
      {
        onSuccess: () => {
          toast({ title: "Coinbase Disconnected", description: "Credentials have been removed." });
          invalidateConfig();
        },
      }
    );
  };

  const handleSave = () => {
    if (!formData) return;
    
    updateConfig.mutate({ data: formData }, {
      onSuccess: () => {
        toast({
          title: "Configuration Saved",
          description: "Agent parameters have been updated successfully.",
        });
        invalidateConfig();
      },
      onError: () => {
        toast({
          title: "Save Failed",
          description: "Could not update agent configuration.",
          variant: "destructive"
        });
      }
    });
  };

  if (isLoading || !formData) {
    return <div className="p-6 space-y-4"><Skeleton className="h-10 w-48" /><Skeleton className="h-[400px] w-full max-w-2xl" /></div>;
  }

  return (
    <div className="space-y-6 max-w-3xl">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Agent Configuration</h1>
        <p className="text-muted-foreground mt-1">Tune strategy parameters and risk limits</p>
      </div>

      <Card>
        <CardHeader>
          <div className="flex justify-between items-center">
            <div>
              <CardTitle>Trading Engine Status</CardTitle>
              <CardDescription>Enable or disable autonomous trading</CardDescription>
            </div>
            <div className="flex items-center gap-3">
              <span className={`text-sm font-medium ${formData.enabled ? 'text-emerald-500' : 'text-muted-foreground'}`}>
                {formData.enabled ? 'ACTIVE' : 'PAUSED'}
              </span>
              <Switch 
                checked={formData.enabled}
                onCheckedChange={(v) => setFormData({ ...formData, enabled: v })}
                className="data-[state=checked]:bg-emerald-500"
              />
            </div>
          </div>
        </CardHeader>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Strategy & Risk</CardTitle>
        </CardHeader>
        <CardContent className="space-y-8">
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-8">
              <div className="space-y-2">
                <Label>Primary Strategy</Label>
                <Select value={formData.strategy} onValueChange={(v) => setFormData({ ...formData, strategy: v as AgentConfig["strategy"] })}>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="auto">Auto (Best Performer)</SelectItem>
                    <SelectItem value="momentum">Momentum</SelectItem>
                    <SelectItem value="mean_reversion">Mean Reversion</SelectItem>
                    <SelectItem value="trend_following">Trend Following</SelectItem>
                    <SelectItem value="breakout">Breakout</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-2">
                <Label>Risk Tolerance</Label>
                <Select value={formData.riskTolerance} onValueChange={(v) => setFormData({ ...formData, riskTolerance: v as AgentConfig["riskTolerance"] })}>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="auto">Auto (Agent regulates)</SelectItem>
                    <SelectItem value="low">Low (Capital Preservation)</SelectItem>
                    <SelectItem value="medium">Medium (Balanced)</SelectItem>
                    <SelectItem value="high">High (Aggressive Growth)</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>

            <div className="space-y-3 pt-4 border rounded-lg p-4 bg-card/50">
              <div className="flex items-center justify-between">
                <div>
                  <Label className="text-base">Self-learning master switch</Label>
                  <p className="text-xs text-muted-foreground mt-1">
                    When OFF, the optimizer falls back to the fixed grade table and stops auto-tuning. Audit log keeps recording but no new learned parameters are applied.
                  </p>
                </div>
                <Switch
                  checked={formData.learningEnabled !== false}
                  onCheckedChange={(v) => setFormData({ ...formData, learningEnabled: v })}
                  className="data-[state=checked]:bg-emerald-500"
                  data-testid="switch-learning-enabled"
                />
              </div>
              <div className={`pt-2 ${formData.learningEnabled === false ? "opacity-50 pointer-events-none" : ""}`}>
                <div className="flex justify-between mb-2">
                  <Label>Learning aggressiveness</Label>
                  <span className="text-sm font-mono text-muted-foreground">{Math.round((formData.learningAggressiveness ?? 0.5) * 100)}%</span>
                </div>
                <Slider
                  value={[(formData.learningAggressiveness ?? 0.5) * 100]}
                  min={0} max={100} step={5}
                  onValueChange={([v]) => setFormData({ ...formData, learningAggressiveness: v / 100 })}
                  disabled={formData.learningEnabled === false}
                />
                <p className="text-xs text-muted-foreground mt-2">
                  Lower = smaller, slower parameter steps (safer). Higher = larger, faster steps (more adaptive). Used as a multiplier on future auto-tuning step sizes.
                </p>
              </div>
            </div>

            <div className="space-y-3 pt-4">
              <div className="flex items-center justify-between">
                <div>
                  <Label>Adaptive TP/SL (MIA grade-driven)</Label>
                  <p className="text-xs text-muted-foreground mt-1">
                    When ON, each new BUY (live <em>and</em> paper/sim) uses TP/SL chosen from MIA's trade grade and
                    learned from past trade outcomes per (grade × regime) — fallback table: A+: 2.5%/1.1% &middot; A: 1.75%/1.0% &middot; B: 1.0%/0.8%.
                    Manual sliders below are ignored for new positions.
                  </p>
                </div>
                <Switch
                  checked={!!formData.adaptiveTpSl}
                  onCheckedChange={(v) => setFormData({ ...formData, adaptiveTpSl: v })}
                  className="data-[state=checked]:bg-emerald-500"
                />
              </div>
            </div>

            <div className={`grid grid-cols-2 gap-8 pt-4 ${formData.adaptiveTpSl ? "opacity-50 pointer-events-none" : ""}`}>
              <div className="space-y-4">
                <div className="flex justify-between">
                  <Label>Stop Loss {formData.adaptiveTpSl && <span className="text-xs text-muted-foreground">(adaptive)</span>}</Label>
                  <span className="text-sm font-mono text-muted-foreground">{formData.stopLossPercent}%</span>
                </div>
                <Slider 
                  value={[formData.stopLossPercent]} 
                  min={0.5} max={20} step={0.5}
                  onValueChange={([v]) => setFormData({ ...formData, stopLossPercent: v })}
                  disabled={!!formData.adaptiveTpSl}
                />
              </div>
              <div className="space-y-4">
                <div className="flex justify-between">
                  <Label>Take Profit {formData.adaptiveTpSl && <span className="text-xs text-muted-foreground">(adaptive)</span>}</Label>
                  <span className="text-sm font-mono text-muted-foreground">{formData.takeProfitPercent.toFixed(1)}%</span>
                </div>
                <Slider 
                  value={[formData.takeProfitPercent]} 
                  min={0.1} max={50} step={0.1}
                  onValueChange={([v]) => setFormData({ ...formData, takeProfitPercent: Math.round(v * 10) / 10 })}
                  disabled={!!formData.adaptiveTpSl}
                />
              </div>
            </div>
            
            <div className="space-y-4 pt-4">
              <div className="flex justify-between">
                <Label>Max Position Size (% of portfolio)</Label>
                <span className="text-sm font-mono text-muted-foreground">{formData.maxPositionSize}%</span>
              </div>
              <Slider 
                value={[formData.maxPositionSize]} 
                min={1} max={100} step={1}
                onValueChange={([v]) => setFormData({ ...formData, maxPositionSize: v })}
              />
            </div>

            <div className="space-y-4 pt-6 border rounded-lg p-4 bg-card/50">
              <div>
                <Label className="text-base">Confidence Gates (BUY threshold)</Label>
                <p className="text-xs text-muted-foreground mt-1">
                  Minimum brain-confidence required before MIA places a BUY in each mode. 0 = no gate (every signal trades). Higher = MIA must be more sure. The auto-config tuner can adjust these automatically; setting them here marks them as user-overridden until you clear it on the Self-Learning page.
                </p>
              </div>
              <div className="grid grid-cols-2 gap-8">
                <div className="space-y-3">
                  <div className="flex justify-between">
                    <Label>Paper mode min confidence</Label>
                    <span className="text-sm font-mono text-muted-foreground">{Math.round((formData.minConfidenceToBuyPaper ?? 0) * 100)}%</span>
                  </div>
                  <Slider
                    value={[(formData.minConfidenceToBuyPaper ?? 0) * 100]}
                    min={0} max={95} step={1}
                    onValueChange={([v]) => setFormData({ ...formData, minConfidenceToBuyPaper: v / 100 })}
                    data-testid="slider-min-conf-paper"
                  />
                </div>
                <div className="space-y-3">
                  <div className="flex justify-between">
                    <Label>Live mode min confidence</Label>
                    <span className="text-sm font-mono text-muted-foreground">{Math.round((formData.minConfidenceToBuyLive ?? 0) * 100)}%</span>
                  </div>
                  <Slider
                    value={[(formData.minConfidenceToBuyLive ?? 0) * 100]}
                    min={0} max={95} step={1}
                    onValueChange={([v]) => setFormData({ ...formData, minConfidenceToBuyLive: v / 100 })}
                    data-testid="slider-min-conf-live"
                  />
                </div>
              </div>
            </div>

            <div className="space-y-4 pt-4 border rounded-lg p-4 bg-card/50">
              <div className="flex items-center justify-between">
                <div>
                  <Label className="text-base">AI auto-config (autonomous tuning)</Label>
                  <p className="text-xs text-muted-foreground mt-1">
                    When ON, MIA periodically reviews recent performance and adjusts the confidence gates above. It rolls back any change that doesn't improve expectancy. Aggressiveness scales the size of each step.
                  </p>
                </div>
                <Switch
                  checked={!!formData.autoConfigEnabled}
                  onCheckedChange={(v) => setFormData({ ...formData, autoConfigEnabled: v })}
                  className="data-[state=checked]:bg-emerald-500"
                  data-testid="switch-auto-config"
                />
              </div>
              <div className={`pt-2 ${formData.autoConfigEnabled ? "" : "opacity-50 pointer-events-none"}`}>
                <div className="flex justify-between mb-2">
                  <Label>Auto-config aggressiveness</Label>
                  <span className="text-sm font-mono text-muted-foreground">{Math.round((formData.autoConfigAggressiveness ?? 0.3) * 100)}%</span>
                </div>
                <Slider
                  value={[(formData.autoConfigAggressiveness ?? 0.3) * 100]}
                  min={0} max={100} step={5}
                  onValueChange={([v]) => setFormData({ ...formData, autoConfigAggressiveness: v / 100 })}
                  disabled={!formData.autoConfigEnabled}
                  data-testid="slider-auto-config-aggr"
                />
              </div>
            </div>

            <div className="space-y-3 pt-4">
              <div className="flex items-center justify-between">
                <Label>Trade Size (% of Total Portfolio Value)</Label>
                {formData.tradeSizePercent && formData.tradeSizePercent > 0 ? (
                  <span className="text-xs font-mono font-semibold px-2 py-0.5 rounded border uppercase tracking-wider bg-emerald-500/10 text-emerald-400 border-emerald-500/20">
                    {formData.tradeSizePercent}% of total
                  </span>
                ) : (
                  <span className="text-xs font-mono font-semibold px-2 py-0.5 rounded border uppercase tracking-wider bg-slate-500/10 text-slate-400 border-slate-500/20">
                    Auto (confidence × max position)
                  </span>
                )}
              </div>
              <Slider
                value={[formData.tradeSizePercent ?? 0]}
                min={0}
                max={100}
                step={1}
                onValueChange={([v]) =>
                  setFormData({ ...formData, tradeSizePercent: v === 0 ? null : v, tradeSizeUsd: null })
                }
              />
              <div className="flex items-center gap-2">
                <Input
                  type="number"
                  min={0}
                  max={100}
                  step="0.5"
                  className="w-28"
                  placeholder="0"
                  value={formData.tradeSizePercent ?? ""}
                  onChange={(e) => {
                    const v = e.target.value;
                    const n = v === "" ? null : Math.max(0, Math.min(100, Number(v)));
                    setFormData({ ...formData, tradeSizePercent: n, tradeSizeUsd: null });
                  }}
                />
                <span className="text-sm text-muted-foreground">%</span>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="ml-auto text-xs"
                  onClick={() => setFormData({ ...formData, tradeSizePercent: null, tradeSizeUsd: null })}
                >
                  Clear (use auto sizing)
                </Button>
              </div>
              <p className="text-xs text-muted-foreground">
                Each BUY spends this percentage of the current total portfolio value (cash + open positions + secured earnings).
                Applies to both live and paper modes. Set to 0 (or clear) to fall back to confidence-based sizing.
              </p>
            </div>

            <div className="space-y-2 pt-4 w-1/2 pr-4">
              <Label>Rebalance Interval</Label>
              <Select value={formData.rebalanceInterval} onValueChange={(v) => setFormData({ ...formData, rebalanceInterval: v as AgentConfig["rebalanceInterval"] })}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="1m">1 Minute</SelectItem>
                  <SelectItem value="5m">5 Minutes</SelectItem>
                  <SelectItem value="15m">15 Minutes</SelectItem>
                  <SelectItem value="1h">1 Hour</SelectItem>
                  <SelectItem value="1d">Daily</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-3 pt-4">
              <div className="flex items-center justify-between">
                <Label>Trade Execution Timing</Label>
                {(formData.executionTiming ?? "auto") === "auto" && (
                  <span className="text-xs font-mono font-semibold px-2 py-0.5 rounded border uppercase tracking-wider bg-primary/10 text-primary border-primary/20">
                    Self-adjusting
                  </span>
                )}
              </div>
              <div className="grid grid-cols-4 gap-2">
                {(["2s", "5s", "15s", "1m", "5m", "15m", "auto"] as const).map((opt) => {
                  const active = (formData.executionTiming ?? "auto") === opt;
                  return (
                    <Button
                      key={opt}
                      type="button"
                      variant={active ? "default" : "outline"}
                      onClick={() => setFormData({ ...formData, executionTiming: opt })}
                      className={active ? "" : "hover:bg-muted"}
                    >
                      {opt === "auto" ? "Auto" : opt}
                    </Button>
                  );
                })}
              </div>
              <p className="text-xs text-muted-foreground">
                {(formData.executionTiming ?? "auto") === "auto"
                  ? "Auto adapts execution cadence in real time using market data, brain decisions, and risk evaluation."
                  : `Agent executes trade decisions every ${formData.executionTiming}.`}
              </p>
            </div>
          </div>
          
          <div className="pt-6 border-t border-border flex justify-end">
            <Button 
              onClick={handleSave} 
              disabled={updateConfig.isPending}
            >
              {updateConfig.isPending ? <div className="w-4 h-4 mr-2 border-2 border-t-transparent border-white rounded-full animate-spin" /> : <Save className="w-4 h-4 mr-2" />}
              Save Configuration
            </Button>
          </div>
        </CardContent>
      </Card>

      <Card className="border-cyan-500/30">
        <CardHeader>
          <div className="flex items-center gap-2">
            <ExternalLink className="w-4 h-4 text-cyan-400" />
            <CardTitle>External ML Model</CardTitle>
          </div>
          <CardDescription>
            Connect your own model via HTTP. When set, this overrides the built-in strategy for all signal and trade decisions.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="space-y-2">
            <Label>Model Endpoint URL</Label>
            <Input
              placeholder="http://localhost:8000/predict"
              value={formData.externalModelUrl ?? ""}
              onChange={(e) => setFormData({ ...formData, externalModelUrl: e.target.value || null })}
              className="font-mono text-sm"
            />
            <p className="text-xs text-muted-foreground">
              Your server will receive a POST request with <code className="text-cyan-400">{"{ symbol, price, indicators }"}</code> and must return <code className="text-cyan-400">{"{ signal: \"BUY\"|\"SELL\"|\"HOLD\", confidence: 0-1, reasoning: string[] }"}</code>
            </p>
          </div>

          {formData.externalModelUrl ? (
            <div className="flex items-center gap-2 text-sm text-emerald-400 bg-emerald-500/10 border border-emerald-500/20 rounded-md px-3 py-2">
              <CheckCircle2 className="w-4 h-4" />
              External model active — built-in strategy is overridden
            </div>
          ) : (
            <div className="flex items-center gap-2 text-sm text-muted-foreground bg-muted/30 border border-border rounded-md px-3 py-2">
              <AlertCircle className="w-4 h-4" />
              No external model configured — using built-in strategy
            </div>
          )}

          <div className="pt-2 flex justify-end">
            <Button onClick={handleSave} disabled={updateConfig.isPending} variant="outline">
              {updateConfig.isPending ? <div className="w-4 h-4 mr-2 border-2 border-t-transparent rounded-full animate-spin" /> : <Save className="w-4 h-4 mr-2" />}
              Save
            </Button>
          </div>
        </CardContent>
      </Card>

      {/* Coinbase Integration */}
      <Card className="border-orange-500/30">
        <CardHeader>
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Link2 className="w-4 h-4 text-orange-400" />
              <CardTitle>Coinbase Integration</CardTitle>
              {config?.coinbaseConnected ? (
                <span className="text-xs font-mono font-semibold px-2 py-0.5 rounded border uppercase tracking-wider bg-emerald-500/10 text-emerald-400 border-emerald-500/20">
                  Connected
                </span>
              ) : (
                <span className="text-xs font-mono font-semibold px-2 py-0.5 rounded border uppercase tracking-wider bg-slate-500/10 text-slate-400 border-slate-500/20">
                  Not Connected
                </span>
              )}
            </div>
            {config?.coinbaseConnected && (
              <Button variant="ghost" size="sm" className="text-red-400 hover:text-red-300 hover:bg-red-500/10 h-7 px-2 text-xs" onClick={handleDisconnectCoinbase}>
                Disconnect
              </Button>
            )}
          </div>
          <CardDescription>
            Connect your Coinbase Advanced Trade API credentials to enable real fund withdrawals and transfers from the Dashboard.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {config?.coinbaseConnected ? (
            <div className="space-y-3">
              <div className="flex items-start gap-3 bg-emerald-500/5 border border-emerald-500/20 rounded-lg px-4 py-3 text-sm">
                <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                <div>
                  <p className="font-semibold text-emerald-400">Coinbase account connected</p>
                  <p className="text-muted-foreground mt-0.5">
                    API Key: <span className="font-mono">{config.coinbaseApiKey}</span>
                  </p>
                  <p className="text-muted-foreground">
                    Secret: <span className="font-mono">{config.coinbaseApiSecret}</span>
                  </p>
                </div>
              </div>
              <div className="flex items-start gap-3 bg-amber-500/5 border border-amber-500/20 rounded-lg px-4 py-3 text-sm">
                <AlertCircle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                <p className="text-muted-foreground">
                  Live withdrawal and send execution via Coinbase Advanced Trade API is coming soon. Credentials are stored and ready.
                </p>
              </div>
            </div>
          ) : (
            <div className="space-y-4">
              <div className="flex items-start gap-3 bg-orange-500/5 border border-orange-500/20 rounded-lg px-4 py-3 text-sm">
                <AlertCircle className="w-4 h-4 text-orange-400 shrink-0 mt-0.5" />
                <div>
                  <p className="font-semibold text-orange-400">Credentials required</p>
                  <p className="text-muted-foreground mt-0.5">
                    Generate an API key at{" "}
                    <a href="https://www.coinbase.com/settings/api" target="_blank" rel="noopener noreferrer" className="text-orange-400 underline underline-offset-2">
                      coinbase.com/settings/api
                    </a>{" "}
                    with <strong>wallet:transfers:send</strong> and <strong>wallet:withdrawals:make</strong> permissions.
                  </p>
                </div>
              </div>

              <div className="space-y-3">
                <div className="space-y-1.5">
                  <Label className="flex items-center gap-1.5">
                    <Lock className="w-3 h-3 text-muted-foreground" /> API Key
                  </Label>
                  <Input
                    type="password"
                    placeholder="Paste your Coinbase API key"
                    value={coinbaseKey}
                    onChange={(e) => setCoinbaseKey(e.target.value)}
                    className="font-mono text-sm"
                    autoComplete="off"
                  />
                </div>
                <div className="space-y-1.5">
                  <Label className="flex items-center gap-1.5">
                    <Lock className="w-3 h-3 text-muted-foreground" /> API Secret
                  </Label>
                  <Input
                    type="password"
                    placeholder="Paste your Coinbase API secret"
                    value={coinbaseSecret}
                    onChange={(e) => setCoinbaseSecret(e.target.value)}
                    className="font-mono text-sm"
                    autoComplete="off"
                  />
                </div>
              </div>

              <div className="flex justify-end">
                <Button
                  onClick={handleSaveCoinbase}
                  disabled={coinbaseSaving || !coinbaseKey || !coinbaseSecret}
                  className="bg-orange-600 hover:bg-orange-700 text-white"
                >
                  {coinbaseSaving ? <div className="w-4 h-4 mr-2 border-2 border-t-transparent rounded-full animate-spin" /> : <Link2 className="w-4 h-4 mr-2" />}
                  Connect Coinbase
                </Button>
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      {/* System Health */}
      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Activity className="w-4 h-4 text-primary" />
              <CardTitle>System Health</CardTitle>
              {systemHealth && (
                <span className={`text-xs font-mono font-bold px-2 py-0.5 rounded border uppercase tracking-wider ${
                  systemHealth.overall === "healthy"
                    ? "bg-emerald-500/10 text-emerald-400 border-emerald-500/20"
                    : systemHealth.overall === "degraded"
                    ? "bg-amber-500/10 text-amber-400 border-amber-500/20"
                    : "bg-red-500/10 text-red-400 border-red-500/20"
                }`}>
                  {systemHealth.overall}
                </span>
              )}
            </div>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => refetchHealth()}
              disabled={healthFetching}
              className="h-7 px-2 text-muted-foreground hover:text-foreground"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${healthFetching ? "animate-spin" : ""}`} />
            </Button>
          </div>
          <CardDescription>
            Live status of all ML brain functions — auto-refreshes every 30 seconds
          </CardDescription>
        </CardHeader>
        <CardContent>
          {healthLoading ? (
            <div className="space-y-3">
              {Array.from({ length: 7 }).map((_, i) => (
                <Skeleton key={i} className="h-14 w-full" />
              ))}
            </div>
          ) : systemHealth ? (
            <div className="space-y-2">
              {systemHealth.components.map((component) => (
                <div
                  key={component.name}
                  className={`flex items-start gap-3 px-4 py-3 rounded-lg border transition-colors ${
                    component.status === "online"
                      ? "border-emerald-500/15 bg-emerald-500/5"
                      : component.status === "offline"
                      ? "border-red-500/15 bg-red-500/5"
                      : component.status === "degraded"
                      ? "border-amber-500/15 bg-amber-500/5"
                      : "border-border bg-muted/20"
                  }`}
                >
                  <div className="mt-0.5 shrink-0">
                    <StatusIcon status={component.status as StatusLevel} />
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-sm font-semibold text-foreground">{component.name}</span>
                      <StatusBadge status={component.status as StatusLevel} />
                      {component.latencyMs !== null && component.latencyMs !== undefined && (
                        <span className="text-xs text-muted-foreground font-mono">{component.latencyMs}ms</span>
                      )}
                    </div>
                    {component.detail && (
                      <p className="text-xs text-muted-foreground mt-0.5 leading-relaxed">{component.detail}</p>
                    )}
                  </div>
                </div>
              ))}
              <p className="text-xs text-muted-foreground text-right pt-1">
                Last checked {new Date(systemHealth.checkedAt).toLocaleTimeString()}
              </p>
            </div>
          ) : (
            <div className="flex items-center gap-2 text-sm text-muted-foreground py-4 justify-center">
              <AlertCircle className="w-4 h-4" />
              Could not load system health — check API server
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
