from __future__ import annotations

from datetime import datetime
from pathlib import Path

from share.types import DataType
from zservices.data.download_status_manager import DownloadStatusManager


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
    assert summary["total_rows"] >= 3
    assert summary["failed_rows"] >= 1
    assert summary["date_count"] >= 2
    assert "stock" in (summary.get("data_types") or [])

    latest = manager.get_latest_download_timestamp()
    assert latest is not None

    recent = manager.get_recent_batch_summary(window_minutes=10)
    assert recent["total_rows"] >= 3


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
