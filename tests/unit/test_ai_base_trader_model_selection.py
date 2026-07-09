"""
Path: tests/unit/test_ai_base_trader_model_selection.py
Purpose: Ensure BaseEnvTrader.select_best_model prefers unified fitness_score (B-line)
         when trading metrics are available.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import get_args, get_type_hints

from strategies.ai_traders.ai_base_trader import (
    BaseEnvTrader,
    EvaluationMetadata,
    EvaluationMetrics,
    ModelArtifactMetadata,
    ModelSelectionDetails,
)


class _DummyTrader(BaseEnvTrader):
    """A minimal BaseEnvTrader implementation for deterministic unit testing."""

    def __init__(self, evaluations: dict[object, EvaluationMetrics]) -> None:
        super().__init__({"trader_id": "dummy"})
        self._evaluations = evaluations

    def create_environment(self) -> object:
        return None

    def train_model(self, data: object | None = None) -> object:
        raise NotImplementedError

    def prepare_data(self) -> object:
        return None

    def evaluate_training_result(
        self,
        model: object,
        validation_data: object | None = None,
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


def test_select_best_model_blocks_when_fitness_evidence_missing() -> None:
    m1 = object()
    m2 = object()

    evaluations = {
        m1: EvaluationMetrics(metadata={"status": "no_data"}),
        m2: EvaluationMetrics(metadata={"status": "no_data"}),
    }

    trader = _DummyTrader(evaluations)
    best_model, details = trader.select_best_model([m1, m2])

    assert best_model is None
    assert details["selection_method"] == "blocked_missing_fitness_evidence"
    assert details["selected_index"] is None


def test_select_best_model_fails_without_first_candidate_when_selection_errors(
) -> None:
    m1 = object()
    m2 = object()

    class _BrokenModelList(list[object]):
        def __iter__(self) -> Iterator[object]:
            raise RuntimeError("model iteration boom")

    trader = _DummyTrader({})
    best_model, details = trader.select_best_model(_BrokenModelList([m1, m2]))

    assert best_model is None
    assert details["selection_method"] == "failed_selection_error"
    assert details["selected_index"] is None


def test_base_env_trader_public_metadata_boundaries_are_typed() -> None:
    evaluation_hints = get_type_hints(EvaluationMetrics)
    assert evaluation_hints["metadata"] is EvaluationMetadata

    select_return = get_type_hints(BaseEnvTrader.select_best_model)["return"]
    assert get_args(select_return)[1] is ModelSelectionDetails

    metadata_return = get_type_hints(BaseEnvTrader.get_model_metadata)["return"]
    assert ModelArtifactMetadata in get_args(metadata_return)

    list_return = get_type_hints(BaseEnvTrader.list_saved_models)["return"]
    assert get_args(list_return) == (str, ModelArtifactMetadata)

def test_base_env_trader_predict_prefers_generate_signals_over_legacy_alias() -> None:
    class _PriorityTrader(_DummyTrader):
        def generate_signals(self, ohlcv: object, **kwargs: object) -> dict[str, object]:
            _ = (ohlcv, kwargs)
            return {"action": "buy", "confidence": 0.8, "reasoning": "formal"}

        def generate_trading_signals(self, data: object) -> dict[str, object]:
            _ = data
            return {"action": "sell", "confidence": 0.2, "reasoning": "legacy"}

    trader = _PriorityTrader({})
    out = trader.predict({"data": None})

    assert getattr(out.action, "value", out.action) == "buy"
    assert out.reasoning == "formal"


def test_base_env_trader_no_longer_exposes_coordinate_training_method() -> None:
    assert not hasattr(BaseEnvTrader, "coordinate_training")


def test_base_env_trader_no_longer_exposes_legacy_status_summary_shells() -> None:
    assert not hasattr(BaseEnvTrader, "get_training_status")
    assert not hasattr(BaseEnvTrader, "get_config_summary")
