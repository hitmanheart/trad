"""
文件路径: tests/backtest/test_unified_backtest_engine_facts_contract.py
文件名: test_unified_backtest_engine_facts_contract.py
文件职责:
- 证据字段契约回归（Convergence-2）：UnifiedTrainingEvaluator(BACKTEST) 必须携带稳定的 engine_facts 最小字段集合。

业务语义:
- 回测执行口径 SSOT：T+1 开盘成交（RealDailyBacktestEngine）
- 证据字段 SSOT：EvaluationResult.metadata.engine_facts（见 docs/howto/evaluation_entrypoints.md DoD-Convergence-2）
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from backtest.engine.real_daily_backtest import RealDailyBacktestEngine
from bootstrap_app_services import register_di_lifecycle_services
from share.contracts.evaluation_contracts import EvaluationConfig, EvaluationRequest, EvaluationResponse
from share.contracts.evaluation_enums import EvaluationMode, EvaluatorType
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator
from zinfra.di.container import Container
from zservices.trading.calendar_service import clear_configured_calendar_service_for_tests


@dataclass(frozen=True)
class _BuyAndHoldStrategy:
    symbol: str

    def generate_signals(
        self,
        ts: datetime,
        market_snapshot: dict[str, dict[str, object]],
        market_data: pd.DataFrame,
    ) -> dict[str, float]:
        _ = (ts, market_snapshot, market_data)
        return {"target_position": 1.0}


def _make_market_data() -> pd.DataFrame:
    # 3 天数据：确保至少会产生一次 T+1 开盘成交 + 有 daily_returns。
    dates = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"])
    return pd.DataFrame(
        {
            "date": dates,
            "open": [10.0, 10.5, 11.0],
            "high": [10.2, 10.7, 11.2],
            "low": [9.8, 10.3, 10.8],
            "close": [10.1, 10.6, 11.1],
            "volume": [1000, 1100, 1200],
        }
    )


@pytest.fixture
def configure_backtest_composition_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> object:
    """Supply the DI-owned trading calendar required by the evaluator."""
    calendar_path = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    calendar_path.parent.mkdir(parents=True)
    calendar_path.write_text(
        "trade_date\n20240102\n20240103\n20240104\n", encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    register_di_lifecycle_services(Container())
    try:
        yield
    finally:
        clear_configured_calendar_service_for_tests()


def test_unified_backtest_engine_facts_min_keys_present(configure_backtest_composition_root: object) -> None:
    symbol = "000001.SZ"
    cfg = EvaluationConfig(
        evaluator_type=EvaluatorType.BACKTEST,
        evaluation_mode=EvaluationMode.BACKTEST,
        symbol=symbol,
        start_date="2024-01-02",
        end_date="2024-01-04",
        initial_capital=100000.0,
        commission=0.00012,
        slippage=0.0002,
        strategy_config={"universe": [symbol]},
    )
    request = EvaluationRequest(config=cfg, strategy_instance=_BuyAndHoldStrategy(symbol=symbol), market_data=_make_market_data())

    ue = UnifiedTrainingEvaluator()
    resp = ue.evaluate(request, model_or_engine=RealDailyBacktestEngine())
    assert isinstance(resp, EvaluationResponse)
    assert resp.is_success(), f"unified backtest failed: {resp.result.error_message}"

    meta = resp.result.metadata
    assert isinstance(meta, dict) and meta
    ef = meta.get("engine_facts")
    assert isinstance(ef, dict) and ef

    for k in ("start_date", "end_date", "universe", "daily_returns", "order_history"):
        assert k in ef, f"missing engine_facts key: {k}"

    assert isinstance(ef.get("start_date"), str)
    assert isinstance(ef.get("end_date"), str)
    assert isinstance(ef.get("universe"), list)
    assert isinstance(ef.get("daily_returns"), list)
    assert isinstance(ef.get("order_history"), list)
