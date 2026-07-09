"""
文件路径：share/contracts/trading_signal_contracts.py
文件名：trading_signal_contracts.py
文件职责：定义交易信号转订单链路的最小共享领域契约。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TypeAlias

MarketSnapshotValue: TypeAlias = int | float | str | bool | None
"""市场快照字段值：价格/状态等可序列化标量，避免跨层传入任意对象。"""

MarketSnapshotRow: TypeAlias = dict[str, MarketSnapshotValue]
"""单标的市场快照行：{field: scalar_value}，典型字段为 close/last_price/open。"""

MarketSnapshot: TypeAlias = dict[str, MarketSnapshotRow]
"""最新市场快照：{symbol: MarketSnapshotRow}，供信号转订单链路读取价格字段。"""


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


__all__ = [
    "MarketSnapshot",
    "MarketSnapshotRow",
    "MarketSnapshotValue",
    "OrderRequest",
    "OrderSide",
    "Signal",
]
