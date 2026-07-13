import uuid
from datetime import datetime
from typing import SupportsFloat, SupportsIndex, TypedDict, cast

from share.utils.utc_time import utc_now

from .i_order import JsonDict
from .i_portfolio import IPortfolio
from .i_reconciler import IReconciler
from .i_trade import ITrade


class PositionDifference(TypedDict):
    actual: float
    expected: float
    difference: float


class ReconciliationRecord(TypedDict):
    reconciliation_id: str
    timestamp: datetime
    has_discrepancies: bool
    position_differences: dict[str, PositionDifference]
    cash_difference: float
    tolerance: float
    trades_count: int


def _float_config(config: JsonDict, key: str, default: float) -> float:
    value = config.get(key, default)
    return float(cast(str | bytes | bytearray | SupportsFloat | SupportsIndex, value))


class SimpleReconciler(IReconciler):
    """简单对账器实现"""

    def __init__(self, config: JsonDict | None = None) -> None:
        self.config: JsonDict = config or {}
        self.tolerance: float = _float_config(self.config, "tolerance", 0.001)  # 容差率
        self.reconciliation_history: list[ReconciliationRecord] = []

    def reconcile(
        self,
        portfolio: IPortfolio,
        expected_positions: dict[str, float],
        executed_trades: list[ITrade],
    ) -> JsonDict:
        """执行对账"""
        # 获取实际持仓
        actual_positions = portfolio.get_all_positions()

        # 检查仓位差异
        all_symbols = set(actual_positions.keys()) | set(expected_positions.keys())
        differences: dict[str, PositionDifference] = {}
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
        # 注意: 这里简化处理, 实际应用中需要更复杂的现金对账逻辑
        cash_change_from_trades = sum(
            trade.executed_price
            * trade.executed_quantity
            * (-1 if getattr(trade.order, "side", "buy") == "buy" else 1)
            - float(trade.fees or 0.0)
            for trade in executed_trades
        )

        # 假设 portfolio 有 cash 属性
        actual_cash = getattr(portfolio, "cash", 0)
        # 假设需要一个期望的 cash, 这里简化为 0
        expected_cash = 0
        cash_difference = actual_cash - expected_cash + cash_change_from_trades

        if abs(cash_difference) > self.tolerance:
            has_discrepancies = True

        # 生成对账结果
        result: ReconciliationRecord = {
            "reconciliation_id": str(uuid.uuid4()),
            "timestamp": utc_now(),
            "has_discrepancies": has_discrepancies,
            "position_differences": differences,
            "cash_difference": cash_difference,
            "tolerance": self.tolerance,
            "trades_count": len(executed_trades),
        }

        # 保存到历史记录
        self.reconciliation_history.append(result)

        return dict(result)

    def generate_reconciliation_report(self) -> JsonDict:
        """生成对账报告"""
        if not self.reconciliation_history:
            return {
                "status": "no_reconciliation_history",
                "message": "No reconciliation has been performed yet",
            }

        # 获取最新的对账结果
        latest_reconciliation = self.reconciliation_history[-1]

        # 生成报告
        report: JsonDict = {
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
