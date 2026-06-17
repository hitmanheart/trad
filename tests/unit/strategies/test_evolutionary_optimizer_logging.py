"""
文件路径：tests/unit/strategies/test_evolutionary_optimizer_logging.py
文件名：test_evolutionary_optimizer_logging.py
主要功能/职责：验证遗传参数优化器在本轮日志治理后的关键路径日志与既有行为保持稳定。
"""

from __future__ import annotations

import builtins
import logging
from pathlib import Path
from typing import Any

import pytest

from strategies import evolutionary_optimizer as optimizer_module
from strategies.evolutionary_optimizer import ParameterOptimizer, evaluate_policy


class _FallbackEnv:
    def __init__(self) -> None:
        self._step = 0

    def reset(self) -> int:
        self._step = 0
        return 0

    def step(self, action: object) -> tuple[int, float, bool, dict[str, object]]:
        self._step += 1
        done = self._step >= 2
        return 0, float(action) + 1.0, done, {}


class _PredictModel:
    def predict(self, obs: object, deterministic: bool = True) -> tuple[int, None]:
        return 1, None


def test_evaluate_policy_logs_fallback_summary(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(optimizer_module, "_sb3_evaluate_policy", None)
    caplog.set_level(logging.INFO)

    mean_reward, std_reward = evaluate_policy(_PredictModel(), _FallbackEnv(), n_eval_episodes=2)

    assert mean_reward == 4.0
    assert std_reward == 0.0
    assert "Fallback evaluation: mean_reward=4.00 +/- 0.00" in caplog.text


def test_run_optimization_logs_new_best_and_early_stop(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    optimizer = ParameterOptimizer(
        env_creator=lambda: None,
        strategy_creator=lambda **_kwargs: None,
        param_space={"x": (0, 1)},
        n_jobs=1,
        seed=1,
    )
    optimizer.max_no_improvement = 1
    monkeypatch.setattr(optimizer, "_save_best_params", lambda _path: None)

    caplog.set_level(logging.INFO)
    best = optimizer.run_optimization(
        generations=3,
        population_size=2,
        tournament_size=2,
        evaluate_individual_func=lambda _params: 1.0,
    )

    assert best is not None
    assert "Generation 0: New best score 1.0000 with params" in caplog.text
    assert "Generation 1: No improvement. Count: 1" in caplog.text
    assert "Early stopping after 1 generations due to no improvement." in caplog.text


def test_evaluate_population_logs_individual_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    optimizer = ParameterOptimizer(
        env_creator=lambda: None,
        strategy_creator=lambda **_kwargs: None,
        param_space={"x": (0, 1)},
        n_jobs=1,
        seed=1,
    )

    caplog.set_level(logging.ERROR)
    def _raise(_params: dict[str, object]) -> float:
        raise ValueError("boom")

    out = optimizer._evaluate_population([{"x": 0}], _raise)

    assert out == [-float("inf")]
    assert "Error evaluating individual {'x': 0}: boom" in caplog.text


def test_save_best_params_logs_success_and_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    optimizer = ParameterOptimizer(
        env_creator=lambda: None,
        strategy_creator=lambda **_kwargs: None,
        param_space={"x": (0, 1)},
        n_jobs=1,
        seed=1,
    )
    optimizer.best_params = {"x": 1}
    optimizer.best_score = 2.0

    caplog.set_level(logging.INFO)
    target = tmp_path / "best_params.json"
    optimizer._save_best_params(str(target))
    assert "Best parameters saved to" in caplog.text

    original_open = builtins.open

    def _broken_open(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(optimizer_module, "get_git_commit_hash", lambda: "abc123")
    monkeypatch.setattr(builtins, "open", _broken_open)
    try:
        optimizer._save_best_params(str(target))
    finally:
        monkeypatch.setattr(builtins, "open", original_open)

    assert "Error saving best parameters to" in caplog.text
