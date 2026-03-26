from __future__ import annotations

from types import SimpleNamespace


def test_generate_weekly_compare_report_e2e_smoke(monkeypatch) -> None:
    """端到端烟测（不跑真实数据、不跑长回测）。

    目标：
    - 覆盖：选股 -> 信号评估 -> deep backtest -> 汇总 -> 报告结构；
    - 防止后续 AI 另起一套 compare/report 流程造成脑裂。
    """
    from zservices.trading import stock_selection_moe_weekly_compare_service as svc

    # 1) Disable any local-SSOT probing in this smoke test.
    monkeypatch.setattr(svc, "_resolve_effective_end_date", lambda requested_end_dt, lookahead_trading_days: (requested_end_dt, {}))
    monkeypatch.setattr(svc, "preflight_local_stock_daily_coverage", lambda **_kwargs: SimpleNamespace(stats={"ok": 1}))
    monkeypatch.setattr(
        svc,
        "ensure_trading_calendar_ready",
        lambda **_kwargs: [
            "2026-02-02",
            "2026-02-03",
            "2026-02-04",
            "2026-02-05",
            "2026-02-06",
            "2026-02-09",
            "2026-02-10",
            "2026-02-11",
            "2026-02-12",
            "2026-02-13",
        ],
    )

    # 2) Stub selection runner: always return the same symbols.
    monkeypatch.setattr(
        svc,
        "_build_runner_context",
        lambda trace_id: SimpleNamespace(universe=["000001", "000002"], data_manager=None, stock_pool=None, selector_cache={}),
    )
    monkeypatch.setattr(svc, "_run_selection", lambda **_kwargs: {"selected_symbols": ["000001", "000002"]})
    monkeypatch.setattr(svc, "_filter_symbols_with_full_week_data", lambda **_kwargs: ["000001", "000002"])
    monkeypatch.setattr(
        svc,
        "_calc_signal_quality",
        lambda **_kwargs: {
            "hit_rate": 0.5,
            "avg_forward_return": 0.01,
            "forward_return_skew": 0.0,
            "labeled_count": 2,
            "dropped_count": 0,
        },
    )

    # 3) Stub unified evaluator: minimal EvaluationResponse containing order_history evidence.
    class _DummyUE:
        def evaluate(self, req):  # noqa: ANN001
            from share.contracts.evaluation_contracts import EvaluationResponse, EvaluationResult
            from share.contracts.unified_evaluator_schema import PerformanceMetrics

            cap0 = float(getattr(req.config, "initial_capital", 100000.0) or 100000.0)
            res = EvaluationResult(
                evaluator_type=req.config.evaluator_type,
                evaluation_mode=req.config.evaluation_mode,
                symbol=str(req.config.symbol or ""),
                start_date=str(req.config.start_date or ""),
                end_date=str(req.config.end_date or ""),
                success=True,
                performance_metrics=PerformanceMetrics(total_return=0.01, total_trades=1),
                portfolio_history=[{"portfolio_value": cap0 * 1.01}],
                trade_history=[],
                metadata={
                    "engine": "dummy_engine",
                    "engine_facts": {
                        "order_history": [
                            {"status": "filled", "tags": {}},
                            {"status": "rejected", "tags": {"rejection_reason": "Stock is suspended"}},
                        ]
                    },
                },
            )
            return EvaluationResponse(result=res)

    monkeypatch.setattr(svc, "UnifiedTrainingEvaluator", lambda: _DummyUE())

    pol = svc.ComparePolicy(months=1, deep_backtest_trader_types=("stable",))
    report = svc.generate_stock_selection_moe_weekly_compare_report(
        policy=pol,
        trader_types=["stable"],
        end_date="2026-02-13",
        write=False,
        recompute=True,
        trace_id="test:e2e_smoke",
    )

    assert bool(report.get("success")) is True
    assert isinstance(report.get("deep_backtest_weekly"), dict)
    assert isinstance(report.get("summary"), dict)

    # 验证“拒单证据”字段在 deep 汇总中存在（DoD 依赖该字段）。
    st = ((report.get("summary") or {}).get("trader") or {}).get("stable") or {}
    deep_sl = st.get("deep_sl") or {}
    assert "order_rejection" in deep_sl
