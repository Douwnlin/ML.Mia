import requests


class NewsIntelligence:

    def __init__(self, api_key):
        self.api_key = api_key

        # High-impact keywords
        self.risk_keywords = [
            "crash", "collapse", "war", "conflict", "inflation",
            "interest rates", "fed", "recession", "bankruptcy",
            "liquidation", "regulation", "sanctions"
        ]

        self.positive_keywords = [
            "growth", "rally", "surge", "breakout", "bullish"
        ]

    # ---------- FETCH ----------
    def fetch_news(self):
        if not self.api_key:
            return []

        url = (
            "https://newsapi.org/v2/top-headlines"
            f"?category=business&pageSize=20&apiKey={self.api_key}"
        )
        try:
            res = requests.get(url, timeout=8).json()
        except Exception:
            return []

        return res.get("articles", [])

    # ---------- SCORE ----------
    def score_articles(self, articles):
        risk_score = 0
        pos_score = 0

        for article in articles:
            text = (article.get("title", "") + " " + article.get("description", "")).lower()

            for k in self.risk_keywords:
                if k in text:
                    risk_score += 1

            for k in self.positive_keywords:
                if k in text:
                    pos_score += 1

        total = max(len(articles), 1)

        return {
            "risk": risk_score / total,
            "positive": pos_score / total
        }

    # ---------- GLOBAL MODE ----------
    def classify_sentiment(self, scores):
        risk = scores["risk"]
        pos = scores["positive"]

        if risk > 0.5:
            return "HIGH_RISK"
        elif risk > 0.3:
            return "RISK_OFF"
        elif pos > 0.4:
            return "RISK_ON"
        else:
            return "NEUTRAL"

    def get_market_sentiment(self):
        articles = self.fetch_news()
        scores = self.score_articles(articles)
        return self.classify_sentiment(scores), scores

    # ---------- ASSET FILTER ----------
    def asset_news_bias(self, symbol, articles):
        symbol = symbol.split("-")[0].lower()

        score = 0

        for article in articles:
            text = (article.get("title", "") + " " + article.get("description", "")).lower()

            if symbol in text:
                if any(k in text for k in self.risk_keywords):
                    score -= 1
                if any(k in text for k in self.positive_keywords):
                    score += 1

        return score
