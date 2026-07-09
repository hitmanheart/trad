#!/usr/bin/env python3
"""移动平均线交易策略模块

基于简单移动平均线交叉的交易策略实现
"""

from collections.abc import Mapping
from typing import SupportsFloat, SupportsIndex, SupportsInt

import pandas as pd

from strategies.base_trader import BaseTrader
from zinfra.logging import get_logger

logger = get_logger(__name__)
_MOVING_AVERAGE_DECISION_EXCEPTIONS = (
    AttributeError,
    TypeError,
    ValueError,
    KeyError,
    IndexError,
    RuntimeError,
)


JsonDict = dict[str, object]


class MovingAverageTrader(BaseTrader):
    """移动平均线交易策略类"""

    def __init__(self, config: Mapping[str, object] | None = None):
        """初始化移动平均线交易策略

        Args:
            config: 配置参数字典，可包含:
                - short_window: 短期移动平均线窗口期
                - long_window: 长期移动平均线窗口期
                - position_size: 仓位大小

        """
        super().__init__(dict(config) if config is not None else None)

        # 策略参数
        self.short_window = self._config_int("short_window", 5)
        self.long_window = self._config_int("long_window", 20)
        self.position_size = self._config_float("position_size", 0.1)

        logger.info(
            "移动平均线交易策略初始化完成，短期窗口: %s天，长期窗口: %s天",
            self.short_window,
            self.long_window,
        )

    def _core_decision_logic(
        self,
        data: object,
        market_data: object = None,
        portfolio: object = None,
        custom_params: dict[str, object] | None = None,
        context: dict[str, object] | None = None,
    ) -> JsonDict:
        """核心决策逻辑：基于移动平均线交叉生成交易信号

        Args:
            data: 市场数据，应包含收盘价列
            market_data: 市场环境数据
            portfolio: 投资组合状态

        Returns:
            JsonDict: 交易信号字典，包含:
                - action: 交易动作 ('buy', 'sell', 'hold')
                - position: 仓位比例
                - confidence: 信心度 (0-1)
                - reason: 决策原因

        """
        try:
            if not isinstance(data, pd.DataFrame):
                raise TypeError("data must be a pandas DataFrame")
            if data.empty or len(data) < self.long_window:
                return {
                    "action": "hold",
                    "position": 0.0,
                    "confidence": 0.0,
                    "reason": "数据不足或长度小于长期窗口",
                }

            # 计算移动平均线
            short_ma = data["close"].rolling(window=self.short_window).mean()
            long_ma = data["close"].rolling(window=self.long_window).mean()

            # 获取最新值
            current_short = short_ma.iloc[-1]
            current_long = long_ma.iloc[-1]
            previous_short = short_ma.iloc[-2] if len(short_ma) > 1 else current_short
            previous_long = long_ma.iloc[-2] if len(long_ma) > 1 else current_long

            # 生成交易信号
            if previous_short <= previous_long and current_short > current_long:
                # 金叉：短期均线上穿长期均线
                return {
                    "action": "buy",
                    "position": self.position_size,
                    "confidence": 0.8,
                    "reason": (
                        f"金叉信号：短期MA({current_short:.2f})上穿长期MA({current_long:.2f})"
                    ),
                }
            if previous_short >= previous_long and current_short < current_long:
                # 死叉：短期均线下穿长期均线
                return {
                    "action": "sell",
                    "position": -self.position_size,
                    "confidence": 0.8,
                    "reason": (
                        f"死叉信号：短期MA({current_short:.2f})下穿长期MA({current_long:.2f})"
                    ),
                }
            # 持有信号
            return {
                "action": "hold",
                "position": 0.0,
                "confidence": 0.5,
                "reason": (
                    f"持有信号：短期MA({current_short:.2f})与长期MA({current_long:.2f})无交叉"
                ),
            }

        except _MOVING_AVERAGE_DECISION_EXCEPTIONS as e:
            logger.error("移动平均线策略决策逻辑执行失败: %s", e)
            return {
                "action": "hold",
                "position": 0.0,
                "confidence": 0.0,
                "reason": f"策略执行异常: {e!s}",
            }

    def get_strategy_status(self) -> JsonDict:
        """获取策略状态

        Returns:
            JsonDict: 策略状态信息

        """
        return {
            "strategy_name": "MovingAverageTrader",
            "short_window": self.short_window,
            "long_window": self.long_window,
            "position_size": self.position_size,
            "status": self.status.name,
        }

    def _config_int(self, key: str, default: int) -> int:
        value = self.config.get(key, default)
        if not isinstance(value, str | bytes | bytearray | SupportsInt | SupportsIndex):
            return int(default)
        try:
            parsed = int(value)
        except (TypeError, ValueError, OverflowError):
            return int(default)
        return parsed if parsed > 0 else int(default)

    def _config_float(self, key: str, default: float) -> float:
        value = self.config.get(key, default)
        if not isinstance(value, str | bytes | bytearray | SupportsFloat | SupportsIndex):
            return float(default)
        try:
            return float(value)
        except (TypeError, ValueError, OverflowError):
            return float(default)


def create_moving_average_trader(
    config: Mapping[str, object] | None = None,
) -> MovingAverageTrader:
    """创建移动平均线交易策略实例的工厂函数

    Args:
        config: 配置参数

    Returns:
        MovingAverageTrader: 移动平均线交易策略实例

    """
    return MovingAverageTrader(config)


# 向后兼容性别名
MovingAverageStrategy = MovingAverageTrader
