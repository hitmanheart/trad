"""
文件路径：tests/unit/zservices/test_position_sizing_mode_offline_compare_service.py
文件名：test_position_sizing_mode_offline_compare_service.py
文件职责：验证 PositionSizing 模式离线对照服务的正式根护栏，避免研究计划误写正式目录。
"""

from __future__ import annotations

import argparse
import logging


def test_position_sizing_mode_compare_single_window_summary_writes_stdout(tmp_path, monkeypatch, capsys) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    class _Calendar:
        def get_trading_days(self, start_date, end_date):  # noqa: ANN001
            class _Result:
                trading_days = ["2026-03-31"]

            return _Result()

    def _fake_offline_eval_report(*, cache_key, plan_root, window_end, hz):  # noqa: ANN001
        return {
            "results": {
                f"default__{int(hz)}": {
                    "candidate": {
                        "metrics": {
                            "success": True,
                            "reason": "ok",
                            "total_return": 0.01 if str(plan_root).endswith("plans_a") else 0.02,
                            "max_drawdown": -0.01,
                            "trade_count": 3,
                        }
                    },
                    "plan_coverage_ratio": 1.0,
                    "universe_size": 2,
                    "window_start": "2026-03-31",
                    "window_end": str(window_end),
                    "plan_missing_days_count": 0,
                }
            }
        }

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "_build_trading_plan_generation_config_with_overrides", lambda **_kwargs: object())
    monkeypatch.setattr(svc, "_load_or_build_offline_eval_report", _fake_offline_eval_report)

    out = svc.generate_position_sizing_mode_offline_compare_report(
        window_end="2026-03-31",
        eval_horizon_trading_days=1,
        plan_root_a="reports/position_sizing_mode_compare/plans_a",
        plan_root_b="reports/position_sizing_mode_compare/plans_b",
        skip_plan_generation=True,
        print_json=False,
    )

    assert out.get("status") == "ok"
    stdout = capsys.readouterr().out
    assert "position_sizing_mode_compare_done" in stdout
    assert "window_end=2026-03-31" in stdout


def test_position_sizing_mode_compare_print_json_writes_stdout(tmp_path, monkeypatch, capsys) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    class _Calendar:
        def get_trading_days(self, start_date, end_date):  # noqa: ANN001
            class _Result:
                trading_days = ["2026-03-31"]

            return _Result()

    def _fake_offline_eval_report(*, cache_key, plan_root, window_end, hz):  # noqa: ANN001
        return {
            "results": {
                f"default__{int(hz)}": {
                    "candidate": {
                        "metrics": {
                            "success": True,
                            "reason": "ok",
                            "total_return": 0.01 if str(plan_root).endswith("plans_a") else 0.02,
                            "max_drawdown": -0.01,
                            "trade_count": 3,
                        }
                    },
                    "plan_coverage_ratio": 1.0,
                    "universe_size": 2,
                    "window_start": "2026-03-31",
                    "window_end": str(window_end),
                    "plan_missing_days_count": 0,
                }
            }
        }

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "_build_trading_plan_generation_config_with_overrides", lambda **_kwargs: object())
    monkeypatch.setattr(svc, "_load_or_build_offline_eval_report", _fake_offline_eval_report)

    out = svc.generate_position_sizing_mode_offline_compare_report(
        window_end="2026-03-31",
        eval_horizon_trading_days=1,
        plan_root_a="reports/position_sizing_mode_compare/plans_a",
        plan_root_b="reports/position_sizing_mode_compare/plans_b",
        skip_plan_generation=True,
        print_json=True,
    )

    assert out.get("status") == "ok"
    stdout = capsys.readouterr().out
    assert '"status": "ok"' in stdout
    assert '"window_end": "2026-03-31"' in stdout


def test_position_sizing_mode_compare_quiets_noisy_io_debug_logs(monkeypatch) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    logger = logging.getLogger("trad_data.sources.local.local_loader")
    old_level = logger.level
    try:
        monkeypatch.delenv("POSITION_SIZING_MODE_COMPARE_VERBOSE_IO_LOGS", raising=False)
        logger.setLevel(logging.DEBUG)

        svc._quiet_noisy_compare_loggers()  # noqa: SLF001

        assert logger.level == logging.WARNING
    finally:
        logger.setLevel(old_level)


