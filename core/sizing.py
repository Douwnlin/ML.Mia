def confidence_size(base_size, confidence, min_c=0.4, max_c=0.8):
    confidence = max(min(confidence, max_c), min_c)
    scale = (confidence - min_c) / (max_c - min_c)
    return base_size * scale
