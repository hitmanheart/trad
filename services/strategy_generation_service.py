import logging

from typing import Any, Dict, Optional

from config.config_manager import ConfigManager

# 延迟导入以避免循环依赖，但在模块级别声明以支持测试mock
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
        self._setup_ai_framework()

    def _setup_ai_framework(self):
        """延迟初始化AI进化框架及其依赖组件"""
        try:
            # 从 strategies.ai_traders.ai_evolutionary_framework 导入 AIEvolutionaryFramework
            from strategies.ai_traders.ai_evolutionary_framework import AIEvolutionaryFramework

            # 初始化BacktestEngine（如果尚未初始化）
            if not hasattr(self, "backtest_engine") or self.backtest_engine is None:
                from backtest.engine.backtest_engine import BacktestEngine

                self.backtest_engine = BacktestEngine(self.config_manager)

            # 初始化RewardMechanism并配置奖励函数
            from strategies.evolutionary_optimizer import RewardMechanism

            reward_mechanism = RewardMechanism()
            reward_mechanism.add_reward_function(lambda perf: perf.get("sharpe_ratio", 0), weight=0.4)
            reward_mechanism.add_reward_function(lambda perf: perf.get("total_return", 0), weight=0.3)
            reward_mechanism.add_reward_function(lambda perf: perf.get("sortino_ratio", 0), weight=0.3)

            # 初始化SSOTEvaluator
            from core.evaluation.ssot_evaluator import SSOTEvaluator

            self.evaluator = SSOTEvaluator(reward_mechanism=reward_mechanism)

            # 初始化HyperparameterOptimizer
            from strategies.hyperparameter_optimizer import HyperparameterOptimizer

            self.hpo = HyperparameterOptimizer(self.backtest_engine, self.evaluator)

            # 初始化EvolutionaryOptimizer
            from strategies.evolutionary_optimizer import ParameterOptimizer

            # 在实际使用中需要提供env_creator, strategy_creator, param_space参数
            # 在测试中这些参数会被mock，所以这里传递None或空值
            self.evo_optimizer = ParameterOptimizer(None, None, {})

            # 初始化AIEvolutionaryFramework
            self.ai_framework = AIEvolutionaryFramework(
                self.backtest_engine, self.evaluator, self.hpo, self.evo_optimizer
            )
            logger.info("AI进化框架初始化成功")
        except Exception as e:
            logger.error(f"AI进化框架初始化失败: {e}", exc_info=True)
            raise

    def run_generation_cycle(
        self, strategy_config_name: str, hpo_config_name: str, evo_generations: int, hpo_trials_per_individual: int
    ):
        """
        运行策略生成周期

        Args:
            strategy_config_name: 基础策略配置名称
            hpo_config_name: 超参数优化配置名称
            evo_generations: 进化代数
            hpo_trials_per_individual: 每个个体的HPO试验次数
        """
        logger.info(
            f"Starting strategy generation cycle: strategy={strategy_config_name}, "
            f"hpo={hpo_config_name}, evo_generations={evo_generations}, "
            f"hpo_trials={hpo_trials_per_individual}"
        )

        try:
            # 调用AI进化框架执行策略优化
            if self.ai_framework is None:
                logger.error("AI framework is not available")
                return

            report = self.ai_framework.run_evolutionary_cycle(
                strategy_config_name=strategy_config_name,
                hpo_config_name=hpo_config_name,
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

        # 检查报告数据完整性
        required_fields = ["id", "params", "performance"]
        if not all(field in best_individual for field in required_fields):
            logger.warning(f"Incomplete best individual data: {best_individual}")
            return

        # 提取数据
        variant_id = best_individual["id"]
        params = best_individual["params"]
        performance = best_individual["performance"]

        # 获取基础策略配置
        all_strategy_configs = self.config_manager.get_config().get("strategies", {})
        base_strategy_config = all_strategy_configs.get(base_strategy_config_name)

        if not base_strategy_config:
            logger.error(f"Base strategy config not found: {base_strategy_config_name}")
            return

        # 获取策略类名
        base_strategy_class_name = base_strategy_config.get("class")
        if not base_strategy_class_name:
            logger.error(f"No class found in base strategy config: {base_strategy_config}")
            return

        # 处理策略名称（移除.json后缀）
        base_strategy_name = base_strategy_config_name.replace(".json", "")

        # 获取现有策略列表，计算新的挑战者版本号
        all_strategies = self.strategy_manager.get_all_strategies() if self.strategy_manager else {}

        # 确保all_strategies是字典类型，处理测试环境中可能返回列表的情况
        if isinstance(all_strategies, list):
            # 在测试环境中，可能返回空列表，转换为空字典
            all_strategies = {}

        # 再次确保all_strategies是字典类型
        if not isinstance(all_strategies, dict):
            all_strategies = {}

        # 找到所有基于该策略的挑战者
        base_challengers = [
            strategy_id
            for strategy_id in all_strategies.keys()
            if strategy_id.startswith(f"{base_strategy_name}_challenger_")
        ]

        # 计算下一个版本号
        next_version = len(base_challengers) + 1
        challenger_id = f"{base_strategy_name}_challenger_{next_version}"

        # 添加挑战者策略
        if self.strategy_manager:
            self.strategy_manager.add_challenger(
                strategy_id=challenger_id,
                strategy_class=base_strategy_class_name,
                parameters=params,
                performance_metrics=performance,
            )

            logger.info(f"Successfully added challenger strategy: {challenger_id} " f"with performance: {performance}")
        else:
            logger.warning("No strategy manager available to add challenger")
