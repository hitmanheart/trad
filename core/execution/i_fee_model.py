from abc import ABC, abstractmethod
from typing import Any

from .i_trade import ITrade


class IFeeModel(ABC):
    """费用模型接口定义"""

    @abstractmethod
    def __init__(self, config: dict[str, Any] | None = None) -> None:
        """
        初始化费用模型

        Args:
            config: 配置参数，可选
        """
        raise NotImplementedError

    @abstractmethod
    def calculate_fee(self, trade: ITrade) -> float:
        """
        计算交易费用

        Args:
            trade: 成交

        Returns:
            费用值
        """
        raise NotImplementedError

    @abstractmethod
    def to_dict(self) -> dict[str, Any]:
        """
        将模型参数转换为字典

        Returns:
            模型参数字典
        """
        raise NotImplementedError
