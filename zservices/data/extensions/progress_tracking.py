"""
文件路径：zservices/data/extensions/progress_tracking.py
文件名：progress_tracking.py
文件职责：提供数据下载进度跟踪、进度回调和下载统计能力。
"""

from dataclasses import dataclass, field
from datetime import datetime
from collections.abc import Callable

from zinfra.logging import get_logger

JsonDict = dict[str, object]


@dataclass
class ProgressInfo:
    """进度信息"""
    task_id: str
    total_items: int
    completed_items: int
    failed_items: int
    current_item: str | None = None
    progress_percentage: float = 0.0
    estimated_remaining_seconds: float | None = None
    status_message: str = ""
    metadata: JsonDict = field(default_factory=dict)

    def __post_init__(self) -> None:
        """计算进度百分比"""
        if self.total_items > 0:
            self.progress_percentage = (self.completed_items / self.total_items) * 100


@dataclass
class DownloadStatistics:
    """下载统计信息"""
    task_id: str
    start_time: datetime
    end_time: datetime | None = None
    total_duration_seconds: float = 0.0
    total_items: int = 0
    completed_items: int = 0
    failed_items: int = 0
    success_rate: float = 0.0
    average_time_per_item: float = 0.0
    items_per_second: float = 0.0
    metadata: JsonDict = field(default_factory=dict)

    def __post_init__(self) -> None:
        """计算统计指标"""
        if self.end_time is None:
            self.end_time = datetime.now()

        self.total_duration_seconds = (self.end_time - self.start_time).total_seconds()

        if self.total_items > 0:
            self.success_rate = (self.completed_items / self.total_items) * 100

        if self.completed_items > 0 and self.total_duration_seconds > 0:
            self.average_time_per_item = self.total_duration_seconds / self.completed_items
            self.items_per_second = self.completed_items / self.total_duration_seconds


class ProgressTracker:
    """进度跟踪器

    提供实时进度更新和回调机制.
    """

    def __init__(
        self,
        task_id: str,
        total_items: int,
        progress_callback: Callable[[ProgressInfo], None] | None = None
    ) -> None:
        self.task_id = task_id
        self.total_items = total_items
        self.progress_callback = progress_callback

        # 进度状态
        self.completed_items = 0
        self.failed_items = 0
        self.current_item: str | None = None
        self.status_message = "Starting..."

        # 时间统计
        self.start_time = datetime.now()
        self.last_update_time = self.start_time

        # 元数据
        self.metadata: JsonDict = {}

        self.logger = get_logger(__name__)

    def update_progress(
        self,
        completed: int | None = None,
        failed: int | None = None,
        current_item: str | None = None,
        status_message: str | None = None
    ) -> None:
        """更新进度

        Args:
            completed: 已完成数量 (增量)
            failed: 失败数量 (增量)
            current_item: 当前处理项
            status_message: 状态消息
        """
        if completed is not None:
            self.completed_items += completed

        if failed is not None:
            self.failed_items += failed

        if current_item is not None:
            self.current_item = current_item

        if status_message is not None:
            self.status_message = status_message

        self.last_update_time = datetime.now()

        # 触发回调
        if self.progress_callback:
            progress_info = self.get_progress()
            self.progress_callback(progress_info)

    def set_metadata(self, key: str, value: object) -> None:
        """设置元数据"""
        self.metadata[key] = value

    def get_progress(self) -> ProgressInfo:
        """获取当前进度"""
        # 计算预估剩余时间
        elapsed_seconds = (datetime.now() - self.start_time).total_seconds()
        estimated_remaining = None

        if self.completed_items > 0 and elapsed_seconds > 0:
            remaining_items = self.total_items - self.completed_items - self.failed_items
            time_per_item = elapsed_seconds / self.completed_items
            estimated_remaining = remaining_items * time_per_item

        return ProgressInfo(
            task_id=self.task_id,
            total_items=self.total_items,
            completed_items=self.completed_items,
            failed_items=self.failed_items,
            current_item=self.current_item,
            estimated_remaining_seconds=estimated_remaining,
            status_message=self.status_message,
            metadata=self.metadata.copy()
        )

    def get_statistics(self) -> DownloadStatistics:
        """获取下载统计"""
        return DownloadStatistics(
            task_id=self.task_id,
            start_time=self.start_time,
            end_time=datetime.now(),
            total_items=self.total_items,
            completed_items=self.completed_items,
            failed_items=self.failed_items,
            metadata=self.metadata.copy()
        )

    def is_complete(self) -> bool:
        """检查是否完成"""
        return (self.completed_items + self.failed_items) >= self.total_items


