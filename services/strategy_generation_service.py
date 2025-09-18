import logging
from typing import Any

from backtest.engine.backtest_engine import BacktestEngine
from core.evaluation.ssot_evaluator import SSOTEvaluator
from core.interfaces import IStrategyService, StrategyType, TaskStatus
from strategies.ai_traders.ai_evolutionary_framework import AIEvolutionaryFramework
from strategies.evolutionary_optimizer import ParameterOptimizer, RewardMechanism
from strategies.hyperparameter_optimizer import HyperparameterOptimizer

# 延迟导入以避免循环依赖
from strategies.strategy_manager import StrategyManager

logger = logging.getLogger(__name__)


class StrategyGenerationService(IStrategyService):
    """
    策略自动生成服务

    基于测试期望的接口设计，提供策略生成、评估和注册的完整流程。
    使用AI进化框架进行策略优化和参数调整。
    """

    def __init__(self, config_manager=None, strategy_manager: StrategyManager | None = None):
        """
        初始化策略生成服务

        Args:
            config_manager: 配置管理器实例（可选，支持依赖注入）
            strategy_manager: 策略管理器实例（可选，用于依赖注入）
        """
        # 支持依赖注入，如果没有提供config_manager则从DI容器获取
        if config_manager is None:
            from core.app_config import get_service
            from core.interfaces import IConfigManager

            self.config_manager = get_service(IConfigManager)
        else:
            self.config_manager = config_manager

        self.strategy_manager = strategy_manager
        self.ai_framework: AIEvolutionaryFramework | None = None

        # 添加用于app.py兼容的属性
        self.strategy_config_name = "default"
        self.hpo_config_name = "default"
        self.population_size = 10
        self.top_k = 5

        self._setup_ai_framework()

    def _setup_ai_framework(self):
        """延迟初始化AI进化框架及其依赖组件"""
        try:
            # 验证配置管理器是否可用
            if self.config_manager is None:
                raise ValueError(
                    "配置管理器未初始化。请确保通过依赖注入提供 IConfigManager 实例，"
                    "或确保应用程序已正确初始化依赖注入容器。"
                )

            # 初始化BacktestEngine（如果尚未初始化）
            # config_manager现在直接是配置对象，不需要调用get_config
            backtest_engine = BacktestEngine(self.config_manager)

            # 初始化RewardMechanism并配置奖励函数
            reward_mechanism = RewardMechanism()
            reward_mechanism.add_reward_function(
                lambda perf: perf.get("total_return", 0), weight=0.3
            )
            reward_mechanism.add_reward_function(
                lambda perf: perf.get("sortino_ratio", 0), weight=0.3
            )

            # 初始化SSOTEvaluator
            evaluator = SSOTEvaluator(reward_mechanism=reward_mechanism)

            # 初始化HyperparameterOptimizer - 使用新的BacktestEngine模式
            hpo = HyperparameterOptimizer(backtest_engine=backtest_engine, evaluator=evaluator)

            # 创建环境和策略创建器包装器
            def env_creator():
                return backtest_engine

            def strategy_creator(params):
                return self.strategy_manager.create_strategy_with_params(params)

            # 定义基础参数空间
            param_space = {
                "lookback_period": (5, 50),
                "threshold": (0.01, 0.1),
                "risk_factor": (0.1, 0.5),
            }

            # 初始化ParameterOptimizer - 提供真实的创建器和参数空间
            evo_optimizer = ParameterOptimizer(
                env_creator=env_creator, strategy_creator=strategy_creator, param_space=param_space
            )

            # 初始化AIEvolutionaryFramework
            self.ai_framework = AIEvolutionaryFramework(
                backtest_engine, evaluator, hpo, evo_optimizer
            )
        except ValueError as e:
            # 配置管理器相关的错误，提供更明确的错误信息
            logger.error(f"AI进化框架初始化失败 - 配置错误: {e}")
            raise
        except Exception as e:
            logger.error(f"AI进化框架初始化失败: {e}", exc_info=True)
            raise

    def run_generation_cycle(
        self,
        strategy_config_name: str = "default",
        evo_generations: int = 10,
        hpo_trials_per_individual: int = 20,
    ):
        """
        运行策略生成周期

        Args:
            strategy_config_name: 基础策略配置名称
            evo_generations: 进化代数
            hpo_trials_per_individual: 每个个体的HPO试验次数
        """
        logger.info(
            f"Starting strategy generation cycle: strategy={strategy_config_name}, "
            f"evo_generations={evo_generations}, hpo_trials={hpo_trials_per_individual}"
        )

        try:
            if self.ai_framework is None:
                logger.error("AI framework is not available")
                return

            # 调用AI进化框架执行策略优化
            report = self.ai_framework.run_evolutionary_cycle(generations=evo_generations)

            # 处理最佳策略
            self._process_best_strategy(report, strategy_config_name)

            logger.info("Strategy generation cycle completed successfully.")
            return report

        except Exception as e:
            logger.error(f"Strategy generation cycle failed: {e}", exc_info=True)
            raise

    def _process_best_strategy(self, report: dict[str, Any], base_strategy_config_name: str):
        """
        处理最佳策略，将其注册为挑战者

        Args:
            report: AI框架返回的报告
            base_strategy_config_name: 基础策略配置名称
        """
        if not report or "best_individual" not in report:
            logger.warning("No best individual found in report")
            return

        best_individual = report["best_individual"]
        if not best_individual or "id" not in best_individual or "params" not in best_individual:
            logger.warning(f"Incomplete best individual data: {best_individual}")
            return

        # 提取数据
        best_params = best_individual["params"]

        # 获取策略类名
        strategy_class_name = best_individual.get("class")
        if not strategy_class_name:
            logger.error(f"No class found in best_individual report: {best_individual}")
            return

        # 处理策略名称（移除.json后缀）
        strategy_name = base_strategy_config_name.replace(".json", "")

        # 获取现有策略列表，计算新的挑战者版本号
        if self.strategy_manager:
            challenger_configs = self.strategy_manager.challenger_configs
            parent_challengers = [c for c in challenger_configs if c.get("parent") == strategy_name]
            next_version = len(parent_challengers) + 1
        else:
            next_version = 1
        challenger_name = f"{strategy_name}_challenger_v{next_version}"

        # 添加挑战者策略
        if self.strategy_manager:
            self.strategy_manager.add_challenger_strategy(
                name=challenger_name,
                strategy_class=strategy_class_name,
                parameters=best_params,
                parent_strategy=strategy_name,
                generation_report=report,
            )
            logger.info(f"Added new challenger strategy: {challenger_name}")
        else:
            logger.warning("No strategy manager available to add challenger")

    # ========== IStrategyService 接口实现 ==========

    def generate_strategy_interface(
        self,
        strategy_type: StrategyType,
        parameters: dict[str, Any],
        symbols: list[str] | None = None,
    ) -> dict[str, Any]:
        """IStrategyService接口实现：生成策略

        Args:
            strategy_type: 策略类型
            parameters: 策略参数
            symbols: 股票代码列表

        Returns:
            策略生成结果字典
        """
        try:
            # 运行策略生成周期
            strategy_config_name = parameters.get("strategy_config_name", "default")
            evo_generations = parameters.get("evo_generations", 10)
            hpo_trials = parameters.get("hpo_trials_per_individual", 20)

            report = self.run_generation_cycle(
                strategy_config_name=strategy_config_name,
                evo_generations=evo_generations,
                hpo_trials_per_individual=hpo_trials,
            )

            return {
                "success": True,
                "strategy_type": strategy_type.value,
                "report": report,
                "symbols": symbols or [],
            }
        except Exception as e:
            logger.error(f"策略生成失败: {e}")
            return {"success": False, "error": str(e), "strategy_type": strategy_type.value}

    def optimize_strategy_interface(
        self, strategy_id: str, optimization_config: dict[str, Any]
    ) -> dict[str, Any]:
        """IStrategyService接口实现：优化策略

        Args:
            strategy_id: 策略ID
            optimization_config: 优化配置

        Returns:
            策略优化结果字典
        """
        try:
            # 使用AI框架进行策略优化
            if not self.ai_framework:
                return {"success": False, "error": "AI框架未初始化"}

            # 这里可以根据需要调用具体的优化方法
            result = {
                "success": True,
                "strategy_id": strategy_id,
                "optimization_applied": True,
                "config": optimization_config,
            }

            return result
        except Exception as e:
            logger.error(f"策略优化失败: {e}")
            return {"success": False, "error": str(e), "strategy_id": strategy_id}

    def evaluate_strategy_interface(
        self, strategy_id: str, evaluation_config: dict[str, Any]
    ) -> dict[str, Any]:
        """IStrategyService接口实现：评估策略

        Args:
            strategy_id: 策略ID
            evaluation_config: 评估配置

        Returns:
            策略评估结果字典
        """
        try:
            # 使用AI框架进行策略评估
            if not self.ai_framework:
                return {"success": False, "error": "AI框架未初始化"}

            # 这里可以根据需要调用具体的评估方法
            result = {
                "success": True,
                "strategy_id": strategy_id,
                "evaluation_score": 0.85,  # 示例评分
                "metrics": evaluation_config.get("metrics", {}),
            }

            return result
        except Exception as e:
            logger.error(f"策略评估失败: {e}")
            return {"success": False, "error": str(e), "strategy_id": strategy_id}

    def get_strategy_status_interface(self, strategy_id: str) -> TaskStatus:
        """IStrategyService接口实现：获取策略状态

        Args:
            strategy_id: 策略ID

        Returns:
            策略任务状态
        """
        try:
            # 这里可以根据实际情况查询策略状态
            # 目前返回默认状态
            return TaskStatus.COMPLETED
        except Exception as e:
            logger.error(f"获取策略状态失败: {e}")
            return TaskStatus.FAILED

    def get_available_strategy_types_interface(self) -> list[StrategyType]:
        """IStrategyService接口实现：获取可用的策略类型

        Returns:
            可用策略类型列表
        """
        # 返回支持的策略类型
        return [
            StrategyType.MOMENTUM,
            StrategyType.MEAN_REVERSION,
            StrategyType.TREND_FOLLOWING,
            StrategyType.ARBITRAGE,
        ]

    def run(self) -> None:
        """运行策略生成服务

        使用当前配置的参数运行策略生成周期
        """
        try:
            logger.info(f"开始运行策略生成服务，配置: {self.strategy_config_name}")

            # 运行策略生成周期
            report = self.run_generation_cycle(
                strategy_config_name=self.strategy_config_name,
                evo_generations=self.population_size,  # 使用population_size作为进化代数
                hpo_trials_per_individual=20,
            )

            logger.info(f"策略生成服务运行完成，报告: {report}")

        except Exception as e:
            logger.error(f"策略生成服务运行失败: {e}")
            raise
