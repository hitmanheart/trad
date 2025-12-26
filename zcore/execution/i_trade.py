from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

from .i_order import IOrder


class ITrade(ABC):
    """成交接口定义"""

    order: IOrder
    executed_quantity: float
    executed_price: float
    execution_time: datetime
    fees: float | None
    slippage: float | None

    @abstractmethod
    def __init__(
        self,
        order: IOrder,
        executed_quantity: float,
        executed_price: float,
        execution_time: datetime,
        trade_id: str | None = None,
        fees: float | None = None,
        slippage: float | None = None,
        tags: dict[str, Any] | None = None,
    ) -> None:
        """初始化成交
        Args:
            order: 原始订单
            executed_quantity: 成交数量
            executed_price: 成交价格
            execution_time: 成交时间
            trade_id: 成交ID, 可选
            fees: 费用, 可选
            slippage: 滑点, 可选
            tags: 额外标签, 可选
        """
        raise NotImplementedError

    @abstractmethod
    def to_dict(self) -> dict[str, Any]:
        """将成交转换为字典"""
        raise NotImplementedError

    @abstractmethod
    def get_fill_ratio(self) -> float:
        """获取成交率"""
        raise NotImplementedError
