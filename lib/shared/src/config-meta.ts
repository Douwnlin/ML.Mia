import { z } from "zod";

export type FieldType = "boolean" | "number" | "percent" | "select" | "string";

export interface ConfigFieldMeta {
  key: string;
  label: string;
  description?: string;
  type: FieldType;
  group: string;
  min?: number;
  max?: number;
  step?: number;
  options?: { value: string; label: string }[];
  default?: unknown;
  nullable?: boolean;
  unit?: string;
  displayMultiplier?: number;
  wired?: boolean;
}

export const CONFIG_GROUPS = [
  { key: "engine", label: "Trading Engine", description: "Core engine on/off and primary strategy" },
  { key: "strategy", label: "Strategy & Risk", description: "Strategy selection and risk parameters" },
  { key: "sizing", label: "Position Sizing", description: "Trade size and position limits" },
  { key: "exits", label: "Exits & TP/SL", description: "Stop-loss, take-profit, and adaptive exits" },
  { key: "confidence", label: "Confidence Gates", description: "Minimum confidence thresholds for BUY signals" },
  { key: "learning", label: "Self-Learning", description: "Master learning controls and auto-tuning" },
  { key: "rotation", label: "Asset Rotation", description: "Dynamic asset rotation parameters" },
  { key: "brain", label: "Brain / Runtime Config", description: "External decision config keys sent to the ML brain (not all wired yet)" },
] as const;

export type ConfigGroupKey = (typeof CONFIG_GROUPS)[number]["key"];

