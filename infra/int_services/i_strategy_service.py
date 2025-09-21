#!/usr/bin/env python3
"""
策略服务接口
"""

from abc import ABC, abstractmethod
from enum import Enum
from typing import Any


class StrategyType(Enum):
    """策略类型枚举"""

    EVOLUTIONARY = "evolutionary"  # 进化策略
    MOMENTUM = "momentum"  # 动量策略
    MEAN_REVERSION = (
        "mean_reversion"  # 均值回归策    TREND_FOLLOWING = "trend_following"  # 趋势跟踪策略
    )
    ARBITRAGE = "arbitrage"  # 套利策略
    CUSTOM = "custom"  # 自定义策


class IStrategyService(ABC):
    """策略服务接口"""

    @abstractmethod
    def generate_strategy_interface(
        self,
        strategy_type: StrategyType,
        parameters: dict[str, Any],
        symbols: list[str] | None = None,
    ) -> dict[str, Any]:
        """生成策略

        Args:
            strategy_type: 策略类型
            parameters: 策略参数
            symbols: 股票代码列表（可选）

        Returns:
            策略生成结果字典
        """
        pass

    @abstractmethod
    def run_generation_cycle(
        self,
        strategy_config_name: str = "default",
        evo_generations: int = 10,
        hpo_trials_per_individual: int = 20,
    ) -> Any:
        """运行策略生成周期

        Args:
            strategy_config_name: 策略配置名称
            evo_generations: 进化代数
            hpo_trials_per_individual: 每个个体的超参数优化试验次数

        Returns:
            生成周期报告对象（来自AI进化框架"""
        pass

    @abstractmethod
    def run(self) -> None:
        """运行策略生成服务"""
        pass
