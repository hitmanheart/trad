"""
文件路径：tests/unit/zservices/test_max_position_size_offline_compare_service.py
文件名：test_max_position_size_offline_compare_service.py
文件职责：验证单票仓位上限离线对照服务的正式根护栏，避免研究计划误写正式目录。
"""

from __future__ import annotations

from argparse import Namespace


def test_max_position_size_offline_compare_rejects_formal_trading_plan_root(tmp_path, monkeypatch) -> None:
    from zservices.trading import max_position_size_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        svc,
        "get_calendar_service",
        lambda: (_ for _ in ()).throw(AssertionError("must reject before calendar")),
    )

    out = svc.generate_max_position_size_offline_compare_report(
        window_end="2026-03-06",
        plan_root_prefix="reports/trader_plans",
        print_json=False,
    )

    assert out.get("status") == "error"
    assert out.get("reason") == "max_position_size_compare_plan_root_prefix_points_to_formal_root"
    error = out.get("error") or {}
    assert error.get("parameter") == "plan_root_prefix"
    assert error.get("protected_root") == "formal_trading_plan_root"
    assert not (tmp_path / "reports" / "trader_plans").exists()


def test_max_position_size_offline_compare_rejects_formal_accounting_root_child(tmp_path, monkeypatch) -> None:
    from zservices.trading import max_position_size_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        svc,
        "get_calendar_service",
        lambda: (_ for _ in ()).throw(AssertionError("must reject before calendar")),
    )

    out = svc.generate_max_position_size_offline_compare_report(
        window_end="2026-03-06",
        plan_root_prefix="runtime_data/accounting/max_position_size_compare",
        print_json=False,
    )

    assert out.get("status") == "error"
    assert out.get("reason") == "max_position_size_compare_plan_root_prefix_points_to_formal_root"
    error = out.get("error") or {}
    assert error.get("parameter") == "plan_root_prefix"
    assert error.get("protected_root") == "formal_accounting_root"
    assert not (tmp_path / "runtime_data" / "accounting").exists()


def test_max_position_size_offline_compare_marks_null_metrics_invalid(tmp_path, monkeypatch) -> None:
    from zservices.trading import max_position_size_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        svc,
        "_load_or_build_offline_eval_report",
        lambda **_kwargs: {
            "results": {
                "default__30": {
                    "candidate": {
                        "metrics": {
                            "success": False,
                            "total_return": None,
                            "max_drawdown": None,
                            "trade_count": None,
                        }
                    },
                    "plan_coverage_ratio": 1.0,
                    "plan_missing_days_count": 0,
                }
            }
        },
    )

    args = Namespace(
        eval_horizon_trading_days=30,
        overwrite_plans=False,
        max_trade_fraction_per_day=0.5,
        snapshot_root="runtime_data/stock_selection_history",
        plan_root_prefix="reports/max_position_size_compare",
        position_sizing_mode_requested="auto",
        apply_mode="enforce",
        require_evidence=False,
    )
    out = svc._run_one(
        args=args,
        window_end="2026-03-31",
        fp_sha12="abc123",
        fp_obj={},
        cal_svc=None,
        preflight={
            "calibration": {"ready_for_governed_enforce": False},
            "posterior": {"ready_for_governed_enforce": True},
        },
        position_sizes=[0.10, 0.15],
        off_eval_cache_keys={"0.1": {}, "0.15": {}},
        window_days_override=["2026-03-30", "2026-03-31"],
        skip_plan_generation=True,
    )

    assert out.get("status") == "invalid_no_effective_trades"
    reason_metrics = out.get("reason_metrics") or {}
    assert reason_metrics.get("effective_position_size_count") == 0
    assert reason_metrics.get("required_position_size_count") == 2
    assert reason_metrics.get("all_position_sizes_effective") is False
    summary = ((out.get("metrics") or {}).get("effective_sample_summary") or {})
    assert summary.get("all_position_sizes_effective") is False


