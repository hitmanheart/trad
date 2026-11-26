"""
文件路径：tests/unit/zservices/preflight/test_ai_trading_decision_shadow_service.py
文件名：test_ai_trading_decision_shadow_service.py
文件职责：验证 Phase 2 A 轨日级编排、不可变计划选择和迟到响应隔离。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path

import pytest

from zservices.preflight import ai_trading_decision_shadow_service as svc
from zservices.preflight.ai_trading_decision_selection_contract import (
    validate_ai_execution_selection_open_timing,
)
from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

TRADERS = ("stable", "trend", "opportunistic", "explorer")
REQUEST_ID = "req-20260105-abcdef01"


def test_daily_prepare_rejects_retired_root_before_lock_or_account_writes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def unexpected_lock(**_kwargs: object) -> None:
        pytest.fail("retired root reached writable prepare")

    monkeypatch.setattr(svc, "try_acquire_process_lock", unexpected_lock)
    with pytest.raises(ValueError, match="ai_shadow_research_root_outside_allowed_roots"):
        svc.prepare_ai_trading_decision_shadow_day(
            as_of_date="2026-08-26",
            selector_snapshot_path="missing-selector.json",
            seed_account_root="runtime_data/accounting",
            project_root=tmp_path,
            research_root="ai_trading/runtime/replay/runs/retired",
        )


def test_prepare_returns_busy_when_shadow_prepare_lock_is_held(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(svc, "try_acquire_process_lock", lambda *, path: None)
    result = svc.prepare_ai_trading_decision_shadow_day(
        as_of_date="2026-01-05",
        selector_snapshot_path=tmp_path / "selector.json",
        seed_account_root=tmp_path / "formal-accounting",
        project_root=tmp_path,
        research_root=tmp_path / "ai_trading" / "test" / "research",
    )
    assert result["status"] == "busy"
    assert result["reason"] == "shadow_prepare_process_lock_busy"
    lock_path = result["lock_path"]
    assert isinstance(lock_path, str)
    assert lock_path.endswith("ai_trading/test/research/locks/prepare_ai_trading_decision_shadow.lock")


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


class _EnsureCalendar:
    def __init__(self, days: list[str] | None = None) -> None:
        self.days = days or ["2026-09-09", "2026-09-10", "2026-09-11"]

    def get_trading_dates(self, _start_date: str, _end_date: str) -> list[str]:
        return self.days


def _ensure_policy() -> dict[str, object]:
    return {
        "enabled": True,
        "premarket_timezone": "Asia/Shanghai",
        "premarket_window_start": "06:30",
        "premarket_deadline": "09:10",
    }


def test_unified_a_plan_input_snapshot_does_not_reuse_formal_seat_paths(tmp_path: Path) -> None:
    account_root = tmp_path / "research" / "accounts" / "A"
    research_root = tmp_path / "research"
    snapshot = svc._build_unified_a_plan_input_seat_state_snapshot(
        account_config={
            "as_of_date": "2026-09-30",
            "cash": 100000.0,
            "total_value": 120000.0,
            "positions": {
                "600000.SH": {
                    "shares": 1000.0,
                    "cost_price": 20.0,
                    "sellable_shares": 800.0,
                    "locked_shares_today": 200.0,
                }
            },
        },
        account_root=account_root,
        research_root=research_root,
        as_of_date="2026-09-30",
    )

    assert snapshot["account_scope"] == "unified_a_account"
    artifacts = snapshot["artifacts"]
    assert isinstance(artifacts, Mapping)
    assert artifacts["account_snapshot_last_path"] == (
        "accounts/A/account_snapshot_history/2026-09-30_account_snapshot.json"
    )
    assert artifacts["team_account_exposure_last_path"] is None
    assert artifacts["team_seat_budget_last_path"] is None
    seats = snapshot["seats"]
    assert isinstance(seats, Mapping)
    assert list(seats) == ["A"]
    assert isinstance(seats["A"], Mapping)
    assert seats["A"]["committed_capital"] == 20000.0


def test_ensure_current_outbox_skips_non_trading_day_without_writes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = tmp_path / "project"
    research = project / "ai_trading" / "test" / "research"
    monkeypatch.setattr(svc, "_load_policy_if_enabled", lambda **_kwargs: _ensure_policy())
    monkeypatch.setattr(
        svc,
        "prepare_ai_trading_decision_shadow_day",
        lambda **_kwargs: pytest.fail("non-trading day must not prepare an outbox"),
    )

    result = svc.ensure_current_ai_trading_decision_outbox(
        execution_date="2026-10-01",
        project_root=project,
        research_root=research,
        calendar_service=_EnsureCalendar(["2026-09-30", "2026-10-08"]),
        now=datetime(2026, 10, 1, 0, 40, tzinfo=timezone.utc),
    )

    assert result == {
        "status": "idle",
        "reason": "execution_date_not_trading_day",
        "execution_date": "2026-10-01",
        "research_only": True,
        "write_performed": False,
    }
    assert not (research / "outbox").exists()


@pytest.mark.parametrize(
    ("selection", "expected"),
    [
        ({"selection_source": "validated"}, False),
        ({"selection_source": "validated", "execution_allowed": True}, True),
        ({"selection_source": "validated", "execution_allowed": False}, False),
        (
            {
                "selection_source": "validated",
                "execution_allowed": True,
                "alpha_eligible": False,
                "decision_timing": "authorized_rerun",
            },
            False,
        ),
        ({"selection_source": "fallback"}, False),
        ({}, False),
    ],
)
def test_selection_allows_execution_keeps_execution_and_alpha_separate(
    selection: dict[str, object],
    expected: bool,
) -> None:
    assert svc._selection_allows_execution(selection) is expected


def test_ensure_current_outbox_reuses_daily_prepare_with_canonical_inputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = tmp_path / "project"
    research = project / "ai_trading" / "test" / "research"
    formal_plan = project / "reports/trader_plans/2026-09-10/trading_plan_final.json"
    selector = project / "runtime_data/stock_selection_history/2026-09-10_stock_selection_by_trader.json"
    _write_json(formal_plan, {"plan_metadata": {"as_of_date": "2026-09-10"}})
    _write_json(selector, {"as_of_date": "2026-09-10"})
    captured: dict[str, object] = {}

    def prepare(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        request_id = "atd_" + "1" * 32
        _write_json(
            research / "outbox" / f"{request_id}.json",
            {
                "request_id": request_id,
                "compact_request": {"decision_clock": {"execution_date": "2026-09-11"}},
            },
        )
        return {
            "status": "prepared",
            "outbox": {"status": "published", "request_id": request_id},
        }

    monkeypatch.setattr(svc, "_load_policy_if_enabled", lambda **_kwargs: _ensure_policy())
    monkeypatch.setattr(svc, "prepare_ai_trading_decision_shadow_day", prepare)

    result = svc.ensure_current_ai_trading_decision_outbox(
        execution_date="2026-09-11",
        project_root=project,
        research_root=research,
        calendar_service=_EnsureCalendar(),
        now=datetime(2026, 9, 11, 0, 40, tzinfo=timezone.utc),
    )

    assert result["status"] == "prepared"
    assert result["execution_date"] == "2026-09-11"
    assert result["ensure_current_outbox"] is True
    assert Path(str(captured["formal_plan_path"])) == formal_plan
    assert Path(str(captured["selector_snapshot_path"])) == selector
    assert captured["as_of_date"] == "2026-09-10"


def test_ensure_current_outbox_reprepares_when_execution_day_outbox_is_stale_policy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = tmp_path / "project"
    research = project / "ai_trading" / "test" / "research"
    formal_plan = project / "reports/trader_plans/2026-09-10/trading_plan_final.json"
    selector = project / "runtime_data/stock_selection_history/2026-09-10_stock_selection_by_trader.json"
    _write_json(formal_plan, {"plan_metadata": {"as_of_date": "2026-09-10"}})
    _write_json(selector, {"as_of_date": "2026-09-10"})
    _write_json(
        research / "execution_selections/A/2026-09-11.json",
        {
            "status": "sealed",
            "research_only": True,
            "track_id": "A",
            "plan_date": "2026-09-10",
            "execution_date": "2026-09-11",
        },
    )
    old_request_id = "atd_" + "1" * 32
    _write_json(
        research / "outbox" / f"{old_request_id}.json",
        {
            "request_id": old_request_id,
            "policy_sha256": "old-policy",
            "bundle": {"bundle_sha256": "old-bundle"},
            "compact_request": {
                "decision_clock": {"execution_date": "2026-09-11"},
            },
        },
    )
    captured: dict[str, object] = {}

    monkeypatch.setattr(svc, "_load_policy_if_enabled", lambda **_kwargs: _ensure_policy())
    monkeypatch.setattr(
        svc,
        "build_ai_trading_decision_outbox_envelope",
        lambda **_kwargs: {
            "request_id": "atd_" + "2" * 32,
            "policy_sha256": "current-policy",
            "bundle": {"bundle_sha256": "current-bundle"},
        },
    )

    def prepare(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        request_id = "atd_" + "2" * 32
        _write_json(
            research / "outbox" / f"{request_id}.json",
            {
                "request_id": request_id,
                "policy_sha256": "current-policy",
                "bundle": {"bundle_sha256": "current-bundle"},
                "compact_request": {
                    "decision_clock": {"execution_date": "2026-09-11"},
                },
            },
        )
        return {
            "status": "prepared",
            "outbox": {"status": "published", "request_id": request_id},
        }

    monkeypatch.setattr(svc, "prepare_ai_trading_decision_shadow_day", prepare)

    result = svc.ensure_current_ai_trading_decision_outbox(
        execution_date="2026-09-11",
        project_root=project,
        research_root=research,
        calendar_service=_EnsureCalendar(),
        now=datetime(2026, 9, 11, 0, 40, tzinfo=timezone.utc),
    )

    assert result["status"] == "prepared"
    assert captured["as_of_date"] == "2026-09-10"


@pytest.mark.parametrize(
    ("plan_day", "execution_day", "calendar_days"),
    [
        ("2026-09-10", "2026-09-11", ["2026-09-09", "2026-09-10", "2026-09-11"]),
        ("2026-09-24", "2026-09-28", ["2026-09-23", "2026-09-24", "2026-09-28"]),
    ],
)
def test_ensure_current_outbox_reprepares_stale_future_outbox_without_selection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    plan_day: str,
    execution_day: str,
    calendar_days: list[str],
) -> None:
    project = tmp_path / "project"
    research = project / "ai_trading" / "test" / "research"
    formal_plan = project / "reports/trader_plans" / plan_day / "trading_plan_final.json"
    selector = project / "runtime_data/stock_selection_history" / f"{plan_day}_stock_selection_by_trader.json"
    _write_json(formal_plan, {"plan_metadata": {"as_of_date": plan_day}})
    _write_json(selector, {"as_of_date": plan_day})
    old_request_id = "atd_" + "1" * 32
    _write_json(
        research / "outbox" / f"{old_request_id}.json",
        {
            "request_id": old_request_id,
            "policy_sha256": "old-policy",
            "bundle": {"bundle_sha256": "old-bundle"},
            "compact_request": {
                "decision_clock": {"execution_date": execution_day},
            },
        },
    )
    captured: dict[str, object] = {}

    monkeypatch.setattr(svc, "_load_policy_if_enabled", lambda **_kwargs: _ensure_policy())

    def prepare(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        request_id = "atd_" + "2" * 32
        _write_json(
            research / "outbox" / f"{request_id}.json",
            {
                "request_id": request_id,
                "policy_sha256": "current-policy",
                "bundle": {"bundle_sha256": "current-bundle"},
                "compact_request": {
                    "decision_clock": {"execution_date": execution_day},
                },
            },
        )
        return {
            "status": "prepared",
            "outbox": {"status": "published", "request_id": request_id},
        }

    monkeypatch.setattr(svc, "prepare_ai_trading_decision_shadow_day", prepare)

    result = svc.ensure_current_ai_trading_decision_outbox(
        execution_date=execution_day,
        project_root=project,
        research_root=research,
        calendar_service=_EnsureCalendar(calendar_days),
        now=datetime(2026, 9, int(execution_day[-2:]), 0, 40, tzinfo=timezone.utc),
    )

    assert result["status"] == "prepared"
    assert captured["as_of_date"] == plan_day
    assert result["outbox"]["request_id"] == "atd_" + "2" * 32
    assert Path(str(captured["formal_plan_path"])) == formal_plan
    assert Path(str(captured["selector_snapshot_path"])) == selector


def test_ensure_current_outbox_does_not_stop_at_prior_day_selection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = tmp_path / "project"
    research = project / "ai_trading" / "test" / "research"
    _write_json(
        research / "execution_selections/A/2026-09-11.json",
        {
            "status": "sealed",
            "research_only": True,
            "track_id": "A",
            "plan_date": "2026-09-10",
            "execution_date": "2026-09-11",
        },
    )
    monkeypatch.setattr(svc, "_load_policy_if_enabled", lambda **_kwargs: _ensure_policy())
    monkeypatch.setattr(svc, "_account_snapshot_path", lambda _root, _day: tmp_path / "missing.json")
    monkeypatch.setattr(
        svc,
        "prepare_ai_trading_decision_shadow_day",
        lambda **_kwargs: {
            "status": "prepared",
            "outbox": {"status": "published", "request_id": "atd_" + "1" * 32},
        },
    )

    result = svc.ensure_current_ai_trading_decision_outbox(
        execution_date="2026-09-11",
        project_root=project,
        research_root=research,
        calendar_service=_EnsureCalendar(),
        now=datetime(2026, 9, 11, 0, 40, tzinfo=timezone.utc),
    )

    assert result["status"] == "input_unavailable"


def test_ensure_current_outbox_stops_when_execution_day_account_is_advanced(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = tmp_path / "project"
    research = project / "ai_trading" / "test" / "research"
    _write_json(
        research / "execution_selections/A/2026-09-11.json",
        {
            "status": "sealed",
            "research_only": True,
            "track_id": "A",
            "plan_date": "2026-09-10",
            "execution_date": "2026-09-11",
        },
    )
    _write_json(
        research / "accounts/A/account_snapshot_history/2026-09-11_account_snapshot.json",
        {"status": "ok", "as_of_date": "2026-09-11"},
    )
    monkeypatch.setattr(svc, "_load_policy_if_enabled", lambda **_kwargs: _ensure_policy())
    monkeypatch.setattr(
        svc,
        "prepare_ai_trading_decision_shadow_day",
        lambda **_kwargs: pytest.fail("advanced account must not prepare again"),
    )

    result = svc.ensure_current_ai_trading_decision_outbox(
        execution_date="2026-09-11",
        project_root=project,
        research_root=research,
        calendar_service=_EnsureCalendar(),
        now=datetime(2026, 9, 11, 0, 40, tzinfo=timezone.utc),
    )

    assert result["status"] == "idle"
    assert result["reason"] == "execution_day_account_already_advanced"


def test_ensure_current_outbox_does_not_prepare_after_deadline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = tmp_path / "project"
    research = project / "ai_trading" / "test" / "research"
    monkeypatch.setattr(svc, "_load_policy_if_enabled", lambda **_kwargs: _ensure_policy())
    monkeypatch.setattr(
        svc,
        "prepare_ai_trading_decision_shadow_day",
        lambda **_kwargs: pytest.fail("deadline must stop prepare"),
    )

    result = svc.ensure_current_ai_trading_decision_outbox(
        execution_date="2026-09-11",
        project_root=project,
        research_root=research,
        calendar_service=_EnsureCalendar(),
        now=datetime(2026, 9, 11, 1, 10, tzinfo=timezone.utc),
    )

    assert result["status"] == "idle"
    assert result["reason"] == "premarket_deadline_elapsed"


def test_ensure_current_outbox_seals_existing_fallback_at_deadline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = tmp_path / "project"
    research = project / "ai_trading" / "test" / "research"
    formal_plan = project / "reports/trader_plans/2026-09-10/trading_plan_final.json"
    decision_cutoff = "2026-09-10T12:00:00+00:00"
    _write_json(
        formal_plan,
        {
            "plan_metadata": {
                "as_of_date": "2026-09-10",
                "generated_at": decision_cutoff,
            }
        },
    )
    raw_root = research / "plans" / "R" / "2026-09-10"
    _write_plan_root(
        raw_root,
        as_of_date="2026-09-10",
        plan_kind="f_raw",
        lane_id="R",
    )
    formal_sha256 = svc._file_digest(formal_plan)
    for path in svc._plan_files(raw_root):
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["plan_metadata"] = {
            "decision_cutoff": decision_cutoff,
            "source_formal_plan_sha256": formal_sha256,
        }
        _write_json(path, payload)
    fallback_root = research / "plans" / "A" / "fallback" / "2026-09-10"
    _write_plan_root(
        fallback_root,
        as_of_date="2026-09-10",
    )
    fallback_final_path = fallback_root / "trading_plan_final.json"
    fallback_final = json.loads(fallback_final_path.read_text(encoding="utf-8"))
    fallback_final["plan_metadata"] = {
        "decision_cutoff": decision_cutoff,
        "source_plan_content_digest": svc._plan_root_digest(raw_root),
    }
    _write_json(fallback_final_path, fallback_final)
    monkeypatch.setattr(svc, "_load_policy_if_enabled", lambda **_kwargs: _ensure_policy())
    monkeypatch.setattr(
        svc,
        "prepare_ai_trading_decision_shadow_day",
        lambda **_kwargs: pytest.fail("deadline must seal existing fallback without prepare"),
    )

    result = svc.ensure_current_ai_trading_decision_outbox(
        execution_date="2026-09-11",
        project_root=project,
        research_root=research,
        calendar_service=_EnsureCalendar(),
        now=datetime(2026, 9, 11, 1, 10, tzinfo=timezone.utc),
    )

    assert result["status"] == "idle"
    assert result["reason"] == "premarket_deadline_fallback_sealed"
    assert result["write_performed"] is True
    selection = json.loads(
        (research / "execution_selections" / "A" / "2026-09-11.json").read_text(
            encoding="utf-8"
        )
    )
    assert selection["plan_date"] == "2026-09-10"
    assert selection["execution_date"] == "2026-09-11"
    assert selection["selection_source"] == "fallback"
    assert selection["request_id"] is None
    assert selection["alpha_eligible"] is False


def test_ensure_current_outbox_prefers_validated_plan_at_deadline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A published validated plan must win the deadline sealing race."""
    project = tmp_path / "project"
    research = project / "ai_trading" / "test" / "research"
    formal_plan = project / "reports/trader_plans/2026-01-05/trading_plan_final.json"
    _write_json(
        formal_plan,
        {
            "plan_metadata": {
                "as_of_date": "2026-01-05",
                "generated_at": "2026-01-05T12:00:00+00:00",
            }
        },
    )
    _write_plan_root(research / "plans" / "R" / "2026-01-05", plan_kind="f_raw", lane_id="R")
    fallback_root = research / "plans" / "A" / "fallback" / "2026-01-05"
    _write_plan_root(fallback_root, as_of_date="2026-01-05")
    validated_root = research / "plans" / "A" / "validated" / "2026-01-05" / REQUEST_ID
    _write_plan_root(
        validated_root,
        as_of_date="2026-01-05",
        plan_kind="a_validated",
        request_id=REQUEST_ID,
    )
    _write_validated_exchange_history(research)
    monkeypatch.setattr(svc, "_load_policy_if_enabled", lambda **_kwargs: _ensure_policy())
    monkeypatch.setattr(svc, "_validate_deadline_fallback_source_identity", lambda **_kwargs: None)
    monkeypatch.setattr(
        svc,
        "prepare_ai_trading_decision_shadow_day",
        lambda **_kwargs: pytest.fail("deadline must resolve published validation before preparing"),
    )

    class _JanuaryEnsureCalendar:
        def get_trading_dates(self, _start_date: str, _end_date: str) -> list[str]:
            return ["2026-01-05", "2026-01-06"]

    result = svc.ensure_current_ai_trading_decision_outbox(
        execution_date="2026-01-06",
        project_root=project,
        research_root=research,
        calendar_service=_JanuaryEnsureCalendar(),
        now=datetime(2026, 1, 6, 1, 10, tzinfo=timezone.utc),
    )

    assert result["reason"] == "premarket_deadline_validated_sealed"
    assert result["selection"]["selection_source"] == "validated"
    assert result["selection"]["request_id"] == REQUEST_ID
    assert result["selection"]["execution_allowed"] is True