class ProgressTrackingExtension:
    """进度跟踪扩展

    添加进度跟踪能力:
    - 实时进度更新
    - 进度回调
    - 下载统计

    使用示例:
        extension = ProgressTrackingExtension()
        logger = get_logger(__name__)

        # 定义回调函数
        def on_progress(progress: ProgressInfo):
            logger.info("进度: %.1f%%", progress.progress_percentage)

        # 创建跟踪器
        tracker = extension.track_progress(
            task_id="stock_20251018_143000",
            total_items=100,
            progress_callback=on_progress
        )

        # 更新进度
        for i in range(100):
            tracker.update_progress(
                completed=1,
                current_item=f"symbol_{i}",
                status_message=f"Processing {i}/100"
            )

        # 获取统计
        stats = extension.get_statistics("stock_20251018_143000")
        logger.info("成功率: %.1f%%", stats.success_rate)
    """

    def __init__(self) -> None:
        self.logger = get_logger(__name__)
        self._trackers: dict[str, ProgressTracker] = {}

    def track_progress(
        self,
        task_id: str,
        total_items: int,
        progress_callback: Callable[[ProgressInfo], None] | None = None
    ) -> ProgressTracker:
        """创建进度跟踪器

        Args:
            task_id: 任务ID
            total_items: 总项数
            progress_callback: 进度回调函数

        Returns:
            ProgressTracker: 进度跟踪器
        """
        tracker = ProgressTracker(
            task_id=task_id,
            total_items=total_items,
            progress_callback=progress_callback
        )

        self._trackers[task_id] = tracker
        self.logger.info("Progress tracker created: %s", task_id)

        return tracker

    def get_tracker(self, task_id: str) -> ProgressTracker | None:
        """获取进度跟踪器

        Args:
            task_id: 任务ID

        Returns:
            ProgressTracker | None: 进度跟踪器
        """
        return self._trackers.get(task_id)

    def get_progress(self, task_id: str) -> ProgressInfo | None:
        """获取当前进度

        Args:
            task_id: 任务ID

        Returns:
            ProgressInfo | None: 进度信息
        """
        tracker = self._trackers.get(task_id)
        return tracker.get_progress() if tracker else None

    def get_statistics(self, task_id: str) -> DownloadStatistics | None:
        """获取下载统计

        Args:
            task_id: 任务ID

        Returns:
            DownloadStatistics | None: 下载统计
        """
        tracker = self._trackers.get(task_id)
        return tracker.get_statistics() if tracker else None

    def remove_tracker(self, task_id: str) -> bool:
        """移除跟踪器

        Args:
            task_id: 任务ID

        Returns:
            bool: 是否成功移除
        """
        if task_id in self._trackers:
            del self._trackers[task_id]
            self.logger.info(f"Progress tracker removed: {task_id}")
            return True

        return False

    def list_active_tasks(self) -> list[str]:
        """列出所有活动任务

        Returns:
            list[str]: 任务ID列表
        """
        return list(self._trackers.keys())

    def get_all_progress(self) -> dict[str, ProgressInfo]:
        """获取所有任务的进度

        Returns:
            dict[str, ProgressInfo]: 任务进度字典
        """
        return {
            task_id: tracker.get_progress()
            for task_id, tracker in self._trackers.items()
        }