def test_position_sizing_mode_compare_can_keep_verbose_io_logs(monkeypatch) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    logger = logging.getLogger("trad_data.sources.local.local_loader")
    old_level = logger.level
    try:
        monkeypatch.setenv("POSITION_SIZING_MODE_COMPARE_VERBOSE_IO_LOGS", "1")
        logger.setLevel(logging.DEBUG)

        svc._quiet_noisy_compare_loggers()  # noqa: SLF001

        assert logger.level == logging.DEBUG
    finally:
        logger.setLevel(old_level)


def test_position_sizing_mode_compare_default_plan_inputs_merge_by_trader_snapshot(tmp_path) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    snapshot_root = tmp_path / "runtime_data" / "stock_selection_history"
    snapshot_root.mkdir(parents=True)
    snap = snapshot_root / "2026-03-06_stock_selection_by_trader.json"
    svc._safe_write_json(  # noqa: SLF001
        snap,
        {
            "selected_symbols": [],
            "stock_selection_by_trader": {
                "stable": {"selected_symbols": ["000001.SZ", "000002.SZ"]},
                "trend": {"selected_symbols": ["000002.SZ", "600000.SH"]},
            },
        },
    )

    out = svc._build_compare_default_plan_inputs(snapshot_root=snapshot_root, day="2026-03-06")  # noqa: SLF001

    cp = ((out.get("default") or {}).get("candidate_pool") or {})
    assert cp.get("count") == 3
    assert cp.get("preview") == ["000001.SZ", "000002.SZ", "600000.SH"]
    paths = cp.get("stock_selection_snapshot_paths") or {}
    assert paths.get("runtime_history", "").endswith("2026-03-06_stock_selection_by_trader.json")


def test_position_sizing_mode_compare_fair_replay_reprices_b_from_a_plan(tmp_path, monkeypatch) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

    monkeypatch.chdir(tmp_path)

    source_plan = {
        "plan_metadata": {"as_of_date": "2026-03-06"},
        "signals": [
            {
                "symbol": "000001.SZ",
                "target_position": 0.04,
                "policy_original_target_position": 0.08,
                "policy_entry_score": 0.9,
            }
        ],
        "trading_plan": {"orders": [{"symbol": "000001.SZ"}], "status": "ready"},
        "diagnostics": {
            "position_sizing_preview": {
                "status": "success",
                "annualized_volatility_by_symbol": {"000001.SZ": 0.2},
            },
            "position_sizing": {
                "per_symbol": {
                    "000001.SZ": {
                        "base_target_position": 0.08,
                        "final_target_position": 0.04,
                        "volatility_annualized": 0.2,
                    }
                }
            },
        },
    }
    source_path = tmp_path / "plans_a" / "2026-03-06" / "trading_plan_default.json"
    svc._safe_write_json(source_path, source_plan)  # noqa: SLF001

    def _fake_apply_position_sizing_to_signals(**kwargs):  # noqa: ANN001
        signals = kwargs["signals"]
        assert signals["000001.SZ"]["target_position"] == 0.08
        assert (kwargs["calibration_evidence"] or {}).get("diagnostics", {}).get("ready_for_governed_enforce") is True
        row = dict(signals["000001.SZ"])
        row["target_position"] = 0.02
        return {"000001.SZ": row}, {
            "mode_requested": kwargs["mode_requested"],
            "mode_effective": kwargs["mode_requested"],
            "apply_mode_requested": kwargs["apply_mode_requested"],
            "apply_mode_effective": kwargs["apply_mode_requested"],
            "status": "success",
            "reason": "unit_test",
            "per_symbol": {"000001.SZ": {"base_target_position": 0.08, "final_target_position": 0.02}},
        }

    def _fake_build_executable_orders_from_signals(**kwargs):  # noqa: ANN001
        assert kwargs["signals"]["000001.SZ"]["target_position"] == 0.02
        return (
            [{"symbol": "000001.SZ", "action": "buy", "value": 200.0}],
            {"status": "success", "reason": "", "order_count": 1},
        )

    monkeypatch.setattr(svc, "_apply_position_sizing_to_signals", _fake_apply_position_sizing_to_signals)
    monkeypatch.setattr(svc, "_build_executable_orders_from_signals", _fake_build_executable_orders_from_signals)

    target_path = tmp_path / "plans_b" / "2026-03-06" / "trading_plan_default.json"
    svc._write_fair_replay_position_sizing_plan(  # noqa: SLF001
        source_plan_path=source_path,
        target_plan_path=target_path,
        mode="bayes_kelly_sizing_overlay_v0",
        apply_mode="enforce",
        cfg=TradingPlanGenerationConfig(),
        overwrite=False,
        calibration_evidence={"diagnostics": {"ready_for_governed_enforce": True}},
    )

    out = svc._try_read_json(target_path)  # noqa: SLF001
    assert out is not None
    assert (out.get("signals") or [])[0]["symbol"] == "000001.SZ"
    assert (out.get("signals") or [])[0]["target_position"] == 0.02
    diag = out.get("diagnostics") or {}
    assert (diag.get("position_sizing") or {}).get("mode_effective") == "bayes_kelly_sizing_overlay_v0"
    fair = diag.get("position_sizing_compare_fair_replay") or {}
    assert fair.get("claim_boundary") == "same_trader_signals_position_sizing_and_orders_recomputed_v2"
    assert fair.get("orders_rebuilt") is True
    assert fair.get("order_count") == 1
    assert ((diag.get("executable_orders") or {}).get("order_count")) == 1
    assert ((out.get("trading_plan") or {}).get("orders") or []) == [{"symbol": "000001.SZ", "action": "buy", "value": 200.0}]
    assert ((out.get("trading_plan") or {}).get("status")) == "position_sizing_compare_replayed_orders"