def test_ensure_current_outbox_rejects_stale_fallback_at_deadline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = tmp_path / "project"
    research = project / "ai_trading" / "test" / "research"
    formal_plan = project / "reports/trader_plans/2026-09-10/trading_plan_final.json"
    _write_json(
        formal_plan,
        {
            "plan_metadata": {
                "as_of_date": "2026-09-10",
                "generated_at": "2026-09-10T12:00:00+00:00",
            }
        },
    )
    _write_plan_root(
        research / "plans" / "R" / "2026-09-10",
        as_of_date="2026-09-10",
        plan_kind="f_raw",
        lane_id="R",
    )
    _write_plan_root(
        research / "plans" / "A" / "fallback" / "2026-09-10",
        as_of_date="2026-09-10",
    )
    monkeypatch.setattr(svc, "_load_policy_if_enabled", lambda **_kwargs: _ensure_policy())

    with pytest.raises(ValueError, match="deadline_f_raw_source_identity_invalid"):
        svc.ensure_current_ai_trading_decision_outbox(
            execution_date="2026-09-11",
            project_root=project,
            research_root=research,
            calendar_service=_EnsureCalendar(),
            now=datetime(2026, 9, 11, 1, 10, tzinfo=timezone.utc),
        )

    assert not (research / "execution_selections" / "A" / "2026-09-11.json").exists()


def test_prepare_incident_written_by_scheduler_is_recoverable(
    tmp_path: Path,
) -> None:
    incident = svc.persist_ai_trading_decision_prepare_incident(
        project_root=tmp_path,
        research_root=tmp_path / "ai_trading" / "test" / "research",
        as_of_date="2026-08-26",
        stage=svc.AI_SHADOW_PREPARE_STAGE,
        error=ValueError("shadow_plan_identity_invalid:trading_plan_explorer.json"),
        source="scheduler_trader_plan_export",
        formal_plan_path="reports/trader_plans/2026-08-26/trading_plan_final.json",
        trace_id="trace-recovery",
    )

    recovery = svc._load_incident_recovery_context(
        research_root=tmp_path / "ai_trading" / "test" / "research",
        as_of_date="2026-08-26",
        incident_id=str(incident["incident_id"]),
    )

    assert recovery["failure_stage"] == svc.AI_SHADOW_PREPARE_STAGE
    assert recovery["incident_sha256"] == incident["incident_sha256"]


def test_validation_incident_is_bound_to_original_request(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    research = project / "ai_trading" / "test" / "research"
    response_path = research / "inbox" / REQUEST_ID / "response.raw.json"
    _write_json(response_path, {"status": "ready"})
    response_sha256 = svc._file_digest(response_path)
    _write_json(
        research / "outbox" / f"{REQUEST_ID}.json",
        {
            "request_id": REQUEST_ID,
            "as_of_date": "2026-08-26",
            "compact_request": {
                "decision_clock": {"as_of_date": "2026-08-26"}
            },
        },
    )
    _write_json(
        research / "inbox" / REQUEST_ID / "runner_receipt.json",
        {
            "request_id": REQUEST_ID,
            "status": "success",
            "response_file_sha256": response_sha256,
        },
    )

    incident = svc.persist_ai_trading_decision_validation_incident(
        project_root=project,
        research_root=research,
        original_request_id=REQUEST_ID,
        error=RuntimeError("compiler_duplicate_symbol_same_target"),
        source="operator_authorized_validation_recovery",
    )
    recovery = svc._load_incident_recovery_context(
        research_root=research,
        as_of_date="2026-08-26",
        incident_id=str(incident["incident_id"]),
    )

    assert recovery["failure_stage"] == svc.AI_SHADOW_VALIDATION_STAGE
    assert str(recovery["incident_path"]).startswith("incidents/validation/")
    assert recovery["incident_sha256"] == incident["incident_sha256"]


def _shadow_plan_payload(
    *,
    trader: str,
    as_of_date: str,
    plan_kind: str,
    request_id: str | None = None,
    lane_id: str = "A",
) -> dict[str, object]:
    seat = trader if trader in TRADERS else "stable"
    shadow: dict[str, object] = {
        "schema_version": svc.AI_SHADOW_PLAN_SCHEMA_VERSION,
        "as_of_date": as_of_date,
        "lane_id": lane_id,
        "plan_kind": plan_kind,
        "immutable": True,
    }
    if request_id is not None:
        shadow.update(
            {
                "request_id": request_id,
                "ai_input_fingerprint": "a" * 64,
                "policy_version": "policy-v1",
            }
        )
    return {
        "research_only": True,
        "track_id": lane_id,
        "shadow_plan": shadow,
        "plan_metadata": {
            "as_of_date": as_of_date,
            "decision_cutoff": f"{as_of_date}T15:01:00+08:00",
            "plan_type": "research_shadow",
            "cost_model": {
                "model_id": "cn_a_stock_v0",
                "commission": 0.0001,
                "slippage": 0.0002,
                "transaction_cost_rate": 0.0003,
            },
        },
        "plan_inputs": {
            "default": {
                "portfolio_context": {
                    "seat_state_snapshot": {
                        "seats": {
                            seat: {
                                "owner_trader": seat,
                                "status": "limited",
                                "constraints_applied": ["no_owned_signals_today"],
                                "approved_buying_power": 50000.0,
                                "deployable_cash": 50000.0,
                                "cash": 50000.0,
                                "seat_to_account_position_scale": 0.25,
                                "feature_snapshot": {"total_capital_estimate": 50000.0},
                            }
                        }
                    }
                }
            }
        },
        "signals": [],
        "diagnostics": {},
        "trading_plan": {"status": "no_orders", "orders": []},
    }


def _write_plan_root(
    root: Path,
    *,
    as_of_date: str = "2026-01-05",
    plan_kind: str = "a_fallback",
    request_id: str | None = None,
    lane_id: str = "A",
) -> None:
    for trader in (*TRADERS, "final"):
        _write_json(
            root / f"trading_plan_{trader}.json",
            _shadow_plan_payload(
                trader=trader,
                as_of_date=as_of_date,
                plan_kind=plan_kind,
                request_id=request_id,
                lane_id=lane_id,
            ),
        )


def _project_and_research(tmp_path: Path) -> tuple[Path, Path]:
    project = tmp_path / "project"
    research = project / "ai_trading" / "test" / "ai_trading_decision"
    project.mkdir(parents=True)
    return project, research


def _compact_request() -> dict[str, object]:
    traders: dict[str, object] = {}
    for index, trader in enumerate(TRADERS, start=1):
        symbol = f"00000{index}.SZ"
        traders[trader] = {
            "policy_raw_target_rows": [
                {
                    "symbol": symbol,
                    "rl_target_position_seat_local": 0.10,
                    "rl_current_position_seat_local": 0.0,
                    "seat_to_account_position_scale": 0.25,
                }
            ]
        }
    return {
        "status": "ready",
        "track_id": "A",
        "research_only": True,
        "ai_input_fingerprint": "a" * 64,
        "decision_clock": {
            "as_of_date": "2026-01-05",
            "decision_cutoff": "2026-01-05T15:01:00+08:00",
            "execution_date": "2026-01-06",
        },
        "model_input": {
            "traders": traders,
            "evidence": {"symbols": {f"00000{index}.SZ": {"price_position": {"last_close": 10.0}} for index in range(1, len(TRADERS) + 1)}},
        },
    }


def _target_plan(*, include_account_portfolio: bool = False) -> dict[str, object]:
    seats: dict[str, object] = {}
    for index, trader in enumerate(TRADERS, start=1):
        seats[trader] = {
            "status": "accepted",
            "decision_source": "ai_trading_decision",
            "targets": [
                {
                    "symbol": f"00000{index}.SZ",
                    "target_position_seat_local": 0.20,
                    "reason_codes": ["raw_timing"],
                    "evidence_refs": [f"/model_input/traders/{trader}/policy_raw_target_rows/0"],
                }
            ],
            "rejection_reasons": [],
        }
    target_plan: dict[str, object] = {
        "schema_version": "ai_research_target_plan_v1",
        "track_id": "A",
        "research_only": True,
        "status": "ready",
        "ai_input_fingerprint": "a" * 64,
        "seats": seats,
    }
    if include_account_portfolio:
        target_plan["portfolio_targets"] = [
            {
                "symbol": f"00000{index}.SZ",
                "target_position_account": 0.20,
                "source_traders": [trader],
            }
            for index, trader in enumerate(TRADERS, start=1)
        ]
    return target_plan


def _write_real_request_account(research: Path) -> dict[str, object]:
    """Freeze identity through the real isolated account producer."""
    from zservices.accounting.account_ledger import AccountLedger, AccountLedgerPaths
    from zservices.accounting.account_snapshot_service import AccountSnapshotPaths, AccountSnapshotService

    project = next(parent.parent for parent in research.parents if parent.name == "ai_trading")
    account_root = research / "accounts" / "A"
    if not (account_root / "account_epoch.json").exists():
        seed_root = project / "fixture_cash_seed"
        _write_json(
            seed_root / "account_epoch.json",
            {"schema_version": 1, "epoch_id": "fixture_formal_seed", "reset_at": "2026-01-02", "initial_capital": 200000.0},
        )
        seed_service = AccountSnapshotService(
            ledger=AccountLedger(paths=AccountLedgerPaths(base_dir=seed_root)),
            snapshot_paths=AccountSnapshotPaths(base_dir=seed_root),
        )
        assert seed_service.try_build_account_config(as_of_date="2026-01-02") is not None
        svc.prepare_rolling_research_account(
            seed_account_root=seed_root,
            output_root=account_root,
            first_day="2026-01-02",
            lane_id="A",
            copy_event_prefix=False,
        )
        svc.carry_forward_research_account_snapshot(
            account_root=account_root,
            prior_snapshot_date="2026-01-02",
            execution_date="2026-01-05",
            lane_id="A",
        )
    _inputs, identity, blockers = svc.build_ai_trading_decision_account_input(
        project_root=project,
        a_track_account_root=account_root,
        a_track_account_snapshot_path=account_root / "account_snapshot_history" / "2026-01-05_account_snapshot.json",
        as_of_date="2026-01-05",
    )
    return identity if not blockers else {}


def _write_validated_exchange_history(
    research: Path,
    *,
    decision_timing: str = "premarket",
    current_request: bool = False,
    finished_at: str = "2026-01-06T09:29:00+08:00",
    validated_at: str = "2026-01-06T09:29:01+08:00",
) -> None:
    compact = _compact_request()
    compact["upstream_identity_refs"] = {"account_state": _write_real_request_account(research)}
    if current_request:
        compact["schema_version"] = "ai_trading_decision_compact_request_v4"
        compact["input_schema_version"] = "ai_trading_decision_input_v4"
    target = _target_plan(include_account_portfolio=current_request)
    _write_json(
        research / "outbox" / f"{REQUEST_ID}.json",
        {
            "request_id": REQUEST_ID,
            "as_of_date": "2026-01-05",
            "compact_request": compact,
            "policy": {"policy_version": "policy-v1"},
        },
    )
    history = research / "history" / "2026-01-05" / REQUEST_ID
    _write_json(history / "target_portfolio.json", target)
    _write_json(
        history / "manifest.json",
        {
            "status": "validated",
            "research_only": True,
            "request_id": REQUEST_ID,
            "as_of_date": "2026-01-05",
            "ai_input_fingerprint": "a" * 64,
            "target_portfolio_sha256": svc._content_digest(target),
            "decision_timing": decision_timing,
            "alpha_eligible": decision_timing == "premarket",
            "incident_recovery": (
                {}
                if decision_timing == "premarket"
                else {
                    "mode": "authorized_rerun",
                    "incident_id": "b" * 64,
                }
            ),
        },
    )
    _write_json(
        research / "inbox" / REQUEST_ID / "runner_receipt.json",
        {
            "status": "success",
            "request_id": REQUEST_ID,
            "finished_at": finished_at,
        },
    )
    _write_json(
        research / "inbox" / REQUEST_ID / "validator_receipt.json",
        {
            "status": "validated",
            "request_id": REQUEST_ID,
            "validated_at": validated_at,
        },
    )


def _patch_enabled_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        svc,
        "load_ai_trading_decision_policy",
        lambda **_kwargs: {
            "enabled": True,
            "policy_version": "policy-v1",
            "portfolio_max_position_account": 0.4,
            "portfolio_gross_exposure_account": 0.8,
        },
    )


def _account_guard_fixture_bytes(research: Path) -> dict[str, bytes]:
    return {
        path.relative_to(research).as_posix(): path.read_bytes()
        for path in research.rglob("*")
        if path.is_file() and "locks" not in path.relative_to(research).parts
    }


@pytest.mark.parametrize("scenario", ["old_first", "old_last", "advanced", "stale_only"])
def test_ensure_current_outbox_scans_past_stale_account_without_repreparing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scenario: str,
) -> None:
    project, research = _project_and_research(tmp_path)
    identity = _write_real_request_account(research)
    assert identity["account_scope"] == "unified_a_account"
    stale_id = "atd_" + ("f" if scenario == "old_last" else "0") * 32
    current_id = "atd_" + ("0" if scenario == "old_last" else "f") * 32
    current_compact = _compact_request()
    current_compact["upstream_identity_refs"] = {"account_state": identity}
    stale_compact = json.loads(json.dumps(current_compact))
    stale_compact["upstream_identity_refs"]["account_state"]["epoch_id"] = "old_account_epoch"

    def expected_envelope(**kwargs: object) -> dict[str, object]:
        compact = kwargs["compact_request"]
        assert isinstance(compact, dict)
        refs = compact["upstream_identity_refs"]
        request_id = current_id if refs["account_state"]["epoch_id"] == identity["epoch_id"] else stale_id
        return {
            "request_id": request_id,
            "policy_sha256": "current-policy",
            "bundle": {"bundle_sha256": "current-bundle"},
            "compact_request": compact,
        }

    for compact in (
        [stale_compact, current_compact]
        if scenario in {"old_first", "old_last"}
        else [stale_compact]
    ):
        envelope = expected_envelope(compact_request=compact)
        _write_json(research / "outbox" / f"{envelope['request_id']}.json", envelope)
    _write_json(
        research / "execution_selections/A/2026-01-06.json",
        {
            "status": "sealed", "research_only": True, "track_id": "A",
            "plan_date": "2026-01-05", "execution_date": "2026-01-06",
            "account_epoch_id": identity["epoch_id"],
        },
    )
    if scenario == "advanced":
        svc.carry_forward_research_account_snapshot(
            account_root=research / "accounts/A",
            prior_snapshot_date="2026-01-05", execution_date="2026-01-06", lane_id="A",
        )
    monkeypatch.setattr(svc, "_load_policy_if_enabled", lambda **_kwargs: _ensure_policy())
    monkeypatch.setattr(svc, "build_ai_trading_decision_outbox_envelope", expected_envelope)
    monkeypatch.setattr(
        svc, "prepare_ai_trading_decision_shadow_day",
        lambda **_kwargs: pytest.fail("stale outbox must not trigger a new preparation"),
    )
    before = _account_guard_fixture_bytes(research)
    for _attempt in range(2):
        result = svc.ensure_current_ai_trading_decision_outbox(
            execution_date="2026-01-06", project_root=project, research_root=research,
            calendar_service=_EnsureCalendar(["2026-01-02", "2026-01-05", "2026-01-06"]),
            now=datetime(2026, 1, 6, 0, 40, tzinfo=timezone.utc),
        )
        if scenario == "stale_only":
            assert result["status"] == "input_unavailable"
            assert "a_request_account_identity_mismatch:epoch_id" in result["blockers"]
        else:
            assert result["status"] == "idle"
            assert result["reason"] == (
                "execution_day_account_already_advanced"
                if scenario == "advanced"
                else "execution_day_outbox_already_prepared"
            )
        assert result["write_performed"] is False
        assert _account_guard_fixture_bytes(research) == before


@pytest.mark.parametrize(
    "case",
    [
        "epoch_id", "seed_state_digest", "snapshot_content_digest",
        "seat_state_content_digest", "source_events_sha256", "source_event_count",
        "account_root", "account_snapshot_path", "missing_identity", "empty_identity",
        "missing_snapshot", "wrong_snapshot_date", "empty_snapshot",
    ],
)
def test_finalize_rejects_stale_account_before_validator_without_business_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str,
) -> None:
    project, research = _project_and_research(tmp_path)
    _write_validated_exchange_history(research, current_request=True)
    outbox_path = research / "outbox" / f"{REQUEST_ID}.json"
    outbox = json.loads(outbox_path.read_text(encoding="utf-8"))
    compact = outbox["compact_request"]
    identity = compact["upstream_identity_refs"]["account_state"]
    assert identity["account_scope"] == "unified_a_account"
    snapshot_path = research / "accounts/A/account_snapshot_history/2026-01-05_account_snapshot.json"
    if case == "missing_identity":
        compact.pop("upstream_identity_refs")
    elif case == "empty_identity":
        compact["upstream_identity_refs"]["account_state"] = {}
    elif case == "missing_snapshot":
        snapshot_path.unlink()
    elif case == "wrong_snapshot_date":
        snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
        snapshot["as_of_date"] = "2026-01-02"
        _write_json(snapshot_path, snapshot)
    elif case == "empty_snapshot":
        _write_json(snapshot_path, {})
    elif case == "source_event_count":
        identity[case] += 1
    else:
        identity[case] = "incorrect"
    _write_json(outbox_path, outbox)
    if case == "epoch_id":
        _write_json(
            research / "inbox" / REQUEST_ID / "shadow_finalize_receipt.json",
            {"request_id": REQUEST_ID, "status": "materialized", "account_write_performed": False},
        )
    _patch_enabled_policy(monkeypatch)
    monkeypatch.setattr(
        svc, "validate_and_publish_ai_trading_decision_response",
        lambda **_kwargs: pytest.fail("stale account reached writable validator"),
    )
    before = _account_guard_fixture_bytes(research)
    for _attempt in range(2):
        result = svc.finalize_ai_trading_decision_shadow_plan(
            request_id=REQUEST_ID, project_root=project, research_root=research,
        )
        assert result["status"] == "input_unavailable"
        assert result["blockers"]
        assert result["write_performed"] is False
        assert result["account_write_performed"] is False
        assert _account_guard_fixture_bytes(research) == before


