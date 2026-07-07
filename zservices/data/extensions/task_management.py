"""任务管理扩展

添加任务生命周期管理能力.
"""

from zinfra.logging import get_logger
from dataclasses import dataclass, field
from datetime import datetime

from zservices.data.core.download_types import DownloadStatus

JsonDict = dict[str, object]


@dataclass
class TaskInfo:
    """任务信息"""
    task_id: str
    task_type: str
    data_type: str
    symbols: list[str]
    status: DownloadStatus
    progress: float = 0.0
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)
    error_message: str | None = None
    metadata: JsonDict = field(default_factory=dict)


class TaskManagementExtension:
    """任务管理扩展

    提供任务生命周期管理:
    - 创建任务
    - 启动/暂停/取消任务
    - 查询任务状态
    - 任务历史记录
    """

    def __init__(self) -> None:
        self.logger = get_logger(__name__)
        self._tasks: dict[str, TaskInfo] = {}  # 内存存储 (简化版)

    def create_task(
        self,
        task_type: str,
        data_type: str,
        symbols: list[str],
        **params: object,
    ) -> str:
        """创建下载任务

        Args:
            task_type: 任务类型
            data_type: 数据类型
            symbols: 股票代码列表
            **params: 其他参数

        Returns:
            str: 任务ID
        """
        task_id = f"{data_type}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

        task = TaskInfo(
            task_id=task_id,
            task_type=task_type,
            data_type=data_type,
            symbols=symbols,
            status=DownloadStatus.PENDING,
            metadata={str(key): value for key, value in params.items()}
        )

        self._tasks[task_id] = task
        self.logger.info(f"Task created: {task_id}")

        return task_id

    def start_task(self, task_id: str) -> DownloadStatus:
        """启动任务"""
        if task_id not in self._tasks:
            raise ValueError(f"Task not found: {task_id}")

        task = self._tasks[task_id]
        task.status = DownloadStatus.RUNNING
        task.updated_at = datetime.now()

        self.logger.info(f"Task started: {task_id}")
        return task.status

    def pause_task(self, task_id: str) -> bool:
        """暂停任务"""
        if task_id not in self._tasks:
            return False

        task = self._tasks[task_id]
        task.status = DownloadStatus.PENDING
        task.updated_at = datetime.now()

        self.logger.info(f"Task paused: {task_id}")
        return True

    def cancel_task(self, task_id: str) -> bool:
        """取消任务"""
        if task_id not in self._tasks:
            return False

        task = self._tasks[task_id]
        task.status = DownloadStatus.CANCELLED
        task.updated_at = datetime.now()

        self.logger.info(f"Task cancelled: {task_id}")
        return True

    def get_task_status(self, task_id: str) -> TaskInfo | None:
        """查询任务状态"""
        return self._tasks.get(task_id)

    def update_progress(self, task_id: str, progress: float) -> None:
        """更新任务进度"""
        if task_id in self._tasks:
            self._tasks[task_id].progress = progress
            self._tasks[task_id].updated_at = datetime.now()

    def list_tasks(self) -> list[TaskInfo]:
        """列出所有任务"""
        return list(self._tasks.values())
