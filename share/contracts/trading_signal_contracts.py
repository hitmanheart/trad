"""
文件路径：share/contracts/trading_signal_contracts.py
文件名：trading_signal_contracts.py
文件职责：定义交易信号转订单链路的最小共享领域契约。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import TypeAlias

MarketSnapshotValue: TypeAlias = int | float | str | bool | None
"""市场快照字段值：价格/状态等可序列化标量，避免跨层传入任意对象。"""

MarketSnapshotRow: TypeAlias = dict[str, MarketSnapshotValue]
"""单标的市场快照行：{field: scalar_value}，典型字段为 close/last_price/open。"""

MarketSnapshot: TypeAlias = dict[str, MarketSnapshotRow]
"""最新市场快照：{symbol: MarketSnapshotRow}，供信号转订单链路读取价格字段。"""

BUY_QUANTITY_CONTRACT_VERSION = "a_share_buy_star_min200_step1_v1"


@dataclass(frozen=True)
class BuyQuantityRule:
    """Separate minimum submitted shares from the increment above that minimum."""

    minimum: int
    increment: int

    def floor(self, quantity: float) -> int:
        """Return the largest legal submission within the requested share cap."""
        if isinstance(quantity, bool) or not math.isfinite(quantity) or quantity < self.minimum:
            return 0
        return self.minimum + int((quantity - self.minimum) // self.increment) * self.increment

    def is_valid(self, quantity: float) -> bool:
        """Reject fractional, nonfinite and insufficient submitted quantities."""
        return not isinstance(quantity, bool) and math.isfinite(quantity) and quantity >= self.minimum and quantity == self.floor(quantity)


_STANDARD_BUY_QUANTITY_RULE = BuyQuantityRule(minimum=100, increment=100)
_STAR_BUY_QUANTITY_RULE = BuyQuantityRule(minimum=200, increment=1)


def get_buy_quantity_rule(symbol: str) -> BuyQuantityRule:
    """Resolve the evidenced STAR buy rule; preserve other symbols' existing rule."""
    code, _, exchange = symbol.strip().upper().partition(".")
    if len(code) == 6 and code.isascii() and code.isdigit() and code.startswith(("688", "689")) and exchange in {"", "SH"}:
        return _STAR_BUY_QUANTITY_RULE
    return _STANDARD_BUY_QUANTITY_RULE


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
    "BUY_QUANTITY_CONTRACT_VERSION",
    "BuyQuantityRule",
    "get_buy_quantity_rule",
    "MarketSnapshot",
    "MarketSnapshotRow",
    "MarketSnapshotValue",
    "OrderRequest",
    "OrderSide",
    "Signal",
]