@pytest.mark.parametrize("later_event", [False, True])
def test_current_request_account_guard_uses_exact_date_prefix_and_stable_epoch_identity(
    tmp_path: Path, later_event: bool,
) -> None:
    from zservices.accounting.account_ledger import AccountLedger, AccountLedgerPaths

    project, research = _project_and_research(tmp_path)
    _write_validated_exchange_history(research, current_request=True)
    outbox = json.loads((research / "outbox" / f"{REQUEST_ID}.json").read_text(encoding="utf-8"))
    account_root = research / "accounts/A"
    epoch_path = account_root / "account_epoch.json"
    epoch = json.loads(epoch_path.read_text(encoding="utf-8"))
    epoch["administrative_note"] = "metadata only"
    _write_json(epoch_path, epoch)
    if later_event:
        AccountLedger(paths=AccountLedgerPaths(base_dir=account_root)).append_event(
            {"event_id": "later_account_deposit", "event_time": "2026-01-06T20:00:00+08:00", "type": "deposit", "payload": {"amount": 1.0}}
        )
    before = _account_guard_fixture_bytes(research)
    for _attempt in range(2):
        assert svc._current_request_account_errors(
            compact_request=outbox["compact_request"], project_root=project, research_root=research,
        ) == []
    assert _account_guard_fixture_bytes(research) == before


def test_finalize_current_account_reaches_real_order_builder_after_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    _write_plan_root(research / "plans/A/fallback/2026-01-05")
    _write_validated_exchange_history(research, current_request=True)
    _patch_enabled_policy(monkeypatch)
    validations: list[str] = []

    def validated(**kwargs: object) -> dict[str, object]:
        validations.append(str(kwargs["request_id"]))
        return {"status": "validated"}

    monkeypatch.setattr(svc, "validate_and_publish_ai_trading_decision_response", validated)
    monkeypatch.setattr(svc, "build_replay_plan_generation_config", lambda **_kwargs: TradingPlanGenerationConfig())
    result = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=REQUEST_ID, project_root=project, research_root=research,
    )
    assert result["status"] == "materialized"
    assert validations == [REQUEST_ID]
    plan_path = research / "plans/A/validated/2026-01-05" / REQUEST_ID / "trading_plan_final.json"
    final = json.loads(plan_path.read_text(encoding="utf-8"))
    assert len(final["trading_plan"]["orders"]) == 4
    assert all(row["quantity"] == 4000 for row in final["trading_plan"]["orders"])
    assert final["execution_allowed"] is True
    before = _account_guard_fixture_bytes(research)
    repeated = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=REQUEST_ID, project_root=project, research_root=research,
    )
    assert repeated["write_status"] == "exists"
    assert _account_guard_fixture_bytes(research) == before


@pytest.mark.parametrize("request_id", [None, REQUEST_ID])
def test_seal_does_not_adopt_old_account_validated_plan_into_current_epoch(
    tmp_path: Path, request_id: str | None,
) -> None:
    project, research = _project_and_research(tmp_path)
    _write_validated_exchange_history(research, current_request=True)
    outbox_path = research / "outbox" / f"{REQUEST_ID}.json"
    envelope = json.loads(outbox_path.read_text(encoding="utf-8"))
    identity = envelope["compact_request"]["upstream_identity_refs"]["account_state"]
    current_epoch = identity["epoch_id"]
    fallback = research / "plans/A/fallback/2026-01-05"
    validated = research / "plans/A/validated/2026-01-05" / REQUEST_ID
    _write_plan_root(fallback)
    _write_plan_root(validated, plan_kind="a_validated", request_id=REQUEST_ID)
    for path in svc._plan_files(fallback):
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["account_identity"] = dict(identity)
        payload["plan_metadata"]["account_epoch_id"] = current_epoch
        _write_json(path, payload)
    identity["epoch_id"] = "old_account_epoch"
    _write_json(outbox_path, envelope)
    for path in svc._plan_files(validated):
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["account_identity"] = dict(identity)
        payload["plan_metadata"]["account_epoch_id"] = "old_account_epoch"
        payload["execution_allowed"] = True
        _write_json(path, payload)
    before = _account_guard_fixture_bytes(research)
    if request_id is not None:
        with pytest.raises(ValueError, match="a_execution_selection_request_account_invalid"):
            svc.seal_ai_trading_decision_execution_selection(
                project_root=project, research_root=research,
                plan_date="2026-01-05", execution_date="2026-01-06", request_id=request_id,
            )
        assert _account_guard_fixture_bytes(research) == before
        return
    selection = svc.seal_ai_trading_decision_execution_selection(
        project_root=project, research_root=research,
        plan_date="2026-01-05", execution_date="2026-01-06", request_id=request_id,
    )
    assert selection["selection_source"] == "fallback"
    assert selection["execution_allowed"] is False
    assert selection["account_epoch_id"] == current_epoch
    after = _account_guard_fixture_bytes(research)
    added = set(after) - set(before)
    assert added == {"execution_selections/A/2026-01-06.json"}
    assert all(after[path] == content for path, content in before.items())


def test_export_formal_f_raw_preserves_each_trader_raw_rows(tmp_path: Path) -> None:
    formal = tmp_path / "trading_plan_final.json"
    per_trader = {trader: {"rl_serving_summary": {"policy_raw_target_rows": [{"symbol": f"{i:06d}.SZ", "score": i}], "active_symbols": [f"{i:06d}.SZ"]}} for i, trader in enumerate(TRADERS, start=1)}
    _write_json(
        formal,
        {
            "plan_metadata": {"as_of_date": "2026-01-05"},
            "diagnostics": {"per_trader": per_trader},
            "trading_plan": {"orders": [{"symbol": "999999.SZ"}]},
        },
    )
    target = tmp_path / "plans" / "R" / "2026-01-05"
    result = svc._export_formal_f_raw_plan(
        formal_plan_path=formal,
        target_root=target,
        as_of_date="2026-01-05",
        decision_cutoff="2026-01-05T15:01:00+08:00",
    )
    assert result["status"] == "published"
    for trader in TRADERS:
        payload = json.loads((target / f"trading_plan_{trader}.json").read_text(encoding="utf-8"))
        assert payload["track_id"] == "R"
        assert payload["shadow_plan"]["plan_kind"] == "f_raw"
        assert payload["diagnostics"]["trader"] == per_trader[trader]
        assert payload["trading_plan"]["orders"] == [{"symbol": "999999.SZ"}]


def test_export_formal_f_raw_quarantines_stale_identity_and_rebuilds(tmp_path: Path) -> None:
    formal = tmp_path / "trading_plan_final.json"
    per_trader = {
        trader: {
            "rl_serving_summary": {
                "policy_raw_target_rows": [{"symbol": f"{i:06d}.SZ", "score": i}],
                "active_symbols": [f"{i:06d}.SZ"],
            }
        }
        for i, trader in enumerate(TRADERS, start=1)
    }
    _write_json(
        formal,
        {
            "plan_metadata": {"as_of_date": "2026-01-05"},
            "diagnostics": {"per_trader": per_trader},
            "trading_plan": {"orders": []},
        },
    )

    target = tmp_path / "plans" / "R" / "2026-01-05"
    _write_plan_root(target, as_of_date="2026-01-05", plan_kind="a_fallback")

    result = svc._export_formal_f_raw_plan(
        formal_plan_path=formal,
        target_root=target,
        as_of_date="2026-01-05",
        decision_cutoff="2026-01-05T15:01:00+08:00",
    )

    assert result["status"] == "published"
    quarantine = target.with_name(".2026-01-05.invalid")
    assert quarantine.is_dir()
    assert (quarantine / "trading_plan_stable.json").is_file()
    for trader in TRADERS:
        payload = json.loads((target / f"trading_plan_{trader}.json").read_text(encoding="utf-8"))
        assert payload["research_only"] is True
        assert payload["track_id"] == "R"
        assert payload["shadow_plan"]["as_of_date"] == "2026-01-05"
        assert payload["shadow_plan"]["lane_id"] == "R"
        assert payload["shadow_plan"]["plan_kind"] == "f_raw"


def test_export_formal_f_raw_rebuilds_when_formal_content_changes(tmp_path: Path) -> None:
    formal = tmp_path / "trading_plan_final.json"
    per_trader = {
        trader: {
            "rl_serving_summary": {
                "policy_raw_target_rows": [{"symbol": f"{i:06d}.SZ", "score": i}],
                "active_symbols": [f"{i:06d}.SZ"],
            }
        }
        for i, trader in enumerate(TRADERS, start=1)
    }
    _write_json(
        formal,
        {
            "plan_metadata": {"as_of_date": "2026-01-05"},
            "diagnostics": {"per_trader": per_trader},
            "trading_plan": {"orders": []},
        },
    )
    target = tmp_path / "plans" / "R" / "2026-01-05"
    first = svc._export_formal_f_raw_plan(
        formal_plan_path=formal,
        target_root=target,
        as_of_date="2026-01-05",
        decision_cutoff="2026-01-05T15:01:00+08:00",
    )
    unchanged = svc._export_formal_f_raw_plan(
        formal_plan_path=formal,
        target_root=target,
        as_of_date="2026-01-05",
        decision_cutoff="2026-01-05T15:01:00+08:00",
    )
    formal_payload = json.loads(formal.read_text(encoding="utf-8"))
    formal_payload["trading_plan"]["orders"] = [{"symbol": "600000.SH"}]
    _write_json(formal, formal_payload)
    rebuilt = svc._export_formal_f_raw_plan(
        formal_plan_path=formal,
        target_root=target,
        as_of_date="2026-01-05",
        decision_cutoff="2026-01-05T15:01:00+08:00",
    )

    assert first["status"] == "published"
    assert unchanged["status"] == "exists"
    assert rebuilt["status"] == "published"
    assert target.with_name(".2026-01-05.invalid").is_dir()
    current = json.loads((target / "trading_plan_final.json").read_text(encoding="utf-8"))
    assert current["trading_plan"]["orders"] == [{"symbol": "600000.SH"}]


def test_export_formal_f_raw_missing_source_fails_closed(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="formal_f_raw_source_missing_or_invalid"):
        svc._export_formal_f_raw_plan(
            formal_plan_path=tmp_path / "missing.json",
            target_root=tmp_path / "plans" / "R" / "2026-01-05",
            as_of_date="2026-01-05",
            decision_cutoff="2026-01-05T15:01:00+08:00",
        )


@pytest.mark.parametrize("order_values", [[], [1234.5, 678.9]])
def test_f_raw_fallback_compiles_once_against_unified_a_account(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    order_values: list[float],
) -> None:
    from zservices.trading import ai_trading_decision_fallback_compiler as compiler

    source = tmp_path / "plans" / "R" / "2026-01-05"
    target = tmp_path / "plans" / "A" / "fallback" / "2026-01-05"
    for trader in TRADERS:
        target_position = 0.2 if trader == "stable" else 0.1
        _write_json(
            source / f"trading_plan_{trader}.json",
            {
                "plan_metadata": {},
                "trading_plan": {"orders": [{"symbol": "600000.SH", "side": "sell"}]},
                "diagnostics": {
                    "trader": {
                        "rl_serving_summary": {
                            "active_symbols": ["000001.SZ"],
                            "policy_raw_target_rows": [
                                {
                                    "symbol": "000001.SZ",
                                    "rl_target_position_seat_local": target_position,
                                    "rl_current_position_seat_local": 0.0,
                                    "seat_to_account_position_scale": 0.25,
                                }
                            ],
                        }
                    }
                },
            },
        )
    _write_json(
        source / "trading_plan_final.json",
        {
            "plan_metadata": {},
            "trading_plan": {
                "orders": [{"symbol": "600000.SH", "side": "sell"}],
                "total_value": 98765.0,
            },
            "diagnostics": {},
        },
    )
    calls: list[dict[str, object]] = []

    def _build_orders(**kwargs: object) -> tuple[list[dict[str, object]], dict[str, object]]:
        calls.append(dict(kwargs))
        return [
            {
                "symbol": "000001.SZ" if index == 0 else "600000.SH",
                "side": "buy" if index == 0 else "sell",
                "value": value,
                "owner_trader": "A",
                "seat_id": "A",
            }
            for index, value in enumerate(order_values)
        ], {"status": "success"}

    monkeypatch.setattr(compiler, "build_executable_orders_from_signals", _build_orders)
    result = svc._project_raw_plan_to_ai_fallback(
        source_root=source,
        target_root=target,
        as_of_date="2026-01-05",
        decision_cutoff="2026-01-05T15:01:00+08:00",
        account_config={
            "as_of_date": "2026-01-05",
            "total_value": 200000.0,
            "cash": 100000.0,
            "positions": {"600000.SH": {"shares": 300.0}},
            "seats": {"A": {"cash": 100000.0, "positions": {}}},
        },
        account_identity={
            "epoch_id": "a-unified-v1",
            "seed_state_digest": "a" * 64,
        },
        account_root=tmp_path / "accounts" / "A",
        research_root=tmp_path,
        base_generation_config=TradingPlanGenerationConfig(
            max_position_size=0.3,
            target_gross_exposure=0.8,
        ),
        max_position_account=0.4,
        gross_exposure_account=0.8,
    )

    assert result["status"] == "published"
    assert len(calls) == 1
    assert calls[0]["shares_by_symbol"] == {"600000.SH": 300.0}
    signals = calls[0]["signals"]
    assert isinstance(signals, dict)
    assert signals["000001.SZ"]["target_position_account"] == pytest.approx(0.2)
    assert signals["000001.SZ"]["source_traders"] == ["stable"]
    assert signals["600000.SH"]["target_position_account"] == 0.0
    final = json.loads((target / "trading_plan_final.json").read_text(encoding="utf-8"))
    assert svc._plan_payload_uses_unified_a_snapshot(
        final,
        as_of_date="2026-01-05",
    )
    assert svc._plan_root_uses_unified_a_snapshot(
        target,
        as_of_date="2026-01-05",
    )
    assert final["trading_plan"]["source"] == "f_raw_unified_a_account_projection_v1"
    assert final["execution_allowed"] is False
    assert final["alpha_eligible"] is False
    assert final["plan_metadata"]["fallback_compiler_identity"]["compiler_version"] == (
        "f_raw_unified_a_account_projection_v2"
    )
    assert len(final["trading_plan"]["orders"]) == len(order_values)
    assert all(order["seat_id"] == "A" for order in final["trading_plan"]["orders"])
    assert final["trading_plan"]["total_value"] == pytest.approx(sum(order_values))
    assert final["trading_plan"]["status"] == ("success" if order_values else "no_orders")
    for trader in TRADERS:
        payload = json.loads((target / f"trading_plan_{trader}.json").read_text(encoding="utf-8"))
        assert svc._plan_payload_uses_unified_a_snapshot(
            payload,
            as_of_date="2026-01-05",
        )
        assert payload["trading_plan"]["orders"] == []
        assert payload["trading_plan"]["status"] == "source_signals_only"
    final["trading_plan"]["source"] = "legacy_four_seat_projection"
    _write_json(target / "trading_plan_final.json", final)
    rebuilt = svc._project_raw_plan_to_ai_fallback(
        source_root=source,
        target_root=target,
        as_of_date="2026-01-05",
        decision_cutoff="2026-01-05T15:01:00+08:00",
        account_config={
            "as_of_date": "2026-01-05",
            "total_value": 200000.0,
            "cash": 100000.0,
            "positions": {"600000.SH": {"shares": 300.0}},
        },
        account_identity={
            "epoch_id": "a-unified-v1",
            "seed_state_digest": "a" * 64,
        },
        account_root=tmp_path / "accounts" / "A",
        research_root=tmp_path,
        base_generation_config=TradingPlanGenerationConfig(),
        max_position_account=0.4,
        gross_exposure_account=0.8,
    )
    assert rebuilt["status"] == "published"
    assert len(calls) == 2
    assert target.with_name(".2026-01-05.invalid").is_dir()

    reused = svc._project_raw_plan_to_ai_fallback(
        source_root=source,
        target_root=target,
        as_of_date="2026-01-05",
        decision_cutoff="2026-01-05T15:01:00+08:00",
        account_config={
            "as_of_date": "2026-01-05",
            "total_value": 200000.0,
            "cash": 100000.0,
            "positions": {"600000.SH": {"shares": 300.0}},
        },
        account_identity={
            "epoch_id": "a-unified-v1",
            "seed_state_digest": "a" * 64,
        },
        account_root=tmp_path / "accounts" / "A",
        research_root=tmp_path,
        base_generation_config=TradingPlanGenerationConfig(),
        max_position_account=0.4,
        gross_exposure_account=0.8,
    )
    assert reused["status"] == "exists"
    assert len(calls) == 2

    changed_config = svc._project_raw_plan_to_ai_fallback(
        source_root=source,
        target_root=target,
        as_of_date="2026-01-05",
        decision_cutoff="2026-01-05T15:01:00+08:00",
        account_config={
            "as_of_date": "2026-01-05",
            "total_value": 200000.0,
            "cash": 100000.0,
            "positions": {"600000.SH": {"shares": 300.0}},
        },
        account_identity={
            "epoch_id": "a-unified-v1",
            "seed_state_digest": "a" * 64,
        },
        account_root=tmp_path / "accounts" / "A",
        research_root=tmp_path,
        base_generation_config=TradingPlanGenerationConfig(max_orders_per_trader=4),
        max_position_account=0.4,
        gross_exposure_account=0.8,
    )
    assert changed_config["status"] == "published"
    assert len(calls) == 3


@pytest.mark.parametrize("value", [None, 0.0, float("nan"), float("inf")])
def test_a_order_value_contract_rejects_non_positive_or_non_finite(value: object) -> None:
    from zservices.trading import ai_trading_decision_fallback_compiler as compiler

    with pytest.raises(ValueError, match="a_order_value_invalid:0"):
        compiler._sum_positive_order_values(  # noqa: SLF001 - boundary contract unit test
            [{"value": value}],
            error_code="a_order_value_invalid",
        )


