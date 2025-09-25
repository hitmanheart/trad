import math

from typing import Any, Dict, Optional

from .i_order import IOrder
from .i_slippage_model import ISlippageModel


class VolumeBasedSlippageModel(ISlippageModel):
    """
    成交量/金额驱动的滑点模型：使用平方根冲击模型。
    公式：
    order_value = quantity * limit_price
    price_offset = price_impact_factor * sqrt(order_value)
    - 买入为 +price_offset（抬高成交价）
    - 卖出为 -price_offset（压低成交价）
    """

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        cfg = config or {}
        # 与测试用例对齐的参数名
        self.price_impact_factor: float = float(cfg.get("price_impact_factor", 0.001))

    def calculate_slippage(self, order: IOrder, market_data: Dict[str, Any]) -> float:
        """
        基于平方根冲击的滑点价格偏移（绝对价格差）。
        """
        base_price = float(order.limit_price)
        qty = float(order.quantity)
        order_value = max(0.0, qty * base_price)

        offset = self.price_impact_factor * math.sqrt(order_value)

        side = str(getattr(order, "side", "")).lower()
        if side == "sell":
            offset = -offset

        return round(offset, 4)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "model_name": "VolumeBasedSlippageModel",
            "price_impact_factor": self.price_impact_factor,
        }
