from __future__ import annotations

import os
import tempfile
from pathlib import Path

from chart_data import fetch_coinbase_candles
from market_state import ScenarioModel


def main() -> None:
    product_id = os.getenv("PRODUCT_ID", "BTC-USD")
    granularity = int(os.getenv("GRANULARITY_SECONDS", "3600"))
    model_path = Path(os.getenv("MODEL_PATH", "scenario_model.joblib"))
    min_accuracy = float(os.getenv("MIN_ACCURACY", "0.45"))

    candles = fetch_coinbase_candles(product_id, granularity)
    if len(candles) < 100:
        raise RuntimeError("Not enough data to retrain.")

    model = ScenarioModel()
    metrics = model.fit(candles)
    if metrics["accuracy"] < min_accuracy:
        raise RuntimeError(
            f"Model validation failed: accuracy {metrics['accuracy']:.3f} < {min_accuracy:.3f}"
        )

    model_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        delete=False, dir=model_path.parent, suffix=".joblib"
    ) as tmp:
        temp_path = Path(tmp.name)

    model.save(str(temp_path))
    os.replace(temp_path, model_path)

    print(
        f"Retrained model saved to {model_path} (accuracy={metrics['accuracy']:.3f})"
    )


if __name__ == "__main__":
    main()
