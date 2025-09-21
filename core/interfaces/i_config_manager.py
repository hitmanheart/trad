"""配置管理接口定义

定义统一的配置管理抽象接口, 支持配置的获取、设置和持久化.
通过接口抽象实现配置管理与具体实现的解耦.
"""

from abc import ABC, abstractmethod
from typing import Any


class IConfigManager(ABC):
    """配置管理接口

    定义统一的配置管理抽象, 支持:
    - 配置项获取和设置
    - 配置持久化
    - 配置验证
    - 配置监听和更新
    """

    @abstractmethod
    def get_config(self, key: str | None = None, default: Any = None) -> Any:
        """获取配置项

        Args:
            key: 配置项键名, 支持点分隔的嵌套键（如 'database.host'）
                如果为None则返回完整配置
            default: 默认值, 当配置项不存在时返回

        Returns:
            配置项值或完整配置字典

        Raises:
            ConfigError: 当配置访问出错时
        """
        pass

    @abstractmethod
    def set_config(self, key: str, value: Any) -> None:
        """设置配置项

        Args:
            key: 配置项键名, 支持点分隔的嵌套键
            value: 配置项值

        Raises:
            ConfigError: 当配置设置出错时
        """
        pass

    @abstractmethod
    def save_config(self) -> None:
        """保存配置到持久化存储

        将当前内存中的配置保存到文件或数据库等持久化存储中.

        Raises:
            ConfigError: 当配置保存出错时
        """
        pass

    @abstractmethod
    def reload_config(self) -> None:
        """重新加载配置

        从持久化存储重新加载配置, 覆盖当前内存中的配置.

        Raises:
            ConfigError: 当配置加载出错时
        """
        pass

    @abstractmethod
    def validate_config(self) -> bool:
        """验证配置的有效性

        检查当前配置是否符合预期的格式和约束条件.

        Returns:
            True if配置有效, False otherwise
        """
        pass

    @abstractmethod
    def get_all_keys(self) -> list[str]:
        """获取所有配置键名

        Returns:
            所有配置键名的列表
        """
        pass

    @abstractmethod
    def has_config(self, key: str) -> bool:
        """检查配置项是否存在

        Args:
            key: 配置项键名

        Returns:
            True if配置项存在, False otherwise
        """
        pass

    @abstractmethod
    def update_config(self, config_dict: dict[str, Any]) -> None:
        """批量更新配置

        Args:
            config_dict: 要更新的配置字典

        Raises:
            ConfigError: 当配置更新出错时
        """
        pass

    @abstractmethod
    def get_config_section(self, section: str) -> dict[str, Any]:
        """获取配置节

        Args:
            section: 配置节名称

        Returns:
            配置节字典

        Raises:
            ConfigError: 当配置节不存在时
        """
        pass