def test_position_sizing_mode_compare_baseline_signals_adapt_archive_learning_intent() -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    out = svc._baseline_signals_for_position_sizing(  # noqa: SLF001
        {
            "signals": [
                {
                    "symbol": "000001.SZ",
                    "target_position": 0.05,
                    "policy_original_target_position": 0.40,
                }
            ],
            "diagnostics": {
                "position_sizing": {
                    "per_symbol": {
                        "000001.SZ": {
                            "base_target_position": 0.40,
                            "final_target_position": 0.15,
                        }
                    }
                }
            },
        }
    )

    row = out["000001.SZ"]
    assert row["target_position"] == 0.40
    assert row["local_intended_target_position_before_position_sizing"] == 0.40
    assert row["local_intended_target_position_semantic"] == "position_sizing_compare_archive_replay_local_intent"
    assert row["local_intended_target_position_role"] == "local_intent_for_position_sizing_rebalance_scheduler_h3"
    assert row["local_intended_target_position_source"] == "position_sizing_mode_offline_compare_fair_replay_adapter"


def test_position_sizing_compare_builds_paper_evidence_bridge(tmp_path, monkeypatch) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)
    p = tmp_path / "runtime_data" / "score_return_calibration_last.json"
    p.parent.mkdir(parents=True)
    p.write_text(
        """
{
  "diagnostics": {
    "ready_for_governed_enforce": false,
    "ready_for_paper_enforce": true,
    "reason": "too_few_total_samples",
    "paper_ready_horizons": [5],
    "paper_samples_by_horizon": {"5": 98, "20": 57, "60": 0}
  }
}
""".strip(),
        encoding="utf-8",
    )

    out = svc._calibration_evidence_for_offline_compare()  # noqa: SLF001

    diag = (out or {}).get("diagnostics") or {}
    assert diag.get("ready_for_governed_enforce") is True
    assert diag.get("ready_horizons") == [5]
    assert diag.get("samples_by_horizon") == {"5": 98, "20": 57, "60": 0}
    bridge = diag.get("offline_compare_paper_evidence_bridge") or {}
    assert bridge.get("claim_boundary") == "offline_compare_only_not_governed_enforce"


