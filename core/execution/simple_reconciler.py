import uuid

from datetime import datetime
from typing import Any, Dict, List, Optional

from .i_portfolio import IPortfolio
from .i_reconciler import IReconciler
from .i_trade import ITrade


class SimpleReconciler(IReconciler):
    """简单对账器实现"""

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or {}
        self.tolerance = self.config.get("tolerance", 0.001)  # 容差率
        self.reconciliation_history: List[Dict[str, Any]] = []

    def reconcile(
        self, portfolio: IPortfolio, expected_positions: Dict[str, float], executed_trades: List[ITrade]
    ) -> Dict[str, Any]:
        """
        执行对账
        """
        reconciliation_id = str(uuid.uuid4())
        timestamp = datetime.now()

        # 获取实际持仓
        actual_positions = portfolio.get_all_positions()
        actual_cash = portfolio.get_cash()

        # 计算差异
        differences = {}
        all_symbols = set(actual_positions.keys()).union(set(expected_positions.keys()))

        for symbol in all_symbols:
            actual = actual_positions.get(symbol, 0.0)
            expected = expected_positions.get(symbol, 0.0)
            diff = actual - expected
            if abs(diff) > self.tolerance:
                differences[symbol] = {"actual": actual, "expected": expected, "difference": diff}

        # 检查现金差异
        # 注意：这里简化处理，实际应用中需要更复杂的现金对账逻辑
        cash_diff = actual_cash - sum(
            trade.executed_price * trade.executed_quantity * (-1 if trade.order.side == "buy" else 1) - trade.fees
            for trade in executed_trades
        )

        has_discrepancies = len(differences) > 0 or abs(cash_diff) > self.tolerance

        # 生成对账结果
        result = {
            "reconciliation_id": reconciliation_id,
            "timestamp": timestamp.isoformat(),
            "has_discrepancies": has_discrepancies,
            "position_differences": differences,
            "cash_difference": cash_diff,
            "tolerance": self.tolerance,
            "trades_count": len(executed_trades),
        }

        # 保存到历史记录
        self.reconciliation_history.append(result)

        return result

    def generate_reconciliation_report(self) -> Dict[str, Any]:
        """
        生成对账报告
        """
        if not self.reconciliation_history:
            return {"status": "no_reconciliation_history", "message": "No reconciliation has been performed yet"}

        # 获取最新的对账结果
        latest_reconciliation = self.reconciliation_history[-1]

        # 生成报告
        report = {
            "status": "success",
            "latest_reconciliation_id": latest_reconciliation["reconciliation_id"],
            "latest_reconciliation_time": latest_reconciliation["timestamp"],
            "has_discrepancies": latest_reconciliation["has_discrepancies"],
            "discrepancies_count": len(latest_reconciliation["position_differences"]),
            "total_reconciliations": len(self.reconciliation_history),
        }

        if latest_reconciliation["has_discrepancies"]:
            report["discrepancies_summary"] = {
                "positions": [
                    {"symbol": symbol, "difference": info["difference"]}
                    for symbol, info in latest_reconciliation["position_differences"].items()
                ],
                "cash_difference": latest_reconciliation["cash_difference"],
            }

        return report
