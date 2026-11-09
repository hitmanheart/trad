"""
文件路径：tests/unit/tools/test_accounting_health_check.py
文件名：test_accounting_health_check.py
文件职责：验证 accounting health check 对事件账本与 formal seat 的显式诊断规则。
"""

from __future__ import annotations

import json
from pathlib import Path

from tools.checks.accounting_health_check import build_accounting_health_report
from zservices.accounting.account_snapshot_service import (
    _events_in_time_order,
    _events_sha256,
)


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _base_snapshot(*, as_of_date: str, stable_cash: float) -> dict:
    seat_cash = {
        "stable": stable_cash,
        "trend": 40000.0,
        "opportunistic": 40000.0,
        "explorer": 40000.0,
    }
    return {
        "as_of_date": as_of_date,
        "status": "ok",
        "cash": sum(seat_cash.values()),
        "current_portfolio_value": sum(seat_cash.values()),
        "positions": {},
        "seat_cash_by_id": seat_cash,
        "seats": {seat_id: {"cash": cash, "positions": {}} for seat_id, cash in seat_cash.items()},
        "evidence": {},
    }


def test_build_accounting_health_report_fails_when_formal_seat_cash_is_persistently_negative(
    tmp_path: Path,
) -> None:
    accounting_dir = tmp_path / "runtime_data" / "accounting"
    _write_json(accounting_dir / "account_snapshot_last.json", _base_snapshot(as_of_date="2026-06-26", stable_cash=-100.0))
    _write_json(accounting_dir / "account_epoch.json", {})
    (accounting_dir / "account_events.jsonl").write_text("", encoding="utf-8")
    _write_json(
        accounting_dir / "account_snapshot_history" / "2026-06-26_account_snapshot.json",
        _base_snapshot(as_of_date="2026-06-26", stable_cash=-100.0),
    )
    _write_json(
        accounting_dir / "account_snapshot_history" / "2026-06-25_account_snapshot.json",
        _base_snapshot(as_of_date="2026-06-25", stable_cash=-90.0),
    )

    report = build_accounting_health_report(tmp_path)

    assert report["status"] == "fail"
    assert "formal_seat_cash_persistently_negative:stable=2" in report["failures"]
    assert report["summary"]["formal_seat_negative_cash_count"] == 1
    assert report["summary"]["formal_seat_persistently_negative_cash_count"] == 1
    assert report["formal_seat_negative_cash_streaks"] == {"stable": 2}


def test_build_accounting_health_report_warns_when_formal_seat_cash_is_negative_for_single_day(
    tmp_path: Path,
) -> None:
    accounting_dir = tmp_path / "runtime_data" / "accounting"
    _write_json(accounting_dir / "account_snapshot_last.json", _base_snapshot(as_of_date="2026-06-26", stable_cash=-100.0))
    _write_json(accounting_dir / "account_epoch.json", {})
    (accounting_dir / "account_events.jsonl").write_text("", encoding="utf-8")
    _write_json(
        accounting_dir / "account_snapshot_history" / "2026-06-26_account_snapshot.json",
        _base_snapshot(as_of_date="2026-06-26", stable_cash=-100.0),
    )
    _write_json(
        accounting_dir / "account_snapshot_history" / "2026-06-25_account_snapshot.json",
        _base_snapshot(as_of_date="2026-06-25", stable_cash=200.0),
    )

    report = build_accounting_health_report(tmp_path)

    assert report["status"] == "ok"
    assert report["failures"] == []
    assert "formal_seat_cash_negative:stable" in report["warnings"]
    assert report["summary"]["formal_seat_negative_cash_count"] == 1
    assert report["summary"]["formal_seat_persistently_negative_cash_count"] == 0
    assert report["formal_seat_negative_cash_streaks"] == {"stable": 1}