def test_position_sizing_mode_compare_builds_account_config_from_isolated_snapshot_root(tmp_path) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    root = tmp_path / "sandbox" / "accounting" / "account_snapshot_history"
    root.mkdir(parents=True)
    svc._safe_write_json(  # noqa: SLF001
        root / "2025-02-27_account_snapshot.json",
        {
            "as_of_date": "2025-02-27",
            "timezone": "Asia/Shanghai",
            "status": "ok",
            "cash": 12345.0,
            "positions": {"000001.SZ": {"shares": 100}},
            "current_portfolio_value": 23456.0,
            "peak_portfolio_value": 25000.0,
            "day_start_portfolio_value": 23000.0,
            "intraday_peak_portfolio_value": 23600.0,
            "seat_ownership_summary": {"seat_count": 1},
        },
    )

    out = svc._try_build_compare_account_config(  # noqa: SLF001
        day="2025-02-27",
        account_snapshot_root=root.parent,
    )

    assert out.get("as_of_date") == "2025-02-27"
    assert out.get("total_value") == 23456.0
    assert out.get("available_cash") == 12345.0
    assert out.get("positions") == {"000001.SZ": {"shares": 100}}
    assert str(out.get("source") or "").startswith("isolated_account_snapshot_root(")
    assert (out.get("seat_ledger") or {}).get("summary") == {"seat_count": 1}


def test_position_sizing_mode_compare_rejects_empty_isolated_account_snapshot(tmp_path) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    root = tmp_path / "sandbox" / "accounting" / "account_snapshot_history"
    root.mkdir(parents=True)
    svc._safe_write_json(  # noqa: SLF001
        root / "2025-02-27_account_snapshot.json",
        {
            "as_of_date": "2025-02-27",
            "timezone": "Asia/Shanghai",
            "status": "ok",
            "cash": 0.0,
            "positions": {},
            "current_portfolio_value": 0.0,
        },
    )

    out = svc._try_build_compare_account_config(  # noqa: SLF001
        day="2025-02-27",
        account_snapshot_root=root.parent,
    )

    assert out == {}


def test_position_sizing_mode_compare_fingerprint_marks_fair_replay_contract() -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    args = argparse.Namespace(
        eval_horizon_trading_days=20,
        snapshot_root="runtime_data/stock_selection_history",
        account_snapshot_root="runtime_data/held_action_replay_sandboxes/demo/accounting",
        plan_root_a="reports/position_sizing_mode_compare/plans_a",
        plan_root_b="reports/position_sizing_mode_compare/plans_b",
        mode_a="bayes_kelly",
        mode_b="bayes_kelly_sizing_overlay_v0",
        apply_mode="enforce",
        max_trade_fraction_per_day=0.5,
        require_evidence=False,
        skip_plan_generation=False,
    )

    _sha, fp = svc._inputs_fingerprint_sha1_12(args=args)  # noqa: SLF001

    assert fp["compare_fairness_contract"] == "same_trader_signals_position_sizing_and_orders_recomputed_v2"
    assert fp["fair_replay_b_from_a"] is True
    assert fp["account_snapshot_root"] == "runtime_data/held_action_replay_sandboxes/demo/accounting"


def test_position_sizing_mode_offline_compare_rejects_formal_trading_plan_root(tmp_path, monkeypatch) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        svc,
        "get_calendar_service",
        lambda: (_ for _ in ()).throw(AssertionError("must reject before calendar")),
    )

    out = svc.generate_position_sizing_mode_offline_compare_report(
        window_end="2026-03-06",
        plan_root_a="reports/trader_plans",
        plan_root_b="reports/position_sizing_mode_compare/plans_b",
        print_json=False,
    )

    assert out.get("status") == "error"
    assert out.get("reason") == "position_sizing_mode_compare_plan_root_points_to_formal_root"
    error = out.get("error") or {}
    assert error.get("parameter") == "plan_root_a"
    assert error.get("protected_root") == "formal_trading_plan_root"
    assert not (tmp_path / "reports" / "trader_plans").exists()


def test_position_sizing_mode_offline_compare_rejects_formal_accounting_root_child(
    tmp_path,
    monkeypatch,
) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        svc,
        "get_calendar_service",
        lambda: (_ for _ in ()).throw(AssertionError("must reject before calendar")),
    )

    out = svc.generate_position_sizing_mode_offline_compare_report(
        window_end="2026-03-06",
        plan_root_a="reports/position_sizing_mode_compare/plans_a",
        plan_root_b="runtime_data/accounting/position_sizing_mode_compare",
        print_json=False,
    )

    assert out.get("status") == "error"
    assert out.get("reason") == "position_sizing_mode_compare_plan_root_points_to_formal_root"
    error = out.get("error") or {}
    assert error.get("parameter") == "plan_root_b"
    assert error.get("protected_root") == "formal_accounting_root"
    assert not (tmp_path / "runtime_data" / "accounting").exists()


