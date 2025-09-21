import logging
from datetime import datetime

from backtest.engine.backtest_engine import BacktestEngine
from core.evaluation.ssot_evaluator import SSOTEvaluator
from strategies.evolutionary_optimizer import ParameterOptimizer as EvolutionaryOptimizer
from strategies.hyperparameter_optimizer import HyperparameterOptimizer

logger = logging.getLogger(__name__)


class AIEvolutionaryFramework:
    """
    AI进化框架协调整个自优化循环，
    集成进化算法、超参数优化和严格评估，
    以持续改进交易策略。
    """

    def __init__(
        self,
        backtest_engine: BacktestEngine,
        evaluator: SSOTEvaluator,
        hyperparameter_optimizer: HyperparameterOptimizer,
        evolutionary_optimizer: EvolutionaryOptimizer,
    ):
        """
        初始化AI进化框架。

        参数：
            backtest_engine (BacktestEngine): 回测引擎
            evaluator (SSOTEvaluator): 策略评估器
            hyperparameter_optimizer (HyperparameterOptimizer): HPO引擎
            evolutionary_optimizer (EvolutionaryOptimizer): 进化算法引擎
        """
        self.backtest_engine = backtest_engine
        self.evaluator = evaluator
        self.hpo = hyperparameter_optimizer
        self.evo = evolutionary_optimizer
        self._strategy_config_name = None
        self._hpo_config_name = None
        self._hpo_trials_per_individual = 0

    def run_evolutionary_cycle(self, generations: int = 10) -> dict:
        """运行进化周期"""
        logger.info(f"开始进化周期，共 {generations} 代")

        try:
            # 调用ParameterOptimizer的run_optimization方法
            best_params, best_score = self.evo.run_optimization(
                evaluate_individual_func=self._evaluate_individual_with_hpo,
                n_generations=generations,
            )

            # 生成报告
            report = {
                "best_params": best_params,
                "best_score": best_score,
                "generations": generations,
                "timestamp": datetime.now().isoformat(),
                "framework": "AIEvolutionaryFramework",
            }

            logger.info(f"进化周期完成 - 最佳分数: {best_score}")
            return report

        except Exception as e:
            logger.error(f"进化周期执行失败: {e}")
            raise

    def _evaluate_individual_with_hpo(self, params: dict) -> float:
        """
        进化算法中个体的评估函数。
        此函数为给定参数集运行完整的HPO周期。
        来自进化算法的'params'用于覆盖/设置HPO运行的基础策略配置。

        参数：
            params (Dict): 来自进化算法的个体参数

        返回：
            float: 此个体在HPO期间达到的最佳分数
        """
        logger.info(f"Evaluating individual with params: {params}")

        # 假设HPO过程可以通过修改配置触发。
        # HyperparameterOptimizer中的`run_optimization`方法需要
        # 适配以接受参数覆盖。
        best_hpo_params, best_hpo_score = self.hpo.run_optimization(
            parameter_overrides=params, n_trials=self._hpo_trials_per_individual
        )

        logger.info(f"HPO for individual completed. Best score: {best_hpo_score}")

        return best_hpo_score