def test_max_position_size_batch_summary_excludes_invalid_windows_from_rankings() -> None:
    from zservices.trading import max_position_size_offline_compare_service as svc

    invalid = {
        "status": "invalid_no_effective_trades",
        "reason_metrics": {"all_position_sizes_effective": False},
        "metrics": {
            "by_position_size": {
                "0.1": {"success": False, "total_return": None, "max_drawdown": None, "trade_count": None},
                "0.15": {"success": False, "total_return": None, "max_drawdown": None, "trade_count": None},
            }
        },
    }
    valid = {
        "status": "ok",
        "reason_metrics": {"all_position_sizes_effective": True, "best_total_return_position_size": "0.15"},
        "metrics": {
            "by_position_size": {
                "0.1": {
                    "success": True,
                    "total_return": 0.01,
                    "max_drawdown": 0.03,
                    "sharpe_ratio": 0.5,
                    "trade_count": 2,
                    "turnover": 0.1,
                    "delta_vs_baseline": {"total_return": 0.0, "max_drawdown": 0.0, "trade_count": 0.0, "turnover": 0.0},
                },
                "0.15": {
                    "success": True,
                    "total_return": 0.02,
                    "max_drawdown": 0.04,
                    "sharpe_ratio": 0.7,
                    "trade_count": 2,
                    "turnover": 0.12,
                    "delta_vs_baseline": {"total_return": 0.01, "max_drawdown": 0.01, "trade_count": 0.0, "turnover": 0.02},
                },
            }
        },
    }

    out = svc._build_batch_summary(reports=[invalid, valid], baseline_label="0.1", position_sizes=[0.10, 0.15])

    assert out.get("n_reports") == 2
    assert out.get("effective_report_count") == 1
    assert out.get("invalid_report_count") == 1
    assert out["effective_sample_gate"]["can_rank_position_sizes"] is True
    assert out["by_position_size"]["0.1"]["n_windows"] == 1
    assert out["by_position_size"]["0.15"]["avg_total_return"] == 0.02


def test_max_position_size_plan_generation_uses_account_snapshot(tmp_path, monkeypatch) -> None:
    from zservices.trading import max_position_size_offline_compare_service as svc

    snapshot_root = tmp_path / "stock_selection_history"
    snapshot_root.mkdir()
    (snapshot_root / "2026-05-08_stock_selection_by_trader.json").write_text(
        '{"stock_selection_by_trader":{"stable":{"selected_symbols":["000001.SZ"],"scores":[0.9]}}}\n',
        encoding="utf-8",
    )
    account_root = tmp_path / "accounting"
    hist = account_root / "account_snapshot_history"
    hist.mkdir(parents=True)
    (hist / "2026-05-08_account_snapshot.json").write_text(
        '{"status":"ok","as_of_date":"2026-05-08","cash":12345.0,"current_portfolio_value":12345.0,"positions":{}}\n',
        encoding="utf-8",
    )

    seen: dict[str, object] = {}

    def _fake_generate(**kwargs):
        seen["account_config"] = kwargs.get("account_config")

    monkeypatch.setattr(svc, "generate_trading_plan_for_date", _fake_generate)

    cfg = svc._build_trading_plan_generation_config_with_overrides(max_position_size=0.1)  # noqa: SLF001
    svc._generate_plan_root_for_days(  # noqa: SLF001
        snapshot_root=snapshot_root,
        plan_root=tmp_path / "plans",
        days_to_build=["2026-05-08"],
        cfg=cfg,
        overwrite=True,
        position_sizing_mode_requested="auto",
        apply_mode="enforce",
        rebalance_scheduler_mode_requested="static_urgency_v1",
        rebalance_scheduler_apply_mode_requested="enforce",
        rebalance_scheduler_max_trade_fraction_per_day=0.5,
        account_snapshot_root=account_root,
    )

    account_config = seen.get("account_config")
    assert isinstance(account_config, dict)
    assert account_config.get("available_cash") == 12345.0
    assert account_config.get("source") == f"isolated_account_snapshot_root({hist.as_posix()})"
