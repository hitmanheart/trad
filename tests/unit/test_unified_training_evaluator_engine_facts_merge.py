"""
文件路径: tests/unit/test_unified_training_evaluator_engine_facts_merge.py
文件名: test_unified_training_evaluator_engine_facts_merge.py
文件职责:
- 回归：UnifiedTrainingEvaluator(BACKTEST) 必须把底层引擎返回的 engine_facts 额外字段合并进
  EvaluationResult.metadata.engine_facts（不覆盖 Convergence-2 最小字段）。

业务语义:
- engine_facts 是"证据字段"（facts-only），用于解释"为什么慢/是否启用预计算"等，不影响回测交易语义。
"""

from __future__ import annotations

from typing import Any, cast

from share.contracts.evaluation_contracts import EvaluationConfig, EvaluationRequest, EvaluationResponse
from share.contracts.evaluation_enums import EvaluationMode, EvaluatorType
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator


class _StubBacktestEngine:
    def run_backtest(
        self,
        request_or_config: Any,
        *,
        strategy_instance: Any = None,
        market_data: Any = None,
    ) -> dict[str, Any]:
        _ = (request_or_config, strategy_instance, market_data)
        return {
            "engine": "real_daily_backtest",
            "record_type": "real_backtest",
            "is_stub": False,
            "config_snapshot": {},
            "symbol": "000001.SZ",
            "universe": ["000001.SZ"],
            "start_date": "2024-01-02",
            "end_date": "2024-01-03",
            "initial_capital": 100000.0,
            "daily_returns": [0.0, 0.0],
            "portfolio_history": [
                {"date": "2024-01-02", "portfolio_value": 100000.0},
                {"date": "2024-01-03", "portfolio_value": 100000.0},
            ],
            "trade_history": [],
            "order_history": [],
            "cash_events_applied": [],
            "risk_free_rate": 0.0,
            "strategy_name": "stub",
            "engine_facts": {
                "precompute": {
                    "prepare_market_data_called": 1,
                    "fastpath_column_hits": 123,
                }
            },
        }


def test_unified_training_evaluator_merges_engine_facts_extras() -> None:
    cfg = EvaluationConfig(
        evaluator_type=EvaluatorType.BACKTEST,
        evaluation_mode=EvaluationMode.BACKTEST,
        symbol="000001.SZ",
        start_date="2024-01-02",
        end_date="2024-01-03",
        initial_capital=100000.0,
        strategy_config={"universe": ["000001.SZ"]},
    )
    req = EvaluationRequest(config=cfg, strategy_instance=None, market_data=None)

    ue = UnifiedTrainingEvaluator()
    resp = cast(EvaluationResponse, ue.evaluate(req, model_or_engine=_StubBacktestEngine()))
    assert resp.is_success(), f"unexpected failure: {resp.result.error_message}"

    meta = resp.result.metadata
    assert isinstance(meta, dict)
    ef = meta.get("engine_facts")
    assert isinstance(ef, dict)
    assert "precompute" in ef
    assert isinstance(ef["precompute"], dict)
    assert ef["precompute"].get("fastpath_column_hits") == 123
