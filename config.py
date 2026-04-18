from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class RiskLimits:
    risk_per_trade: float = 0.005
    max_position_pct: float = 0.1
    max_drawdown: float = 0.1
    max_consecutive_losses: int = 3


@dataclass(frozen=True)
class Thresholds:
    volatility_spike: float = 0.03
    regime_instability: float = 0.6
    volatility_mr_short: float = 0.012
    range_width_pct: float = 1.5
    compression_ratio: float = 0.9


@dataclass(frozen=True)
class ModelPaths:
    scenario_model: str = "scenario_model.joblib"


@dataclass(frozen=True)
class FeatureToggles:
    use_scenario_model: bool = True
    use_kill_switches: bool = True
    use_meta_classifier: bool = True
    use_position_sizing: bool = True
    paper_trading: bool = True


@dataclass(frozen=True)
class AppConfig:
    risk: RiskLimits = field(default_factory=RiskLimits)
    thresholds: Thresholds = field(default_factory=Thresholds)
    models: ModelPaths = field(default_factory=ModelPaths)
    features: FeatureToggles = field(default_factory=FeatureToggles)


DEFAULT_CONFIG = AppConfig()