def test_build_accounting_health_report_fails_on_missing_or_duplicate_event_id(tmp_path: Path) -> None:
    accounting_dir = tmp_path / "runtime_data" / "accounting"
    _write_json(accounting_dir / "account_snapshot_last.json", _base_snapshot(as_of_date="2026-06-26", stable_cash=100.0))
    _write_json(accounting_dir / "account_epoch.json", {})
    (accounting_dir / "account_events.jsonl").write_text(
        "\n".join(
            [
                json.dumps({"event_id": "duplicate", "event_time": "2026-06-26T09:00:00", "type": "deposit", "payload": {"amount": 100.0}}),
                json.dumps({"event_id": "duplicate", "event_time": "2026-06-26T09:01:00", "type": "deposit", "payload": {"amount": 100.0}}),
                json.dumps({"event_time": "2026-06-26T09:02:00", "type": "deposit", "payload": {"amount": 100.0}}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    report = build_accounting_health_report(tmp_path)

    assert report["status"] == "fail"
    assert "account_events_event_id_duplicate" in report["failures"]
    assert "account_events_event_id_missing" in report["failures"]
    assert report["summary"]["duplicate_event_id_count"] == 1
    assert report["summary"]["missing_event_id_count"] == 1


def test_build_accounting_health_report_checks_snapshot_ledger_provenance(tmp_path: Path) -> None:
    accounting_dir = tmp_path / "runtime_data" / "accounting"
    event = {
        "event_id": "deposit_1",
        "event_time": "2026-06-26T09:00:00+08:00",
        "type": "deposit",
        "payload": {"amount": 100.0},
    }
    ordered = _events_in_time_order([event])
    snapshot = _base_snapshot(as_of_date="2026-06-26", stable_cash=50025.0)
    snapshot.update(
        {
            "epoch_id": "epoch_test",
            "source_event_count": 1,
            "source_events_sha256": _events_sha256(ordered),
        }
    )
    _write_json(accounting_dir / "account_snapshot_last.json", snapshot)
    _write_json(
        accounting_dir / "account_epoch.json",
        {"reset_at": "2026-06-18", "initial_capital": 200000.0, "epoch_id": "epoch_test"},
    )
    (accounting_dir / "account_events.jsonl").write_text(json.dumps(event) + "\n", encoding="utf-8")

    report = build_accounting_health_report(tmp_path)

    assert report["summary"]["snapshot_provenance_failure"] is None
    assert "account_snapshot_source_event_count_mismatch" not in report["failures"]

    snapshot["source_event_count"] = 0
    _write_json(accounting_dir / "account_snapshot_last.json", snapshot)
    report = build_accounting_health_report(tmp_path)

    assert report["status"] == "fail"
    assert "account_snapshot_source_event_count_mismatch" in report["failures"]

    snapshot["source_event_count"] = 1
    snapshot["source_events_sha256"] = "stale"
    _write_json(accounting_dir / "account_snapshot_last.json", snapshot)
    _write_json(
        accounting_dir / "account_snapshot_history" / "2026-06-26_account_snapshot.json",
        snapshot,
    )
    report = build_accounting_health_report(tmp_path)

    assert "account_snapshot_source_events_sha256_mismatch" in report["failures"]
    assert report["summary"]["history_snapshot_provenance_failure_count"] == 1
    assert report["history_snapshot_provenance_failures"] == [
        "2026-06-26:account_snapshot_source_events_sha256_mismatch"
    ]


def test_schema_v2_snapshot_requires_provenance(tmp_path: Path) -> None:
    accounting_dir = tmp_path / "runtime_data" / "accounting"
    snapshot = _base_snapshot(as_of_date="2026-06-26", stable_cash=50000.0)
    snapshot["schema_version"] = 2
    _write_json(accounting_dir / "account_snapshot_last.json", snapshot)
    _write_json(
        accounting_dir / "account_epoch.json",
        {"reset_at": "2026-06-18", "initial_capital": 200000.0, "epoch_id": "epoch_test"},
    )
    (accounting_dir / "account_events.jsonl").write_text("", encoding="utf-8")

    report = build_accounting_health_report(tmp_path)

    assert report["status"] == "fail"
    assert "account_snapshot_provenance_missing" in report["failures"]


def _write_replayable_cash_history(*, accounting_dir: Path, historical_cash: float) -> None:
    as_of_date = "2026-06-26"
    snapshot = _base_snapshot(as_of_date=as_of_date, stable_cash=50000.0)
    snapshot["cash"] = historical_cash
    snapshot["current_portfolio_value"] = historical_cash
    snapshot["seat_cash_by_id"] = {
        "stable": 50025.0,
        "trend": 50025.0,
        "opportunistic": 50025.0,
        "explorer": 50025.0,
    }
    snapshot["seats"] = {
        seat_id: {"cash": cash, "positions": {}}
        for seat_id, cash in snapshot["seat_cash_by_id"].items()
    }
    snapshot["evidence"] = {
        "account_epoch_initial_capital_seed": {"initial_capital": 200000.0}
    }
    _write_json(accounting_dir / "account_snapshot_last.json", snapshot)
    _write_json(
        accounting_dir / "account_snapshot_history" / f"{as_of_date}_account_snapshot.json",
        snapshot,
    )
    _write_json(
        accounting_dir / "account_epoch.json",
        {
            "reset_at": "2026-06-18",
            "initial_capital": 200000.0,
            "epoch_id": "epoch_test",
        },
    )
    (accounting_dir / "account_events.jsonl").write_text(
        json.dumps(
            {
                "event_id": "deposit_1",
                "event_time": "2026-06-26T09:00:00+08:00",
                "type": "deposit",
                "payload": {"amount": 100.0},
            }
        )
        + "\n",
        encoding="utf-8",
    )


def test_build_accounting_health_report_accepts_history_matching_ledger_replay(
    tmp_path: Path,
) -> None:
    accounting_dir = tmp_path / "runtime_data" / "accounting"
    _write_replayable_cash_history(accounting_dir=accounting_dir, historical_cash=200100.0)

    report = build_accounting_health_report(tmp_path)

    assert report["status"] == "ok"
    assert report["summary"]["history_replay_checked_date_count"] == 1
    assert report["summary"]["history_replay_mismatch_date_count"] == 0
    assert report["history_replay_consistency"]["mismatches"] == []


def test_build_accounting_health_report_marks_legacy_history_unverifiable(
    tmp_path: Path,
) -> None:
    accounting_dir = tmp_path / "runtime_data" / "accounting"
    as_of_date = "2026-06-26"
    snapshot = _base_snapshot(as_of_date=as_of_date, stable_cash=50000.0)
    snapshot.update(
        {
            "cash": 200000.0,
            "current_portfolio_value": 200000.0,
            "seat_cash_by_id": {
                "stable": 50000.0,
                "trend": 50000.0,
                "opportunistic": 50000.0,
                "explorer": 50000.0,
            },
            "evidence": {
                "account_epoch_initial_capital_seed": {"initial_capital": 200000.0}
            },
        }
    )
    _write_json(accounting_dir / "account_snapshot_last.json", snapshot)
    _write_json(
        accounting_dir / "account_snapshot_history" / f"{as_of_date}_account_snapshot.json",
        snapshot,
    )
    _write_json(
        accounting_dir / "account_epoch.json",
        {"reset_at": "2026-06-18", "initial_capital": 200000.0, "epoch_id": "epoch_test"},
    )
    (accounting_dir / "account_events.jsonl").write_text(
        json.dumps(
            {
                "event_id": "legacy_fill",
                "event_time": f"{as_of_date}T09:30:00+08:00",
                "type": "fill",
                "payload": {
                    "symbol": "AAA",
                    "side": "buy",
                    "quantity": 100.0,
                    "price": 10.0,
                    "source_scope": "official_team_plan",
                    "owner_trader": "stable",
                    "seat_id": "stable",
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )

    report = build_accounting_health_report(tmp_path)

    assert report["status"] == "ok"
    assert report["summary"]["history_replay_unverifiable_date_count"] == 1
    assert report["warnings"] == ["accounting_history_replay_unverifiable:1"]
    assert report["history_replay_consistency"]["unverifiable"][0]["replay_reasons"][0] == (
        "legacy_event_schema_unverifiable"
    )


def test_build_accounting_health_report_fails_when_history_drifted_from_ledger_replay(
    tmp_path: Path,
) -> None:
    accounting_dir = tmp_path / "runtime_data" / "accounting"
    _write_replayable_cash_history(accounting_dir=accounting_dir, historical_cash=200000.0)
    latest = _base_snapshot(as_of_date="2026-06-26", stable_cash=50000.0)
    latest["cash"] = 200100.0
    latest["current_portfolio_value"] = 200100.0
    latest["seat_cash_by_id"] = {
        "stable": 50000.0,
        "trend": 50000.0,
        "opportunistic": 50000.0,
        "explorer": 50000.0,
    }
    latest["evidence"] = {
        "account_epoch_initial_capital_seed": {"initial_capital": 200000.0}
    }
    _write_json(accounting_dir / "account_snapshot_last.json", latest)

    report = build_accounting_health_report(tmp_path)

    assert report["status"] == "fail"
    assert "accounting_history_replay_mismatch:1" in report["failures"]
    assert report["summary"]["history_replay_mismatch_date_count"] == 1
    mismatch = report["history_replay_consistency"]["mismatches"][0]
    assert mismatch["as_of_date"] == "2026-06-26"
    assert mismatch["cash"] == {"actual": 200000.0, "expected": 200100.0}


def test_build_accounting_health_report_fails_when_history_position_quantity_drifted(
    tmp_path: Path,
) -> None:
    accounting_dir = tmp_path / "runtime_data" / "accounting"
    as_of_date = "2026-06-26"
    correct_snapshot = _base_snapshot(as_of_date=as_of_date, stable_cash=48999.0)
    correct_snapshot.update(
        {
            "cash": 198999.0,
            "current_portfolio_value": 199999.0,
            "positions": {"AAA": {"shares": 100.0}},
            "seat_cash_by_id": {
                "stable": 48999.0,
                "trend": 50000.0,
                "opportunistic": 50000.0,
                "explorer": 50000.0,
            },
            "evidence": {
                "prices_used": {"AAA": 10.0},
                "account_epoch_initial_capital_seed": {"initial_capital": 200000.0},
            },
        }
    )
    stale_history = dict(correct_snapshot)
    stale_history["positions"] = {"AAA": {"shares": 200.0}}
    _write_json(accounting_dir / "account_snapshot_last.json", correct_snapshot)
    _write_json(
        accounting_dir / "account_snapshot_history" / f"{as_of_date}_account_snapshot.json",
        stale_history,
    )
    _write_json(
        accounting_dir / "account_epoch.json",
        {"reset_at": "2026-06-18", "initial_capital": 200000.0, "epoch_id": "epoch_test"},
    )
    (accounting_dir / "account_events.jsonl").write_text(
        json.dumps(
            {
                "event_id": "fill_1",
                "event_time": "2026-06-26T09:30:00+08:00",
                "type": "fill",
                "payload": {
                    "symbol": "AAA",
                    "side": "buy",
                    "quantity": 100.0,
                    "price": 10.0,
                    "fees_total": 1.0,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )

    report = build_accounting_health_report(tmp_path)

    assert "accounting_history_replay_mismatch:1" in report["failures"]
    mismatch = report["history_replay_consistency"]["mismatches"][0]
    assert mismatch["position_shares"] == [
        {"key": "AAA", "actual": 200.0, "expected": 100.0}
    ]


def test_build_accounting_health_report_checks_pre_event_reset_seed_history(
    tmp_path: Path,
) -> None:
    accounting_dir = tmp_path / "runtime_data" / "accounting"
    as_of_date = "2026-06-18"
    latest = _base_snapshot(as_of_date=as_of_date, stable_cash=50000.0)
    latest.update(
        {
            "cash": 200000.0,
            "current_portfolio_value": 200000.0,
            "seat_cash_by_id": {
                "stable": 50000.0,
                "trend": 50000.0,
                "opportunistic": 50000.0,
                "explorer": 50000.0,
            },
            "evidence": {
                "account_epoch_initial_capital_seed": {"initial_capital": 200000.0}
            },
        }
    )
    stale_history = {
        "as_of_date": as_of_date,
        "status": "no_data",
        "cash": 0.0,
        "current_portfolio_value": 0.0,
        "positions": {"AAA": {"shares": 100.0}},
        "seat_cash_by_id": {},
        "evidence": {},
    }
    _write_json(accounting_dir / "account_snapshot_last.json", latest)
    _write_json(
        accounting_dir / "account_snapshot_history" / f"{as_of_date}_account_snapshot.json",
        stale_history,
    )
    _write_json(
        accounting_dir / "account_epoch.json",
        {"reset_at": as_of_date, "initial_capital": 200000.0, "epoch_id": "epoch_test"},
    )
    (accounting_dir / "account_events.jsonl").write_text("", encoding="utf-8")

    report = build_accounting_health_report(tmp_path)

    assert "accounting_history_replay_mismatch:1" in report["failures"]
    mismatch = report["history_replay_consistency"]["mismatches"][0]
    assert mismatch["snapshot_status"] == {"actual": "no_data", "expected": "ok"}
    assert mismatch["cash"] == {"actual": 0.0, "expected": 200000.0}
    assert mismatch["current_portfolio_value"] == {
        "actual": 0.0,
        "expected": 200000.0,
    }
    assert len(mismatch["seat_cash_by_id"]) == 4
