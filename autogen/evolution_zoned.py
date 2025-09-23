"""
分区域进化模块，根据市场环境将进化过程分区执行
"""

import logging
from typing import Any

import pandas as pd

from autogen.data_partitioner import DataPartitioner
from autogen.generated_strategy import GeneratedStrategy
from core.enums import TraderType
from core.mapping.unified_mapper import MarketEnv

logger = logging.getLogger(__name__)


class ZonedEvolutionManager:
    """
    分区域进化管理器
    """

    def __init__(self, generator: Any, evaluator: Any, persistence: Any, monitor: Any) -> None:
        """
        初始化分区域进化管理器

        Args:
            generator: 策略生成器
            evaluator: 策略评估器
            persistence: 持久化适配器
            monitor: 进化监控器
        """
        self.generator = generator
        self.evaluator = evaluator
        self.persistence = persistence
        self.monitor = monitor
        self.partitioner = DataPartitioner()  # type: ignore

    def execute_zoned_evolution(
        self, data: pd.DataFrame, zones: list[dict[str, Any]]
    ) -> list[GeneratedStrategy]:
        """
        执行分区域进化

        Args:
            data: 历史市场数据
            zones: 区域配置列表

        Returns:
            list[GeneratedStrategy]: 生成的策略列表
        """
        try:
            # 1. 数据分区
            logger.info("Starting data partitioning...")
            partitions = self.partitioner.partition_by_environment(data, "default")
            if hasattr(
                self.partitioner, "validate_partitions"
            ) and not self.partitioner.validate_partitions(partitions):
                raise ValueError("Data partition validation failed")
            logger.info("Successfully created partitions for environment evolution")

            # 2. 分区域进化
            results = self._run_sequential_evolution(data, zones)
            logger.info(f"Successfully registered {len(results)} environment expert strategies")
            return results
        except Exception as e:
            logger.error(f"Zoned evolution execution failed: {e}")
            raise

    def _run_sequential_evolution(
        self, data: pd.DataFrame, zones: list[dict[str, Any]]
    ) -> list[GeneratedStrategy]:
        """
        顺序执行各区域进化

        Args:
            data: 历史数据
            zones: 区域配置列表

        Returns:
            list[GeneratedStrategy]: 生成的策略列表
        """
        results = []
        for zone in zones:
            env_type = MarketEnv(zone.get("env_type", "NORMAL_MARKET"))
            strategy = self._evolve_in_environment(data, env_type)
            results.append(strategy)
        return results

    def _evolve_in_environment(
        self, data: pd.DataFrame, env_type: MarketEnv, max_generations: int = 50
    ) -> GeneratedStrategy:
        """
        在特定环境中执行进化

        Args:
            data: 环境数据
            env_type: 环境类型
            max_generations: 进化代数

        Returns:
            GeneratedStrategy: 生成的最佳策略
        """
        # 设置特定于环境的交易者类型
        self._get_trader_type_for_env(env_type)

        # 初始化种群
        population = self.generator.initialize_population(size=100)

        # 获取对应的交易者类型
        self._get_trader_type_for_env(env_type)

        # 进化循环
        for generation in range(max_generations):
            # 评估种群
            fitness_scores = [
                self.evaluator.evaluate(individual, data) for individual in population
            ]

            # 选择下一代 - 适配到现有接口
            strategies = [individual.strategy for individual in population]
            self.generator.select_parents(strategies, fitness_scores)

            # 变异 - 适配到现有接口
            population = [self.generator.mutate(individual) for individual in population]

            # 记录监控信息 - 兼容现有monitor接口
            if hasattr(self.monitor, "record_generation"):
                self.monitor.record_generation(generation, population, fitness_scores)
            else:
                # 关键指标监控
                avg_fitness = sum(fitness_scores) / len(fitness_scores)
                max_fitness = max(fitness_scores)
                logger.info(
                    f"Generation {generation}: avg_fitness={avg_fitness:.4f}, "
                    f"max_fitness={max_fitness:.4f}, population_size={len(population)}"
                )

        # 返回最佳策略
        best_idx = fitness_scores.index(max(fitness_scores))
        best_individual = population[best_idx]

        # 创建GeneratedStrategyConfig对象
        from autogen.generated_strategy import GeneratedStrategyConfig

        config = GeneratedStrategyConfig(
            id=f"zoned_{env_type.value}_{best_idx}",
            name=f"ZonedStrategy_{env_type.value}",
            version="1.0",
            description=f"Generated strategy for {env_type.value} environment",
            parameters=getattr(best_individual, "parameters", {}),
            indicators=getattr(best_individual, "indicators", {}),
            decision_logic=getattr(best_individual, "decision_logic", {}),
            risk_management=getattr(best_individual, "risk_management", {}),
        )

        # 创建GeneratedStrategy对象
        return GeneratedStrategy(config)

    def _get_trader_type_for_env(self, env_type: MarketEnv) -> TraderType:
        """
        将环境类型映射到交易者类型

        Args:
            env_type: 环境类型

        Returns:
            TraderType: 对应的交易者类型
        """
        # 实现环境类型到交易者类型的映射
        mapping = {
            MarketEnv.BULL_MARKET: TraderType.TREND,
            MarketEnv.BEAR_MARKET: TraderType.STABLE,
            MarketEnv.SHOCK_MARKET: TraderType.OPPORTUNISTIC,
            MarketEnv.NORMAL_MARKET: TraderType.EXPLORER,
            # 兼容原有枚举值
            MarketEnv.TREND_UP: TraderType.TREND,
            MarketEnv.TREND_DOWN: TraderType.STABLE,
            MarketEnv.VOLATILE: TraderType.OPPORTUNISTIC,
            MarketEnv.RANGE_BOUND: TraderType.OPPORTUNISTIC,
            MarketEnv.NEUTRAL: TraderType.EXPLORER,
        }
        return mapping.get(env_type, TraderType.EXPLORER)
