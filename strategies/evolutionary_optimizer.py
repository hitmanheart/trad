import json
import random
from collections.abc import Callable
from copy import deepcopy
from datetime import datetime

import numpy as np

from core.governance.version_control import get_git_commit_hash
from core.logging.log_config import get_logger

logger = get_logger(__name__)


# scikit-learn 1.0+ no longer exports sharpe_ratio directly.
# Using a custom implementation.
def sharpe_ratio(returns, risk_free_rate=0.0, periods=252):
    """
    Calculates the Sharpe ratio.
    :param returns: Series of returns.
    :param risk_free_rate: Risk-free rate.
    :param periods: Number of trading periods in a year.
    """
    if len(returns) < 2:
        return 0.0
    mean_return = np.mean(returns) * periods
    std_dev = np.std(returns) * np.sqrt(periods)
    if std_dev == 0:
        return 0.0
    return (mean_return - risk_free_rate) / std_dev


# Fallback for stable_baselines3 evaluate_policy
try:
    from stable_baselines3.common.evaluation import evaluate_policy as _sb3_evaluate_policy
except ImportError:
    _sb3_evaluate_policy = None
    logger.warning(
        "stable_baselines3 not found. Using a lightweight fallback for policy evaluation."
    )


def evaluate_policy(model, env, n_eval_episodes=10):
    """
    Generic evaluation function.
    - Uses stable_baselines3's evaluate_policy if available.
    - Otherwise, uses a lightweight fallback.
    Returns (mean_reward, std_reward).
    """
    if _sb3_evaluate_policy:
        return _sb3_evaluate_policy(model, env, n_eval_episodes=n_eval_episodes)
    else:
        # Lightweight fallback implementation
        totals = []
        for _ in range(n_eval_episodes):
            obs = env.reset()
            total = 0
            done = False
            steps = 0
            while not done:
                action = 0  # Default action
                if hasattr(model, "predict"):
                    try:
                        action, _ = model.predict(obs, deterministic=True)
                    except Exception:
                        if hasattr(model, "make_decision"):
                            action = model.make_decision(obs)

                step_out = env.step(action)

                if isinstance(step_out, list | tuple) and len(step_out) == 4:
                    obs, reward, done, _ = step_out
                elif isinstance(step_out, list | tuple) and len(step_out) == 5:
                    obs, reward, terminated, truncated, _ = step_out
                    done = terminated or truncated
                else:
                    raise ValueError("Unexpected output from env.step()")

                total += reward
                steps += 1
            totals.append(total)

        mean_reward = np.mean(totals)
        std_reward = np.std(totals)
        logger.info(f"Fallback evaluation: mean_reward={mean_reward:.2f} +/- {std_reward:.2f}")
        return mean_reward, std_reward


class RewardMechanism:
    """
    A class for managing multiple reward functions with dynamic weight adjustment.
    """

    def __init__(self):
        self.reward_functions: list[Callable] = []
        self.weights: list[float] = []
        self.base_weights: list[float] = []
        self.market_environment: dict | None = None

    def add_reward_function(self, func: Callable, weight: float = 1.0):
        """Adds a reward function and its weight."""
        self.reward_functions.append(func)
        self.weights.append(weight)
        self.base_weights.append(weight)

    def set_market_environment(self, environment: dict):
        """Sets the current market environment and adjusts weights."""
        self.market_environment = environment
        self._adjust_weights_based_on_environment()

    def _adjust_weights_based_on_environment(self):
        """Dynamically adjusts reward weights based on the market environment."""
        if not self.market_environment:
            return

        trend_strength = self.market_environment.get("trend_strength", 0.5)
        volatility = self.market_environment.get("volatility", 0.5)
        liquidity = self.market_environment.get("liquidity", 0.5)

        for i, func in enumerate(self.reward_functions):
            func_name = func.__name__
            if "return" in func_name:
                # Increase return weight in strong trends
                self.weights[i] = self.base_weights[i] * (1 + trend_strength)
            elif "sharpe" in func_name:
                # Increase Sharpe ratio weight in high volatility
                self.weights[i] = self.base_weights[i] * (1 + volatility)
            elif "drawdown" in func_name:
                # Increase drawdown penalty in low liquidity
                self.weights[i] = self.base_weights[i] * (1 + (1 - liquidity))

        # Normalize weights
        total_weight = sum(self.weights)
        if total_weight > 0:
            self.weights = [w / total_weight for w in self.weights]

    def calculate_reward(self, *args, **kwargs) -> float:
        """Calculates the combined reward."""
        total_reward = 0.0
        for i, func in enumerate(self.reward_functions):
            try:
                reward = func(*args, **kwargs)
                total_reward += self.weights[i] * reward
            except Exception as e:
                logger.error(f"Error calculating reward for {func.__name__}: {e}", exc_info=True)
        return total_reward

    def calculate_total_reward(self, metrics: dict) -> float:
        """计算基于指标字典的总奖励值

        :param metrics: 包含各种性能指标的字典
        :return: 总奖励值
        """
        total_reward = 0.0

        # 提取指标并应用奖励函数
        for i, func in enumerate(self.reward_functions):
            try:
                func_name = func.__name__

                if "risk_adjusted_return" in func_name and "returns" in metrics:
                    reward = func(metrics["returns"])
                elif "sharpe_ratio" in func_name and "returns" in metrics:
                    reward = func(metrics["returns"])
                elif "max_drawdown" in func_name and "max_drawdown" in metrics:
                    reward = func(metrics["max_drawdown"])
                elif (
                    "win_rate" in func_name
                    and "win_trades" in metrics
                    and "total_trades" in metrics
                ):
                    reward = func(metrics["win_trades"], metrics["total_trades"])
                elif (
                    "profit_loss_ratio" in func_name
                    and "total_profit" in metrics
                    and "total_loss" in metrics
                ):
                    reward = func(metrics["total_profit"], metrics["total_loss"])
                else:
                    # 如果找不到匹配的指标，跳过此奖励函数
                    continue

                total_reward += self.weights[i] * reward
            except Exception as e:
                logger.error(
                    f"Error calculating total reward for {func.__name__}: {e}", exc_info=True
                )

        return total_reward


