from __future__ import annotations

from datetime import datetime

from share.types import DataType
from zservices.data.download_status_manager import DownloadStatusManager
from zui.services.alert_center_data_service import build_alert_center_snapshot


def test_alert_center_snapshot_includes_background_service_errors(tmp_path) -> None:
    snap = build_alert_center_snapshot(
        window_hours=24,
        now=datetime.now(),
        background_services=[
            {
                "service_id": "api",
                "display_name": "API",
                "status": "error",
                "error_message": "boom",
            }
        ],
        data_update_history=[],
        download_status_db_path=str(tmp_path / "download_status.db"),
    )
    alerts = snap["alerts"]
    assert isinstance(alerts, list)
    assert any(
        str(a.get("title", "")).startswith("\u540e\u53f0\u670d\u52a1\u5f02\u5e38")
        for a in alerts
        if isinstance(a, dict)
    )


def test_alert_center_snapshot_includes_recent_task_failures(tmp_path) -> None:
    snap = build_alert_center_snapshot(
        window_hours=24,
        now=datetime.now(),
        background_services=[],
        data_update_history=[
            {
                "task_id": "t1",
                "task_type": "daily_workflow",
                "status": "failed",
                "created_at": datetime.now().isoformat(),
                "error_message": "failed",
                "_file": "t1.json",
            }
        ],
        download_status_db_path=str(tmp_path / "download_status.db"),
    )
    alerts = snap["alerts"]
    assert any(
        str(a.get("title", "")).startswith("\u540e\u53f0\u4efb\u52a1\u5931\u8d25")
        for a in alerts
        if isinstance(a, dict)
    )


def test_alert_center_snapshot_includes_download_failures(tmp_path) -> None:
    db_path = tmp_path / "download_status.db"
    mgr = DownloadStatusManager(db_path=str(db_path))
    mgr.record_download_attempt(
        date="2026-01-20",
        data_type=DataType.STOCK,
        status="failed",
        error_msg="network",
        record_count=0,
        file_size_kb=0.0,
        download_duration=0.01,
    )

    snap = build_alert_center_snapshot(
        window_hours=24,
        now=datetime.now(),
        background_services=[],
        data_update_history=[],
        download_status_db_path=str(db_path),
    )
    alerts = snap["alerts"]
    assert any(
        "\u6570\u636e\u4e0b\u8f7d\u5b58\u5728\u5931\u8d25\u8bb0\u5f55" in str(a.get("title", ""))
        for a in alerts
        if isinstance(a, dict)
    )