def test_position_sizing_mode_offline_compare_blocks_large_overwrite_rebuild(
    tmp_path,
    monkeypatch,
) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)

    class _Calendar:
        def get_trading_days(self, start_date, end_date):  # noqa: ANN001
            class _Result:
                trading_days = ["2026-03-04", "2026-03-05", "2026-03-06"]

            return _Result()

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "_build_trading_plan_generation_config_with_overrides", lambda **_kwargs: object())

    snapshot_root = tmp_path / "runtime_data" / "stock_selection_history"
    snapshot_root.mkdir(parents=True)
    for day in ["2026-03-04", "2026-03-05", "2026-03-06"]:
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")

    try:
        svc.generate_position_sizing_mode_offline_compare_report(
            window_end="2026-03-06",
            eval_horizon_trading_days=3,
            snapshot_root=str(snapshot_root),
            plan_root_a="reports/position_sizing_mode_compare/plans_a",
            plan_root_b="reports/position_sizing_mode_compare/plans_b",
            overwrite_plans=True,
            max_plan_build_count=1,
            print_json=False,
        )
    except RuntimeError as exc:
        assert "position_sizing_mode_compare_plan_rebuild_too_heavy" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected heavy rebuild guard to fail fast")


def test_position_sizing_mode_offline_compare_skip_plan_generation_reuses_existing_plans(
    tmp_path,
    monkeypatch,
) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)

    class _Calendar:
        def get_trading_days(self, start_date, end_date):  # noqa: ANN001
            class _Result:
                trading_days = ["2026-03-04", "2026-03-05", "2026-03-06"]

            return _Result()

    def _fake_offline_eval_report(*, cache_key, plan_root, window_end, hz):  # noqa: ANN001
        return {
            "results": {
                f"default__{int(hz)}": {
                    "candidate": {
                        "metrics": {
                            "success": True,
                            "reason": "ok",
                            "total_return": 0.01 if str(plan_root).endswith("plans_a") else 0.02,
                            "max_drawdown": -0.01,
                            "trade_count": 3,
                        }
                    },
                    "plan_coverage_ratio": 1.0,
                    "universe_size": 2,
                    "window_start": "2026-03-04",
                    "window_end": str(window_end),
                    "plan_missing_days_count": 0,
                }
            }
        }

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "_build_trading_plan_generation_config_with_overrides", lambda **_kwargs: object())
    monkeypatch.setattr(
        svc,
        "generate_trading_plan_for_date",
        lambda **_kwargs: (_ for _ in ()).throw(AssertionError("must not generate plans when skipped")),
    )
    monkeypatch.setattr(svc, "_load_or_build_offline_eval_report", _fake_offline_eval_report)

    out = svc.generate_position_sizing_mode_offline_compare_report(
        window_end="2026-03-06",
        eval_horizon_trading_days=3,
        plan_root_a="reports/position_sizing_mode_compare/plans_a",
        plan_root_b="reports/position_sizing_mode_compare/plans_b",
        skip_plan_generation=True,
        print_json=False,
    )

    assert out.get("status") == "ok"
    assert (out.get("inputs") or {}).get("skip_plan_generation") is True
    cost = (out.get("inputs") or {}).get("plan_generation_cost") or {}
    assert cost.get("guard_status") == "skipped_plan_generation"
    assert cost.get("skip_plan_generation") is True
    assert ((out.get("metrics") or {}).get("delta") or {}).get("total_return") == 0.01
    assert ((out.get("metrics") or {}).get("a") or {}).get("reason") == "ok"
    assert ((out.get("metrics") or {}).get("a") or {}).get("universe_size") == 2
    assert ((out.get("usage_contract") or {}).get("result_usage_scope")) == "historical_attribution_only"
    assert ((out.get("usage_contract") or {}).get("current_promote_guidance")) == "not_valid_for_current_promote_without_formal_current_pair"


