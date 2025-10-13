#!/usr/bin/env python3
"""
断点续传管理�?
基于MongoDB实现任务状态持久化和断点续传功�?
"""
import logging
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Any

# 可选依赖，仅在使用MongoDB功能时需�?
# from bson import ObjectId
# from pymongo import MongoClient
# from pymongo.collection import Collection

class TaskStatus(Enum):
    """任务状态枚�?""
    PENDING = "pending"  # 待执�?
    RUNNING = "running"  # 运行�?
    PAUSED = "paused"  # 已暂�?
    COMPLETED = "completed"  # 已完�?
    FAILED = "failed"  # 失败
    CANCELLED = "cancelled"  # 已取�?

class TaskType(Enum):
    """任务类型枚举"""
    STOCK_DATA = "stock_data"  # 股票数据下载
    FUND_DATA = "fund_data"  # 资金数据下载
    NEWS_DATA = "news_data"  # 新闻数据下载

@dataclass
class TaskProgress:
    """任务进度信息"""
    total_items: int = 0  # 总项目数
    completed_items: int = 0  # 已完成项目数
    failed_items: int = 0  # 失败项目�?
    current_item: str = ""  # 当前处理项目
    progress_rate: float = 0.0  # 进度百分�?
    estimated_remaining: int | None = None  # 预计剩余时间(�?

    def to_dict(self) -> dict[str, Any]:
        """转换为字�?""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TaskProgress":
        """从字典创�?""
        return cls(**data)

@dataclass
class DownloadTask:
    """下载任务信息"""
    task_id: str  # 任务ID
    task_type: TaskType  # 任务类型
    status: TaskStatus  # 任务状�?
    symbols: list[str]  # 股票代码列表
    start_date: datetime  # 开始日�?
    end_date: datetime  # 结束日期
    progress: TaskProgress  # 进度信息
    created_at: datetime  # 创建时间
    updated_at: datetime  # 更新时间
    started_at: datetime | None = None  # 开始时�?
    completed_at: datetime | None = None  # 完成时间
    error_message: str | None = None  # 错误信息
    config: dict[str, Any] | None = None  # 任务配置
    metadata: dict[str, Any] | None = None  # 元数�?

    def __post_init__(self):
        if self.config is None:
            self.config = {}
        if self.metadata is None:
            self.metadata = {}

    def to_dict(self) -> dict[str, Any]:
        """转换为字�?用于MongoDB存储)"""
        data = asdict(self)
        # 转换枚举为字符串
        data["task_type"] = self.task_type.value
        data["status"] = self.status.value
        # 转换进度对象
        data["progress"] = self.progress.to_dict()
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DownloadTask":
        """从字典创�?从MongoDB读取)"""
        # 转换枚举
        data["task_type"] = TaskType(data["task_type"])
        data["status"] = TaskStatus(data["status"])
        # 转换进度对象
        data["progress"] = TaskProgress.from_dict(data["progress"])
        return cls(**data)

class BreakpointResumeManager:
    """断点续传管理�?
    基于MongoDB实现任务状态持久化和断点续传功�?
    """
    def __init__(self, mongo_uri: str = "mongodb://mongo:27017", database_name: str = "trad_data"):
        self.logger = logging.getLogger(__name__)
        # MongoDB连接配置
        self.mongo_uri = mongo_uri
        self.database_name = database_name
        self.collection_name = "download_tasks"
        # 初始化MongoDB连接
        self._client = None  # MongoClient | None
        self._collection = None  # Collection | None
        # 任务清理配置
        self.task_retention_days = 30  # 任务保留天数
        self.logger.info("断点续传管理器初始化完成")

    def _get_collection(self):
        """获取MongoDB集合(延迟初始�?"""
        # 注意：这部分代码需要MongoDB依赖，如果未安装会抛出异�?
        try:
            from pymongo import MongoClient
            # from pymongo.collection import Collection
        except ImportError:
            raise ImportError("pymongo is required for MongoDB functionality")

        if self._collection is None:
            try:
                self._client = MongoClient(self.mongo_uri)
                database = self._client[self.database_name]
                self._collection = database[self.collection_name]
                # 创建索引
                self._collection.create_index("task_id", unique=True)
                self._collection.create_index("status")
                self._collection.create_index("task_type")
                self._collection.create_index("created_at")
                self._collection.create_index("updated_at")
                self.logger.info(f"MongoDB连接成功: {self.mongo_uri}")
            except Exception as e:
                self.logger.error(f"MongoDB连接失败: {e}")
                raise
        return self._collection

    def create_task(
        self,
        task_type: TaskType,
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
        config: dict[str, Any] | None = None,
    ) -> str:
        """创建新的下载任务
        Args:
            task_type: 任务类型
            symbols: 股票代码列表
            start_date: 开始日�?
            end_date: 结束日期
            config: 任务配置
        Returns:
            str: 任务ID
        """
        try:
            # 注意：这部分代码需要MongoDB依赖，如果未安装会抛出异�?
            try:
                from bson import ObjectId
            except ImportError:
                raise ImportError("bson is required for MongoDB functionality")

            # 生成任务ID
            task_id = f"{task_type.value}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{ObjectId()}"
            # 创建任务对象
            task = DownloadTask(
                task_id=task_id,
                task_type=task_type,
                status=TaskStatus.PENDING,
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
                progress=TaskProgress(total_items=len(symbols)),
                created_at=datetime.now(),
                updated_at=datetime.now(),
                config=config or {},
            )
            # 保存到MongoDB
            collection = self._get_collection()
            collection.insert_one(task.to_dict())
            self.logger.info(
                f"创建下载任务: {task_id}, 类型: {task_type.value}, 股票�? {len(symbols)}"
            )
            return task_id
        except Exception as e:
            self.logger.error(f"创建下载任务失败: {e}")
            raise

    def get_task(self, task_id: str):
        """获取任务信息
        Args:
            task_id: 任务ID
        Returns:
            Optional[DownloadTask]: 任务对象, 不存在时返回None
        """
        try:
            collection = self._get_collection()
            task_data = collection.find_one({"task_id": task_id})
            if task_data:
                # 移除MongoDB的_id字段
                task_data.pop("_id", None)
                return DownloadTask.from_dict(task_data)
            return None
        except Exception as e:
            self.logger.error(f"获取任务信息失败: {e}")
            return None

    def update_task_status(
        self, task_id: str, status: TaskStatus, error_message: str | None = None
    ) -> bool:
        """更新任务状�?
        Args:
            task_id: 任务ID
            status: 新状�?
            error_message: 错误信息(可�?
        Returns:
            bool: 更新是否成功
        """
        try:
            collection = self._get_collection()
            update_data: dict[str, Any] = {"status": status.value, "updated_at": datetime.now()}
            # 设置开始时�?
            if status == TaskStatus.RUNNING:
                update_data["started_at"] = datetime.now()
            # 设置完成时间
            elif status in [TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED]:
                update_data["completed_at"] = datetime.now()
            # 设置错误信息
            if error_message:
                update_data["error_message"] = error_message
            result = collection.update_one({"task_id": task_id}, {"$set": update_data})
            success = result.modified_count > 0
            if success:
                self.logger.info(f"任务状态更新成�? {task_id} -> {status.value}")
            else:
                self.logger.warning(f"任务状态更新失�? {task_id} (任务不存�?")
            return success
        except Exception as e:
            self.logger.error(f"更新任务状态失�? {e}")
            return False

    def update_task_progress(self, task_id: str, progress: TaskProgress) -> bool:
        """更新任务进度
        Args:
            task_id: 任务ID
            progress: 进度信息
        Returns:
            bool: 更新是否成功
        """
        try:
            collection = self._get_collection()
            # 计算进度百分�?
            if progress.total_items > 0:
                progress.progress_rate = (progress.completed_items / progress.total_items) * 100
            result = collection.update_one(
                {"task_id": task_id},
                {"$set": {"progress": progress.to_dict(), "updated_at": datetime.now()}},
            )
            return result.modified_count > 0
        except Exception as e:
            self.logger.error(f"更新任务进度失败: {e}")
            return False

    def get_resumable_tasks(self, task_type: TaskType | None = None) -> list['DownloadTask']:
        """获取可恢复的任务列表
        Args:
            task_type: 任务类型过滤(可�?
        Returns:
            List[DownloadTask]: 可恢复的任务列表
        """
        try:
            collection = self._get_collection()
            # 构建查询条件
            query: dict[str, Any] = {"status": {"$in": [TaskStatus.PAUSED.value, TaskStatus.FAILED.value]}}
            if task_type:
                query["task_type"] = task_type.value
            # 查询任务
            cursor = collection.find(query).sort("updated_at", -1)
            tasks: list[DownloadTask] = []
            for task_data in cursor:
                task_data.pop("_id", None)
                tasks.append(DownloadTask.from_dict(task_data))
            self.logger.info(f"找到 {len(tasks)} 个可恢复的任�?)
            return tasks
        except Exception as e:
            self.logger.error(f"获取可恢复任务失�? {e}")
            return []

    def get_running_tasks(self, task_type: TaskType | None = None) -> list['DownloadTask']:
        """获取正在运行的任务列�?
        Args:
            task_type: 任务类型过滤(可�?
        Returns:
            List[DownloadTask]: 正在运行的任务列�?
        """
        try:
            collection = self._get_collection()
            # 构建查询条件
            query: dict[str, Any] = {"status": TaskStatus.RUNNING.value}
            if task_type:
                query["task_type"] = task_type.value
            # 查询任务
            cursor = collection.find(query).sort("started_at", -1)
            tasks: list[DownloadTask] = []
            for task_data in cursor:
                task_data.pop("_id", None)
                tasks.append(DownloadTask.from_dict(task_data))
            return tasks
        except Exception as e:
            self.logger.error(f"获取运行中任务失�? {e}")
            return []

    def pause_task(self, task_id: str) -> bool:
        """暂停任务
        Args:
            task_id: 任务ID
        Returns:
            bool: 暂停是否成功
        """
        try:
            collection = self._get_collection()
            result = collection.update_one(
                {
                    "task_id": task_id,
                    "status": {"$in": [TaskStatus.RUNNING.value, TaskStatus.PENDING.value]},
                },
                {"$set": {"status": TaskStatus.PAUSED.value, "updated_at": datetime.now()}},
            )
            success = result.modified_count > 0
            if success:
                self.logger.info(f"任务已暂�? {task_id}")
            else:
                self.logger.warning(f"任务暂停失败, 可能任务不存在或状态不允许暂停: {task_id}")
            return success
        except Exception as e:
            self.logger.error(f"暂停任务失败: {e}")
            return False

    def resume_task(self, task_id: str) -> bool:
        """恢复任务
        Args:
            task_id: 任务ID
        Returns:
            bool: 恢复是否成功
        """
        try:
            collection = self._get_collection()
            result = collection.update_one(
                {
                    "task_id": task_id,
                    "status": {"$in": [TaskStatus.PAUSED.value, TaskStatus.FAILED.value]},
                },
                {"$set": {"status": TaskStatus.RUNNING.value, "updated_at": datetime.now()}},
            )
            success = result.modified_count > 0
            if success:
                self.logger.info(f"任务已恢�? {task_id}")
            else:
                self.logger.warning(f"任务恢复失败, 可能任务不存在或状态不允许恢复: {task_id}")
            return success
        except Exception as e:
            self.logger.error(f"恢复任务失败: {e}")
            return False

    def cancel_task(self, task_id: str) -> bool:
        """取消任务
        Args:
            task_id: 任务ID
        Returns:
            bool: 取消是否成功
        """
        try:
            collection = self._get_collection()
            result = collection.update_one(
                {"task_id": task_id, "status": {"$ne": TaskStatus.COMPLETED.value}},
                {
                    "$set": {
                        "status": TaskStatus.CANCELLED.value,
                        "updated_at": datetime.now(),
                        "completed_at": datetime.now(),
                    }
                },
            )
            success = result.modified_count > 0
            if success:
                self.logger.info(f"任务已取�? {task_id}")
            else:
                self.logger.warning(f"任务取消失败, 可能任务不存在或已完�? {task_id}")
            return success
        except Exception as e:
            self.logger.error(f"取消任务失败: {e}")
            return False

    def get_task_history(self, limit: int = 100, task_type: TaskType | None = None) -> list['DownloadTask']:
        """获取任务历史
        Args:
            limit: 返回数量限制
            task_type: 任务类型过滤(可�?
        Returns:
            List[DownloadTask]: 任务历史列表
        """
        try:
            collection = self._get_collection()
            # 构建查询条件
            query: dict[str, Any] = {}
            if task_type:
                query["task_type"] = task_type.value
            # 查询任务(按更新时间倒序)
            cursor = collection.find(query).sort("updated_at", -1).limit(limit)
            tasks: list[DownloadTask] = []
            for task_data in cursor:
                task_data.pop("_id", None)
                tasks.append(DownloadTask.from_dict(task_data))
            return tasks
        except Exception as e:
            self.logger.error(f"获取任务历史失败: {e}")
            return []

    def cleanup_old_tasks(self, retention_days: int | None = None) -> int:
        """清理过期任务
        Args:
            retention_days: 保留天数(可�? 默认使用配置�?
        Returns:
            int: 清理的任务数
        """
        try:
            collection = self._get_collection()
            # 使用指定的保留天数或默认�?
            days = retention_days or self.task_retention_days
            cutoff_date = datetime.now() - timedelta(days=days)
            # 删除过期的已完成、失败或取消的任�?
            result = collection.delete_many(
                {
                    "status": {
                        "$in": [
                            TaskStatus.COMPLETED.value,
                            TaskStatus.FAILED.value,
                            TaskStatus.CANCELLED.value,
                        ]
                    },
                    "updated_at": {"$lt": cutoff_date},
                }
            )
            deleted_count = result.deleted_count
            self.logger.info(f"清理过期任务完成: 删除 {deleted_count} 个任�?)
            return deleted_count
        except Exception as e:
            self.logger.error(f"清理过期任务失败: {e}")
            return 0

    def get_task_statistics(self) -> dict[str, Any]:
        """获取任务统计信息
        Returns:
            Dict[str, Any]: 统计信息
        """
        try:
            collection = self._get_collection()
            # 按状态统�?
            status_pipeline = [{"$group": {"_id": "$status", "count": {"$sum": 1}}}]
            status_stats: dict[str, int] = {}
            for result in collection.aggregate(status_pipeline):
                status_stats[result["_id"]] = result["count"]
            # 按类型统�?
            type_pipeline = [{"$group": {"_id": "$task_type", "count": {"$sum": 1}}}]
            type_stats: dict[str, int] = {}
            for result in collection.aggregate(type_pipeline):
                type_stats[result["_id"]] = result["count"]
            # 总体统计
            total_tasks = collection.count_documents({})
            return {
                "total_tasks": total_tasks,
                "by_status": status_stats,
                "by_type": type_stats,
                "generated_at": datetime.now().isoformat(),
            }
        except Exception as e:
            self.logger.error(f"获取任务统计失败: {e}")
            return {
                "total_tasks": 0,
                "by_status": {},
                "by_type": {},
                "error": str(e),
                "generated_at": datetime.now().isoformat(),
            }

    def close(self):
        """关闭MongoDB连接"""
        if self._client:
            try:
                from pymongo import MongoClient
                if isinstance(self._client, MongoClient):
                    self._client.close()
            except ImportError:
                pass  # pymongo not available
            self._client = None
            self._collection = None
            self.logger.info("MongoDB连接已关�?)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
