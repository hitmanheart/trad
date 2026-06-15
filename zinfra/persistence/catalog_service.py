"""Catalog Service - 目录服务模块
提供数据目录管理、快照和缓存功能
"""

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any


class CatalogEntry:
    """目录条目类"""

    def __init__(
        self,
        file_path: str,
        file_size: int,
        mtime: datetime,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self.file_path = file_path
        self.file_size = file_size
        self.mtime = mtime
        self.metadata = metadata or {}

    def to_dict(self) -> dict[str, Any]:
        """转换为字典"""
        return {
            "file_path": self.file_path,
            "file_size": self.file_size,
            "mtime": self.mtime.isoformat(),
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CatalogEntry":
        """从字典创建实例"""
        return cls(
            file_path=data["file_path"],
            file_size=data["file_size"],
            mtime=datetime.fromisoformat(data["mtime"]),
            metadata=data.get("metadata", {}),
        )


class CatalogSnapshot:
    """目录快照类"""

    def __init__(self, entries: list[CatalogEntry] | None = None) -> None:
        self.entries = entries or []
        self.created_at = datetime.now()

    def get_summary(self) -> dict[str, Any]:
        """获取快照摘要"""
        total_size = sum(entry.file_size for entry in self.entries)
        return {
            "total_entries": len(self.entries),
            "total_size": total_size,
            "created_at": self.created_at.isoformat(),
        }

    def to_dict(self) -> dict[str, Any]:
        """转换为字典"""
        return {
            "entries": [entry.to_dict() for entry in self.entries],
            "created_at": self.created_at.isoformat(),
        }


class CatalogService:
    """目录服务类"""

    def __init__(self, cache_dir: Path | None = None) -> None:
        """初始化目录服务

        Args:
            cache_dir: 缓存目录路径

        """
        # 设置缓存目录
        if cache_dir is None:
            self.cache_dir = Path.home() / ".trad_cache" / "catalog"
        else:
            self.cache_dir = cache_dir

        # 确保缓存目录存在
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        # 当前快照
        self._current_snapshot: CatalogSnapshot | None = None

        # 日志记录器
        self.logger = logging.getLogger(__name__)

    def create_snapshot(self, data_dir: Path) -> CatalogSnapshot:
        """创建目录快照"""
        entries = []

        if data_dir.exists() and data_dir.is_dir():
            for file_path in data_dir.rglob("*"):
                if file_path.is_file():
                    stat = file_path.stat()
                    entry = CatalogEntry(
                        file_path=str(file_path),
                        file_size=stat.st_size,
                        mtime=datetime.fromtimestamp(stat.st_mtime),
                    )
                    entries.append(entry)

        snapshot = CatalogSnapshot(entries)
        self._current_snapshot = snapshot

        # 保存快照到缓存
        self._save_snapshot(snapshot)

        return snapshot

    def _save_snapshot(self, snapshot: CatalogSnapshot) -> None:
        """保存快照到缓存"""
        snapshot_file = self.cache_dir / f"snapshot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"

        try:
            with open(snapshot_file, "w", encoding="utf-8") as f:
                json.dump(snapshot.to_dict(), f, indent=2, ensure_ascii=False)

            self.logger.info("快照已保存: %s", snapshot_file)

        except (OSError, TypeError, ValueError) as e:
            self.logger.error("保存快照失败: %s", e)

    def get_current_snapshot(self) -> CatalogSnapshot | None:
        """获取当前快照"""
        return self._current_snapshot

    def get_catalog_info(self) -> dict[str, Any]:
        """获取目录信息"""
        if self._current_snapshot is None:
            return {"status": "no_snapshot", "message": "未创建快照"}

        return {
            "status": "active",
            "snapshot_summary": self._current_snapshot.get_summary(),
            "cache_dir": str(self.cache_dir),
        }
