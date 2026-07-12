"""
文件路径: tests/unit/zservices/test_evidence_metrics_prefer_contract.py
文件名: test_evidence_metrics_prefer_contract.py
文件职责:
- Convergence-2 证据口径回归：证据服务的"主指标"应优先读取契约 `PerformanceMetrics`，
  而不是在服务层重复从 portfolio_history 再计算一套（避免口径漂移/脑裂）。

范围（最小入侵）:
- 只验证一个关键公共函数：trade_gate_offline_compare_service.compute_basic_metrics()
  因为多个证据报告会复用该函数（TradingPlan offline eval / TradeGate compare 等）。
"""

from __future__ import annotations


def _require_number(value: object) -> int | float:
    assert isinstance(value, (int, float))
    return value


def _require_int(value: object) -> int:
    assert isinstance(value, int)
    return value


def test_compute_basic_metrics_prefers_performance_metrics_total_return() -> None:
    from share.contracts.evaluation_contracts import EvaluationResult
    from share.contracts.evaluation_enums import EvaluationMode, EvaluatorType
    from share.contracts.unified_evaluator_schema import PerformanceMetrics
    from zservices.trading.trade_gate_offline_compare_service import compute_basic_metrics

    # Make portfolio_history imply a very different return than PerformanceMetrics,
    # so we can detect which source compute_basic_metrics is using.
    pm = PerformanceMetrics(
        total_return=0.123,
        sharpe_ratio=9.9,
        volatility=0.0,
        max_drawdown=-0.01,
        total_trades=7,
        win_rate=0.66,
        profit_factor=1.8,
    )
    res = EvaluationResult(
        evaluator_type=EvaluatorType.BACKTEST,
        evaluation_mode=EvaluationMode.BACKTEST,
        symbol="000001.SZ",
        start_date="2024-01-02",
        end_date="2024-01-04",
        success=True,
        performance_metrics=pm,
        # Portfolio implies +50% return if recomputed; should NOT override pm.total_return.
        portfolio_history=[{"portfolio_value": 100000.0}, {"portfolio_value": 150000.0}],
        trade_history=[{"action": "buy"}],
    )

    out = compute_basic_metrics(res)
    assert out.get("success") is True
    assert abs(float(_require_number(out.get("total_return"))) - 0.123) < 1e-12
    assert abs(float(_require_number(out.get("sharpe_ratio"))) - 9.9) < 1e-12
    assert abs(float(_require_number(out.get("win_rate"))) - 0.66) < 1e-12
    assert abs(float(_require_number(out.get("profit_factor"))) - 1.8) < 1e-12
    assert _require_int(out.get("trade_count")) == 7
