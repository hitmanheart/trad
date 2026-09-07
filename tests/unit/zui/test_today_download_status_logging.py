"""
文件路径：tests/unit/zui/test_today_download_status_logging.py
文件名：test_today_download_status_logging.py
文件职责：验证 today_download_status 在读取下载任务状态失败时使用参数化日志。
"""

from __future__ import annotations

from datetime import datetime
from unittest.mock import patch

from zui.pages.data_management_page_modules import today_download_status as status_module


def test_get_today_download_status_logs_error_on_task_manager_failure() -> None:
    error = RuntimeError("queue boom")

    with (
        patch("zservices.jobs.task_queue_manager.resolve_task_queue_manager", side_effect=error),
        patch.object(status_module._module_logger, "error") as mock_error,
    ):
        out = status_module._get_today_download_status()

    assert out == {"status": "error", "error": "queue boom"}
    mock_error.assert_called_once_with("获取今日下载状态失败: %s", error, exc_info=True)


def test_get_today_download_status_does_not_hide_failed_download_as_not_started() -> None:
    task = {
        "_id": "task-failed",
        "status": "failed",
        "error": "provider unavailable",
        "created_at": datetime.now(),
    }
    manager = type("_Manager", (), {})()
    manager.tasks = type(
        "_Tasks",
        (),
        {"find": lambda self, query: type("_Cursor", (), {"sort": lambda self, *args: [task]})()},
    )()

    with patch(
        "zui.services.data_management_operations.get_task_queue_manager",
        return_value=manager,
    ):
        out = status_module._get_today_download_status()

    assert out["status"] == "failed"
    assert out["error"] == "provider unavailable"


def test_get_today_download_status_uses_newest_terminal_task() -> None:
    older_completed = {
        "_id": "task-completed",
        "status": "completed",
        "created_at": datetime(2026, 9, 7, 8, 0),
    }
    newer_failed = {
        "_id": "task-failed-newer",
        "status": "failed",
        "error": "new provider failure",
        "created_at": datetime(2026, 9, 7, 9, 0),
    }
    manager = type("_Manager", (), {})()
    manager.tasks = type(
        "_Tasks",
        (),
        {
            "find": lambda self, query: type(
                "_Cursor",
                (),
                {"sort": lambda self, *args: [newer_failed, older_completed]},
            )()
        },
    )()

    with patch(
        "zui.services.data_management_operations.get_task_queue_manager",
        return_value=manager,
    ):
        out = status_module._get_today_download_status()

    assert out["status"] == "failed"
    assert out["task_id"] == "task-failed-newer"
