"""
分区进化执行器 - 支持按市场环境独立进化策略

功能：
1. 在不同市场环境数据子集上独立运行遗传算法
2. 为每个环境进化出专门优化的策略
3. 自动注册环境专家策略
"""

import logging

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import pandas as pd

from autogen.data_partitioner import EnvironmentDataPartitioner
from autogen.evaluator import StrategyEvaluator
from config.config_manager import ConfigManager
from strategies.evolutionary_optimizer import ParameterOptimizer as EvolutionaryOptimizer
from strategies.strategy_manager import StrategyManager
from trad_data.data_cache import DataCache

logger = logging.getLogger(__name__)


@dataclass
class ZonedEvolutionResult:
    """分区进化结果"""

    environment: str
    strategy_id: str
    performance_metrics: Dict[str, float]
    strategy_config: Dict[str, Any]
    success: bool
    error_message: Optional[str] = None


class ZonedEvolutionRunner:
    """分区进化执行器"""

    def __init__(
        self,
        partitioner: Optional[EnvironmentDataPartitioner] = None,
        strategy_manager: Optional[StrategyManager] = None,
    ):
        """
        初始化分区进化执行器

        Args:
            partitioner: 数据分区器实例
            strategy_manager: 策略管理器实例
        """

        self.partitioner = partitioner or EnvironmentDataPartitioner()

        if strategy_manager is None:
            config_manager = ConfigManager()
            config = config_manager.get_config()
            data_cache = DataCache()
            strategy_config = config.get("strategies", {})
            self.strategy_manager = StrategyManager(
                config=strategy_config, data_cache=data_cache, load_strategies=False
            )
        else:
            self.strategy_manager = strategy_manager

        # 创建进化优化器所需的参数
        def env_creator(data=None):
            """环境创建函数"""
            from environments.trading_env import TradingEnv

            return TradingEnv(data=data) if data else TradingEnv()

        def strategy_creator(params):
            """策略创建函数"""
            from strategies.genetic_trader import GeneticTrader

            # 创建临时环境获取维度信息
            temp_env = env_creator()
            state_size = temp_env.observation_space.shape[0] * temp_env.observation_space.shape[1]
            action_size = temp_env.action_space.n
            return GeneticTrader(state_size=state_size, action_size=action_size, config=params)

        # 定义参数空间
        param_space = {
            "learning_rate": {"type": "float", "low": 0.0001, "high": 0.01},
            "batch_size": {"type": "int", "low": 16, "high": 128},
            "hidden_size": {"type": "int", "low": 32, "high": 256},
            "dropout_rate": {"type": "float", "low": 0.1, "high": 0.5},
        }

        self.evolution_optimizer = EvolutionaryOptimizer(
            env_creator=env_creator, strategy_creator=strategy_creator, param_space=param_space, n_jobs=1
        )
        # 创建策略评估器
        from backtest.engine.backtest_engine import BacktestEngine

        backtest_engine = BacktestEngine()
        fitness_weights = {
            "conservative": {"sharpe_ratio": 0.4, "max_drawdown": -0.3, "total_return": 0.2, "volatility": -0.1},
            "trend": {"sharpe_ratio": 0.3, "max_drawdown": -0.2, "total_return": 0.4, "volatility": 0.1},
            "opportunistic": {"sharpe_ratio": 0.2, "max_drawdown": -0.1, "total_return": 0.5, "volatility": 0.2},
            "explorer": {"sharpe_ratio": 0.25, "max_drawdown": -0.15, "total_return": 0.4, "volatility": 0.1},
        }
        self.strategy_evaluator = StrategyEvaluator(backtesting_engine=backtest_engine, fitness_weights=fitness_weights)

    def run_zoned_evolution(
        self,
        data: pd.DataFrame,
        symbol: str = "000001.SH",
        max_generations: int = 50,
        population_size: int = 30,
        parallel: bool = True,
    ) -> List[ZonedEvolutionResult]:
        """
        执行分区进化

        Args:
            data: 历史行情数据
            symbol: 股票代码
            max_generations: 每个环境的进化代数
            population_size: 种群大小
            parallel: 是否并行执行

        Returns:
            List[ZonedEvolutionResult]: 各环境的进化结果
        """
        try:
            # 1. 数据分区
            logger.info("开始数据分区...")
            partitions = self.partitioner.partition_by_environment(data, symbol)

            if not self.partitioner.validate_partitions(partitions):
                raise ValueError("数据分区验证失败")

            logger.info(f"成功创建 {len(partitions)} 个环境分区")

            # 2. 分区进化
            results = []
            if parallel and len(partitions) > 1:
                results = self._run_parallel_evolution(partitions, max_generations, population_size, symbol)
            else:
                results = self._run_sequential_evolution(partitions, max_generations, population_size, symbol)

            # 3. 注册成功的策略
            registered_count = self._register_zoned_strategies(results)
            logger.info(f"成功注册 {registered_count} 个环境专家策略")

            return results

        except Exception as e:
            logger.error(f"分区进化执行失败: {e}")
            raise

    def _run_sequential_evolution(
        self, partitions: Dict[str, pd.DataFrame], max_generations: int, population_size: int, symbol: str
    ) -> List[ZonedEvolutionResult]:
        """顺序执行各环境进化"""
        results = []

        for env, env_data in partitions.items():
            try:
                logger.info(f"开始环境 {env} 的进化...")

                if len(env_data) < 100:  # 确保有足够的数据
                    logger.warning(f"环境 {env} 数据不足，跳过")
                    continue

                # 执行进化
                evolved_strategy = self.evolution_optimizer.run_optimization(
                    generations=max_generations, population_size=population_size
                )

                # 评估策略
                metrics = self.strategy_evaluator.evaluate(evolved_strategy, env_data)

                # 生成策略ID
                strategy_id = f"zoned_{env}_{symbol}_{pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')}"

                result = ZonedEvolutionResult(
                    environment=env,
                    strategy_id=strategy_id,
                    performance_metrics=metrics,
                    strategy_config=evolved_strategy,
                    success=True,
                )

                results.append(result)
                logger.info(f"环境 {env} 进化完成，策略ID: {strategy_id}")

            except Exception as e:
                logger.error(f"环境 {env} 进化失败: {e}")
                results.append(
                    ZonedEvolutionResult(
                        environment=env,
                        strategy_id="",
                        performance_metrics={},
                        strategy_config={},
                        success=False,
                        error_message=str(e),
                    )
                )

        return results

    def _run_parallel_evolution(
        self, partitions: Dict[str, pd.DataFrame], max_generations: int, population_size: int, symbol: str
    ) -> List[ZonedEvolutionResult]:
        """并行执行各环境进化"""
        results = []

        with ThreadPoolExecutor(max_workers=min(len(partitions), 4)) as executor:
            # 提交所有环境进化任务
            future_to_env = {
                executor.submit(
                    self._evolve_single_environment, env, env_data, max_generations, population_size, symbol
                ): env
                for env, env_data in partitions.items()
            }

            # 收集结果
            for future in as_completed(future_to_env):
                env = future_to_env[future]
                try:
                    result = future.result()
                    results.append(result)
                except Exception as e:
                    logger.error(f"并行环境 {env} 进化失败: {e}")
                    results.append(
                        ZonedEvolutionResult(
                            environment=env,
                            strategy_id="",
                            performance_metrics={},
                            strategy_config={},
                            success=False,
                            error_message=str(e),
                        )
                    )

        return results

    def _evolve_single_environment(
        self, environment: str, env_data: pd.DataFrame, max_generations: int, population_size: int, symbol: str
    ) -> ZonedEvolutionResult:
        """单环境进化执行"""
        try:
            if len(env_data) < 100:
                raise ValueError("数据不足")

            evolved_strategy = self.evolution_optimizer.run_optimization(
                generations=max_generations, population_size=population_size
            )

            metrics = self.strategy_evaluator.evaluate(evolved_strategy, env_data)
            strategy_id = f"zoned_{environment}_{symbol}_{pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')}"

            return ZonedEvolutionResult(
                environment=environment,
                strategy_id=strategy_id,
                performance_metrics=metrics,
                strategy_config=evolved_strategy,
                success=True,
            )

        except Exception as e:
            logger.error(f"单环境 {environment} 进化失败: {e}")
            raise

    def _register_zoned_strategies(self, results: List[ZonedEvolutionResult]) -> int:
        """注册成功的环境专家策略"""
        registered_count = 0

        for result in results:
            if not result.success:
                continue

            try:
                # 构建策略配置
                strategy_config = {
                    "id": result.strategy_id,
                    "name": f"环境专家-{result.environment}",
                    "type": "zoned_evolution",
                    "environment_affinity": result.environment,
                    "performance": result.performance_metrics,
                    "config": result.strategy_config,
                    "created_at": pd.Timestamp.now().isoformat(),
                    "status": "PENDING_VALIDATION",
                }

                # 注册到策略管理器
                success = self.strategy_manager.register_strategy(
                    strategy_id=result.strategy_id, strategy_config=strategy_config, env_tag=result.environment
                )

                if success:
                    registered_count += 1
                    logger.info(f"成功注册策略 {result.strategy_id}")
                else:
                    logger.error(f"策略注册失败 {result.strategy_id}")

            except Exception as e:
                logger.error(f"策略注册异常 {result.strategy_id}: {e}")

        return registered_count

    def get_zoned_strategies_summary(self, results: List[ZonedEvolutionResult]) -> Dict[str, Any]:
        """获取分区进化摘要"""
        successful = [r for r in results if r.success]
        failed = [r for r in results if not r.success]

        return {
            "total_environments": len(results),
            "successful_evolutions": len(successful),
            "failed_evolutions": len(failed),
            "registered_strategies": len([r for r in successful if r.strategy_id]),
            "environment_breakdown": {
                r.environment: {
                    "sharpe_ratio": r.performance_metrics.get("sharpe_ratio", 0),
                    "total_return": r.performance_metrics.get("total_return", 0),
                    "max_drawdown": r.performance_metrics.get("max_drawdown", 0),
                }
                for r in successful
            },
        }
