import logging

from typing import Any, Dict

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

    def run_evolutionary_cycle(
        self,
        strategy_config_name: str,
        hpo_config_name: str,
        evo_generations: int = 10,
        hpo_trials_per_individual: int = 20,
    ) -> Dict[str, Any]:
        """
        Runs the full evolutionary cycle.

        Args:
            strategy_config_name (str): Base configuration for the strategy.
            hpo_config_name (str): Configuration for the HPO task.
            evo_generations (int): Number of generations for the evolutionary algorithm.
            hpo_trials_per_individual (int): Number of HPO trials for each individual.

        Returns:
            Dict[str, Any]: A report of the best strategy found.
        """
        logger.info("Starting AI evolutionary cycle.")

        self._strategy_config_name = strategy_config_name
        self._hpo_config_name = hpo_config_name
        self._hpo_trials_per_individual = hpo_trials_per_individual

        # Set the evaluation function for the evolutionary optimizer
        self.evo.evaluation_function = self._evaluate_individual_with_hpo

        # Run the evolutionary optimization
        best_params_from_evo = self.evo.run(generations=evo_generations)

        logger.info(f"Best overall score from evolution: {self.evo.best_score}")

        # Create a unique strategy variant ID
        base_name = (
            strategy_config_name.replace(".json", "")
            if strategy_config_name.endswith(".json")
            else strategy_config_name
        )
        strategy_variant_id = f"{base_name}_evo_best"

        # Final report - structured to match StrategyGenerationService expectations
        report = {
            "strategy_variant_id": strategy_variant_id,
            "generation_source": "AIEvolutionaryFramework",
            "config": {
                "params": best_params_from_evo,
                "performance": {
                    "score": self.evo.best_score,
                    "sharpe": getattr(self.evo, "best_sharpe", 0.0),
                    "return": getattr(self.evo, "best_return", 0.0),
                },
            },
            "evolutionary_summary": {
                "generations": evo_generations,
                "hpo_trials_per_individual": hpo_trials_per_individual,
                "total_evaluations": evo_generations * self.evo.population_size,  # Approximation
                "best_score": self.evo.best_score,
            },
        }

        return report

    def _evaluate_individual_with_hpo(self, params: Dict) -> float:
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
