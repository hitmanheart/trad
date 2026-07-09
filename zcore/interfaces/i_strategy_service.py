#!/usr/bin/env python3
"""策略服务接口"""

from abc import ABC, abstractmethod
from collections.abc import Mapping
from enum import Enum

StrategyParameters = Mapping[str, object]
StrategyGenerationResult = dict[str, object]


class StrategyType(Enum):
    """策略类型枚举"""

    EVOLUTIONARY = "evolutionary"  # 进化策略
    MOMENTUM = "momentum"  # 动量策略
    MEAN_REVERSION = "mean_reversion"  # 均值回归策略
    TREND_FOLLOWING = "trend_following"  # 趋势跟踪策略
    ARBITRAGE = "arbitrage"  # 套利策略
    CUSTOM = "custom"  # 自定义策略


class IStrategyService(ABC):
    """策略服务接口"""

    @abstractmethod
    def generate_strategy_interface(
        self,
        strategy_type: StrategyType,
        parameters: StrategyParameters,
        symbols: list[str] | None = None,
    ) -> StrategyGenerationResult:
        """生成策略
        Args:
            strategy_type: 策略类型
            parameters: 策略参数
            symbols: 股票代码列表（可选）

        Returns:
            策略生成结果字典

        """

    @abstractmethod
    def run_generation_cycle(
        self,
        strategy_config_name: str = "default",
        evo_generations: int = 10,
    ) -> StrategyGenerationResult:
        """运行策略生成周期
        Args:
            strategy_config_name: 策略配置名
            evo_generations: 进化代数

        Returns:
            生成周期结果字典

        """

    @abstractmethod
    def run(self) -> None:
        """运行策略生成任务"""
