import pandas as pd


def compute_correlation_matrix(price_data: dict):
    """
    price_data = {symbol: df}
    """
    returns = {}

    for symbol, df in price_data.items():
        returns[symbol] = df["close"].pct_change()

    returns_df = pd.DataFrame(returns).dropna()
    if returns_df.empty:
        return pd.DataFrame()
    return returns_df.corr()


def is_correlated(symbol, positions, corr_matrix, threshold=0.7):
    if corr_matrix is None or corr_matrix.empty or symbol not in corr_matrix.index:
        return False
    for other_symbol in positions.keys():
        if other_symbol == symbol:
            continue
        if other_symbol not in corr_matrix.columns:
            continue

        corr = corr_matrix.loc[symbol, other_symbol]

        if corr > threshold:
            return True

    return False
