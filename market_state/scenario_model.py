from __future__ import annotations

from collections.abc import Mapping, Sequence

import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, f1_score

from .engine import MarketStateEngine
from .feature_vector import build_feature_vector
from .scenario_labeling import LOOKAHEAD, label_scenarios


class ScenarioModel:
    def __init__(
        self,
        model: RandomForestClassifier | None = None,
        engine: MarketStateEngine | None = None,
        feature_order: Sequence[str] | None = None,
        normalization: Mapping[str, tuple[float, float]] | None = None,
        lookahead: int = LOOKAHEAD,
    ) -> None:
        self.model = model or RandomForestClassifier(
            n_estimators=200, random_state=42
        )
        self.engine = engine or MarketStateEngine()
        self.feature_order = list(feature_order) if feature_order else None
        self.normalization = dict(normalization) if normalization else None
        self.lookahead = lookahead

    def fit(self, candles: list[object], lookahead: int | None = None) -> dict[str, float]:
        X, y = self._build_dataset(candles, lookahead, fit_normalization=True)
        self.model.fit(X, y)
        metrics = self._evaluate_arrays(X, y)
        return metrics

    def predict(self, candles: list[object]) -> str:
        vector = self._vectorize_latest(candles)
        return str(self.model.predict([vector])[0])

    def predict_proba(self, candles: list[object]) -> dict[str, float]:
        vector = self._vectorize_latest(candles)
        probas = self.model.predict_proba([vector])[0]
        return {str(label): float(prob) for label, prob in zip(self.model.classes_, probas)}

    def evaluate(self, candles: list[object], lookahead: int | None = None) -> dict[str, float]:
        X, y = self._build_dataset(candles, lookahead, fit_normalization=False)
        return self._evaluate_arrays(X, y)

    def save(self, path: str) -> None:
        payload = {
            "model": self.model,
            "feature_order": self.feature_order,
            "normalization": self.normalization,
            "lookahead": self.lookahead,
        }
        joblib.dump(payload, path)

    @classmethod
    def load(cls, path: str, engine: MarketStateEngine | None = None) -> "ScenarioModel":
        payload = joblib.load(path)
        return cls(
            model=payload["model"],
            engine=engine,
            feature_order=payload.get("feature_order"),
            normalization=payload.get("normalization"),
            lookahead=payload.get("lookahead", LOOKAHEAD),
        )

    def _vectorize_latest(self, candles: list[object]) -> np.ndarray:
        state = self.engine.compute(candles)
        return build_feature_vector(
            state,
            feature_order=self.feature_order,
            normalization=self.normalization,
        )

    def _build_dataset(
        self,
        candles: list[object],
        lookahead: int | None,
        fit_normalization: bool,
    ) -> tuple[np.ndarray, np.ndarray]:
        lookahead = self.lookahead if lookahead is None else lookahead
        labels = label_scenarios(candles, lookahead=lookahead)
        start_idx = self.engine.required_candles() - 1
        end_idx = len(candles) - lookahead

        features: list[np.ndarray] = []
        targets: list[str] = []
        for idx in range(start_idx, end_idx):
            label = labels[idx]
            if label is None:
                continue
            state = self.engine.compute(candles[: idx + 1])
            if self.feature_order is None:
                self.feature_order = sorted(state.keys())
            vector = build_feature_vector(state, feature_order=self.feature_order)
            features.append(vector)
            targets.append(label)

        if not features:
            raise ValueError("No samples available for training/evaluation.")

        X = np.vstack(features)
        y = np.asarray(targets)

        if fit_normalization or self.normalization is None:
            means = X.mean(axis=0)
            stds = X.std(axis=0)
            stds = np.where(stds == 0, 1.0, stds)
            self.normalization = {
                key: (float(mean), float(std))
                for key, mean, std in zip(self.feature_order, means, stds)
            }

        if self.normalization:
            norm_means = np.array(
                [self.normalization[key][0] for key in self.feature_order],
                dtype=float,
            )
            norm_stds = np.array(
                [self.normalization[key][1] for key in self.feature_order],
                dtype=float,
            )
            X = (X - norm_means) / norm_stds

        return X, y

    def _evaluate_arrays(self, X: np.ndarray, y: np.ndarray) -> dict[str, float]:
        preds = self.model.predict(X)
        return {
            "accuracy": float(accuracy_score(y, preds)),
            "f1_macro": float(f1_score(y, preds, average="macro")),
            "f1_weighted": float(f1_score(y, preds, average="weighted")),
            "support": float(len(y)),
        }
