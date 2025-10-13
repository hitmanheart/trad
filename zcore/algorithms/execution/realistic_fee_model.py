"""贴近A股现行规则的费用模型实现"""

from typing import Any, cast

from .i_fee_model import IFeeModel
from .i_trade import ITrade


class RealisticFeeModel(IFeeModel):
    """贴近A股现行规则的费用模型.
    计算规则:
    - 佣金: 买卖双方均收取，成交金额*佣金率且不低于最低佣金
    - 印花税: 仅卖出收取，成交金额*印花税率
    - 过户费: 仅沪市股票收取（asset_id包含'SH'或'.SH'），成交金额*过户费率
    """

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        cfg = config or {}
        # 佣金率，默认万分之三
        self.commission_rate: float = float(cfg.get("commission_rate", 0.0003))
        # 最低佣金，默认5元
        self.min_commission: float = float(cfg.get("min_commission", 5.0))
        # 印花税率，默认千分之一，仅卖出收取
        self.stamp_duty_rate: float = float(cfg.get("stamp_duty_rate", 0.001))
        # 过户费率，默认万分之二（仅沪市）
        self.transfer_fee_rate: float = float(cfg.get("transfer_fee_rate", 0.00002))

    def calculate_fee(self, trade: ITrade) -> float:
        """成交费用计算

        Args:
            trade: 成交对象，需包含executed_quantity和executed_price,
                   以及order.asset_id/order.side等信息

        Returns:
            费用总和（float）

        """
        # 类型转换，因为实际使用的PaperTradingTrade有这些属性
        trade_obj = cast("Any", trade)
        trade_value = float(trade_obj.executed_quantity) * float(trade_obj.executed_price)

        # 1) 佣金（双边收取），不低于最低佣金
        commission_raw = trade_value * self.commission_rate
        commission = max(commission_raw, self.min_commission)

        # 2) 印花税（仅卖出）
        stamp_duty = 0.0
        side = str(getattr(trade_obj.order, "side", "")).lower()
        if side == "sell":
            stamp_duty = trade_value * self.stamp_duty_rate

        # 3) 过户费（仅沪市）
        transfer_fee = 0.0
        asset_id = str(getattr(trade_obj.order, "asset_id", "")).upper()
        if "SH" in asset_id:
            transfer_fee = trade_value * self.transfer_fee_rate

        total_fee = commission + stamp_duty + transfer_fee
        # 返回四舍五入到分，贴近日常结算？测试使用近似比较4位精度即可
        return round(total_fee, 4)

    def to_dict(self) -> dict[str, Any]:
        return {
            "model_name": "RealisticFeeModel",
            "commission_rate": self.commission_rate,
            "min_commission": self.min_commission,
            "stamp_duty_rate": self.stamp_duty_rate,
            "transfer_fee_rate": self.transfer_fee_rate,
        }
