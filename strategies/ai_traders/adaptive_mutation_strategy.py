"""训练域自适应变异策略（去除对 zcore 的依赖）。

说明：
- 仅提供 GeneticOptimizer 所需的最小能力：根据代数、多样性、适应度改进幅度计算变异率与强度；
- 不引入任何下游实现层依赖（zcore/zinfra/zservices/config/trad_data/news）。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AdaptiveMutationStrategy:
    """自适应变异策略的最小实现。"""

    base_mutation_rate: float = 0.01
    base_mutation_strength: float = 0.1
    min_mutation_rate: float = 0.001
    max_mutation_rate: float = 0.05
    min_mutation_strength: float = 0.01
    max_mutation_strength: float = 0.5

    def calculate_mutation_parameters(
        self,
        *,
        generation: int,
        population_diversity: float,
        fitness_improvement: float,
    ) -> tuple[float, float]:
        if generation < 0:
            raise ValueError("generation must be >= 0")
        if population_diversity < 0:
            raise ValueError("population_diversity must be >= 0")

        diversity = float(population_diversity)
        improvement = float(fitness_improvement)

        # 多样性越低 -> 提高变异；改进越小 -> 提高变异；代数越大 -> 轻微降低变异
        diversity_factor = 1.0 + max(0.0, 0.5 - diversity) * 2.0
        improvement_factor = 1.0 + max(0.0, 0.01 - improvement) * 50.0
        generation_decay = 1.0 / (1.0 + (generation / 200.0))

        mutation_rate = (
            self.base_mutation_rate * diversity_factor * improvement_factor * generation_decay
        )
        mutation_strength = self.base_mutation_strength * diversity_factor * generation_decay

        mutation_rate = min(self.max_mutation_rate, max(self.min_mutation_rate, mutation_rate))
        mutation_strength = min(
            self.max_mutation_strength, max(self.min_mutation_strength, mutation_strength)
        )
        return float(mutation_rate), float(mutation_strength)


__all__ = ["AdaptiveMutationStrategy"]
