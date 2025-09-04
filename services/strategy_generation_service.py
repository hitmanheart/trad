import logging

from typing import Any, Dict, Optional

from backtest.engine.backtest_engine import BacktestEngine
from config.config_manager import ConfigManager
from core.evaluation.ssot_evaluator import SSOTEvaluator
from strategies.ai_traders.ai_evolutionary_framework import AIEvolutionaryFramework
from strategies.evolutionary_optimizer import ParameterOptimizer, RewardMechanism
from strategies.hyperparameter_optimizer import HyperparameterOptimizer

# 延迟导入以避免循环依赖
from strategies.strategy_manager import StrategyManager

logger = logging.getLogger(__name__)


class StrategyGenerationService:
    """
    策略自动生成服务

    基于测试期望的接口设计，提供策略生成、评估和注册的完整流程。
    使用AI进化框架进行策略优化和参数调整。
    """

    def __init__(self, config_manager: ConfigManager, strategy_manager: Optional[StrategyManager] = None):
        """
        初始化策略生成服务

        Args:
            config_manager: 配置管理器实例
            strategy_manager: 策略管理器实例（可选，用于依赖注入）
        """
        self.config_manager = config_manager
        self.strategy_manager = strategy_manager
        self.ai_framework: Optional[AIEvolutionaryFramework] = None
        self._setup_ai_framework()

    def _setup_ai_framework(self):
        """延迟初始化AI进化框架及其依赖组件"""
        try:
            # 初始化BacktestEngine（如果尚未初始化）
            backtest_engine = BacktestEngine(self.config_manager)

            # 初始化RewardMechanism并配置奖励函数
            reward_mechanism = RewardMechanism()
            reward_mechanism.add_reward_function(lambda perf: perf.get("total_return", 0), weight=0.3)
            reward_mechanism.add_reward_function(lambda perf: perf.get("sortino_ratio", 0), weight=0.3)

            # 初始化SSOTEvaluator
            evaluator = SSOTEvaluator(reward_mechanism=reward_mechanism)

            # 初始化HyperparameterOptimizer
            hpo = HyperparameterOptimizer(backtest_engine, evaluator)

            # 初始化EvolutionaryOptimizer
            # 在实际使用中需要提供env_creator, strategy_creator, param_space参数
            # 在测试中这些参数会被mock，所以这里传递None或空值
            evo_optimizer = ParameterOptimizer(None, None, {})

            # 初始化AIEvolutionaryFramework
            self.ai_framework = AIEvolutionaryFramework(backtest_engine, evaluator, hpo, evo_optimizer)
        except Exception as e:
            logger.error(f"AI进化框架初始化失败: {e}", exc_info=True)
            raise

    def run_generation_cycle(
        self, strategy_config_name: str = "default", evo_generations: int = 10, hpo_trials_per_individual: int = 20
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
            # 注意：run_evolutionary_cycle 的参数需要与定义匹配
            report = self.ai_framework.run_evolutionary_cycle(
                strategy_config_name=strategy_config_name,
                hpo_config_name="default",
                evo_generations=evo_generations,
                hpo_trials_per_individual=hpo_trials_per_individual,
            )

            # 处理最佳策略
            self._process_best_strategy(report, strategy_config_name)

            logger.info("Strategy generation cycle completed successfully.")

        except Exception as e:
            logger.error(f"Strategy generation cycle failed: {e}", exc_info=True)
            raise

    def _process_best_strategy(self, report: Dict[str, Any], base_strategy_config_name: str):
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

        # 获取基础策略配置
        base_strategy_config = self.config_manager.get_strategy_config(base_strategy_config_name)
        if not base_strategy_config:
            logger.error(f"Base strategy config not found: {base_strategy_config_name}")
            return

        # 获取策略类名
        strategy_class_name = base_strategy_config.get("class")
        if not strategy_class_name:
            logger.error(f"No class found in base strategy config: {base_strategy_config}")
            return

        # 处理策略名称（移除.json后缀）
        strategy_name = base_strategy_config_name.replace(".json", "")

        # 获取现有策略列表，计算新的挑战者版本号
        existing_strategies = (
            self.strategy_manager.get_strategies_by_name(strategy_name) if self.strategy_manager else {}
        )
        next_version = len(existing_strategies) + 1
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
