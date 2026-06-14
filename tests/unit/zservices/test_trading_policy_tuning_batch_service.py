"""
文件路径：tests/unit/zservices/test_trading_policy_tuning_batch_service.py
文件名：test_trading_policy_tuning_batch_service.py
文件职责：验证 TradingPolicy tuning batch service 的 stdout 输出合同，避免清理 T201 时破坏 CLI 可见结果。
"""

from __future__ import annotations


def test_trading_policy_tuning_batch_summary_writes_stdout(tmp_path, monkeypatch, capsys) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as eval_svc
    from zservices.trading import trading_policy_tuning_batch_service as svc

    monkeypatch.chdir(tmp_path)
    window_ends_file = tmp_path / "window_ends.txt"
    window_ends_file.write_text("2026-03-07\n", encoding="utf-8")

    monkeypatch.setattr(
        eval_svc,
        "generate_trading_policy_tuning_report",
        lambda **_kwargs: {
            "status": "ok",
            "inputs": {"window_start": "2026-01-01"},
            "summary": {"candidate_count": 2},
            "results": [
                {
                    "candidate": {"cash_shift": 0.0, "turnover_scale": 1.0, "entry_delta_shift": 0.0},
                    "score": 0.1,
                    "metrics_basic": {"total_return": 0.01, "max_drawdown": -0.02, "trade_count": 2},
                    "execution_diagnostics": {"cash_utilization": {"avg_cash_ratio": 0.2, "avg_invested_ratio": 0.8}},
                    "turnover_ratio": 0.1,
                },
                {
                    "candidate": {"cash_shift": 0.05, "turnover_scale": 1.2, "entry_delta_shift": 0.03},
                    "score": 0.2,
                    "metrics_basic": {"total_return": 0.03, "max_drawdown": -0.01, "trade_count": 3},
                    "execution_diagnostics": {"cash_utilization": {"avg_cash_ratio": 0.1, "avg_invested_ratio": 0.9}},
                    "turnover_ratio": 0.2,
                },
            ],
            "best": {
                "candidate": {"cash_shift": 0.05, "turnover_scale": 1.2, "entry_delta_shift": 0.03},
                "score": 0.2,
                "metrics_basic": {"total_return": 0.03, "max_drawdown": -0.01, "trade_count": 3},
                "execution_diagnostics": {"cash_utilization": {"avg_cash_ratio": 0.1, "avg_invested_ratio": 0.9}},
                "turnover_ratio": 0.2,
            },
        },
    )

    out = svc.generate_trading_policy_tuning_batch_report(
        plan_root="reports/position_sizing_mode_compare/plans_b",
        window_ends_file=str(window_ends_file),
        horizon_trading_days=60,
        print_json=False,
    )

    assert out.get("status") == "ok"
    stdout = capsys.readouterr().out
    assert "trading_policy_tuning_batch_done" in stdout
    assert "n=1/1" in stdout


def test_trading_policy_tuning_batch_print_json_writes_stdout(tmp_path, monkeypatch, capsys) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as eval_svc
    from zservices.trading import trading_policy_tuning_batch_service as svc

    monkeypatch.chdir(tmp_path)
    window_ends_file = tmp_path / "window_ends.txt"
    window_ends_file.write_text("2026-03-07\n", encoding="utf-8")

    monkeypatch.setattr(
        eval_svc,
        "generate_trading_policy_tuning_report",
        lambda **_kwargs: {
            "status": "ok",
            "inputs": {"window_start": "2026-01-01"},
            "summary": {"candidate_count": 1},
            "results": [
                {
                    "candidate": {"cash_shift": 0.0, "turnover_scale": 1.0, "entry_delta_shift": 0.0},
                    "score": 0.1,
                    "metrics_basic": {"total_return": 0.01, "max_drawdown": -0.02, "trade_count": 2},
                    "execution_diagnostics": {"cash_utilization": {"avg_cash_ratio": 0.2, "avg_invested_ratio": 0.8}},
                    "turnover_ratio": 0.1,
                }
            ],
            "best": {
                "candidate": {"cash_shift": 0.0, "turnover_scale": 1.0, "entry_delta_shift": 0.0},
                "score": 0.1,
                "metrics_basic": {"total_return": 0.01, "max_drawdown": -0.02, "trade_count": 2},
                "execution_diagnostics": {"cash_utilization": {"avg_cash_ratio": 0.2, "avg_invested_ratio": 0.8}},
                "turnover_ratio": 0.1,
            },
        },
    )

    out = svc.generate_trading_policy_tuning_batch_report(
        plan_root="reports/position_sizing_mode_compare/plans_b",
        window_ends_file=str(window_ends_file),
        horizon_trading_days=60,
        print_json=True,
    )

    assert out.get("status") == "ok"
    stdout = capsys.readouterr().out
    assert '"status": "ok"' in stdout
    assert '"batch_id":' in stdout
