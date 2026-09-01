"""
文件路径：tests/unit/zservices/test_phase0_offline_compare_service.py
文件名：test_phase0_offline_compare_service.py
文件职责：验证 Phase0 离线对照服务的正式根护栏，避免研究计划误写正式目录。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest


@dataclass(frozen=True)
class _CalendarResult:
    trading_days: list[str]


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_text_values(value: object) -> list[str]:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return [item for item in value if isinstance(item, str)]


def test_phase0_compare_resolves_legacy_side_defaults() -> None:
    from zservices.trading import phase0_offline_compare_service as svc

    off = svc.resolve_side_config(
        side="off",
        position_sizing_mode=None,
        position_sizing_apply_mode=None,
        rebalance_scheduler_mode=None,
        rebalance_scheduler_apply_mode=None,
    )
    on = svc.resolve_side_config(
        side="on",
        position_sizing_mode=None,
        position_sizing_apply_mode=None,
        rebalance_scheduler_mode=None,
        rebalance_scheduler_apply_mode=None,
    )

    assert off == {
        "position_sizing_mode_requested": "off",
        "position_sizing_apply_mode_requested": "shadow",
        "rebalance_scheduler_mode_requested": "off",
        "rebalance_scheduler_apply_mode_requested": "shadow",
    }
    assert on == {
        "position_sizing_mode_requested": "kelly_cap_only",
        "position_sizing_apply_mode_requested": "enforce",
        "rebalance_scheduler_mode_requested": "static_urgency_v1",
        "rebalance_scheduler_apply_mode_requested": "enforce",
    }


def test_phase0_compare_resolves_rebalance_scheduler_ab_overrides() -> None:
    from zservices.trading import phase0_offline_compare_service as svc

    out = svc.resolve_side_config(
        side="on",
        position_sizing_mode="market_regime_position_overlay_v1",
        position_sizing_apply_mode="enforce",
        rebalance_scheduler_mode="learning_intent_successor_v1",
        rebalance_scheduler_apply_mode="enforce",
    )

    assert out["position_sizing_mode_requested"] == "market_regime_position_overlay_v1"
    assert out["position_sizing_apply_mode_requested"] == "enforce"
    assert out["rebalance_scheduler_mode_requested"] == "learning_intent_successor_v1"
    assert out["rebalance_scheduler_apply_mode_requested"] == "enforce"


def test_phase0_compare_gross_exposure_requires_a_strict_single_variable_boundary() -> None:
    from zservices.trading import phase0_offline_compare_service as svc

    fixed_side = svc.resolve_side_config(
        side="on",
        position_sizing_mode="market_regime_position_overlay_v1",
        position_sizing_apply_mode="enforce",
        rebalance_scheduler_mode="static_urgency_v1",
        rebalance_scheduler_apply_mode="enforce",
    )
    out = svc.resolve_gross_exposure_compare(
        target_gross_exposure_off=0.65,
        target_gross_exposure_on=0.85,
        side_cfg_off=fixed_side,
        side_cfg_on=fixed_side,
        default_target_gross_exposure=0.9,
    )

    assert out["comparison_scope"] == "target_gross_exposure_only"
    assert out["target_gross_exposure_off"] == 0.65
    assert out["target_gross_exposure_on"] == 0.85

    with pytest.raises(ValueError, match="identical_phase0_side_configs"):
        svc.resolve_gross_exposure_compare(
            target_gross_exposure_off=0.65,
            target_gross_exposure_on=0.85,
            side_cfg_off=fixed_side,
            side_cfg_on={**fixed_side, "rebalance_scheduler_mode_requested": "off"},
            default_target_gross_exposure=0.9,
        )


def test_phase0_compare_extracts_execution_cost_metrics() -> None:
    from zservices.trading import phase0_offline_compare_service as svc

    rep = {
        "results": {
            "default__20": {
                "candidate": {
                    "metrics": {
                        "success": True,
                        "total_return": 0.12,
                        "max_drawdown": -0.03,
                        "trade_count": 7,
                    },
                    "execution_diagnostics": {
                        "trade_days": 3,
                        "idle_days": 17,
                        "cost": {
                            "turnover": 12345.0,
                            "fees_total": 8.8,
                            "slippage_cost_abs": 2.2,
                        },
                        "cash_utilization": {
                            "avg_cash_ratio": 0.25,
                            "avg_invested_ratio": 0.75,
                        },
                        "orders": {
                            "total": 9,
                            "filled": 7,
                            "rejected": 1,
                        },
                    },
                },
                "plan_coverage_ratio": 1.0,
                "window_start": "2026-01-01",
                "window_end": "2026-01-30",
            }
        }
    }

    metrics = svc.extract_metrics(rep, trader_key="default__20")

    assert metrics["total_return"] == 0.12
    assert metrics["turnover"] == 12345.0
    assert metrics["fees_total"] == 8.8
    assert metrics["slippage_cost_abs"] == 2.2
    assert metrics["avg_invested_ratio"] == 0.75
    assert metrics["orders_rejected"] == 1


def test_phase0_compare_account_snapshot_requires_effective_context() -> None:
    from zservices.trading import phase0_offline_compare_service as svc

    assert svc.snapshot_has_effective_account_context(
        {"status": "ok", "cash": 0, "current_portfolio_value": 0, "positions": {}}
    ) is False
    assert svc.snapshot_has_effective_account_context(
        {"status": "ok", "cash": 100000, "current_portfolio_value": 100000, "positions": {}}
    ) is True
    assert svc.snapshot_has_effective_account_context(
        {"status": "ok", "cash": 0, "current_portfolio_value": 0, "positions": {"AAA": {"shares": 100}}}
    ) is True


def test_phase0_compare_builds_account_config_from_isolated_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import phase0_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)
    hist = tmp_path / "runtime_data" / "research_accounts" / "account_snapshot_history"
    hist.mkdir(parents=True)
    (hist / "2026-05-08_account_snapshot.json").write_text(
        """
        {
          "status": "ok",
          "as_of_date": "2026-05-08",
          "cash": 12345.0,
          "current_portfolio_value": 23456.0,
          "positions": {"AAA.SZ": {"shares": 100}},
          "seat_ownership_summary": {"stable": {"symbol_count": 1}}
        }
        """,
        encoding="utf-8",
    )

    cfg = svc.try_build_compare_account_config(
        day="2026-05-08",
        account_snapshot_root="runtime_data/research_accounts",
    )

    assert cfg["cash"] == 12345.0
    assert cfg["available_cash"] == 12345.0
    assert cfg["total_value"] == 23456.0
    positions = _require_mapping(cfg["positions"])
    assert _require_mapping(positions["AAA.SZ"])["shares"] == 100
    assert cfg["source"] == "isolated_account_snapshot_root(runtime_data/research_accounts/account_snapshot_history)"
    assert cfg["research_only"] is True
    assert _require_mapping(cfg["research_account_identity"])["lane_id"] == "compare"


def test_phase0_compare_rejects_empty_isolated_account_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import phase0_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)
    hist = tmp_path / "runtime_data" / "research_accounts" / "account_snapshot_history"
    hist.mkdir(parents=True)
    (hist / "2026-05-08_account_snapshot.json").write_text(
        '{"status":"ok","as_of_date":"2026-05-08","cash":0,"current_portfolio_value":0,"positions":{}}',
        encoding="utf-8",
    )

    cfg = svc.try_build_compare_account_config(
        day="2026-05-08",
        account_snapshot_root="runtime_data/research_accounts",
    )

    assert cfg == {}


def test_phase0_offline_compare_rejects_formal_trading_plan_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import phase0_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        svc,
        "get_calendar_service",
        lambda: (_ for _ in ()).throw(AssertionError("must reject before calendar")),
    )

    out = svc.generate_phase0_offline_compare_report(
        window_end="2026-03-06",
        plan_root_off="reports/trader_plans",
        plan_root_on="reports/phase0_compare/plans_on",
        print_json=False,
    )

    assert out.get("status") == "error"
    assert out.get("reason") == "phase0_compare_plan_root_points_to_formal_root"
    error = _require_mapping(out["error"])
    assert error.get("parameter") == "plan_root_off"
    assert error.get("protected_root") == "formal_trading_plan_root"
    assert not (tmp_path / "reports" / "trader_plans").exists()


def test_phase0_offline_compare_rejects_formal_accounting_root_child(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import phase0_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        svc,
        "get_calendar_service",
        lambda: (_ for _ in ()).throw(AssertionError("must reject before calendar")),
    )

    out = svc.generate_phase0_offline_compare_report(
        window_end="2026-03-06",
        plan_root_off="reports/phase0_compare/plans_off",
        plan_root_on="runtime_data/accounting/phase0_compare",
        print_json=False,
    )

    assert out.get("status") == "error"
    assert out.get("reason") == "phase0_compare_plan_root_points_to_formal_root"
    error = _require_mapping(out["error"])
    assert error.get("parameter") == "plan_root_on"
    assert error.get("protected_root") == "formal_accounting_root"
    assert not (tmp_path / "runtime_data" / "accounting").exists()


def test_phase0_compare_blocks_large_plan_rebuild(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import phase0_offline_compare_service as svc

    class _Cal:
        def get_trading_days(self, *, start_date: str, end_date: str) -> _CalendarResult:
            return _CalendarResult(
                trading_days=["2026-05-04", "2026-05-05", "2026-05-06", "2026-05-07", "2026-05-08"]
            )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Cal())
    snap_root = tmp_path / "runtime_data" / "stock_selection_history"
    snap_root.mkdir(parents=True)
    for day in ["2026-05-04", "2026-05-05", "2026-05-06", "2026-05-07", "2026-05-08"]:
        (snap_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")

    try:
        svc.generate_phase0_offline_compare_report(
            window_end="2026-05-08",
            eval_horizon_trading_days=5,
            snapshot_root=str(snap_root),
            plan_root_off="reports/phase0_compare/a",
            plan_root_on="reports/phase0_compare/b",
            max_plan_build_count=4,
            print_json=False,
        )
    except RuntimeError as exc:
        assert "phase0_compare_plan_rebuild_too_heavy" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected rebuild guard to block")


def test_phase0_compare_skip_plan_generation_does_not_generate_plans(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import phase0_offline_compare_service as svc

    class _Cal:
        def get_trading_days(self, *, start_date: str, end_date: str) -> _CalendarResult:
            return _CalendarResult(trading_days=["2026-05-08"])

    def _fake_eval(**_kwargs: object) -> dict[str, object]:
        return {
            "results": {
                "default__1": {
                    "candidate": {"metrics": {"success": False}},
                    "plan_coverage_ratio": 0.0,
                }
            }
        }

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Cal())
    monkeypatch.setattr(svc, "generate_trading_plan_for_date", lambda **_kwargs: (_ for _ in ()).throw(AssertionError("no generation")))
    monkeypatch.setattr(svc, "generate_trading_plan_offline_evaluation_report", _fake_eval)

    out = svc.generate_phase0_offline_compare_report(
        window_end="2026-05-08",
        eval_horizon_trading_days=1,
        plan_root_off="reports/phase0_compare/a",
        plan_root_on="reports/phase0_compare/b",
        skip_plan_generation=True,
        print_json=False,
    )

    inputs = _require_mapping(out["inputs"])
    assert inputs["skip_plan_generation"] is True
    assert _require_mapping(inputs["plan_generation_cost"])["guard_status"] == "skipped_plan_generation"
    usage_contract = _require_mapping(out["usage_contract"])
    assert usage_contract.get("result_usage_scope") == "historical_attribution_only"
    assert (
        usage_contract.get("current_promote_guidance") == "not_valid_for_current_promote_without_formal_current_pair"
    )


def test_phase0_compare_print_json_writes_stdout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from zservices.trading import phase0_offline_compare_service as svc

    class _Cal:
        def get_trading_days(self, *, start_date: str, end_date: str) -> _CalendarResult:
            return _CalendarResult(trading_days=["2026-05-08"])

    def _fake_eval(**_kwargs: object) -> dict[str, object]:
        return {
            "results": {
                "default__1": {
                    "candidate": {"metrics": {"success": True, "total_return": 0.1, "max_drawdown": -0.01, "trade_count": 1}},
                    "execution_diagnostics": {
                        "cost": {"turnover": 1.0, "fees_total": 0.1, "slippage_cost_abs": 0.0},
                    },
                    "plan_coverage_ratio": 1.0,
                }
            }
        }

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Cal())
    monkeypatch.setattr(svc, "generate_trading_plan_for_date", lambda **_kwargs: (_ for _ in ()).throw(AssertionError("no generation")))
    monkeypatch.setattr(svc, "generate_trading_plan_offline_evaluation_report", _fake_eval)

    svc.generate_phase0_offline_compare_report(
        window_end="2026-05-08",
        eval_horizon_trading_days=1,
        plan_root_off="reports/phase0_compare/a",
        plan_root_on="reports/phase0_compare/b",
        skip_plan_generation=True,
        print_json=True,
    )

    out = capsys.readouterr().out
    assert '"status": "ok"' in out
    assert '"window_end": "2026-05-08"' in out


def test_phase0_compare_quality_rejects_missing_metrics() -> None:
    from zservices.trading import phase0_offline_compare_service as svc

    out = svc.assess_phase0_compare_quality(
        metrics_off={"success": False, "plan_coverage_ratio": 0.0},
        metrics_on={"success": False, "plan_coverage_ratio": 0.0},
        effects={},
        requested_rebalance_mode_on="learning_intent_successor_v1",
    )

    assert out["metrics_valid"] is False
    assert out["scheduler_ab_useful"] is False
    reasons = _require_text_values(out["reasons"])
    assert "off_metrics_not_success" in reasons
    assert "on_total_return_missing" in reasons
    assert out["recommendation"] == "do_not_expand_until_window_or_chain_is_valid"


def test_phase0_compare_quality_rejects_scheduler_fallback() -> None:
    from zservices.trading import phase0_offline_compare_service as svc

    metrics = {
        "success": True,
        "plan_coverage_ratio": 1.0,
        "total_return": 0.1,
        "max_drawdown": -0.02,
        "trade_count": 3,
        "turnover": 10000.0,
        "fees_total": 5.0,
        "slippage_cost_abs": 1.0,
    }
    out = svc.assess_phase0_compare_quality(
        metrics_off=dict(metrics),
        metrics_on=dict(metrics),
        effects={
            "rebalance_scheduler_on": {
                "mode_effective": "static_urgency_v1",
                "apply_mode_effective": "enforce",
            },
            "rebalance_scheduler_ab_diff": {"total_abs_scheduled_target_diff": 0.2},
            "order_ab_diff": {"total_abs_order_value_diff": 5000.0},
        },
        requested_rebalance_mode_on="learning_intent_successor_v1",
    )

    assert out["metrics_valid"] is True
    assert out["scheduler_ab_useful"] is False
    assert "rebalance_scheduler_on_not_effective_requested_mode" in _require_text_values(out["reasons"])


def test_phase0_compare_quality_accepts_gross_exposure_budget_boundary() -> None:
    from zservices.trading import phase0_offline_compare_service as svc

    metrics = {
        "success": True,
        "plan_coverage_ratio": 1.0,
        "total_return": 0.1,
        "max_drawdown": -0.02,
        "trade_count": 3,
        "turnover": 10000.0,
        "fees_total": 5.0,
        "slippage_cost_abs": 1.0,
    }
    out = svc.assess_phase0_compare_quality(
        metrics_off=dict(metrics),
        metrics_on={**metrics, "total_return": 0.12},
        effects={
            "gross_exposure_budget_off": {"target_gross_exposure_after_policy_cash": 0.65},
            "gross_exposure_budget_on": {"target_gross_exposure_after_policy_cash": 0.85},
            "order_ab_diff": {"total_abs_order_value_diff": 5000.0},
        },
        requested_rebalance_mode_on="static_urgency_v1",
        comparison_scope="target_gross_exposure_only",
    )

    assert out["comparison_scope"] == "target_gross_exposure_only"
    assert out["comparison_useful"] is True
    assert out["primary_boundary"] == "trading_policy_gross_exposure_cap"


def test_phase0_compare_quality_accepts_effective_scheduler_without_order_diff() -> None:
    from zservices.trading import phase0_offline_compare_service as svc

    metrics = {
        "success": True,
        "plan_coverage_ratio": 1.0,
        "total_return": 0.1,
        "max_drawdown": -0.02,
        "trade_count": 3,
        "turnover": 10000.0,
        "fees_total": 5.0,
        "slippage_cost_abs": 1.0,
    }
    out = svc.assess_phase0_compare_quality(
        metrics_off=dict(metrics),
        metrics_on={**metrics, "total_return": 0.12},
        effects={
            "rebalance_scheduler_on": {
                "mode_effective": "learning_intent_successor_v1",
                "apply_mode_effective": "enforce",
            },
            "rebalance_scheduler_ab_diff": {
                "total_abs_scheduled_target_diff": 0.2,
                "total_abs_scheduled_delta_diff": 0.2,
            },
            "order_ab_diff": {"total_abs_order_value_diff": 0.0},
        },
        requested_rebalance_mode_on="learning_intent_successor_v1",
    )

    assert out["metrics_valid"] is True
    assert out["scheduler_ab_useful"] is True
    assert out["reasons"] == []
    assert out["downstream_order_diff_observable"] is False
    assert out["auxiliary_reasons"] == ["window_end_orders_no_diff_after_lot_cash_filters"]
    assert out["recommendation"] == "expand_window"
    assert out["primary_boundary"] == "rebalance_scheduler_module_output"


def test_phase0_compare_quality_rejects_scheduler_no_module_output_diff() -> None:
    from zservices.trading import phase0_offline_compare_service as svc

    metrics = {
        "success": True,
        "plan_coverage_ratio": 1.0,
        "total_return": 0.1,
        "max_drawdown": -0.02,
        "trade_count": 3,
        "turnover": 10000.0,
        "fees_total": 5.0,
        "slippage_cost_abs": 1.0,
    }
    out = svc.assess_phase0_compare_quality(
        metrics_off=dict(metrics),
        metrics_on=dict(metrics),
        effects={
            "rebalance_scheduler_on": {
                "mode_effective": "learning_intent_successor_v1",
                "apply_mode_effective": "enforce",
            },
            "rebalance_scheduler_ab_diff": {
                "total_abs_scheduled_target_diff": 0.0,
                "total_abs_scheduled_delta_diff": 0.0,
            },
            "order_ab_diff": {"total_abs_order_value_diff": 5000.0},
        },
        requested_rebalance_mode_on="learning_intent_successor_v1",
    )

    assert out["metrics_valid"] is True
    assert out["scheduler_ab_useful"] is False
    assert "rebalance_scheduler_window_end_schedule_no_diff" in _require_text_values(out["reasons"])
