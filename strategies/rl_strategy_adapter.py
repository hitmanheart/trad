#!/usr/bin/env python3
"""
强化学习策略适配器模块

将强化学习模型适配到交易策略框架中
"""

import logging
from typing import Any

import numpy as np

from strategies.base_trader import BaseTrader

logger = logging.getLogger(__name__)


class RLStrategyAdapter(BaseTrader):
    """强化学习策略适配器类"""

    def __init__(self, model: Any, config: dict[str, Any] | None = None):
        """
        初始化强化学习策略适配器

        Args:
            model: 强化学习模型
            config: 配置参数字典
        """
        super().__init__(config)

        self.model = model
        self.state_dim = config.get("state_dim", 10) if config else 10
        self.action_dim = config.get("action_dim", 3) if config else 3  # buy, sell, hold
        self.lookback_window = config.get("lookback_window", 30) if config else 30

        logger.info("强化学习策略适配器初始化完成")

    def _core_decision_logic(
        self, data: Any, market_data: Any = None, portfolio: Any = None
    ) -> dict[str, Any]:
        """
        核心决策逻辑：使用强化学习模型生成交易信号

        Args:
            data: 市场数据
            market_data: 市场环境数据
            portfolio: 投资组合状态

        Returns:
            Dict[str, Any]: 交易信号字典
        """
        try:
            # 准备状态向量
            state = self._prepare_state(data, market_data, portfolio)

            # 使用模型预测动作
            action_probs = self.model.predict(state)
            action = np.argmax(action_probs)

            # 将动作转换为交易信号
            trade_signal = self._action_to_signal(action)

            # 添加置信度
            confidence = float(np.max(action_probs))
            trade_signal["confidence"] = confidence

            return trade_signal

        except Exception as e:
            logger.error(f"强化学习策略决策逻辑执行失败: {e}")
            return {
                "action": "hold",
                "position": 0.0,
                "confidence": 0.0,
                "reason": f"策略执行异常: {str(e)}",
            }

    def _prepare_state(self, data: Any, market_data: Any, portfolio: Any) -> np.ndarray:
        """
        准备状态向量

        Args:
            data: 市场数据
            market_data: 市场环境数据
            portfolio: 投资组合状态

        Returns:
            np.ndarray: 状态向量
        """
        try:
            # 初始化状态向量
            state = np.zeros(self.state_dim)

            # 填充市场数据特征
            if hasattr(data, "__len__") and len(data) > 0:
                # 价格特征
                if hasattr(data, "close"):
                    prices = (
                        data.close.values if hasattr(data.close, "values") else np.array(data.close)
                    )
                    if len(prices) >= 5:
                        # 计算收益率
                        returns = (
                            np.diff(prices[-5:]) / prices[-5:-1]
                            if len(prices) >= 5
                            else np.zeros(4)
                        )
                        state[: min(4, len(returns))] = returns

                # 成交量特征
                if hasattr(data, "volume"):
                    volumes = (
                        data.volume.values
                        if hasattr(data.volume, "values")
                        else np.array(data.volume)
                    )
                    if len(volumes) >= 2:
                        volume_change = (
                            (volumes[-1] - volumes[-2]) / volumes[-2] if volumes[-2] != 0 else 0
                        )
                        state[4] = volume_change

            # 填充投资组合特征
            if portfolio:
                # 持仓比例
                if hasattr(portfolio, "position_ratio"):
                    state[5] = getattr(portfolio, "position_ratio", 0)
                # 现金比例
                if hasattr(portfolio, "cash_ratio"):
                    state[6] = getattr(portfolio, "cash_ratio", 0)

            # 填充市场环境特征
            if market_data:
                # 市场波动率
                if isinstance(market_data, dict) and "volatility" in market_data:
                    state[7] = market_data["volatility"]
                # 市场趋势
                if isinstance(market_data, dict) and "trend" in market_data:
                    state[8] = market_data["trend"]

            return state

        except Exception as e:
            logger.error(f"准备状态向量时发生错误: {e}")
            return np.zeros(self.state_dim)

    def _action_to_signal(self, action: int) -> dict[str, Any]:
        """
        将动作转换为交易信号

        Args:
            action: 动作编号 (0: buy, 1: sell, 2: hold)

        Returns:
            Dict[str, Any]: 交易信号
        """
        action_map = {
            0: {"action": "buy", "position": 0.1},
            1: {"action": "sell", "position": -0.1},
            2: {"action": "hold", "position": 0.0},
        }

        return action_map.get(action, {"action": "hold", "position": 0.0})

    def _update_state(self, trade_decision: dict[str, Any]):
        """
        更新状态：在RL环境中更新状态和管理模型状态

        Args:
            trade_decision: 交易决策
        """
        # 在RL环境中，通常在`step` 函数中更新状态，这里可以留空添加额外的状态管理
        pass

    def _log_metrics(self, trade_decision: dict[str, Any]):
        """
        记录强化学习相关的指标

        Args:
            trade_decision: 交易决策
        """
        # 可以记录RL相关的指标，例如在训练过程中
        pass

    def update_config(self, new_config: dict[str, Any]):
        """
        更新配置参数

        Args:
            new_config: 新的配置参数字典
        """
        self.config.update(new_config)
        self.state_dim = self.config.get("state_dim", self.state_dim)
        self.action_dim = self.config.get("action_dim", self.action_dim)
        self.lookback_window = self.config.get("lookback_window", self.lookback_window)

        logger.info(f"配置已更新: {new_config}")

    def get_strategy_status(self) -> dict[str, Any]:
        """
        获取策略状态

        Returns:
            Dict[str, Any]: 策略状态信息
        """
        return {
            "strategy_name": "RLStrategyAdapter",
            "state_dim": self.state_dim,
            "action_dim": self.action_dim,
            "lookback_window": self.lookback_window,
            "status": self.status.name,
        }


def create_rl_strategy_adapter(
    model: Any, config: dict[str, Any] | None = None
) -> RLStrategyAdapter:
    """
    创建强化学习策略适配器实例的工厂函数

    Args:
        model: 强化学习模型
        config: 配置参数

    Returns:
        RLStrategyAdapter: 强化学习策略适配器实例
    """
    return RLStrategyAdapter(model, config)
