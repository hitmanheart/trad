from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

from .i_portfolio import IPortfolio
from .i_trade import ITrade


class IReconciler(ABC):
    """对账接口定义"""

    @abstractmethod
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """
        初始化对账器

        Args:
            config: 配置参数，可选
        """
        raise NotImplementedError

    @abstractmethod
    def reconcile(
        self,
        portfolio: IPortfolio,
        expected_positions: Dict[str, float],
        executed_trades: List[ITrade],
    ) -> Dict[str, Any]:
        """
        执行对账

        Args:
            portfolio: 当前持仓
            expected_positions: 期望持仓
            executed_trades: 执行的成交

        Returns:
            对账结果字典，包含偏差信息等
        """
        raise NotImplementedError

    @abstractmethod
    def generate_reconciliation_report(self) -> Dict[str, Any]:
        """
        生成对账报告

        Returns:
            对账报告字典
        """
        raise NotImplementedError
