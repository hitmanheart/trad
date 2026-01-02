"""分区进化执行器 - 支持按市场环境独立进化策略功能：
1. 在不同市场环境数据子集上独立运行遗传算法
2. 为每个环境进化出专门优化的策略
3. 自动注册环境专家策略
"""

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any

import pandas as pd

from autogen.data_partitioner import EnvironmentDataPartitioner
from autogen.evaluator import StrategyEvaluator
from strategies.evolutionary_optimizer import ParameterOptimizer as EvolutionaryOptimizer
from strategies.strategy_manager import StrategyManager

logger = logging.getLogger(__name__)
_legacy_env_type_accesses = 0
_legacy_strategies_accesses = 0
_legacy_execute_zoned_evolution_calls = 0


@dataclass
class ZonedEvolutionResult:
    """分区进化结果"""

    environment: str
    strategy_id: str
    performance_metrics: dict[str, float]
    strategy_config: dict[str, Any]
    success: bool
    error_message: str | None = None

    @property
    def env_type(self) -> str:
        """Backward-compatible alias for legacy scripts."""
        global _legacy_env_type_accesses
        _legacy_env_type_accesses += 1
        if _legacy_env_type_accesses == 1:
            logger.warning(
                "ZonedEvolutionResult.env_type 为迁移期兼容别名；请迁移为 environment；accesses=%s",
                _legacy_env_type_accesses,
            )
        return self.environment

    @property
    def strategies(self) -> list[dict[str, Any]]:
        """Backward-compatible alias for legacy scripts expecting a strategy list."""
        global _legacy_strategies_accesses
        _legacy_strategies_accesses += 1
        if _legacy_strategies_accesses == 1:
            logger.warning(
                "ZonedEvolutionResult.strategies 为迁移期兼容别名；请迁移为 strategy_config；accesses=%s",
                _legacy_strategies_accesses,
            )
        return [self.strategy_config] if self.strategy_config else []