def test_formal_market_env_evidence_is_bound_to_the_historical_plan(tmp_path: Path) -> None:
    formal = tmp_path / "formal.json"
    evidence = {
        "status": "success",
        "as_of_date": "2026-01-05",
        "model_version": "market_env_v1",
    }
    _write_json(formal, {"plan_metadata": {"as_of_date": "2026-01-05"}, "diagnostics": {"market_env": evidence}})

    bound = svc._formal_market_env_evidence(
        formal_plan_path=formal,
        as_of_date="2026-01-05",
    )

    assert bound["model_version"] == "market_env_v1"
    assert bound["replay_bound"] is True


def test_formal_market_env_evidence_missing_is_explicitly_unavailable(tmp_path: Path) -> None:
    formal = tmp_path / "formal.json"
    _write_json(formal, {"plan_metadata": {"as_of_date": "2026-01-05"}, "diagnostics": {}})

    bound = svc._formal_market_env_evidence(
        formal_plan_path=formal,
        as_of_date="2026-01-05",
    )

    assert bound["status"] == "unavailable"
    assert bound["replay_bound"] is True


def test_prepare_day_uses_isolated_r_and_a_accounts_then_publishes_outbox(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    selector = project / "selector.json"
    formal = project / "formal.json"
    _write_json(selector, {"as_of_date": "2026-01-05"})
    _write_json(
        formal,
        {
            "plan_metadata": {
                "as_of_date": "2026-01-05",
                "generated_at": "2026-01-05T15:01:00+08:00",
            }
        },
    )
    _patch_enabled_policy(monkeypatch)
    observed_lanes: list[str] = []

    def _ensure(**kwargs: object) -> tuple[dict[str, object], dict[str, object]]:
        lane = str(kwargs["lane_id"])
        observed_lanes.append(lane)
        _write_json(
            research / "accounts" / lane / "account_snapshot_history" / "2026-01-05_account_snapshot.json",
            {"status": "ok", "as_of_date": "2026-01-05"},
        )
        return {
            "cash": 100000.0,
            "seats": {},
            "research_account_identity": {
                "lane_id": lane,
                "seed_state_digest": "same-seed",
                "research_only": True,
            },
        }, {"status": "seeded"}

    def _account_input(**kwargs: object) -> tuple[dict[str, object], dict[str, object], list[str]]:
        lane = Path(str(kwargs["a_track_account_root"])).name
        return {}, {"lane_id": lane, "seed_state_digest": "same-seed"}, []

    monkeypatch.setattr(svc, "_ensure_lane_account_for_day", _ensure)
    monkeypatch.setattr(svc, "build_ai_trading_decision_account_input", _account_input)
    raw_calls: list[str] = []

    def _export_raw(**kwargs: object) -> dict[str, object]:
        raw_calls.append("export")
        target = Path(str(kwargs["target_root"]))
        _write_plan_root(target, as_of_date=str(kwargs.get("as_of_date", "2026-01-05")), plan_kind="f_raw")
        return {"status": "published", "path": target.as_posix(), "source_lane": "F_RAW"}

    def _project_fallback(**kwargs: object) -> dict[str, object]:
        raw_calls.append("project")
        target = Path(str(kwargs["target_root"]))
        _write_plan_root(target, as_of_date=str(kwargs.get("as_of_date", "2026-01-05")), plan_kind="a_fallback")
        return {"status": "published", "path": target.as_posix(), "source_lane": "F_RAW"}

    monkeypatch.setattr(svc, "_export_formal_f_raw_plan", _export_raw)
    monkeypatch.setattr(svc, "_project_raw_plan_to_ai_fallback", _project_fallback)
    monkeypatch.setattr(svc, "build_ai_trading_decision_request", lambda **_kwargs: _compact_request())
    monkeypatch.setattr(
        svc,
        "publish_ai_trading_decision_outbox",
        lambda **_kwargs: {"status": "published", "request_id": REQUEST_ID},
    )

    result = svc.prepare_ai_trading_decision_shadow_day(
        as_of_date="2026-01-05",
        selector_snapshot_path=selector,
        seed_account_root=project / "seed",
        project_root=project,
        research_root=research,
        formal_plan_path=formal,
    )

    assert result["status"] == "prepared"
    assert observed_lanes == ["A"]
    assert result["outbox"] == {"status": "published", "request_id": REQUEST_ID}


@pytest.mark.parametrize(
    "prior_status,receipt_exists,final_permission,has_order_limit",
    [("ok", False, True, True), ("ok", False, True, False),
     ("missing", False, True, True), ("ok", True, True, True),
     ("ok", False, False, False), ("ok", False, None, False)],
)
def test_prepare_freezes_order_and_positive_unchanged_holding_symbols(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, prior_status: str, receipt_exists: bool,
    final_permission: bool | None, has_order_limit: bool,
) -> None:
    import pandas as pd

    project, research = _project_and_research(tmp_path)
    calendar_path = project / "trad_data" / "unified" / "trading_calendar.csv"
    calendar_path.parent.mkdir(parents=True)
    calendar_path.write_text("cal_date,is_open\n20260105,1\n20260106,1\n", encoding="utf-8")
    monkeypatch.chdir(project)
    _patch_enabled_policy(monkeypatch)
    selector, formal = project / "selector.json", project / "formal.json"
    _write_json(selector, {"as_of_date": "2026-01-06"})
    _write_json(formal, {"plan_metadata": {
        "as_of_date": "2026-01-06", "generated_at": "2026-01-06T15:01:00+08:00",
    }})
    _write_json(research / "accounts/A/account_snapshot_history/2026-01-05_account_snapshot.json", {
        "status": prior_status, "as_of_date": "2026-01-05",
        "positions": {"000001.SZ": {"shares": 100.0}, "000003.SZ": {"shares": 0.0}},
    })
    plan_root = research / "plans/A/validated/2026-01-05" / REQUEST_ID
    final: dict[str, object] = {
        "trading_plan": {"orders": [{"symbol": "000002.SZ", "action": "buy", "quantity": 100.0}]},
    }
    if final_permission is not None:
        final["execution_allowed"] = final_permission
    _write_json(plan_root / "trading_plan_final.json", final)
    _write_json(research / "execution_selections/A/2026-01-06.json", {
        "selection_source": "validated", "execution_allowed": True,
    })
    monkeypatch.setattr(svc, "_ensure_selection_for_account_advance", lambda **kwargs: None)
    monkeypatch.setattr(svc, "_load_sealed_selection_plan_root", lambda **kwargs: plan_root)
    monkeypatch.setattr(
        svc, "load_unified_a_execution_receipt",
        lambda **kwargs: {"status": "completed"} if receipt_exists else None,
    )
    if receipt_exists:
        monkeypatch.setattr(
            svc, "build_named_seat_execution_market_snapshot",
            lambda **kwargs: pytest.fail("receipt recovery must not rebuild frozen market"),
        )
        monkeypatch.setattr(
            svc, "_write_immutable_json",
            lambda *args, **kwargs: pytest.fail("receipt recovery must not replace frozen market"),
        )
    read_symbols: list[str] = []

    class Market:
        def get_stock_data(self, symbol: str, **kwargs: object) -> pd.DataFrame:
            read_symbols.append(symbol)
            return pd.DataFrame({
                "open": [10.0, 10.0], "high": [10.0, 11.0], "low": [10.0, 10.0],
                "close": [10.0, 11.0], "volume": [100000.0, 100000.0], "pre_close": [10.0, 10.0],
            }, index=pd.to_datetime(["2026-01-05", "2026-01-06"]))

    monkeypatch.setattr("zservices.trading.named_seat_order_execution.get_local_unified_data_manager", lambda: Market())
    limits = {"000002.SZ": {"up_limit": 11.0, "down_limit": 9.0}} if has_order_limit else {}
    monkeypatch.setattr("zservices.trading.named_seat_order_execution.load_stk_limit_snapshot", lambda day: limits)
    monkeypatch.setattr("zservices.trading.named_seat_order_execution.load_suspend_snapshot", lambda day: {})
    received: list[object] = []

    def stop_before_account_advance(**kwargs: object) -> None:
        received.append(kwargs["execution_market_snapshot"])
        raise RuntimeError("stop_after_real_freeze")

    monkeypatch.setattr(svc, "_ensure_lane_account_for_day", stop_before_account_advance)
    error = "stop_after_real_freeze" if prior_status == "ok" else "shadow_a_prior_snapshot_not_ready"
    if receipt_exists:
        error = "unified_a_execution_receipt_market_snapshot_missing"
    elif final_permission is True and prior_status == "ok" and not has_order_limit:
        error = "shadow_a_execution_order_limits_missing:2026-01-06:000002.SZ"
    with pytest.raises((RuntimeError, ValueError), match=error):
        svc._prepare_ai_trading_decision_shadow_day_unlocked(
            as_of_date="2026-01-06", previous_as_of_date="2026-01-05",
            selector_snapshot_path=selector, seed_account_root=project / "seed",
            project_root=project, research_root=research, formal_plan_path=formal,
        )
    snapshot_path = research / "execution_market_snapshots/2026-01-06.json"
    if final_permission is not True:
        assert not snapshot_path.exists()
        assert received == [None]
        assert read_symbols == []
    elif prior_status == "ok" and not receipt_exists:
        assert read_symbols == ["000001.SZ", "000002.SZ"]
        if has_order_limit:
            frozen = json.loads(snapshot_path.read_text(encoding="utf-8"))
            assert frozen["daily_by_symbol"].keys() == {"000001.SZ", "000002.SZ"}
            assert received == [frozen]
        else:
            assert not snapshot_path.exists()
            assert received == []
    else:
        assert not snapshot_path.exists()
        assert received == []
        assert read_symbols == []


def test_prepare_real_exporter_quarantines_stale_r_and_publishes_real_outbox(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.preflight.ai_trading_decision_request_service import (
        AI_INPUT_ALLOWLIST_VERSION,
        AI_INPUT_SCHEMA_VERSION,
        AI_REQUEST_SCHEMA_VERSION,
        calculate_ai_input_fingerprint,
    )
    from zservices.trading import ai_trading_decision_fallback_compiler as compiler

    project, research = _project_and_research(tmp_path)
    repo_root = Path(__file__).resolve().parents[4]
    policy = json.loads((repo_root / "config" / "ai_trading_decision_policy.json").read_text(encoding="utf-8"))
    policy["enabled"] = True
    policy_path = project / "config" / "ai_trading_decision_policy.json"
    _write_json(policy_path, policy)
    bundle_paths = [
        *policy["skill_paths"],
        *policy["reference_paths"],
        policy["output_schema_path"],
    ]
    for relative_path in bundle_paths:
        source = repo_root / str(relative_path)
        target = project / str(relative_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.read_bytes())

    selector = project / "selector.json"
    formal = project / "formal.json"
    _write_json(selector, {"as_of_date": "2026-01-05"})
    _write_json(
        formal,
        {
            "plan_metadata": {
                "as_of_date": "2026-01-05",
                "generated_at": "2026-01-05T15:01:00+08:00",
            },
            "diagnostics": {
                "per_trader": {
                    trader: {
                        "rl_serving_summary": {
                            "active_symbols": [f"00000{index}.SZ"],
                            "policy_raw_target_rows": [
                                {
                                    "symbol": f"00000{index}.SZ",
                                    "rl_target_position_seat_local": 0.0,
                                    "rl_current_position_seat_local": 0.0,
                                    "seat_to_account_position_scale": 0.25,
                                }
                            ],
                        }
                    }
                    for index, trader in enumerate(TRADERS, start=1)
                }
            },
            "trading_plan": {"orders": []},
        },
    )
    stale_r = research / "plans" / "R" / "2026-01-05"
    _write_plan_root(stale_r, plan_kind="a_fallback")
    _write_json(
        research / "accounts" / "A" / "account_snapshot_history" / "2026-01-05_account_snapshot.json",
        {"status": "ok"},
    )

    account_config = {
        "as_of_date": "2026-01-05",
        "cash": 200_000.0,
        "total_value": 200_000.0,
        "positions": {},
        "seats": {"A": {"cash": 200_000.0, "positions": {}}},
        "research_account_identity": {
            "research_only": True,
            "lane_id": "A",
            "epoch_id": "fixture-a-epoch",
            "seed_state_digest": "fixture-seed",
        },
    }
    monkeypatch.setattr(
        svc,
        "_ensure_lane_account_for_day",
        lambda **_kwargs: (account_config, {"status": "already_advanced"}),
    )
    monkeypatch.setattr(
        svc,
        "build_ai_trading_decision_account_input",
        lambda **_kwargs: (
            {},
            {
                "research_only": True,
                "lane_id": "A",
                "epoch_id": "fixture-a-epoch",
                "seed_state_digest": "fixture-seed",
            },
            [],
        ),
    )
    monkeypatch.setattr(
        svc,
        "run_ai_stock_watch_maintenance",
        lambda **_kwargs: {"status": "ok"},
    )
    monkeypatch.setattr(
        compiler,
        "build_executable_orders_from_signals",
        lambda **_kwargs: ([], {"status": "success"}),
    )
    decision_clock = {
        "status": "ready",
        "as_of_date": "2026-01-05",
        "decision_cutoff": "2026-01-05T15:01:00+08:00",
        "execution_date": "2026-01-06",
        "blockers": [],
    }
    model_input = {
        "decision_context": {
            "as_of_date": "2026-01-05",
            "decision_cutoff": "2026-01-05T15:01:00+08:00",
            "execution_date": "2026-01-06",
        },
        "market": {"market_env": {}, "market_breadth": {"crosscheck": {}}},
        "execution_contract": {"cost_model": {}},
        "traders": {
            trader: {
                "selector_topn": [],
                "discovery_candidates": [],
                "policy_raw_target_rows": [],
                "account": {"positions": []},
                "eligible_symbols": [],
                "style_profile": {},
            }
            for trader in TRADERS
        },
        "evidence": {
            "as_of_date": "2026-01-05",
            "sector_resonance": {},
            "symbols": {},
        },
        "evidence_gaps": [],
    }
    compact_request = {
        "schema_version": AI_REQUEST_SCHEMA_VERSION,
        "input_schema_version": AI_INPUT_SCHEMA_VERSION,
        "track_id": "A",
        "research_only": True,
        "write_performed": False,
        "status": "ready",
        "ai_input_fingerprint": calculate_ai_input_fingerprint(
            decision_clock=decision_clock,
            upstream_identity_refs={},
            model_input=model_input,
        ),
        "decision_clock": decision_clock,
        "upstream_identity_refs": {},
        "model_input": model_input,
        "preflight": {"status": "ready", "blockers": [], "warnings": []},
        "leakage_guard": {
            "status": "passed",
            "allowlist_version": AI_INPUT_ALLOWLIST_VERSION,
            "forbidden_paths": [],
        },
        "source_paths": {},
    }
    monkeypatch.setattr(
        svc,
        "build_ai_trading_decision_request",
        lambda **_kwargs: compact_request,
    )

    result = svc.prepare_ai_trading_decision_shadow_day(
        as_of_date="2026-01-05",
        selector_snapshot_path=selector,
        seed_account_root=project / "seed",
        project_root=project,
        research_root=research,
        policy_path=policy_path,
        formal_plan_path=formal,
    )

    assert result["status"] == "prepared"
    assert stale_r.with_name(".2026-01-05.invalid").is_dir()
    rebuilt = json.loads((stale_r / "trading_plan_stable.json").read_text(encoding="utf-8"))
    assert rebuilt["shadow_plan"]["plan_kind"] == "f_raw"
    assert result["plans"]["A"]["status"] == "published"
    outbox = result["outbox"]
    assert outbox["status"] == "published"
    outbox_path = Path(str(outbox["path"]))
    assert outbox_path.is_file()
    envelope = json.loads(outbox_path.read_text(encoding="utf-8"))
    assert envelope["compact_request"] == compact_request


def test_canonical_research_root_rejects_nonformal_seed_account_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    _patch_enabled_policy(monkeypatch)

    with pytest.raises(ValueError, match="ai_shadow_canonical_seed_account_root_invalid"):
        svc.prepare_ai_trading_decision_shadow_day(
            as_of_date="2026-01-05",
            selector_snapshot_path=project / "unused-selector.json",
            seed_account_root=project / "not-formal-account",
            project_root=project,
            research_root=project / svc.DEFAULT_RESEARCH_ROOT,
            formal_plan_path=project / "unused-formal.json",
        )


def test_nondefault_nontest_research_root_rejects_fixture_seed_account_root(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    custom_research_root = project / "runtime_data" / "research" / "custom-shadow"
    formal_account_root = project / "runtime_data" / "accounting"

    assert (
        svc._resolve_seed_account_root(
            project_root=project,
            research_root=custom_research_root,
            seed_account_root=formal_account_root,
        )
        == formal_account_root
    )

    with pytest.raises(ValueError, match="ai_shadow_canonical_seed_account_root_invalid"):
        svc._resolve_seed_account_root(
            project_root=project,
            research_root=custom_research_root,
            seed_account_root=project / "fixture-seed",
        )


def test_existing_lane_epoch_is_not_reseeded_from_later_formal_account_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    account_root = research / "accounts" / "R"
    _write_json(
        account_root / "account_epoch.json",
        {
            "source": "production_aligned_replay.rolling_research_initial_seed_v2",
            "research_only": True,
            "lane_id": "R",
            "seed_state_digest": "original-seed",
            "epoch_id": "research_r_20260105_original",
        },
    )
    _write_json(
        account_root / "account_snapshot_history" / "2026-01-07_account_snapshot.json",
        {"status": "ok", "as_of_date": "2026-01-07"},
    )
    changed_formal_seed = project / "formal-account"
    _write_json(
        changed_formal_seed / "account_snapshot_history" / "2026-01-07_account_snapshot.json",
        {"status": "ok", "as_of_date": "2026-01-07", "cash": 1.0},
    )
    monkeypatch.setattr(
        svc,
        "prepare_rolling_research_account",
        lambda **_kwargs: pytest.fail("an existing lane must not be reseeded"),
    )
    monkeypatch.setattr(
        svc,
        "build_account_config_from_rolling_snapshot",
        lambda **_kwargs: {
            "cash": 100000.0,
            "research_account_identity": {
                "research_only": True,
                "lane_id": "R",
                "seed_state_digest": "original-seed",
            },
        },
    )

    account_config, result = svc._ensure_lane_account_for_day(
        project_root=project,
        research_root=research,
        seed_account_root=changed_formal_seed,
        lane_id="R",
        as_of_date="2026-01-07",
        previous_as_of_date="2026-01-06",
        execution_market_snapshot=None,
    )

    assert account_config["research_account_identity"] == {
        "research_only": True,
        "lane_id": "R",
        "seed_state_digest": "original-seed",
    }
    assert result["status"] == "already_advanced"
    assert result["prepared"] == {
        "status": "existing_epoch",
        "account_snapshot_root": account_root.as_posix(),
        "research_account_identity": {
            "research_only": True,
            "lane_id": "R",
            "seed_state_digest": "original-seed",
        },
        "resumed": True,
        "facts_only": True,
    }


def test_prepare_ignores_retired_r_account_before_selector_validation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    _write_json(
        research / "accounts" / "R" / "account_epoch.json",
        {"research_only": True, "lane_id": "R"},
    )
    _patch_enabled_policy(monkeypatch)

    with pytest.raises(
        ValueError,
        match="canonical_selector_snapshot_missing",
    ):
        svc.prepare_ai_trading_decision_shadow_day(
            as_of_date="2026-01-06",
            selector_snapshot_path=project / "unused-selector.json",
            seed_account_root=project / "unused-seed",
            project_root=project,
            research_root=research,
            formal_plan_path=project / "unused-formal.json",
        )


def test_prepare_cannot_seal_or_carry_across_missing_a_trading_day(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    assert _write_real_request_account(research)
    _patch_enabled_policy(monkeypatch)
    _write_plan_root(research / "plans/A/fallback/2026-01-05")
    selector = project / "selector.json"
    formal = project / "formal.json"
    _write_json(selector, {"as_of_date": "2026-01-07"})
    _write_json(formal, {"plan_metadata": {
        "as_of_date": "2026-01-07", "generated_at": "2026-01-07T17:45:00+08:00",
    }})
    before = _account_guard_fixture_bytes(research)

    class CalendarThroughExecutionDay:
        def get_trading_dates(self, start_date: str, end_date: str) -> list[str]:
            assert (start_date, end_date) == ("2026-01-06", "2026-01-07")
            return ["2026-01-06", "2026-01-07"]

    with pytest.raises(ValueError, match="shadow_a_previous_trading_day_missing:2026-01-06"):
        svc.prepare_ai_trading_decision_shadow_day(
            as_of_date="2026-01-07", selector_snapshot_path=selector,
            seed_account_root=project / "fixture_cash_seed", project_root=project,
            research_root=research, formal_plan_path=formal,
            calendar_service=CalendarThroughExecutionDay(),
        )

    assert _account_guard_fixture_bytes(research) == before


@pytest.mark.parametrize("r_day", [None, "2026-01-02", "2026-01-07"])
def test_previous_day_uses_only_current_a_epoch(tmp_path: Path, r_day: str | None) -> None:
    research = tmp_path / "research"
    _write_json(research / "accounts/A/account_epoch.json", {"seed_as_of_date": "2026-01-05"})
    for day in ("2026-01-02", "2026-01-05", "2026-01-06"):
        _write_json(
            research / f"accounts/A/account_snapshot_history/{day}_account_snapshot.json",
            {"status": "ok"},
        )
    if r_day is not None:
        _write_json(
            research / f"accounts/R/account_snapshot_history/{r_day}_account_snapshot.json",
            {"status": "ok"},
        )
    assert (
        svc._resolve_previous_as_of_date(
            research_root=research,
            as_of_date="2026-01-07",
            explicit_previous_as_of_date=None,
        )
        == "2026-01-06"
    )
    assert (
        svc._resolve_previous_as_of_date(
            research_root=research,
            as_of_date="2026-01-05",
            explicit_previous_as_of_date=None,
        )
        is None
    )
    with pytest.raises(ValueError, match="explicit_previous_as_of_date_mismatch"):
        svc._resolve_previous_as_of_date(
            research_root=research,
            as_of_date="2026-01-07",
            explicit_previous_as_of_date="2026-01-02",
        )
    with pytest.raises(ValueError, match="a_plan_date_before_account_epoch"):
        svc._resolve_previous_as_of_date(
            research_root=research,
            as_of_date="2026-01-04",
            explicit_previous_as_of_date=None,
        )


def test_previous_day_does_not_use_r_to_repair_missing_a_history(tmp_path: Path) -> None:
    research = tmp_path / "research"
    _write_json(research / "accounts/A/account_epoch.json", {"seed_as_of_date": "2026-01-05"})
    _write_json(
        research / "accounts/R/account_snapshot_history/2026-01-05_account_snapshot.json",
        {"status": "ok"},
    )
    with pytest.raises(ValueError, match="a_account_history_missing_for_existing_epoch"):
        svc._resolve_previous_as_of_date(
            research_root=research,
            as_of_date="2026-01-06",
            explicit_previous_as_of_date=None,
        )


@pytest.mark.parametrize(
    ("decision_timing", "alpha_eligible", "recovery_mode", "expected_source"),
    [
        ("premarket", True, "", "validated"),
        ("premarket", False, "", "validated"),
        ("authorized_rerun", False, "", "fallback"),
        ("premarket", False, "authorized_rerun", "fallback"),
    ],
)
def test_execution_selection_prefers_normal_validated_plan_and_is_idempotent(
    tmp_path: Path,
    decision_timing: str,
    alpha_eligible: bool,
    recovery_mode: str,
    expected_source: str,
) -> None:
    project, research = _project_and_research(tmp_path)
    _write_validated_exchange_history(research)
    _write_plan_root(research / "plans" / "A" / "fallback" / "2026-01-05")
    validated = research / "plans" / "A" / "validated" / "2026-01-05" / REQUEST_ID
    _write_plan_root(validated, plan_kind="a_validated", request_id=REQUEST_ID)
    _write_json(
        research / "history" / "2026-01-05" / REQUEST_ID / "manifest.json",
        {
            "status": "validated",
            "research_only": True,
            "request_id": REQUEST_ID,
            "as_of_date": "2026-01-05",
            "decision_timing": decision_timing,
            "alpha_eligible": alpha_eligible,
            "incident_recovery": {"mode": recovery_mode} if recovery_mode else {},
        },
    )
    _write_json(
        research / "inbox" / REQUEST_ID / "validator_receipt.json",
        {"status": "validated", "request_id": REQUEST_ID},
    )

    first = svc.seal_ai_trading_decision_execution_selection(
        project_root=project,
        research_root=research,
        plan_date="2026-01-05",
        execution_date="2026-01-06",
    )
    second = svc.seal_ai_trading_decision_execution_selection(
        project_root=project,
        research_root=research,
        plan_date="2026-01-05",
        execution_date="2026-01-06",
    )

    assert first["selection_source"] == expected_source
    assert first["alpha_eligible"] is (expected_source == "validated" and alpha_eligible)
    assert first["execution_allowed"] is (expected_source == "validated")
    if expected_source == "validated":
        assert first["request_id"] == REQUEST_ID
        assert first["selected_plan_path"] == (f"plans/A/validated/2026-01-05/{REQUEST_ID}")
    else:
        assert first["request_id"] is None
        assert first["selected_plan_path"] == "plans/A/fallback/2026-01-05"
    assert first["write_status"] == "published"
    assert second["write_status"] == "exists"


def test_execution_selection_loads_with_relative_project_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    _write_validated_exchange_history(research)
    _write_plan_root(research / "plans" / "A" / "fallback" / "2026-01-05")
    validated = research / "plans" / "A" / "validated" / "2026-01-05" / REQUEST_ID
    _write_plan_root(validated, plan_kind="a_validated", request_id=REQUEST_ID)
    _write_json(
        research / "history" / "2026-01-05" / REQUEST_ID / "manifest.json",
        {
            "status": "validated",
            "research_only": True,
            "request_id": REQUEST_ID,
            "as_of_date": "2026-01-05",
        },
    )
    _write_json(
        research / "inbox" / REQUEST_ID / "validator_receipt.json",
        {"status": "validated", "request_id": REQUEST_ID},
    )
    monkeypatch.chdir(project)

    sealed = svc.seal_ai_trading_decision_execution_selection(
        project_root=".",
        research_root="ai_trading/test/ai_trading_decision",
        plan_date="2026-01-05",
        execution_date="2026-01-06",
    )
    selected = svc._load_sealed_selection_plan_root(
        research_root=Path("ai_trading/test/ai_trading_decision"),
        plan_date="2026-01-05",
        execution_date="2026-01-06",
    )

    assert sealed["selected_plan_path"] == (f"plans/A/validated/2026-01-05/{REQUEST_ID}")
    assert selected.resolve() == validated.resolve()


def test_execution_selection_accepts_legacy_snapshot_epoch_receipt(
    tmp_path: Path,
) -> None:
    project, research = _project_and_research(tmp_path)
    _write_plan_root(research / "plans" / "A" / "fallback" / "2026-01-05")
    epoch_id = "research_a_20260105_abcdef123456_snapshot_v1"
    _write_json(
        research / "accounts" / "A" / "account_epoch.json",
        {
            "epoch_id": epoch_id,
            "seed_as_of_date": "2026-01-05",
        },
    )
    selected = research / "plans" / "A" / "fallback" / "2026-01-05"
    _write_json(
        research / "execution_selections" / "A" / "2026-01-06.json",
        {
            "account_epoch_id": epoch_id.removesuffix("_snapshot_v1"),
            "execution_date": "2026-01-06",
            "plan_date": "2026-01-05",
            "immutable": True,
            "research_only": True,
            "status": "sealed",
            "track_id": "A",
            "selection_source": "fallback",
            "selected_plan_path": "plans/A/fallback/2026-01-05",
            "selected_plan_content_digest": svc._plan_root_digest(selected),
        },
    )
    loaded = svc._load_sealed_selection_plan_root(
        research_root=research,
        plan_date="2026-01-05",
        execution_date="2026-01-06",
    )
    assert loaded.resolve() == selected.resolve()


def test_execution_selection_skips_stale_validated_artifact(tmp_path: Path) -> None:
    project, research = _project_and_research(tmp_path)
    _write_plan_root(research / "plans" / "A" / "fallback" / "2026-01-05")
    validated = research / "plans" / "A" / "validated" / "2026-01-05" / REQUEST_ID
    _write_plan_root(validated, plan_kind="a_validated", request_id=REQUEST_ID)
    _write_json(
        research / "history" / "2026-01-05" / REQUEST_ID / "manifest.json",
        {
            "status": "stale",
            "research_only": True,
            "request_id": REQUEST_ID,
            "as_of_date": "2026-01-05",
        },
    )
    _write_json(
        research / "inbox" / REQUEST_ID / "validator_receipt.json",
        {"status": "rejected", "request_id": REQUEST_ID},
    )

    selected = svc.seal_ai_trading_decision_execution_selection(
        project_root=project,
        research_root=research,
        plan_date="2026-01-05",
        execution_date="2026-01-06",
    )

    assert selected["selection_source"] == "fallback"

    selection_path = research / "execution_selections" / "A" / "2026-01-06.json"
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    selection["selection_source"] = "validated"
    selection["request_id"] = REQUEST_ID
    selection["selected_plan_path"] = "plans/A/validated/2026-01-05/" + REQUEST_ID
    selection["selected_plan_content_digest"] = svc._plan_root_digest(validated)
    _write_json(selection_path, selection)
    with pytest.raises(ValueError, match="a_execution_selection_validated_artifact_invalid"):
        svc._load_sealed_selection_plan_root(
            research_root=research,
            plan_date="2026-01-05",
            execution_date="2026-01-06",
        )


def test_execution_selection_falls_back_and_rejects_changed_plan(tmp_path: Path) -> None:
    project, research = _project_and_research(tmp_path)
    fallback = research / "plans" / "A" / "fallback" / "2026-01-05"
    _write_plan_root(fallback)
    selected = svc.seal_ai_trading_decision_execution_selection(
        project_root=project,
        research_root=research,
        plan_date="2026-01-05",
        execution_date="2026-01-06",
    )
    assert selected["selection_source"] == "fallback"

    payload = json.loads((fallback / "trading_plan_stable.json").read_text(encoding="utf-8"))
    payload["trading_plan"]["orders"] = [{"symbol": "000001.SZ"}]
    _write_json(fallback / "trading_plan_stable.json", payload)
    with pytest.raises(ValueError, match="immutable_json_content_conflict"):
        svc.seal_ai_trading_decision_execution_selection(
            project_root=project,
            research_root=research,
            plan_date="2026-01-05",
            execution_date="2026-01-06",
        )


def test_execution_selection_accepts_prior_request_bound_fallback_on_prepare_retry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    fallback = research / "plans" / "A" / "fallback" / "2026-01-05"
    _write_plan_root(fallback)
    monkeypatch.setattr(
        svc,
        "_request_identity_from_outbox",
        lambda **_kwargs: {
            "request_id": REQUEST_ID,
            "ai_input_fingerprint": "a" * 64,
            "policy_version": "policy-v1",
            "plan_date": "2026-01-05",
            "execution_date": "2026-01-06",
        },
    )

    finalized = svc.seal_ai_trading_decision_execution_selection(
        project_root=project,
        research_root=research,
        plan_date="2026-01-05",
        execution_date="2026-01-06",
        request_id=REQUEST_ID,
        use_validated=False,
    )
    retried = svc.seal_ai_trading_decision_execution_selection(
        project_root=project,
        research_root=research,
        plan_date="2026-01-05",
        execution_date="2026-01-06",
    )

    assert finalized["selection_source"] == "fallback"
    assert finalized["request_id"] == REQUEST_ID
    assert retried["write_status"] == "exists"
    assert retried["request_id"] == REQUEST_ID


@pytest.mark.parametrize(
    ("current_request", "expected_portfolio_source"),
    [
        (True, "ai_account_portfolio_v2"),
        (False, "max_by_symbol_legacy_v1"),
    ],
)
@pytest.mark.parametrize("order_values", [[], [1234.5, 678.9]])
def test_finalize_materializes_ai_targets_with_public_order_builder(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    current_request: bool,
    expected_portfolio_source: str,
    order_values: list[float],
) -> None:
    project, research = _project_and_research(tmp_path)
    _write_plan_root(research / "plans" / "A" / "fallback" / "2026-01-05")
    fallback_root = research / "plans" / "A" / "fallback" / "2026-01-05"
    for path in svc._plan_files(fallback_root):
        stale_payload = json.loads(path.read_text(encoding="utf-8"))
        stale_payload["trading_plan"]["total_value"] = 98765.0
        stale_payload["diagnostics"] = {
            "fallback_mode": "trader_models",
            "a_fallback_order_adapter": {"order_count": 99},
            "executable_orders": {"order_count": 99},
        }
        stale_payload["trade_gate"] = {
            "evidence": {"plan_summary": {"order_count": 99}}
        }
        stale_payload["trader_evidence"] = {
            "plan_summary": {"order_count": 99}
        }
        _write_json(path, stale_payload)
    _write_validated_exchange_history(
        research,
        current_request=current_request,
    )
    _patch_enabled_policy(monkeypatch)
    monkeypatch.setattr(
        svc,
        "validate_and_publish_ai_trading_decision_response",
        lambda **_kwargs: {"status": "validated"},
    )
    monkeypatch.setattr(
        svc,
        "build_account_config_from_rolling_snapshot",
        lambda **_kwargs: {
            "cash": 200000.0,
            "total_value": 200000.0,
            "seats": {trader: {"positions": {}} for trader in TRADERS},
        },
    )
    monkeypatch.setattr(
        svc,
        "build_replay_plan_generation_config",
        lambda **_kwargs: TradingPlanGenerationConfig(),
    )
    captured_signals: list[dict[str, object]] = []

    def _orders(**kwargs: object) -> tuple[list[dict[str, object]], dict[str, object]]:
        signals = kwargs["signals"]
        assert isinstance(signals, dict)
        captured_signals.extend(dict(item) for item in signals.values())
        signal_rows = list(signals.values())
        return (
            [
                {
                    "symbol": signal_rows[index]["symbol"],
                    "action": "buy" if index == 0 else "sell",
                    "quantity": 100,
                    "value": value,
                    "owner_trader": signal_rows[index]["owner_trader"],
                    "seat_id": signal_rows[index]["seat_id"],
                }
                for index, value in enumerate(order_values)
            ],
            {"status": "success"},
        )

    monkeypatch.setattr(svc, "build_executable_orders_from_signals", _orders)
    staging_root = research / "plans" / "A" / "validated" / "2026-01-05" / f".{REQUEST_ID}.staging"
    staging_root.mkdir(parents=True)
    (staging_root / "interrupted.tmp").write_text("partial", encoding="utf-8")

    result = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=REQUEST_ID,
        project_root=project,
        research_root=research,
    )
    repeated = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=REQUEST_ID,
        project_root=project,
        research_root=research,
    )

    assert result["status"] == "materialized"
    assert not staging_root.exists()
    assert repeated["status"] == "materialized"
    assert repeated["write_status"] == "exists"
    assert len(captured_signals) == 4
    assert all(row["target_position"] == pytest.approx(0.20) for row in captured_signals)
    plan_root = research / "plans" / "A" / "validated" / "2026-01-05" / REQUEST_ID
    stable = json.loads((plan_root / "trading_plan_stable.json").read_text(encoding="utf-8"))
    final = json.loads((plan_root / "trading_plan_final.json").read_text(encoding="utf-8"))
    assert stable["shadow_plan"]["plan_kind"] == "a_validated"
    assert stable["trading_plan"]["source"] == "ai_trading_decision_source_signals_v1"
    assert stable["trading_plan"]["orders"] == []
    assert stable["diagnostics"]["ai_target_order_adapter"]["order_count"] == 0
    assert "fallback_mode" not in stable["diagnostics"]
    assert "a_fallback_order_adapter" not in stable["diagnostics"]
    assert "trade_gate" not in stable
    assert stable["trader_evidence"]["plan_summary"]["order_count"] == 0
    assert len(final["trading_plan"]["orders"]) == len(order_values)
    assert final["trading_plan"]["total_value"] == pytest.approx(sum(order_values))
    assert final["trading_plan"]["status"] == ("success" if order_values else "no_orders")
    assert final["trading_plan"]["source"] == "ai_trading_decision_target_converter_v1"
    assert final["execution_allowed"] is True
    assert final["alpha_eligible"] is True
    assert final["diagnostics"]["ai_target_order_adapter"]["execution_scope"] == "unified_a_account"
    assert final["diagnostics"]["ai_target_order_adapter"]["order_count"] == len(order_values)
    assert final["diagnostics"]["executable_orders"]["order_count"] == len(order_values)
    assert "fallback_mode" not in final["diagnostics"]
    assert "a_fallback_order_adapter" not in final["diagnostics"]
    assert final["trader_evidence"]["plan_summary"]["order_count"] == len(order_values)
    assert final["trade_gate"]["evidence"]["plan_summary"]["order_count"] == len(order_values)
    assert final["plan_metadata"]["portfolio_target_source"] == (
        expected_portfolio_source
    )
    for trader in TRADERS:
        source_payload = json.loads(
            (plan_root / f"trading_plan_{trader}.json").read_text(encoding="utf-8")
        )
        assert source_payload["execution_allowed"] is False
        assert source_payload["alpha_eligible"] is True
    selection_path = research / "execution_selections" / "A" / "2026-01-06.json"
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    assert selection["selection_source"] == "validated"
    assert selection["request_id"] == REQUEST_ID


@pytest.mark.parametrize("seal_before_interrupt", [False, True])
@pytest.mark.parametrize("tamper", ["none", "plan", "other_request"])
def test_finalize_resumes_after_plan_publish_before_receipt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    seal_before_interrupt: bool,
    tamper: str,
) -> None:
    project, research = _project_and_research(tmp_path)
    _write_plan_root(research / "plans" / "A" / "fallback" / "2026-01-05")
    _write_validated_exchange_history(research)
    _patch_enabled_policy(monkeypatch)
    monkeypatch.setattr(
        svc,
        "validate_and_publish_ai_trading_decision_response",
        lambda **_kwargs: {"status": "validated"},
    )
    monkeypatch.setattr(
        svc,
        "build_account_config_from_rolling_snapshot",
        lambda **_kwargs: {},
    )
    monkeypatch.setattr(
        svc,
        "build_replay_plan_generation_config",
        lambda **_kwargs: TradingPlanGenerationConfig(),
    )
    monkeypatch.setattr(
        svc,
        "_build_validated_plan_payloads",
        lambda **_kwargs: {
            f"trading_plan_{trader}.json": _shadow_plan_payload(
                trader=trader,
                as_of_date="2026-01-05",
                plan_kind="a_validated",
                request_id=REQUEST_ID,
            )
            for trader in (*TRADERS, "final")
        },
    )
    real_seal = svc._seal_selection_for_finalize

    def _interrupt_before_selection(
        *,
        project_root: Path,
        research_root: Path,
        plan_date: str,
        execution_date: str,
        request_id: str,
        use_validated: bool,
        reuse_existing: bool = False,
    ) -> dict[str, object]:
        if seal_before_interrupt:
            real_seal(
                project_root=project_root,
                research_root=research_root,
                plan_date=plan_date,
                execution_date=execution_date,
                request_id=request_id,
                use_validated=use_validated,
                reuse_existing=reuse_existing,
            )
        raise RuntimeError("simulated_interruption_after_publish")

    monkeypatch.setattr(svc, "_seal_selection_for_finalize", _interrupt_before_selection)
    with pytest.raises(RuntimeError, match="simulated_interruption_after_publish"):
        svc.finalize_ai_trading_decision_shadow_plan(
            request_id=REQUEST_ID,
            project_root=project,
            research_root=research,
        )

    plan_root = research / "plans" / "A" / "validated" / "2026-01-05" / REQUEST_ID
    prior_digest = svc._plan_root_digest(plan_root)
    monkeypatch.setattr(svc, "_seal_selection_for_finalize", real_seal)
    selection_path = research / "execution_selections" / "A" / "2026-01-06.json"
    if seal_before_interrupt and tamper == "plan":
        (plan_root / "trading_plan_stable.json").write_text("{}", encoding="utf-8")
        with pytest.raises(ValueError, match="a_execution_selection_plan_content_changed"):
            svc.finalize_ai_trading_decision_shadow_plan(
                request_id=REQUEST_ID,
                project_root=project,
                research_root=research,
            )
        return
    if seal_before_interrupt and tamper == "other_request":
        selected = json.loads(selection_path.read_text(encoding="utf-8"))
        selected["request_id"] = "req-20260105-other123"
        _write_json(selection_path, selected)
        result = svc.finalize_ai_trading_decision_shadow_plan(
            request_id=REQUEST_ID,
            project_root=project,
            research_root=research,
        )
        assert result["status"] == "late_after_execution_seal"
        assert json.loads(selection_path.read_text(encoding="utf-8")) == selected
        assert svc._plan_root_digest(plan_root) == prior_digest
        return
    result = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=REQUEST_ID,
        project_root=project,
        research_root=research,
    )
    repeated = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=REQUEST_ID,
        project_root=project,
        research_root=research,
    )

    assert result["status"] == "materialized"
    assert result["execution_selection"]["selection_source"] == "validated"
    assert result["account_write_performed"] is False
    assert repeated["status"] == "materialized"
    assert repeated["write_status"] == "exists"
    assert svc._plan_root_digest(plan_root) == prior_digest


