from typing import Any, Dict, Optional

from .i_order import IOrder
from .i_slippage_model import ISlippageModel


class VolumeBasedSlippageModel(ISlippageModel):
    """
    一个基于交易量的滑点模型。

    该模型假设滑点与交易量的平方根成正比，反映了市场深度对大额订单的影响。
    """

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        config = config or {}
        # 价格冲击系数，用于计算滑点
        self.price_impact_factor = config.get("price_impact_factor", 0.001)

    def calculate_slippage(self, order: IOrder, market_data: Dict[str, Any]) -> float:
        """
        根据订单金额计算滑点。

        Args:
            order: 订单对象。
            market_data: 市场数据 (在此模型中未使用)。

        Returns:
            计算出的滑点值（以价格为单位）。
        """
        # 滑点与订单总金额的平方根成正比
        order_value = order.quantity * order.limit_price
        slippage_abs = self.price_impact_factor * (order_value**0.5)
        return slippage_abs

    def to_dict(self) -> Dict[str, Any]:
        return {
            "model_name": "VolumeBasedSlippageModel",
            "price_impact_factor": self.price_impact_factor,
        }
