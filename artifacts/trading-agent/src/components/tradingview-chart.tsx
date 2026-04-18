import { useEffect, useRef, memo } from "react";

const CRYPTO_SYMBOLS = new Set([
  "BTC", "ETH", "SOL", "ADA", "DOGE", "XRP", "DOT", "AVAX", "MATIC", "LINK",
  "LTC", "BCH", "UNI", "ATOM", "ALGO", "FIL", "NEAR", "APT", "ARB", "OP",
]);

function toTradingViewSymbol(symbol: string): string {
  const s = symbol.toUpperCase();
  if (CRYPTO_SYMBOLS.has(s)) return `COINBASE:${s}USD`;
  return s;
}

interface TradingViewChartProps {
  symbol: string;
  theme?: "dark" | "light";
  height?: number;
}

function TradingViewChartImpl({ symbol, theme = "dark", height = 420 }: TradingViewChartProps) {
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    container.innerHTML = "";

    const widgetContainer = document.createElement("div");
    widgetContainer.className = "tradingview-widget-container__widget";
    widgetContainer.style.height = `${height}px`;
    widgetContainer.style.width = "100%";
    container.appendChild(widgetContainer);

    const script = document.createElement("script");
    script.src = "https://s3.tradingview.com/external-embedding/embed-widget-advanced-chart.js";
    script.type = "text/javascript";
    script.async = true;
    script.innerHTML = JSON.stringify({
      autosize: false,
      width: "100%",
      height,
      symbol: toTradingViewSymbol(symbol),
      interval: "15",
      timezone: "Etc/UTC",
      theme,
      style: "1",
      locale: "en",
      enable_publishing: false,
      hide_top_toolbar: false,
      hide_legend: false,
      withdateranges: true,
      allow_symbol_change: false,
      save_image: false,
      backgroundColor: "rgba(15, 23, 42, 0)",
      gridColor: "rgba(148, 163, 184, 0.06)",
      support_host: "https://www.tradingview.com",
    });
    container.appendChild(script);

    return () => {
      container.innerHTML = "";
    };
  }, [symbol, theme, height]);

  return (
    <div
      ref={containerRef}
      className="tradingview-widget-container w-full"
      style={{ height }}
    />
  );
}

export const TradingViewChart = memo(TradingViewChartImpl);
