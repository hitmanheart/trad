import logging

from typing import Any, Dict, Optional

from .i_fee_model import IFeeModel
from .i_trade import ITrade

logger = logging.getLogger(__name__)


class RealisticFeeModel(IFeeModel):
    """
    一个更真实的A股费用模型。

    该模型计算以下费用：
    1. 交易佣金: 买入和卖出时都会收取，有最低收费标准。
    2. 印花税: 仅在卖出时收取。
    3. 过户费: 仅针对沪市股票（'SH'开头）收取。
    """

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        config = config or {}
        # 佣金率，默认为万分之三
        self.commission_rate = config.get("commission_rate", 0.0003)
        # 最低佣金，默认为5元
        self.min_commission = config.get("min_commission", 5.0)
        # 印花税率，默认为千分之一
        self.stamp_duty_rate = config.get("stamp_duty_rate", 0.001)
        # 过户费率，默认为十万分之二
        self.transfer_fee_rate = config.get("transfer_fee_rate", 0.00002)

    def calculate_fee(self, trade: ITrade) -> float:
        """
        计算总交易费用。

        Args:
            trade: 成交记录。

        Returns:
            总费用。
        """
        total_fee = 0.0
        trade_value = trade.executed_price * trade.executed_quantity

        logger.info(
            f"[RealisticFeeModel] Calculating fee for trade: side={trade.order.side}, asset={trade.order.asset_id}, value={trade_value}"
        )

        # 1. 计算交易佣金
        commission = trade_value * self.commission_rate
        final_commission = max(commission, self.min_commission)
        total_fee += final_commission
        logger.info(f"[RealisticFeeModel] Commission: raw={commission:.4f}, final={final_commission:.4f}")

        # 2. 计算印花税 (仅卖出)
        if trade.order.side == "sell":
            stamp_duty = trade_value * self.stamp_duty_rate
            total_fee += stamp_duty
            logger.info(f"[RealisticFeeModel] Stamp Duty (sell only): {stamp_duty:.4f}")

        # 3. 计算过户费 (仅沪市)
        # 注意：asset_id的格式需要与实际情况匹配，例如 '600000.SH'
        if "SH" in trade.order.asset_id.upper():
            transfer_fee = trade_value * self.transfer_fee_rate
            total_fee += transfer_fee
            logger.info(f"[RealisticFeeModel] Transfer Fee (SH only): {transfer_fee:.4f}")

        logger.info(f"[RealisticFeeModel] Total fee calculated: {total_fee:.4f}")
        return total_fee

    def to_dict(self) -> Dict[str, Any]:
        return {
            "model_name": "RealisticFeeModel",
            "commission_rate": self.commission_rate,
            "min_commission": self.min_commission,
            "stamp_duty_rate": self.stamp_duty_rate,
            "transfer_fee_rate": self.transfer_fee_rate,
        }
