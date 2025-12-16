"""Extensions package for data download service

可选扩展功能:
- TaskManagementExtension: 任务生命周期管理
- BreakpointResumeExtension: 断点续传 (支持文件/MongoDB)
- ProgressTrackingExtension: 实时进度跟踪
- AsyncDownloadExtension: 异步下载支持
"""

from zservices.data.extensions.async_download import (
    AsyncDownloadExtension,
    AsyncDownloadResult,
    DownloadRequest,
)
from zservices.data.extensions.breakpoint_resume import (
    BreakpointResumeExtension,
    Checkpoint,
    CheckpointStorage,
    FileCheckpointStorage,
    MongoCheckpointStorage,
)
from zservices.data.extensions.progress_tracking import (
    DownloadStatistics,
    ProgressInfo,
    ProgressTracker,
    ProgressTrackingExtension,
)
from zservices.data.extensions.task_management import (
    TaskInfo,
    TaskManagementExtension,
)

__all__ = [
    # Task Management
    "TaskManagementExtension",
    "TaskInfo",
    # Breakpoint Resume
    "BreakpointResumeExtension",
    "Checkpoint",
    "CheckpointStorage",
    "FileCheckpointStorage",
    "MongoCheckpointStorage",
    # Progress Tracking
    "ProgressTrackingExtension",
    "ProgressTracker",
    "ProgressInfo",
    "DownloadStatistics",
    # Async Download
    "AsyncDownloadExtension",
    "AsyncDownloadResult",
    "DownloadRequest",
]
