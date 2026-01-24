"""
Path: tests/unit/test_ai_base_trader_model_selection.py
Purpose: Ensure BaseEnvTrader.select_best_model prefers unified fitness_score (B-line)
         when trading metrics are available.
"""

from __future__ import annotations

from typing import Any

from strategies.ai_traders.ai_base_trader import BaseEnvTrader, EvaluationMetrics


class _DummyTrader(BaseEnvTrader):
    """A minimal BaseEnvTrader implementation for deterministic unit testing."""

    def __init__(self, evaluations: dict[Any, EvaluationMetrics]) -> None:
        super().__init__({"trader_id": "dummy"})
        self._evaluations = evaluations

    def create_environment(self) -> Any:
        return None

    def train_model(self, data: Any | None = None) -> Any:
        raise NotImplementedError

    def prepare_data(self) -> Any:
        return None

    def evaluate_training_result(
        self,
        model: Any,
        validation_data: Any | None = None,
    ) -> EvaluationMetrics:
        _ = validation_data
        return self._evaluations[model]


def test_select_best_model_prefers_fitness_score() -> None:
    m1 = object()
    m2 = object()

    # m1: high ML accuracy but weak trading metrics
    # m2: stronger trading metrics; should win under FitnessPolicy selection.
    evaluations = {
        m1: EvaluationMetrics(
            accuracy=0.99,
            sharpe_ratio=0.1,
            max_drawdown=-0.01,
            total_return=0.01,
            win_rate=0.10,
        ),
        m2: EvaluationMetrics(
            accuracy=0.10,
            sharpe_ratio=1.2,
            max_drawdown=-0.05,
            total_return=0.10,
            win_rate=0.55,
        ),
    }

    trader = _DummyTrader(evaluations)
    best_model, details = trader.select_best_model([m1, m2])

    assert best_model is m2
    assert details["selection_method"] == "fitness_score"
    assert details["selected_index"] == 1
