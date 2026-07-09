import json
import random
from collections.abc import Callable, Sequence
from copy import deepcopy
from datetime import datetime
from typing import Protocol, cast

import numpy as np
import numpy.typing as npt

from zcore.utils import get_git_commit_hash
from zinfra.logging import get_logger

logger = get_logger(__name__)
EVOLUTIONARY_OPTIMIZER_BEST_EFFORT_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


# scikit-learn 1.0+ no longer exports sharpe_ratio directly.
# Using a custom implementation.
def sharpe_ratio(
    returns: Sequence[float] | npt.NDArray[np.float64],
    risk_free_rate: float = 0.0,
    periods: int = 252,
) -> float:
    """Calculates the Sharpe ratio.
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


class _PolicyEnv(Protocol):
    def reset(self) -> object: ...

    def step(self, action: object) -> object: ...


# Fallback for stable_baselines3 evaluate_policy
_sb3_evaluate_policy: Callable[..., object] | None = None
try:
    from stable_baselines3.common.evaluation import (
        evaluate_policy as _sb3_evaluate_policy,
    )
except ImportError:
    logger.warning(
        "stable_baselines3 not found. Using a lightweight fallback for policy evaluation.",
    )


def evaluate_policy(
    model: object,
    env: object,
    n_eval_episodes: int = 10,
) -> tuple[float, float]:
    """Generic evaluation function.
    - Uses stable_baselines3's evaluate_policy if available.
    - Otherwise, uses a lightweight fallback.
    Returns (mean_reward, std_reward).
    """
    if _sb3_evaluate_policy is not None:
        result = _sb3_evaluate_policy(
            model, env, n_eval_episodes=n_eval_episodes
        )
        if not isinstance(result, tuple) or len(result) < 2:
            raise ValueError("Unexpected output from stable_baselines3 evaluate_policy")
        mean_reward, std_reward = result[0], result[1]
        return float(mean_reward), float(std_reward)
    # Lightweight fallback implementation
    policy_env = cast(_PolicyEnv, env)
    totals = []
    for _ in range(n_eval_episodes):
        obs = policy_env.reset()
        total = 0.0
        done = False
        steps = 0
        while not done:
            action = 0  # Default action
            if hasattr(model, "predict"):
                try:
                    action, _ = model.predict(obs, deterministic=True)
                except EVOLUTIONARY_OPTIMIZER_BEST_EFFORT_EXCEPTIONS:
                    if hasattr(model, "make_decision"):
                        action = model.make_decision(obs)
            step_out = policy_env.step(action)
            if isinstance(step_out, list | tuple) and len(step_out) == 4:
                obs, reward, done, _ = step_out
            elif isinstance(step_out, list | tuple) and len(step_out) == 5:
                obs, reward, terminated, truncated, _ = step_out
                done = terminated or truncated
            else:
                raise ValueError("Unexpected output from env.step()")
            total += float(reward)
            steps += 1
        totals.append(total)
    mean_reward = float(np.mean(totals))
    std_reward = float(np.std(totals))
    logger.info("Fallback evaluation: mean_reward=%.2f +/- %.2f", mean_reward, std_reward)
    return mean_reward, std_reward


# NOTE: RewardMechanism class has been removed as part of Phase 3.1 cleanup
# Use EnhancedRewardMechanism from zcore.evaluation.enhanced_reward_mechanism instead


class ParameterOptimizer:
    """Parameter optimizer using an improved genetic algorithm."""

    def __init__(
        self,
        env_creator: Callable,
        strategy_creator: Callable,
        param_space: dict,
        n_jobs: int = 1,
        *,
        seed: int | None = None,
    ):
        self.env_creator = env_creator
        self.strategy_creator = strategy_creator
        self.param_space = param_space
        self.n_jobs = n_jobs
        self.seed = seed
        self._rng = random.Random(seed) if seed is not None else random.SystemRandom()
        self._np_rng = np.random.default_rng(seed) if seed is not None else np.random.default_rng()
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
        """Optimizes parameters using an improved genetic algorithm."""
        evaluate_func = evaluate_individual_func or self._evaluate_individual
        population = self._initialize_population(population_size)
        elitism_count = int(population_size * elitism_rate)

        for generation in range(generations):
            current_mutation_rate = self._adjust_mutation_rate(
                initial_mutation_rate,
                generation,
                generations,
            )
            scores = self._evaluate_population(population, evaluate_func)
            sorted_population = [
                x
                for _, x in sorted(
                    zip(scores, population, strict=False),
                    key=lambda pair: pair[0],
                    reverse=True,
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
                parents,
                population_size - elitism_count,
                current_mutation_rate,
            )
            population = elites + offspring

            if current_best_score > self.best_score + 1e-6:
                self.best_score = current_best_score
                self.best_params = current_best_params
                self.no_improvement_count = 0
                logger.info(
                    "Generation %s: New best score %.4f with params %s",
                    generation,
                    self.best_score,
                    self.best_params,
                )
            else:
                self.no_improvement_count += 1
                logger.info(
                    "Generation %s: No improvement. Count: %s",
                    generation,
                    self.no_improvement_count,
                )

            if self._check_early_stopping():
                logger.info(
                    "Early stopping after %s generations due to no improvement.",
                    generation,
                )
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
                    params[name] = self._rng.randint(low, high)
                else:
                    # Use normal distribution for sampling, favoring middle values
                    mean = (low + high) / 2
                    std_dev = (high - low) / 6  # 99.7% within range
                    value = self._np_rng.normal(mean, std_dev)
                    params[name] = np.clip(value, low, high)
            population.append(self._apply_constraints(params))

        return population

    def _evaluate_population(
        self,
        population: list[dict],
        evaluate_func: Callable[[dict], float],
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
                    except EVOLUTIONARY_OPTIMIZER_BEST_EFFORT_EXCEPTIONS as e:
                        logger.error(
                            "Error evaluating individual %s: %s",
                            individual,
                            e,
                            exc_info=True,
                        )
                        individual_to_fitness[str(individual)] = -float("inf")

                for ind in population:
                    results.append(individual_to_fitness.get(str(ind), -float("inf")))
        else:
            for individual in population:
                try:
                    results.append(evaluate_func(individual))
                except EVOLUTIONARY_OPTIMIZER_BEST_EFFORT_EXCEPTIONS as e:
                    logger.error("Error evaluating individual %s: %s", individual, e, exc_info=True)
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
        except EVOLUTIONARY_OPTIMIZER_BEST_EFFORT_EXCEPTIONS as e:
            logger.error(
                "Error evaluating individual with params %s: %s",
                params,
                e,
                exc_info=True,
            )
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
                competitors_indices = self._rng.sample(range(len(population)), tournament_size)
                competitor_scores = [scores[i] for i in competitors_indices]
                winner_index_in_competitors = np.argmax(competitor_scores)
                winner_index = competitors_indices[winner_index_in_competitors]
                parents.append(population[winner_index])
        elif method == "rank":
            sorted_indices = np.argsort(scores)[::-1]
            rank_probs = [1 / (i + 1) for i in range(len(population))]
            rank_probs_sum = sum(rank_probs)
            selection_probs = [p / rank_probs_sum for p in rank_probs]
            selected_indices = self._np_rng.choice(sorted_indices, size=num_parents, p=selection_probs)
            parents = [population[int(i)] for i in selected_indices]
        else:
            raise ValueError(f"Unsupported selection method: {method}")

        return parents

    def _crossover_and_mutate(
        self,
        parents: list[dict],
        population_size: int,
        mutation_rate: float,
    ) -> list[dict]:
        """Performs crossover and mutation."""
        offspring: list[dict] = []
        while len(offspring) < population_size:
            parent1, parent2 = self._rng.sample(parents, 2)
            child = self._uniform_crossover(parent1, parent2)
            mutated_child = self._mutate_individual(child, mutation_rate)
            offspring.append(self._apply_constraints(mutated_child))
        return offspring

    def _uniform_crossover(self, parent1: dict, parent2: dict) -> dict:
        """Performs uniform crossover."""
        child = {}
        for name in parent1:
            if self._rng.random() < 0.5:
                child[name] = parent1[name]
            else:
                child[name] = parent2[name]
        return child

    def _mutate_individual(self, individual: dict, mutation_rate: float) -> dict:
        """Mutates an individual."""
        mutated = deepcopy(individual)
        for name in mutated:
            if self._rng.random() < mutation_rate:
                low, high = self.param_space[name]
                if isinstance(low, int) and isinstance(high, int):
                    mutated[name] = self._rng.randint(low, high)
                else:
                    # Add a small random value
                    mutation_value = self._np_rng.normal(0, (high - low) * 0.1)
                    mutated[name] += mutation_value
        return mutated

    def _adjust_mutation_rate(
        self,
        initial_rate: float,
        generation: int,
        max_generations: int,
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
                "seed": self.seed,
                "seed_source": "provided" if self.seed is not None else "system_random",
            },
        }

        try:
            with open(file_path, "w") as f:
                json.dump(data_to_save, f, indent=4)
            logger.info("Best parameters saved to %s", file_path)
        except EVOLUTIONARY_OPTIMIZER_BEST_EFFORT_EXCEPTIONS as e:
            logger.error("Error saving best parameters to %s: %s", file_path, e, exc_info=True)
