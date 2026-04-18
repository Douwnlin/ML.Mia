def label_scenario(row):
    if row["volatility"] is None or row["trend_strength"] is None:
        return None

    if abs(row["trend_strength"]) > 0.01 and row["volatility"] > 0.002:
        return "TREND_HIGH_VOL"
    if abs(row["trend_strength"]) > 0.01:
        return "TREND_LOW_VOL"
    if row["volatility"] < 0.001:
        return "RANGE_LOW_VOL"
    return "RANGE_HIGH_VOL"


def apply_scenario_labels(df):
    df["scenario"] = df.apply(label_scenario, axis=1)
    return df.dropna()
