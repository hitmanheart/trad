"""
文件路径：tests/unit/strategies/test_stock_selector_logging.py
文件名：test_stock_selector_logging.py
文件职责：覆盖 strategies.stock_selector 中本轮 G004 日志位点，确保参数化日志替换后原有可观测语义不变。
"""

from __future__ import annotations

import importlib
import logging
from dataclasses import dataclass
from datetime import datetime
from types import SimpleNamespace
from typing import Any, Protocol, cast

import pandas as pd
import pytest

import strategies.stock_selector as stock_selector_module
from share.interfaces import IMarketEnvJudge
from share.types.market_environment_types import (
    MarketEnvironment,
    MarketEnvironmentScore,
    MarketEnvTraderStyle,
    MarketStateFeatures,
    SectorHeatInfo,
    TraderEnvironmentAdaptation,
    TrendDirection,
    VolatilityState,
)
from strategies.stock_selector import StockSelector


class _FailingTechCalculator:
    def set_data_manager(self, data_manager: object) -> None:
        _ = data_manager
        raise TypeError("inject boom")


class _FailingAuditLogger:
    def __init__(self) -> None:
        raise RuntimeError("audit boom")


class _SelectionAuditLogger(Protocol):
    def log_selection(self, audit_data: dict[str, Any]) -> None:
        ...


class _AuditLoggerThatFailsOnWrite:
    def log_selection(self, audit_data: dict[str, Any]) -> None:
        _ = audit_data
        raise RuntimeError("write boom")


@dataclass(frozen=True)
class _ValueHolder:
    value: str


class _DummyMarketJudge:
    def judge_market_state(
        self,
        index_data: pd.DataFrame,
        *,
        sector_daily_data: pd.DataFrame | None = None,
        sector_index: pd.DataFrame | None = None,
        sector_member: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        timestamp: datetime | None = None,
    ) -> MarketEnvironmentScore:
        _ = index_data, sector_daily_data, sector_index, sector_member, macro_data
        return MarketEnvironmentScore(
            environment=MarketEnvironment.CALM_SIDEWAYS,
            confidence=0.8,
            trend_direction=TrendDirection.SIDEWAYS,
            volatility_state=VolatilityState.LOW,
            probability_distribution={MarketEnvironment.CALM_SIDEWAYS: 1.0},
            trend_strength=0.0,
            timestamp=timestamp or datetime(2026, 1, 10),
        )

    def get_trader_environment_score(
        self,
        trader_type: MarketEnvTraderStyle,
        environment: MarketEnvironment | None = None,
        timestamp: datetime | None = None,
    ) -> TraderEnvironmentAdaptation:
        _ = timestamp
        return TraderEnvironmentAdaptation(
            trader_type=trader_type,
            environment=environment or MarketEnvironment.CALM_SIDEWAYS,
            adaptation_score=0.5,
            performance_expectation=0.0,
            risk_level="low",
            recommended_position_size=0.1,
        )

    def analyze_sector_heat(
        self,
        sector_daily_data: pd.DataFrame,
        lookback_period: int = 20,
    ) -> list[SectorHeatInfo]:
        _ = sector_daily_data, lookback_period
        return []

    def extract_market_features(
        self,
        index_data: pd.DataFrame,
        sector_daily_data: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        sector_index: pd.DataFrame | None = None,
    ) -> MarketStateFeatures:
        _ = index_data, sector_daily_data, macro_data, sector_index
        return MarketStateFeatures()

    def train(
        self,
        training_data: pd.DataFrame,
        features: list[str] | None = None,
        **kwargs: object,
    ) -> bool:
        _ = training_data, features, kwargs
        return True

    def save_model(self, model_path: str, version: str | None = None) -> bool:
        _ = model_path, version
        return True

    def load_model(self, model_path: str, version: str | None = None) -> bool:
        _ = model_path, version
        return True

    def get_model_info(self) -> dict[str, Any]:
        return {}

    def is_model_trained(self) -> bool:
        return True


def _market_judge() -> IMarketEnvJudge:
    return _DummyMarketJudge()


def _make_market_snapshot() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"symbol": "AAA", "open": 10.0, "close": 10.0, "volume": 100.0},
            {"symbol": "BBB", "open": 12.0, "close": 12.0, "volume": 200.0},
        ]
    ).set_index("symbol")