@pytest.mark.parametrize(
    ("target_weight", "held_shares", "has_price", "expect_missing_price"),
    [
        (0.0, 0.0, False, False),
        (0.0, 0.0, True, False),
        (0.2, 0.0, False, True),
        (0.0, 1000.0, False, True),
        (0.0, 1000.0, True, False),
    ],
)
def test_validated_zero_unheld_target_remains_audit_only_without_price(
    tmp_path: Path,
    target_weight: float,
    held_shares: float,
    has_price: bool,
    expect_missing_price: bool,
) -> None:
    project, research = _project_and_research(tmp_path)
    fallback = research / "plans" / "A" / "fallback" / "2026-01-05"
    _write_plan_root(fallback)
    compact = _compact_request()
    compact["schema_version"] = svc.AI_REQUEST_SCHEMA_VERSION
    model_input = compact["model_input"]
    assert isinstance(model_input, dict)
    evidence = model_input["evidence"]
    assert isinstance(evidence, dict)
    symbols = evidence["symbols"]
    assert isinstance(symbols, dict)
    symbol = "000001.SZ"
    if not has_price:
        symbols.pop(symbol)
    target = _target_plan(include_account_portfolio=True)
    portfolio = target["portfolio_targets"]
    assert isinstance(portfolio, list)
    portfolio[0]["target_position_account"] = target_weight
    account = {
        "as_of_date": "2026-01-05",
        "cash": 190000.0 if held_shares else 200000.0,
        "total_value": 200000.0,
        "positions": {
            symbol: {
                "shares": held_shares,
                "sellable_shares": held_shares,
                "locked_shares_today": 0.0,
                "cost_price": 10.0,
            }
        } if held_shares else {},
    }
    kwargs = {
        "request_id": REQUEST_ID,
        "compact_request": compact,
        "target_plan": target,
        "fallback_root": fallback,
        "account_config": account,
        "account_root": research / "accounts" / "A",
        "research_root": research,
        "generation_config": TradingPlanGenerationConfig(),
        "policy_version": "policy-v1",
    }
    if expect_missing_price:
        with pytest.raises(ValueError, match="validated_plan_frozen_price_missing:000001.SZ"):
            svc._build_validated_plan_payloads(**kwargs)
        return
    payloads = svc._build_validated_plan_payloads(**kwargs)
    final = payloads["trading_plan_final.json"]
    signals = final["signals"]
    assert isinstance(signals, list)
    audited = [row for row in signals if row["symbol"] == symbol]
    assert len(audited) == 1
    assert audited[0]["target_position_account"] == target_weight
    orders = final["trading_plan"]["orders"]
    matching_orders = [row for row in orders if row["symbol"] == symbol]
    diagnostics = final["diagnostics"]["executable_orders"]
    assert diagnostics["missing_price_count"] == 0
    if held_shares:
        assert len(matching_orders) == 1
        assert matching_orders[0]["action"] == "sell"
    else:
        assert matching_orders == []