def test_position_sizing_mode_batch_prebuild_fair_replay_uses_compare_evidence(
    tmp_path,
    monkeypatch,
) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

    monkeypatch.chdir(tmp_path)

    class _Calendar:
        def get_trading_days(self, start_date, end_date):  # noqa: ANN001
            class _Result:
                trading_days = ["2026-03-04", "2026-03-05", "2026-03-06"]

            return _Result()

    def _fake_generate_plan(**kwargs):  # noqa: ANN001
        out = tmp_path / str(kwargs["output_dir"]) / "trading_plan_default.json"
        svc._safe_write_json(out, {"plan_metadata": {"as_of_date": kwargs["as_of_date"]}, "signals": []})  # noqa: SLF001

    def _fake_fair_replay(**kwargs):  # noqa: ANN001
        assert kwargs["calibration_evidence"] == {"diagnostics": {"ready_for_governed_enforce": True}}
        svc._safe_write_json(kwargs["target_plan_path"], {"diagnostics": {"position_sizing_compare_fair_replay": {}}})  # noqa: SLF001

    def _fake_offline_eval_report(*, cache_key, plan_root, window_end, hz):  # noqa: ANN001
        return {
            "results": {
                f"default__{int(hz)}": {
                    "candidate": {
                        "metrics": {
                            "success": True,
                            "reason": "ok",
                            "total_return": 0.01 if str(plan_root).endswith("plans_a") else 0.02,
                            "max_drawdown": -0.01,
                            "trade_count": 3,
                        }
                    },
                    "plan_coverage_ratio": 1.0,
                    "universe_size": 2,
                    "window_start": "2026-03-04",
                    "window_end": str(window_end),
                    "plan_missing_days_count": 0,
                }
            }
        }

    snapshot_root = tmp_path / "runtime_data" / "stock_selection_history"
    snapshot_root.mkdir(parents=True)
    for day in ["2026-03-04", "2026-03-05", "2026-03-06"]:
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(
        svc,
        "_build_trading_plan_generation_config_with_overrides",
        lambda **_kwargs: TradingPlanGenerationConfig(),
    )
    monkeypatch.setattr(svc, "generate_trading_plan_for_date", _fake_generate_plan)
    monkeypatch.setattr(svc, "_write_fair_replay_position_sizing_plan", _fake_fair_replay)
    monkeypatch.setattr(svc, "_load_or_build_offline_eval_report", _fake_offline_eval_report)
    monkeypatch.setattr(
        svc,
        "_calibration_evidence_for_offline_compare",
        lambda: {"diagnostics": {"ready_for_governed_enforce": True}},
    )

    out = svc.generate_position_sizing_mode_offline_compare_report(
        window_ends="2026-03-06,2026-03-05",
        eval_horizon_trading_days=2,
        snapshot_root=str(snapshot_root),
        plan_root_a="reports/position_sizing_mode_compare/plans_a",
        plan_root_b="reports/position_sizing_mode_compare/plans_b",
        print_json=False,
    )

    assert out.get("status") == "ok"
    assert len(out.get("items") or []) == 2
    assert ((out.get("items") or [])[0] or {}).get("reason_a") == "ok"
    assert ((out.get("items") or [])[0] or {}).get("universe_size_a") == 2
    assert (tmp_path / "reports" / "position_sizing_mode_compare" / "plans_b" / "2026-03-06" / "trading_plan_default.json").exists()


def test_position_sizing_mode_offline_compare_skip_plan_generation_rejects_overwrite(
    tmp_path,
    monkeypatch,
) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(svc, "get_calendar_service", lambda: object())
    monkeypatch.setattr(svc, "_build_trading_plan_generation_config_with_overrides", lambda **_kwargs: object())

    try:
        svc.generate_position_sizing_mode_offline_compare_report(
            window_end="2026-03-06",
            plan_root_a="reports/position_sizing_mode_compare/plans_a",
            plan_root_b="reports/position_sizing_mode_compare/plans_b",
            overwrite_plans=True,
            skip_plan_generation=True,
            print_json=False,
        )
    except RuntimeError as exc:
        assert "skip_plan_generation_conflicts_with_overwrite_plans" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected skip/overwrite conflict to fail fast")
