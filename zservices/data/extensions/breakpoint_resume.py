"""断点续传扩展

添加断点续传能力,支持多种存储后端.
"""

from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from zinfra.logging import get_logger
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
import json
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from abc import ABC, abstractmethod
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from dataclasses import dataclass
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from datetime import datetime
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from pathlib import Path

from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from zservices.data.core.download_types import DownloadStatus

try:
    from pymongo.errors import PyMongoError
except ImportError:  # pragma: no cover - pymongo is optional for file-backed checkpoints
    _MongoStorageError: type[BaseException] = RuntimeError
else:
    _MongoStorageError = PyMongoError

JsonDict = dict[str, object]




def _str_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


def _int_value(value: object, default: int = 0) -> int:
    if isinstance(value, int):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return default
    return default


@dataclass
class Checkpoint:
    """检查点数据"""
    task_id: str
    data_type: str
    symbols: list[str]
    completed_symbols: list[str]
    failed_symbols: list[str]
    current_index: int
    status: DownloadStatus
    created_at: datetime
    updated_at: datetime
    metadata: JsonDict

    def to_dict(self) -> JsonDict:
        """转换为字典"""
        return {
            "task_id": self.task_id,
            "data_type": self.data_type,
            "symbols": self.symbols,
            "completed_symbols": self.completed_symbols,
            "failed_symbols": self.failed_symbols,
            "current_index": self.current_index,
            "status": self.status.value,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: JsonDict) -> "Checkpoint":
        """从字典创建"""
        return cls(
            task_id=str(data["task_id"]),
            data_type=str(data["data_type"]),
            symbols=_str_list(data.get("symbols")),
            completed_symbols=_str_list(data.get("completed_symbols")),
            failed_symbols=_str_list(data.get("failed_symbols")),
            current_index=_int_value(data.get("current_index")),
            status=DownloadStatus(str(data["status"])),
            created_at=datetime.fromisoformat(str(data["created_at"])),
            updated_at=datetime.fromisoformat(str(data["updated_at"])),
            metadata=_json_dict(data.get("metadata")),
        )


class CheckpointStorage(ABC):
    """检查点存储接口"""

    @abstractmethod
    def save(self, checkpoint: Checkpoint) -> bool:
        """保存检查点"""
        pass

    @abstractmethod
    def load(self, task_id: str) -> Checkpoint | None:
        """加载检查点"""
        pass

    @abstractmethod
    def delete(self, task_id: str) -> bool:
        """删除检查点"""
        pass

    @abstractmethod
    def list_checkpoints(self) -> list[str]:
        """列出所有检查点"""
        pass


class FileCheckpointStorage(CheckpointStorage):
    """基于文件的检查点存储

    将检查点保存为JSON文件,默认存储在 .checkpoints/ 目录.
    """

    def __init__(self, checkpoint_dir: str = ".checkpoints"):
        self.logger = get_logger(__name__)
        self.checkpoint_dir = Path(checkpoint_dir)
        self.checkpoint_dir.mkdir(exist_ok=True)

    def _get_checkpoint_path(self, task_id: str) -> Path:
        """获取检查点文件路径"""
        return self.checkpoint_dir / f"{task_id}.json"

    def save(self, checkpoint: Checkpoint) -> bool:
        """保存检查点到文件"""
        try:
            checkpoint_path = self._get_checkpoint_path(checkpoint.task_id)
            with open(checkpoint_path, "w", encoding="utf-8") as f:
                json.dump(checkpoint.to_dict(), f, indent=2, ensure_ascii=False)

            self.logger.info(f"Checkpoint saved: {checkpoint.task_id}")
            return True

        except (OSError, TypeError, ValueError) as e:
            self.logger.error(f"Failed to save checkpoint: {e}")
            return False

    def load(self, task_id: str) -> Checkpoint | None:
        """从文件加载检查点"""
        try:
            checkpoint_path = self._get_checkpoint_path(task_id)

            if not checkpoint_path.exists():
                return None

            with open(checkpoint_path, "r", encoding="utf-8") as f:
                data = json.load(f)

            checkpoint = Checkpoint.from_dict(_json_dict(data))
            self.logger.info(f"Checkpoint loaded: {task_id}")
            return checkpoint

        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as e:
            self.logger.error(f"Failed to load checkpoint: {e}")
            return None

    def delete(self, task_id: str) -> bool:
        """删除检查点文件"""
        try:
            checkpoint_path = self._get_checkpoint_path(task_id)

            if checkpoint_path.exists():
                checkpoint_path.unlink()
                self.logger.info(f"Checkpoint deleted: {task_id}")
                return True

            return False

        except OSError as e:
            self.logger.error(f"Failed to delete checkpoint: {e}")
            return False

    def list_checkpoints(self) -> list[str]:
        """列出所有检查点"""
        try:
            return [
                path.stem
                for path in self.checkpoint_dir.glob("*.json")
            ]
        except OSError as e:
            self.logger.error(f"Failed to list checkpoints: {e}")
            return []