export const CONFIG_FIELDS: ConfigFieldMeta[] = [
  {
    key: "enabled",
    label: "Trading Engine Active",
    description: "Enable or disable autonomous trading.",
    type: "boolean",
    group: "engine",
    default: true,
    wired: true,
  },
  {
    key: "strategy",
    label: "Primary Strategy",
    description: "The main strategy the agent uses for signal generation.",
    type: "select",
    group: "strategy",
    options: [
      { value: "auto", label: "Auto (Best Performer)" },
      { value: "momentum", label: "Momentum" },
      { value: "mean_reversion", label: "Mean Reversion" },
      { value: "trend_following", label: "Trend Following" },
      { value: "breakout", label: "Breakout" },
    ],
    default: "momentum",
    wired: true,
  },
  {
    key: "riskTolerance",
    label: "Risk Tolerance",
    description: "Overall risk posture — auto lets the agent regulate based on conditions.",
    type: "select",
    group: "strategy",
    options: [
      { value: "auto", label: "Auto (Agent regulates)" },
      { value: "low", label: "Low (Capital Preservation)" },
      { value: "medium", label: "Medium (Balanced)" },
      { value: "high", label: "High (Aggressive Growth)" },
    ],
    default: "medium",
    wired: true,
  },
  {
    key: "stopLossPercent",
    label: "Stop Loss",
    description: "Maximum loss before a position is automatically closed.",
    type: "percent",
    group: "exits",
    min: 0.5,
    max: 20,
    step: 0.5,
    default: 5,
    unit: "%",
    wired: true,
  },
  {
    key: "takeProfitPercent",
    label: "Take Profit",
    description: "Target gain at which a position is automatically closed.",
    type: "percent",
    group: "exits",
    min: 0.1,
    max: 50,
    step: 0.1,
    default: 15,
    unit: "%",
    wired: true,
  },
  {
    key: "adaptiveTpSl",
    label: "Adaptive TP/SL (Grade-driven)",
    description: "When ON, TP/SL chosen from MIA's trade grade and learned from past outcomes. Manual sliders are ignored.",
    type: "boolean",
    group: "exits",
    default: false,
    wired: true,
  },
  {
    key: "maxPositionSize",
    label: "Max Position Size ($)",
    description: "Maximum dollar amount for a single position.",
    type: "number",
    group: "sizing",
    min: 100,
    max: 100000,
    step: 100,
    default: 10000,
    unit: "$",
    wired: true,
  },
  {
    key: "maxConcurrentTrades",
    label: "Max Concurrent Trades",
    description: "Maximum number of open positions at once.",
    type: "number",
    group: "sizing",
    min: 1,
    max: 6,
    step: 1,
    default: 5,
    wired: true,
  },
  {
    key: "tradeSizePercent",
    label: "Trade Size (% of Portfolio)",
    description: "Each BUY spends this percentage of total portfolio value. Set to 0 or null for confidence-based sizing.",
    type: "number",
    group: "sizing",
    min: 0,
    max: 100,
    step: 1,
    default: null,
    nullable: true,
    unit: "%",
    wired: true,
  },
  {
    key: "minConfidenceToBuyPaper",
    label: "Paper Mode Min Confidence",
    description: "Minimum brain-confidence required before placing a BUY in paper mode. 0 = no gate.",
    type: "percent",
    group: "confidence",
    min: 0,
    max: 0.95,
    step: 0.01,
    default: 0,
    displayMultiplier: 100,
    unit: "%",
    wired: true,
  },
  {
    key: "minConfidenceToBuyLive",
    label: "Live Mode Min Confidence",
    description: "Minimum brain-confidence required before placing a BUY in live mode. 0 = no gate.",
    type: "percent",
    group: "confidence",
    min: 0,
    max: 0.95,
    step: 0.01,
    default: 0,
    displayMultiplier: 100,
    unit: "%",
    wired: true,
  },
  {
    key: "learningEnabled",
    label: "Self-Learning Master Switch",
    description: "When OFF, the optimizer falls back to the fixed grade table and stops auto-tuning.",
    type: "boolean",
    group: "learning",
    default: true,
    wired: true,
  },
  {
    key: "learningAggressiveness",
    label: "Learning Aggressiveness",
    description: "Lower = smaller, slower parameter steps (safer). Higher = larger, faster steps (more adaptive).",
    type: "percent",
    group: "learning",
    min: 0,
    max: 1,
    step: 0.05,
    default: 0.5,
    displayMultiplier: 100,
    unit: "%",
    wired: true,
  },
  {
    key: "autoConfigEnabled",
    label: "AI Auto-Config (Autonomous Tuning)",
    description: "When ON, MIA periodically reviews performance and adjusts confidence gates. Rolls back changes that don't improve expectancy.",
    type: "boolean",
    group: "learning",
    default: false,
    wired: true,
  },
  {
    key: "autoConfigAggressiveness",
    label: "Auto-Config Aggressiveness",
    description: "Scales the size of each auto-tuning step and the speed of the trigger cadence.",
    type: "percent",
    group: "learning",
    min: 0,
    max: 1,
    step: 0.05,
    default: 0.3,
    displayMultiplier: 100,
    unit: "%",
    wired: true,
  },
  {
    key: "rebalanceInterval",
    label: "Rebalance Interval",
    description: "How often the agent re-evaluates positions.",
    type: "select",
    group: "strategy",
    options: [
      { value: "1m", label: "1 Minute" },
      { value: "5m", label: "5 Minutes" },
      { value: "15m", label: "15 Minutes" },
      { value: "1h", label: "1 Hour" },
      { value: "1d", label: "Daily" },
    ],
    default: "1h",
    wired: true,
  },
  {
    key: "executionTiming",
    label: "Trade Execution Timing",
    description: "How frequently the agent executes decisions. Auto adapts in real time.",
    type: "select",
    group: "strategy",
    options: [
      { value: "2s", label: "2s" },
      { value: "5s", label: "5s" },
      { value: "15s", label: "15s" },
      { value: "1m", label: "1m" },
      { value: "5m", label: "5m" },
      { value: "15m", label: "15m" },
      { value: "auto", label: "Auto" },
    ],
    default: "auto",
    wired: true,
  },
  {
    key: "assetRotationEnabled",
    label: "Asset Rotation Enabled",
    description: "Automatically rotate in/out of assets based on performance scoring.",
    type: "boolean",
    group: "rotation",
    default: false,
    wired: true,
  },
  {
    key: "assetRotationAutoSwap",
    label: "Auto Swap",
    description: "Automatically swap underperforming assets for better candidates.",
    type: "boolean",
    group: "rotation",
    default: true,
    wired: true,
  },
  {
    key: "assetRotationMaxActive",
    label: "Max Active Assets",
    description: "Maximum number of actively-traded assets at once.",
    type: "number",
    group: "rotation",
    min: 1,
    max: 50,
    step: 1,
    default: 4,
    wired: true,
  },
  {
    key: "assetRotationCoreSlots",
    label: "Core Slots",
    description: "Number of always-present core asset positions.",
    type: "number",
    group: "rotation",
    min: 1,
    max: 50,
    step: 1,
    default: 3,
    wired: true,
  },
  {
    key: "assetRotationIntervalSec",
    label: "Rotation Interval",
    description: "Seconds between rotation evaluations.",
    type: "number",
    group: "rotation",
    min: 10,
    max: 86400,
    step: 60,
    default: 900,
    unit: "s",
    wired: true,
  },
  {
    key: "assetRotationLossStreak",
    label: "Loss Streak Threshold",
    description: "Number of consecutive losses before an asset is considered for rotation out.",
    type: "number",
    group: "rotation",
    min: 1,
    max: 100,
    step: 1,
    default: 3,
    wired: true,
  },
  {
    key: "assetRotationDrawdownPct",
    label: "Drawdown Threshold",
    description: "Drawdown percentage that triggers rotation consideration.",
    type: "number",
    group: "rotation",
    min: 0,
    max: 100,
    step: 1,
    default: 8,
    unit: "%",
    wired: true,
  },
  {
    key: "assetRotationStickyBonus",
    label: "Sticky Bonus",
    description: "Score bonus for currently-active assets to reduce unnecessary churn.",
    type: "number",
    group: "rotation",
    min: 0,
    max: 1,
    step: 0.05,
    default: 0.1,
    wired: true,
  },
  {
    key: "assetRotationLookbackTrades",
    label: "Lookback Trades",
    description: "Number of historical trades to consider for rotation scoring.",
    type: "number",
    group: "rotation",
    min: 1,
    max: 1000,
    step: 10,
    default: 50,
    wired: true,
  },

  {
    key: "pwin_threshold",
    label: "P(Win) Threshold",
    description: "Minimum predicted probability of winning before allowing a BUY. 0 = disabled.",
    type: "number",
    group: "brain",
    min: 0,
    max: 1,
    step: 0.05,
    default: 0,
    wired: false,
  },
  {
    key: "confidence_threshold",
    label: "Brain Confidence Threshold",
    description: "Minimum overall confidence score from the ML brain.",
    type: "number",
    group: "brain",
    min: 0,
    max: 1,
    step: 0.05,
    default: 0,
    wired: false,
  },
  {
    key: "risk_per_trade_pct",
    label: "Risk Per Trade (%)",
    description: "Maximum risk as a percentage of portfolio per trade.",
    type: "number",
    group: "brain",
    min: 0,
    max: 10,
    step: 0.1,
    default: 1,
    unit: "%",
    wired: false,
  },
  {
    key: "size_multiplier",
    label: "Size Multiplier",
    description: "Multiplier applied to position sizing calculations.",
    type: "number",
    group: "brain",
    min: 0.1,
    max: 5,
    step: 0.1,
    default: 1,
    wired: false,
  },
  {
    key: "trailing_stop_pct",
    label: "Trailing Stop (%)",
    description: "Trailing stop-loss percentage from peak price.",
    type: "number",
    group: "brain",
    min: 0,
    max: 20,
    step: 0.5,
    default: 0,
    unit: "%",
    wired: false,
  },
  {
    key: "tpsl_adaptive_enabled",
    label: "TP/SL Adaptive (Brain)",
    description: "Let the brain dynamically adjust TP/SL targets.",
    type: "boolean",
    group: "brain",
    default: false,
    wired: false,
  },
  {
    key: "trading_enabled",
    label: "Trading Enabled (Brain)",
    description: "Master switch in the brain runtime config.",
    type: "boolean",
    group: "brain",
    default: true,
    wired: false,
  },
  {
    key: "multi_agent_enabled",
    label: "Multi-Agent Mode",
    description: "Enable multi-agent ensemble strategy blending.",
    type: "boolean",
    group: "brain",
    default: false,
    wired: false,
  },
  {
    key: "rl_master_enabled",
    label: "RL Master Enabled",
    description: "Enable reinforcement-learning master policy.",
    type: "boolean",
    group: "brain",
    default: false,
    wired: false,
  },
  {
    key: "rl_exit_enabled",
    label: "RL Exit Enabled",
    description: "Use RL policy for exit decisions.",
    type: "boolean",
    group: "brain",
    default: false,
    wired: false,
  },
  {
    key: "ml_exit_enabled",
    label: "ML Exit Enabled",
    description: "Use ML model for exit decisions.",
    type: "boolean",
    group: "brain",
    default: false,
    wired: false,
  },
  {
    key: "dynamic_strategy_enabled",
    label: "Dynamic Strategy Enabled",
    description: "Dynamically switch strategies based on regime.",
    type: "boolean",
    group: "brain",
    default: false,
    wired: false,
  },
  {
    key: "strategy_blending_enabled",
    label: "Strategy Blending",
    description: "Blend signals from multiple strategies.",
    type: "boolean",
    group: "brain",
    default: false,
    wired: false,
  },
  {
    key: "regime_predict_enabled",
    label: "Regime Prediction",
    description: "Enable regime-prediction Markov model.",
    type: "boolean",
    group: "brain",
    default: false,
    wired: false,
  },
  {
    key: "block_buys",
    label: "Block BUYs",
    description: "Hard block all BUY signals (emergency brake).",
    type: "boolean",
    group: "brain",
    default: false,
    wired: false,
  },
  {
    key: "block_sells",
    label: "Block SELLs",
    description: "Hard block all SELL signals.",
    type: "boolean",
    group: "brain",
    default: false,
    wired: false,
  },
];