def test_finalize_rechecks_existing_receipt_before_reporting_materialized(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    _patch_enabled_policy(monkeypatch)
    inbox = research / "inbox" / REQUEST_ID
    _write_json(
        inbox / "shadow_finalize_receipt.json",
        {
            "schema_version": svc.AI_SHADOW_FINALIZE_RECEIPT_SCHEMA_VERSION,
            "status": "materialized",
            "request_id": REQUEST_ID,
            "research_only": True,
            "track_id": "A",
        },
    )
    monkeypatch.setattr(
        svc,
        "validate_and_publish_ai_trading_decision_response",
        lambda **_kwargs: {
            "status": "rejected",
            "errors": ["runner_required_flags_mismatch"],
        },
    )

    result = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=REQUEST_ID,
        project_root=project,
        research_root=research,
    )

    assert result["status"] == "validation_rejected"
    assert result["account_write_performed"] is False
    assert result["validation"]["errors"] == ["runner_required_flags_mismatch"]
    assert result["existing_finalize_receipt"]["status"] == "materialized"


def test_finalize_terminal_rejection_seals_named_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    _write_plan_root(research / "plans" / "A" / "fallback" / "2026-01-05")
    _write_validated_exchange_history(research)
    _write_json(
        research / "inbox" / REQUEST_ID / "runner_receipt.json",
        {"request_id": REQUEST_ID, "status": "failed"},
    )
    _patch_enabled_policy(monkeypatch)
    monkeypatch.setattr(
        svc,
        "validate_and_publish_ai_trading_decision_response",
        lambda **_kwargs: {"status": "rejected", "errors": ["runner_failed"]},
    )

    result = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=REQUEST_ID,
        project_root=project,
        research_root=research,
    )

    assert result["status"] == "validation_rejected"
    selection = result["execution_selection"]
    assert isinstance(selection, dict)
    assert selection["selection_source"] == "fallback"
    assert selection["request_id"] == REQUEST_ID
    assert selection["ai_input_fingerprint"] == "a" * 64
    assert selection["policy_version"] == "policy-v1"


@pytest.mark.parametrize("validated_competitor", [False, True])
@pytest.mark.parametrize(
    ("observed_at", "authorized_rerun", "expected_sealed"),
    [
        ("2026-01-06T01:09:59+00:00", False, False),
        ("2026-01-06T01:10:00+00:00", False, True),
        ("2026-01-06T01:15:00+00:00", False, True),
        ("2026-01-05T01:15:00+00:00", False, False),
        ("2026-01-07T01:15:00+00:00", False, False),
        ("2026-01-06T01:15:00+00:00", True, False),
    ],
)
def test_finalize_early_rejection_closes_only_current_normal_execution_window(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    observed_at: str,
    authorized_rerun: bool,
    expected_sealed: bool,
    validated_competitor: bool,
) -> None:
    project, research = _project_and_research(tmp_path)
    _write_plan_root(research / "plans" / "A" / "fallback" / "2026-01-05")
    _write_validated_exchange_history(research)
    competitor_id = "req-20260105-valid-new"
    if validated_competitor:
        current_outbox = json.loads(
            (research / "outbox" / f"{REQUEST_ID}.json").read_text(encoding="utf-8")
        )
        _write_json(
            research / "outbox" / f"{competitor_id}.json",
            {**current_outbox, "request_id": competitor_id},
        )
        _write_plan_root(
            research / "plans" / "A" / "validated" / "2026-01-05" / competitor_id,
            plan_kind="a_validated",
            request_id=competitor_id,
        )
        _write_json(
            research / "history" / "2026-01-05" / competitor_id / "manifest.json",
            {
                "status": "validated",
                "research_only": True,
                "request_id": competitor_id,
                "as_of_date": "2026-01-05",
            },
        )
        _write_json(
            research / "inbox" / competitor_id / "validator_receipt.json",
            {"status": "validated", "request_id": competitor_id},
        )
    if authorized_rerun:
        outbox_path = research / "outbox" / f"{REQUEST_ID}.json"
        outbox = json.loads(outbox_path.read_text(encoding="utf-8"))
        outbox["incident_recovery"] = {"mode": "authorized_rerun"}
        _write_json(outbox_path, outbox)
    _write_json(
        research / "inbox" / REQUEST_ID / "runner_receipt.json",
        {
            "request_id": REQUEST_ID,
            "status": "success",
            "started_at": "2026-01-06T00:35:00+00:00",
            "finished_at": "2026-01-06T00:40:00+00:00",
        },
    )
    runner_path = research / "inbox" / REQUEST_ID / "runner_receipt.json"
    original_runner = runner_path.read_bytes()
    _patch_enabled_policy(monkeypatch)
    monkeypatch.setattr(
        svc,
        "_load_policy_if_enabled",
        lambda **_kwargs: {
            "enabled": True,
            "policy_version": "policy-v1",
            "portfolio_max_position_account": 0.4,
            "portfolio_gross_exposure_account": 0.8,
            "premarket_timezone": "Asia/Shanghai",
            "premarket_window_start": "06:30",
            "premarket_deadline": "09:10",
        },
    )
    monkeypatch.setattr(
        svc,
        "validate_and_publish_ai_trading_decision_response",
        lambda **_kwargs: {"status": "rejected", "errors": ["semantic_rejection"]},
    )

    result = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=REQUEST_ID,
        project_root=project,
        research_root=research,
        now=datetime.fromisoformat(observed_at),
    )

    assert result["status"] == "validation_rejected"
    assert result["account_write_performed"] is False
    assert runner_path.read_bytes() == original_runner
    selection_path = research / "execution_selections" / "A" / "2026-01-06.json"
    finalize_path = research / "inbox" / REQUEST_ID / "shadow_finalize_receipt.json"
    assert selection_path.exists() is expected_sealed
    assert finalize_path.exists() is expected_sealed
    if not expected_sealed:
        assert result["execution_selection"] == {}
        assert result["write_status"] == "retryable_before_deadline"
        return
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    assert selection["selection_source"] == ("validated" if validated_competitor else "fallback")
    assert selection["execution_allowed"] is validated_competitor
    assert selection["alpha_eligible"] is validated_competitor
    if validated_competitor:
        assert selection["request_id"] == competitor_id
    original_selection = selection_path.read_bytes()
    repeated = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=REQUEST_ID,
        project_root=project,
        research_root=research,
        now=datetime.fromisoformat(observed_at),
    )
    assert repeated["write_status"] == "exists"
    assert selection_path.read_bytes() == original_selection


def test_finalize_rejection_reuses_existing_execution_selection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    identity = _write_real_request_account(research)
    _write_plan_root(research / "plans" / "A" / "fallback" / "2026-01-05")
    existing_request_id = "req-20260105-existing1"
    rejected_request_id = "req-20260105-rejected1"
    _patch_enabled_policy(monkeypatch)
    monkeypatch.setattr(
        svc,
        "_request_identity_from_outbox",
        lambda **_kwargs: {
            "request_id": existing_request_id,
            "ai_input_fingerprint": "a" * 64,
            "policy_version": "policy-v1",
            "plan_date": "2026-01-05",
            "execution_date": "2026-01-06",
        },
    )
    svc.seal_ai_trading_decision_execution_selection(
        project_root=project,
        research_root=research,
        plan_date="2026-01-05",
        execution_date="2026-01-06",
        request_id=existing_request_id,
        use_validated=False,
    )
    selection_path = research / "execution_selections" / "A" / "2026-01-06.json"
    original_selection = json.loads(selection_path.read_text(encoding="utf-8"))
    _write_json(
        research / "outbox" / f"{rejected_request_id}.json",
        {
            "request_id": rejected_request_id,
            "compact_request": {**_compact_request(), "upstream_identity_refs": {"account_state": identity}},
            "policy": {"policy_version": "policy-v1"},
        },
    )
    _write_json(
        research / "inbox" / rejected_request_id / "runner_receipt.json",
        {"request_id": rejected_request_id, "status": "failed"},
    )
    monkeypatch.setattr(
        svc,
        "validate_and_publish_ai_trading_decision_response",
        lambda **_kwargs: {"status": "rejected", "errors": ["runner_failed"]},
    )

    result = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=rejected_request_id,
        project_root=project,
        research_root=research,
    )

    assert result["status"] == "validation_rejected"
    selection = result["execution_selection"]
    assert isinstance(selection, dict)
    assert selection["write_status"] == "exists"
    assert selection["selection_resolution"] == "already_sealed"
    assert selection["request_id"] == existing_request_id
    assert json.loads(selection_path.read_text(encoding="utf-8")) == original_selection
    receipt = json.loads((research / "inbox" / rejected_request_id / "shadow_finalize_receipt.json").read_text(encoding="utf-8"))
    assert receipt["status"] == "validation_rejected"
    assert receipt["account_write_performed"] is False


def test_finalize_records_late_response_without_materializing_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    _write_plan_root(research / "plans" / "A" / "fallback" / "2026-01-05")
    _write_validated_exchange_history(research)
    svc.seal_ai_trading_decision_execution_selection(
        project_root=project,
        research_root=research,
        plan_date="2026-01-05",
        execution_date="2026-01-06",
    )
    _patch_enabled_policy(monkeypatch)
    monkeypatch.setattr(
        svc,
        "validate_and_publish_ai_trading_decision_response",
        lambda **_kwargs: {"status": "validated"},
    )
    monkeypatch.setattr(
        svc,
        "build_executable_orders_from_signals",
        lambda **_kwargs: pytest.fail("late response must not build orders"),
    )

    result = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=REQUEST_ID,
        project_root=project,
        research_root=research,
    )

    assert result["status"] == "late_after_execution_seal"
    assert result["selection_exists"] is True
    assert result["account_write_performed"] is False
    assert not (research / "plans" / "A" / "validated" / "2026-01-05" / REQUEST_ID).exists()


def _patch_recovery_materialization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_enabled_policy(monkeypatch)
    monkeypatch.setattr(
        svc,
        "validate_and_publish_ai_trading_decision_response",
        lambda **_kwargs: {"status": "validated"},
    )
    monkeypatch.setattr(
        svc,
        "build_account_config_from_rolling_snapshot",
        lambda **_kwargs: {},
    )
    monkeypatch.setattr(
        svc,
        "build_replay_plan_generation_config",
        lambda **_kwargs: TradingPlanGenerationConfig(),
    )

    def _payloads(**kwargs: object) -> dict[str, dict[str, object]]:
        plan_kind = str(kwargs.get("plan_kind") or "a_validated")
        return {
            f"trading_plan_{trader}.json": _shadow_plan_payload(
                trader=trader,
                as_of_date="2026-01-05",
                plan_kind=plan_kind,
                request_id=REQUEST_ID,
            )
            for trader in (*TRADERS, "final")
        }

    monkeypatch.setattr(svc, "_build_validated_plan_payloads", _payloads)


def _setup_authorized_rerun_before_execution_state(
    tmp_path: Path,
) -> tuple[Path, Path, Path, Path]:
    project, research = _project_and_research(tmp_path)
    _write_plan_root(research / "plans" / "A" / "fallback" / "2026-01-05")
    target_root = (
        research / "plans" / "A" / "validated" / "2026-01-05" / REQUEST_ID
    )
    _write_plan_root(target_root, plan_kind="a_validated", request_id=REQUEST_ID)
    _write_validated_exchange_history(
        research,
        decision_timing="authorized_rerun",
    )
    svc.seal_ai_trading_decision_execution_selection(
        project_root=project,
        research_root=research,
        plan_date="2026-01-05",
        execution_date="2026-01-06",
    )
    account_root = research / "accounts" / "A"
    return project, research, account_root, target_root


@pytest.mark.parametrize(
    ("finished_at", "validated_at", "expected"),
    [
        ("2026-01-06T01:29:00+00:00", "2026-01-06T09:29:01+08:00", None),
        ("2026-01-06T09:29:00+08:00", "2026-01-06T09:30:00+08:00", "a_execution_selection_not_ready_before_open"),
        ("2026-01-06T09:31:00+08:00", "2026-01-06T09:31:01+08:00", "a_execution_selection_not_ready_before_open"),
        ("2026-01-06T09:29:00", "2026-01-06T09:29:01+08:00", "a_execution_selection_open_timing_unavailable"),
        ("2026-01-06T09:29:00+08:00", "", "a_execution_selection_open_timing_unavailable"),
    ],
)
def test_authorized_rerun_open_timing_requires_validated_decision_before_open(
    tmp_path: Path,
    finished_at: str,
    validated_at: str,
    expected: str | None,
) -> None:
    research = tmp_path / "research"
    _write_json(
        research / "inbox" / REQUEST_ID / "runner_receipt.json",
        {"status": "success", "request_id": REQUEST_ID, "finished_at": finished_at},
    )
    _write_json(
        research / "inbox" / REQUEST_ID / "validator_receipt.json",
        {"status": "validated", "request_id": REQUEST_ID, "validated_at": validated_at},
    )
    selection = {
        "decision_timing": "authorized_rerun",
        "request_id": REQUEST_ID,
        "plan_date": "2026-01-05",
        "execution_date": "2026-01-06",
    }
    assert validate_ai_execution_selection_open_timing(
        research_root=research, selection=selection
    ) == expected


