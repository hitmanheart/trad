import logging
from datetime import datetime

from backtest.engine.backtest_engine import BacktestEngine
from core.evaluation.ssot_evaluator import SSOTEvaluator
from strategies.evolutionary_optimizer import ParameterOptimizer as EvolutionaryOptimizer
from strategies.hyperparameter_optimizer import HyperparameterOptimizer

logger = logging.getLogger(__name__)


class AIEvolutionaryFramework:
    """
    AI Evolutionary Framework orchestrates the entire self-optimization loop,
    integrating evolutionary algorithms, hyperparameter optimization, and
    rigorous evaluation to continuously improve trading strategies.
    """

    def __init__(
        self,
        backtest_engine: BacktestEngine,
        evaluator: SSOTEvaluator,
        hyperparameter_optimizer: HyperparameterOptimizer,
        evolutionary_optimizer: EvolutionaryOptimizer,
    ):
        """
        Initializes the AIEvolutionaryFramework.

        Args:
            backtest_engine (BacktestEngine): The backtesting engine.
            evaluator (SSOTEvaluator): The strategy evaluator.
            hyperparameter_optimizer (HyperparameterOptimizer): The HPO engine.
            evolutionary_optimizer (EvolutionaryOptimizer): The evolutionary algorithm engine.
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

            logger.info(f"进化周期完成 - 最佳得分: {best_score}")
            return report

        except Exception as e:
            logger.error(f"进化周期执行失败: {e}")
            raise

    def _evaluate_individual_with_hpo(self, params: dict) -> float:
        """
        Evaluation function for an individual in the evolutionary algorithm.
        This function runs a full HPO cycle for the given set of parameters.
        The 'params' from the evolutionary algorithm are used to override/set
        the base strategy configuration for the HPO run.

        Args:
            params (Dict): The parameters of the individual from the evolutionary algorithm.

        Returns:
            float: The best score achieved during the HPO for this individual.
        """
        logger.info(f"Evaluating individual with params: {params}")

        # Assume the HPO process can be triggered with a modified configuration.
        # The `run_optimization` method in HyperparameterOptimizer needs to be
        # adapted to accept parameter overrides.
        best_hpo_params, best_hpo_score = self.hpo.run_optimization(
            parameter_overrides=params, n_trials=self._hpo_trials_per_individual
        )

        logger.info(f"HPO for individual completed. Best score: {best_hpo_score}")

        return best_hpo_score
