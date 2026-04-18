import { ReactNode, useEffect, useState } from "react";
import { Dimensions } from "react-native";
import { Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { LineChart } from "react-native-chart-kit";

import { api, Candle, Metrics, SimState, SimTrade } from "../api";
import { theme } from "../theme";


const defaultState: SimState = {
  running: false,
  symbols: ["BTC-USD"],
  timeframe: "15m",
  starting_capital: 10000,
  equity: 10000,
  drawdown_mode: "NORMAL",
  brain_mode: "OFF",
  brain_score: 0,
  market_sentiment: "NEUTRAL",
  max_pos_pct: 0.02
};

const defaultMetrics: Metrics = {
  total_pnl: 0,
  win_rate: 0,
  sharpe: 0,
  max_drawdown: 0,
  trades: 0
};

type Props = {
  title: string;
  children?: ReactNode;
};

export function SharedScreen({ title, children }: Props) {
  const [state, setState] = useState(defaultState);
  const [metrics, setMetrics] = useState(defaultMetrics);
  const [trades, setTrades] = useState<SimTrade[]>([]);
  const [candles, setCandles] = useState<Candle[]>([]);

  const refresh = async () => {
    const [nextState, nextMetrics, nextTrades, nextCandles] = await Promise.all([
      api.getState(),
      api.getMetrics(),
      api.getTrades(20),
      api.getCandles()
    ]);
    setState(nextState);
    setMetrics(nextMetrics);
    setTrades(nextTrades);
    setCandles(nextCandles);
  };

  const toggle = async () => {
    if (state.running) {
      await api.stop();
    } else {
      await api.start();
    }
    await refresh();
  };

  useEffect(() => {
    void refresh();
  }, []);

  return (
    <ScrollView style={styles.root} contentContainerStyle={styles.content}>
      <Text style={styles.title}>{title}</Text>
      <View style={styles.card}>
        <Text style={styles.label}>Portfolio Value</Text>
        <Text style={styles.value}>{(state.starting_capital + metrics.total_pnl).toFixed(2)}</Text>
        <Text style={[styles.subtle, metrics.total_pnl >= 0 ? styles.profit : styles.loss]}>
          PnL {metrics.total_pnl.toFixed(2)}
        </Text>
      </View>
      <View style={styles.card}>
        <Text style={styles.label}>Mia Brain</Text>
        <Text style={styles.subtle}>Mode: {state.brain_mode}</Text>
        <Text style={styles.subtle}>Score: {state.brain_score.toFixed(2)}</Text>
        <Text style={styles.subtle}>Sentiment: {state.market_sentiment}</Text>
        <Text style={styles.subtle}>Drawdown: {state.drawdown_mode}</Text>
      </View>
      <View style={styles.card}>
        <Pressable onPress={toggle} style={[styles.button, state.running ? styles.stop : styles.start]}>
          <Text style={styles.buttonText}>{state.running ? "Stop Simulation" : "Start Simulation"}</Text>
        </Pressable>
      </View>
      <View style={styles.card}>
        <Text style={styles.label}>Recent Trades</Text>
        {trades.slice(-5).map((trade) => (
          <Text key={`${trade.timestamp}-${trade.symbol}`} style={styles.subtle}>
            {trade.symbol} {trade.side} {trade.pnl.toFixed(2)}
          </Text>
        ))}
      </View>
      <View style={styles.card}>
        <Text style={styles.label}>Market Trend</Text>
        <LineChart
          data={{
            labels: candles.slice(-8).map(() => ""),
            datasets: [
              {
                data: candles.slice(-24).map((c) => c.close).length
                  ? candles.slice(-24).map((c) => c.close)
                  : [0]
              }
            ]
          }}
          width={Dimensions.get("window").width - 64}
          height={180}
          withDots={false}
          withInnerLines={false}
          withOuterLines={false}
          withVerticalLabels={false}
          withHorizontalLabels={false}
          chartConfig={{
            backgroundGradientFrom: theme.card,
            backgroundGradientTo: theme.card,
            color: () => theme.accent,
            labelColor: () => theme.subtle,
            strokeWidth: 2,
            propsForBackgroundLines: {
              strokeWidth: 0
            }
          }}
          bezier
          style={styles.chart}
        />
      </View>
      {children}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  root: {
    flex: 1,
    backgroundColor: theme.bg
  },
  content: {
    padding: 16,
    gap: 12
  },
  title: {
    color: theme.text,
    fontSize: 24,
    fontWeight: "700"
  },
  card: {
    backgroundColor: theme.card,
    borderRadius: 16,
    padding: 14
  },
  label: {
    color: theme.text,
    fontSize: 16,
    fontWeight: "600"
  },
  value: {
    color: theme.text,
    fontSize: 24,
    marginTop: 8
  },
  subtle: {
    color: theme.subtle,
    marginTop: 4
  },
  button: {
    borderRadius: 12,
    paddingVertical: 10,
    alignItems: "center"
  },
  buttonText: {
    color: "#fff",
    fontWeight: "600"
  },
  start: {
    backgroundColor: theme.accent
  },
  stop: {
    backgroundColor: theme.loss
  },
  profit: {
    color: theme.profit
  },
  loss: {
    color: theme.loss
  },
  chart: {
    marginTop: 8,
    marginLeft: -10,
    borderRadius: 12
  }
});
