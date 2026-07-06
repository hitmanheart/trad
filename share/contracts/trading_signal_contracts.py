"""
文件路径：share/contracts/trading_signal_contracts.py
文件名：trading_signal_contracts.py
文件职责：定义交易信号转订单链路的最小共享领域契约。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TypeAlias

MarketSnapshot: TypeAlias = dict[str, dict[str, object]]
"""最新市场快照：{symbol: {field: value}}，供信号转订单链路读取价格字段。"""


class OrderSide(Enum):
    """订单方向枚举。"""

    BUY = "BUY"
    SELL = "SELL"


@dataclass
class Signal:
    """策略信号。"""

    symbol: str
    target_position: float
    signal_source: str | None = None


@dataclass
class OrderRequest:
    """下单请求。"""

    asset_id: str
    side: OrderSide
    quantity: int


__all__ = ["MarketSnapshot", "OrderRequest", "OrderSide", "Signal"]
