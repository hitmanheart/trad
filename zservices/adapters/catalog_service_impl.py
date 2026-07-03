"""目录服务实现类
实现ICatalogService接口，内部委托给zinfra.persistence.CatalogService。
遵循适配器模式，提供统一的目录管理服务。"""

from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Protocol, runtime_checkable

from share.interfaces import CatalogEntry, CatalogSnapshot, ICatalogService
from zinfra.logging import get_logger


@runtime_checkable
class _ZInfraCatalogEntry(Protocol):
    file_path: str
    file_size: int
    mtime: datetime
    metadata: Mapping[str, object]


class _ZInfraCatalogSnapshot(Protocol):
    entries: Sequence[_ZInfraCatalogEntry]
    created_at: datetime


@runtime_checkable
class _ZInfraCatalogService(Protocol):
    def create_snapshot(self, data_dir: Path) -> _ZInfraCatalogSnapshot:
        """创建底层目录快照。"""


class _UnavailableCatalogService(ICatalogService):
    """Import 失败时的显式不可用实现，保持调用点原有错误路径。"""

    def create_snapshot(self, data_dir: Path, include_metadata: bool = True) -> CatalogSnapshot:
        raise RuntimeError("zinfra CatalogService 不可用")

    def get_snapshot(self, snapshot_id: str) -> CatalogSnapshot | None:
        raise RuntimeError("zinfra CatalogService 不可用")

    def list_snapshots(self, data_dir: Path | None = None) -> list[CatalogSnapshot]:
        raise RuntimeError("zinfra CatalogService 不可用")

    def delete_snapshot(self, snapshot_id: str) -> bool:
        raise RuntimeError("zinfra CatalogService 不可用")

    def scan_directory(self, data_dir: Path, recursive: bool = True) -> list[CatalogEntry]:
        raise RuntimeError("zinfra CatalogService 不可用")

    def get_entry(self, file_path: Path) -> CatalogEntry | None:
        raise RuntimeError("zinfra CatalogService 不可用")

    def detect_changes(self, snapshot_id: str, current_dir: Path) -> dict[str, list[CatalogEntry]]:
        raise RuntimeError("zinfra CatalogService 不可用")

    def cleanup_old_snapshots(self, keep_count: int = 10) -> int:
        raise RuntimeError("zinfra CatalogService 不可用")


class _ZInfraCatalogServiceAdapter(ICatalogService):
    """把 zinfra 轻量 CatalogService 适配到 share 层 ICatalogService。"""

    def __init__(self, catalog_service: object) -> None:
        if not isinstance(catalog_service, _ZInfraCatalogService):
            raise TypeError("catalog_service 必须提供 create_snapshot(data_dir)")
        self._catalog_service = catalog_service

    def create_snapshot(self, data_dir: Path, include_metadata: bool = True) -> CatalogSnapshot:
        snapshot = self._catalog_service.create_snapshot(data_dir)
        entries = [self._convert_zinfra_entry(entry) for entry in snapshot.entries]
        created_at = snapshot.created_at
        metadata: dict[str, object] = {}
        if include_metadata:
            metadata["source"] = "zinfra.persistence.catalog_service"
        return CatalogSnapshot(
            snapshot_id=f"zinfra_{created_at.strftime('%Y%m%d_%H%M%S_%f')}",
            created_at=created_at,
            data_dir=data_dir,
            entries=entries,
            total_size=sum(entry.size for entry in entries),
            total_files=len(entries),
            metadata=metadata,
        )

    def get_snapshot(self, snapshot_id: str) -> CatalogSnapshot | None:
        raise AttributeError("zinfra CatalogService 不支持 get_snapshot")

    def list_snapshots(self, data_dir: Path | None = None) -> list[CatalogSnapshot]:
        raise AttributeError("zinfra CatalogService 不支持 list_snapshots")

    def delete_snapshot(self, snapshot_id: str) -> bool:
        raise AttributeError("zinfra CatalogService 不支持 delete_snapshot")

    def scan_directory(self, data_dir: Path, recursive: bool = True) -> list[CatalogEntry]:
        raise AttributeError("zinfra CatalogService 不支持 scan_directory")

    def get_entry(self, file_path: Path) -> CatalogEntry | None:
        raise AttributeError("zinfra CatalogService 不支持 get_entry")

    def detect_changes(self, snapshot_id: str, current_dir: Path) -> dict[str, list[CatalogEntry]]:
        raise AttributeError("zinfra CatalogService 不支持 detect_changes")

    def cleanup_old_snapshots(self, keep_count: int = 10) -> int:
        raise AttributeError("zinfra CatalogService 不支持 cleanup_old_snapshots")

    def _convert_zinfra_entry(self, entry: _ZInfraCatalogEntry) -> CatalogEntry:
        checksum = entry.metadata.get("checksum", "")
        return CatalogEntry(
            path=Path(entry.file_path),
            size=entry.file_size,
            modified_time=entry.mtime,
            checksum=checksum if isinstance(checksum, str) else "",
            metadata=dict(entry.metadata),
        )


