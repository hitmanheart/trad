from abc import ABC, abstractmethod
from typing import Any, Dict, Optional

from .i_order import IOrder


class ISlippageModel(ABC):
    """滑点模型接口定义"""

    @abstractmethod
    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        """
        初始化滑点模型

        Args:
            config: 配置参数，可选
        """
        raise NotImplementedError

    @abstractmethod
    def calculate_slippage(self, order: IOrder, market_data: Dict[str, Any]) -> float:
        """
        计算滑点

        Args:
            order: 订单
            market_data: 市场数据

        Returns:
            滑点值（价格单位）
        """
        raise NotImplementedError

    @abstractmethod
    def to_dict(self) -> Dict[str, Any]:
        """
        将模型参数转换为字典

        Returns:
            模型参数字典
        """
        raise NotImplementedError
