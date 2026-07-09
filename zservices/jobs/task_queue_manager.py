"""基于MongoDB的任务队列管理器

提供简单的任务持久化和查询功能，供Web界面和定时任务使用。
"""

from collections.abc import Iterator, Mapping
from datetime import datetime
from functools import cache
from typing import Protocol, cast
from urllib.parse import quote_plus

from pymongo import MongoClient
from pymongo.errors import PyMongoError

from zinfra.config.mongo_settings import (
    DEFAULT_MONGO_URI,
    mongo_db_name_from_env,
    mongo_uri_from_env,
)
from zinfra.logging import get_logger

logger = get_logger(__name__)


JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class _MongoInsertResult(Protocol):
    inserted_id: object


class _MongoUpdateResult(Protocol):
    modified_count: int


class _MongoDeleteResult(Protocol):
    deleted_count: int


class _MongoCursor(Protocol):
    def sort(self, *args: object) -> "_MongoCursor": ...

    def limit(self, limit: int) -> "_MongoCursor": ...

    def __iter__(self) -> Iterator[object]: ...


class _MongoCollection(Protocol):
    def create_index(self, keys: object) -> object: ...

    def count_documents(self, query: Mapping[str, object]) -> int: ...

    def insert_one(self, document: Mapping[str, object]) -> _MongoInsertResult: ...

    def find_one(
        self,
        query: Mapping[str, object],
        sort: list[tuple[str, int]] | None = None,
    ) -> object | None: ...

    def update_one(
        self,
        query: Mapping[str, object],
        update: Mapping[str, object],
    ) -> _MongoUpdateResult: ...

    def find(self, query: Mapping[str, object] | None = None) -> _MongoCursor: ...

    def delete_many(self, query: Mapping[str, object]) -> _MongoDeleteResult: ...


class _MongoDatabase(Protocol):
    def __getitem__(self, name: str) -> _MongoCollection: ...


class _MongoClientLike(Protocol):
    def __getitem__(self, name: str) -> _MongoDatabase: ...

    def close(self) -> None: ...


class TaskQueueManagerLike(Protocol):
    def add_task(self, task_type: str, **metadata: object) -> str: ...

    def update_task_status(
        self,
        task_id: str,
        status: str,
        progress: int | None = None,
        current_step: str | None = None,
        error: str | None = None,
    ) -> bool: ...

    def get_task_counts(self) -> dict[str, int]: ...

    def get_task(self, task_id: str) -> JsonDict | None: ...

    def get_running_tasks(self) -> JsonRows: ...

    def stop(self) -> None: ...


def _json_dict(raw: object) -> JsonDict:
    if not isinstance(raw, Mapping):
        return {}
    return {str(key): value for key, value in raw.items()}


def _task_payload(raw: object) -> JsonDict | None:
    row = _json_dict(raw)
    if not row:
        return None
    row["_id"] = str(row.get("_id", ""))
    return row


def _build_mongo_uri_from_config(mongodb_config: Mapping[str, object]) -> tuple[str | None, str | None]:
    host = mongodb_config.get("host")
    port = mongodb_config.get("port")
    database = mongodb_config.get("database")
    username = mongodb_config.get("username")
    password = mongodb_config.get("password")

    database_text = str(database) if database else None
    if not host or not port:
        return None, database_text

    auth = ""
    if username:
        user = quote_plus(str(username))
        pwd = quote_plus("" if password is None else str(password))
        auth = f"{user}:{pwd}@"

    uri = f"mongodb://{auth}{host}:{port}"
    return uri, database_text


