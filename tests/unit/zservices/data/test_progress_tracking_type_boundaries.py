"""
文件路径：tests/unit/zservices/data/test_progress_tracking_type_boundaries.py
文件名：test_progress_tracking_type_boundaries.py
主要功能/职责：验证数据下载进度跟踪扩展的 metadata 类型边界。
"""

from __future__ import annotations

from zservices.data.extensions.progress_tracking import (
    ProgressInfo,
    ProgressTrackingExtension,
)


def test_progress_tracker_metadata_callback_and_statistics() -> None:
    seen: list[ProgressInfo] = []
    extension = ProgressTrackingExtension()
    tracker = extension.track_progress(
        "task-1",
        4,
        progress_callback=seen.append,
    )

    tracker.set_metadata("source", "unit")
    tracker.update_progress(completed=2, current_item="000001.SZ", status_message="half")

    progress = extension.get_progress("task-1")
    stats = extension.get_statistics("task-1")

    assert progress is not None
    assert progress.metadata == {"source": "unit"}
    assert progress.progress_percentage == 50.0
    assert progress.current_item == "000001.SZ"
    assert seen[-1].status_message == "half"
    assert stats is not None
    assert stats.metadata == {"source": "unit"}
    assert stats.success_rate == 50.0
    assert extension.list_active_tasks() == ["task-1"]


def test_progress_tracking_extension_remove_tracker() -> None:
    extension = ProgressTrackingExtension()
    extension.track_progress("task-1", 1)

    assert extension.remove_tracker("task-1") is True
    assert extension.get_progress("task-1") is None
    assert extension.remove_tracker("task-1") is False
