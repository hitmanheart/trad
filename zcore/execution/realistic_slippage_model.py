import math
from typing import SupportsFloat, SupportsIndex, cast

from .i_order import IOrder, JsonDict
from .i_slippage_model import ISlippageModel


def _float_config(config: JsonDict, key: str, default: float) -> float:
    value = config.get(key, default)
    return float(cast(str | bytes | bytearray | SupportsFloat | SupportsIndex, value))


class VolumeBasedSlippageModel(ISlippageModel):
    """遗留名称的订单名义金额平方根压力模型。

    It does not read market_data volume or amount, so it is not a calibrated
    volume/liquidity slippage model.

    公式:
    order_value = quantity * limit_price
    price_offset = price_impact_factor * sqrt(order_value)
    - 买入为 +price_offset（抬高成交价）
    - 卖出为 -price_offset（压低成交价）
    """

    def __init__(self, config: JsonDict | None = None) -> None:
        cfg = config or {}
        # 与测试用例对齐的参数名
        self.price_impact_factor: float = _float_config(cfg, "price_impact_factor", 0.001)

    def calculate_slippage(self, order: IOrder, market_data: JsonDict) -> float:
        """基于平方根冲击的滑点价格偏移（绝对价格差）."""
        base_price = float(order.limit_price or 0.0)
        qty = float(order.quantity)
        order_value = max(0.0, qty * base_price)

        offset = self.price_impact_factor * math.sqrt(order_value)

        side = str(getattr(order, "side", "")).lower()
        if side == "sell":
            offset = -offset

        return round(offset, 4)

    def to_dict(self) -> JsonDict:
        return {
            "model_name": "VolumeBasedSlippageModel",
            "price_impact_factor": self.price_impact_factor,
        }
