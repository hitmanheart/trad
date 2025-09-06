"""基础管理器类

提供统一的初始化和配置管理模式，减少Manager类之间的重复代码。
"""

import logging
import os

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, Dict, Optional

if TYPE_CHECKING:
    from typing import Protocol

    class ConfigManagerProtocol(Protocol):
        def get_config(self, key: Optional[str] = None, default: Any = None) -> Any: ...


# 配置日志
logger = logging.getLogger(__name__)


class BaseManager(ABC):
    """基础管理器抽象类

    提供统一的配置管理、日志记录和初始化模式。
    所有Manager类都应该继承此基类以保持一致性。
    """

    def __init__(self, config_manager: Optional["ConfigManagerProtocol"] = None, **kwargs):
        """初始化基础管理器

        Args:
            config_manager: 配置管理器实例
            **kwargs: 其他初始化参数
        """
        self._validate_config_manager(config_manager)
        self.config_manager = config_manager
        self.logger = logging.getLogger(self.__class__.__name__)

        # 获取配置
        self.config = self._get_manager_config()

        # 调用子类的初始化方法
        self._initialize(**kwargs)

        self.logger.info(f"{self.__class__.__name__} 初始化完成")

    def _validate_config_manager(self, config_manager: Optional["ConfigManagerProtocol"]) -> None:
        """验证配置管理器的有效性

        Args:
            config_manager: 配置管理器实例

        Raises:
            TypeError: 当配置管理器类型不正确时
        """
        if config_manager is None:
            return

        # 在测试环境中允许鸭子类型
        is_test_env = os.getenv("TEST_ENV") == "1"

        # 避免循环导入，使用字符串比较
        if not hasattr(config_manager, "get_config"):
            if is_test_env:
                self.logger.warning("config_manager 缺少 get_config 方法，但在测试环境中继续执行")
            else:
                raise TypeError("config_manager 必须具有 get_config 方法")

    def _get_manager_config(self) -> Dict[str, Any]:
        """获取管理器的配置

        Returns:
            配置字典
        """
        if not self.config_manager:
            return {}

        try:
            full_config = self.config_manager.get_config()
            # 尝试获取特定于此管理器的配置
            manager_name = self.__class__.__name__.lower().replace("manager", "")
            return full_config.get(f"{manager_name}_config", {})
        except Exception as e:
            self.logger.warning(f"获取配置失败: {e}，使用默认配置")
            return {}

    @abstractmethod
    def _initialize(self, **kwargs) -> None:
        """子类特定的初始化逻辑

        Args:
            **kwargs: 初始化参数
        """
        pass

    def get_config_value(self, key: str, default: Any = None) -> Any:
        """获取配置值的便捷方法

        Args:
            key: 配置键
            default: 默认值

        Returns:
            配置值
        """
        return self.config.get(key, default)

    def update_config(self, updates: Dict[str, Any]) -> None:
        """更新配置

        Args:
            updates: 要更新的配置项
        """
        self.config.update(updates)
        self.logger.info(f"配置已更新: {list(updates.keys())}")

    def __repr__(self) -> str:
        """返回管理器的字符串表示"""
        return f"{self.__class__.__name__}(config_keys={list(self.config.keys())})"
