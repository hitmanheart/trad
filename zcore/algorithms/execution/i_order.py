import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class OrderType(Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"

class TimeInForce(Enum):
    GTC = "GTC"  # Good 'Til Canceled
    IOC = "IOC"  # Immediate or Cancel
    FOK = "FOK"  # Fill or Kill

class OrderStatus(Enum):
    PENDING = "PENDING"  # 订单已创建但尚未发送到交易系统
    OPEN = "OPEN"  # 订单已在交易系统激活等待成交
    PARTIALLY_FILLED = "PARTIALLY_FILLED"  # 订单部分成交
    FILLED = "FILLED"  # 订单完全成交
    CANCELED = "CANCELED"  # 订单已被系统取消
    REJECTED = "REJECTED"  # 订单被交易所拒绝

class IOrder(ABC):
    """订单接口定义"""

    @abstractmethod
    def to_dict(self) -> dict[str, Any]:
        """将订单转换为字典"""
        raise NotImplementedError

    @abstractmethod
    def validate(self) -> bool:
        """验证订单有效性"""
        raise NotImplementedError

@dataclass
class Order(IOrder):
    asset_id: str
    quantity: float
    order_type: OrderType
    side: str  # 'BUY' or 'SELL'
    limit_price: float | None = None
    time_in_force: TimeInForce = TimeInForce.GTC
    order_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: datetime = field(default_factory=datetime.now)
    status: OrderStatus = OrderStatus.PENDING
    tags: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        self.validate()

    def to_dict(self) -> dict[str, Any]:
        return {
            "order_id": self.order_id,
            "asset_id": self.asset_id,
            "quantity": self.quantity,
            "side": self.side,
            "order_type": (
                self.order_type.value
                if isinstance(self.order_type, OrderType)
                else str(self.order_type)
            ),
            "limit_price": self.limit_price,
            "time_in_force": (
                self.time_in_force.value
                if isinstance(self.time_in_force, TimeInForce)
                else str(self.time_in_force)
            ),
            "created_at": self.created_at.isoformat(),
            "status": (
                self.status.value
                if isinstance(self.status, OrderStatus)
                else str(self.status)
            ),
            "tags": self.tags,
        }

    def validate(self) -> bool:
        if self.quantity <= 0:
            raise ValueError("Quantity must be positive.")
        if self.side not in ["BUY", "SELL"]:
            raise ValueError("Side must be 'BUY' or 'SELL'.")
        if self.order_type == OrderType.LIMIT and (
            self.limit_price is None or self.limit_price <= 0
        ):
            raise ValueError("Limit price must be set and > 0 for LIMIT orders.")
        return True
