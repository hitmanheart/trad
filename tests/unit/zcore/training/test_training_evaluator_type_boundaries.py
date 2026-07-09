"""
文件路径：tests/unit/zcore/training/test_training_evaluator_type_boundaries.py
文件名：test_training_evaluator_type_boundaries.py
文件职责：保护 TrainingEvaluator 评估 readout/config 边界不退回开放类型。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import get_type_hints

import numpy as np

from share.types.performance_types import EvaluationMetric
from zcore.training.training_evaluator import (
    EvaluationResult,
    JsonDict,
    JsonRows,
    ModelProtocol,
    TrainingEvaluator,
)


class _Model:
    def __init__(self, predictions: np.ndarray) -> None:
        self._predictions = predictions

    def predict(self, X: object) -> object:
        return self._predictions

    def get_model_info(self) -> JsonDict:
        return {"model_name": "unit"}


def test_training_evaluator_public_payload_annotations() -> None:
    assert get_type_hints(ModelProtocol.get_model_info)["return"] == JsonDict
    assert get_type_hints(EvaluationResult.__init__)["metadata"] == Mapping[str, object] | None
    assert get_type_hints(EvaluationResult.to_dict)["return"] == JsonDict
    assert get_type_hints(TrainingEvaluator.__init__)["config"] == Mapping[str, object] | None
    assert (
        get_type_hints(TrainingEvaluator.evaluate_model)["metadata"]
        == Mapping[str, object] | None
    )
    assert get_type_hints(TrainingEvaluator.compare_models)["return"] == JsonDict
    assert get_type_hints(TrainingEvaluator.get_evaluation_history)["return"] == JsonRows
    assert get_type_hints(TrainingEvaluator._get_default_config)["return"] == JsonDict
    assert (
        get_type_hints(TrainingEvaluator._on_config_updated)["config_updates"]
        == Mapping[str, object]
    )
    assert get_type_hints(TrainingEvaluator._perform_health_check)["return"] == JsonDict


def test_training_evaluator_readouts_keep_existing_shape() -> None:
    evaluator = TrainingEvaluator(
        config={
            "default_metrics": [
                EvaluationMetric.ACCURACY.value,
                EvaluationMetric.SHARPE_RATIO.value,
            ],
            "evaluation_threshold": 0.7,
            "enable_cross_validation": False,
            "cv_folds": 3,
        },
        auto_initialize=False,
    )

    labels = np.array([1, 0, 1, 0])
    predictions = np.array([1, 0, 1, 1])
    result = evaluator.evaluate_model(
        _Model(predictions),
        test_data=np.zeros((4, 2)),
        test_labels=labels,
        model_id="model_a",
        metadata={"source": "unit"},
    )

    payload = result.to_dict()
    assert payload["model_id"] == "model_a"
    assert payload["metrics"]
    assert payload["metadata"]
    assert payload["trace_id"]

    history = evaluator.get_evaluation_history()
    assert len(history) == 1
    assert history[0]["model_id"] == "model_a"

    comparison = evaluator.compare_models(["model_a"])
    assert comparison["models"] == ["model_a"]
    assert comparison["best_model"] == "model_a"
    assert comparison["summary"]


def test_training_evaluator_config_update_and_health_readout() -> None:
    evaluator = TrainingEvaluator(auto_initialize=False)
    evaluator._on_config_updated(
        {
            "default_metrics": [EvaluationMetric.WIN_RATE.value],
            "evaluation_threshold": 0.8,
            "enable_cross_validation": False,
            "cv_folds": 4,
        }
    )

    health = evaluator._perform_health_check()
    assert health["evaluator_status"] == "healthy"
    assert health["config_valid"] is True
    assert health["metrics_available"] is True
