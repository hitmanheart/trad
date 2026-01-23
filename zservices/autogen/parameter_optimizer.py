"""
参数优化器：基于666目录设计，集成现有进化框架
核心功能：1. 基于遗传算法的参数优化 2. 与现有AIEvolutionaryFramework深度集成
3. 灵活的奖励函数注册机制 4. 集成现有配置管理体系
5. 支持多种优化策略和早停机制
Author: AI Assistant
Date: 2025-01-15
"""

import copy
import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import numpy as np

from config.unified_config_v2 import config_manager as unified_config_manager
from zinfra.logging import get_logger
from zservices.ai.ai_evolutionary_framework import AIEvolutionaryFramework, RLEvaluationConfig


@dataclass
class OptimizationConfig:
    """优化配置"""

    population_size: int = 50
    generations: int = 100
    mutation_rate: float = 0.1
    crossover_rate: float = 0.8
    elite_ratio: float = 0.1
    early_stopping_patience: int = 20
    convergence_threshold: float = 1e-6
    tournament_size: int = 3
    adaptive_mutation: bool = True
    diversity_threshold: float = 0.01
    # 可复现性：允许外部指定随机种子；若为 None，将在每次 run_optimization 生成并落盘到 statistics。
    seed: int | None = None

    # 评估配置
    evaluation_config: dict[str, Any] = field(
        default_factory=lambda: {"n_eval_episodes": 10, "eval_freq": 1000, "deterministic": True}
    )


class OptimizationRewardMechanism:
    """参数优化奖励机制（训练/优化链路专用）

    注意：这是“遗传算法/超参搜索”的复合奖励聚合器，不是 RL step reward 的 RewardMechanism。
    为避免同名不同义导致脑裂，本模块使用更明确的命名。
    """

    def __init__(self, config: dict[str, Any] | None = None):
        """初始化奖励机制
        Args:
            config: 奖励机制配置
        """
        self.config = config or {}
        self.reward_functions: dict[str, Callable] = {}
        self.weights: dict[str, float] = {}
        self.logger = get_logger(__name__)

        # 注册默认奖励函数
        self._register_default_reward_functions()

    def _register_default_reward_functions(self):
        """注册默认奖励函数"""
        # 基础适应度奖励
        self.register_reward_function(
            "fitness_reward",
            lambda individual, context: context.get("fitness_score", 0.0),
            weight=1.0,
        )

        # 多样性奖励
        self.register_reward_function(
            "diversity_reward", self._calculate_diversity_reward, weight=0.1
        )

        # 稳定性奖励
        self.register_reward_function(
            "stability_reward", self._calculate_stability_reward, weight=0.2
        )

    def register_reward_function(self, name: str, func: Callable, weight: float = 1.0):
        """注册奖励函数

        Args:
            name: 奖励函数名称
            func: 奖励函数，接收(individual, context)参数
            weight: 权重
        """
        self.reward_functions[name] = func
        self.weights[name] = weight
        self.logger.debug(f"注册奖励函数: {name}, 权重: {weight}")

    def calculate_composite_reward(
        self, individual: dict[str, Any], context: dict[str, Any]
    ) -> float:
        """计算复合奖励

        Args:
            individual: 个体配置
            context: 评估上下文
        Returns:
            复合奖励分数
        """
        try:
            total_reward = 0.0
            total_weight = 0.0

            for name, func in self.reward_functions.items():
                weight = self.weights.get(name, 1.0)
                try:
                    reward = func(individual, context)
                    total_reward += reward * weight
                    total_weight += weight
                except Exception as e:
                    self.logger.warning(f"奖励函数 {name} 计算失败: {e}")
                    continue

            # 归一化奖励
            if total_weight > 0:
                return total_reward / total_weight
            else:
                return 0.0

        except Exception as e:
            self.logger.error(f"复合奖励计算失败: {e}")
            return 0.0

    def adjust_weights_dynamically(self, market_condition: str):
        """动态调整权重
        Args:
            market_condition: 市场条件 ("bull", "bear", "sideways", "high_vol", "low_vol")
        """
        try:
            # 根据市场条件调整权重
            if market_condition == "high_vol":
                # 高波动市场，增加稳定性权重
                self.weights["stability_reward"] = 0.4
                self.weights["diversity_reward"] = 0.05
            elif market_condition == "low_vol":
                # 低波动市场，增加多样性权重
                self.weights["diversity_reward"] = 0.3
                self.weights["stability_reward"] = 0.1
            elif market_condition in ["bull", "bear"]:
                # 趋势市场，平衡权重
                self.weights["stability_reward"] = 0.2
                self.weights["diversity_reward"] = 0.1

            self.logger.info(f"根据市场条件 {market_condition} 调整权重: {self.weights}")

        except Exception as e:
            self.logger.error(f"动态权重调整失败: {e}")

    def _calculate_diversity_reward(
        self, individual: dict[str, Any], context: dict[str, Any]
    ) -> float:
        """计算多样性奖励"""
        try:
            population = context.get("population", [])
            if len(population) <= 1:
                return 0.0

            # 计算个体与种群的差异性
            diversity_score = 0.0
            for other in population:
                if other != individual:
                    diversity_score += self._calculate_individual_distance(individual, other)

            return diversity_score / (len(population) - 1) if len(population) > 1 else 0.0

        except Exception as e:
            self.logger.warning(f"多样性奖励计算失败: {e}")
            return 0.0

    def _calculate_stability_reward(
        self, individual: dict[str, Any], context: dict[str, Any]
    ) -> float:
        """计算稳定性奖励"""
        try:
            # 基于历史表现的稳定性评价
            history = context.get("performance_history", [])
            if len(history) < 2:
                return 0.0

            # 计算表现的标准差（越小越稳定）
            scores = [h.get("fitness", 0.0) for h in history]
            if len(scores) < 2:
                return 0.0

            std_dev = float(np.std(scores))
            # 将标准差转换为奖励（标准差越小，奖励越高）
            stability_reward = max(0.0, 1.0 - std_dev)
            return float(stability_reward)

        except Exception as e:
            self.logger.warning(f"稳定性奖励计算失败: {e}")
            return 0.0

    def _calculate_individual_distance(self, ind1: dict[str, Any], ind2: dict[str, Any]) -> float:
        """计算两个个体之间的距离"""
        try:
            distance = 0.0
            common_keys = set(ind1.keys()) & set(ind2.keys())

            for key in common_keys:
                val1, val2 = ind1[key], ind2[key]
                if isinstance(val1, (int, float)) and isinstance(val2, (int, float)):
                    distance += abs(val1 - val2)
                elif val1 != val2:
                    distance += 1.0

            return distance / len(common_keys) if common_keys else 0.0

        except Exception as e:
            self.logger.warning(f"个体距离计算失败: {e}")
            return 0.0


