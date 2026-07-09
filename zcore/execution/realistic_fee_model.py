"""贴近A股现行规则的费用模型实现"""

from typing import SupportsFloat, SupportsIndex, cast

from .i_fee_model import IFeeModel
from .i_order import JsonDict
from .i_trade import ITrade


def _float_config(config: JsonDict, key: str, default: float) -> float:
    value = config.get(key, default)
    return float(cast(str | bytes | bytearray | SupportsFloat | SupportsIndex, value))


class RealisticFeeModel(IFeeModel):
    """更贴近A股现行规则的费用模型.
    计算规则:
    - 佣金: 买卖双方都收取, 按成交额*佣金率计算, 且不低于最低佣金
    - 印花税: 仅卖出收取, 按成交额*印花税率
    - 过户费: 仅沪市股票收取（asset_id 包含 'SH' 或 '.SH'）, 按成交额*过户费率
    """

    def __init__(self, config: JsonDict | None = None) -> None:
        cfg = config or {}
        # 佣金率（canonical key: commission），默认万分之 1.2
        self.commission: float = _float_config(cfg, "commission", 0.00012)
        # 最低佣金, 默认 5 元
        self.min_commission: float = _float_config(cfg, "min_commission", 5.0)
        # 印花税率, 默认千分之一（仅卖出）
        self.stamp_duty_rate: float = _float_config(cfg, "stamp_duty_rate", 0.001)
        # 过户费率, 默认十万分之二（仅沪市）
        self.transfer_fee_rate: float = _float_config(cfg, "transfer_fee_rate", 0.00002)

    def calculate_fee(self, trade: ITrade) -> float:
        """按成交计算总费用.

        Args:
            trade: 成交对象（需包含 executed_quantity 与 executed_price,
                   及 order.asset_id / order.side）
        Returns:
            费用合计（float）

        """
        trade_value = float(trade.executed_quantity) * float(trade.executed_price)

        # 1) 佣金（双边收取）, 不低于最低佣金
        commission_raw = trade_value * self.commission
        commission = max(commission_raw, self.min_commission)

        # 2) 印花税（仅卖出）
        stamp_duty = 0.0
        side = str(getattr(trade.order, "side", "")).lower()
        if side == "sell":
            stamp_duty = trade_value * self.stamp_duty_rate

        # 3) 过户费（仅沪市）
        transfer_fee = 0.0
        asset_id = str(getattr(trade.order, "asset_id", "")).upper()
        if "SH" in asset_id:
            transfer_fee = trade_value * self.transfer_fee_rate

        total_fee = commission + stamp_duty + transfer_fee
        # 返回四舍五入到分更贴近日常结算; 测试使用近似比较, 2位精度即可
        return round(total_fee, 4)

    def to_dict(self) -> JsonDict:
        return {
            "model_name": "RealisticFeeModel",
            "commission": self.commission,
            "min_commission": self.min_commission,
            "stamp_duty_rate": self.stamp_duty_rate,
            "transfer_fee_rate": self.transfer_fee_rate,
        }
