import uuid
from datetime import datetime
from typing import Any, cast

from .i_portfolio import IPortfolio
from .i_reconciler import IReconciler
from .i_trade import ITrade


class SimpleReconciler(IReconciler):
    """简单对账器实现"""

    def __init__(self, config: dict[str, Any] | None = None):
        self.config = config or {}
        self.tolerance = self.config.get(
            "tolerance",
            0.001,
        )  # 容差
        self.reconciliation_history: list[dict[str, Any]] = []

    def reconcile(
        self,
        portfolio: IPortfolio,
        expected_positions: dict[str, float],
        executed_trades: list[ITrade],
    ) -> dict[str, Any]:
        """对账"""
        # 获取实际持仓
        actual_positions = portfolio.get_all_positions()

        # 检查持仓差异
        all_symbols = set(actual_positions.keys()) | set(expected_positions.keys())
        differences = {}
        has_discrepancies = False

        for symbol in all_symbols:
            actual_qty = actual_positions.get(symbol, 0)
            expected_qty = expected_positions.get(symbol, 0)
            diff = actual_qty - expected_qty

            if abs(diff) > self.tolerance:
                differences[symbol] = {
                    "actual": actual_qty,
                    "expected": expected_qty,
                    "difference": diff,
                }
                has_discrepancies = True

        # 检查现金差异
        # 注意: 这里简化处理，实际应用中最需要更复杂的实现逻辑
        cash_change_from_trades = 0.0
        for trade in executed_trades:
            # 类型转换，因为实际使用的PaperTradingTrade有这些属性
            trade_obj = cast("Any", trade)
            cash_change_from_trades += (
                trade_obj.executed_price
                * trade_obj.executed_quantity
                * (-1 if trade_obj.order.side == "buy" else 1)
                - trade_obj.fees
            )

        # 假设portfolio有cash属性
        actual_cash = getattr(portfolio, "cash", 0)
        # 假设要一个期望的cash，这里简化为0
        expected_cash = 0
        cash_difference = actual_cash - expected_cash + cash_change_from_trades

        if abs(cash_difference) > self.tolerance:
            has_discrepancies = True

        # 生成对账结果
        result = {
            "reconciliation_id": str(uuid.uuid4()),
            "timestamp": datetime.utcnow(),
            "has_discrepancies": has_discrepancies,
            "position_differences": differences,
            "cash_difference": cash_difference,
            "tolerance": self.tolerance,
            "trades_count": len(executed_trades),
        }

        # 保存对账历史
        self.reconciliation_history.append(result)

        return result

    def generate_reconciliation_report(self) -> dict[str, Any]:
        """生成对账报告"""
        if not self.reconciliation_history:
            return {
                "status": "no_reconciliation_history",
                "message": "No reconciliation has been performed yet",
            }

        # 获取最新的对账结果
        latest_reconciliation = self.reconciliation_history[-1]

        # 生成报告
        report = {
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
