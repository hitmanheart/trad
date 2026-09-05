"""
文件路径：tests/unit/zservices/test_max_position_size_offline_compare_service.py
文件名：test_max_position_size_offline_compare_service.py
文件职责：验证单票仓位上限离线对照服务的正式根护栏，避免研究计划误写正式目录。
"""

from __future__ import annotations

import json
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from zservices.trading.calendar_service import TradingCalendarService


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return value


class _Calendar:
    def get_trading_days(self, start_date: str, end_date: str) -> SimpleNamespace:
        _ = start_date, end_date
        return SimpleNamespace(trading_days=["2026-03-30", "2026-03-31"])


def _calendar_service() -> TradingCalendarService:
    return cast(TradingCalendarService, _Calendar())


def test_max_position_size_single_window_summary_writes_stdout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from zservices.trading import max_position_size_offline_compare_service as svc

    class _Calendar:
        def get_trading_days(self, start_date: str, end_date: str) -> SimpleNamespace:
            _ = start_date, end_date
            return SimpleNamespace(trading_days=["2026-03-31"])

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(
        svc,
        "_load_or_build_offline_eval_report",
        lambda **_kwargs: {
            "results": {
                "default__1": {
                    "candidate": {
                        "metrics": {
                            "success": True,
                            "total_return": 0.01,
                            "max_drawdown": 0.02,
                            "trade_count": 1,
                        },
                        "execution_diagnostics": {"cost": {"turnover": 0.1}},
                    },
                    "plan_coverage_ratio": 1.0,
                    "plan_missing_days_count": 0,
                }
            }
        },
    )

    args = Namespace(
        window_end="2026-03-31",
        window_ends=None,
        window_ends_file=None,
        eval_horizon_trading_days=1,
        overwrite_plans=False,
        max_trade_fraction_per_day=0.5,
        plan_generation_workers=1,
        snapshot_root="runtime_data/stock_selection_history",
        plan_root_prefix="reports/max_position_size_compare",
        position_sizes=[0.10],
        position_sizing_mode_requested="auto",
        apply_mode="enforce",
        require_evidence=False,
        skip_plan_generation=True,
        account_snapshot_root=None,
        research_initial_cash=None,
        research_account_snapshots={},
        resume=False,
        continue_on_error=False,
        print_json=False,
    )

    out = svc.run_compare_from_args(args)

    assert out.get("status") == "ok"
    stdout = capsys.readouterr().out
    assert "max_position_size_compare_done" in stdout
    assert "window_end=2026-03-31" in stdout


def test_max_position_size_offline_compare_rejects_formal_trading_plan_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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
    error = _require_mapping(out["error"])
    assert error.get("parameter") == "plan_root_prefix"
    assert error.get("protected_root") == "formal_trading_plan_root"
    assert not (tmp_path / "reports" / "trader_plans").exists()


