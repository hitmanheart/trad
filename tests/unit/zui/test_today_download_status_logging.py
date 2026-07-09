"""
文件路径：tests/unit/zui/test_today_download_status_logging.py
文件名：test_today_download_status_logging.py
文件职责：验证 today_download_status 在读取下载任务状态失败时使用参数化日志。
"""

from __future__ import annotations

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
