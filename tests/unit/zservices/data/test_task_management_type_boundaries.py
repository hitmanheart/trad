"""
文件路径：tests/unit/zservices/data/test_task_management_type_boundaries.py
文件名：test_task_management_type_boundaries.py
主要功能/职责：验证 data task management extension 的 metadata 类型边界。
"""

from __future__ import annotations

from zservices.data.core.download_types import DownloadStatus
from zservices.data.extensions.task_management import TaskManagementExtension


def test_task_management_metadata_and_status_flow() -> None:
    extension = TaskManagementExtension()

    task_id = extension.create_task(
        "download",
        "stock",
        ["000001.SZ"],
        priority=3,
        source="unit",
    )
    task = extension.get_task_status(task_id)

    assert task is not None
    assert task.metadata == {"priority": 3, "source": "unit"}
    assert task.status == DownloadStatus.PENDING

    assert extension.start_task(task_id) == DownloadStatus.RUNNING
    extension.update_progress(task_id, 0.5)
    updated = extension.get_task_status(task_id)
    assert updated is not None
    assert updated.progress == 0.5
    assert extension.cancel_task(task_id) is True
    assert extension.list_tasks()[0].status == DownloadStatus.CANCELLED