def test_max_position_size_offline_compare_rejects_formal_accounting_root_child(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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
    error = _require_mapping(out["error"])
    assert error.get("parameter") == "plan_root_prefix"
    assert error.get("protected_root") == "formal_accounting_root"
    assert not (tmp_path / "runtime_data" / "accounting").exists()


def test_max_position_size_offline_compare_marks_null_metrics_invalid(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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
        skip_plan_generation=False,
    )
    out = svc.run_one(
        args=args,
        window_end="2026-03-31",
        fp_sha12="abc123",
        fp_obj={},
        cal_svc=_calendar_service(),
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
    reason_metrics = _require_mapping(out["reason_metrics"])
    assert reason_metrics.get("effective_position_size_count") == 0
    assert reason_metrics.get("required_position_size_count") == 2
    assert reason_metrics.get("all_position_sizes_effective") is False
    metrics = _require_mapping(out["metrics"])
    summary = _require_mapping(metrics["effective_sample_summary"])
    assert summary.get("all_position_sizes_effective") is False


def test_max_position_size_bayes_fails_closed_without_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zservices.trading import max_position_size_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(svc, "get_calendar_service", _calendar_service)
    with pytest.raises(RuntimeError, match="calibration_not_ready"):
        svc.generate_max_position_size_offline_compare_report(
            window_end="2026-03-31",
            position_sizes=[0.10],
            position_sizing_mode_requested="bayes_kelly",
            skip_plan_generation=True,
            require_evidence=False,
            print_json=False,
        )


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

    out = svc.build_batch_summary(reports=[invalid, valid], baseline_label="0.1", position_sizes=[0.10, 0.15])

    assert out.get("n_reports") == 2
    assert out.get("effective_report_count") == 1
    assert out.get("invalid_report_count") == 1
    effective_sample_gate = _require_mapping(out["effective_sample_gate"])
    by_position_size = _require_mapping(out["by_position_size"])
    size_010 = _require_mapping(by_position_size["0.1"])
    size_015 = _require_mapping(by_position_size["0.15"])
    assert effective_sample_gate["can_rank_position_sizes"] is True
    assert size_010["n_windows"] == 1
    assert size_015["avg_total_return"] == 0.02


def test_max_position_size_plan_generation_uses_account_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import max_position_size_offline_compare_service as svc
    from zservices.trading.trading_plan_generation_service import build_trading_plan_generation_config_with_overrides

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

    def _fake_generate(**kwargs: object) -> None:
        seen["account_config"] = kwargs.get("account_config")

    monkeypatch.setattr(svc, "generate_trading_plan_for_date", _fake_generate)

    cfg = build_trading_plan_generation_config_with_overrides(max_position_size=0.1)
    svc.generate_plan_root_for_days(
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


def test_max_position_size_rejects_empty_isolated_account_snapshot(tmp_path: Path) -> None:
    from zservices.trading import max_position_size_offline_compare_service as svc

    account_root = tmp_path / "accounting"
    hist = account_root / "account_snapshot_history"
    hist.mkdir(parents=True)
    (hist / "2026-05-08_account_snapshot.json").write_text(
        '{"status":"ok","as_of_date":"2026-05-08","cash":0.0,"current_portfolio_value":0.0,"positions":{}}\n',
        encoding="utf-8",
    )

    out = svc.try_build_compare_account_config(
        day="2026-05-08",
        account_snapshot_root=account_root,
    )

    assert out == {}


def test_max_position_size_research_initial_cash_builds_isolated_snapshots(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import max_position_size_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)

    out = svc.build_research_account_snapshots(
        days=["2026-01-06", "2026-01-07"],
        initial_cash=100000.0,
        fp_sha12="abc123",
    )

    assert out.get("enabled") is True
    assert out.get("research_only") is True
    assert out.get("not_governed_safe") is True
    assert out.get("snapshot_count") == 2
    assert str(out.get("account_snapshot_root") or "").startswith(
        "runtime_data/max_position_size_compare_research_accounts/"
    )
    assert not (tmp_path / "runtime_data" / "accounting").exists()

    cfg = svc.try_build_compare_account_config(
        day="2026-01-07",
        account_snapshot_root=str(out.get("account_snapshot_root") or ""),
    )
    assert cfg.get("available_cash") == 100000.0
    assert cfg.get("positions") == {}
    assert "isolated_account_snapshot_root" in str(cfg.get("source") or "")
    assert cfg.get("research_only") is True
    assert _require_mapping(cfg["research_account_identity"])["lane_id"] == "compare"
    seats = _require_mapping(cfg["seats"])
    assert set(seats) == {"stable", "trend", "opportunistic", "explorer"}
    snapshot_path = (
        tmp_path
        / str(out.get("account_snapshot_root") or "")
        / "account_snapshot_history"
        / "2026-01-07_account_snapshot.json"
    )
    payload = json.loads(snapshot_path.read_text(encoding="utf-8"))
    assert set((payload.get("seat_cash_by_id") or {}).keys()) >= {
        "stable",
        "trend",
        "opportunistic",
        "explorer",
    }
    assert set((payload.get("seats") or {}).keys()) >= {
        "stable",
        "trend",
        "opportunistic",
        "explorer",
    }


def test_max_position_size_research_single_owner_uses_fair_seat_cash(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import max_position_size_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)
    out = svc.build_research_account_snapshots(
        days=["2026-01-06"],
        initial_cash=200000.0,
        fp_sha12="singletrend",
        single_owner_trader="trend",
    )

    assert out["account_allocation_mode"] == "single_trader_equal_seat_v1"
    assert out["reference_initial_cash"] == 200000.0
    assert out["initial_cash"] == 50000.0
    snapshot_path = (
        tmp_path
        / str(out["account_snapshot_root"])
        / "account_snapshot_history"
        / "2026-01-06_account_snapshot.json"
    )
    payload = json.loads(snapshot_path.read_text(encoding="utf-8"))
    assert payload["cash"] == 50000.0
    assert payload["seat_deployable_cash_by_id"]["trend"] == 50000.0
    assert sum(payload["seat_deployable_cash_by_id"].values()) == 50000.0
    assert payload["evidence"]["single_trader_equal_seat"]["owner_trader"] == "trend"


def test_max_position_size_research_initial_cash_requires_formal_named_seats(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import max_position_size_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(svc, "_list_formal_named_seats", lambda: [])

    try:
        svc.build_research_account_snapshots(
            days=["2026-01-06"],
            initial_cash=100000.0,
            fp_sha12="abc123",
        )
    except RuntimeError as exc:
        assert str(exc) == "formal_named_seats_missing_for_max_position_size_compare"
    else:  # pragma: no cover - assertion branch
        raise AssertionError("expected missing formal named seats to fail")


def test_max_position_size_research_initial_cash_requires_formal_seat_cash_seed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.accounting import account_snapshot_service
    from zservices.trading import max_position_size_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        account_snapshot_service,
        "_build_reset_formal_seat_cash_seed",
        lambda **_kwargs: ({}, {"source": "test_empty_seed"}),
    )

    try:
        svc.build_research_account_snapshots(
            days=["2026-01-06"],
            initial_cash=100000.0,
            fp_sha12="abc123",
        )
    except RuntimeError as exc:
        assert str(exc) == "formal_named_seat_cash_seed_missing_for_max_position_size_compare"
    else:  # pragma: no cover - assertion branch
        raise AssertionError("expected missing formal seat cash seed to fail")


def test_max_position_size_research_initial_cash_supports_custom_base_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import max_position_size_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)

    out = svc.build_research_account_snapshots(
        days=["2026-01-06", "2026-01-07"],
        initial_cash=100000.0,
        fp_sha12="abc123",
        base_dir=tmp_path / "sandbox" / "_research_accounts",
    )

    assert out.get("snapshot_count") == 2
    assert str(out.get("account_snapshot_root") or "").startswith(
        str((tmp_path / "sandbox" / "_research_accounts").as_posix())
    )


def test_max_position_size_research_initial_cash_rejects_existing_account_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import max_position_size_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)

    try:
        svc.generate_max_position_size_offline_compare_report(
            window_end="2026-03-06",
            account_snapshot_root="runtime_data/research_accounts/demo",
            research_initial_cash=100000.0,
            print_json=False,
        )
    except ValueError as exc:
        assert str(exc) == "account_snapshot_root_and_research_initial_cash_are_mutually_exclusive"
    else:  # pragma: no cover - assertion branch
        raise AssertionError("expected mutually exclusive account inputs to fail")


def test_max_position_size_skip_plan_generation_rejects_overwrite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import max_position_size_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)

    try:
        svc.generate_max_position_size_offline_compare_report(
            window_end="2026-03-06",
            skip_plan_generation=True,
            overwrite_plans=True,
            print_json=False,
        )
    except RuntimeError as exc:
        assert str(exc) == "skip_plan_generation_conflicts_with_overwrite_plans"
    else:  # pragma: no cover - assertion branch
        raise AssertionError("expected skip_plan_generation and overwrite_plans conflict")


