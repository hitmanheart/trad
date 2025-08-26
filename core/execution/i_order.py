from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, Dict, Optional
from enum import Enum
from dataclasses import dataclass, field
import uuid

class OrderType(Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"

class TimeInForce(Enum):
    GTC = "GTC"  # Good 'Til Canceled
    IOC = "IOC"  # Immediate or Cancel
    FOK = "FOK"  # Fill or Kill

class OrderStatus(Enum):
    PENDING = "PENDING"          # 订单已创建但尚未发送到交易所
    OPEN = "OPEN"                # 订单已在交易所激活，等待撮合
    PARTIALLY_FILLED = "PARTIALLY_FILLED" # 订单部分成交
    FILLED = "FILLED"            # 订单完全成交
    CANCELED = "CANCELED"          # 订单已被用户或系统取消
    REJECTED = "REJECTED"          # 订单被交易所拒绝

class IOrder(ABC):
    """订单接口定义"""

    @abstractmethod
    def to_dict(self) -> Dict[str, Any]:
        """将订单转换为字典"""

    @abstractmethod
    def validate(self) -> bool:
        """验证订单有效性"""

@dataclass
class Order(IOrder):
    asset_id: str
    quantity: float
    order_type: OrderType
    side: str  # 'BUY' or 'SELL'
    limit_price: Optional[float] = None
    time_in_force: TimeInForce = TimeInForce.GTC
    order_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: datetime = field(default_factory=datetime.now)
    status: OrderStatus = OrderStatus.PENDING
    tags: Optional[Dict[str, Any]] = None

    def __post_init__(self):
        self.validate()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "order_id": self.order_id,
            "asset_id": self.asset_id,
            "quantity": self.quantity,
            "side": self.side,
            "order_type": self.order_type.value,
            "limit_price": self.limit_price,
            "time_in_force": self.time_in_force.value,
            "created_at": self.created_at.isoformat(),
            "status": self.status.value,
            "tags": self.tags,
        }

    def validate(self) -> bool:
        if self.quantity <= 0:
            raise ValueError("Quantity must be positive.")
        if self.side not in ['BUY', 'SELL']:
            raise ValueError("Side must be 'BUY' or 'SELL'.")
        if self.order_type == OrderType.LIMIT and self.limit_price is None:
            raise ValueError("Limit price must be set for LIMIT orders.")
        return True
