from typing import Dict, Optional

import numpy as np
import pandas as pd

from utils.log_config import get_logger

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
        target_allocation: Optional[Dict[str, float]] = None,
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
        logger.info(f"再平衡策略初始化完成: 频率={rebalance_frequency}, 风险容忍度={risk_tolerance}")

    def should_rebalance(self, current_date: pd.Timestamp, portfolio: Dict[str, float]) -> bool:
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

        # 根据频率检查是否需要再平衡
        time_diff = current_date - self.last_rebalance_date
        if (
            (self.rebalance_frequency == "daily" and time_diff.days >= 1)
            or (self.rebalance_frequency == "weekly" and time_diff.days >= 7)
            or (self.rebalance_frequency == "monthly" and time_diff.days >= 30)
            or (self.rebalance_frequency == "quarterly" and time_diff.days >= 90)
        ):
            return True

        # 检查是否偏离目标配置过多
        total_value = sum(portfolio.values())
        for asset_class, value in portfolio.items():
            if asset_class in self.target_allocation:
                current_weight = value / total_value
                target_weight = self.target_allocation[asset_class]
                if abs(current_weight - target_weight) > self.max_deviation:
                    logger.info(
                        f"资产类别 {asset_class} 偏离目标配置过多: 当前{current_weight:.2f}, 目标{target_weight:.2f}"
                    )
                    return True

        return False

    def calculate_rebalance(self, portfolio: Dict[str, float], market_env: str = "normal") -> Dict[str, float]:
        """
        计算再平衡调整

        参数:
            portfolio: 当前投资组合
            market_env: 当前市场环境 ('normal', 'bull', 'bear', 'volatile')

        返回:
            再平衡调整指令 {资产类别: 调整比例}
        """
        total_value = sum(portfolio.values())
        current_allocation = {k: v / total_value for k, v in portfolio.items()}
        adjustments = {}

        # 根据市场环境调整目标配置
        adjusted_target = self._adjust_target_for_market_env(market_env)

        # 计算调整量
        for asset_class, target_weight in adjusted_target.items():
            current_weight = current_allocation.get(asset_class, 0)
            adjustment = target_weight - current_weight
            if abs(adjustment) > 0.001:  # 忽略微小调整
                adjustments[asset_class] = adjustment * total_value

        logger.info(f"计算再平衡调整完成: {adjustments}")
        return adjustments

    def _adjust_target_for_market_env(self, market_env: str) -> Dict[str, float]:
        """
        根据市场环境调整目标配置

        参数:
            market_env: 当前市场环境

        返回:
            调整后的目标配置
        """
        adjusted_target = self.target_allocation.copy()

        # 根据市场环境调整配置
        if market_env == "bull":
            # 牛市增加股票配置
            stock_increase = min(0.2, (1 - self.risk_tolerance) * 0.5)
            adjusted_target["stock"] = min(0.9, adjusted_target["stock"] + stock_increase)
            adjusted_target["bond"] = max(0.05, adjusted_target["bond"] - stock_increase * 0.7)
            adjusted_target["cash"] = max(0.05, adjusted_target["cash"] - stock_increase * 0.3)
        elif market_env == "bear":
            # 熊市减少股票配置
            stock_decrease = min(0.2, self.risk_tolerance * 0.5)
            adjusted_target["stock"] = max(0.1, adjusted_target["stock"] - stock_decrease)
            adjusted_target["bond"] = min(0.8, adjusted_target["bond"] + stock_decrease * 0.7)
            adjusted_target["cash"] = min(0.5, adjusted_target["cash"] + stock_decrease * 0.3)
        elif market_env == "volatile":
            # 波动市场增加现金配置
            cash_increase = min(0.1, self.risk_tolerance * 0.3)
            adjusted_target["cash"] = min(0.3, adjusted_target["cash"] + cash_increase)
            adjusted_target["stock"] = max(0.3, adjusted_target["stock"] - cash_increase * 0.5)
            adjusted_target["bond"] = max(0.3, adjusted_target["bond"] - cash_increase * 0.5)

        logger.info(f"根据市场环境 {market_env} 调整目标配置: {adjusted_target}")
        return adjusted_target

    def execute_rebalance(
        self, portfolio: Dict[str, float], adjustments: Dict[str, float], current_date: pd.Timestamp
    ) -> Dict[str, float]:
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

    def update_target_allocation(self, new_target: Dict[str, float]) -> None:
        """
        更新目标资产配置

        参数:
            new_target: 新的目标资产配置
        """
        # 检查配置是否有效
        total = sum(new_target.values())
        if not np.isclose(total, 1.0, atol=0.01):
            logger.error(f"无效的目标配置: 总和为 {total}，必须接近1.0")
            return

        self.target_allocation = new_target
        logger.info(f"更新目标资产配置为: {new_target}")
