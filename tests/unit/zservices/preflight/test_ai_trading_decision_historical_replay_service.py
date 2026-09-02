"""
文件路径：tests/unit/zservices/preflight/test_ai_trading_decision_historical_replay_service.py
文件名：test_ai_trading_decision_historical_replay_service.py
文件职责：验证 AI 历史回放 PIT 预检的日期、未来数据和隔离目录契约。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from zservices.preflight.ai_trading_decision_historical_replay_service import (
    audit_ai_historical_replay_run,
    build_ai_historical_replay_preflight,
)


class _Calendar:
    def __init__(self, days: list[str]) -> None:
        self.days = days

    def get_trading_dates(self, _start: str, _end: str) -> list[str]:
        return list(self.days)


def _write_inputs(project: Path, day: str, *, max_date: str | None = None) -> None:
    plan = {
        "plan_metadata": {
            "as_of_date": day,
            "decision_cutoff": f"{day}T19:00:00+08:00",
            "plan_type": "official",
        },
        "diagnostics": {"data_freshness": {"max_date_global": max_date or day}},
    }
    plan_path = project / "reports" / "trader_plans" / day / "trading_plan_final.json"
    selector_path = project / "runtime_data" / "stock_selection_history" / f"{day}_stock_selection_by_trader.json"
    plan_path.parent.mkdir(parents=True, exist_ok=True)
    selector_path.parent.mkdir(parents=True, exist_ok=True)
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    selector_path.write_text(json.dumps({"as_of_date": day}), encoding="utf-8")


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_preflight_writes_one_isolated_manifest_per_day(tmp_path: Path) -> None:
    days = ["2026-01-05", "2026-01-06"]
    for day in days:
        _write_inputs(tmp_path, day)
    result = build_ai_historical_replay_preflight(
        replay_id="demo_001",
        start_date=days[0],
        end_date=days[-1],
        project_root=tmp_path,
        calendar_service=_Calendar(days),
    )
    assert result["status"] == "valid"
    assert result["model_call_performed"] is False
    assert result["formal_write_performed"] is False
    replay_root = tmp_path / "ai_trading" / "runtime" / "replay" / "runs" / "demo_001"
    assert (replay_root / "manifest.json").is_file()
    assert all((replay_root / "inputs" / day / "input_manifest.json").is_file() for day in days)


def test_preflight_marks_missing_day_partial(tmp_path: Path) -> None:
    _write_inputs(tmp_path, "2026-01-05")
    result = build_ai_historical_replay_preflight(
        replay_id="demo_002",
        start_date="2026-01-05",
        end_date="2026-01-06",
        project_root=tmp_path,
        calendar_service=_Calendar(["2026-01-05", "2026-01-06"]),
        write_manifest=False,
    )
    assert result["status"] == "partial"
    assert result["days"][1]["status"] == "rejected"


def test_preflight_rejects_known_future_data(tmp_path: Path) -> None:
    _write_inputs(tmp_path, "2026-01-05", max_date="2026-01-06")
    result = build_ai_historical_replay_preflight(
        replay_id="demo_003",
        start_date="2026-01-05",
        end_date="2026-01-05",
        project_root=tmp_path,
        calendar_service=_Calendar(["2026-01-05"]),
        write_manifest=False,
    )
    assert result["status"] == "partial"
    assert "formal_plan_future_data_max_date" in result["days"][0]["blockers"]


def test_preflight_rejects_root_not_matching_id(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="root_must_match_replay_id"):
        build_ai_historical_replay_preflight(
            replay_id="demo_004",
            start_date="2026-01-05",
            end_date="2026-01-05",
            project_root=tmp_path,
            research_root=tmp_path / "ai_trading" / "runtime" / "replay" / "runs" / "other",
            calendar_service=_Calendar(["2026-01-05"]),
            write_manifest=False,
        )


def test_preflight_rejects_reusing_replay_id_with_different_window(tmp_path: Path) -> None:
    days = ["2026-01-05", "2026-01-06"]
    for day in days:
        _write_inputs(tmp_path, day)
    build_ai_historical_replay_preflight(
        replay_id="immutable_demo",
        start_date=days[0],
        end_date=days[-1],
        project_root=tmp_path,
        calendar_service=_Calendar(days),
    )
    with pytest.raises(ValueError, match="content_conflict"):
        build_ai_historical_replay_preflight(
            replay_id="immutable_demo",
            start_date=days[0],
            end_date=days[0],
            project_root=tmp_path,
            calendar_service=_Calendar(days[:1]),
        )


def test_audit_distinguishes_preflight_only_from_mixed_stage(tmp_path: Path) -> None:
    day = "2026-01-05"
    _write_inputs(tmp_path, day)
    build_ai_historical_replay_preflight(
        replay_id="audit_demo",
        start_date=day,
        end_date=day,
        project_root=tmp_path,
        calendar_service=_Calendar([day]),
    )
    preflight = audit_ai_historical_replay_run(
        replay_id="audit_demo",
        project_root=tmp_path,
    )
    assert preflight["status"] == "valid"
    assert preflight["stage"] == "pit_preflight_only"

    request_id = "atd_" + "a" * 32
    root = tmp_path / "ai_trading" / "runtime" / "replay" / "runs" / "audit_demo"
    _write_json(
        root / "history" / day / request_id / "manifest.json",
        {
            "status": "validated",
            "as_of_date": day,
            "formal_write_performed": False,
            "account_write_performed": False,
            "cloud_historical_unblinded": True,
        },
    )
    _write_json(
        root / "inbox" / request_id / "runner_receipt.json",
        {"status": "success", "historical_replay": True},
    )
    _write_json(
        root / "inbox" / request_id / "validator_receipt.json",
        {"status": "validated"},
    )
    mixed = audit_ai_historical_replay_run(
        replay_id="audit_demo",
        project_root=tmp_path,
    )
    assert mixed["status"] == "partial"
    assert mixed["stage"] == "mixed_stage_or_incomplete"
    assert mixed["root_model_call_performed"] is False
    assert mixed["validated_day_count"] == 1


def test_audit_does_not_accept_invalid_child_receipt(tmp_path: Path) -> None:
    day = "2026-01-05"
    _write_inputs(tmp_path, day)
    build_ai_historical_replay_preflight(
        replay_id="audit_reject",
        start_date=day,
        end_date=day,
        project_root=tmp_path,
        calendar_service=_Calendar([day]),
    )
    request_id = "atd_" + "b" * 32
    root = tmp_path / "ai_trading" / "runtime" / "replay" / "runs" / "audit_reject"
    _write_json(
        root / "history" / day / request_id / "manifest.json",
        {
            "status": "validated",
            "as_of_date": day,
            "formal_write_performed": False,
            "account_write_performed": False,
            "cloud_historical_unblinded": True,
        },
    )
    _write_json(
        root / "inbox" / request_id / "runner_receipt.json",
        {"status": "failed", "historical_replay": True},
    )
    _write_json(root / "inbox" / request_id / "validator_receipt.json", {"status": "rejected"})
    result = audit_ai_historical_replay_run(
        replay_id="audit_reject",
        project_root=tmp_path,
    )
    assert result["status"] == "partial"
    assert result["invalid_day_count"] == 1


def test_audit_accepts_complete_model_replay_stage(tmp_path: Path) -> None:
    day = "2026-01-05"
    _write_inputs(tmp_path, day)
    build_ai_historical_replay_preflight(
        replay_id="model_stage_demo",
        start_date=day,
        end_date=day,
        project_root=tmp_path,
        calendar_service=_Calendar([day]),
    )
    root = tmp_path / "ai_trading" / "runtime" / "replay" / "runs" / "model_stage_demo"
    root_manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    root_manifest.update(
        {
            "mode": "pit_model_replay_v1",
            "model_call_performed": True,
        }
    )
    (root / "manifest.json").write_text(json.dumps(root_manifest), encoding="utf-8")
    request_id = "atd_" + "c" * 32
    _write_json(
        root / "history" / day / request_id / "manifest.json",
        {
            "status": "validated",
            "as_of_date": day,
            "formal_write_performed": False,
            "account_write_performed": False,
            "cloud_historical_unblinded": True,
        },
    )
    _write_json(
        root / "inbox" / request_id / "runner_receipt.json",
        {"status": "success", "historical_replay": True},
    )
    _write_json(root / "inbox" / request_id / "validator_receipt.json", {"status": "validated"})

    result = audit_ai_historical_replay_run(
        replay_id="model_stage_demo",
        project_root=tmp_path,
    )

    assert result["status"] == "valid"
    assert result["stage"] == "model_replay_valid"
    assert result["validated_day_count"] == 1


def test_audit_rejects_historical_search_capability_flag(tmp_path: Path) -> None:
    day = "2026-01-05"
    _write_inputs(tmp_path, day)
    build_ai_historical_replay_preflight(
        replay_id="search_flag_demo",
        start_date=day,
        end_date=day,
        project_root=tmp_path,
        calendar_service=_Calendar([day]),
    )
    root = tmp_path / "ai_trading" / "runtime" / "replay" / "runs" / "search_flag_demo"
    request_id = "atd_" + "9" * 32
    _make_model_replay_child(root, day, request_id)
    runner_path = root / "inbox" / request_id / "runner_receipt.json"
    runner = json.loads(runner_path.read_text(encoding="utf-8"))
    runner["required_flags"] = ["--search", *runner["required_flags"]]
    runner_path.write_text(json.dumps(runner), encoding="utf-8")

    result = audit_ai_historical_replay_run(
        replay_id="search_flag_demo", project_root=tmp_path
    )

    assert result["status"] == "partial"
    assert result["days"][0]["status"] == "rejected"
    assert "runner_required_flags_mismatch" in result["days"][0]["errors"]


def _make_model_replay_child(root: Path, day: str, request_id: str) -> None:
    _write_json(
        root / "history" / day / request_id / "manifest.json",
        {
            "status": "validated",
            "as_of_date": day,
            "formal_write_performed": False,
            "account_write_performed": False,
            "cloud_historical_unblinded": True,
        },
    )
    _write_json(
        root / "inbox" / request_id / "runner_receipt.json",
        {
            "schema_version": "ai_trading_decision_runner_receipt_v2",
            "status": "success",
            "historical_replay": True,
            "required_flags": [
                "--json",
                "--disable",
                "plugins",
                "--disable",
                "remote_plugin",
                "--output-schema",
                "--ephemeral",
                "--sandbox",
                "read-only",
                "--ignore-rules",
                "--skip-git-repo-check",
            ],
            "tool_activity_status": "none_observed",
            "tool_event_count": 0,
        },
    )
    _write_json(root / "inbox" / request_id / "validator_receipt.json", {"status": "validated"})
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    manifest.update({"mode": "pit_model_replay_v1", "model_call_performed": True})
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def test_audit_rejects_formal_team_snapshot_paths_in_replay_plan(tmp_path: Path) -> None:
    day = "2026-01-05"
    _write_inputs(tmp_path, day)
    build_ai_historical_replay_preflight(
        replay_id="path_guard_demo",
        start_date=day,
        end_date=day,
        project_root=tmp_path,
        calendar_service=_Calendar([day]),
    )
    root = tmp_path / "ai_trading" / "runtime" / "replay" / "runs" / "path_guard_demo"
    _make_model_replay_child(root, day, "atd_" + "d" * 32)
    _write_json(
        root / "plans" / "A" / day / "trading_plan_final.json",
        {
            "diagnostics": {
                "team_account_exposure": {
                    "inputs": {
                        "account_source": "ssot(/app/ai_trading/runtime/replay/runs/path_guard_demo/accounts/A)"
                    },
                    "artifacts": {
                        "last_path": "runtime_data/team_account_exposure_last.json",
                        "history_path": "runtime_data/team_account_exposure_history/2026-01-05_team_account_exposure.json",
                    },
                },
                "team_seat_budget": {
                    "inputs": {
                        "account_source": "ssot(/app/ai_trading/runtime/replay/runs/path_guard_demo/accounts/A)"
                    },
                    "artifacts": {"last_path": "runtime_data/team_seat_budget_last.json"},
                },
            }
        },
    )
    result = audit_ai_historical_replay_run(replay_id="path_guard_demo", project_root=tmp_path)
    assert result["status"] == "partial"
    assert result["days"][0]["status"] == "rejected"
    assert "team_account_exposure_last_path_outside_replay_root" in result["days"][0]["errors"]
    assert "team_seat_budget_last_path_outside_replay_root" in result["days"][0]["errors"]


def test_audit_accepts_replay_local_team_paths_and_rejects_cross_account_sharing(
    tmp_path: Path,
) -> None:
    day = "2026-01-05"
    _write_inputs(tmp_path, day)
    build_ai_historical_replay_preflight(
        replay_id="path_scope_demo",
        start_date=day,
        end_date=day,
        project_root=tmp_path,
        calendar_service=_Calendar([day]),
    )
    root = tmp_path / "ai_trading" / "runtime" / "replay" / "runs" / "path_scope_demo"
    _make_model_replay_child(root, day, "atd_" + "e" * 32)
    for account in ("A", "R"):
        lane_path = f"/app/ai_trading/runtime/replay/runs/path_scope_demo/accounts/{account}/reports/team_account_exposure/team_account_exposure_last.json"
        _write_json(
            root / "plans" / account / day / f"trading_plan_{account}.json",
            {
                "diagnostics": {
                    "team_account_exposure": {
                        "inputs": {
                            "account_source": f"ssot(/app/ai_trading/runtime/replay/runs/path_scope_demo/accounts/{account})"
                        },
                        "artifacts": {"last_path": lane_path},
                    }
                }
            },
        )
    valid = audit_ai_historical_replay_run(replay_id="path_scope_demo", project_root=tmp_path)
    assert valid["status"] == "valid"
    shared = "/app/ai_trading/runtime/replay/runs/path_scope_demo/accounts/A/reports/team_account_exposure/team_account_exposure_last.json"
    _write_json(
        root / "plans" / "R" / day / "trading_plan_R.json",
        {
            "diagnostics": {
                "team_account_exposure": {
                    "inputs": {
                        "account_source": "ssot(/app/ai_trading/runtime/replay/runs/path_scope_demo/accounts/R)"
                    },
                    "artifacts": {"last_path": shared},
                }
            }
        },
    )
    result = audit_ai_historical_replay_run(replay_id="path_scope_demo", project_root=tmp_path)
    assert result["status"] == "partial"
    assert "team_account_exposure_last_path_shared_across_accounts" in result["days"][0]["errors"]


def test_audit_accepts_project_relative_replay_team_paths(tmp_path: Path) -> None:
    day = "2026-01-05"
    _write_inputs(tmp_path, day)
    build_ai_historical_replay_preflight(
        replay_id="project_relative_path_demo",
        start_date=day,
        end_date=day,
        project_root=tmp_path,
        calendar_service=_Calendar([day]),
    )
    root = (
        tmp_path
        / "ai_trading"
        / "runtime"
        / "replay"
        / "runs"
        / "project_relative_path_demo"
    )
    _make_model_replay_child(root, day, "atd_" + "f" * 32)
    relative_root = (
        "ai_trading/runtime/replay/runs/project_relative_path_demo/"
        "accounts/A/reports/team_account_exposure/"
        "team_account_exposure_last.json"
    )
    _write_json(
        root / "plans" / "A" / day / "trading_plan_A.json",
        {
            "diagnostics": {
                "team_account_exposure": {
                    "inputs": {
                        "account_source": (
                            "ssot(ai_trading/runtime/replay/runs/"
                            "project_relative_path_demo/accounts/A)"
                        )
                    },
                    "artifacts": {"last_path": relative_root},
                }
            }
        },
    )
    result = audit_ai_historical_replay_run(
        replay_id="project_relative_path_demo", project_root=tmp_path
    )
    assert result["status"] == "valid"
    assert result["days"][0]["status"] == "valid"


def test_audit_rejects_partial_target_portfolio_from_complete_model_stage(
    tmp_path: Path,
) -> None:
    day = "2026-01-05"
    _write_inputs(tmp_path, day)
    build_ai_historical_replay_preflight(
        replay_id="partial_target_demo",
        start_date=day,
        end_date=day,
        project_root=tmp_path,
        calendar_service=_Calendar([day]),
    )
    root = tmp_path / "ai_trading" / "runtime" / "replay" / "runs" / "partial_target_demo"
    _make_model_replay_child(root, day, "atd_" + "1" * 32)
    _write_json(
        root / "history" / day / ("atd_" + "1" * 32) / "target_portfolio.json",
        {
            "status": "partial",
            "seats": {
                "stable": {"status": "accepted"},
                "trend": {"status": "unavailable"},
                "opportunistic": {"status": "accepted"},
                "explorer": {"status": "accepted"},
            },
        },
    )
    result = audit_ai_historical_replay_run(
        replay_id="partial_target_demo", project_root=tmp_path
    )
    assert result["status"] == "partial"
    assert result["days"][0]["status"] == "rejected"
    assert "target_portfolio_not_ready" in result["days"][0]["errors"]
    assert "target_seat_not_accepted:trend" in result["days"][0]["errors"]


def test_audit_rejects_target_with_fallback_finalizer(tmp_path: Path) -> None:
    day = "2026-01-05"
    _write_inputs(tmp_path, day)
    build_ai_historical_replay_preflight(
        replay_id="fallback_finalizer_demo",
        start_date=day,
        end_date=day,
        project_root=tmp_path,
        calendar_service=_Calendar([day]),
    )
    root = tmp_path / "ai_trading" / "runtime" / "replay" / "runs" / "fallback_finalizer_demo"
    request_id = "atd_" + "2" * 32
    _make_model_replay_child(root, day, request_id)
    seats = {
        trader: {"status": "accepted"}
        for trader in ("stable", "trend", "opportunistic", "explorer")
    }
    _write_json(
        root / "history" / day / request_id / "target_portfolio.json",
        {"status": "ready", "seats": seats},
    )
    _write_json(
        root / "inbox" / request_id / "shadow_finalize_receipt.json",
        {
            "research_only": True,
            "account_write_performed": False,
            "status": "materialization_rejected",
            "execution_selection": {"selection_source": "fallback"},
        },
    )
    result = audit_ai_historical_replay_run(
        replay_id="fallback_finalizer_demo", project_root=tmp_path
    )
    assert result["status"] == "partial"
    assert result["days"][0]["status"] == "rejected"
    assert "shadow_finalize_not_materialized" in result["days"][0]["errors"]
    assert "shadow_finalize_selection_not_validated" in result["days"][0]["errors"]