class MongoCheckpointStorage(CheckpointStorage):
    """基于MongoDB的检查点存储

    将检查点保存到MongoDB集合中,支持分布式部署.
    """

    def __init__(self, collection_name: str = "download_checkpoints"):
        self.logger = get_logger(__name__)
        self.collection_name = collection_name
        self._collection = None

    @property
    def collection(self):
        """延迟加载MongoDB连接"""
        if self._collection is None:
            try:
                from zinfra.persistence.unified_data_manager import get_unified_data_manager

                data_manager = get_unified_data_manager()
                self._collection = data_manager.get_collection(self.collection_name)
            except (ImportError, RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
                self.logger.error(f"Failed to connect to MongoDB: {e}")
                raise

        return self._collection

    def save(self, checkpoint: Checkpoint) -> bool:
        """保存检查点到MongoDB"""
        try:
            data = checkpoint.to_dict()
            data["_id"] = checkpoint.task_id

            # Upsert操作
            self.collection.replace_one(
                {"_id": checkpoint.task_id},
                data,
                upsert=True
            )

            self.logger.info(f"Checkpoint saved to MongoDB: {checkpoint.task_id}")
            return True

        except (_MongoStorageError, RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error(f"Failed to save checkpoint to MongoDB: {e}")
            return False

    def load(self, task_id: str) -> Checkpoint | None:
        """从MongoDB加载检查点"""
        try:
            data = self.collection.find_one({"_id": task_id})

            if data is None:
                return None

            # 移除_id字段
            data.pop("_id", None)

            checkpoint = Checkpoint.from_dict(_json_dict(data))
            self.logger.info(f"Checkpoint loaded from MongoDB: {task_id}")
            return checkpoint

        except (_MongoStorageError, RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error(f"Failed to load checkpoint from MongoDB: {e}")
            return None

    def delete(self, task_id: str) -> bool:
        """从MongoDB删除检查点"""
        try:
            result = self.collection.delete_one({"_id": task_id})

            if result.deleted_count > 0:
                self.logger.info(f"Checkpoint deleted from MongoDB: {task_id}")
                return True

            return False

        except (_MongoStorageError, RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error(f"Failed to delete checkpoint from MongoDB: {e}")
            return False

    def list_checkpoints(self) -> list[str]:
        """列出所有检查点"""
        try:
            return [
                doc["_id"]
                for doc in self.collection.find({}, {"_id": 1})
            ]
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error(f"Failed to list checkpoints from MongoDB: {e}")
            return []


class BreakpointResumeExtension:
    """断点续传扩展

    添加断点续传能力:
    - 检查点保存 (可选: 文件/MongoDB)
    - 断点恢复
    - 进度持久化

    使用示例:
        # 使用文件存储 (默认)
        extension = BreakpointResumeExtension(backend="file")

        # 使用MongoDB存储
        extension = BreakpointResumeExtension(backend="mongodb")

        # 保存检查点
        extension.save_checkpoint(
            task_id="stock_20251018_143000",
            checkpoint_data={
                "completed_symbols": ["000001.SH", "000002.SZ"],
                "current_index": 2,
                ...
            }
        )

        # 恢复任务
        checkpoint = extension.load_checkpoint("stock_20251018_143000")
        if checkpoint:
            extension.resume_from_checkpoint(checkpoint)
    """

    def __init__(self, backend: str = "file"):
        """
        Args:
            backend: 持久化后端 ("file" | "mongodb")
        """
        self.logger = get_logger(__name__)
        self.backend = backend

        # 初始化存储
        self.storage: CheckpointStorage
        if backend == "file":
            self.storage = FileCheckpointStorage()
        elif backend == "mongodb":
            self.storage = MongoCheckpointStorage()
        else:
            raise ValueError(f"Unknown backend: {backend}")

        self.logger.info(f"BreakpointResumeExtension initialized with {backend} backend")

    def save_checkpoint(
        self,
        task_id: str,
        data_type: str,
        symbols: list[str],
        completed_symbols: list[str],
        failed_symbols: list[str],
        current_index: int,
        status: DownloadStatus,
        metadata: JsonDict | None = None,
    ) -> bool:
        """保存检查点

        Args:
            task_id: 任务ID
            data_type: 数据类型
            symbols: 所有股票代码
            completed_symbols: 已完成的股票代码
            failed_symbols: 失败的股票代码
            current_index: 当前处理到的索引
            status: 任务状态
            metadata: 其他元数据

        Returns:
            bool: 是否保存成功
        """
        checkpoint = Checkpoint(
            task_id=task_id,
            data_type=data_type,
            symbols=symbols,
            completed_symbols=completed_symbols,
            failed_symbols=failed_symbols,
            current_index=current_index,
            status=status,
            created_at=datetime.now(),
            updated_at=datetime.now(),
            metadata=metadata or {},
        )

        return self.storage.save(checkpoint)

    def load_checkpoint(self, task_id: str) -> Checkpoint | None:
        """加载检查点

        Args:
            task_id: 任务ID

        Returns:
            Checkpoint | None: 检查点数据,不存在则返回None
        """
        return self.storage.load(task_id)

    def delete_checkpoint(self, task_id: str) -> bool:
        """删除检查点

        Args:
            task_id: 任务ID

        Returns:
            bool: 是否删除成功
        """
        return self.storage.delete(task_id)

    def list_checkpoints(self) -> list[str]:
        """列出所有可恢复的任务

        Returns:
            list[str]: 任务ID列表
        """
        return self.storage.list_checkpoints()

    def can_resume(self, task_id: str) -> bool:
        """检查任务是否可以恢复

        Args:
            task_id: 任务ID

        Returns:
            bool: 是否可以恢复
        """
        checkpoint = self.load_checkpoint(task_id)
        return checkpoint is not None and checkpoint.status in [
            DownloadStatus.PENDING,
            DownloadStatus.RUNNING,
        ]

    def get_resume_info(self, task_id: str) -> JsonDict | None:
        """获取恢复信息

        Args:
            task_id: 任务ID

        Returns:
            dict | None: 恢复信息
        """
        checkpoint = self.load_checkpoint(task_id)

        if checkpoint is None:
            return None

        remaining_symbols = [
            symbol
            for symbol in checkpoint.symbols
            if symbol not in checkpoint.completed_symbols
            and symbol not in checkpoint.failed_symbols
        ]

        return {
            "task_id": checkpoint.task_id,
            "data_type": checkpoint.data_type,
            "total_symbols": len(checkpoint.symbols),
            "completed_symbols": len(checkpoint.completed_symbols),
            "failed_symbols": len(checkpoint.failed_symbols),
            "remaining_symbols": len(remaining_symbols),
            "progress_percentage": (
                len(checkpoint.completed_symbols) / len(checkpoint.symbols) * 100
                if checkpoint.symbols else 0
            ),
            "status": checkpoint.status.value,
            "created_at": checkpoint.created_at.isoformat(),
            "updated_at": checkpoint.updated_at.isoformat(),
        }
