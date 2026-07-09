"""自适应变异策略模块

根据种群多样性、适应度改进速度和代数等因素动态调整变异率和变异强度。
"""

from typing import TypedDict

import numpy as np

JsonDict = dict[str, object]


class MutationRecord(TypedDict):
    generation: int
    population_diversity: float
    fitness_improvement: float
    diversity_factor: float
    improvement_factor: float
    generation_factor: float
    mutation_rate: float
    mutation_strength: float
    best_fitness: float | None


class AdaptiveMutationStrategy:
    """自适应变异策略.

    根据以下因素动态调整变异率和变异强度:
    1. 种群多样性 (diversity) - 多样性低时增加变异
    2. 适应度改进速度 (fitness improvement rate) - 改进慢时增加变异
    3. 代数 (generation) - 随代数增加逐渐衰减变异强度

    设计理念:
    - 早期探索: 高变异率和强度，广泛搜索解空间
    - 后期收敛: 低变异率和强度，精细优化解
    - 动态调节: 当陷入局部最优时增加变异，跳出局部解
    """

    def __init__(
        self,
        base_mutation_rate: float = 0.01,
        base_mutation_strength: float = 0.1,
        min_mutation_rate: float = 0.001,
        max_mutation_rate: float = 0.1,
        min_mutation_strength: float = 0.01,
        max_mutation_strength: float = 0.5,
        diversity_threshold_low: float = 0.05,
        diversity_threshold_high: float = 0.2,
        improvement_threshold: float = 0.001,
        generation_decay_rate: float = 0.01,
    ) -> None:
        """初始化自适应变异策略.

        Args:
            base_mutation_rate: 基础变异率
            base_mutation_strength: 基础变异强度
            min_mutation_rate: 最小变异率
            max_mutation_rate: 最大变异率
            min_mutation_strength: 最小变异强度
            max_mutation_strength: 最大变异强度
            diversity_threshold_low: 低多样性阈值
            diversity_threshold_high: 高多样性阈值
            improvement_threshold: 改进阈值
            generation_decay_rate: 代数衰减率

        """
        self.base_mutation_rate = base_mutation_rate
        self.base_mutation_strength = base_mutation_strength
        self.min_mutation_rate = min_mutation_rate
        self.max_mutation_rate = max_mutation_rate
        self.min_mutation_strength = min_mutation_strength
        self.max_mutation_strength = max_mutation_strength
        self.diversity_threshold_low = diversity_threshold_low
        self.diversity_threshold_high = diversity_threshold_high
        self.improvement_threshold = improvement_threshold
        self.generation_decay_rate = generation_decay_rate

        # 历史记录
        self.mutation_history: list[MutationRecord] = []

    def calculate_mutation_parameters(
        self,
        generation: int,
        population_diversity: float,
        fitness_improvement: float,
        current_best_fitness: float | None = None,
    ) -> tuple[float, float]:
        """计算自适应变异率和强度.

        Args:
            generation: 当前代数
            population_diversity: 种群多样性 (0.0-1.0)
            fitness_improvement: 最近N代的适应度改进幅度
            current_best_fitness: 当前最佳适应度 (可选)

        Returns:
            (mutation_rate, mutation_strength)

        """
        # 1. 基于多样性的调整因子
        diversity_factor = self._calculate_diversity_factor(population_diversity)

        # 2. 基于改进速度的调整因子
        improvement_factor = self._calculate_improvement_factor(fitness_improvement)

        # 3. 基于代数的衰减因子
        generation_factor = self._calculate_generation_factor(generation)

        # 4. 综合计算变异率
        mutation_rate = self.base_mutation_rate * diversity_factor * improvement_factor
        mutation_rate = np.clip(mutation_rate, self.min_mutation_rate, self.max_mutation_rate)

        # 5. 综合计算变异强度
        mutation_strength = self.base_mutation_strength * generation_factor * diversity_factor
        mutation_strength = np.clip(
            mutation_strength,
            self.min_mutation_strength,
            self.max_mutation_strength,
        )

        # 记录历史
        self.mutation_history.append(
            {
                "generation": generation,
                "population_diversity": population_diversity,
                "fitness_improvement": fitness_improvement,
                "diversity_factor": diversity_factor,
                "improvement_factor": improvement_factor,
                "generation_factor": generation_factor,
                "mutation_rate": mutation_rate,
                "mutation_strength": mutation_strength,
                "best_fitness": current_best_fitness,
            }
        )

        return float(mutation_rate), float(mutation_strength)

    def _calculate_diversity_factor(self, population_diversity: float) -> float:
        """计算基于多样性的调整因子.

        多样性低 (< low_threshold) -> 高变异率 (增加探索)
        多样性高 (> high_threshold) -> 低变异率 (减少扰动)
        多样性适中 -> 正常变异率

        Args:
            population_diversity: 种群多样性 (0.0-1.0)

        Returns:
            调整因子 (0.5-3.0)

        """
        if population_diversity < self.diversity_threshold_low:
            # 多样性严重不足，大幅增加变异
            factor = 3.0
        elif population_diversity < self.diversity_threshold_high:
            # 多样性较低，适度增加变异
            # 线性插值: low->2.0, high->1.0
            factor = 2.0 - (population_diversity - self.diversity_threshold_low) / (
                self.diversity_threshold_high - self.diversity_threshold_low
            )
        else:
            # 多样性充足，降低变异
            factor = 0.5 + 0.5 * np.exp(-5 * (population_diversity - self.diversity_threshold_high))

        return float(factor)

    def _calculate_improvement_factor(self, fitness_improvement: float) -> float:
        """计算基于改进速度的调整因子.

        改进慢 (< threshold) -> 高变异率 (跳出局部最优)
        改进快 (> threshold) -> 低变异率 (保持当前搜索方向)

        Args:
            fitness_improvement: 适应度改进幅度

        Returns:
            调整因子 (0.8-2.0)

        """
        if fitness_improvement < self.improvement_threshold:
            # 改进非常慢，增加变异
            factor = 2.0
        elif fitness_improvement < self.improvement_threshold * 5:
            # 改进较慢，适度增加变异
            # 线性插值: threshold->1.5, threshold*5->1.0
            factor = 1.5 - 0.5 * (fitness_improvement - self.improvement_threshold) / (
                self.improvement_threshold * 4
            )
        else:
            # 改进较快，降低变异
            factor = 0.8

        return float(factor)

    def _calculate_generation_factor(self, generation: int) -> float:
        """计算基于代数的衰减因子.

        随代数增加，变异强度逐渐衰减:
        - 早期 (gen < 10): 强度较高，广泛探索
        - 中期 (gen 10-50): 强度逐渐降低
        - 后期 (gen > 50): 强度较低，精细优化

        Args:
            generation: 当前代数

        Returns:
            衰减因子 (0.2-1.0)

        """
        # 指数衰减公式: factor = 1.0 / (1.0 + decay_rate * generation)
        factor = 1.0 / (1.0 + self.generation_decay_rate * generation)

        # 确保不低于最小值
        factor = max(0.2, factor)

        return float(factor)

    def get_mutation_statistics(self) -> JsonDict:
        """获取变异策略的统计信息.

        Returns:
            统计信息字典，包括:
                - total_adjustments: 总调整次数
                - avg_mutation_rate: 平均变异率
                - avg_mutation_strength: 平均变异强度
                - diversity_trend: 多样性趋势
                - improvement_trend: 改进趋势

        """
        if not self.mutation_history:
            return {
                "total_adjustments": 0,
                "avg_mutation_rate": self.base_mutation_rate,
                "avg_mutation_strength": self.base_mutation_strength,
            }

        mutation_rates = [h["mutation_rate"] for h in self.mutation_history]
        mutation_strengths = [h["mutation_strength"] for h in self.mutation_history]
        diversities = [h["population_diversity"] for h in self.mutation_history]
        improvements = [h["fitness_improvement"] for h in self.mutation_history]

        return {
            "total_adjustments": len(self.mutation_history),
            "avg_mutation_rate": float(np.mean(mutation_rates)),
            "avg_mutation_strength": float(np.mean(mutation_strengths)),
            "min_mutation_rate": float(np.min(mutation_rates)),
            "max_mutation_rate": float(np.max(mutation_rates)),
            "min_mutation_strength": float(np.min(mutation_strengths)),
            "max_mutation_strength": float(np.max(mutation_strengths)),
            "avg_diversity": float(np.mean(diversities)),
            "avg_improvement": float(np.mean(improvements)),
            "diversity_trend": "increasing"
            if len(diversities) > 1 and diversities[-1] > diversities[0]
            else "decreasing",
            "improvement_trend": "increasing"
            if len(improvements) > 1 and improvements[-1] > improvements[0]
            else "decreasing",
            "current_generation": self.mutation_history[-1]["generation"],
        }

    def reset(self) -> None:
        """重置变异历史记录."""
        self.mutation_history = []

    def get_mutation_history(self) -> list[MutationRecord]:
        """获取完整的变异历史记录.

        Returns:
            历史记录列表

        """
        return self.mutation_history.copy()
