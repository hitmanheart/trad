"""统一基础管理器类
合并BaseManager和EnhancedBaseManager的功能。提供统一的初始化模式,
配置管理和日志记录功能。减少Manager类之间的重复代码.
"""
import json
import logging
from abc import ABC, abstractmethod
from typing import Any, Protocol


class ConfigManagerProtocol(Protocol):
    """配置管理器协议"""

    def get_config(self, key: str, default: Any = None) -> Any:
        """获取配置值"""
        ...

    def get_full_config(self) -> dict[str, Any]:
        """获取完整配置"""
        ...


class UnifiedBaseManager(ABC):
    """统一基础管理器

    提供统一的初始化、配置管理和日志记录功能.
    所有管理器类都应该继承此基类以确保一致性.
    """

    def __init__(
        self,
        manager_name: str,
        config: dict[str, Any] | None = None,
        config_manager: ConfigManagerProtocol | None = None,
        logger: logging.Logger | None = None,
        **kwargs,
    ):
        """初始化统一基础管理器

        Args:
            manager_name: 管理器名称，用于日志和配置键
            config: 直接提供的配置字典
            config_manager: 配置管理器实例
            logger: 自定义日志记录器
            **kwargs: 其他初始化参数

        """
        self._manager_name = manager_name
        self._logger = logger or logging.getLogger(
            f"{self.__class__.__module__}.{self.__class__.__name__}",
        )

        # 解析和设置配置
        self._config = self._parse_config(config, config_manager)

        # 设置配置管理器引用
        self._config_manager = config_manager

        # 初始化状态
        self._is_initialized = False
        self._initialization_error = None

        # 执行子类特定的初始化
        try:
            self._initialize(**kwargs)
            self._is_initialized = True
            self._logger.info(f"{self._manager_name} 管理器初始化成功")
        except Exception as e:
            self._initialization_error = e
            self._logger.error(f"{self._manager_name} 管理器初始化失败: {e}")
            raise

    def _parse_config(
        self,
        config: dict[str, Any] | None = None,
        config_manager: ConfigManagerProtocol | None = None,
    ) -> dict[str, Any]:
        """解析配置

        优先级: 直接配置 > 配置管理器 > 默认配置

        Args:
            config: 直接提供的配置
            config_manager: 配置管理器

        Returns:
            解析后的配置字典

        """
        final_config = self._get_default_config()

        # 从配置管理器获取配置（如果存在）
        if config_manager:
            try:
                manager_config = self._get_manager_config_from_manager(config_manager)
                final_config.update(manager_config)
            except Exception as e:
                self._logger.warning(f"从配置管理器获取配置失败: {e}")

        # 处理直接提供的配置（优先级最高）
        if config is not None:
            direct_config = self._process_direct_config(config)
            final_config.update(direct_config)

        return final_config

    def _get_manager_config_from_manager(
        self,
        config_manager: ConfigManagerProtocol,
        full_config: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """从配置管理器获取管理器特定的配置

        Args:
            config_manager: 配置管理器
            full_config: 完整配置（如果已获取）

        Returns:
            管理器特定的配置字典

        """
        try:
            # 尝试获取管理器特定的配置
            manager_config = config_manager.get_config(self._manager_name, {})

            # 如果没有特定配置，尝试从完整配置中提取
            if not manager_config and full_config is None:
                full_config = config_manager.get_full_config()

            if full_config and self._manager_name in full_config:
                manager_config = full_config[self._manager_name]

            return manager_config if isinstance(manager_config, dict) else {}
        except Exception as e:
            self._logger.warning(f"获取管理器配置失败: {e}")
            return {}

    def _process_direct_config(self, config: dict[str, Any] | str) -> dict[str, Any]:
        """处理直接提供的配置

        Args:
            config: 直接提供的配置字典或文件路径

        Returns:
            处理后的配置字典

        """
        if isinstance(config, str):
            # 处理配置文件路径
            return self._load_config_from_file(config)
        if isinstance(config, dict):
            # 可以在这里添加配置验证逻辑
            return config.copy()
        self._logger.warning(f"配置类型错误，期望dict或str，实际{type(config)}")
        return {}

    def _load_config_from_file(self, file_path: str) -> dict[str, Any]:
        """从文件加载配置

        Args:
            file_path: 配置文件路径

        Returns:
            加载的配置字典

        """
        try:
            with open(file_path, encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            self._logger.warning(f"配置文件不存在: {file_path}")
            return {}
        except json.JSONDecodeError as e:
            self._logger.warning(f"配置文件格式错误: {file_path}, 错误: {e}")
            return {}
        except Exception as e:
            self._logger.warning(f"加载配置文件失败: {file_path}, 错误: {e}")
            return {}

    @abstractmethod
    def _get_default_config(self) -> dict[str, Any]:
        """获取默认配置

        子类必须实现此方法以提供默认配置

        Returns:
            默认配置字典

        """

    @abstractmethod
    def _initialize(self, **kwargs) -> None:
        """执行子类特定的初始化

        子类必须实现此方法以执行特定的初始化逻辑

        Args:
            **kwargs: 初始化参数

        """

    @property
    def manager_name(self) -> str:
        """获取管理器名称"""
        return self._manager_name

    @property
    def config(self) -> dict[str, Any]:
        """获取当前配置"""
        return self._config.copy()

    @property
    def full_config(self) -> dict[str, Any]:
        """获取完整配置（与 config 相同，保持向后兼容）"""
        return self._config.copy()

    @property
    def config_manager(self) -> ConfigManagerProtocol | None:
        """获取配置管理器"""
        return self._config_manager

    @property
    def is_initialized(self) -> bool:
        """检查是否已初始化"""
        return self._is_initialized

    @property
    def _initialized(self) -> bool:
        """向后兼容的初始化状态属性"""
        return self._is_initialized

    @property
    def initialization_error(self) -> Exception | None:
        """获取初始化错误（如果有）"""
        return self._initialization_error

    def get_config_value(self, key: str, default: Any = None) -> Any:
        """获取配置值

        Args:
            key: 配置键，支持点分隔的嵌套键
            default: 默认值

        Returns:
            配置值

        """
        try:
            keys = key.split(".")
            value = self._config

            for k in keys:
                if isinstance(value, dict) and k in value:
                    value = value[k]
                else:
                    return default

            return value
        except Exception as e:
            self._logger.warning(f"获取配置值失败:{key}: {e}")
            return default

    def update_config(self, config_updates: dict[str, Any]) -> None:
        """更新配置

        Args:
            config_updates: 配置更新字典

        """
        try:
            self._config.update(config_updates)
            self._logger.info(f"配置已更新: {list(config_updates.keys())}")

            # 通知子类配置已更新
            self._on_config_updated(config_updates)
        except Exception as e:
            self._logger.error(f"更新配置失败: {e}")
            raise

    def validate_config(self) -> None:
        """验证配置

        子类可以重写此方法以提供特定的配置验证逻辑
        """
        # 默认实现：基本配置验证
        if not isinstance(self._config, dict):
            raise ValueError("配置必须是字典类型")

        # 子类可以重写此方法添加更多验证逻辑
        self._validate_config_impl()

    @abstractmethod
    def _validate_config_impl(self) -> None:
        """配置验证的具体实现
        子类可以重写此方法以提供特定的配置验证逻辑
        """

    @abstractmethod
    def _on_config_updated(self, config_updates: dict[str, Any]) -> None:
        """配置更新回调

        子类可以重写此方法以响应配置更新

        Args:
            config_updates: 更新的配置项

        """

    def health_check(self) -> dict[str, Any]:
        """健康检查

        Returns:
            健康状态信息

        """
        try:
            health_status = {
                "manager_name": self._manager_name,
                "is_initialized": self._is_initialized,
                "status": "healthy" if self._is_initialized else "error",
                "initialization_error": str(self._initialization_error)
                if self._initialization_error else None,
            }

            # 执行子类特定的健康检查
            try:
                subclass_health = self._perform_health_check()
                if subclass_health:
                    health_status.update(subclass_health)
            except Exception as e:
                health_status["subclass_health_error"] = str(e)
                health_status["status"] = "error"

            return health_status
        except Exception:
            return {"status": "error"}

    @abstractmethod
    def _perform_health_check(self) -> dict[str, Any]:
        """执行子类特定的健康检查
        子类可以重写此方法以提供特定的健康检查逻辑

        Returns:
            健康检查结果字典

        """
        return {"subclass_health": "ok"}

    @property
    def logger(self) -> logging.Logger:
        """获取日志记录器"""
        return self._logger

    def get_logger(self) -> logging.Logger:
        """获取日志记录器"""
        return self._logger

    def log_info(self, message: str, **kwargs) -> None:
        """记录信息日志"""
        self._logger.info(f"[{self._manager_name}] {message}", **kwargs)

    def log_warning(self, message: str, **kwargs) -> None:
        """记录警告日志"""
        self._logger.warning(f"[{self._manager_name}] {message}", **kwargs)

    def log_error(self, message: str, **kwargs) -> None:
        """记录错误日志"""
        self._logger.error(f"[{self._manager_name}] {message}", **kwargs)

    def __repr__(self) -> str:
        """字符串表示"""
        return (
            f"{self.__class__.__name__}"
            f"(name='{self._manager_name}', initialized={self._is_initialized})"
        )

    def __str__(self) -> str:
        """字符串表示"""
        return self.__repr__()


class SingletonMixin:
    """单例混入类

    为管理器类提供单例功能
    """

    _instances: dict[str, "SingletonMixin"] = {}
    _lock = None

    def __new__(cls, *args, **kwargs):
        """创建单例实例"""
        # 延迟导入threading以避免循环依赖
        if cls._lock is None:
            import threading
            cls._lock = threading.Lock()

        instance_key = f"{cls.__name__}_{id(args)}_{id(tuple(sorted(kwargs.items())))}"

        if instance_key not in cls._instances:
            with cls._lock:
                if instance_key not in cls._instances:
                    cls._instances[instance_key] = super().__new__(cls)

        return cls._instances[instance_key]

    @classmethod
    def clear_instances(cls) -> None:
        """清除所有单例实例（主要用于测试）"""
        if cls._lock is not None:
            with cls._lock:
                cls._instances.clear()


class UnifiedSingletonManager(UnifiedBaseManager, SingletonMixin):
    """统一单例管理器

    结合了统一基础管理器和单例功能
    """

    def __init__(self, *args, **kwargs):
        # 避免重复初始化
        if hasattr(self, "_is_initialized") and self._is_initialized:
            return

        super().__init__(*args, **kwargs)
