"""
文件路径：tests/unit/strategies/test_supervised_enhanced_logging.py
文件名：test_supervised_enhanced_logging.py
文件职责：覆盖 supervised_enhanced 中本轮 G004 日志位点，确保参数化日志替换后评估器可观测语义保持稳定。
"""

from __future__ import annotations

import logging
from typing import cast
from unittest.mock import Mock

import numpy as np
import pandas as pd
import pytest
from numpy.typing import NDArray

import strategies.ai_traders.evaluators.supervised_enhanced as supervised_enhanced
from share.contracts.evaluation_contracts import (
    EvaluationConfig,
    EvaluationMode,
    EvaluatorType,
)


def _config() -> EvaluationConfig:
    return EvaluationConfig(
        evaluator_type=EvaluatorType.UNIFIED,
        evaluation_mode=EvaluationMode.TRAINING,
        symbol="AAPL",
        start_date="2023-01-01",
        end_date="2023-12-31",
    )


def _test_data() -> dict[str, object]:
    return {
        "X": np.array([[1.0], [2.0], [3.0]]),
        "y": np.array([0.1, 0.2, 0.3]),
        "prices": [10.0, 10.5, 11.0],
        "dates": ["d1", "d2", "d3"],
    }


def test_evaluate_supervised_enhanced_success_and_error_logging(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)

    monkeypatch.setattr(
        supervised_enhanced,
        "_calculate_supervised_enhanced_metrics",
        lambda *args, **kwargs: Mock(),
    )

    class _DirectModel:
        def predict(self, x: object) -> np.ndarray:
            _ = x
            return np.array([0.1, 0.2, 0.3])

    model = _DirectModel()
    result = supervised_enhanced.evaluate_supervised_enhanced(
        model,
        _test_data(),
        _config(),
        {"detailed_analysis": True},
    )
    assert result.success is True
    assert "开始监督学习增强评估，模式: training" in caplog.text
    assert "监督学习增强评估完成" in caplog.text

    caplog.clear()
    failed = supervised_enhanced.evaluate_supervised_enhanced(None, _test_data(), _config(), {})
    assert failed.success is False
    assert "监督学习增强评估失败:" in caplog.text


def test_supervised_predict_and_helper_logging(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)

    mock_model = Mock()
    mock_model.predict.return_value = np.array([1.0, 2.0])
    out = supervised_enhanced._safe_predict(mock_model, np.array([[1.0], [2.0]]))
    assert out.shape == (2,)
    assert "检测到Mock模型，使用return_value: [1. 2.]" in caplog.text

    caplog.clear()
    mock_predictions = Mock()
    mock_predictions._mock_name = "predictions"
    mock_predictions.__array__ = Mock(return_value=np.array([1.0, 2.0, 3.0]))
    direct_model = type("DirectModel", (), {"predict": lambda self, x: mock_predictions})()
    converted = supervised_enhanced._safe_predict(direct_model, np.array([[1.0], [2.0], [3.0]]))
    assert converted.shape == (3,)
    assert "Mock 对象成功转换为数组: [1. 2. 3.]" in caplog.text

    caplog.clear()
    mock_bad_predictions = Mock()
    mock_bad_predictions._mock_name = "bad_predictions"
    mock_bad_predictions.__array__ = Mock(side_effect=TypeError("array boom"))
    bad_model = type("BadModel", (), {"predict": lambda self, x: mock_bad_predictions})()
    with pytest.raises(ValueError):
        supervised_enhanced._safe_predict(bad_model, np.array([[1.0]]))
    assert "预测执行失败: prediction output cannot be converted to finite numeric array" in caplog.text

    caplog.clear()
    metrics = supervised_enhanced._calculate_enhanced_accuracy(
        np.array([1.0, 2.0]),
        np.array([1.0]),
        {},
    )
    assert metrics["accuracy"] == 0.0
    assert "标签和预测形状不匹配: (2,) vs (1,)" in caplog.text

    caplog.clear()
    monkeypatch.setattr(supervised_enhanced, "SKLEARN_AVAILABLE", True)
    monkeypatch.setattr(
        supervised_enhanced,
        "_is_classification_task",
        lambda y_true, enhanced_config: (_ for _ in ()).throw(ValueError("metric boom")),
    )
    metrics = supervised_enhanced._calculate_enhanced_accuracy(
        np.array([1.0, 2.0]),
        np.array([1.0, 2.0]),
        {},
    )
    assert metrics["accuracy"] == 0.0
    assert "指标计算失败: metric boom" in caplog.text


def test_supervised_trading_simple_metrics_and_safe_to_dict_logging(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING)

    portfolio_history, trade_history = supervised_enhanced._simulate_enhanced_trading(
        np.array([1.0, 1.0]),
        {"prices": [0.0, 10.0]},
        {},
    )
    assert isinstance(portfolio_history, pd.DataFrame)
    assert isinstance(trade_history, list)
    assert "交易模拟失败: float division by zero" in caplog.text

    caplog.clear()
    metrics = supervised_enhanced._calculate_simple_metrics(
        cast(NDArray[np.float64], "bad"),
        np.array([1.0]),
    )
    assert metrics["accuracy"] == 0.0
    assert "简化指标计算失败:" in caplog.text

    caplog.clear()

    class _BrokenFrame:
        empty = False

        def to_dict(self, orient: str) -> list[dict[str, object]]:
            _ = orient
            raise TypeError("to_dict boom")

    assert supervised_enhanced._safe_to_dict(cast(pd.DataFrame, _BrokenFrame())) == []
    assert "DataFrame转换失败: to_dict boom" in caplog.text
