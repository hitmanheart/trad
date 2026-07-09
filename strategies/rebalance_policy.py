from collections.abc import Mapping

import numpy as np
import pandas as pd

from zinfra.base.audit import AuditAction, audit_logger
from zinfra.logging import get_logger

# 全局日志
logger = get_logger(__name__)
SignalPayload = dict[str, object]
SignalMap = dict[str, SignalPayload]
REBALANCE_POLICY_POSITION_PARSE_EXCEPTIONS = (
    AttributeError,
    TypeError,
    ValueError,
    OverflowError,
)
REBALANCE_POLICY_DEFENSIVE_EXCEPTIONS = (
    AttributeError,
    KeyError,
    RuntimeError,
    TypeError,
    ValueError,
    ZeroDivisionError,
)


class RebalancePolicy:
    """资产组合再平衡策略类
    负责根据市场环境、风险偏好和策略信号动态调整资产配置
    """

    def __init__(
        self,
        rebalance_frequency: str = "weekly",  # 'daily', 'weekly', 'monthly', 'quarterly'
        risk_tolerance: float = 0.5,  # 风险容忍度(0-1)
        target_allocation: dict[str, float] | None = None,
        max_deviation: float = 0.05,
    ):  # 最大偏离目标配置的百分比
        """初始化再平衡策略

        参数:
        rebalance_frequency: 再平衡频率
        risk_tolerance: 风险容忍度(0-1)
        target_allocation: 目标资产配置
        max_deviation: 最大偏离目标配置的百分比
        """
        self.rebalance_frequency = rebalance_frequency
        self.risk_tolerance = risk_tolerance
        self.target_allocation = target_allocation or {
            "stock": 0.6,  # 股票
            "bond": 0.3,  # 债券
            "cash": 0.1,  # 现金
        }
        self.max_deviation = max_deviation
        self.last_rebalance_date: pd.Timestamp | None = None

    @staticmethod
    def _assets_from_portfolio(portfolio: Mapping[str, object]) -> Mapping[str, object] | None:
        assets = portfolio.get("assets")
        if isinstance(assets, Mapping):
            return assets
        return None

    @staticmethod
    def _float_from_portfolio_value(value: object) -> float:
        if not isinstance(value, (str, bytes, int, float)):
            raise TypeError("portfolio value must be numeric")
        return float(value)

    @classmethod
    def _market_value_from_position(cls, position: object) -> float:
        if not isinstance(position, Mapping):
            raise TypeError("position must be a mapping")
        return cls._float_from_portfolio_value(position.get("market_value", 0.0))

    @classmethod
    def _numeric_portfolio(cls, portfolio: Mapping[str, object]) -> dict[str, float]:
        return {
            asset_class: cls._float_from_portfolio_value(value)
            for asset_class, value in portfolio.items()
        }

    def should_rebalance(self, current_date: pd.Timestamp, portfolio: dict[str, float]) -> bool:
        """检查是否需要执行再平衡

        参数:
        current_date: 当前日期
        portfolio: 当前投资组合

        返回:
        是否需要再平衡
        """
        # 检查是否达到再平衡时间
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
                        "资产类别 %s 偏离目标配置过多: 当前%.2f, 目标%.2f",
                        asset_class,
                        current_weight,
                        target_weight,
                    )
                    return True

        return False

    def check_rebalance_needed(
        self,
        portfolio: Mapping[str, object],
        signals: SignalMap,
        market_data: pd.DataFrame,
    ) -> bool:
        """检查是否需要再平衡
        - 将复杂投资组合简化为资产类别视图（stock/cash），调用 should_rebalance 逻辑
        - 增加鲁棒性：异常数据容错，不强制外部约束
        """
        try:
            # 推断当前日期：优先从市场数据中获取最新日期索引
            if isinstance(market_data.index, pd.DatetimeIndex) and len(market_data.index) > 0:
                current_date = pd.Timestamp(market_data.index[-1])
            else:
                current_date = pd.Timestamp.now()

            # 聚合 portfolio
            agg_portfolio = {"stock": 0.0, "cash": 0.0}
            assets = self._assets_from_portfolio(portfolio)
            if assets is not None:
                for _sym, pos in assets.items():
                    try:
                        asset_type = "stock"  # 简化处理，后续可扩展
                        agg_portfolio[asset_type] += self._market_value_from_position(pos)
                    except REBALANCE_POLICY_POSITION_PARSE_EXCEPTIONS as e:
                        logger.warning(
                            "Error processing position for %s in check_rebalance_needed: %s",
                            _sym,
                            e,
                        )
                        continue
                # 已聚合为简化视图，直接调用
                return self.should_rebalance(current_date, agg_portfolio)
            return self.should_rebalance(current_date, self._numeric_portfolio(portfolio))
        except REBALANCE_POLICY_DEFENSIVE_EXCEPTIONS:
            # 任何异常都视为不强制再平衡，保持稳定
            return False

    def adjust_for_rebalance(
        self,
        portfolio: Mapping[str, object],
        signals: SignalMap,
        market_data: pd.DataFrame,
    ) -> SignalMap:
        """基于 calculate_rebalance 的结果对 signals 进行微调调整
        注意：
        - 仅调整核心的 signal["target_position"]，不修改其他字段和结构
        - 采用等比例缩放达到目标股票价值，不改变相对权重
        """
        # 审计：记录再平衡前的状态
        audit_logger.log(
            action=AuditAction.EXECUTE,
            resource="rebalance_policy.adjust.before",
            details={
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
            # 计算总值
            total_value = 0.0
            stock_value = 0.0
            assets = self._assets_from_portfolio(portfolio)
            if assets is not None:
                for _sym, pos in assets.items():
                    try:
                        market_value = self._market_value_from_position(pos)
                        total_value += market_value
                        # 假设都是股票
                        stock_value += market_value
                    except REBALANCE_POLICY_POSITION_PARSE_EXCEPTIONS as e:
                        logger.warning(
                            "Error processing position for %s in adjust_for_rebalance: %s",
                            _sym,
                            e,
                        )
                        continue

            target_stock_weight = self.target_allocation.get("stock", 0.6)
            target_stock_value = total_value * target_stock_weight

            planned_stock_value = 0.0
            for _sym, sig in signals.items():
                planned_stock_value += total_value * self._float_from_portfolio_value(
                    sig.get("target_position", 0.0)
                )

            # 计算缩放因子：将计划股票价值缩放到目标股票价值
            if planned_stock_value > 0:
                scale_factor = target_stock_value / planned_stock_value
                # 仅缩放 target_position，保持其他字段和结构不变
                adjusted_signals: SignalMap = {}
                for sym, sig in signals.items():
                    new_sig = sig.copy()
                    new_sig["target_position"] = (
                        self._float_from_portfolio_value(sig.get("target_position", 0.0))
                        * scale_factor
                    )
                    adjusted_signals[sym] = new_sig

                # 审计：记录再平衡后的状态
                audit_logger.log(
                    action=AuditAction.EXECUTE,
                    resource="rebalance_policy.adjust.after",
                    details={"adjusted_signals": adjusted_signals},
                )
                return adjusted_signals
            return signals

        except REBALANCE_POLICY_DEFENSIVE_EXCEPTIONS as e:
            # 审计：记录异常
            audit_logger.log(
                action=AuditAction.EXECUTE,
                resource="rebalance_policy.adjust.error",
                details={"error": str(e)},
            )
            # 遇到错误，不调整
            logger.error("Error during adjust_for_rebalance: %s", e, exc_info=True)
            return signals

    def calculate_rebalance(
        self,
        portfolio: dict[str, float],
        market_env: str = "normal",
    ) -> dict[str, float]:
        """计算再平衡调整量

        参数:
        portfolio: 当前投资组合
        market_env: 当前市场环境 ('normal', 'bull', 'bear', 'volatile')

        返回:
        再平衡调整量{资产类别: 调整金额}
        """
        adjusted_target = self._adjust_target_for_market_env(market_env)
        total_value = sum(portfolio.values())
        adjustments: dict[str, float] = {}

        if total_value == 0:
            return adjustments

        for asset_class, target_weight in adjusted_target.items():
            current_value = portfolio.get(asset_class, 0)
            current_weight = current_value / total_value
            adjustment = target_weight - current_weight
            adjustments[asset_class] = adjustment * total_value

        logger.info("计算再平衡调整量结果: %s", adjustments)
        return adjustments

    def _adjust_target_for_market_env(self, market_env: str) -> dict[str, float]:
        """根据市场环境调整目标配置

        参数:
        market_env: 当前市场环境

        返回:
        调整后的目标配置
        """
        adjusted_target = self.target_allocation.copy()
        if market_env == "bull":
            # 牛市环境增加股票配置
            stock_increase = 0.1 * (1 - self.risk_tolerance)
            adjusted_target["stock"] = min(0.9, adjusted_target["stock"] + stock_increase)
            adjusted_target["bond"] = max(0.05, adjusted_target["bond"] - stock_increase * 0.7)
            adjusted_target["cash"] = max(0.05, adjusted_target["cash"] - stock_increase * 0.3)
        elif market_env == "bear":
            # 熊市环境减少股票配置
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

        logger.info("根据市场环境 %s 调整目标配置: %s", market_env, adjusted_target)
        return adjusted_target

    def execute_rebalance(
        self,
        portfolio: dict[str, float],
        adjustments: dict[str, float],
        current_date: pd.Timestamp,
    ) -> dict[str, float]:
        """执行再平衡操作

        参数:
        portfolio: 当前投资组合
        adjustments: 调整命令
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

        # 清理负值资产
        for asset_class, value in list(new_portfolio.items()):
            if value < 0:
                logger.warning("再平衡后 %s 资产为负: %s", asset_class, value)
                new_portfolio[asset_class] = 0

        self.last_rebalance_date = current_date
        logger.info("执行再平衡完成，新投资组合: %s", new_portfolio)
        return new_portfolio

    def update_risk_tolerance(self, new_risk_tolerance: float) -> None:
        """更新风险容忍度

        参数:
        new_risk_tolerance: 新的风险容忍度(0-1)
        """
        if 0 <= new_risk_tolerance <= 1:
            self.risk_tolerance = new_risk_tolerance
            logger.info("更新风险容忍度为: %s", new_risk_tolerance)
        else:
            logger.error("无效的风险容忍度: %s，应在0-1之间", new_risk_tolerance)

    def update_target_allocation(self, new_target: dict[str, float]) -> None:
        """更新目标资产配置

        参数:
        new_target: 新的目标资产配置
        """
        total = sum(new_target.values())
        if not np.isclose(total, 1.0):
            logger.error("无效的目标配置 总值为%s，应为1.0", total)
            return

        self.target_allocation = new_target
        logger.info("更新目标资产配置为: %s", new_target)