@pytest.mark.parametrize("request_id", ["../invalid", "invalid:request", "short"])
def test_authorized_rerun_open_timing_missing_identity_fails_closed(
    tmp_path: Path, request_id: str
) -> None:
    selection = {
        "decision_timing": "authorized_rerun",
        "request_id": request_id,
        "plan_date": "2026-01-05",
        "execution_date": "2026-01-06",
    }
    assert validate_ai_execution_selection_open_timing(
        research_root=tmp_path, selection=selection
    ) == "a_execution_selection_open_timing_unavailable"


@pytest.mark.parametrize("existing_selection", [True, False])
@pytest.mark.parametrize("recovery_marker", ["decision_timing", "incident_recovery"])
def test_exact_request_seal_rejects_uncommitted_recovery_without_writes(
    tmp_path: Path,
    existing_selection: bool,
    recovery_marker: str,
) -> None:
    project, research, account_root, _target_root = (
        _setup_authorized_rerun_before_execution_state(tmp_path)
    )
    manifest_path = research / "history" / "2026-01-05" / REQUEST_ID / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["decision_timing"] = "premarket"
    manifest["incident_recovery"] = {}
    if recovery_marker == "decision_timing":
        manifest["decision_timing"] = "authorized_rerun"
    else:
        manifest["incident_recovery"] = {"mode": "authorized_rerun"}
    _write_json(manifest_path, manifest)
    selection_path = research / "execution_selections" / "A" / "2026-01-06.json"
    if not existing_selection:
        selection_path.unlink()
    selection_before = selection_path.read_bytes() if existing_selection else None
    account_before = {
        path: path.read_bytes() for path in account_root.rglob("*") if path.is_file()
    }

    with pytest.raises(ValueError, match="a_execution_selection_revision_not_committed"):
        svc.seal_ai_trading_decision_execution_selection(
            project_root=project,
            research_root=research,
            plan_date="2026-01-05",
            execution_date="2026-01-06",
            request_id=REQUEST_ID,
            use_validated=True,
        )

    assert (selection_path.read_bytes() if selection_path.exists() else None) == selection_before
    assert {
        path: path.read_bytes() for path in account_root.rglob("*") if path.is_file()
    } == account_before


@pytest.mark.parametrize("seal_scope", ["exact_request", "deadline_scan"])
def test_authorized_rerun_before_execution_replaces_only_fallback_selection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    seal_scope: str,
) -> None:
    monkeypatch.setattr(
        svc,
        "validate_rolling_research_account_snapshot_provenance",
        lambda **_kwargs: None,
    )
    project, research, account_root, target_root = (
        _setup_authorized_rerun_before_execution_state(tmp_path)
    )
    monkeypatch.setattr(
        svc,
        "append_prior_plan_fills_and_build_next_account_config",
        lambda **_kwargs: pytest.fail("pre-execution rerun must not replay account"),
    )
    selection_path = research / "execution_selections" / "A" / "2026-01-06.json"
    original_selection = selection_path.read_bytes()
    ledger_path = account_root / "account_events.jsonl"
    snapshot_path = (
        account_root
        / "account_snapshot_history"
        / "2026-01-05_account_snapshot.json"
    )
    snapshot_last_path = account_root / "account_snapshot_last.json"
    original_account_bytes = {
        path: path.read_bytes()
        for path in (ledger_path, snapshot_path, snapshot_last_path)
    }


    kwargs = {
        "research_root": research,
        "plan_date": "2026-01-05",
        "execution_date": "2026-01-06",
        "request_id": REQUEST_ID,
        "target_root": target_root,
        "compact_request": _compact_request(),
        "policy_version": "policy-v1",
        "incident_recovery": {"incident_id": "b" * 64},
    }

    result = svc._apply_authorized_rerun(**kwargs)

    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    assert selection["selection_source"] == "validated"
    assert selection["decision_timing"] == "authorized_rerun"
    assert selection["alpha_eligible"] is False
    assert selection["revision"] == 2
    assert selection["revision_scope"] == "pre_execution_selection"
    assert result["account_write_performed"] is False
    assert all(
        path.read_bytes() == content
        for path, content in original_account_bytes.items()
    )
    assert not (
        account_root
        / "account_snapshot_history"
        / "2026-01-06_account_snapshot.json"
    ).exists()
    assert not (research / "execution_market_snapshots" / "2026-01-06.json").exists()
    archive = account_root / "revision_history" / "2026-01-06" / REQUEST_ID
    assert (archive / "execution_selection.json").read_bytes() == original_selection
    assert sorted(path.name for path in archive.iterdir()) == [
        "execution_selection.json",
        "manifest.json",
    ]
    archive_manifest = json.loads(
        (archive / "manifest.json").read_text(encoding="utf-8")
    )
    assert archive_manifest["status"] == "applied"
    assert archive_manifest["revision_scope"] == "pre_execution_selection"

    repeated = svc._apply_authorized_rerun(**kwargs)
    assert repeated["write_status"] == "exists"
    assert repeated["account_write_performed"] is False
    committed_selection = selection_path.read_bytes()
    exact_sealed = svc.seal_ai_trading_decision_execution_selection(
        project_root=project,
        research_root=research,
        plan_date="2026-01-05",
        execution_date="2026-01-06",
        request_id=REQUEST_ID if seal_scope == "exact_request" else None,
        use_validated=True,
    )
    assert exact_sealed["write_status"] == "exists"
    assert exact_sealed["decision_timing"] == "authorized_rerun"
    assert exact_sealed["alpha_eligible"] is False
    assert exact_sealed["revision_scope"] == "pre_execution_selection"
    assert selection_path.read_bytes() == committed_selection
    archive_manifest_path = archive / "manifest.json"
    committed_manifest = archive_manifest_path.read_bytes()
    archive_manifest["status"] = "prepared"
    _write_json(archive_manifest_path, archive_manifest)
    with pytest.raises(ValueError, match="a_execution_selection_revision_not_committed"):
        svc.seal_ai_trading_decision_execution_selection(
            project_root=project,
            research_root=research,
            plan_date="2026-01-05",
            execution_date="2026-01-06",
            request_id=REQUEST_ID if seal_scope == "exact_request" else None,
            use_validated=True,
        )
    assert selection_path.read_bytes() == committed_selection
    archive_manifest_path.write_bytes(committed_manifest)
    assert selection_path.read_bytes() == json.dumps(
        selection,
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    ).encode("utf-8") + b"\n"


def test_next_day_prepare_reuses_authorized_revision_selection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        svc,
        "validate_rolling_research_account_snapshot_provenance",
        lambda **_kwargs: None,
    )
    project, research, _account_root, target_root = (
        _setup_authorized_rerun_before_execution_state(tmp_path)
    )
    rerun_kwargs = {
        "research_root": research,
        "plan_date": "2026-01-05",
        "execution_date": "2026-01-06",
        "request_id": REQUEST_ID,
        "target_root": target_root,
        "compact_request": _compact_request(),
        "policy_version": "policy-v1",
        "incident_recovery": {"incident_id": "b" * 64},
    }
    svc._apply_authorized_rerun(**rerun_kwargs)
    selection_path = research / "execution_selections" / "A" / "2026-01-06.json"
    before = selection_path.read_bytes()

    monkeypatch.setattr(
        svc,
        "seal_ai_trading_decision_execution_selection",
        lambda **_kwargs: pytest.fail("existing revision must be reused"),
    )
    reused = svc._ensure_selection_for_account_advance(
        project_root=project,
        research_root=research,
        plan_date="2026-01-05",
        execution_date="2026-01-06",
    )

    assert reused["selection_source"] == "validated"
    assert reused["request_id"] == REQUEST_ID
    assert reused["alpha_eligible"] is False
    assert reused["revision_scope"] == "pre_execution_selection"
    assert reused["selection_resolution"] == "already_sealed"
    assert selection_path.read_bytes() == before


def test_finalize_authorized_rerun_before_execution_requires_four_accepted_seats(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research, account_root, _target_root = (
        _setup_authorized_rerun_before_execution_state(tmp_path)
    )
    _patch_recovery_materialization(monkeypatch)
    monkeypatch.setattr(
        svc,
        "validate_rolling_research_account_snapshot_provenance",
        lambda **_kwargs: None,
    )
    selection_path = research / "execution_selections" / "A" / "2026-01-06.json"
    tracked_paths = (
        account_root / "account_events.jsonl",
        account_root
        / "account_snapshot_history"
        / "2026-01-05_account_snapshot.json",
        account_root / "account_snapshot_last.json",
    )
    original_account_bytes = {path: path.read_bytes() for path in tracked_paths}

    result = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=REQUEST_ID,
        project_root=project,
        research_root=research,
    )

    assert result["status"] == "materialized"
    assert result["account_write_performed"] is False
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    assert selection["selection_source"] == "validated"
    assert selection["revision_scope"] == "pre_execution_selection"
    assert selection["decision_timing"] == "authorized_rerun"
    assert selection["alpha_eligible"] is False
    assert all(
        path.read_bytes() == content
        for path, content in original_account_bytes.items()
    )


def test_finalize_authorized_rerun_after_open_keeps_fallback_without_materializing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research, account_root, _target_root = (
        _setup_authorized_rerun_before_execution_state(tmp_path)
    )
    _patch_recovery_materialization(monkeypatch)
    inbox = research / "inbox" / REQUEST_ID
    runner = json.loads((inbox / "runner_receipt.json").read_text(encoding="utf-8"))
    runner["finished_at"] = "2026-01-06T09:31:00+08:00"
    _write_json(inbox / "runner_receipt.json", runner)
    validator = json.loads((inbox / "validator_receipt.json").read_text(encoding="utf-8"))
    validator["validated_at"] = "2026-01-06T09:31:01+08:00"
    _write_json(inbox / "validator_receipt.json", validator)
    selection_path = research / "execution_selections" / "A" / "2026-01-06.json"
    original_selection = selection_path.read_bytes()
    original_events = (account_root / "account_events.jsonl").read_bytes()

    result = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=REQUEST_ID,
        project_root=project,
        research_root=research,
        now=datetime(2026, 1, 6, 1, 40, tzinfo=timezone.utc),
    )

    assert result["status"] == "late_after_execution_seal"
    assert result["reason"] == "a_execution_selection_not_ready_before_open"
    assert result["account_write_performed"] is False
    assert selection_path.read_bytes() == original_selection
    assert (account_root / "account_events.jsonl").read_bytes() == original_events
    assert not (account_root / "revision_history" / "2026-01-06" / REQUEST_ID).exists()


def test_authorized_rerun_timely_decision_may_be_materialized_later(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research, _account_root, _target_root = (
        _setup_authorized_rerun_before_execution_state(tmp_path)
    )
    _patch_recovery_materialization(monkeypatch)
    monkeypatch.setattr(
        svc,
        "validate_rolling_research_account_snapshot_provenance",
        lambda **_kwargs: None,
    )
    result = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=REQUEST_ID,
        project_root=project,
        research_root=research,
        now=datetime(2026, 1, 6, 2, 0, tzinfo=timezone.utc),
    )
    assert result["status"] == "materialized"
    selection = result["execution_selection"]
    assert selection["execution_allowed"] is True
    assert svc._selection_allows_execution(selection, research_root=research)


def test_direct_authorized_rerun_after_open_rejects_without_writes(
    tmp_path: Path,
) -> None:
    _project, research, account_root, target_root = (
        _setup_authorized_rerun_before_execution_state(tmp_path)
    )
    inbox = research / "inbox" / REQUEST_ID
    runner = json.loads((inbox / "runner_receipt.json").read_text(encoding="utf-8"))
    runner["finished_at"] = "2026-01-06T09:31:00+08:00"
    _write_json(inbox / "runner_receipt.json", runner)
    validator = json.loads((inbox / "validator_receipt.json").read_text(encoding="utf-8"))
    validator["validated_at"] = "2026-01-06T09:31:01+08:00"
    _write_json(inbox / "validator_receipt.json", validator)
    selection_path = research / "execution_selections" / "A" / "2026-01-06.json"
    original_selection = selection_path.read_bytes()
    original_events = (account_root / "account_events.jsonl").read_bytes()

    with pytest.raises(ValueError, match="a_execution_selection_not_ready_before_open"):
        svc._apply_authorized_rerun_unlocked(
            research_root=research,
            plan_date="2026-01-05",
            execution_date="2026-01-06",
            request_id=REQUEST_ID,
            target_root=target_root,
            compact_request=_compact_request(),
            policy_version="policy-v1",
            incident_recovery={"incident_id": "b" * 64},
        )
    assert selection_path.read_bytes() == original_selection
    assert (account_root / "account_events.jsonl").read_bytes() == original_events
    assert not (account_root / "revision_history" / "2026-01-06" / REQUEST_ID).exists()


def test_existing_late_authorized_selection_carries_account_without_orders(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research, account_root, target_root = (
        _setup_authorized_rerun_before_execution_state(tmp_path)
    )
    monkeypatch.setattr(
        svc,
        "validate_rolling_research_account_snapshot_provenance",
        lambda **_kwargs: None,
    )
    svc._apply_authorized_rerun(
        research_root=research,
        plan_date="2026-01-05",
        execution_date="2026-01-06",
        request_id=REQUEST_ID,
        target_root=target_root,
        compact_request=_compact_request(),
        policy_version="policy-v1",
        incident_recovery={"incident_id": "b" * 64},
    )
    inbox = research / "inbox" / REQUEST_ID
    runner = json.loads((inbox / "runner_receipt.json").read_text(encoding="utf-8"))
    runner["finished_at"] = "2026-01-06T09:31:00+08:00"
    _write_json(inbox / "runner_receipt.json", runner)
    validator = json.loads((inbox / "validator_receipt.json").read_text(encoding="utf-8"))
    validator["validated_at"] = "2026-01-06T09:31:01+08:00"
    _write_json(inbox / "validator_receipt.json", validator)
    selection_path = research / "execution_selections" / "A" / "2026-01-06.json"
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    assert selection["execution_allowed"] is True
    assert not svc._selection_allows_execution(selection, research_root=research)

    monkeypatch.setattr(
        svc,
        "build_account_config_from_rolling_snapshot",
        lambda **_kwargs: {"cash": 100000.0},
    )
    monkeypatch.setattr(
        svc,
        "append_prior_plan_fills_and_build_next_account_config",
        lambda **_kwargs: pytest.fail("late plan cannot generate a fill"),
    )
    monkeypatch.setattr(
        svc,
        "carry_forward_research_account_snapshot",
        lambda **_kwargs: ({"cash": 100000.0}, {"appended_fill_count": 0}),
    )
    original_events = (account_root / "account_events.jsonl").read_bytes()
    account, result = svc._ensure_lane_account_for_day(
        project_root=project,
        research_root=research,
        seed_account_root=project / "formal-account",
        lane_id="A",
        as_of_date="2026-01-06",
        previous_as_of_date="2026-01-05",
        execution_market_snapshot=None,
    )
    assert account["cash"] == 100000.0
    assert result["status"] == "carried_forward_non_executable_selection"
    assert (account_root / "account_events.jsonl").read_bytes() == original_events
    assert not (research / "execution_market_snapshots" / "2026-01-06.json").exists()


def test_finalize_authorized_rerun_after_account_advance_stays_late(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research, account_root, _target_root = (
        _setup_authorized_rerun_before_execution_state(tmp_path)
    )
    _patch_recovery_materialization(monkeypatch)
    selection_path = research / "execution_selections" / "A" / "2026-01-06.json"
    original_selection = selection_path.read_bytes()
    _write_json(
        account_root
        / "account_snapshot_history"
        / "2026-01-06_account_snapshot.json",
        {"status": "ok", "as_of_date": "2026-01-06"},
    )

    result = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=REQUEST_ID,
        project_root=project,
        research_root=research,
    )

    assert result["status"] == "late_after_execution_seal"
    assert result["account_write_performed"] is False
    assert selection_path.read_bytes() == original_selection
    assert not (
        account_root / "revision_history" / "2026-01-06" / REQUEST_ID
    ).exists()


def test_post_execution_revision_scope_is_rejected(tmp_path: Path) -> None:
    assert (
        svc.validate_ai_execution_selection_revision_commit(
            research_root=tmp_path,
            selection={"revision_scope": "post_execution_replay"},
        )
        == "a_execution_selection_revision_scope_invalid"
    )


def test_finalize_authorized_rerun_rejects_one_fallback_seat_without_writes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research, account_root, _target_root = (
        _setup_authorized_rerun_before_execution_state(tmp_path)
    )
    _patch_recovery_materialization(monkeypatch)
    target_path = (
        research
        / "history"
        / "2026-01-05"
        / REQUEST_ID
        / "target_portfolio.json"
    )
    target = json.loads(target_path.read_text(encoding="utf-8"))
    target["seats"]["stable"]["status"] = "fallback"
    _write_json(target_path, target)
    manifest_path = target_path.with_name("manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["target_portfolio_sha256"] = svc._content_digest(target)
    _write_json(manifest_path, manifest)
    selection_path = research / "execution_selections" / "A" / "2026-01-06.json"
    tracked_paths = (
        selection_path,
        account_root / "account_events.jsonl",
        account_root
        / "account_snapshot_history"
        / "2026-01-05_account_snapshot.json",
        account_root / "account_snapshot_last.json",
    )
    original_bytes = {path: path.read_bytes() for path in tracked_paths}

    result = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=REQUEST_ID,
        project_root=project,
        research_root=research,
    )

    assert result["status"] == "materialization_rejected"
    assert result["account_write_performed"] is False
    assert result["errors"] == ["validated_target_seat_unavailable:stable"]
    assert all(path.read_bytes() == content for path, content in original_bytes.items())
    assert not (
        account_root / "revision_history" / "2026-01-06" / REQUEST_ID
    ).exists()


@pytest.mark.parametrize(
    ("request_schema", "expected_error"),
    [
        (
            "ai_trading_decision_compact_request_v4",
            "validated_portfolio_targets_missing",
        ),
        (
            "ai_trading_decision_compact_request_v99",
            "validated_request_schema_unsupported",
        ),
    ],
)
def test_finalize_rejects_invalid_current_request_contract_without_writes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    request_schema: str,
    expected_error: str,
) -> None:
    project, research, account_root, _target_root = (
        _setup_authorized_rerun_before_execution_state(tmp_path)
    )
    _patch_recovery_materialization(monkeypatch)
    outbox_path = research / "outbox" / f"{REQUEST_ID}.json"
    outbox = json.loads(outbox_path.read_text(encoding="utf-8"))
    outbox["compact_request"]["schema_version"] = request_schema
    _write_json(outbox_path, outbox)
    selection_path = research / "execution_selections" / "A" / "2026-01-06.json"
    tracked_paths = (
        selection_path,
        account_root / "account_events.jsonl",
        account_root
        / "account_snapshot_history"
        / "2026-01-05_account_snapshot.json",
        account_root / "account_snapshot_last.json",
    )
    original_bytes = {path: path.read_bytes() for path in tracked_paths}

    result = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=REQUEST_ID,
        project_root=project,
        research_root=research,
    )

    assert result["status"] == "materialization_rejected"
    assert result["errors"] == [expected_error]
    assert result["account_write_performed"] is False
    assert all(path.read_bytes() == content for path, content in original_bytes.items())


