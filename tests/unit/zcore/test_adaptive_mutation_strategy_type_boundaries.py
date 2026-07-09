"""
文件路径：tests/unit/zcore/test_adaptive_mutation_strategy_type_boundaries.py
文件名：test_adaptive_mutation_strategy_type_boundaries.py
文件职责：保护 AdaptiveMutationStrategy 的历史记录和统计 readout 不退回开放类型边界。
"""

from __future__ import annotations

from zcore.algorithms.adaptive_mutation_strategy import (
    AdaptiveMutationStrategy,
    JsonDict,
    MutationRecord,
)


def test_adaptive_mutation_strategy_annotations_use_stable_payloads() -> None:
    assert AdaptiveMutationStrategy.get_mutation_statistics.__annotations__["return"] == JsonDict
    assert AdaptiveMutationStrategy.get_mutation_history.__annotations__["return"] == list[
        MutationRecord
    ]


def test_adaptive_mutation_strategy_keeps_calculation_and_history_contract() -> None:
    strategy = AdaptiveMutationStrategy()

    rate, strength = strategy.calculate_mutation_parameters(
        generation=3,
        population_diversity=0.03,
        fitness_improvement=0.0,
        current_best_fitness=1.2,
    )

    assert 0.001 <= rate <= 0.1
    assert 0.01 <= strength <= 0.5
    history = strategy.get_mutation_history()
    assert history[0]["generation"] == 3
    assert history[0]["best_fitness"] == 1.2

    stats = strategy.get_mutation_statistics()
    assert stats["total_adjustments"] == 1
    assert stats["current_generation"] == 3