class CatalogServiceImpl(ICatalogService):
    """目录服务实现类
    实现ICatalogService接口，提供统一的数据目录管理功能。
    内部委托给zinfra.persistence.CatalogService进行具体实现。
    """

    def __init__(self, catalog_service: ICatalogService | object | None = None) -> None:
        """初始化目录服务实现
        Args:
            catalog_service: 目录服务实例，None时自动创建
        """
        if catalog_service is None:
            # 延迟导入，避免循环依赖
            try:
                from zinfra.persistence.catalog_service import CatalogService

                catalog_service = _ZInfraCatalogServiceAdapter(CatalogService())
            except ImportError:
                catalog_service = _UnavailableCatalogService()
        elif not isinstance(catalog_service, ICatalogService):
            catalog_service = _ZInfraCatalogServiceAdapter(catalog_service)

        self._catalog_service = catalog_service
        self.logger = get_logger(self.__class__.__name__)
        self.logger.info("CatalogServiceImpl初始化完成")

    def create_snapshot(self, data_dir: Path, include_metadata: bool = True) -> CatalogSnapshot:
        """创建数据目录快照

        Args:
            data_dir: 数据目录路径
            include_metadata: 是否包含元数据
        Returns:
            目录快照对象
        """
        try:
            self.logger.info("创建目录快照: %s", data_dir)
            snapshot = self._catalog_service.create_snapshot(
                data_dir,
                include_metadata=include_metadata,
            )

            # 转换为标准接口格式
            return CatalogSnapshot(
                snapshot_id=snapshot.snapshot_id,
                created_at=snapshot.created_at,
                data_dir=snapshot.data_dir,
                entries=[self._convert_entry(entry) for entry in snapshot.entries],
                total_size=snapshot.total_size,
                total_files=snapshot.total_files,
                metadata=snapshot.metadata,
            )
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("创建目录快照失败: %s", e)
            raise

    def get_snapshot(self, snapshot_id: str) -> CatalogSnapshot | None:
        """获取目录快照

        Args:
            snapshot_id: 快照ID

        Returns:
            目录快照对象，不存在时返回None
        """
        try:
            snapshot = self._catalog_service.get_snapshot(snapshot_id)
            if snapshot is None:
                return None

            return CatalogSnapshot(
                snapshot_id=snapshot.snapshot_id,
                created_at=snapshot.created_at,
                data_dir=snapshot.data_dir,
                entries=[self._convert_entry(entry) for entry in snapshot.entries],
                total_size=snapshot.total_size,
                total_files=snapshot.total_files,
                metadata=snapshot.metadata,
            )
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("获取目录快照失败: %s", e)
            return None

    def list_snapshots(self, data_dir: Path | None = None) -> list[CatalogSnapshot]:
        """列出目录快照

        Args:
            data_dir: 数据目录路径，None表示列出所有
        Returns:
            快照列表
        """
        try:
            snapshots = self._catalog_service.list_snapshots(data_dir)
            return [
                CatalogSnapshot(
                    snapshot_id=snapshot.snapshot_id,
                    created_at=snapshot.created_at,
                    data_dir=snapshot.data_dir,
                    entries=[self._convert_entry(entry) for entry in snapshot.entries],
                    total_size=snapshot.total_size,
                    total_files=snapshot.total_files,
                    metadata=snapshot.metadata,
                )
                for snapshot in snapshots
            ]
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("列出目录快照失败: %s", e)
            return []

    def delete_snapshot(self, snapshot_id: str) -> bool:
        """删除目录快照

        Args:
            snapshot_id: 快照ID

        Returns:
            是否删除成功
        """
        try:
            return self._catalog_service.delete_snapshot(snapshot_id)
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("删除目录快照失败: %s", e)
            return False

    def scan_directory(self, data_dir: Path, recursive: bool = True) -> list[CatalogEntry]:
        """扫描数据目录

        Args:
            data_dir: 数据目录路径
            recursive: 是否递归扫描子目录
        Returns:
            目录条目列表
        """
        try:
            entries = self._catalog_service.scan_directory(data_dir, recursive)
            return [self._convert_entry(entry) for entry in entries]
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("扫描数据目录失败: %s", e)
            return []

    def get_entry(self, file_path: Path) -> CatalogEntry | None:
        """获取文件条目信息

        Args:
            file_path: 文件路径

        Returns:
            文件条目信息，不存在时返回None
        """
        try:
            entry = self._catalog_service.get_entry(file_path)
            if entry is None:
                return None
            return self._convert_entry(entry)
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("获取文件条目失败: %s", e)
            return None

    def detect_changes(self, snapshot_id: str, current_dir: Path) -> dict[str, list[CatalogEntry]]:
        """检测目录变更
        Args:
            snapshot_id: 基准快照ID
            current_dir: 当前目录路径

        Returns:
            变更信息字典，包含added、modified、deleted三个键
        """
        try:
            changes = self._catalog_service.detect_changes(snapshot_id, current_dir)
            return {
                "added": [self._convert_entry(entry) for entry in changes.get("added", [])],
                "modified": [self._convert_entry(entry) for entry in changes.get("modified", [])],
                "deleted": [self._convert_entry(entry) for entry in changes.get("deleted", [])],
            }
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("检测目录变更失败: %s", e)
            return {"added": [], "modified": [], "deleted": []}

    def cleanup_old_snapshots(self, keep_count: int = 10) -> int:
        """清理旧快照
        Args:
            keep_count: 保留的快照数量
        Returns:
            清理的快照数量
        """
        try:
            return self._catalog_service.cleanup_old_snapshots(keep_count)
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("清理旧快照失败: %s", e)
            return 0

    def _convert_entry(self, entry: CatalogEntry) -> CatalogEntry:
        """转换目录条目格式

        Args:
            entry: 原始条目对象

        Returns:
            标准接口格式的条目
        """
        return CatalogEntry(
            path=entry.path,
            size=entry.size,
            modified_time=entry.modified_time,
            checksum=entry.checksum,
            metadata=entry.metadata,
        )
