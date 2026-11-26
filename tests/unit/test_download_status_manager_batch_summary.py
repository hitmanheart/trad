from __future__ import annotations

import ast
from datetime import datetime
from pathlib import Path

import pytest

from share.types import DataType
from zservices.data.download_status_manager import DownloadStatusManager


def _require_int(value: object) -> int:
    assert isinstance(value, int)
    return value


def _require_texts(value: object) -> list[str]:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return [item for item in value if isinstance(item, str)]


def test_download_status_manager_import_surface_stays_allowlisted() -> None:
    root = Path(__file__).resolve().parents[2]
    manager_module = "zservices.data.download_status_manager"
    allowed_paths = {
        Path("zservices/data/data_download_web_service.py"),
        Path("zservices/jobs/data_update_scheduler/scheduler_handlers_mixin.py"),
    }
    scan_roots = [
        root / "tools",
        root / "zservices",
        root / "zui",
    ]

    violations: list[str] = []
    for scan_root in scan_roots:
        if not scan_root.exists():
            continue
        for path in sorted(scan_root.rglob("*.py")):
            relative_path = path.relative_to(root)
            if relative_path in allowed_paths:
                continue

            src = path.read_text(encoding="utf-8", errors="ignore")
            if "download_status_manager" not in src:
                continue

            tree = ast.parse(src, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name == manager_module:
                            violations.append(f"{relative_path.as_posix()}: import {manager_module}")
                elif isinstance(node, ast.ImportFrom) and node.module == manager_module:
                    violations.append(f"{relative_path.as_posix()}: from {manager_module} import ...")

    assert not violations, (
        "download_status_manager 只允许 data web 与正式 scheduler handler 直接消费；"
        "新消费者应通过 DataDownloadWebService、scheduler handler 或明确 readout adapter 接入。\n"
        + "\n".join(violations)
    )


def test_download_status_manager_batch_summary(tmp_path: Path) -> None:
    db_path = tmp_path / "download_status.db"
    manager = DownloadStatusManager(db_path=str(db_path), retention_days=None)

    start_ts = datetime.now().isoformat()
    manager.record_download_attempt(date="2025-01-01", data_type=DataType.STOCK, status="success", record_count=1)
    manager.record_download_attempt(
        date="2025-01-01", data_type=DataType.SHARE_CAPITAL, status="success", record_count=1
    )
    manager.record_download_attempt(date="2025-01-02", data_type=DataType.STOCK, status="failed", error_msg="boom")
    end_ts = datetime.now().isoformat()

    rows = manager.get_download_history_window(start_timestamp=start_ts, end_timestamp=end_ts)
    assert len(rows) >= 3

    summary = manager.get_download_batch_summary(start_timestamp=start_ts, end_timestamp=end_ts)
    assert _require_int(summary["total_rows"]) >= 3
    assert _require_int(summary["failed_rows"]) >= 1
    assert _require_int(summary["date_count"]) >= 2
    assert "stock" in _require_texts(summary.get("data_types"))

    latest = manager.get_latest_download_timestamp()
    assert latest is not None

    recent = manager.get_recent_batch_summary(window_minutes=10)
    assert _require_int(recent["total_rows"]) >= 3


def test_download_status_manager_get_today_status_contains_failed_types(tmp_path: Path) -> None:
    db_path = tmp_path / "download_status.db"
    manager = DownloadStatusManager(db_path=str(db_path), retention_days=None)

    update_id = manager.start_daily_update(
        date="2025-01-03",
        trigger_type="manual",
        data_types=[DataType.STOCK, DataType.MARGIN],
    )
    manager.update_daily_progress(update_id, DataType.STOCK, status="success", records=10)
    manager.update_daily_progress(update_id, DataType.MARGIN, status="failed", error="empty provider result")
    manager.complete_daily_update(update_id, status="completed")

    status = manager.get_today_status("2025-01-03")
    assert status["success_types"] == 1
    assert status["failed_types"] == 1
    assert status["total_types"] == 2


def test_download_status_manager_effective_status_keeps_db_failed_with_raw_complete(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_path = tmp_path / "download_status.db"
    manager = DownloadStatusManager(db_path=str(db_path), retention_days=None)

    update_id = manager.start_daily_update(
        date="2026-05-29",
        trigger_type="auto",
        data_types=[DataType.STOCK, DataType.FUND_DATA],
    )
    manager.update_daily_progress(update_id, DataType.STOCK, status="success", records=10)
    manager.update_daily_progress(update_id, DataType.FUND_DATA, status="failed", error="date_index")
    manager.complete_daily_update(update_id, status="completed")

    from zservices.preflight import raw_snapshot_coverage_audit_service as audit

    monkeypatch.chdir(tmp_path)
    calendar = tmp_path / audit.CALENDAR_SSOT_DEFAULT
    calendar.parent.mkdir(parents=True)
    calendar.write_text("trade_date,is_open\n20260528,1\n20260529,1\n20260530,0\n", encoding="utf-8")
    spec = next(spec for spec in audit.DATASETS_DEFAULT if spec.key == "stock_daily_snapshot")
    monkeypatch.setattr(audit, "DATASETS_DEFAULT", [spec])
    snapshots = tmp_path / spec.rel_dir
    snapshots.mkdir(parents=True)
    (snapshots / "20260528_stock_daily.csv").write_text("date\n20260528\n", encoding="utf-8")
    current = snapshots / "20260529_stock_daily.csv"
    current.touch()

    missing = manager.get_today_status("2026-05-29", include_raw_audit=True)
    assert missing["effective_data_status"] == "raw_incomplete"
    missing_coverage = missing["raw_snapshot_coverage"]
    assert isinstance(missing_coverage, dict)
    assert missing_coverage["datasets_missing_latest_expected"] == [spec.key]
    assert not audit.has_required_snapshot_coverage_for_day(trade_date="2026-05-29")
    current.write_text("date\n20260529\n", encoding="utf-8")

    status = manager.get_today_status("2026-05-29", include_raw_audit=True)
    assert status["status"] == "completed"
    assert status["failed_types"] == 1
    assert status["effective_data_status"] == "db_failed_raw_complete"
    assert status["effective_updated"] is True
    assert status["db_status_overridden_by_raw_coverage"] is True
    assert status["raw_audit_complete_day"] == "2026-05-29"
    assert audit.has_required_snapshot_coverage_for_day(trade_date="2026-05-29")
    weekend = manager.get_today_status("2026-05-30", include_raw_audit=True)
    weekend_coverage = weekend["raw_snapshot_coverage"]
    assert isinstance(weekend_coverage, dict)
    assert weekend_coverage["latest_expected_open_day"] == "20260529"
    assert weekend["effective_updated"] is False
    assert not audit.has_required_snapshot_coverage_for_day(trade_date="2026-05-30")