def test_authorized_rerun_before_execution_blocks_uncommitted_selection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        svc,
        "validate_rolling_research_account_snapshot_provenance",
        lambda **_kwargs: None,
    )
    _project, research, account_root, target_root = (
        _setup_authorized_rerun_before_execution_state(tmp_path)
    )
    selection_path = research / "execution_selections" / "A" / "2026-01-06.json"
    real_write_json_atomic = svc._write_json_atomic

    def _hard_exit_before_commit(path: Path, payload: dict[str, object]) -> None:
        if (
            path.name == "manifest.json"
            and str(payload.get("status") or "") == "applied"
        ):
            raise SystemExit("injected_hard_exit_before_commit")
        real_write_json_atomic(path, payload)

    monkeypatch.setattr(svc, "_write_json_atomic", _hard_exit_before_commit)
    kwargs = {
        "research_root": research,
        "plan_date": "2026-01-05",
        "execution_date": "2026-01-06",
        "request_id": REQUEST_ID,
        "target_root": target_root,
        "compact_request": _compact_request(),
        "policy_version": "policy-v1",
        "incident_recovery": {"incident_id": "b" * 64},
    }

    with pytest.raises(SystemExit, match="injected_hard_exit_before_commit"):
        svc._apply_authorized_rerun(**kwargs)

    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    assert selection["selection_source"] == "validated"
    archive_manifest_path = (
        account_root
        / "revision_history"
        / "2026-01-06"
        / REQUEST_ID
        / "manifest.json"
    )
    assert json.loads(archive_manifest_path.read_text(encoding="utf-8"))[
        "status"
    ] == "prepared"
    with pytest.raises(
        ValueError,
        match="a_execution_selection_revision_not_committed",
    ):
        svc._load_sealed_selection_plan_root(
            research_root=research,
            plan_date="2026-01-05",
            execution_date="2026-01-06",
        )

    monkeypatch.setattr(svc, "_write_json_atomic", real_write_json_atomic)
    recovered = svc._apply_authorized_rerun(**kwargs)
    assert recovered["write_status"] == "superseded_fallback"
    assert recovered["execution_allowed"] is True
    assert svc._load_sealed_selection_plan_root(
        research_root=research,
        plan_date="2026-01-05",
        execution_date="2026-01-06",
    ).resolve() == target_root.resolve()
    assert json.loads(archive_manifest_path.read_text(encoding="utf-8"))[
        "status"
    ] == "applied"


def test_authorized_rerun_before_execution_rejects_later_account_event(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        svc,
        "validate_rolling_research_account_snapshot_provenance",
        lambda **_kwargs: None,
    )
    _project, research, account_root, target_root = (
        _setup_authorized_rerun_before_execution_state(tmp_path)
    )
    selection_path = research / "execution_selections" / "A" / "2026-01-06.json"
    original_selection = selection_path.read_bytes()
    later_event = {
        "event_id": "later-deposit",
        "event_time": "2026-01-06T08:00:00+08:00",
        "type": "deposit",
        "payload": {"amount": 1000.0},
    }
    (account_root / "account_events.jsonl").write_text(
        json.dumps(later_event) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(
        ValueError,
        match="authorized_rerun_after_account_advance_forbidden",
    ):
        svc._apply_authorized_rerun(
            research_root=research,
            plan_date="2026-01-05",
            execution_date="2026-01-06",
            request_id=REQUEST_ID,
            target_root=target_root,
            compact_request=_compact_request(),
            policy_version="policy-v1",
            incident_recovery={"incident_id": "b" * 64},
        )
    assert selection_path.read_bytes() == original_selection
    assert not (
        account_root / "revision_history" / "2026-01-06" / REQUEST_ID
    ).exists()


def test_prepare_and_authorized_rerun_share_the_same_process_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    observed_paths: list[str] = []

    def _busy(*, path: str) -> None:
        observed_paths.append(path)
        return None

    monkeypatch.setattr(svc, "try_acquire_process_lock", _busy)
    prepare = svc.prepare_ai_trading_decision_shadow_day(
        as_of_date="2026-01-05",
        selector_snapshot_path=project / "unused.json",
        seed_account_root=project / "unused-account",
        project_root=project,
        research_root=research,
    )
    assert prepare["status"] == "busy"
    with pytest.raises(ValueError, match="authorized_rerun_account_lock_busy"):
        svc._apply_authorized_rerun(
            research_root=research,
            plan_date="2026-01-05",
            execution_date="2026-01-06",
            request_id=REQUEST_ID,
            target_root=research / "unused-plan",
            compact_request=_compact_request(),
            policy_version="policy-v1",
            incident_recovery={"incident_id": "b" * 64},
        )
    assert len(observed_paths) == 2
    assert Path(observed_paths[0]) == Path(observed_paths[1])


def test_finalize_returns_busy_when_shadow_prepare_lock_is_held(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = tmp_path
    research = project / "ai_trading" / "test" / "research"
    monkeypatch.setattr(svc, "_load_policy_if_enabled", lambda **_kwargs: _ensure_policy())
    monkeypatch.setattr(svc, "try_acquire_process_lock", lambda *, path: None)

    result = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=REQUEST_ID,
        project_root=project,
        research_root=research,
    )

    assert result["status"] == "busy"
    assert result["reason"] == "shadow_finalize_process_lock_busy"
    assert result["lock_path"].endswith(
        "ai_trading/test/research/locks/prepare_ai_trading_decision_shadow.lock"
    )


def test_authorized_rerun_rejects_after_account_advance(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        svc,
        "validate_rolling_research_account_snapshot_provenance",
        lambda **_kwargs: None,
    )
    project, research = _project_and_research(tmp_path)
    _write_plan_root(research / "plans" / "A" / "fallback" / "2026-01-05")
    target_root = research / "plans" / "A" / "validated" / "2026-01-05" / REQUEST_ID
    _write_plan_root(target_root, plan_kind="a_validated", request_id=REQUEST_ID)
    svc.seal_ai_trading_decision_execution_selection(
        project_root=project,
        research_root=research,
        plan_date="2026-01-05",
        execution_date="2026-01-06",
    )
    history_root = research / "accounts" / "A" / "account_snapshot_history"
    _write_json(history_root / "2026-01-05_account_snapshot.json", {"status": "ok"})
    _write_json(history_root / "2026-01-06_account_snapshot.json", {"status": "ok"})
    _write_json(history_root / "2026-01-07_account_snapshot.json", {"status": "ok"})
    with pytest.raises(
        ValueError,
        match="authorized_rerun_after_account_advance_forbidden",
    ):
        svc._apply_authorized_rerun(
            research_root=research,
            plan_date="2026-01-05",
            execution_date="2026-01-06",
            request_id=REQUEST_ID,
            target_root=target_root,
            compact_request=_compact_request(),
            policy_version="policy-v1",
            incident_recovery={"incident_id": "b" * 64},
        )


def test_research_root_outside_default_or_test_tree_is_rejected(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    with pytest.raises(ValueError, match="outside_allowed_roots"):
        svc.seal_ai_trading_decision_execution_selection(
            project_root=project,
            research_root=tmp_path / "outside",
            plan_date="2026-01-05",
            execution_date="2026-01-06",
        )


def test_retired_replay_run_research_root_is_rejected(tmp_path: Path) -> None:
    project = tmp_path / "project"
    replay_root = project / "ai_trading" / "runtime" / "replay" / "runs" / "demo_001"
    with pytest.raises(ValueError, match="ai_shadow_research_root_outside_allowed_roots"):
        svc._resolve_research_root(project_root=project, research_root=replay_root)
    assert not replay_root.exists()


def test_daily_prepare_rejects_retired_replay_seed(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="ai_shadow_canonical_seed_account_root_invalid"):
        svc._resolve_seed_account_root(
            project_root=tmp_path,
            research_root=tmp_path / "ai_trading" / "runtime",
            seed_account_root="ai_trading/runtime/replay/seeds/retired",
        )


def test_legacy_runtime_test_root_is_rejected(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    with pytest.raises(ValueError, match="outside_allowed_roots"):
        svc.seal_ai_trading_decision_execution_selection(
            project_root=project,
            research_root=project / "runtime_data" / "test" / "legacy-ai",
            plan_date="2026-01-05",
            execution_date="2026-01-06",
        )


def test_fallback_selection_carries_a_account_without_consuming_orders(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    account_root = research / "accounts" / "A"
    _write_json(
        account_root / "account_epoch.json",
        {"research_only": True, "lane_id": "A", "epoch_id": "research_a_test"},
    )
    _write_json(
        research / "execution_selections" / "A" / "2026-01-06.json",
        {
            "status": "sealed",
            "research_only": True,
            "track_id": "A",
            "plan_date": "2026-01-05",
            "execution_date": "2026-01-06",
            "selection_source": "fallback",
            "selected_plan_path": "plans/A/fallback/2026-01-05",
        },
    )
    monkeypatch.setattr(
        svc,
        "build_account_config_from_rolling_snapshot",
        lambda **_kwargs: {
            "cash": 100000.0,
            "total_value": 100000.0,
            "research_account_identity": {
                "research_only": True,
                "lane_id": "A",
                "epoch_id": "research_a_test",
            },
        },
    )
    monkeypatch.setattr(
        svc,
        "_ensure_selection_for_account_advance",
        lambda **_kwargs: {"selection_source": "fallback"},
    )
    called: dict[str, object] = {}

    def _carry_forward(**kwargs: object) -> tuple[dict[str, object], dict[str, object]]:
        called.update(kwargs)
        return {"cash": 100000.0}, {"appended_fill_count": 0}

    monkeypatch.setattr(svc, "carry_forward_research_account_snapshot", _carry_forward)
    monkeypatch.setattr(
        svc,
        "append_prior_plan_fills_and_build_next_account_config",
        lambda **_kwargs: pytest.fail("fallback must never be consumed as orders"),
    )

    account_config, result = svc._ensure_lane_account_for_day(
        project_root=project,
        research_root=research,
        seed_account_root=project / "formal-account",
        lane_id="A",
        as_of_date="2026-01-06",
        previous_as_of_date="2026-01-05",
        execution_market_snapshot=None,
    )

    assert account_config["cash"] == 100000.0
    assert result["status"] == "carried_forward_no_ai_plan"
    assert called["prior_snapshot_date"] == "2026-01-05"


def test_validated_selection_without_execution_flag_carries_a_account_without_consuming_orders(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    account_root = research / "accounts" / "A"
    _write_json(
        account_root / "account_epoch.json",
        {"research_only": True, "lane_id": "A", "epoch_id": "research_a_test"},
    )
    _write_json(
        research / "execution_selections" / "A" / "2026-01-06.json",
        {
            "status": "sealed",
            "research_only": True,
            "track_id": "A",
            "plan_date": "2026-01-05",
            "execution_date": "2026-01-06",
            "selection_source": "validated",
            "selected_plan_path": "plans/A/validated/2026-01-05/request",
        },
    )
    monkeypatch.setattr(
        svc,
        "build_account_config_from_rolling_snapshot",
        lambda **_kwargs: {
            "cash": 100000.0,
            "total_value": 100000.0,
            "research_account_identity": {
                "research_only": True,
                "lane_id": "A",
                "epoch_id": "research_a_test",
            },
        },
    )
    monkeypatch.setattr(
        svc,
        "_ensure_selection_for_account_advance",
        lambda **_kwargs: {"selection_source": "validated"},
    )
    called: dict[str, object] = {}

    def _carry_forward(**kwargs: object) -> tuple[dict[str, object], dict[str, object]]:
        called.update(kwargs)
        return {"cash": 100000.0}, {"appended_fill_count": 0}

    monkeypatch.setattr(svc, "carry_forward_research_account_snapshot", _carry_forward)
    monkeypatch.setattr(
        svc,
        "append_prior_plan_fills_and_build_next_account_config",
        lambda **_kwargs: pytest.fail(
            "validated selection without execution_allowed must never be consumed as orders"
        ),
    )

    account_config, result = svc._ensure_lane_account_for_day(
        project_root=project,
        research_root=research,
        seed_account_root=project / "formal-account",
        lane_id="A",
        as_of_date="2026-01-06",
        previous_as_of_date="2026-01-05",
        execution_market_snapshot=None,
    )

    assert account_config["cash"] == 100000.0
    assert result["status"] == "carried_forward_non_executable_selection"
    assert result["selection_source"] == "validated"
    assert result["execution_allowed"] is None
    assert called["prior_snapshot_date"] == "2026-01-05"


@pytest.mark.parametrize(
    ("final_execution_allowed", "remove_final"),
    [(False, False), (None, False), (None, True)],
)
def test_validated_selection_requires_final_plan_execution_flag(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    final_execution_allowed: bool | None,
    remove_final: bool,
) -> None:
    project, research = _project_and_research(tmp_path)
    account_root = research / "accounts" / "A"
    _write_json(
        account_root / "account_epoch.json",
        {"research_only": True, "lane_id": "A", "epoch_id": "research_a_test"},
    )
    selected_root = research / "plans" / "A" / "validated" / "2026-01-05" / REQUEST_ID
    _write_plan_root(
        selected_root,
        as_of_date="2026-01-05",
        plan_kind="a_validated",
        request_id=REQUEST_ID,
    )
    final_path = selected_root / "trading_plan_final.json"
    final_payload = json.loads(final_path.read_text(encoding="utf-8"))
    if final_execution_allowed is None:
        final_payload.pop("execution_allowed", None)
    else:
        final_payload["execution_allowed"] = final_execution_allowed
    _write_json(final_path, final_payload)
    if remove_final:
        final_path.unlink()
    _write_json(
        research / "execution_selections" / "A" / "2026-01-06.json",
        {
            "status": "sealed",
            "research_only": True,
            "track_id": "A",
            "plan_date": "2026-01-05",
            "execution_date": "2026-01-06",
            "selection_source": "validated",
            "execution_allowed": True,
            "request_id": REQUEST_ID,
            "selected_plan_path": "plans/A/validated/2026-01-05/" + REQUEST_ID,
            "selected_plan_content_digest": svc._plan_root_digest(selected_root),
        },
    )
    _write_validated_exchange_history(research)
    called: dict[str, object] = {}

    monkeypatch.setattr(
        svc,
        "build_account_config_from_rolling_snapshot",
        lambda **_kwargs: {
            "cash": 100000.0,
            "total_value": 100000.0,
            "research_account_identity": {
                "research_only": True,
                "lane_id": "A",
                "epoch_id": "research_a_test",
            },
        },
    )

    def _carry_forward(**kwargs: object) -> tuple[dict[str, object], dict[str, object]]:
        called.update(kwargs)
        return {"cash": 100000.0}, {"appended_fill_count": 0}

    monkeypatch.setattr(svc, "carry_forward_research_account_snapshot", _carry_forward)
    monkeypatch.setattr(
        svc,
        "append_prior_plan_fills_and_build_next_account_config",
        lambda **_kwargs: pytest.fail(
            "non-executable final plan must never be consumed as orders"
        ),
    )

    account_config, result = svc._ensure_lane_account_for_day(
        project_root=project,
        research_root=research,
        seed_account_root=project / "formal-account",
        lane_id="A",
        as_of_date="2026-01-06",
        previous_as_of_date="2026-01-05",
        execution_market_snapshot=None,
    )

    assert account_config["cash"] == 100000.0
    assert result["status"] == "carried_forward_non_executable_selection"
    assert result["selection_source"] == "validated"
    assert result["execution_allowed"] is True
    assert result["plan_execution_allowed"] is False
    assert called["prior_snapshot_date"] == "2026-01-05"


@pytest.mark.parametrize(
    ("invalid_field", "expected_error"),
    [
        ("selected_plan_content_digest", "a_execution_selection_plan_content_changed"),
        ("account_epoch_id", "a_execution_selection_account_epoch_mismatch"),
    ],
)
def test_non_executable_final_plan_rejects_invalid_selection_before_account_carry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    invalid_field: str,
    expected_error: str,
) -> None:
    project, research = _project_and_research(tmp_path)
    account_root = research / "accounts" / "A"
    _write_json(
        account_root / "account_epoch.json",
        {"research_only": True, "lane_id": "A", "epoch_id": "research_a_test"},
    )
    selected_root = research / "plans" / "A" / "validated" / "2026-01-05" / REQUEST_ID
    _write_plan_root(
        selected_root,
        as_of_date="2026-01-05",
        plan_kind="a_validated",
        request_id=REQUEST_ID,
    )
    receipt = {
        "status": "sealed",
        "research_only": True,
        "track_id": "A",
        "plan_date": "2026-01-05",
        "execution_date": "2026-01-06",
        "selection_source": "validated",
        "execution_allowed": True,
        "request_id": REQUEST_ID,
        "account_epoch_id": "research_a_test",
        "selected_plan_path": "plans/A/validated/2026-01-05/" + REQUEST_ID,
        "selected_plan_content_digest": svc._plan_root_digest(selected_root),
    }
    receipt[invalid_field] = "wrong"
    _write_json(research / "execution_selections" / "A" / "2026-01-06.json", receipt)
    _write_validated_exchange_history(research)
    monkeypatch.setattr(
        svc,
        "build_account_config_from_rolling_snapshot",
        lambda **_kwargs: {
            "cash": 100000.0,
            "research_account_identity": {
                "research_only": True,
                "lane_id": "A",
                "epoch_id": "research_a_test",
            },
        },
    )
    monkeypatch.setattr(
        svc,
        "carry_forward_research_account_snapshot",
        lambda **_kwargs: pytest.fail("invalid selection must not create account snapshot"),
    )
    monkeypatch.setattr(
        svc,
        "append_prior_plan_fills_and_build_next_account_config",
        lambda **_kwargs: pytest.fail("invalid selection must not execute orders"),
    )

    with pytest.raises(ValueError, match=expected_error):
        svc._ensure_lane_account_for_day(
            project_root=project,
            research_root=research,
            seed_account_root=project / "formal-account",
            lane_id="A",
            as_of_date="2026-01-06",
            previous_as_of_date="2026-01-05",
            execution_market_snapshot=None,
        )