class ZonedEvolutionRunner:
    """分区进化执行器"""

    def __init__(
        self,
        partitioner: EnvironmentDataPartitioner | None = None,
        strategy_manager: StrategyManager | None = None,
        *args: Any,
        **kwargs: Any,
    ):
        """初始化分区进化执行器
        Args:
            partitioner: 数据分区器实例
            strategy_manager: 策略管理器实例
        """
        self.partitioner = partitioner or EnvironmentDataPartitioner()
        if strategy_manager is None:
            self.strategy_manager = StrategyManager(data_cache={}, load_strategies=False)
        else:
            self.strategy_manager = strategy_manager

        # 创建进化优化器所需的参数
        def env_creator(data=None):
            """环境创建函数"""
            from environments.trading_env import TradingEnv

            return TradingEnv(data=data) if data else TradingEnv()

        def strategy_creator(params):
            """策略创建函数"""
            from strategies.genetic_trader import GeneticOptimizer

            # 创建临时环境获取维度信息
            temp_env = env_creator()
            state_size = temp_env.observation_space.shape[0] * temp_env.observation_space.shape[1]
            action_size = temp_env.action_space.n
            return GeneticOptimizer(state_size=state_size, action_size=action_size, config=params)

        # 定义参数空间
        param_space = {
            "learning_rate": {"type": "float", "low": 0.0001, "high": 0.01},
            "batch_size": {"type": "int", "low": 16, "high": 128},
            "hidden_size": {"type": "int", "low": 32, "high": 256},
            "dropout_rate": {"type": "float", "low": 0.1, "high": 0.5},
        }
        self.evolution_optimizer = EvolutionaryOptimizer(
            env_creator=env_creator,
            strategy_creator=strategy_creator,
            param_space=param_space,
            n_jobs=1,
        )

        # 创建策略评估器
        from backtest.engine.backtest_engine import BacktestEngine

        backtest_engine = BacktestEngine()
        fitness_weights = {
            "stable": {
                "sharpe_ratio": 0.4,
                "max_drawdown": -0.3,
                "total_return": 0.2,
                "volatility": -0.1,
            },
            "trend": {
                "sharpe_ratio": 0.3,
                "max_drawdown": -0.2,
                "total_return": 0.4,
                "volatility": 0.1,
            },
            "opportunistic": {
                "sharpe_ratio": 0.2,
                "max_drawdown": -0.1,
                "total_return": 0.5,
                "volatility": 0.2,
            },
            "explorer": {
                "sharpe_ratio": 0.25,
                "max_drawdown": -0.15,
                "total_return": 0.4,
                "volatility": 0.1,
            },
        }
        self.strategy_evaluator = StrategyEvaluator(
            backtesting_engine=backtest_engine,
            fitness_weights=fitness_weights,
        )

    def execute_zoned_evolution(
        self,
        data: pd.DataFrame,
        symbol: str = "000001.SH",
        max_generations: int = 50,
        population_size: int = 30,
        parallel: bool = True,
    ) -> list[ZonedEvolutionResult]:
        """Backward-compatible alias for legacy scripts."""
        global _legacy_execute_zoned_evolution_calls
        _legacy_execute_zoned_evolution_calls += 1
        if _legacy_execute_zoned_evolution_calls == 1:
            logger.warning(
                "ZonedEvolutionRunner.execute_zoned_evolution 为迁移期兼容方法；请迁移为 run_zoned_evolution；calls=%s",
                _legacy_execute_zoned_evolution_calls,
            )
        return self.run_zoned_evolution(
            data=data,
            symbol=symbol,
            max_generations=max_generations,
            population_size=population_size,
            parallel=parallel,
        )

    def run_zoned_evolution(
        self,
        data: pd.DataFrame,
        symbol: str = "000001.SH",
        max_generations: int = 50,
        population_size: int = 30,
        parallel: bool = True,
    ) -> list[ZonedEvolutionResult]:
        """执行分区进化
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
            if parallel and len(partitions) > 1:
                results = self._run_parallel_evolution(
                    partitions,
                    max_generations,
                    population_size,
                    symbol,
                )
            else:
                results = self._run_sequential_evolution(
                    partitions,
                    max_generations,
                    population_size,
                    symbol,
                )
            logger.info(f"成功注册 {len(results)} 个环境专家策略")
            return results
        except Exception as e:
            logger.error(f"分区进化执行失败: {e}")
            raise

    def _run_sequential_evolution(
        self,
        partitions: dict[str, pd.DataFrame],
        max_generations: int,
        population_size: int,
        symbol: str,
    ) -> list[ZonedEvolutionResult]:
        """顺序执行各环境进化"""
        results = []
        for env, env_data in partitions.items():
            try:
                logger.info(f"开始环境 {env} 的进化...")
                if len(env_data) < 100:  # 确保有足够的数据
                    logger.warning(f"环境 {env} 数据不足，跳过")
                    continue
                # 执行进化
                evolved_strategy = self._evolve_single_environment(
                    env,
                    env_data,
                    max_generations,
                    population_size,
                    symbol,
                )
                results.append(evolved_strategy)
                logger.info(f"环境 {env} 进化完成，策略ID: {evolved_strategy.strategy_id}")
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
                    ),
                )
        return results

    def _run_parallel_evolution(
        self,
        partitions: dict[str, pd.DataFrame],
        max_generations: int,
        population_size: int,
        symbol: str,
    ) -> list[ZonedEvolutionResult]:
        """并行执行各环境进化"""
        results = []
        with ThreadPoolExecutor(max_workers=min(len(partitions), 4)) as executor:
            # 提交所有环境进化任务
            future_to_env = {
                executor.submit(
                    self._evolve_single_environment,
                    env,
                    env_data,
                    max_generations,
                    population_size,
                    symbol,
                ): env
                for env, env_data in partitions.items()
            }
            # 收集结果
            for future in as_completed(future_to_env):
                env = future_to_env[future]
                try:
                    result = future.result()
                    results.append(result)
                    logger.info(f"环境 {env} 并行进化完成")
                except Exception as e:
                    logger.error(f"环境 {env} 并行进化失败: {e}")
                    results.append(
                        ZonedEvolutionResult(
                            environment=env,
                            strategy_id="",
                            performance_metrics={},
                            strategy_config={},
                            success=False,
                            error_message=str(e),
                        ),
                    )
        return results

    def _evolve_single_environment(
        self,
        environment: str,
        env_data: pd.DataFrame,
        max_generations: int,
        population_size: int,
        symbol: str,
    ) -> ZonedEvolutionResult:
        """为单个环境执行进化"""
        try:
            # 1. 执行进化优化
            evolved_params = self.evolution_optimizer.run_optimization(
                generations=max_generations,
                population_size=population_size,
            )
            # 2. 评估进化后的策略
            strategy_config = {
                "symbol": symbol,
                "params": evolved_params,
                "environment": environment,
            }
            # 3. 注册策略
            register_strategy = getattr(self.strategy_manager, "register_strategy", None)
            if callable(register_strategy):
                strategy_id = str(
                    register_strategy(strategy_config, environment=f"{environment}_expert"),
                )
            else:
                strategy_id = f"{environment}_expert"
            # 4. 计算性能指标
            performance_metrics = self._evaluate_strategy(strategy_config, env_data, symbol)
            return ZonedEvolutionResult(
                environment=environment,
                strategy_id=strategy_id,
                performance_metrics=performance_metrics,
                strategy_config=strategy_config,
                success=True,
            )
        except Exception as e:
            logger.error(f"环境 {environment} 进化失败: {e}")
            return ZonedEvolutionResult(
                environment=environment,
                strategy_id="",
                performance_metrics={},
                strategy_config={},
                success=False,
                error_message=str(e),
            )

    def _evaluate_strategy(
        self,
        strategy_config: dict[str, Any],
        env_data: pd.DataFrame,
        symbol: str,
    ) -> dict[str, float]:
        """评估策略性能"""
        try:
            # 准备数据
            all_data = {symbol: env_data}
            # 评估策略
            evaluation = self.strategy_evaluator.evaluate(
                strategy_config=strategy_config,
                start_date=str(env_data.index[0].date()),
                end_date=str(env_data.index[-1].date()),
                all_data=all_data,
            )
            # 提取关键指标
            general_perf = evaluation.get("general_performance", {})
            return {
                "total_return": general_perf.get("total_return", 0.0),
                "sharpe_ratio": general_perf.get("sharpe_ratio", 0.0),
                "max_drawdown": general_perf.get("max_drawdown", 0.0),
                "win_rate": general_perf.get("win_rate", 0.0),
                "novelty_score": general_perf.get("novelty_score", 0.0),
            }
        except Exception as e:
            logger.error(f"策略评估失败: {e}")
            return {
                "total_return": 0.0,
                "sharpe_ratio": 0.0,
                "max_drawdown": 0.0,
                "win_rate": 0.0,
                "novelty_score": 0.0,
            }
