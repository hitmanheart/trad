"""
文件路径：tests/unit/tools/test_accounting_health_check.py
文件名：test_accounting_health_check.py
文件职责：验证 accounting health check 对事件账本与 formal seat 的显式诊断规则。
"""

from __future__ import annotations

import json
from pathlib import Path

from tools.checks.accounting_health_check import build_accounting_health_report


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _base_snapshot(*, as_of_date: str, stable_cash: float) -> dict:
    return {
        "as_of_date": as_of_date,
        "status": "ok",
        "cash": 100000.0,
        "current_portfolio_value": 100000.0,
        "positions": {},
        "seat_cash_by_id": {
            "stable": stable_cash,
            "trend": 40000.0,
            "opportunistic": 40000.0,
            "explorer": 40000.0,
        },
        "evidence": {},
    }


def _base_seat_ledger(as_of_date: str) -> dict:
    return {
        "as_of_date": as_of_date,
        "seats": {
            "stable": {"cash": 1.0},
            "trend": {"cash": 1.0},
            "opportunistic": {"cash": 1.0},
            "explorer": {"cash": 1.0},
        },
    }


def test_build_accounting_health_report_fails_when_formal_seat_cash_is_persistently_negative(
    tmp_path: Path,
) -> None:
    accounting_dir = tmp_path / "runtime_data" / "accounting"
    _write_json(accounting_dir / "account_snapshot_last.json", _base_snapshot(as_of_date="2026-06-26", stable_cash=-100.0))
    _write_json(accounting_dir / "seat_ledger_last.json", _base_seat_ledger("2026-06-26"))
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
    _write_json(accounting_dir / "seat_ledger_last.json", _base_seat_ledger("2026-06-26"))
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
    _write_json(accounting_dir / "seat_ledger_last.json", _base_seat_ledger("2026-06-26"))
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
