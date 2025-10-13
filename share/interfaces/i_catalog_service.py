"""数据目录服务接口定义

定义统一的数据目录管理抽象接口，支持数据目录的创建、查询和快照功能。
通过接口抽象实现目录服务与业务层的解耦。
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


@dataclass
class CatalogEntry:
    """目录条目"""

    path: Path
    size: int
    modified_time: datetime
    checksum: str
    metadata: dict[str, Any]


@dataclass
class CatalogSnapshot:
    """目录快照"""

    snapshot_id: str
    created_at: datetime
    data_dir: Path
    entries: list[CatalogEntry]
    total_size: int
    total_files: int
    metadata: dict[str, Any]


class ICatalogService(ABC):
    """数据目录服务接口
    
    定义统一的数据目录管理接口，支持:
    - 数据目录扫描和索引
    - 目录快照创建和管理
    - 数据文件元信息查询
    - 目录变更检测
    """

    @abstractmethod
    def create_snapshot(self, data_dir: Path, include_metadata: bool = True) -> CatalogSnapshot:
        """创建数据目录快照
        
        Args:
            data_dir: 数据目录路径
            include_metadata: 是否包含元数据
            
        Returns:
            目录快照对象

        """

    @abstractmethod
    def get_snapshot(self, snapshot_id: str) -> CatalogSnapshot | None:
        """获取目录快照
        
        Args:
            snapshot_id: 快照ID
            
        Returns:
            目录快照对象，不存在时返回None

        """

    @abstractmethod
    def list_snapshots(self, data_dir: Path | None = None) -> list[CatalogSnapshot]:
        """列出目录快照
        
        Args:
            data_dir: 数据目录路径，None表示列出所有
            
        Returns:
            快照列表

        """

    @abstractmethod
    def delete_snapshot(self, snapshot_id: str) -> bool:
        """删除目录快照
        
        Args:
            snapshot_id: 快照ID
            
        Returns:
            是否删除成功

        """

    @abstractmethod
    def scan_directory(self, data_dir: Path, recursive: bool = True) -> list[CatalogEntry]:
        """扫描数据目录
        
        Args:
            data_dir: 数据目录路径
            recursive: 是否递归扫描子目录
            
        Returns:
            目录条目列表

        """

    @abstractmethod
    def get_entry(self, file_path: Path) -> CatalogEntry | None:
        """获取文件条目信息
        
        Args:
            file_path: 文件路径
            
        Returns:
            文件条目信息，不存在时返回None

        """

    @abstractmethod
    def detect_changes(self, snapshot_id: str, current_dir: Path) -> dict[str, list[CatalogEntry]]:
        """检测目录变更
        
        Args:
            snapshot_id: 基准快照ID
            current_dir: 当前目录路径
            
        Returns:
            变更信息字典，包含added、modified、deleted三个键

        """

    @abstractmethod
    def cleanup_old_snapshots(self, keep_count: int = 10) -> int:
        """清理旧快照
        
        Args:
            keep_count: 保留的快照数量
            
        Returns:
            清理的快照数量

        """
