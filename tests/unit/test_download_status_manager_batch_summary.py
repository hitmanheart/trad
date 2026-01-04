from __future__ import annotations

from datetime import datetime

from share.types import DataType
from zservices.data.download_status_manager import DownloadStatusManager


def test_download_status_manager_batch_summary(tmp_path) -> None:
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