class ParameterOptimizer:
    """
    Parameter optimizer using an improved genetic algorithm.
    """

    def __init__(
        self, env_creator: Callable, strategy_creator: Callable, param_space: dict, n_jobs: int = 1
    ):
        self.env_creator = env_creator
        self.strategy_creator = strategy_creator
        self.param_space = param_space
        self.n_jobs = n_jobs
        self.best_params: dict | None = None
        self.best_score = -np.inf
        self.no_improvement_count = 0
        self.max_no_improvement = 10  # For early stopping

    def run_optimization(
        self,
        generations: int = 50,
        population_size: int = 20,
        initial_mutation_rate: float = 0.1,
        elitism_rate: float = 0.2,
        selection_method: str = "tournament",
        tournament_size: int = 3,
        evaluate_individual_func: Callable[[dict], float] | None = None,
    ) -> dict | None:
        """
        Optimizes parameters using an improved genetic algorithm.
        """
        evaluate_func = evaluate_individual_func or self._evaluate_individual
        population = self._initialize_population(population_size)
        elitism_count = int(population_size * elitism_rate)

        for generation in range(generations):
            current_mutation_rate = self._adjust_mutation_rate(
                initial_mutation_rate, generation, generations
            )

            scores = self._evaluate_population(population, evaluate_func)

            sorted_population = [
                x
                for _, x in sorted(
                    zip(scores, population, strict=False), key=lambda pair: pair[0], reverse=True
                )
            ]
            sorted_scores = sorted(scores, reverse=True)

            current_best_score = sorted_scores[0]
            current_best_params = sorted_population[0]

            elites = deepcopy(sorted_population[:elitism_count])
            # Mutate elites slightly
            for i in range(len(elites)):
                elites[i] = self._mutate_individual(elites[i], current_mutation_rate * 0.5)

            parents = self._select_parents(
                population,
                scores,
                population_size - elitism_count,
                selection_method,
                tournament_size,
            )

            offspring = self._crossover_and_mutate(
                parents, population_size - elitism_count, current_mutation_rate
            )

            population = elites + offspring

            if current_best_score > self.best_score + 1e-6:
                self.best_score = current_best_score
                self.best_params = current_best_params
                self.no_improvement_count = 0
                logger.info(
                    f"Generation {generation}: New best score {self.best_score:.4f} "
                    f"with params {self.best_params}"
                )
            else:
                self.no_improvement_count += 1
                logger.info(
                    f"Generation {generation}: No improvement. Count: {self.no_improvement_count}"
                )

            if self._check_early_stopping():
                logger.info(f"Early stopping after {generation} generations due to no improvement.")
                break

        self._save_best_params("best_params.json")
        return self.best_params

    def _initialize_population(self, size: int) -> list[dict]:
        """Initializes population with stratified sampling for diversity."""
        population = []

        # Add boundary parameters
        boundary_params = []
        for name, (low, high) in self.param_space.items():
            boundary_params.append({name: low})
            boundary_params.append({name: high})

        for i in range(min(size, len(boundary_params))):
            population.append(boundary_params[i])

        # Generate the rest randomly
        while len(population) < size:
            params = {}
            for name, (low, high) in self.param_space.items():
                if isinstance(low, int) and isinstance(high, int):
                    params[name] = random.randint(low, high)
                else:
                    # Use normal distribution for sampling, favoring middle values
                    mean = (low + high) / 2
                    std_dev = (high - low) / 6  # 99.7% within range
                    value = np.random.normal(mean, std_dev)
                    params[name] = np.clip(value, low, high)
            population.append(self._apply_constraints(params))

        return population

    def _evaluate_population(
        self, population: list[dict], evaluate_func: Callable[[dict], float]
    ) -> list[float]:
        """Evaluates the fitness of the entire population."""
        results = []
        if self.n_jobs > 1:
            from concurrent.futures import ThreadPoolExecutor, as_completed

            individual_to_future = {}
            with ThreadPoolExecutor(max_workers=self.n_jobs) as executor:
                for individual in population:
                    future = executor.submit(evaluate_func, individual)
                    individual_to_future[future] = individual

                individual_to_fitness = {}
                for future in as_completed(individual_to_future):
                    individual = individual_to_future[future]
                    try:
                        fitness = future.result()
                        individual_to_fitness[str(individual)] = fitness
                    except Exception as e:
                        logger.error(
                            f"Error evaluating individual {individual}: {e}", exc_info=True
                        )
                        individual_to_fitness[str(individual)] = -float("inf")

                for ind in population:
                    results.append(individual_to_fitness.get(str(ind), -float("inf")))
        else:
            for individual in population:
                try:
                    results.append(evaluate_func(individual))
                except Exception as e:
                    logger.error(f"Error evaluating individual {individual}: {e}", exc_info=True)
                    results.append(-float("inf"))
        return results

    def _evaluate_individual(self, params: dict) -> float:
        """Evaluates the fitness of a single individual."""
        try:
            env = self.env_creator()
            strategy = self.strategy_creator(**params)
            model = strategy  # Assuming strategy can be used as a model
            mean_reward, _ = evaluate_policy(model, env, n_eval_episodes=5)
            return mean_reward
        except Exception as e:
            logger.error(f"Error evaluating individual with params {params}: {e}", exc_info=True)
            return -np.inf

    def _select_parents(
        self,
        population: list[dict],
        scores: list[float],
        num_parents: int,
        method: str = "tournament",
        tournament_size: int = 3,
    ) -> list[dict]:
        """Selects parents based on fitness."""
        parents = []
        if method == "tournament":
            for _ in range(num_parents):
                competitors_indices = random.sample(range(len(population)), tournament_size)
                competitor_scores = [scores[i] for i in competitors_indices]
                winner_index_in_competitors = np.argmax(competitor_scores)
                winner_index = competitors_indices[winner_index_in_competitors]
                parents.append(population[winner_index])
        elif method == "rank":
            sorted_indices = np.argsort(scores)[::-1]
            rank_probs = [1 / (i + 1) for i in range(len(population))]
            rank_probs_sum = sum(rank_probs)
            selection_probs = [p / rank_probs_sum for p in rank_probs]
            selected_indices = np.random.choice(sorted_indices, size=num_parents, p=selection_probs)
            parents = [population[i] for i in selected_indices]
        else:
            raise ValueError(f"Unsupported selection method: {method}")
        return parents

    def _crossover_and_mutate(
        self, parents: list[dict], population_size: int, mutation_rate: float
    ) -> list[dict]:
        """Performs crossover and mutation."""
        offspring = []
        while len(offspring) < population_size:
            parent1, parent2 = random.sample(parents, 2)
            child = self._uniform_crossover(parent1, parent2)
            mutated_child = self._mutate_individual(child, mutation_rate)
            offspring.append(self._apply_constraints(mutated_child))
        return offspring

    def _uniform_crossover(self, parent1: dict, parent2: dict) -> dict:
        """Performs uniform crossover."""
        child = {}
        for name in parent1:
            if random.random() < 0.5:
                child[name] = parent1[name]
            else:
                child[name] = parent2[name]
        return child

    def _mutate_individual(self, individual: dict, mutation_rate: float) -> dict:
        """Mutates an individual."""
        mutated = deepcopy(individual)
        for name in mutated:
            if random.random() < mutation_rate:
                low, high = self.param_space[name]
                if isinstance(low, int) and isinstance(high, int):
                    mutated[name] = random.randint(low, high)
                else:
                    # Add a small random value
                    mutation_value = np.random.normal(0, (high - low) * 0.1)
                    mutated[name] += mutation_value
        return mutated

    def _adjust_mutation_rate(
        self, initial_rate: float, generation: int, max_generations: int
    ) -> float:
        """Dynamically adjusts the mutation rate."""
        # Linear decay
        return initial_rate * (1 - generation / max_generations)

    def _apply_constraints(self, individual: dict) -> dict:
        """Applies parameter constraints."""
        constrained = deepcopy(individual)
        for name, value in constrained.items():
            low, high = self.param_space[name]
            constrained[name] = np.clip(value, low, high)
            if isinstance(low, int) and isinstance(high, int):
                constrained[name] = round(constrained[name])
        return constrained

    def _check_early_stopping(self) -> bool:
        """Checks if early stopping criteria are met."""
        return self.no_improvement_count >= self.max_no_improvement

    def _save_best_params(self, file_path: str):
        """Saves the best parameters and version info to a file."""
        if self.best_params is None:
            logger.warning("No best parameters to save.")
            return

        commit_hash = get_git_commit_hash()
        data_to_save = {
            "best_params": self.best_params,
            "metadata": {
                "best_score": self.best_score,
                "timestamp": datetime.now().isoformat(),
                "version": commit_hash,
            },
        }

        try:
            with open(file_path, "w") as f:
                json.dump(data_to_save, f, indent=4)
            logger.info(f"Best parameters saved to {file_path}")
        except Exception as e:
            logger.error(f"Error saving best parameters to {file_path}: {e}", exc_info=True)
