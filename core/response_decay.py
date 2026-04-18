from core.config_runtime import clamp_runtime_config


def apply_decay(config: dict) -> dict:
    out = clamp_runtime_config(config)
    out["size_multiplier"] = float(out["size_multiplier"] + (1.0 - out["size_multiplier"]) * 0.05)
    out["confidence_threshold"] = float(out["confidence_threshold"] + (0.6 - out["confidence_threshold"]) * 0.05)
    out["cooldown"] = int(out["cooldown"] + (300 - out["cooldown"]) * 0.05)
    return clamp_runtime_config(out)
