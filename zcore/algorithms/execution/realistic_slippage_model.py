import math
from typing import Any, cast

from .i_order import IOrder
from .i_slippage_model import ISlippageModel


class VolumeBasedSlippageModel(ISlippageModel):
    """交易量驱动的滑点模型,使用平方根冲击公式

    公式:
    order_value = quantity * limit_price
    price_offset = price_impact_factor * sqrt(order_value)
    - 买入: +price_offset 推高成交价格
    - 卖出: -price_offset 压低成交价格
    """

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        # 与测试用例保持的参数
        default_factor = 0.001
        if config:
            config_factor = config.get("price_impact_factor", default_factor)
        else:
            config_factor = default_factor
        self.price_impact_factor: float = float(config_factor)

    def calculate_slippage(self, order: IOrder, market_data: dict[str, Any]) -> float:
        """基于平方根冲击的滑点价格偏移绝对价格差"""
        # 类型转换，因为实际使用的Order有这些属性
        order_obj = cast("Any", order)
        base_price = float(order_obj.limit_price)
        qty = float(order_obj.quantity)
        order_value = max(0.0, qty * base_price)
        offset = self.price_impact_factor * math.sqrt(order_value)
        side = str(getattr(order_obj, "side", "")).lower()
        if side == "sell":
            offset = -offset
        return round(offset, 4)

    def to_dict(self) -> dict[str, Any]:
        return {
            "model_name": "VolumeBasedSlippageModel",
            "price_impact_factor": self.price_impact_factor,
        }
