"""数据目录服务接口

定义数据目录服务的抽象接口。
"""

from abc import ABC, abstractmethod
from typing import Any


class IDataCatalogService(ABC):
    """数据目录服务接口"""

    @abstractmethod
    def get_catalog(self, name: str) -> dict[str, Any] | None:
        """获取数据目录
        
        Args:
            name: 目录名称
            
        Returns:
            数据目录信息，如果不存在返回None

        """

    @abstractmethod
    def list_catalogs(self) -> list[str]:
        """列出所有数据目录
        
        Returns:
            数据目录名称列表

        """

    @abstractmethod
    def create_catalog(self, name: str, metadata: dict[str, Any]) -> bool:
        """创建数据目录
        
        Args:
            name: 目录名称
            metadata: 目录元数据
            
        Returns:
            是否创建成功

        """

    @abstractmethod
    def delete_catalog(self, name: str) -> bool:
        """删除数据目录
        
        Args:
            name: 目录名称
            
        Returns:
            是否删除成功

        """
