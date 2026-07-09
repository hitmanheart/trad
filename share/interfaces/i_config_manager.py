"""配置管理接口定义

定义统一的配置管理抽象接口。支持配置的获取、设置和持久化。
通过接口抽象实现配置管理与具体实现的解耦。

Author: AI Assistant
Date: 2025-01-25
"""

from abc import ABC, abstractmethod
from collections.abc import Mapping

JsonDict = dict[str, object]


class IConfigManager(ABC):
    """配置管理接口

    定义统一的配置管理抽象。支持:
    - 配置项获取和设置
    - 配置持久化
    - 配置验证
    - 配置监听和更新
    """

    @abstractmethod
    def get_config(self, key: str | None = None, default: object = None) -> object:
        """获取配置值

        Args:
            key: 配置项键名，支持点分隔的嵌套键（如 'database.host'）。
                如果为None则返回完整配置。
            default: 默认值，当配置项不存在时返回

        Returns:
            配置项值或完整配置字典

        Raises:
            ConfigurationError: 当配置访问出错时
        """

    @abstractmethod
    def set_config(self, key: str, value: object) -> None:
        """设置配置值

        Args:
            key: 配置项键名，支持点分隔的嵌套键
            value: 配置项值

        Raises:
            ConfigurationError: 当配置设置出错时
        """

    @abstractmethod
    def save_config(self) -> None:
        """保存配置到持久化存储

        Raises:
            ConfigurationError: 当配置保存出错时
        """

    @abstractmethod
    def reload_config(self) -> None:
        """重新加载配置

        Raises:
            ConfigurationError: 当配置重载出错时
        """

    @abstractmethod
    def has_config(self, key: str) -> bool:
        """检查配置项是否存在

        Args:
            key: 配置项键名

        Returns:
            bool: 配置项是否存在
        """

    @abstractmethod
    def delete_config(self, key: str) -> bool:
        """删除配置项

        Args:
            key: 配置项键名

        Returns:
            bool: 是否删除成功

        Raises:
            ConfigurationError: 当配置删除出错时
        """

    @abstractmethod
    def get_all_configs(self) -> JsonDict:
        """获取所有配置

        Returns:
            dict[str, object]: 所有配置项的字典

        Raises:
            ConfigurationError: 当配置获取出错时
        """

    @abstractmethod
    def validate_config(self, config: Mapping[str, object] | None = None) -> bool:
        """验证配置有效性

        Args:
            config: 要验证的配置，如果为None则验证当前配置

        Returns:
            bool: 配置是否有效

        Raises:
            ConfigurationError: 当配置验证出错时
        """
