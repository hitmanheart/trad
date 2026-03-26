from __future__ import annotations

import torch

from strategies.moe.gating_network import GatingNetwork


def test_prepare_gating_input_accepts_probability_distribution() -> None:
    """防回归：stock_selector_moe 传入 probability_distribution 时，不应回退为均匀0.25。"""
    gn = GatingNetwork(input_dim=32, num_experts=3, enable_attention=False, enable_audit=False)

    market_env = {
        # Newer calling surface: 11-class probability distribution (keys are strings).
        "probability_distribution": {"trend_up": 0.7, "neutral": 0.3},
        "volatility": 0.0,
        "trend_strength": 0.0,
        "volume_ratio": 1.0,
        "market_sentiment": 0.0,
    }
    stock_features: dict[str, float] = {}

    x = gn.prepare_gating_input(market_env, stock_features)
    assert isinstance(x, torch.Tensor)
    assert x.ndim == 1
    assert int(x.shape[0]) == 32

    # First 4 dims are state_probabilities: [trending, choppy, volatile, stable]
    probs = [float(x[i].item()) for i in range(4)]
    assert probs != [0.25, 0.25, 0.25, 0.25]
    assert probs[0] > probs[3]  # trending(0.7) > stable(0.3)
