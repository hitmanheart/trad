"""
Path: tests/unit/test_ai_base_trader_model_selection.py
Purpose: Ensure BaseEnvTrader.select_best_model prefers unified fitness_score (B-line)
         when trading metrics are available.
"""

from __future__ import annotations

import builtins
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


def test_select_best_model_marks_degraded_composite_selection_when_fitness_evidence_missing() -> None:
    m1 = object()
    m2 = object()

    evaluations = {
        m1: EvaluationMetrics(metadata={"status": "no_data"}),
        m2: EvaluationMetrics(metadata={"status": "no_data"}),
    }

    trader = _DummyTrader(evaluations)
    best_model, details = trader.select_best_model([m1, m2])

    assert best_model is m1
    assert details["selection_method"] == "degraded_composite_score_when_fitness_evidence_missing"
    assert details["selected_index"] == 0


def test_select_best_model_marks_degraded_first_candidate_when_selection_errors(
    monkeypatch,
) -> None:
    m1 = object()
    m2 = object()

    def _boom(*args: Any, **kwargs: Any) -> Any:
        _ = (args, kwargs)
        raise RuntimeError("max boom")

    monkeypatch.setattr(builtins, "max", _boom)

    trader = _DummyTrader({})
    best_model, details = trader.select_best_model([m1, m2])

    assert best_model is m1
    assert details["selection_method"] == "degraded_first_candidate_when_selection_error"
    assert details["selected_index"] == 0


def test_base_env_trader_predict_prefers_generate_signals_over_legacy_alias() -> None:
    class _PriorityTrader(_DummyTrader):
        def generate_signals(self, ohlcv: Any, **kwargs: Any) -> dict[str, Any]:
            _ = (ohlcv, kwargs)
            return {"action": "buy", "confidence": 0.8, "reasoning": "formal"}

        def generate_trading_signals(self, data: Any) -> dict[str, Any]:
            _ = data
            return {"action": "sell", "confidence": 0.2, "reasoning": "legacy"}

    trader = _PriorityTrader({})
    out = trader.predict({"data": None})

    assert out.action.value == "buy"
    assert out.reasoning == "formal"


def test_base_env_trader_no_longer_exposes_coordinate_training_method() -> None:
    assert not hasattr(BaseEnvTrader, "coordinate_training")


def test_base_env_trader_no_longer_exposes_legacy_status_summary_shells() -> None:
    assert not hasattr(BaseEnvTrader, "get_training_status")
    assert not hasattr(BaseEnvTrader, "get_config_summary")
