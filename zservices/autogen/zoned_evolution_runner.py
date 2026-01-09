"""
分区进化运行器：基于666目录设计，集成现有进化框架
核心功能：1. 基于环境分区的并行/串行进化执行
2. 与现有AIEvolutionaryFramework深度集成
3. 集成EvolutionMonitor进行结果追踪
4. 支持环境特定的评估和模型构建
5. 遵循现有DI容器和配置体系
Author: AI Assistant
Date: 2025-01-15
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Any

import pandas as pd

from share.types.business_types import TraderType
from zcore.domain.environment_data_partitioner import EnvironmentDataPartitioner, MarketEnvironment
from zcore.rules.governance.evolution_monitor import EvolutionMonitor
from zinfra.logging import get_logger
from zservices.ai.ai_evolutionary_framework import AIEvolutionaryFramework


class ZonedEvolutionRunner:
    """分区进化运行器
    基于环境分区的进化执行控制器，支持并行和串行两种执行模式
    与现有AIEvolutionaryFramework和EvolutionMonitor深度集成
    """

    def __init__(
        self,
        ai_framework: AIEvolutionaryFramework | None = None,
        evolution_monitor: EvolutionMonitor | None = None,
    ):
        """初始化分区进化运行器

        Args:
            ai_framework: AI进化框架实例，如果为None则从服务定位器获取
            evolution_monitor: 进化监控器实例，如果为None则从服务定位器获取
        """
        from zinfra.di.service_locator import get_service_locator

        service_locator = get_service_locator()

        # 使用依赖注入获取服务实例
        if ai_framework is not None:
            self.ai_framework: AIEvolutionaryFramework | None = ai_framework
        else:
            try:
                self.ai_framework = service_locator.get("ai_evolutionary_framework")
            except Exception:
                self.ai_framework = None

        if evolution_monitor is not None:
            self.evolution_monitor: EvolutionMonitor | None = evolution_monitor
        else:
            try:
                self.evolution_monitor = service_locator.get("evolution_monitor")
            except Exception:
                self.evolution_monitor = None

        # 初始化环境数据分区器
        self.data_partitioner = EnvironmentDataPartitioner()

        # 初始化日志器
        self.logger = get_logger(__name__)

        # 运行时状态
        self._current_generation: int = 0
        self._execution_stats: dict[str, Any] = {}

        self.logger.info("ZonedEvolutionRunner初始化完成")

    def run_zoned_evolution(
        self, trader_type: TraderType, data: pd.DataFrame, parallel_mode: bool = True
    ) -> dict[MarketEnvironment, Any]:
        """运行分区进化

        Args:
            trader_type: 交易员类型
            data: 市场数据
            parallel_mode: 是否使用并行模式，默认True

        Returns:
            Dict[MarketEnvironment, Any]: 各环境的进化结果
        """
        try:
            self.logger.info(
                f"开始分区进化 trader_type={trader_type}, parallel_mode={parallel_mode}"
            )

            # 1. 创建环境分区
            partitions = self.data_partitioner.create_environment_partitions(
                data=data, trader_type=trader_type
            )

            if not partitions:
                self.logger.warning("未创建任何环境分区，返回空结果")
                return {}

            self.logger.info(f"创建了{len(partitions)} 个环境分区: {list(partitions.keys())}")

            # 2. 根据模式执行进化
            if parallel_mode:
                results = self.run_parallel_evolution(partitions, trader_type)
            else:
                results = self.run_serial_evolution(partitions, trader_type)

            # 3. 验证结果
            if self.validate_zoned_results(results):
                self.logger.info("分区进化结果验证通过")
            else:
                self.logger.warning("分区进化结果验证失败")

            # 4. 聚合结果并记录到监控器
            aggregated_results = self.aggregate_evolution_results(results)
            self._record_evolution_results(trader_type, results, aggregated_results)

            return results

        except Exception as e:
            self.logger.error(f"分区进化执行失败: {e}")
            return {}

    def run_parallel_evolution(
        self, partitions: dict[MarketEnvironment, pd.DataFrame], trader_type: TraderType
    ) -> dict[MarketEnvironment, Any]:
        """并行分区进化

        Args:
            partitions: 环境分区数据
            trader_type: 交易员类型
        Returns:
            Dict[MarketEnvironment, Any]: 各环境的进化结果
        """
        results = {}
        max_workers = min(len(partitions), 4)  # 限制最大并发数

        self.logger.info(f"启动并行进化，最大工作线程数: {max_workers}")

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            # 提交所有任务
            future_to_env = {
                executor.submit(self._run_single_environment_evolution, env, data, trader_type): env
                for env, data in partitions.items()
            }

            # 收集结果
            for future in as_completed(future_to_env):
                env = future_to_env[future]
                try:
                    result = future.result()
                    results[env] = result
                    self.logger.info(f"环境 {env} 进化完成")
                except Exception as e:
                    self.logger.error(f"环境 {env} 进化失败: {e}")
                    results[env] = {"error": str(e), "success": False}

        return results

    def run_serial_evolution(
        self, partitions: dict[MarketEnvironment, pd.DataFrame], trader_type: TraderType
    ) -> dict[MarketEnvironment, Any]:
        """串行分区进化

        Args:
            partitions: 环境分区数据
            trader_type: 交易员类型
        Returns:
            Dict[MarketEnvironment, Any]: 各环境的进化结果
        """
        results = {}

        self.logger.info("启动串行进化")

        for env, data in partitions.items():
            try:
                self.logger.info(f"开始处理环境: {env}")
                result = self._run_single_environment_evolution(env, data, trader_type)
                results[env] = result
                self.logger.info(f"环境 {env} 进化完成")
            except Exception as e:
                self.logger.error(f"环境 {env} 进化失败: {e}")
                results[env] = {"error": str(e), "success": False}

        return results

    def _run_single_environment_evolution(
        self, env: MarketEnvironment, data: pd.DataFrame, trader_type: TraderType
    ) -> dict[str, Any]:
        """运行单个环境的进化
        Args:
            env: 市场环境
            data: 环境数据
            trader_type: 交易员类型
        Returns:
            Dict[str, Any]: 进化结果
        """
        try:
            if self.ai_framework is None:
                raise RuntimeError("ai_framework is not available (DI lookup returned None)")
            # 1. 获取环境特定的评估配置
            eval_config = self.ai_framework.get_environment_evaluation_config(env)

            # 2. 创建示例个体（实际应用中应该从种群中获取）
            individual: dict[str, Any] = {
                "id": f"{trader_type}_{env}_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
                "trader_type": trader_type.value,
                "environment": env.value,
                "model_type": "PPO",
                "learning_rate": 0.0003,
                "batch_size": 64,
                "policy_kwargs": {},
                "algorithm_kwargs": {},
            }

            # 3. 使用环境特定评估
            fitness = float(
                self.ai_framework.evaluate_individual_with_environment(
                    individual=individual,
                    env_data=data,
                    env_tag=env,
                    **eval_config,
                )
            )

            # 4. 构建环境特定模型
            model = self.ai_framework.build_environment_specific_model(individual, env)

            return {
                "success": True,
                "fitness": fitness,
                "individual": individual,
                "model": model,
                "environment": env.value,
                "data_size": len(data),
                "timestamp": datetime.now(),
            }

        except Exception as e:
            self.logger.error(f"单环境进化失败{env}: {e}")
            return {
                "success": False,
                "error": str(e),
                "environment": env.value,
                "timestamp": datetime.now(),
            }

    def aggregate_evolution_results(self, results: dict[MarketEnvironment, Any]) -> dict[str, Any]:
        """聚合进化结果

        Args:
            results: 各环境的进化结果

        Returns:
            Dict[str, Any]: 聚合后的结果统计
        """
        if not results:
            return {"total_environments": 0, "successful_environments": 0}

        successful_results = [r for r in results.values() if r.get("success", False)]
        failed_results = [r for r in results.values() if not r.get("success", False)]

        aggregated: dict[str, Any] = {
            "total_environments": len(results),
            "successful_environments": len(successful_results),
            "failed_environments": len(failed_results),
            "success_rate": len(successful_results) / len(results) if results else 0.0,
        }

        # 计算适应度统计
        if successful_results:
            fitness_scores = [r.get("fitness", 0.0) for r in successful_results]
            aggregated.update(
                {
                    "avg_fitness": sum(fitness_scores) / len(fitness_scores),
                    "max_fitness": max(fitness_scores),
                    "min_fitness": min(fitness_scores),
                    "fitness_std": pd.Series(fitness_scores).std()
                    if len(fitness_scores) > 1
                    else 0.0,
                }
            )

        # 记录环境分布
        env_distribution: dict[str, dict[str, Any]] = {}
        for env, result in results.items():
            fitness_val = result.get("fitness", 0.0)
            env_distribution[env.value] = {
                "success": bool(result.get("success", False)),
                "fitness": float(fitness_val) if isinstance(fitness_val, (int, float)) else 0.0,
                "data_size": int(result.get("data_size", 0) or 0),
            }
        aggregated["environment_distribution"] = env_distribution

        self.logger.info(f"结果聚合完成: {aggregated}")
        return aggregated

    def validate_zoned_results(self, results: dict[MarketEnvironment, Any]) -> bool:
        """验证分区进化结果

        Args:
            results: 进化结果

        Returns:
            bool: 验证是否通过
        """
        if not results:
            self.logger.warning("结果为空，验证失败")
            return False

        # 检查每个环境的结果格式
        for env, result in results.items():
            if not isinstance(result, dict):
                self.logger.error(f"环境 {env} 结果格式错误: 不是字典类型")
                return False

            # 检查必要字段
            required_fields = ["success", "timestamp"]
            for field in required_fields:
                if field not in result:
                    self.logger.error(f"环境 {env} 缺少必要字段: {field}")
                    return False

            # 如果成功，检查适应度字段
            if result.get("success", False):
                if "fitness" not in result:
                    self.logger.error(f"环境 {env} 成功结果缺少适应度字段")
                    return False

                fitness = result["fitness"]
                if not isinstance(fitness, (int, float)) or fitness < 0:
                    self.logger.error(f"环境 {env} 适应度值无效: {fitness}")
                    return False

        self.logger.info("分区进化结果验证通过")
        return True

    def _record_evolution_results(
        self,
        trader_type: TraderType,
        results: dict[MarketEnvironment, Any],
        aggregated_results: dict[str, Any],
    ):
        """记录进化结果到监控器

        Args:
            trader_type: 交易员类型
            results: 原始结果
            aggregated_results: 聚合结果
        """
        try:
            if not self.evolution_monitor:
                self.logger.warning("EvolutionMonitor未初始化，跳过结果记录")
                return

            # 记录每个环境的结果
            for env, result in results.items():
                if result.get("success", False):
                    # 构造性能记录
                    performance_record: dict[str, Any] = {
                        "generation": self._current_generation,
                        "strategy_name": f"{trader_type}_{env}_strategy",
                        "trader_type": trader_type.value,
                        "environment": getattr(env, "value", str(env)),
                        "fitness": result.get("fitness", 0.0),
                        "timestamp": result.get("timestamp", datetime.now()),
                    }

                    # 严禁造假：不从 fitness 派生“模拟收益/夏普”等；仅在调用链显式提供真实指标时才记录。
                    metrics = result.get("performance_metrics")
                    if isinstance(metrics, dict):
                        for k in [
                            "total_return",
                            "sharpe_ratio",
                            "win_rate",
                            "max_drawdown",
                            "profit_factor",
                            "alpha",
                            "beta",
                            "volatility",
                            "novelty_score",
                        ]:
                            if k in metrics:
                                performance_record[k] = metrics.get(k)

                    # 记录到监控器（假设有相应的方法）
                    if hasattr(self.evolution_monitor, "record_generation_performance"):
                        self.evolution_monitor.record_generation_performance(
                            trader_type, self._current_generation, performance_record
                        )

            # 更新执行统计
            self._execution_stats[trader_type] = {
                "last_execution": datetime.now(),
                "total_environments": aggregated_results.get("total_environments", 0),
                "success_rate": aggregated_results.get("success_rate", 0.0),
                "avg_fitness": aggregated_results.get("avg_fitness", 0.0),
            }

            self.logger.info(f"进化结果已记录到监控器: {trader_type}")

        except Exception as e:
            self.logger.error(f"记录进化结果失败: {e}")

    def get_execution_stats(self) -> dict[str, Any]:
        """获取执行统计信息

        Returns:
            Dict[str, Any]: 执行统计
        """
        return {
            "current_generation": self._current_generation,
            "execution_stats": self._execution_stats.copy(),
            "total_executions": len(self._execution_stats),
        }

    def set_current_generation(self, generation: int):
        """设置当前代数

        Args:
            generation: 代数
        """
        self._current_generation = generation
        self.logger.info(f"当前代数设置为: {generation}")
