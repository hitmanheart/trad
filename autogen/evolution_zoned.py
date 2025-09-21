"""
分区域进化模块，根据市场环境将进化过程分区执行
"""

import logging

import pandas as pd

from autogen.data_partitioner import DataPartitioner
from autogen.generated_strategy import GeneratedStrategy
from core.enums import MarketEnv, TraderType

logger = logging.getLogger(__name__)


class ZonedEvolutionResult:
    """
    分区域进化结果
    """

    def __init__(self, env_type: MarketEnv, strategies: list[GeneratedStrategy]):
        self.env_type = env_type
        self.strategies = strategies


class ZonedEvolutionManager:
    """
    分区域进化管理器
    """

    def __init__(self, generator, evaluator, persistence, monitor):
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
        self.partitioner = DataPartitioner()

    def execute_zoned_evolution(
        self,
        data: pd.DataFrame,
        symbol: str = "000001.SH",
        max_generations: int = 50,
        population_size: int = 30,
        parallel: bool = True,
    ) -> list[ZonedEvolutionResult]:
        """
        执行分区域进化

        Args:
            data: 历史市场数据
            symbol: 股票代码
            max_generations: 每个环境的进化代数
            population_size: 种群大小
            parallel: 是否并行执行

        Returns:
            List[ZonedEvolutionResult]: 每个环境的进化结果
        """
        try:
            # 1. 数据分区
            logger.info("Starting data partitioning...")
            partitions = self.partitioner.partition_by_environment(data, symbol)
            if not self.partitioner.validate_partitions(partitions):
                raise ValueError("Data partition validation failed")
            logger.info(f"Successfully created {len(partitions)} environment partitions")

            # 2. 分区域进化
            if parallel and len(partitions) > 1:
                results = self._run_parallel_evolution(
                    partitions, max_generations, population_size, symbol
                )
            else:
                results = self._run_sequential_evolution(
                    partitions, max_generations, population_size, symbol
                )
            logger.info(f"Successfully registered {len(results)} environment expert strategies")
            return results
        except Exception as e:
            logger.error(f"Zoned evolution execution failed: {e}")
            raise

    def _run_parallel_evolution(
        self,
        partitions: dict[str, pd.DataFrame],
        max_generations: int,
        population_size: int,
        symbol: str,
    ) -> list[ZonedEvolutionResult]:
        """
        并行执行各区域进化

        Args:
            partitions: 分区数据
            max_generations: 进化代数
            population_size: 种群大小
            symbol: 股票代码

        Returns:
            List[ZonedEvolutionResult]: 进化结果
        """
        # 实现并行进化逻辑
        # 这里只是一个示例实现
        results = []
        for env_type_str, env_data in partitions.items():
            env_type = MarketEnv(env_type_str)
            # 为每个环境类型创建一个独立的进化过程
            strategies = self._evolve_in_environment(
                env_data, env_type, max_generations, population_size, symbol
            )
            results.append(ZonedEvolutionResult(env_type, strategies))
        return results

    def _run_sequential_evolution(
        self,
        partitions: dict[str, pd.DataFrame],
        max_generations: int,
        population_size: int,
        symbol: str,
    ) -> list[ZonedEvolutionResult]:
        """
        顺序执行各区域进化

        Args:
            partitions: 分区数据
            max_generations: 进化代数
            population_size: 种群大小
            symbol: 股票代码

        Returns:
            List[ZonedEvolutionResult]: 进化结果
        """
        # 实现顺序进化逻辑
        # 这里只是一个示例实现
        results = []
        for env_type_str, env_data in partitions.items():
            env_type = MarketEnv(env_type_str)
            # 为每个环境类型创建一个独立的进化过程
            strategies = self._evolve_in_environment(
                env_data, env_type, max_generations, population_size, symbol
            )
            results.append(ZonedEvolutionResult(env_type, strategies))
        return results

    def _evolve_in_environment(
        self,
        env_data: pd.DataFrame,
        env_type: MarketEnv,
        max_generations: int,
        population_size: int,
        symbol: str,
    ) -> list[GeneratedStrategy]:
        """
        在特定环境中执行进化

        Args:
            env_data: 环境数据
            env_type: 环境类型
            max_generations: 进化代数
            population_size: 种群大小
            symbol: 股票代码

        Returns:
            List[GeneratedStrategy]: 生成的策略列表
        """
        # 设置特定于环境的交易者类型
        trader_type = self._map_env_to_trader_type(env_type)

        # 初始化种群
        population = self.generator.initialize_population(trader_type, population_size)

        # 执行进化循环
        for generation in range(max_generations):
            # 评估种群
            evaluated_population = []
            for individual in population:
                # 评估个体
                evaluation = self.evaluator.evaluate(
                    individual.config, trader_type, {symbol: env_data}, env_data[["market_env"]], []
                )
                evaluated_population.append((individual, evaluation))

            # 选择下一代
            population = self.generator.select_next_generation(
                evaluated_population, population_size
            )

            # 变异
            population = self.generator.mutate_population(population, trader_type)

            # 记录监控信息
            self.monitor.record_generation(trader_type, generation, evaluated_population)

        # 返回最终种群作为策略
        return population

    def _map_env_to_trader_type(self, env_type: MarketEnv) -> TraderType:
        """
        将环境类型映射到交易者类型

        Args:
            env_type: 环境类型

        Returns:
            TraderType: 对应的交易者类型
        """
        # 实现环境类型到交易者类型的映射
        # 这里只是一个示例实现
        mapping = {
            MarketEnv.BULL: TraderType.BULL,
            MarketEnv.BEAR: TraderType.BEAR,
            MarketEnv.SIDEWAYS: TraderType.SIDEWAYS,
            MarketEnv.NORMAL: TraderType.NORMAL,
        }
        return mapping.get(env_type, TraderType.NORMAL)
