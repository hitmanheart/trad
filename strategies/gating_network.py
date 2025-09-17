from typing import Any

import torch
import torch.nn as nn

from core.audit import audit_logger


class GatingNetwork(nn.Module):
    """
    门控网络，根据市场环境和股票特征选择最合适的交易员（专家模型）。
    """

    def __init__(self, input_dim: int, num_experts: int):
        """
        初始化门控网络。

        Args:
            input_dim (int): 输入特征的维度。
            num_experts (int): 专家的数量。
        """
        super().__init__()
        self.gate = nn.Sequential(
            nn.Linear(input_dim, 64), nn.ReLU(), nn.Linear(64, num_experts), nn.Softmax(dim=-1)
        )

    def forward(self, x: torch.Tensor, trace_id: str | None = None) -> torch.Tensor:
        """
        前向传播。

        Args:
            x (torch.Tensor): 输入张量，包含了市场环境和股票特征。
            trace_id (str, optional): 用于追踪的唯一ID. Defaults to None.

        Returns:
            torch.Tensor: 每个专家的权重。
        """
        weights = self.gate(x)
        if trace_id:
            audit_logger.log(
                trace_id=trace_id,
                stage="gating",
                message="Gating network produced expert weights.",
                data={"input_shape": x.shape, "weights": weights.tolist()},
            )
        return weights


def get_gating_input(market_env: dict[str, Any], stock_features: dict[str, Any]) -> torch.Tensor:
    """
    构建门控网络的输入张量。

    Args:
        market_env (Dict[str, Any]): 市场环境数据。
        stock_features (Dict[str, Any]): 股票特征数据。

    Returns:
        torch.Tensor: 门控网络的输入张量。
    """
    # 这是一个示例，假设我们将市场环境的概率分布和一些股票特征拼接起来。
    market_probs = market_env.get("state_probabilities", [0.25, 0.25, 0.25, 0.25])

    # 你需要根据 stock_selector.py 中获取的特征来填充这里
    features = [
        stock_features.get("feature1", 0),
        stock_features.get("feature2", 0),
        # ...
    ]

    # 确保所有部分都是数值
    combined_features = market_probs + features

    return torch.tensor(combined_features, dtype=torch.float32)
