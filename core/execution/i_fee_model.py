from abc import ABC, abstractmethod
from typing import Any, Dict, Optional

from .i_trade import ITrade


class IFeeModel(ABC):
    """费用模型接口定义"""

    @abstractmethod
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """
        初始化费用模型

        Args:
            config: 配置参数，可选
        """

    @abstractmethod
    def calculate_fee(self, trade: ITrade) -> float:
        """
        计算交易费用

        Args:
            trade: 成交

        Returns:
            费用值
        """

    @abstractmethod
    def to_dict(self) -> Dict[str, Any]:
        """
        将模型参数转换为字典

        Returns:
            模型参数字典
        """
