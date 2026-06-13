"""
文件路径: tests/backtest/test_unified_backtest_engine_facts_fallback.py
文件名: test_unified_backtest_engine_facts_fallback.py
文件职责:
- Convergence-2 回归（兜底路径）：当底层 backtest 引擎返回的 raw payload 缺失部分事实字段时，
  UnifiedTrainingEvaluator(BACKTEST) 仍必须输出稳定的 engine_facts key 集合（key 不缺失）。

业务语义:
- 该测试不验证真实回测语义；只验证"证据字段契约稳定"，避免证据/报告链路因缺字段崩溃。
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from share.contracts.evaluation_contracts import EvaluationConfig, EvaluationRequest, EvaluationResponse
from share.contracts.evaluation_enums import EvaluationMode, EvaluatorType
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator


@dataclass(frozen=True)
class _NoopStrategy:
    symbol: str


class _MinimalEngine:
    def run_backtest(
        self,
        request: object,
        *,
        strategy_instance: object | None = None,
        market_data: object | None = None,
    ) -> dict[str, object]:
        _ = (request, strategy_instance, market_data)
        # Intentionally omit: start_date/end_date/universe/daily_returns/order_history/config_snapshot
        return {
            "engine": "minimal_engine",
            "portfolio_history": [
                {"portfolio_value": 100000.0},
                {"portfolio_value": 100500.0},
            ],
            "trade_history": [],
        }


def test_engine_facts_fallback_keys_present_when_raw_missing_fields() -> None:
    symbol = "000001.SZ"
    cfg = EvaluationConfig(
        evaluator_type=EvaluatorType.BACKTEST,
        evaluation_mode=EvaluationMode.BACKTEST,
        symbol=symbol,
        start_date="2024-01-02",
        end_date="2024-01-03",
        initial_capital=100000.0,
        commission=0.00012,
        slippage=0.0002,
        strategy_config={"universe": [symbol]},
    )
    req = EvaluationRequest(
        config=cfg,
        strategy_instance=_NoopStrategy(symbol=symbol),
        market_data=pd.DataFrame({"date": pd.to_datetime(["2024-01-02"]), "open": [10.0]}),
    )

    ue = UnifiedTrainingEvaluator()
    resp = ue.evaluate(req, model_or_engine=_MinimalEngine())
    assert isinstance(resp, EvaluationResponse)
    assert resp.is_success()

    meta = resp.result.metadata
    assert isinstance(meta, dict)
    ef = meta.get("engine_facts")
    assert isinstance(ef, dict)

    # Keys must exist.
    for k in ("start_date", "end_date", "universe", "daily_returns", "order_history"):
        assert k in ef, f"missing engine_facts key: {k}"

    # Types must be stable.
    assert isinstance(ef.get("start_date"), str)
    assert isinstance(ef.get("end_date"), str)
    assert isinstance(ef.get("universe"), list)
    assert isinstance(ef.get("daily_returns"), list)
    assert isinstance(ef.get("order_history"), list)

    # Best-effort fallbacks should keep the basic context.
    assert ef.get("start_date") == "2024-01-02"
    assert ef.get("end_date") == "2024-01-03"
    assert symbol in set(str(x) for x in (ef.get("universe") or []))
