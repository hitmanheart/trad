#!/usr/bin/env python3
"""
Gating Network - 门控网络

门控网络用于根据市场环境和股票特征来决定是否启用某个策略
"""

from typing import Any

# PyTorch 库用于构建和运行门控网络
# 需要安装: pip install torch
import torch


def prepare_gating_input(
    market_env: dict[str, Any], stock_features: dict[str, Any]
) -> torch.Tensor:
    """
    准备门控网络的输入张量

    Args:
        market_env (Dict[str, Any]): 市场环境数据
        stock_features (Dict[str, Any]): 股票特征数据
    Returns:
        torch.Tensor: 门控网络的输入张量
    """
    # 这是一个示例，假设我们将市场环境的概率分布和一些股票特征拼接起来
    market_probs = market_env.get("state_probabilities", [0.25, 0.25, 0.25, 0.25])

    # 你需要根据 stock_selector.py 中获取的特征来填充这一部分
    features: list[Any] = [
        stock_features.get("feature1", 0),
        stock_features.get("feature2", 0),
        # ...
    ]

    # 确保所有部分都是数值
    combined_features = list(market_probs) + features

    return torch.tensor(combined_features, dtype=torch.float32)