export function getFieldsByGroup(group: string): ConfigFieldMeta[] {
  return CONFIG_FIELDS.filter((f) => f.group === group);
}

export function getFieldMeta(key: string): ConfigFieldMeta | undefined {
  return CONFIG_FIELDS.find((f) => f.key === key);
}

export const configSchemaZod = z.object(
  Object.fromEntries(
    CONFIG_FIELDS.map((f) => {
      let schema: z.ZodTypeAny;
      switch (f.type) {
        case "boolean":
          schema = z.boolean().default((f.default as boolean) ?? false);
          break;
        case "number":
        case "percent":
          schema = z.number();
          if (f.min !== undefined) schema = (schema as z.ZodNumber).min(f.min);
          if (f.max !== undefined) schema = (schema as z.ZodNumber).max(f.max);
          if (f.nullable) schema = schema.nullable().default(f.default as number | null ?? null);
          else schema = (schema as z.ZodNumber).default((f.default as number) ?? 0);
          break;
        case "select":
          if (f.options && f.options.length > 0) {
            schema = z.enum(f.options.map((o) => o.value) as [string, ...string[]]).default(
              (f.default as string) ?? f.options[0].value,
            );
          } else {
            schema = z.string().default((f.default as string) ?? "");
          }
          break;
        case "string":
        default:
          schema = z.string().default((f.default as string) ?? "");
          break;
      }
      return [f.key, schema];
    }),
  ),
);

export type ConfigSchema = z.infer<typeof configSchemaZod>;