def _resolve_task_queue_mongo_settings(
    *,
    mongo_uri: str | None,
    db_name: str | None,
) -> tuple[str, str]:
    """解析任务队列 Mongo 配置。

    优先级（高 -> 低）：
    1) 显式传入参数
    2) 环境变量（TRAD_MONGO_URI / TRAD_MONGO_DB_NAME）
    3) 统一配置（config.unified_config_v2.get_database_config）
    4) 旧默认值（保持向后兼容）
    """

    if mongo_uri and db_name:
        return mongo_uri, db_name

    env_mongo_uri = mongo_uri_from_env()
    env_db_name = mongo_db_name_from_env()

    resolved_mongo_uri = mongo_uri or env_mongo_uri
    resolved_db_name = db_name or env_db_name

    if resolved_mongo_uri and resolved_db_name:
        return resolved_mongo_uri, resolved_db_name

    try:
        from config.unified_config_v2 import get_database_config

        db_config = get_database_config()
        mongodb_config = {
            "host": db_config.host,
            "port": db_config.port,
            "database": db_config.database,
            "enabled": db_config.enabled,
            "username": db_config.username,
            "password": db_config.password,
        }
        config_uri, config_db_name = _build_mongo_uri_from_config(mongodb_config)
        if not resolved_mongo_uri and config_uri:
            resolved_mongo_uri = config_uri
        if not resolved_db_name and config_db_name:
            resolved_db_name = config_db_name
    except (ImportError, RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
        logger.debug("无法从统一配置读取 Mongo 设置，将回退到默认值: %s", e)

    resolved_mongo_uri = resolved_mongo_uri or DEFAULT_MONGO_URI
    resolved_db_name = resolved_db_name or "trad_test"

    return resolved_mongo_uri, resolved_db_name


class TaskQueueManager:
    """MongoDB任务队列管理器"""

    def __init__(self, mongo_uri: str | None = None, db_name: str | None = None) -> None:
        """初始化任务队列管理器

        Args:
            mongo_uri: MongoDB连接URI
            db_name: 数据库名称
        """
        resolved_mongo_uri, resolved_db_name = _resolve_task_queue_mongo_settings(
            mongo_uri=mongo_uri,
            db_name=db_name,
        )

        self.client: _MongoClientLike = cast(_MongoClientLike, MongoClient(resolved_mongo_uri))
        self.db: _MongoDatabase = self.client[resolved_db_name]
        self.tasks: _MongoCollection = self.db["download_tasks"]

        # 创建索引
        self.tasks.create_index("status")
        self.tasks.create_index("created_at")
        self.tasks.create_index([("status", 1), ("created_at", 1)])

    def add_task(self, task_type: str, **metadata: object) -> str:
        """兼容入口：向任务队列新增任务。

        约束：薄别名，仅委托到 create_task()，不发明新业务规则。
        """
        return self.create_task(task_type=task_type, metadata=metadata or None)

    def stop(self) -> None:
        """停止/释放资源（兼容旧 TaskManager.stop() 调用面）。"""
        try:
            self.client.close()
        except (PyMongoError, RuntimeError, OSError, TypeError, ValueError, AttributeError):
            # 关闭失败不应影响主流程
            pass

    def get_task_counts(self) -> dict[str, int]:
        """获取各状态任务数量（用于状态面板/健康检查）。"""
        return {
            "pending": int(self.tasks.count_documents({"status": "pending"})),
            "running": int(self.tasks.count_documents({"status": "running"})),
            "completed": int(self.tasks.count_documents({"status": "completed"})),
            "failed": int(self.tasks.count_documents({"status": "failed"})),
        }

    def create_task(
        self, task_type: str = "data_download", metadata: JsonDict | None = None
    ) -> str:
        """创建新任务

        Args:
            task_type: 任务类型
            metadata: 任务元数据

        Returns:
            任务ID
        """
        task: JsonDict = {
            "task_type": task_type,
            "status": "pending",
            "progress": 0,
            "current_step": "等待执行",
            "created_at": datetime.now(),
            "started_at": None,
            "completed_at": None,
            "metadata": metadata or {},
            "result": None,
            "error": None,
        }

        result = self.tasks.insert_one(task)
        task_id = str(result.inserted_id)

        logger.info("创建任务: %s, 类型: %s", task_id, task_type)
        return task_id

    def get_pending_task(self) -> JsonDict | None:
        """获取一个待处理的任务

        Returns:
            任务字典，如果没有则返回None
        """
        task = self.tasks.find_one({"status": "pending"}, sort=[("created_at", 1)])

        return _task_payload(task)

    def update_task_status(
        self,
        task_id: str,
        status: str,
        progress: int | None = None,
        current_step: str | None = None,
        error: str | None = None,
    ) -> bool:
        """更新任务状态

        Args:
            task_id: 任务ID
            status: 新状态 (pending, running, completed, failed)
            progress: 进度 (0-100)
            current_step: 当前步骤描述
            error: 错误信息

        Returns:
            是否更新成功
        """
        from bson import ObjectId

        update_data: JsonDict = {"status": status}

        if status == "running" and progress is not None:
            update_data["progress"] = progress
            if current_step:
                update_data["current_step"] = current_step
            if not self.tasks.find_one({"_id": ObjectId(task_id), "started_at": {"$exists": True}}):
                update_data["started_at"] = datetime.now()

        elif status == "completed":
            update_data["progress"] = 100
            update_data["current_step"] = "已完成"
            update_data["completed_at"] = datetime.now()

        elif status == "failed":
            update_data["current_step"] = "失败"
            update_data["completed_at"] = datetime.now()
            if error:
                update_data["error"] = error

        result = self.tasks.update_one({"_id": ObjectId(task_id)}, {"$set": update_data})

        return result.modified_count > 0

    def update_task_result(self, task_id: str, result: JsonDict) -> bool:
        """更新任务结果

        Args:
            task_id: 任务ID
            result: 结果数据

        Returns:
            是否更新成功
        """
        from bson import ObjectId

        update_result = self.tasks.update_one(
            {"_id": ObjectId(task_id)}, {"$set": {"result": result}}
        )

        return update_result.modified_count > 0

    def get_task(self, task_id: str) -> JsonDict | None:
        """获取任务详情

        Args:
            task_id: 任务ID

        Returns:
            任务字典，如果不存在则返回None
        """
        from bson import ObjectId

        task = self.tasks.find_one({"_id": ObjectId(task_id)})

        return _task_payload(task)

    def get_recent_tasks(self, limit: int = 10) -> JsonRows:
        """获取最近的任务列表

        Args:
            limit: 返回数量限制

        Returns:
            任务列表
        """
        tasks = self.tasks.find().sort("created_at", -1).limit(limit)

        result: JsonRows = []
        for task in tasks:
            payload = _task_payload(task)
            if payload is not None:
                result.append(payload)

        return result

    def get_running_tasks(self) -> JsonRows:
        """获取运行中的任务列表

        Returns:
            任务列表
        """
        tasks = self.tasks.find({"status": "running"}).sort("started_at", 1)

        result: JsonRows = []
        for task in tasks:
            payload = _task_payload(task)
            if payload is not None:
                result.append(payload)

        return result

    def cleanup_old_tasks(self, days: int = 30) -> int:
        """清理旧任务

        Args:
            days: 保留天数

        Returns:
            删除的任务数量
        """
        from datetime import timedelta

        cutoff_date = datetime.now() - timedelta(days=days)

        result = self.tasks.delete_many(
            {"created_at": {"$lt": cutoff_date}, "status": {"$in": ["completed", "failed"]}}
        )

        logger.info("清理了 %s 个旧任务（%s天前）", result.deleted_count, days)
        return result.deleted_count

    def close(self) -> None:
        """关闭数据库连接"""
        self.client.close()


@cache
def get_task_queue_manager() -> TaskQueueManager:
    """获取任务队列管理器单例

    Returns:
        TaskQueueManager实例
    """
    return TaskQueueManager()


def resolve_task_queue_manager(
    task_queue_manager: TaskQueueManagerLike | None = None,
    *,
    owner: object | None = None,
) -> TaskQueueManagerLike:
    """Resolve task-queue manager: injected, owner, then legacy singleton getter."""
    if task_queue_manager is not None:
        return task_queue_manager

    if owner is not None:
        injected = getattr(owner, "task_queue_manager", None)
        if injected is not None:
            return cast(TaskQueueManagerLike, injected)
        legacy_task_manager = getattr(owner, "task_manager", None)
        if legacy_task_manager is not None:
            return cast(TaskQueueManagerLike, legacy_task_manager)
        injected_private = getattr(owner, "_task_queue_manager", None)
        if injected_private is not None:
            return cast(TaskQueueManagerLike, injected_private)

    return get_task_queue_manager()
