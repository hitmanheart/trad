from __future__ import annotations

import pytest


def test_tradability_snapshot_gate_required_keys_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Unconfigured -> default keys
    monkeypatch.setattr("config.unified_config_v2.get_config_value", lambda _p, _d=None: None)

    from zservices.jobs.data_update_scheduler.scheduler_trader_plan_export import (
        _resolve_trade_executability_snapshot_gate_required_keys,
    )
    from zservices.preflight.raw_snapshot_coverage_audit_service import DATASETS_DEFAULT

    keys = _resolve_trade_executability_snapshot_gate_required_keys(datasets_default=DATASETS_DEFAULT)
    assert keys == {"stk_limit_snapshot", "suspend_snapshot"}


def test_tradability_snapshot_gate_required_keys_can_be_overridden(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "config.unified_config_v2.get_config_value",
        lambda _p, _d=None: ["stk_limit_snapshot"],
    )

    from zservices.jobs.data_update_scheduler.scheduler_trader_plan_export import (
        _resolve_trade_executability_snapshot_gate_required_keys,
    )
    from zservices.preflight.raw_snapshot_coverage_audit_service import DATASETS_DEFAULT

    keys = _resolve_trade_executability_snapshot_gate_required_keys(datasets_default=DATASETS_DEFAULT)
    assert keys == {"stk_limit_snapshot"}


def test_tradability_snapshot_gate_required_keys_rejects_unknown_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "config.unified_config_v2.get_config_value",
        lambda _p, _d=None: ["unknown_key_123"],
    )

    from zservices.jobs.data_update_scheduler.scheduler_trader_plan_export import (
        _resolve_trade_executability_snapshot_gate_required_keys,
    )
    from zservices.preflight.raw_snapshot_coverage_audit_service import DATASETS_DEFAULT

    with pytest.raises(RuntimeError, match="unknown keys"):
        _ = _resolve_trade_executability_snapshot_gate_required_keys(datasets_default=DATASETS_DEFAULT)


def test_tradability_snapshot_gate_summary_blocks_only_latest_expected_gap() -> None:
    from zservices.jobs.data_update_scheduler.scheduler_trader_plan_export import (
        _summarize_trade_executability_snapshot_gate_report,
    )

    rep = {
        "summary": {
            "missing_required_total": 3,
            "latest_expected_open_day": "20260103",
            "trailing_expected_open_days": ["20251230", "20251231", "20260101", "20260102", "20260103"],
            "missing_required_latest_expected_total": 0,
            "missing_required_tail5_total": 1,
            "datasets_missing_latest_expected": [],
            "datasets_missing_tail5": ["stk_limit_snapshot"],
        },
        "datasets": [
            {
                "key": "stk_limit_snapshot",
                "latest_expected_open_day": "20260103",
                "latest_present_day": "20260103",
                "missing_latest_expected_open_day": False,
                "trailing_expected_open_days": ["20251230", "20251231", "20260101", "20260102", "20260103"],
                "missing_trailing_open_days": ["20260101"],
                "missing_in_window": 3,
            }
        ],
    }

    out = _summarize_trade_executability_snapshot_gate_report(
        rep=rep,
        required_keys={"stk_limit_snapshot", "suspend_snapshot"},
    )

    assert out["missing_required_total"] == 3
    assert out["missing_required_latest_expected_total"] == 0
    assert out["missing_keys"] == []
    assert out["missing_tail5_keys"] == ["stk_limit_snapshot"]


def test_tradability_snapshot_gate_summary_keeps_latest_expected_gap_blocking() -> None:
    from zservices.jobs.data_update_scheduler.scheduler_trader_plan_export import (
        _summarize_trade_executability_snapshot_gate_report,
    )

    rep = {
        "summary": {
            "missing_required_total": 1,
            "latest_expected_open_day": "20260103",
            "missing_required_latest_expected_total": 1,
            "datasets_missing_latest_expected": ["stk_limit_snapshot"],
        },
        "datasets": [
            {
                "key": "stk_limit_snapshot",
                "latest_expected_open_day": "20260103",
                "latest_present_day": "20260102",
                "missing_latest_expected_open_day": True,
                "missing_in_window": 1,
            }
        ],
    }

    out = _summarize_trade_executability_snapshot_gate_report(
        rep=rep,
        required_keys={"stk_limit_snapshot", "suspend_snapshot"},
    )

    assert out["missing_required_latest_expected_total"] == 1
    assert out["missing_keys"] == ["stk_limit_snapshot"]
