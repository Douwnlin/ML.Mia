/**
 * Adaptive TP/SL targets based on MIA tradeGrade.
 *
 *   A+ → TP 2.5% / SL 1.1%
 *   A  → TP 1.75% / SL 1.0%
 *   B  → TP 1.0% / SL 0.8%
 *   C  → not opened (HOLD), but if forced, treat as B
 *   null/unknown → null (caller falls back to manual config)
 */
export type TradeGrade = "A+" | "A" | "B" | "C" | string;

export interface AdaptiveTpSl {
  tpPercent: number;
  slPercent: number;
  label: string;
}

export function adaptiveTpSlForGrade(grade: TradeGrade | null | undefined): AdaptiveTpSl | null {
  if (!grade) return null;
  switch (grade) {
    case "A+": return { tpPercent: 2.5, slPercent: 1.1, label: "A+" };
    case "A":  return { tpPercent: 1.75, slPercent: 1.0, label: "A" };
    case "B":  return { tpPercent: 1.0, slPercent: 0.8, label: "B" };
    case "C":  return { tpPercent: 1.0, slPercent: 0.8, label: "C" };
    default:   return null;
  }
}