def test_max_position_size_plan_generation_workers_clamped() -> None:
    from zservices.trading import max_position_size_offline_compare_service as svc

    assert svc.normalize_plan_generation_workers("bad") == 1
    assert svc.normalize_plan_generation_workers(0) == 1
    assert svc.normalize_plan_generation_workers(4) == 4
    assert svc.normalize_plan_generation_workers(99) == 8


def test_max_position_size_plan_generation_workers_passthrough(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import max_position_size_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)
    seen: dict[str, object] = {}

    def _fake_generate_root_for_days(**kwargs: object) -> None:
        seen["plan_generation_workers"] = kwargs.get("plan_generation_workers")

    monkeypatch.setattr(svc, "generate_plan_root_for_days", _fake_generate_root_for_days)
    monkeypatch.setattr(
        svc,
        "_load_or_build_offline_eval_report",
        lambda **_kwargs: {
            "results": {
                "default__30": {
                    "candidate": {
                        "metrics": {
                            "success": True,
                            "total_return": 0.01,
                            "max_drawdown": 0.02,
                            "trade_count": 1,
                        },
                        "execution_diagnostics": {"cost": {"turnover": 0.1}},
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
        plan_generation_workers=3,
        snapshot_root="runtime_data/stock_selection_history",
        plan_root_prefix="reports/max_position_size_compare",
        position_sizing_mode_requested="auto",
        apply_mode="enforce",
        require_evidence=False,
        skip_plan_generation=False,
    )
    out = svc.run_one(
        args=args,
        window_end="2026-03-31",
        fp_sha12="abc123",
        fp_obj={},
        cal_svc=_calendar_service(),
        preflight={
            "calibration": {"ready_for_governed_enforce": False},
            "posterior": {"ready_for_governed_enforce": True},
        },
        position_sizes=[0.10],
        off_eval_cache_keys={"0.1": {}},
        window_days_override=["2026-03-31"],
        skip_plan_generation=False,
    )

    assert out.get("status") == "ok"
    assert seen.get("plan_generation_workers") == 3
    usage_contract = _require_mapping(out["usage_contract"])
    assert usage_contract["result_usage_scope"] == "historical_attribution_only"
    assert usage_contract["current_promote_guidance"] == "not_valid_for_current_promote_without_formal_current_pair"


def test_plan_generation_reuses_risk_manager_for_hard_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as mod,
    )

    class _FakeRiskManager:
        created = 0

        def __init__(self) -> None:
            type(self).created += 1

        def get_hard_risk_limits(self, market_data: dict[str, object]) -> dict[str, object]:
            return {"status": "ok", "seen_value": market_data.get("current_portfolio_value")}

    mod._get_shared_risk_manager.cache_clear()  # noqa: SLF001
    monkeypatch.setattr("strategies.risk.risk_manager.RiskManager", _FakeRiskManager)
    account_config = {
        "risk_inputs": {
            "current_portfolio_value": 100000.0,
            "peak_portfolio_value": 100000.0,
            "day_start_portfolio_value": 100000.0,
        }
    }

    first_diag: dict[str, object] = {}
    second_diag: dict[str, object] = {}
    first = mod._resolve_base_risk_hard_limits(  # noqa: SLF001
        account_config=account_config,
        portfolio_diag=first_diag,
    )
    second = mod._resolve_base_risk_hard_limits(  # noqa: SLF001
        account_config=account_config,
        portfolio_diag=second_diag,
    )

    assert _FakeRiskManager.created == 1
    assert first == second == {"status": "ok", "seen_value": 100000.0}


def test_volatility_evidence_reuses_calendar_service(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_volatility_evidence as mod,
    )

    class _Result:
        trading_days = ["2025-01-02", "2025-01-03"]
        source = None
        error_message = None

    class _Calendar:
        def __init__(self) -> None:
            self.calls = 0

        def get_trading_days(self, **_kwargs: object) -> _Result:
            self.calls += 1
            return _Result()

    calendar = _Calendar()
    get_calls = {"n": 0}

    def _get_calendar_service() -> _Calendar:
        get_calls["n"] += 1
        return calendar

    monkeypatch.setattr("zservices.trading.calendar_service.get_calendar_service", _get_calendar_service)

    first, first_diag = mod._estimate_trading_days_per_year(as_of_date="2025-01-03")  # noqa: SLF001
    second, second_diag = mod._estimate_trading_days_per_year(as_of_date="2025-01-03")  # noqa: SLF001

    assert get_calls["n"] == 2
    assert calendar.calls == 2
    assert first == second == 2
    assert first_diag["status"] == second_diag["status"] == "success"


def test_volatility_evidence_blocks_when_annualization_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import trading_plan_generation_service as svc
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_volatility_evidence as mod,
    )

    monkeypatch.setattr(
        svc,
        "estimate_trading_days_per_year",
        lambda **_kwargs: (
            None,
            {"status": "missing", "reason": "calendar_missing"},
        ),
    )

    out = mod._compute_local_volatility_evidence(  # noqa: SLF001
        data_manager=object(),
        symbols=["000001.SZ"],
        as_of_date="2026-01-08",
        lookback_days=30,
    )

    assert out.get("status") == "blocked"
    assert out.get("reason") == "annualization_trading_days_missing"
    annualization = _require_mapping(out["annualization"])
    assert annualization["status"] == "blocked_missing_annualization"
    assert "annualized_volatility_by_symbol" not in out
