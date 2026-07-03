"""
文件路径：tests/unit/strategies/test_rl_enhanced_logging.py
文件名：test_rl_enhanced_logging.py
文件职责：覆盖 rl_enhanced 中本轮 G004 日志位点，确保参数化日志替换后评估器可观测语义保持稳定。
"""

from __future__ import annotations

import logging
from typing import cast
from unittest.mock import Mock

import pandas as pd
import pytest

import strategies.ai_traders.evaluators.rl_enhanced as rl_enhanced
from share.contracts.evaluation_contracts import (
    EvaluationConfig,
    EvaluationMode,
    EvaluatorType,
)


def _config() -> EvaluationConfig:
    return EvaluationConfig(
        evaluator_type=EvaluatorType.RL_UNIFIED,
        evaluation_mode=EvaluationMode.TRAINING,
        symbol="AAPL",
        start_date="2023-01-01",
        end_date="2023-12-31",
        evaluator_specific_config={"n_episodes": 1},
    )


def _mock_env() -> Mock:
    env = Mock()
    env.reset = Mock(return_value=([1.0], {}))
    env.step = Mock(return_value=([1.1], 1.0, True, False, {"portfolio_value": 100.0}))
    return env


def _mock_model() -> Mock:
    model = Mock()
    model.predict = Mock(return_value=([0.5], None))
    return model


def test_evaluate_rl_enhanced_success_and_error_logging(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)

    monkeypatch.setattr(rl_enhanced, "GYM_AVAILABLE", False)
    monkeypatch.setattr(rl_enhanced, "SB3_AVAILABLE", False)
    monkeypatch.setattr(rl_enhanced, "_evaluate_policy_fallback_loop", lambda *args, **kwargs: (1.5, 0.25))
    monkeypatch.setattr(
        rl_enhanced,
        "_collect_episode_data_enhanced",
        lambda *args, **kwargs: (pd.DataFrame(), []),
    )

    result = rl_enhanced.evaluate_rl_enhanced(_mock_model(), _mock_env(), _config(), {"n_episodes": 1})
    assert result.success is True
    assert "开始强化学习增强评估，模式: training" in caplog.text
    assert "强化学习增强评估完成，平均奖励: 1.5000 ± 0.2500" in caplog.text

    caplog.clear()

    def _raise_collect(*args: object, **kwargs: object) -> tuple[pd.DataFrame, list[dict[str, object]]]:
        _ = args, kwargs
        raise RuntimeError("collect boom")

    monkeypatch.setattr(rl_enhanced, "_collect_episode_data_enhanced", _raise_collect)
    failed = rl_enhanced.evaluate_rl_enhanced(_mock_model(), _mock_env(), _config(), {"n_episodes": 1})
    assert failed.success is False
    assert "RL增强评估失败: collect boom" in caplog.text


def test_calculate_rl_enhanced_metrics_and_safe_to_dict_logging(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)

    portfolio_history = pd.DataFrame(
        [
            {"portfolio_value": 100.0},
            {"portfolio_value": 110.0},
            {"portfolio_value": 105.0},
        ]
    )
    trade_history: list[dict[str, object]] = [
        {"profit": 10.0, "duration": 2},
        {"profit": -5.0, "duration": 1},
    ]

    metrics = rl_enhanced._calculate_rl_enhanced_metrics(
        portfolio_history,
        trade_history,
        mean_reward=1.2,
        std_reward=0.3,
        enhanced_config={},
        metric_overrides={},
    )
    assert metrics is not None
    assert "RL指标按类型生成完成" in caplog.text
    assert "RETURN类: total_return=" in caplog.text
    assert "RISK类: volatility=" in caplog.text
    assert "EFFICIENCY类: sharpe_ratio=" in caplog.text
    assert "STABILITY类: win_rate=" in caplog.text
    assert "OVERALL类: overall_fitness=" in caplog.text

    caplog.clear()

    class _BrokenFrame:
        empty = False

        def to_dict(self, orient: str) -> list[dict[str, object]]:
            _ = orient
            raise TypeError("to_dict boom")

    assert rl_enhanced._safe_to_dict(cast(pd.DataFrame, _BrokenFrame())) == []
    assert "DataFrame转换失败: to_dict boom" in caplog.text
