"""统一基础管理器类

合并BaseManager和EnhancedBaseManager的功能，提供统一的初始化模式、
配置管理和日志记录功能，减少Manager类之间的重复代码。
"""

import logging
import os

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, Dict, Optional, Union

from core.exception_handlers import (
    exception_context,
)

if TYPE_CHECKING:
    from typing import Protocol

    class ConfigManagerProtocol(Protocol):
        def get_config(self, key: Optional[str] = None, default: Any = None) -> Any: ...


class UnifiedBaseManager(ABC):
    """统一基础管理器类
    
    合并BaseManager和EnhancedBaseManager的功能，提供：
    - 统一的初始化模式
    - 灵活的配置管理（支持配置管理器和直接配置）
    - 标准化的日志记录
    - 配置验证和更新功能
    
    所有Manager类都应该继承此类以保持一致性。
    """

    def __init__(
        self,
        config: Optional[Union[Dict[str, Any], str]] = None,
        *args,
        config_manager: Optional["ConfigManagerProtocol"] = None,
        logger_name: Optional[str] = None,
        **kwargs
    ) -> None:
        """初始化统一基础管理器
        
        Args:
            config: 配置字典或配置文件路径
            *args: 位置参数，将传递给_initialize方法
            config_manager: 配置管理器实例（向后兼容）
            logger_name: 日志记录器名称
            **kwargs: 其他初始化参数
        """
        # 设置日志记录器
        self.logger = self._setup_logger(logger_name)
        
        # 处理配置管理器（向后兼容）
        # 如果config参数是配置管理器对象，将其设置为config_manager
        if config_manager is None and hasattr(config, 'get_config'):
            self.config_manager = config
        else:
            self.config_manager = config_manager
            
        if self.config_manager is not None:
            self._validate_config_manager(self.config_manager)
        
        # 解析并设置配置
        self.config = self._resolve_config(config, self.config_manager)
        self.full_config = self.config.copy()  # 向后兼容性：保持full_config属性
        
        # 初始化状态
        self._initialized = False
        
        # 处理配置
        with exception_context("generic_operation", "core_module", "default") as ctx:
            ctx.add_context("operation", "initialization")
        try:
            self._initialize(*args, **kwargs)
            self._initialized = True
            self.logger.info(f"{self.__class__.__name__} 初始化成功")
        except Exception as e:
            self.logger.error(f"{self.__class__.__name__} 初始化失败: {e}")
            raise

    def _setup_logger(self, logger_name: Optional[str] = None) -> logging.Logger:
        """设置日志记录器
        
        Args:
            logger_name: 日志记录器名称
            
        Returns:
            配置好的日志记录器
        """
        name = logger_name or self.__class__.__name__
        logger = logging.getLogger(name)
        
        # 如果没有处理器，添加默认处理器
        if not logger.handlers:
            handler = logging.StreamHandler()
            formatter = logging.Formatter(
                '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
            )
            handler.setFormatter(formatter)
            logger.addHandler(handler)
            logger.setLevel(logging.INFO)
        
        return logger

    def _validate_config_manager(self, config_manager: "ConfigManagerProtocol") -> None:
        """验证配置管理器的有效性

        Args:
            config_manager: 配置管理器实例

        Raises:
            TypeError: 当配置管理器类型不正确时
        """
        # 在测试环境中允许鸭子类型
        is_test_env = os.getenv("TEST_ENV") == "1"

        if not hasattr(config_manager, "get_config"):
            if is_test_env:
                self.logger.warning("config_manager 缺少 get_config 方法，但在测试环境中继续执行")
            else:
                raise TypeError("config_manager 必须具有 get_config 方法")

    def _resolve_config(
        self,
        config: Optional[Union[Dict[str, Any], str]],
        config_manager: Optional["ConfigManagerProtocol"]
    ) -> Dict[str, Any]:
        """解析配置
        
        优先级：直接配置 > 配置管理器 > 默认配置
        
        Args:
            config: 直接提供的配置
            config_manager: 配置管理器
            
        Returns:
            解析后的配置字典
        """
        # 获取默认配置
        resolved_config = self._get_default_config()
        
        # 从配置管理器获取配置（如果存在）
        if config_manager is not None:
            try:
                manager_config = self._get_manager_config_from_cm(config_manager)
                resolved_config.update(manager_config)
            except Exception as e:
                self.logger.warning(f"从配置管理器获取配置失败: {e}")
        
        # 处理直接提供的配置
        if config is not None:
            direct_config = self._process_direct_config(config)
            if direct_config is not None:
                resolved_config.update(direct_config)
        
        return resolved_config

    def _get_manager_config_from_cm(self, config_manager: "ConfigManagerProtocol") -> Dict[str, Any]:
        """从配置管理器获取管理器特定的配置

        Returns:
            配置字典
        """
        full_config = config_manager.get_config()
        if not isinstance(full_config, dict):
            return {}
        
        # 尝试获取特定于此管理器的配置
        manager_name = self.__class__.__name__.lower().replace("manager", "")
        return full_config.get(f"{manager_name}_config", {})

    def _process_direct_config(self, config: Union[Dict[str, Any], str]) -> Dict[str, Any]:
        """处理直接提供的配置
        
        Args:
            config: 配置字典、配置文件路径或配置管理器对象
            
        Returns:
            处理后的配置字典
        """
        if isinstance(config, str):
            return self._load_config_from_file(config)
        
        if isinstance(config, dict):
            return config
        
        # 处理配置管理器对象（包括Mock对象）
        if hasattr(config, 'get_config'):
            try:
                result = config.get_config()
                return result if result is not None else {}
            except Exception as e:
                self.logger.warning(f"从配置管理器获取配置失败: {e}，使用空配置")
                return {}
        
        self.logger.warning(f"无效的配置类型: {type(config)}，忽略")
        return {}

    def _load_config_from_file(self, config_path: str) -> Dict[str, Any]:
        """从文件加载配置
        
        Args:
            config_path: 配置文件路径
            
        Returns:
            配置字典
        """
        try:
            import json
            with open(config_path, encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            self.logger.warning(f"加载配置文件失败 {config_path}: {e}")
            return {}

    def _get_default_config(self) -> Dict[str, Any]:
        """获取默认配置
        
        子类可以重写此方法提供特定的默认配置
        
        Returns:
            默认配置字典
        """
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
            key: 配置键，支持点分隔的嵌套键（如 'database.host'）
            default: 默认值
            
        Returns:
            配置值
        """
        if '.' in key:
            # 处理嵌套配置键
            keys = key.split('.')
            value = self.config
            for k in keys:
                if isinstance(value, dict) and k in value:
                    value = value[k]
                else:
                    return default
            return value
        
        return self.config.get(key, default)

    def update_config(self, updates: Dict[str, Any]) -> None:
        """更新配置
        
        Args:
            updates: 要更新的配置项
        """
        self.config.update(updates)
        self.logger.info(f"配置已更新: {list(updates.keys())}")

    def is_initialized(self) -> bool:
        """检查是否已初始化
        
        Returns:
            是否已初始化
        """
        return self._initialized

    def validate_config(self) -> bool:
        """验证配置的有效性
        
        子类可以重写此方法提供特定的配置验证逻辑
        
        Returns:
            配置是否有效
        """
        return True

    def __repr__(self) -> str:
        """返回管理器的字符串表示"""
        status = "已初始化" if self._initialized else "未初始化"
        return f"{self.__class__.__name__}(status={status}, config_keys={list(self.config.keys())})"


# 向后兼容别名
BaseManager = UnifiedBaseManager
EnhancedBaseManager = UnifiedBaseManager
