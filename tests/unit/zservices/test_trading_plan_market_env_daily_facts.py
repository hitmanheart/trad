"""
文件路径：tests/unit/zservices/test_trading_plan_market_env_daily_facts.py
文件名：test_trading_plan_market_env_daily_facts.py
文件职责：验证 trader 计划生成侧会优先读取 market_env 日级缓存，读不到再回退实时判断。
"""

from __future__ import annotations

from collections.abc import Mapping
from types import SimpleNamespace
from typing import Any

import pandas as pd
import pytest

from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_market_env import (
    _try_get_market_env_evidence,
)


def test_try_get_market_env_evidence_prefers_daily_facts(monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.trading.trading_plan_generation_service as svc

    def _fake_daily_fact(**_kwargs: Any) -> tuple[dict[str, Any], dict[str, str]]:
        return (
            {
                "trade_date": "2026-03-19",
                "market_env_probability_distribution_json": (
                    '{"high_volatility":0.05,"low_volatility":0.10,'
                    '"trend_up":0.70,"trend_down":0.05,"neutral":0.10}'
                ),
                "market_env_confidence": 0.88,
                "market_trend_direction": "up",
                "market_trend_strength": 0.76,
                "market_volatility_state": "medium",
                "market_env_model_version_id": "market_env_v_active_01",
            },
            {"status": "ready", "source": "market_env_daily_facts"},
        )

    monkeypatch.setattr(
        svc,
        "load_active_market_env_daily_fact",
        _fake_daily_fact,
    )

    out = _try_get_market_env_evidence(as_of_date="2026-03-19")
    probability_distribution = out["probability_distribution"]
    assert isinstance(probability_distribution, Mapping)

    assert out["status"] == "success"
    assert out["source"] == "market_env_daily_facts"
    assert out["probability_market_top1"] == "trend_up"
    assert out["probability_market_top2_margin_scope"] == "legacy_cross_axis_five_label_compatibility"
    assert out["probability_direction_top1"] == "trend_up"
    assert out["probability_volatility_top1"] == "low_volatility"
    assert out["probability_combined_state"] == "trend_up+low_volatility"
    assert out["confidence_semantics"] == "direction_volatility_axis_combined"
    assert out["confidence"] == pytest.approx(2 / 3)
    assert out["legacy_cross_axis_confidence"] == 0.88
    assert probability_distribution["trend_up"] == 0.70
    assert "legacy_environment" not in out
    assert "risk_level" not in out
    assert out["model_version"] == "market_env_v_active_01"
    assert out["processing_time_ms"] == 0.0


def test_try_get_market_env_evidence_requires_injected_judge_for_runtime_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trading_plan_generation_service as svc

    class _DataManagerStub:
        def load_index_data(self, *_args: object, **_kwargs: object) -> pd.DataFrame:
            return pd.DataFrame(
                {
                    "trade_date": ["20260319"] * 20,
                    "close": [1.0] * 20,
                    "open": [1.0] * 20,
                    "high": [1.0] * 20,
                    "low": [1.0] * 20,
                    "volume": [1.0] * 20,
                }
            )

    monkeypatch.setattr(svc, "load_active_market_env_daily_fact", lambda **_kwargs: ({}, {}))
    monkeypatch.setattr(svc, "get_unified_data_manager", lambda: _DataManagerStub())

    out = _try_get_market_env_evidence(as_of_date="2026-03-19")

    assert out["status"] == "skipped"
    assert out["reason"] == "market_env_judge_not_injected"


def test_try_get_market_env_evidence_uses_injected_judge_for_runtime_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trading_plan_generation_service as svc

    class _DataManagerStub:
        def load_index_data(self, *_args: object, **_kwargs: object) -> pd.DataFrame:
            return pd.DataFrame(
                {
                    "trade_date": ["20260319"] * 20,
                    "close": [1.0] * 20,
                    "open": [1.0] * 20,
                    "high": [1.0] * 20,
                    "low": [1.0] * 20,
                    "volume": [1.0] * 20,
                }
            )

    class _JudgeStub:
        def __init__(self) -> None:
            self.seen_index_data: object | None = None

        def judge_market_state(self, *, index_data: object) -> object:
            self.seen_index_data = index_data
            return SimpleNamespace(
                probability_distribution={"trend_up": 0.8, "low_volatility": 0.2},
                volatility_state="low",
                trend_direction="up",
                trend_strength=0.8,
                model_version="market_env_v_test",
                processing_time_ms=1.0,
            )

    judge = _JudgeStub()
    monkeypatch.setattr(svc, "load_active_market_env_daily_fact", lambda **_kwargs: ({}, {}))
    monkeypatch.setattr(svc, "get_unified_data_manager", lambda: _DataManagerStub())

    out = _try_get_market_env_evidence(as_of_date="2026-03-19", market_env_judge=judge)

    assert judge.seen_index_data is not None
    assert out["status"] == "success"
    assert out["source"] == "recomputed_runtime"
    assert out["model_version"] == "market_env_v_test"


def test_market_env_behavior_gate_uses_two_axis_confidence() -> None:
    from zservices.trading.market_env_behavior_gate import evaluate_market_env_behavior_gate

    allowed = evaluate_market_env_behavior_gate(
        {
            "status": "success",
            "probability_distribution": {
                "high_volatility": 0.05,
                "low_volatility": 0.10,
                "trend_up": 0.70,
                "trend_down": 0.05,
                "neutral": 0.10,
            },
        }
    )
    assert allowed["allowed"] is True
    assert allowed["probability_top2_margin_scope"] == "direction_volatility_axis_combined"
    assert allowed["confidence"] == pytest.approx(2 / 3)

    blocked = evaluate_market_env_behavior_gate(
        {
            "status": "success",
            "probability_distribution": {
                "high_volatility": 0.55,
                "low_volatility": 0.03,
                "trend_up": 0.21,
                "trend_down": 0.20,
                "neutral": 0.01,
            },
        }
    )
    assert blocked["allowed"] is False
    assert blocked["reason"] == "market_env_low_confidence_noop"
    axis_read = blocked.get("probability_axis_read")
    assert isinstance(axis_read, Mapping)
    assert axis_read.get("combined_state") == "trend_up+high_volatility"
    assert float(axis_read.get("combined_confidence") or 0.0) < 0.65
