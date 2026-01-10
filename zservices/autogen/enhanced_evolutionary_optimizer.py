"""增强的进化优化器模块

集成约束处理和自适应变异的完整进化算法实现。
"""

import logging
from collections.abc import Callable
from typing import Any

import numpy as np

from zcore.algorithms.adaptive_mutation_strategy import AdaptiveMutationStrategy
from zcore.algorithms.constraint_handler import ConstraintHandler

logger = logging.getLogger(__name__)


class EnhancedEvolutionaryOptimizer:
    """增强的进化优化器.

    集成了以下增强功能:
    1. 自适应变异 - 根据种群状态动态调整变异参数
    2. 约束处理 - 确保策略满足业务约束
    3. 多样性维护 - 监控并维护种群多样性
    4. 早停机制 - 避免过度进化
    """

    def __init__(
        self,
        env_creator: Callable,
        strategy_creator: Callable,
        param_space: dict[str, Any],
        n_jobs: int = 1,
        use_adaptive_mutation: bool = True,
        use_constraint_handler: bool = True,
        constraints: dict[str, Any] | None = None,
        adaptive_mutation_config: dict[str, Any] | None = None,
        evaluate_individual: Callable[[dict[str, Any], Any], tuple[float, dict[str, Any]]] | None = None,
        allow_synthetic_evaluation: bool = False,
    ):
        """初始化增强的进化优化器.

        Args:
            env_creator: 环境创建函数
            strategy_creator: 策略创建函数
            param_space: 参数搜索空间
            n_jobs: 并行任务数
            use_adaptive_mutation: 是否使用自适应变异
            use_constraint_handler: 是否使用约束处理
            constraints: 约束配置
            adaptive_mutation_config: 自适应变异配置

        """
        self.env_creator = env_creator
        self.strategy_creator = strategy_creator
        self.param_space = param_space
        self.n_jobs = n_jobs
        self._evaluate_individual = evaluate_individual
        self.allow_synthetic_evaluation = allow_synthetic_evaluation

        # 自适应变异策略
        self.use_adaptive_mutation = use_adaptive_mutation
        if use_adaptive_mutation:
            self.adaptive_mutation: AdaptiveMutationStrategy | None = AdaptiveMutationStrategy(
                **(adaptive_mutation_config or {})
            )
        else:
            self.adaptive_mutation = None

        # 约束处理器
        self.use_constraint_handler = use_constraint_handler
        if use_constraint_handler:
            self.constraint_handler: ConstraintHandler | None = ConstraintHandler(
                constraints=constraints,
                use_repair=True,
                violation_penalty=0.5,
            )
        else:
            self.constraint_handler = None

        # 进化状态
        self.generation_history: list[dict[str, Any]] = []

    def optimize(
        self,
        data: Any,
        max_generations: int = 50,
        population_size: int = 30,
        verbose: bool = True,
        convergence_threshold: float = 0.01,
        plateau_generations: int = 5,
    ) -> dict[str, Any]:
        """执行进化优化.

        Args:
            data: 优化数据
            max_generations: 最大代数
            population_size: 种群大小
            verbose: 是否显示进度
            convergence_threshold: 收敛阈值
            plateau_generations: 平台期代数

        Returns:
            最优参数字典

        """
        if verbose:
            logger.info(f"开始进化优化: {max_generations} 代, 种群大小 {population_size}")

        # 1. 初始化种群
        population = self._initialize_population(population_size)
        best_fitness_history = []
        best_individual: dict[str, Any] | None = None
        best_fitness: float = float("-inf")

        # 2. 进化循环
        for generation in range(max_generations):
            if verbose and generation % 10 == 0:
                logger.info(f"  第 {generation}/{max_generations} 代")

            # 2.1 评估种群
            fitness_scores, metrics_list = self._evaluate_population(population, data)

            # 2.2 应用约束处理
            if self.use_constraint_handler:
                fitness_scores = self._apply_constraints(population, fitness_scores, metrics_list)

            # 2.3 更新最佳个体
            current_best_idx = int(np.argmax(fitness_scores))
            current_best_fitness = fitness_scores[current_best_idx]

            if current_best_fitness > best_fitness:
                best_fitness = current_best_fitness
                best_individual = population[current_best_idx].copy()

            best_fitness_history.append(best_fitness)

            # 2.4 计算种群多样性
            population_diversity = self._calculate_diversity(fitness_scores)

            # 2.5 计算适应度改进
            if len(best_fitness_history) >= 2:
                fitness_improvement = best_fitness_history[-1] - best_fitness_history[-2]
            else:
                fitness_improvement = 0.0

            # 2.6 记录代历史
            self.generation_history.append(
                {
                    "generation": generation,
                    "best_fitness": best_fitness,
                    "mean_fitness": float(np.mean(fitness_scores)),
                    "diversity": population_diversity,
                    "improvement": fitness_improvement,
                }
            )

            # 2.7 检查收敛
            if self._check_convergence(
                best_fitness_history,
                convergence_threshold,
                plateau_generations,
            ):
                if verbose:
                    logger.info(f"  第 {generation} 代达到收敛，提前终止")
                break

            # 2.8 选择
            parents = self._selection(population, fitness_scores, population_size // 2)

            # 2.9 交叉
            offspring = self._crossover(parents, population_size)

            # 2.10 变异
            offspring = self._mutate(
                offspring,
                generation=generation,
                population_diversity=population_diversity,
                fitness_improvement=fitness_improvement,
            )

            # 2.11 更新种群
            population = offspring

        if verbose:
            logger.info(f"进化完成: 最佳适应度 = {best_fitness:.4f}")

        return best_individual if best_individual is not None else population[0]

    def _initialize_population(self, population_size: int) -> list[dict[str, Any]]:
        """初始化种群."""
        population = []
        for _ in range(population_size):
            individual = {}
            for param_name, param_config in self.param_space.items():
                if param_config["type"] == "float":
                    individual[param_name] = np.random.uniform(
                        param_config["low"], param_config["high"]
                    )
                elif param_config["type"] == "int":
                    individual[param_name] = np.random.randint(
                        param_config["low"], param_config["high"] + 1
                    )
            population.append(individual)
        return population

    def _evaluate_population(
        self, population: list[dict[str, Any]], data: Any
    ) -> tuple[np.ndarray, list[dict[str, Any]]]:
        """评估种群适应度.

        Returns:
            (fitness_scores, metrics_list)

        """
        fitness_scores = []
        metrics_list = []

        for individual in population:
            if self._evaluate_individual is not None:
                fitness, metrics = self._evaluate_individual(individual, data)
            elif self.allow_synthetic_evaluation:
                # 仅用于测试/实验：明确标记为 synthetic，禁止作为生产/晋升证据来源。
                fitness = float(np.random.rand())
                metrics = {
                    "evaluation_mode": "synthetic",
                    "total_return": float(np.random.uniform(-0.1, 0.3)),
                    "sharpe_ratio": float(np.random.uniform(0, 2.0)),
                    "max_drawdown": float(np.random.uniform(0, 0.3)),
                    "volatility": float(np.random.uniform(0.1, 0.3)),
                    "annualized_return": float(np.random.uniform(-0.1, 0.3)),
                    "turnover_rate": float(np.random.uniform(1.0, 6.0)),
                    "avg_holding_period": float(np.random.uniform(1, 10)),
                }
            else:
                raise RuntimeError(
                    "EnhancedEvolutionaryOptimizer 缺少真实评估器(evaluate_individual)；"
                    "为避免“随机适应度模拟”误导业务/晋升证据，默认已禁止 synthetic 评估。"
                )

            fitness_scores.append(fitness)
            metrics_list.append(metrics)

        return np.array(fitness_scores), metrics_list

    def _apply_constraints(
        self,
        population: list[dict[str, Any]],
        fitness_scores: np.ndarray,
        metrics_list: list[dict[str, Any]],
    ) -> np.ndarray:
        """应用约束处理."""
        if not self.constraint_handler:
            return fitness_scores

        constrained_fitness = []

        for i, (individual, fitness, metrics) in enumerate(
            zip(population, fitness_scores, metrics_list, strict=False)
        ):
            # 验证约束
            is_valid, violations, details = self.constraint_handler.is_valid(
                strategy_metrics=metrics,
                strategy_params=individual,
            )

            if not is_valid:
                # 尝试修复
                repaired_params, success = self.constraint_handler.repair_strategy(
                    individual, violations, details
                )

                if success:
                    # 修复成功，更新个体
                    population[i] = repaired_params

                # 计算惩罚适应度
                penalized_fitness = self.constraint_handler.calculate_penalty_fitness(
                    fitness, violations, details
                )
                constrained_fitness.append(penalized_fitness)
            else:
                constrained_fitness.append(fitness)

        return np.array(constrained_fitness)

    def _calculate_diversity(self, fitness_scores: np.ndarray) -> float:
        """计算种群多样性."""
        if len(fitness_scores) < 2:
            return 0.0

        # 使用适应度标准差作为多样性度量
        diversity = float(np.std(fitness_scores))

        # 归一化到0-1范围
        return min(diversity / 0.5, 1.0)

    def _check_convergence(
        self,
        fitness_history: list[float],
        threshold: float,
        plateau_generations: int,
    ) -> bool:
        """检查是否收敛."""
        if len(fitness_history) < plateau_generations:
            return False

        recent_fitness = fitness_history[-plateau_generations:]
        fitness_variance = np.var(recent_fitness)
        fitness_improvement = abs(recent_fitness[-1] - recent_fitness[0])

        return bool(fitness_variance < threshold and fitness_improvement < threshold)

    def _selection(
        self,
        population: list[dict[str, Any]],
        fitness_scores: np.ndarray,
        n_parents: int,
    ) -> list[dict[str, Any]]:
        """选择父代 (锦标赛选择)."""
        parents = []
        for _ in range(n_parents):
            # 随机选择3个个体进行锦标赛
            tournament_idx = np.random.choice(
                len(population), size=min(3, len(population)), replace=False
            )
            tournament_fitness = fitness_scores[tournament_idx]
            winner_idx = tournament_idx[int(np.argmax(tournament_fitness))]
            parents.append(population[winner_idx].copy())
        return parents

    def _crossover(
        self, parents: list[dict[str, Any]], offspring_size: int
    ) -> list[dict[str, Any]]:
        """交叉操作."""
        offspring: list[dict[str, Any]] = []
        while len(offspring) < offspring_size:
            # 随机选择两个父代
            parent1 = parents[np.random.randint(0, len(parents))]
            parent2 = parents[np.random.randint(0, len(parents))]

            # 单点交叉
            child = {}
            for param_name in parent1.keys():
                if np.random.rand() < 0.5:
                    child[param_name] = parent1[param_name]
                else:
                    child[param_name] = parent2[param_name]

            offspring.append(child)

        return offspring

    def _mutate(
        self,
        offspring: list[dict[str, Any]],
        generation: int,
        population_diversity: float,
        fitness_improvement: float,
    ) -> list[dict[str, Any]]:
        """变异操作."""
        # 计算自适应变异参数
        if self.use_adaptive_mutation and self.adaptive_mutation:
            mutation_rate, mutation_strength = self.adaptive_mutation.calculate_mutation_parameters(
                generation=generation,
                population_diversity=population_diversity,
                fitness_improvement=fitness_improvement,
            )
        else:
            mutation_rate = 0.1
            mutation_strength = 0.2

        mutated_offspring = []
        for individual in offspring:
            mutated_individual = individual.copy()

            for param_name, param_value in individual.items():
                if np.random.rand() < mutation_rate:
                    param_config = self.param_space[param_name]

                    if param_config["type"] == "float":
                        # 高斯变异
                        mutation = (
                            np.random.randn()
                            * mutation_strength
                            * (param_config["high"] - param_config["low"])
                        )
                        new_value = param_value + mutation
                        new_value = np.clip(new_value, param_config["low"], param_config["high"])
                        mutated_individual[param_name] = new_value

                    elif param_config["type"] == "int":
                        # 整数变异
                        mutation = int(
                            np.random.randn()
                            * mutation_strength
                            * (param_config["high"] - param_config["low"])
                        )
                        new_value = param_value + mutation
                        new_value = np.clip(new_value, param_config["low"], param_config["high"])
                        mutated_individual[param_name] = int(new_value)

            mutated_offspring.append(mutated_individual)

        return mutated_offspring

    def get_evolution_history(self) -> list[dict[str, Any]]:
        """获取进化历史.

        Returns:
            历史记录列表

        """
        return self.generation_history.copy()

    def get_constraint_summary(self) -> dict[str, Any] | None:
        """获取约束违规摘要.

        Returns:
            约束违规统计摘要

        """
        if self.constraint_handler:
            return self.constraint_handler.get_violation_summary()
        return None

    def get_mutation_statistics(self) -> dict[str, Any] | None:
        """获取变异统计信息.

        Returns:
            变异策略统计信息

        """
        if self.adaptive_mutation:
            return self.adaptive_mutation.get_mutation_statistics()
        return None