class ParameterOptimizer:
    """参数优化器
    基于遗传算法的参数优化器，与现有AIEvolutionaryFramework深度集成
    提供灵活的优化策略和完善的监控机制
    """

    def __init__(
        self,
        ai_framework: AIEvolutionaryFramework | None = None,
        config: OptimizationConfig | None = None,
    ):
        """初始化参数优化器

        Args:
            ai_framework: AI进化框架实例
            config: 优化配置
        """
        self.ai_framework = ai_framework
        self.config = config or OptimizationConfig()
        self.reward_mechanism = OptimizationRewardMechanism()
        self.logger = get_logger(__name__)

        # 集成配置管理体系
        self.config_manager = unified_config_manager

        # 可复现随机源（仅用于训练/优化链路；生产链路不得依赖随机性）
        self._rng = random.Random()
        self._np_rng = np.random.default_rng()
        self._seed: int | None = None

        # 优化状态
        self._current_generation = 0
        self._best_individual: dict[str, Any] | None = None
        self._best_fitness = float("-inf")
        self._fitness_history: list[dict[str, Any]] = []
        self._diversity_history: list[float] = []
        self._convergence_counter = 0
        # 记录离散参数取值集合，用于变异时保持在合法集合内
        self._param_choices: dict[str, list[Any]] = {}

        # 统计信息
        self._stats: dict[str, Any] = {
            "total_evaluations": 0,
            "successful_evaluations": 0,
            "failed_evaluations": 0,
            "start_time": None,
            "end_time": None,
        }

        self.logger.info("参数优化器初始化完成")

    def initialize_population(
        self, param_space: dict[str, Any], population_size: int
    ) -> list[dict[str, Any]]:
        """初始化种群
        Args:
            param_space: 参数空间定义
            population_size: 种群大小

        Returns:
            初始化的种群
        """
        try:
            population: list[dict[str, Any]] = []

            for i in range(population_size):
                individual: dict[str, Any] = {}

                for param_name, param_config in param_space.items():
                    if isinstance(param_config, (list, tuple)):
                        if len(param_config) == 2 and all(
                            isinstance(x, (int, float)) for x in param_config
                        ):
                            # 数值范围(min, max)
                            min_val, max_val = param_config
                            # 处理无效范围的情况
                            if min_val > max_val:
                                self.logger.warning(
                                    f"参数 {param_name} 的范围无效({min_val}, {max_val})，"
                                    f"跳过此参数"
                                )
                                continue

                            if isinstance(min_val, int) and isinstance(max_val, int):
                                individual[param_name] = self._rng.randint(min_val, max_val)
                            else:
                                individual[param_name] = self._rng.uniform(min_val, max_val)
                        else:
                            # 离散选择列表
                            individual[param_name] = self._rng.choice(param_config)
                    elif isinstance(param_config, dict):
                        # 嵌套参数配置
                        individual[param_name] = self._initialize_nested_params(param_config)
                    else:
                        # 固定值
                        individual[param_name] = param_config

                # 添加个体ID
                individual["id"] = f"gen0_ind{i}"
                population.append(individual)

            self.logger.info(f"初始化种群完成，大小: {len(population)}")
            return population

        except Exception as e:
            self.logger.error(f"种群初始化失败: {e}")
            return []

    def _extract_discrete_choices(self, param_space: dict[str, Any]) -> dict[str, list[Any]]:
        """提取离散参数候选值（用于变异时约束取值）。"""
        choices: dict[str, list[Any]] = {}
        for param_name, param_config in param_space.items():
            if isinstance(param_config, (list, tuple)):
                # 数值范围(len=2且全为数字)不计入离散集合
                if len(param_config) == 2 and all(
                    isinstance(x, (int, float)) for x in param_config
                ):
                    continue
                choices[param_name] = list(param_config)
        return choices

    def _initialize_nested_params(self, param_config: dict[str, Any]) -> dict[str, Any]:
        """初始化嵌套参数"""
        nested_params: dict[str, Any] = {}
        for key, value in param_config.items():
            if isinstance(value, (list, tuple)) and len(value) == 2:
                min_val, max_val = value
                # 检查是否为数值范围
                if all(isinstance(x, (int, float)) for x in [min_val, max_val]):
                    # 处理无效范围的情况
                    if min_val > max_val:
                        self.logger.warning(
                            f"嵌套参数 {key} 的范围无效({min_val}, {max_val})，跳过此参数"
                        )
                        continue

                    if isinstance(min_val, int) and isinstance(max_val, int):
                        nested_params[key] = self._rng.randint(min_val, max_val)
                    else:
                        nested_params[key] = self._rng.uniform(min_val, max_val)
                else:
                    # 如果不是数值范围，当作选择列表处理
                    nested_params[key] = self._rng.choice(value)
            elif isinstance(value, list):
                nested_params[key] = self._rng.choice(value)
            elif isinstance(value, dict):
                # 递归处理更深层的嵌套
                nested_params[key] = self._initialize_nested_params(value)
            else:
                nested_params[key] = value
        return nested_params

    def evaluate_population(
        self, population: list[dict[str, Any]], context: dict[str, Any]
    ) -> list[float]:
        """评估种群

        Args:
            population: 种群
            context: 评估上下文
        Returns:
            适应度分数列表
        """
        if self.ai_framework is None:
            raise RuntimeError(
                "ParameterOptimizer.evaluate_population 需要 ai_framework 提供真实评估；"
                "为避免“随机适应度模拟”误导业务/晋升证据，已禁止无框架评估。"
            )
        try:
            fitness_scores: list[float] = []

            # 创建RL评估配置
            rl_config = RLEvaluationConfig(**self.config.evaluation_config)

            for i, individual in enumerate(population):
                try:
                    self._stats["total_evaluations"] = (
                        int(self._stats.get("total_evaluations", 0)) + 1
                    )

                    # 使用AI框架评估个体
                    if self.ai_framework:
                        base_fitness = float(
                            self.ai_framework._evaluate_individual_with_rl(individual, rl_config)
                        )

                    # 计算复合奖励
                    eval_context = {
                        **context,
                        "fitness_score": base_fitness,
                        "population": population,
                        "individual_index": i,
                    }

                    composite_reward = float(
                        self.reward_mechanism.calculate_composite_reward(individual, eval_context)
                    )

                    fitness_scores.append(composite_reward)
                    self._stats["successful_evaluations"] = (
                        int(self._stats.get("successful_evaluations", 0)) + 1
                    )

                    self.logger.debug(
                        f"个体 {individual.get('id', i)} 评估完成: "
                        f"基础适应度={base_fitness:.4f}, 复合奖励={composite_reward:.4f}"
                    )

                except Exception as e:
                    self.logger.warning(f"个体 {i} 评估失败: {e}")
                    fitness_scores.append(0.0)
                    self._stats["failed_evaluations"] = (
                        int(self._stats.get("failed_evaluations", 0)) + 1
                    )

            self.logger.info(
                f"种群评估完成，平均适应度: {np.mean(fitness_scores):.4f}, "
                f"最佳适应度: {max(fitness_scores):.4f}"
            )

            return fitness_scores

        except Exception as e:
            self.logger.error(f"种群评估失败: {e}")
            return [0.0] * len(population)

    def selection(
        self, population: list[dict[str, Any]], fitness_scores: list[float]
    ) -> list[dict[str, Any]]:
        """选择操作

        Args:
            population: 种群
            fitness_scores: 适应度分数
        Returns:
            选择后的种群
        """
        try:
            # 精英保留
            elite_size = max(1, int(len(population) * self.config.elite_ratio))

            # 按适应度排序
            sorted_indices = sorted(
                range(len(fitness_scores)), key=lambda i: fitness_scores[i], reverse=True
            )

            selected: list[dict[str, Any]] = []

            # 保留精英
            for i in range(elite_size):
                idx = sorted_indices[i]
                elite = copy.deepcopy(population[idx])
                elite["id"] = f"gen{self._current_generation}_elite{i}"
                selected.append(elite)

            # 锦标赛选择填充剩余位置
            remaining_size = len(population) - elite_size
            for i in range(remaining_size):
                winner = self._tournament_selection(population, fitness_scores)
                winner_copy = copy.deepcopy(winner)
                winner_copy["id"] = f"gen{self._current_generation}_sel{i}"
                selected.append(winner_copy)

            return selected

        except Exception as e:
            self.logger.error(f"选择操作失败: {e}")
            return population

    def _tournament_selection(
        self, population: list[dict[str, Any]], fitness_scores: list[float]
    ) -> dict[str, Any]:
        """锦标赛选择"""
        tournament_indices = self._rng.sample(
            range(len(population)), min(self.config.tournament_size, len(population))
        )

        best_idx = max(tournament_indices, key=lambda i: fitness_scores[i])
        return population[best_idx]

    def crossover(
        self, parent1: dict[str, Any], parent2: dict[str, Any]
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """交叉操作

        Args:
            parent1: 父代1
            parent2: 父代2

        Returns:
            两个子代
        """
        try:
            child1 = copy.deepcopy(parent1)
            child2 = copy.deepcopy(parent2)

            # 获取可交叉的键
            common_keys = set(parent1.keys()) & set(parent2.keys())
            crossover_keys = [k for k in common_keys if k != "id"]

            if not crossover_keys:
                return child1, child2

            # 随机选择交叉点
            crossover_point = self._rng.randint(1, len(crossover_keys))
            keys_to_swap = self._rng.sample(crossover_keys, crossover_point)

            # 执行交叉
            for key in keys_to_swap:
                child1[key], child2[key] = parent2[key], parent1[key]

            # 更新ID
            child1["id"] = f"gen{self._current_generation}_cross1_{self._rng.randint(1000, 9999)}"
            child2["id"] = f"gen{self._current_generation}_cross2_{self._rng.randint(1000, 9999)}"

            return child1, child2

        except Exception as e:
            self.logger.error(f"交叉操作失败: {e}")
            return parent1, parent2

    def mutation(self, individual: dict[str, Any], mutation_rate: float) -> dict[str, Any]:
        """变异操作

        Args:
            individual: 个体
            mutation_rate: 变异率
        Returns:
            变异后的个体
        """
        try:
            mutated = copy.deepcopy(individual)

            for key, value in mutated.items():
                if key == "id":
                    continue

                if self._rng.random() < mutation_rate:
                    mutated[key] = self._mutate_parameter(key, value)

            # 更新ID
            mutated["id"] = f"gen{self._current_generation}_mut_{self._rng.randint(1000, 9999)}"

            return mutated

        except Exception as e:
            self.logger.error(f"变异操作失败: {e}")
            return individual

    def _mutate_parameter(self, param_name: str, param_value: Any) -> Any:
        """变异单个参数"""
        try:
            # 如果有离散候选集合（如 batch_size），优先保持在合法集合
            base_name = param_name.split(".")[0].split("[")[0]
            if base_name in self._param_choices and self._param_choices[base_name]:
                return self._rng.choice(self._param_choices[base_name])

            if isinstance(param_value, (int, float)):
                # 数值参数：添加高斯噪声
                noise_scale = abs(param_value) * 0.1 if param_value != 0 else 0.1
                noise = float(self._np_rng.normal(0, noise_scale))

                if isinstance(param_value, int):
                    return max(0, int(param_value + noise))
                return max(0.0, float(param_value) + noise)

            if isinstance(param_value, list):
                # 列表参数：随机修改一个元素
                if param_value:
                    idx = self._rng.randint(0, len(param_value) - 1)
                    param_value[idx] = self._mutate_parameter(
                        f"{param_name}[{idx}]", param_value[idx]
                    )
                return param_value

            if isinstance(param_value, dict):
                # 字典参数：随机修改一个键
                if param_value:
                    key = self._rng.choice(list(param_value.keys()))
                    param_value[key] = self._mutate_parameter(
                        f"{param_name}.{key}", param_value[key]
                    )
                return param_value

            # 其他类型保持不变
            return param_value

        except Exception as e:
            self.logger.warning(f"参数 {param_name} 变异失败: {e}")
            return param_value

    def run_optimization(
        self, param_space: dict[str, Any], context: dict[str, Any]
    ) -> dict[str, Any]:
        """运行优化

        Args:
            param_space: 参数空间
            context: 优化上下文
        Returns:
            优化结果
        """
        try:
            self._stats["start_time"] = datetime.now()
            self.logger.info("开始参数优化")

            # 可复现性：seed 允许来自调用方 context 或 config；若都未提供则生成并落盘到 statistics。
            seed_source = "generated"
            seed = context.get("seed") if isinstance(context, dict) else None
            if seed is not None:
                seed_source = "context"
            else:
                seed = getattr(self.config, "seed", None)
                if seed is not None:
                    seed_source = "config"

            if seed is None:
                seed = int(time.time() * 1000) & 0xFFFFFFFF

            seed = int(seed) & 0xFFFFFFFF
            self._seed = seed
            self._rng.seed(seed)
            self._np_rng = np.random.default_rng(seed)
            self._stats["seed"] = seed
            self._stats["seed_source"] = seed_source

            # 记录离散参数取值集合，供变异约束使用
            self._param_choices = self._extract_discrete_choices(param_space)

            # 初始化种群
            population = self.initialize_population(param_space, self.config.population_size)
            if not population:
                raise ValueError("种群初始化失败")

            # 进化循环
            for generation in range(self.config.generations):
                self._current_generation = generation

                # 评估种群
                fitness_scores = self.evaluate_population(population, context)

                # 更新最佳个体
                best_idx = np.argmax(fitness_scores)
                current_best_fitness = fitness_scores[best_idx]

                if current_best_fitness > self._best_fitness:
                    self._best_fitness = current_best_fitness
                    self._best_individual = copy.deepcopy(population[best_idx])
                    self._convergence_counter = 0
                else:
                    self._convergence_counter += 1

                # 记录历史
                self._fitness_history.append(
                    {
                        "generation": generation,
                        "best_fitness": current_best_fitness,
                        "avg_fitness": np.mean(fitness_scores),
                        "diversity": self._calculate_population_diversity(population),
                    }
                )

                # 检查早停条件
                if self._should_early_stop():
                    self.logger.info(f"在第{generation}代触发早停条件")
                    break

                # 自适应变异率
                mutation_rate = self._get_adaptive_mutation_rate(generation)

                # 生成下一代
                new_population: list[dict[str, Any]] = []

                # 选择
                selected = self.selection(population, fitness_scores)

                # 交叉和变异
                while len(new_population) < self.config.population_size:
                    if self._rng.random() < self.config.crossover_rate and len(selected) >= 2:
                        # 交叉
                        parent1, parent2 = self._rng.sample(selected, 2)
                        child1, child2 = self.crossover(parent1, parent2)

                        # 变异
                        child1 = self.mutation(child1, mutation_rate)
                        child2 = self.mutation(child2, mutation_rate)

                        new_population.extend([child1, child2])
                    else:
                        # 直接变异
                        parent = self._rng.choice(selected)
                        child = self.mutation(parent, mutation_rate)
                        new_population.append(child)

                # 截断到指定大小
                population = new_population[: self.config.population_size]

                self.logger.info(
                    f"第{generation}代完成: 最佳适应度={current_best_fitness:.4f}, "
                    f"平均适应度={np.mean(fitness_scores):.4f}, 变异率={mutation_rate:.4f}"
                )

            self._stats["end_time"] = datetime.now()

            # 构建优化结果
            result = {
                "best_individual": self._best_individual,
                "best_fitness": self._best_fitness,
                "generations_completed": self._current_generation + 1,
                "fitness_history": self._fitness_history,
                "statistics": self._stats,
                "convergence_info": {
                    "converged": self._convergence_counter >= self.config.early_stopping_patience,
                    "convergence_generation": (
                        self._current_generation
                        if self._convergence_counter >= self.config.early_stopping_patience
                        else None
                    ),
                    "early_stopped_at": (
                        self._current_generation
                        if self._convergence_counter >= self.config.early_stopping_patience
                        else None
                    ),
                },
            }

            self.logger.info(
                f"参数优化完成: 最佳适应度={self._best_fitness:.4f}, "
                f"总代数={self._current_generation + 1}, "
                f"总评估次数={self._stats['total_evaluations']}"
            )

            return result

        except Exception as e:
            self.logger.error(f"参数优化失败: {e}")
            return {
                "best_individual": None,
                "best_fitness": 0.0,
                "error": str(e),
                "statistics": self._stats,
            }

    def optimize_parameters(
        self, param_space: dict[str, Any], context: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """对外统一优化入口，便于性能测试和上层调用."""
        return self.run_optimization(param_space, context or {})

    def _should_early_stop(self) -> bool:
        """检查是否应该早停"""
        # 收敛检查
        if self._convergence_counter >= self.config.early_stopping_patience:
            return True

        # 多样性检查
        if len(self._fitness_history) >= 10:
            recent_diversity = [h["diversity"] for h in self._fitness_history[-10:]]
            if np.mean(recent_diversity) < self.config.diversity_threshold:
                self.logger.info("种群多样性过低，触发早停")
                return True

        return False

    def _get_adaptive_mutation_rate(self, generation: int) -> float:
        """获取自适应变异率"""
        if not self.config.adaptive_mutation:
            return self.config.mutation_rate

        # 基于代数的衰减
        decay_factor = 1.0 - (generation / self.config.generations)
        adaptive_rate = self.config.mutation_rate * (0.5 + 0.5 * decay_factor)

        # 基于收敛状态的调整
        if self._convergence_counter > 5:
            adaptive_rate *= 1.5  # 增加变异率以跳出局部最优
        return max(0.01, min(0.5, adaptive_rate))

    def _calculate_population_diversity(self, population: list[dict[str, Any]]) -> float:
        """计算种群多样性"""
        try:
            if len(population) <= 1:
                return 0.0

            total_distance = 0.0
            comparisons = 0

            for i in range(len(population)):
                for j in range(i + 1, len(population)):
                    distance = self.reward_mechanism._calculate_individual_distance(
                        population[i], population[j]
                    )
                    total_distance += distance
                    comparisons += 1

            return total_distance / comparisons if comparisons > 0 else 0.0

        except Exception as e:
            self.logger.warning(f"多样性计算失败: {e}")
            return 0.0
