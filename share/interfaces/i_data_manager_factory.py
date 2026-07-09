"""数据管理器工厂抽象接口

定义统一的数据管理器工厂契约，解决循环依赖问题。
遵循新五层架构设计，Share层提供零依赖的抽象接口。

Author: AI Assistant
Date: 2024-12-19
"""

from abc import ABC, abstractmethod
from collections.abc import Mapping

from share.interfaces.i_unified_data_manager import IUnifiedDataManager


class IDataManagerFactory(ABC):
    """数据管理器工厂抽象接口

    定义数据管理器创建的标准契约，支持：
    - 单例模式管理
    - 多实例管理
    - 配置驱动创建
    - 生命周期管理
    """

    @abstractmethod
    def get_instance(
        self, instance_key: str = "default", force_new: bool = False, **kwargs: object
    ) -> IUnifiedDataManager:
        """获取数据管理器实例

        Args:
            instance_key: 实例标识键
            force_new: 是否强制创建新实例
            **kwargs: 创建参数

        Returns:
            数据管理器实例
        """

    @abstractmethod
    def create_instance(
        self,
        base_path: str | None = None,
        cache_dir: str | None = None,
        data_loader: object = None,
        config: Mapping[str, object] | None = None,
        **kwargs: object,
    ) -> IUnifiedDataManager:
        """创建数据管理器实例

        Args:
            base_path: 数据存储基础路径
            cache_dir: 缓存目录路径
            data_loader: 数据加载器实例
            config: 配置字典
            **kwargs: 其他参数

        Returns:
            新的数据管理器实例
        """

    @abstractmethod
    def reset_factory(self) -> None:
        """重置工厂状态（主要用于测试）"""

    @abstractmethod
    def get_all_instances(self) -> dict[str, IUnifiedDataManager]:
        """获取所有管理的实例

        Returns:
            实例字典，键为instance_key，值为实例
        """

    @abstractmethod
    def remove_instance(self, instance_key: str = "default") -> bool:
        """移除指定实例

        Args:
            instance_key: 实例标识键

        Returns:
            是否成功移除
        """
