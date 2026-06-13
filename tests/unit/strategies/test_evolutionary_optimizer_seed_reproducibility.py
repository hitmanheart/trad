"""
文件路径：tests/unit/strategies/test_evolutionary_optimizer_seed_reproducibility.py
文件名：test_evolutionary_optimizer_seed_reproducibility.py
主要功能/职责：防回归--遗传参数优化器在提供 seed 时应可复现（同输入同输出）。
"""

from __future__ import annotations

from strategies.evolutionary_optimizer import ParameterOptimizer


def test_initialize_population_reproducible_with_seed() -> None:
    param_space = {
        "int_param": (1, 3),
        "float_param": (0.0, 1.0),
    }

    o1 = ParameterOptimizer(
        env_creator=lambda: None,
        strategy_creator=lambda **_kwargs: None,
        param_space=param_space,
        n_jobs=1,
        seed=123,
    )
    o2 = ParameterOptimizer(
        env_creator=lambda: None,
        strategy_creator=lambda **_kwargs: None,
        param_space=param_space,
        n_jobs=1,
        seed=123,
    )

    assert o1._initialize_population(10) == o2._initialize_population(10)


def test_tournament_selection_reproducible_with_seed() -> None:
    param_space = {
        "int_param": (1, 3),
    }
    population = [{"int_param": 1}, {"int_param": 2}, {"int_param": 3}]
    scores = [0.1, 0.2, 0.3]

    o1 = ParameterOptimizer(
        env_creator=lambda: None,
        strategy_creator=lambda **_kwargs: None,
        param_space=param_space,
        n_jobs=1,
        seed=7,
    )
    o2 = ParameterOptimizer(
        env_creator=lambda: None,
        strategy_creator=lambda **_kwargs: None,
        param_space=param_space,
        n_jobs=1,
        seed=7,
    )

    assert o1._select_parents(population, scores, num_parents=5, method="tournament", tournament_size=2) == o2._select_parents(
        population,
        scores,
        num_parents=5,
        method="tournament",
        tournament_size=2,
    )
