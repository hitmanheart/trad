#!/usr/bin/env python3
"""
交易计划生成器模块
"""

import logging
from typing import Any

logger = logging.getLogger(__name__)


class Planner:
    """交易计划生成器类"""

    def __init__(
        self,
        rebalance_policy: Any | None = None,
        risk_manager: Any | None = None,
        signal_converter: Any | None = None,
        transaction_cost_rate: float = 0.001,
        max_order_size: float = 0.1,
        min_order_size: float = 0.001,
        execution_batches: int = 3,
        cash_buffer_ratio: float = 0.05,
    ):
        """
        初始化交易计划生成器

        参数:
        rebalance_policy: 再平衡策略
        risk_manager: 风险管理器
        signal_converter: 信号转换器
        transaction_cost_rate: 交易成本率
        max_order_size: 单笔最大订单比例
        min_order_size: 单笔最小订单比例
        execution_batches: 执行批次
        cash_buffer_ratio: 现金缓冲比例
        """
        self.rebalance_policy = rebalance_policy
        self.risk_manager = risk_manager
        self.signal_converter = signal_converter
        self.transaction_cost_rate = transaction_cost_rate
        self.max_order_size = max_order_size
        self.min_order_size = min_order_size
        self.execution_batches = execution_batches
        self.cash_buffer_ratio = cash_buffer_ratio

        logger.info("交易计划生成器初始化完成")

    def generate_plan(self, signals: dict[str, Any], portfolio: dict[str, Any]) -> dict[str, Any]:
        """
        生成交易计划

        Args:
            signals: 交易信号
            portfolio: 当前投资组合

        Returns:
            交易计划字典
        """
        try:
            if not signals:
                return {"orders": [], "total_value": 0.0, "status": "no_signals"}

            # 风险检查
            risk_check = self._check_risk(signals, portfolio)
            if not risk_check["passed"]:
                return {
                    "orders": [],
                    "total_value": 0.0,
                    "status": "risk_blocked",
                    "reason": risk_check["reason"],
                }

            # 生成订单
            orders = self._generate_orders(signals, portfolio)

            # 优化执行
            optimized_orders = self._optimize_execution(orders)

            # 计算总价值
            total_value = sum(order.get("value", 0.0) for order in optimized_orders)

            return {
                "orders": optimized_orders,
                "total_value": total_value,
                "status": "success",
                "execution_batches": self.execution_batches,
            }

        except Exception as e:
            logger.error(f"生成交易计划时发生错误: {e}")
            return {"orders": [], "total_value": 0.0, "status": "error", "error": str(e)}

    def _check_risk(self, signals: dict[str, Any], portfolio: dict[str, Any]) -> dict[str, Any]:
        """风险检查"""
        try:
            if self.risk_manager:
                return self.risk_manager.check_risk(signals, portfolio)

            # 默认风险检查
            total_exposure = 0.0
            for symbol, signal in signals.items():
                position = signal.get("target_position", 0.0)
                total_exposure += abs(position)
                # 记录每个symbol的风险敞口用于调试
                logger.debug(f"Symbol {symbol} position: {position}")

            if total_exposure > 1.0:  # 总敞口不能超过100%
                return {"passed": False, "reason": f"总敞口过高: {total_exposure:.2%}"}

            return {"passed": True, "reason": ""}

        except Exception as e:
            logger.error(f"风险检查时发生错误: {e}")
            return {"passed": False, "reason": f"风险检查错误: {e}"}

    def _generate_orders(
        self, signals: dict[str, Any], portfolio: dict[str, Any]
    ) -> list[dict[str, Any]]:
        """生成订单"""
        orders = []

        try:
            current_positions = portfolio.get("positions", {})
            total_value = portfolio.get("total_value", 100000.0)

            for symbol, signal in signals.items():
                target_position = signal.get("target_position", 0.0)
                current_position = current_positions.get(symbol, 0.0)

                # 计算需要调整的仓位
                position_change = target_position - current_position

                if abs(position_change) < self.min_order_size:
                    continue  # 变化太小，忽略

                # 限制单笔订单大小
                if abs(position_change) > self.max_order_size:
                    position_change = self.max_order_size * (1 if position_change > 0 else -1)

                # 计算订单价值
                order_value = abs(position_change) * total_value

                # 考虑交易成本
                transaction_cost = order_value * self.transaction_cost_rate

                order = {
                    "symbol": symbol,
                    "action": "buy" if position_change > 0 else "sell",
                    "position_change": position_change,
                    "value": order_value,
                    "transaction_cost": transaction_cost,
                    "priority": signal.get("confidence", 0.5),
                    "signal_strength": signal.get("combined_signal", 0.0),
                }

                orders.append(order)

        except Exception as e:
            logger.error(f"生成订单时发生错误: {e}")

        return orders

    def _optimize_execution(self, orders: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """优化执行顺序"""
        try:
            if not orders:
                return orders

            # 按优先级和信号强度排序
            sorted_orders = sorted(
                orders,
                key=lambda x: (x.get("priority", 0.0), abs(x.get("signal_strength", 0.0))),
                reverse=True,
            )

            # 分批执行
            batch_size = max(1, len(sorted_orders) // self.execution_batches)

            for i, order in enumerate(sorted_orders):
                order["batch"] = i // batch_size + 1
                order["execution_order"] = i + 1

            return sorted_orders

        except Exception as e:
            logger.error(f"优化执行时发生错误: {e}")
            return orders

    def update_config(self, new_config: dict[str, Any]):
        """更新配置参数"""
        if "transaction_cost_rate" in new_config:
            self.transaction_cost_rate = new_config["transaction_cost_rate"]
        if "max_order_size" in new_config:
            self.max_order_size = new_config["max_order_size"]
        if "min_order_size" in new_config:
            self.min_order_size = new_config["min_order_size"]
        if "execution_batches" in new_config:
            self.execution_batches = new_config["execution_batches"]
        if "cash_buffer_ratio" in new_config:
            self.cash_buffer_ratio = new_config["cash_buffer_ratio"]

        logger.info(f"配置已更新: {new_config}")

    def get_status(self) -> dict[str, Any]:
        """获取计划器状态"""
        return {
            "planner_name": "Planner",
            "transaction_cost_rate": self.transaction_cost_rate,
            "max_order_size": self.max_order_size,
            "min_order_size": self.min_order_size,
            "execution_batches": self.execution_batches,
            "cash_buffer_ratio": self.cash_buffer_ratio,
            "has_risk_manager": self.risk_manager is not None,
            "has_signal_converter": self.signal_converter is not None,
        }


def create_planner(config: dict[str, Any] | None = None) -> Planner:
    """
    创建交易计划生成器实例

    Args:
        config: 配置参数

    Returns:
        Planner实例
    """
    if config:
        return Planner(**config)
    return Planner()
