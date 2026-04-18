import ccxt, os

def get_exchange():
    exchange_id = os.getenv("EXCHANGE", "coinbase")

    exchange_class = getattr(ccxt, exchange_id)
    api_key = os.getenv("COINBASE_API_KEY") or os.getenv("API_KEY")
    secret = os.getenv("COINBASE_SECRET") or os.getenv("API_SECRET")

    return exchange_class({
        "apiKey": api_key,
        "secret": secret,
        "enableRateLimit": True,
    })
