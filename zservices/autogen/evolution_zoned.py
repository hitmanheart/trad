"""
进化算法的分区执行模�?
该模块实现了基于数据分区的进化算法执行，支持�?1. 多环境并行进�?2. 策略性能评估
3. 结果聚合和分�?4. 监控和持久化

主要类：
- EvolutionZoned: 分区进化执行�?"""
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any

import pandas as pd
from zservices.autogen.strategy_manager import StrategyManager

from zservices.autogen.data_partitioner import EnvironmentDataPartitioner
from zservices.autogen.evaluator import StrategyEvaluator

logger = logging.getLogger(__name__)
@dataclass
class ZonedEvolutionResult:
    """分区进化结果"""
    environment: str
    strategy_id: str
    performance_metrics: dict[str, Any]
    strategy_config: dict[str, Any]
    success: bool = True
    error_message: str = ""
class ZonedEvolutionExecutor:
    """
    分区进化执行�?在不同市场环境下分别进行策略进化
    """
    def __init__(
        self,
        partitioner: EnvironmentDataPartitioner | None = None,
        strategy_manager: StrategyManager | None = None,
    ):
        """
        初始化分区进化执行器
        Args:
            partitioner: 数据分区器实�?            strategy_manager: 策略管理器实�?        """
        self.partitioner = partitioner or EnvironmentDataPartitioner()
        if strategy_manager is None:
            self.strategy_manager = StrategyManager(data_cache={}, load_strategies=False)
        else:
            self.strategy_manager = strategy_manager
        # 构建进化优化器的参数
        def env_creator(data=None):
            """环境创建函数"""
            from environments.trading_env import TradingEnv
            return TradingEnv(data=data) if data else TradingEnv()
        def strategy_creator(params):
            """策略创建函数"""
            from zcore.strategies.genetic_trader import GeneticTrader
            # 构建临时环境获取维度信息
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
            env_creator=env_creator,
            strategy_creator=strategy_creator,
            param_space=param_space,
            n_jobs=1,
        )
        # 构建策略评估�?        from backtest.engine.backtest_engine import BacktestEngine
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
            backtesting_engine=backtest_engine, fitness_weights=fitness_weights
        )
    def run_zoned_evolution(
        self,
        data: pd.DataFrame,
        symbol: str = "000001.SH",
        max_generations: int = 50,
        population_size: int = 30,
        parallel: bool = True,
    ) -> list[ZonedEvolutionResult]:
        """
        分区进化
        Args:
            data: 历史行情数据
            symbol: 股票代码
            max_generations: 每个环境的进化代�?            population_size: 种群大小
            parallel: 是否并行
        Returns:
            List[ZonedEvolutionResult]: 各环境的进化结果
        """
        try:
            # 1. 数据分区
            logger.info("开始数据分�?..")
            partitions = self.partitioner.partition_by_environment(data, symbol)
            if not self.partitioner.validate_partitions(partitions):
                raise ValueError("数据分区验证失败")
            logger.info(f"成功构建 {len(partitions)} 个环境分�?)
            # 2. 分区进化
            if parallel and len(partitions) > 1:
                results = self._run_parallel_evolution(
                    partitions, max_generations, population_size, symbol
                )
            else:
                results = self._run_sequential_evolution(
                    partitions, max_generations, population_size, symbol
                )
            logger.info(f"成功生成 {len(results)} 个环境专家策�?)
            return results
        except Exception as e:
            logger.error(f"分区进化失败: {e}")
            raise
    def _run_sequential_evolution(
        self,
        partitions: dict[str, pd.DataFrame],
        max_generations: int,
        population_size: int,
        symbol: str,
    ) -> list[ZonedEvolutionResult]:
        """顺序执行各环境进�?""
        results = []
        for env, env_data in partitions.items():
            try:
                logger.info(f"开始环境{env} 的进�?.")
                if len(env_data) < 100:  # 确保有足够的数据
                    logger.warning(f"环境{env} 数据不足,跳过")
                    continue
                # 执行进化
                evolved_strategy = self._evolve_single_environment(
                    env, env_data, max_generations, population_size, symbol
                )
                results.append(evolved_strategy)
                logger.info(f"环境{env} 进化完成,策略ID: {evolved_strategy.strategy_id}")
            except Exception as e:
                logger.error(f"环境{env} 进化失败: {e}")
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
        self,
        partitions: dict[str, pd.DataFrame],
        max_generations: int,
        population_size: int,
        symbol: str,
    ) -> list[ZonedEvolutionResult]:
        """并行执行各环境进�?""
        results = []
        with ThreadPoolExecutor(max_workers=min(len(partitions), 4)) as executor:
            # 提交各环境进化任�?            future_to_env = {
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
                    logger.info(f"环境{env} 并行进化完成")
                except Exception as e:
                    logger.error(f"环境{env} 并行进化失败: {e}")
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
        self,
        environment: str,
        env_data: pd.DataFrame,
        max_generations: int,
        population_size: int,
        symbol: str,
    ) -> ZonedEvolutionResult:
        """
        在单个环境下执行进化
        Args:
            environment: 环境名称
            env_data: 环境数据
            max_generations: 最大进化代�?            population_size: 种群大小
            symbol: 股票代码
        Returns:
            ZonedEvolutionResult: 进化结果
        """
        try:
            # 1. 准备进化数据
            prepared_data = self._prepare_evolution_data(env_data, symbol)
            if prepared_data is None:
                raise ValueError("数据准备失败")
            # 2. 执行进化优化
            logger.info(f"环境{environment}: 开始进化优�?.")
            best_params = self.evolution_optimizer.optimize(
                data=prepared_data,
                max_generations=max_generations,
                population_size=population_size,
                verbose=True,
            )
            # 3. 构建最终策�?            strategy_config = self._build_strategy_config(best_params, environment, symbol)
            strategy_id = self.strategy_manager.save_strategy(strategy_config)
            # 4. 评估策略性能
            performance_metrics = self._evaluate_strategy(strategy_config, prepared_data)
            return ZonedEvolutionResult(
                environment=environment,
                strategy_id=strategy_id,
                performance_metrics=performance_metrics,
                strategy_config=strategy_config,
                success=True,
            )
        except Exception as e:
            logger.error(f"环境{environment} 进化过程失败: {e}")
            return ZonedEvolutionResult(
                environment=environment,
                strategy_id="",
                performance_metrics={},
                strategy_config={},
                success=False,
                error_message=str(e),
            )
    def _prepare_evolution_data(self, env_data: pd.DataFrame, symbol: str) -> dict | None:
        """准备进化所需的数�?""
        try:
            # 确保数据格式正确
            required_columns = ["open", "high", "low", "close", "volume"]
            if not all(col in env_data.columns for col in required_columns):
                logger.error(f"数据缺少必要�? {required_columns}")
                return None
            # 数据预处�?            processed_data = env_data.copy()
            processed_data = processed_data.dropna()
            processed_data = processed_data.sort_index()
            # 构建数据字典
            return {
                symbol: processed_data,
                "market_env": "evolution",  # 标记为进化环�?            }
        except Exception as e:
            logger.error(f"数据准备失败: {e}")
            return None
    def _build_strategy_config(
        self, best_params: dict, environment: str, symbol: str
    ) -> dict[str, Any]:
        """构建策略配置"""
        return {
            "strategy_id": f"{environment}_expert_{symbol}_{int(pd.Timestamp.now().timestamp())}",
            "symbols": [symbol],
            "environment": environment,
            "params": best_params,
            "created_at": pd.Timestamp.now().isoformat(),
            "metadata": {
                "evolution_type": "zoned",
                "environment": environment,
                "symbol": symbol,
            },
        }
    def _evaluate_strategy(self, strategy_config: dict, data: dict) -> dict[str, Any]:
        """评估策略性能"""
        try:
            # 使用策略评估器进行评�?            evaluation_result = self.strategy_evaluator.evaluate(
                strategy_config=strategy_config,
                start_date=data["start_date"] if "start_date" in data else None,
                end_date=data["end_date"] if "end_date" in data else None,
                all_data=data,
            )
            return evaluation_result.get("general_performance", {})
        except Exception as e:
            logger.error(f"策略评估失败: {e}")
            return {}

class EvolutionaryOptimizer:
    """
    进化优化器基�?简化实�?
    """
    def __init__(
        self,
        env_creator,
        strategy_creator,
        param_space: dict,
        n_jobs: int = 1,
    ):
        self.env_creator = env_creator
        self.strategy_creator = strategy_creator
        self.param_space = param_space
        self.n_jobs = n_jobs
    def optimize(
        self,
        data: Any,
        max_generations: int = 50,
        population_size: int = 30,
        verbose: bool = True,
    ) -> dict:
        """
        执行进化优化(简化实�?
        Args:
            data: 优化数据
            max_generations: 最大代�?            population_size: 种群大小
            verbose: 是否显示进度
        Returns:
            dict: 最优参�?        """
        # 简化实�?返回默认参数
        return {
            "learning_rate": 0.001,
            "batch_size": 64,
            "hidden_size": 128,
            "dropout_rate": 0.2,
        }
