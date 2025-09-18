from typing import Any

import numpy as np
import pandas as pd

from core.audit import audit_logger
from core.logging.log_config import get_logger

# 统一日志
logger = get_logger(__name__)


class RebalancePolicy:
    """
    资产组合再平衡策略类
    负责根据市场环境、风险偏好和策略表现动态调整资产配置
    """

    def __init__(
        self,
        rebalance_frequency: str = "weekly",  # 'daily', 'weekly', 'monthly', 'quarterly'
        risk_tolerance: float = 0.5,  # 风险容忍度 (0-1)
        target_allocation: dict[str, float] | None = None,
        max_deviation: float = 0.05,
    ):  # 最大偏离目标配置的比例
        """
        初始化再平衡策略

        参数:
        rebalance_frequency: 再平衡频率
        risk_tolerance: 风险容忍度 (0-1)
        target_allocation: 目标资产配置
        max_deviation: 最大偏离目标配置的比例
        """
        self.rebalance_frequency = rebalance_frequency
        self.risk_tolerance = risk_tolerance
        self.target_allocation = target_allocation or {
            "stock": 0.6,  # 股票
            "bond": 0.3,  # 债券
            "cash": 0.1,  # 现金
        }
        self.max_deviation = max_deviation
        self.last_rebalance_date = None

    def should_rebalance(self, current_date: pd.Timestamp, portfolio: dict[str, float]) -> bool:
        """
        检查是否需要进行再平衡

        参数:
        current_date: 当前日期
        portfolio: 当前投资组合

        返回:
        是否需要再平衡
        """
        # 检查是否到了再平衡时间
        if self.last_rebalance_date is None:
            return True

        time_diff = current_date - self.last_rebalance_date
        # 根据频率检查是否需要再平衡
        if (
            (self.rebalance_frequency == "daily" and time_diff.days >= 1)
            or (self.rebalance_frequency == "weekly" and time_diff.days >= 7)
            or (self.rebalance_frequency == "monthly" and time_diff.days >= 30)
            or (self.rebalance_frequency == "quarterly" and time_diff.days >= 90)
        ):
            return True

        # 检查是否偏离目标配置过多
        total_value = sum(portfolio.values())
        if total_value == 0:
            return False

        for asset_class, current_value in portfolio.items():
            current_weight = current_value / total_value
            target_weight = self.target_allocation.get(asset_class, 0)
            if abs(current_weight - target_weight) > self.max_deviation:
                if asset_class in self.target_allocation:
                    logger.info(
                        f"资产类别 {asset_class} 偏离目标配置过多: "
                        f"当前{current_weight:.2f}, 目标{target_weight:.2f}"
                    )
                    return True

        return False

    def check_rebalance_needed(
        self,
        portfolio: dict[str, float],
        signals: dict[str, dict[str, Any]],
        market_data: pd.DataFrame,
    ) -> bool:
        """
        兼容包装：检查是否需要再平衡。
        - 将实际持仓结构聚合为资产类别视图（stock/cash），复用 should_rebalance 逻辑。
        - 最小入侵：不引入新依赖，不修改外部契约。
        """
        try:
            # 推断当前日期（优先使用市场数据中最近一行的日期列或索引）
            if isinstance(market_data.index, pd.DatetimeIndex) and len(market_data.index) > 0:
                current_date = market_data.index[-1]
            else:
                current_date = pd.Timestamp.now()

            # 聚合 portfolio
            agg_portfolio = {"stock": 0.0, "cash": 0.0}
            if isinstance(portfolio, dict) and "assets" in portfolio:
                for _sym, pos in portfolio["assets"].items():
                    try:
                        asset_type = "stock"  # 简化处理，后续可扩展
                        agg_portfolio[asset_type] += float(pos.get("market_value", 0.0))
                    except Exception as e:
                        logger.warning(
                            f"Error processing position for {_sym} in check_rebalance_needed: {e}"
                        )
                        continue
                # 已是聚合视图或简单视图，直接复用
                return self.should_rebalance(current_date, agg_portfolio)
            else:
                return self.should_rebalance(current_date, portfolio)
        except Exception:
            # 任何异常均回退为不强制再平衡，保持稳健
            return False

    def adjust_for_rebalance(
        self,
        portfolio: dict[str, float],
        signals: dict[str, dict[str, Any]],
        market_data: pd.DataFrame,
    ) -> dict[str, dict[str, Any]]:
        """
        兼容包装：基于 calculate_rebalance 的结果对 signals 进行最小化调整。
        规则：
        - 仅调整各标的的 signal["target_position"], 不修改其它字段与键集合。
        - 统一按比例缩放到目标股票权重，不改变相对权重结构。
        """
        # 审计：记录再平衡前的状态
        audit_logger.log(
            "rebalance_policy.adjust.before",
            {
                "portfolio": portfolio,
                "signals": signals,
                "params": {
                    "rebalance_frequency": self.rebalance_frequency,
                    "risk_tolerance": self.risk_tolerance,
                    "max_deviation": self.max_deviation,
                },
            },
        )

        try:
            # 组合聚合
            total_value = 0
            stock_value = 0
            if isinstance(portfolio, dict) and "assets" in portfolio:
                for _sym, pos in portfolio["assets"].items():
                    try:
                        market_value = float(pos.get("market_value", 0.0))
                        total_value += market_value
                        # 假设都是股票
                        stock_value += market_value
                    except Exception as e:
                        logger.warning(
                            f"Error processing position for {_sym} in adjust_for_rebalance: {e}"
                        )
                        continue

            target_stock_weight = self.target_allocation.get("stock", 0.6)
            target_stock_value = total_value * target_stock_weight

            planned_stock_value = 0
            for _sym, sig in signals.items():
                planned_stock_value += total_value * float(sig.get("target_position", 0.0))

            # 计算缩放因子：将计划股票价值缩放至目标股票价值
            if planned_stock_value > 0:
                scale_factor = target_stock_value / planned_stock_value
                # 仅缩放 target_position，保持其它字段不变且不增删标的
                adjusted_signals: dict[str, dict[str, Any]] = {}
                for sym, sig in signals.items():
                    new_sig = sig.copy()
                    new_sig["target_position"] = (
                        float(sig.get("target_position", 0.0)) * scale_factor
                    )
                    adjusted_signals[sym] = new_sig

                # 审计：记录再平衡后的状态
                audit_logger.log(
                    "rebalance_policy.adjust.after", {"adjusted_signals": adjusted_signals}
                )
                return adjusted_signals
            else:
                return signals

        except Exception as e:
            # 审计：记录异常
            audit_logger.log("rebalance_policy.adjust.error", {"error": str(e)})
            # 出错回退：不做调整
            logger.error(f"Error during adjust_for_rebalance: {e}", exc_info=True)
            return signals

    def calculate_rebalance(
        self, portfolio: dict[str, float], market_env: str = "normal"
    ) -> dict[str, float]:
        """
        计算再平衡调整

        参数:
        portfolio: 当前投资组合
        market_env: 当前市场环境 ('normal', 'bull', 'bear', 'volatile')

        返回:
        再平衡调整指令 {资产类别: 调整比例}
        """
        adjusted_target = self._adjust_target_for_market_env(market_env)
        total_value = sum(portfolio.values())
        adjustments = {}

        if total_value == 0:
            return adjustments

        for asset_class, target_weight in adjusted_target.items():
            current_value = portfolio.get(asset_class, 0)
            current_weight = current_value / total_value
            adjustment = target_weight - current_weight
            adjustments[asset_class] = adjustment * total_value

        logger.info(f"计算再平衡调整完成: {adjustments}")
        return adjustments

    def _adjust_target_for_market_env(self, market_env: str) -> dict[str, float]:
        """
        根据市场环境调整目标配置

        参数:
        market_env: 当前市场环境

        返回:
        调整后的目标配置
        """
        adjusted_target = self.target_allocation.copy()
        if market_env == "bull":
            # 牛市增加股票配置
            stock_increase = 0.1 * (1 - self.risk_tolerance)
            adjusted_target["stock"] = min(0.9, adjusted_target["stock"] + stock_increase)
            adjusted_target["bond"] = max(0.05, adjusted_target["bond"] - stock_increase * 0.7)
            adjusted_target["cash"] = max(0.05, adjusted_target["cash"] - stock_increase * 0.3)
        elif market_env == "bear":
            # 熊市减少股票配置
            stock_decrease = 0.1 * self.risk_tolerance
            adjusted_target["stock"] = max(0.1, adjusted_target["stock"] - stock_decrease)
            adjusted_target["bond"] = min(0.8, adjusted_target["bond"] + stock_decrease * 0.7)
            adjusted_target["cash"] = min(0.5, adjusted_target["cash"] + stock_decrease * 0.3)
        elif market_env == "volatile":
            # 波动市场增加现金配置
            cash_increase = 0.15 * self.risk_tolerance
            adjusted_target["cash"] = min(0.6, adjusted_target["cash"] + cash_increase)
            adjusted_target["stock"] = max(0.3, adjusted_target["stock"] - cash_increase * 0.5)
            adjusted_target["bond"] = max(0.3, adjusted_target["bond"] - cash_increase * 0.5)

        logger.info(f"根据市场环境 {market_env} 调整目标配置: {adjusted_target}")
        return adjusted_target

    def execute_rebalance(
        self, portfolio: dict[str, float], adjustments: dict[str, float], current_date: pd.Timestamp
    ) -> dict[str, float]:
        """
        执行再平衡

        参数:
        portfolio: 当前投资组合
        adjustments: 调整指令
        current_date: 当前日期

        返回:
        再平衡后的投资组合
        """
        new_portfolio = portfolio.copy()
        for asset_class, adjustment in adjustments.items():
            if asset_class in new_portfolio:
                new_portfolio[asset_class] += adjustment
            else:
                new_portfolio[asset_class] = adjustment

        # 确保没有负资产
        for asset_class, value in list(new_portfolio.items()):
            if value < 0:
                logger.warning(f"再平衡后 {asset_class} 资产为负: {value}")
                new_portfolio[asset_class] = 0

        self.last_rebalance_date = current_date
        logger.info(f"执行再平衡完成，新投资组合: {new_portfolio}")
        return new_portfolio

    def update_risk_tolerance(self, new_risk_tolerance: float) -> None:
        """
        更新风险容忍度

        参数:
        new_risk_tolerance: 新的风险容忍度 (0-1)
        """
        if 0 <= new_risk_tolerance <= 1:
            self.risk_tolerance = new_risk_tolerance
            logger.info(f"更新风险容忍度为: {new_risk_tolerance}")
        else:
            logger.error(f"无效的风险容忍度: {new_risk_tolerance}，必须在0-1之间")

    def update_target_allocation(self, new_target: dict[str, float]) -> None:
        """
        更新目标资产配置

        参数:
        new_target: 新的目标资产配置
        """
        total = sum(new_target.values())
        if not np.isclose(total, 1.0):
            logger.error(f"无效的目标配置: 总和为 {total}，必须接近1.0")
            return

        self.target_allocation = new_target
        logger.info(f"更新目标资产配置为: {new_target}")
