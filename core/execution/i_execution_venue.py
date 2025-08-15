from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

from .i_order import IOrder
from .i_portfolio import IPortfolio
from .i_trade import ITrade


class IExecutionVenue(ABC):
    """撮合接口定义"""

    @abstractmethod
    def __init__(self, venue_id: str, config: Optional[Dict[str, Any]] = None):
        """
        初始化撮合引擎

        Args:
            venue_id: 撮合引擎ID
            config: 配置参数，可选
        """

    @abstractmethod
    def match(self, orders: List[IOrder], portfolio: IPortfolio, market_data: Dict[str, Any]) -> List[ITrade]:
        """
        撮合订单

        Args:
            orders: 订单列表
            portfolio: 当前持仓
            market_data: 市场数据

        Returns:
            成交列表
        """

    @abstractmethod
    def get_execution_report(self) -> Dict[str, Any]:
        """
        获取执行报告

        Returns:
            执行报告字典，包含执行偏差、成交率、滑点bps等
        """
