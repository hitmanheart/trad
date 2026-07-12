"""
文件路径：tests/unit/strategies/test_strategy_evaluator_selector_logging.py
文件名：test_strategy_evaluator_selector_logging.py
文件职责：验证 StrategySelector 在本轮日志治理后的关键路径日志与既有行为保持稳定。
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from types import SimpleNamespace
from typing import TypeGuard, cast

import pandas as pd
import pytest

from share.interfaces import IMarketEnvJudge
from strategies.strategy_evaluator_selector import StrategySelector


def _is_json_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict) and all(isinstance(key, str) for key in value)


def _json_rows(parent: Mapping[str, object], key: str) -> list[dict[str, object]]:
    value = parent[key]
    assert isinstance(value, list) and all(_is_json_dict(item) for item in value)
    return value


def _json_object(parent: Mapping[str, object], key: str) -> dict[str, object]:
    value = parent[key]
    assert _is_json_dict(value)
    return value


class _EvaluatorStub:
    def evaluate_strategy(
        self,
        strategy_name: str,
        market_data: pd.DataFrame,
        config: Mapping[str, object],
    ) -> dict[str, object]:
        return {"returns": [0.01, -0.005, 0.02]}


class _MarketJudgeStub:
    def judge_market_state(
        self,
        index_data: pd.DataFrame,
        macro_data: object,
        timestamp: pd.Timestamp,
    ) -> SimpleNamespace:
        return SimpleNamespace(probability_distribution={"bull": 0.7, "bear": 0.3})


def _build_market_data() -> pd.DataFrame:
    return pd.DataFrame({"close": [10.0, 10.2, 10.1]}, index=pd.date_range("2026-01-01", periods=3))


def test_evaluate_strategies_logs_successful_strategy_evaluation(
    caplog: pytest.LogCaptureFixture,
) -> None:
    selector = StrategySelector(
        evaluator=_EvaluatorStub(),
        market_judge=cast(IMarketEnvJudge, _MarketJudgeStub()),
    )

    caplog.set_level(logging.INFO)
    out = selector.evaluate_strategies(["alpha"], _build_market_data())

    assert out["status"] == "success"
    rankings = _json_rows(out, "rankings")
    assert rankings[0]["strategy_name"] == "alpha"
    assert "开始评估策略: alpha" in caplog.text


def test_evaluate_strategies_logs_dependency_error_when_required_services_missing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    selector = StrategySelector()

    caplog.set_level(logging.ERROR)
    out = selector.evaluate_strategies(["alpha"], _build_market_data())

    assert out["status"] == "error"
    assert "评估策略时发生错误:" in caplog.text


def test_evaluate_single_strategy_logs_per_strategy_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class _BrokenEvaluator:
        def evaluate_strategy(
            self,
            strategy_name: str,
            market_data: pd.DataFrame,
            config: Mapping[str, object],
        ) -> dict[str, object]:
            raise ValueError("boom")

    selector = StrategySelector(
        evaluator=_BrokenEvaluator(),
        market_judge=cast(IMarketEnvJudge, _MarketJudgeStub()),
    )

    caplog.set_level(logging.ERROR)
    out = selector.evaluate_strategies(["broken"], _build_market_data())

    assert out["status"] == "success"
    results = _json_object(out, "results")
    broken_result = _json_object(results, "broken")
    assert broken_result["error"] == "boom"
    assert "评估策略 broken 时发生错误: boom" in caplog.text


def test_update_methods_log_configuration_changes(
    caplog: pytest.LogCaptureFixture,
) -> None:
    selector = StrategySelector()

    caplog.set_level(logging.INFO)
    selector.update_strategy_config("alpha", {"window": 20})
    selector.update_selection_criteria({"sharpe_ratio_weight": 0.5})

    assert selector.strategy_configs["alpha"]["window"] == 20
    assert "策略 alpha 配置已更新" in caplog.text
    assert "选择标准已更新:" in caplog.text
