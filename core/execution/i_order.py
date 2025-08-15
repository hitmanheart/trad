from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, Dict, Optional


class IOrder(ABC):
    """订单接口定义"""

    @abstractmethod
    def __init__(
        self,
        symbol: str,
        quantity: float,
        price: float,
        order_type: str,
        side: str,
        timestamp: datetime,
        order_id: Optional[str] = None,
        tags: Optional[Dict[str, Any]] = None,
    ):
        """
        初始化订单

        Args:
            symbol: 股票代码
            quantity: 数量
            price: 价格
            order_type: 订单类型（如'market', 'limit'）
            side: 买卖方向（'buy'或'sell'）
            timestamp: 订单创建时间
            order_id: 订单ID，可选
            tags: 额外标签，可选
        """

    @abstractmethod
    def to_dict(self) -> Dict[str, Any]:
        """将订单转换为字典"""

    @abstractmethod
    def validate(self) -> bool:
        """验证订单有效性"""
