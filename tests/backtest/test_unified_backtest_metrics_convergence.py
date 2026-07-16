"""
文件路径: tests/backtest/test_unified_backtest_metrics_convergence.py
文件名: test_unified_backtest_metrics_convergence.py
文件职责:
- 防脑裂回归：确保 UnifiedTrainingEvaluator(BACKTEST) 在接入 RealDailyBacktestEngine 时，
  不会因为缺少 performance_metrics 字段而产出"成功但指标全 0"的假结论。

业务语义:
- 回测执行口径 SSOT：T+1 开盘成交（RealDailyBacktestEngine）
- 评估输出口径 SSOT：share.contracts 的 EvaluationResult/PerformanceMetrics
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import numpy as np
import pandas as pd

from backtest.engine.real_daily_backtest import RealDailyBacktestEngine
from share.contracts.evaluation_contracts import EvaluationConfig, EvaluationRequest, EvaluationResponse
from share.contracts.evaluation_enums import EvaluationMode, EvaluatorType
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator


@dataclass(frozen=True)
class _BuyAndHoldStrategy:
    """最小策略：每个交易日收盘信号都满仓（用于验证口径，不代表业务策略）。"""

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
    # 3 天数据：确保至少会产生一次 T+1 开盘成交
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


def test_unified_backtest_metrics_derived_from_engine_facts() -> None:
    symbol = "000001.SZ"
    cfg = EvaluationConfig(
        evaluator_type=EvaluatorType.BACKTEST,
        evaluation_mode=EvaluationMode.BACKTEST,
        symbol=symbol,
        initial_capital=100000.0,
        commission=0.00012,
        slippage=0.0002,
    )
    strat = _BuyAndHoldStrategy(symbol=symbol)
    df = _make_market_data()
    request = EvaluationRequest(config=cfg, strategy_instance=strat, market_data=df)

    engine = RealDailyBacktestEngine()
    raw = engine.run_backtest(request)
    assert raw.get("engine") == "real_daily_backtest"
    assert raw.get("is_stub") is False

    # Engine facts must include daily_returns; UnifiedTrainingEvaluator must derive metrics from it.
    daily_returns = raw.get("daily_returns")
    assert isinstance(daily_returns, list)
    assert len(daily_returns) >= 2
    s = pd.Series(pd.to_numeric(pd.Series(daily_returns), errors="coerce"), dtype=float).dropna()
    assert not s.empty
    expected_total_return = float(np.prod(s.to_numpy(dtype=float) + 1.0) - 1.0)

    ue = UnifiedTrainingEvaluator()
    resp = ue.evaluate(request, model_or_engine=engine)
    assert isinstance(resp, EvaluationResponse)
    assert resp.is_success(), f"unified backtest failed: {resp.result.error_message}"

    mets = resp.result.performance_metrics
    assert mets is not None
    # Regression check: should not be the historical "all zeros" despite success=True.
    assert abs(float(mets.total_return) - expected_total_return) < 1e-12
    assert float(mets.sharpe_ratio) != 0.0 or float(mets.volatility) == 0.0
    # Trade count should come from engine facts.
    assert int(mets.total_trades) == len(raw.get("trade_history") or [])


def test_unified_backtest_uses_real_daily_engine_by_default() -> None:
    symbol = "000001.SZ"
    cfg = EvaluationConfig(
        evaluator_type=EvaluatorType.BACKTEST,
        evaluation_mode=EvaluationMode.BACKTEST,
        symbol=symbol,
        initial_capital=100000.0,
        commission=0.00012,
        slippage=0.0002,
    )
    request = EvaluationRequest(
        config=cfg,
        strategy_instance=_BuyAndHoldStrategy(symbol=symbol),
        market_data=_make_market_data(),
    )

    ue = UnifiedTrainingEvaluator()
    health = ue.health_check()
    assert isinstance(health, dict)
    components = health.get("components")
    assert isinstance(components, dict)
    assert components.get("backtest") is True

    response = ue.evaluate(request)
    assert isinstance(response, EvaluationResponse)
    assert response.is_success(), f"unified backtest failed: {response.result.error_message}"
    metadata = response.result.metadata
    assert isinstance(metadata, dict)
    assert metadata.get("engine") == "real_daily_backtest"