def test_stock_selector_init_and_config_logging(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(stock_selector_module, "TechnicalIndicatorCalculator", _FailingTechCalculator)
    monkeypatch.setattr(stock_selector_module, "AUDIT_AVAILABLE", True)
    monkeypatch.setattr(stock_selector_module, "AuditLogger", _FailingAuditLogger, raising=False)

    caplog.set_level(logging.INFO)

    selector = StockSelector(config={"use_moe": True}, data_manager=object(), market_judge=_market_judge())
    selector.set_stock_pool(["AAA", "BBB"])
    selector.update_config({"max_pe_ratio": 20})

    assert "技术指标计算器注入 data_manager 失败，将使用默认数据源: inject boom" in caplog.text
    assert "审计日志初始化失败: audit boom" in caplog.text
    assert "股票池已设置，包含 2 只股票" in caplog.text
    assert "配置已更新: {'max_pe_ratio': 20}" in caplog.text


def test_select_stocks_and_traditional_logging(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    selector = StockSelector(market_judge=_market_judge())
    selector.set_stock_pool(["AAA"])
    market_data = _make_market_snapshot()
    original_select = StockSelector._select_stocks_traditional

    def _fake_select(
        self: StockSelector,
        snapshot: pd.DataFrame,
        trader_type: str,
        trace_id: str,
    ) -> list[str]:
        _ = self, snapshot, trader_type, trace_id
        return ["AAA"]

    monkeypatch.setattr(StockSelector, "_select_stocks_traditional", _fake_select)

    caplog.set_level(logging.INFO)
    assert selector.select_stocks(market_data, trader_type="stable") == ["AAA"]
    assert "使用正式选股主链选择股票 [trace_id=" in caplog.text

    caplog.clear()
    monkeypatch.setattr(StockSelector, "_select_stocks_traditional", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("boom")))
    assert selector.select_stocks(market_data, trader_type="stable") == []
    assert "选择股票时发生错误 [trace_id=" in caplog.text
    assert "boom" in caplog.text

    caplog.clear()
    monkeypatch.setattr(StockSelector, "_select_stocks_traditional", original_select)
    selector.market_judge = _market_judge()
    assert selector._select_stocks_traditional(market_data, "mystery", "trace-unknown") == []
    assert "未知的交易员类型: mystery [trace_id=trace-unknown]" in caplog.text

    caplog.clear()
    selector.market_judge = None
    assert selector._select_stocks_traditional(market_data, "stable", "trace-error") == []
    assert "传统选股过程出错 [trace_id=trace-error]: market_judge_missing_for_explicit_traditional_selection" in caplog.text


def test_stock_selector_lgbm_logging(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    selector = StockSelector(config={"lgbm_ranker_enabled": True}, market_judge=_market_judge())
    selector.set_stock_pool(["AAA"])
    market_data = _make_market_snapshot()

    caplog.set_level(logging.INFO)

    assert selector._select_stocks_lgbm_ranker(market_data, "stable", "trace-dm") is None
    assert "LGBMRanker 不可用：data_manager 缺失 [trace_id=trace-dm]" in caplog.text

    caplog.clear()
    selector.data_manager = SimpleNamespace(get_stock_data=lambda *args, **kwargs: pd.DataFrame())
    assert selector._select_stocks_lgbm_ranker(market_data, "stable", "trace-date") is None
    assert "LGBMRanker 不可用：as_of_date 未设置 [trace_id=trace-date]" in caplog.text

    caplog.clear()
    selector.set_as_of_date("2026-01-10")
    monkeypatch.setattr(StockSelector, "_load_lgbm_ranker_model", lambda self, trader_type: None)
    assert selector._select_stocks_lgbm_ranker(market_data, "stable", "trace-model") is None
    assert "LGBMRanker 不可用：未找到可用模型 [trader_type=stable, trace_id=trace-model]" in caplog.text

    caplog.clear()
    monkeypatch.setattr(StockSelector, "_load_lgbm_ranker_model", lambda self, trader_type: {"model": object()})
    monkeypatch.setattr(StockSelector, "_get_candidate_stocks", lambda self, snapshot, trace_id: ["AAA"])
    ranker_module = importlib.import_module("strategies.stock_selector_lgbm_ranker")
    monkeypatch.setattr(
        ranker_module,
        "score_candidates_with_lgbm_ranker",
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("score boom")),
    )
    assert selector._select_stocks_lgbm_ranker(market_data, "stable", "trace-score") is None
    assert "LGBMRanker 评分失败: score boom [trace_id=trace-score]" in caplog.text


def test_stock_selector_candidate_and_audit_logging(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    import share.utils.tradability_checks as tradability_checks

    selector = StockSelector(market_judge=_market_judge())
    market_data = _make_market_snapshot()

    caplog.set_level(logging.DEBUG)
    assert selector._get_candidate_stocks(market_data, "trace-missing-pool") == []
    assert "股票池未设置 [trace_id=trace-missing-pool]" in caplog.text

    caplog.clear()
    selector.set_stock_pool(["AAA", "BBB"])
    selector.set_as_of_date("2026-01-10")
    monkeypatch.setattr(
        tradability_checks,
        "check_tradability_from_snapshot",
        lambda **kwargs: SimpleNamespace(is_tradable=str(kwargs["symbol"]) == "AAA"),
    )
    assert selector._get_candidate_stocks(market_data, "trace-candidates") == ["AAA"]
    assert "候选股票池: 1只 [trace_id=trace-candidates]" in caplog.text

    caplog.clear()
    audit_logger = cast(_SelectionAuditLogger, _AuditLoggerThatFailsOnWrite())
    monkeypatch.setattr(selector, "audit_logger", audit_logger, raising=False)
    selector._audit_selection("stable", ["AAA"], market_data, False, "trace-audit")
    assert "审计日志记录失败 [trace_id=trace-audit]: write boom" in caplog.text
