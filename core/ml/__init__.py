"""ML helpers for runtime trading (exit timing, etc.)."""

from core.ml.exit_timing import (
    EXIT_FEATURE_DIM,
    apply_ml_exit_online_update,
    build_exit_feature_vector,
    get_or_init_ml_exit_model,
    predict_exit_from_features,
)
from core.ml.reward import compute_exit_reward, logistic_label_from_reward, normalize_reward
from core.ml.rl_exit_agent import choose_rl_action, build_rl_state_key_from_position, update_q_terminal

__all__ = [
    "EXIT_FEATURE_DIM",
    "apply_ml_exit_online_update",
    "build_exit_feature_vector",
    "choose_rl_action",
    "build_rl_state_key_from_position",
    "compute_exit_reward",
    "get_or_init_ml_exit_model",
    "logistic_label_from_reward",
    "normalize_reward",
    "predict_exit_from_features",
    "update_q_terminal",
]
