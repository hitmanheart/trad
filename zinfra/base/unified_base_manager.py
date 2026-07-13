"""统一基础管理器模块

提供统一的基础管理器实现，支持配置管理、生命周期管理和插件扩展。
"""

import json
import logging
from abc import ABC, abstractmethod
from collections.abc import Mapping
from pathlib import Path

from share.exceptions.core_exceptions import ManagerError

from ..utils.fallback_evidence import write_fallback_evidence
from .lifecycle_hooks_mixin import LifecycleHooksMixin

JsonDict = dict[str, object]

_CONFIG_MANAGER_COMPAT_COUNTERS: dict[str, int] = {}
UNIFIED_BASE_MANAGER_EXCEPTIONS = (
    AttributeError,
    KeyError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)


def _record_config_manager_compat(counter_name: str) -> None:
    """记录 config_manager 兼容分支触发次数（best-effort，且不改变原有控制流/返回值）。

    说明：
    - 该兼容分支属于"迁移期支持旧接口签名"的技术债；
    - 为避免异常风暴下频繁 I/O，采用 2 的幂采样写入（1/2/4/8/... 次写一次）。
    """

    count = _CONFIG_MANAGER_COMPAT_COUNTERS.get(counter_name, 0) + 1
    _CONFIG_MANAGER_COMPAT_COUNTERS[counter_name] = count

    if count & (count - 1) != 0:
        return

    write_fallback_evidence(
        module_key="zinfra.base.unified_base_manager.config_manager_compat",
        counters=_CONFIG_MANAGER_COMPAT_COUNTERS,
    )


class BaseManager(LifecycleHooksMixin, ABC):
    """基础管理器类

    提供统一的管理器基类，支持配置管理、插件管理和生命周期管理。
    """

    def __init__(
        self,
        name: str,
        config: Mapping[str, object] | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        """初始化基础管理器

        Args:
            name: 管理器名称
            config: 配置字典，默认为None
            logger: 日志记录器，默认为None
        """
        self._name = name
        self._config: JsonDict = dict(config) if config is not None else {}
        self._logger = logger or logging.getLogger(name)
        self._plugins: dict[str, object] = {}
        self._initialized = False
        self._started = False
        self._stopped = False

    @property
    def name(self) -> str:
        """获取管理器名称

        Returns:
            str: 管理器名称
        """
        return self._name

    @property
    def config(self) -> JsonDict:
        """获取配置

        Returns:
            dict[str, object]: 配置字典
        """
        return self._config.copy()

    @property
    def logger(self) -> logging.Logger:
        """获取日志记录器

        Returns:
            logging.Logger: 日志记录器实例
        """
        return self._logger

    @logger.setter
    def logger(self, value: logging.Logger) -> None:
        """设置日志记录器（兼容测试桩替换场景）"""
        self._logger = value

    @property
    def is_initialized(self) -> bool:
        """检查是否已初始化

        Returns:
            bool: 是否已初始化
        """
        return self._initialized

    @property
    def is_started(self) -> bool:
        """检查是否已启动

        Returns:
            bool: 是否已启动
        """
        return self._started

    @property
    def is_stopped(self) -> bool:
        """检查是否已停止

        Returns:
            bool: 是否已停止
        """
        return self._stopped

    def initialize(self) -> None:
        """初始化管理器

        Raises:
            ManagerError: 如果初始化失败
        """
        try:
            if self._initialized:
                self._logger.warning("管理器 %s 已经初始化", self._name)
                return

            self._logger.info("初始化管理器 %s", self._name)

            # 执行初始化前检查
            self._pre_initialize()

            # 执行具体初始化逻辑
            self._initialize_impl()

            # 执行初始化后处理
            self._post_initialize()

            self._initialized = True
            self._logger.info("管理器 %s 初始化完成", self._name)

        except UNIFIED_BASE_MANAGER_EXCEPTIONS as e:
            raise ManagerError(f"初始化管理器失败: {e}") from e

    def start(self) -> None:
        """启动管理器

        Raises:
            ManagerError: 如果启动失败
        """
        try:
            if not self._initialized:
                raise ManagerError(f"管理器 {self._name} 未初始化")

            if self._started:
                self._logger.warning("管理器 %s 已经启动", self._name)
                return

            self._logger.info("启动管理器 %s", self._name)

            # 执行启动前检查
            self._pre_start()

            # 执行具体启动逻辑
            self._start_impl()

            # 执行启动后处理
            self._post_start()

            self._started = True
            self._stopped = False
            self._logger.info("管理器 %s 启动完成", self._name)

        except UNIFIED_BASE_MANAGER_EXCEPTIONS as e:
            raise ManagerError(f"启动管理器失败: {e}") from e

    def stop(self) -> None:
        """停止管理器

        Raises:
            ManagerError: 如果停止失败
        """
        try:
            if not self._started:
                self._logger.warning("管理器 %s 未启动", self._name)
                return

            if self._stopped:
                self._logger.warning("管理器 %s 已经停止", self._name)
                return

            self._logger.info("停止管理器 %s", self._name)

            # 执行停止前检查
            self._pre_stop()

            # 执行具体停止逻辑
            self._stop_impl()

            # 执行停止后处理
            self._post_stop()

            self._started = False
            self._stopped = True
            self._logger.info("管理器 %s 停止完成", self._name)

        except UNIFIED_BASE_MANAGER_EXCEPTIONS as e:
            raise ManagerError(f"停止管理器失败: {e}") from e

    def restart(self) -> None:
        """重启管理器

        Raises:
            ManagerError: 如果重启失败
        """
        try:
            self._logger.info("重启管理器 %s", self._name)

            # 如果已启动，先停止
            if self._started:
                self.stop()

            # 重新启动
            self.start()

            self._logger.info("管理器 %s 重启完成", self._name)

        except UNIFIED_BASE_MANAGER_EXCEPTIONS as e:
            raise ManagerError(f"重启管理器失败: {e}") from e

    def update_config(self, config: Mapping[str, object]) -> None:
        """更新配置

        Args:
            config: 新的配置字典
        """
        self._config.update(dict(config))
        self._logger.info("更新管理器 %s 的配置", self._name)

    def register_plugin(self, name: str, plugin: object) -> None:
        """注册插件

        Args:
            name: 插件名称
            plugin: 插件实例

        Raises:
            ManagerError: 如果注册失败
        """
        if name in self._plugins:
            self._logger.warning("插件 %s 已存在，将被覆盖", name)

        try:
            self._plugins[name] = plugin
            self._logger.info("注册插件 %s", name)

        except (TypeError, AttributeError) as e:
            raise ManagerError(f"注册插件失败: {e}") from e

    def unregister_plugin(self, name: str) -> None:
        """注销插件

        Args:
            name: 插件名称

        Raises:
            ManagerError: 如果注销失败
        """
        if name not in self._plugins:
            self._logger.warning("插件 %s 不存在", name)
            return

        try:
            del self._plugins[name]
            self._logger.info("注销插件 %s", name)

        except (KeyError, TypeError, AttributeError) as e:
            raise ManagerError(f"注销插件失败: {e}") from e

    def get_plugin(self, name: str) -> object | None:
        """获取插件

        Args:
            name: 插件名称

        Returns:
            object | None: 插件实例，如果不存在则返回None
        """
        return self._plugins.get(name)

    def list_plugins(self) -> dict[str, str]:
        """列出所有插件

        Returns:
            Dict[str, str]: 插件名称到类型的映射
        """
        return {name: type(plugin).__name__ for name, plugin in self._plugins.items()}

    def has_plugin(self, name: str) -> bool:
        """检查是否存在插件

        Args:
            name: 插件名称

        Returns:
            bool: 是否存在
        """
        return name in self._plugins

    @abstractmethod
    def _initialize_impl(self) -> None:
        """具体初始化实现

        子类应该重写此方法来实现具体的初始化逻辑。

        Raises:
            ManagerError: 如果初始化失败
        """
        pass

    @abstractmethod
    def _start_impl(self) -> None:
        """具体启动实现

        子类应该重写此方法来实现具体的启动逻辑。

        Raises:
            ManagerError: 如果启动失败
        """
        pass

    @abstractmethod
    def _stop_impl(self) -> None:
        """具体停止实现

        子类应该重写此方法来实现具体的停止逻辑。

        Raises:
            ManagerError: 如果停止失败
        """
        pass

    def __str__(self) -> str:
        """字符串表示

        Returns:
            str: 管理器的字符串表示
        """
        status = "未初始化"
        if self._initialized:
            status = "已初始化"
        if self._started:
            status = "已启动"
        if self._stopped:
            status = "已停止"

        plugin_count = len(self._plugins)
        return f"{self._name} ({status}, 插件: {plugin_count})"

    def __repr__(self) -> str:
        """表示形式

        Returns:
            str: 管理器的表示形式
        """
        return (
            f"<{self.__class__.__name__} name={self._name} "
            f"initialized={self._initialized} started={self._started} "
            f"stopped={self._stopped} plugins={len(self._plugins)}>"
        )


class UnifiedManager(BaseManager):
    """统一管理器类

    提供统一的管理器实现，支持多层级管理和依赖注入。
    """

    def __init__(
        self,
        name: str | None = None,
        manager_name: str | None = None,
        config: object | None = None,
        config_manager: object | None = None,
        logger: logging.Logger | None = None,
        logger_name: str | None = None,
        auto_initialize: bool = True,
        **init_kwargs: object,
    ) -> None:
        """初始化统一管理器

        Args:
            name: 管理器名称
            config: 配置字典，默认为None
            config_manager: 配置管理器（兼容旧入口）
            logger: 日志记录器，默认为None
            logger_name: 自定义 logger 名称（兼容参数；默认忽略，使用类名 logger）
            auto_initialize: 构造后是否自动 initialize（默认 True，测试/调用方依赖）
            **init_kwargs: 额外初始化参数（传递给子类 _initialize）
        """
        # 基类不允许直接实例化，保持抽象契约（tests/core/base/test_unified_base_manager.py）
        if self.__class__ is UnifiedManager:
            raise TypeError("UnifiedManager 是抽象基类，请使用具体子类实例化")

        # 防御：防止对同一实例重复调用 __init__ 导致状态被覆盖（部分测试会直接调用 __init__）。
        if getattr(self, "_initialized", False):
            return

        if name is None:
            name = manager_name or self.__class__.__name__

        effective_config = self._resolve_effective_config(
            config=config, config_manager=config_manager
        )
        class_logger = logger or logging.getLogger(
            f"{self.__class__.__module__}.{self.__class__.__name__}",
        )

        super().__init__(name, effective_config, class_logger)
        self._sub_managers: dict[str, BaseManager] = {}
        self._dependencies: dict[str, set[str]] = {}

        # 兼容：部分旧调用方使用 config_manager 属性名。
        self.config_manager = config_manager if config_manager is not None else self._config

        if auto_initialize:
            self.initialize(**init_kwargs)

    @property
    def config(self) -> JsonDict:
        """Expose mutable config dict (tests and legacy callers depend on in-place update)."""
        return self._config

    def _get_default_config(self) -> JsonDict:
        """获取默认配置（子类可覆盖）"""
        return {}

    def _resolve_effective_config(
        self, *, config: object | None, config_manager: object | None
    ) -> JsonDict:
        """Resolve final config from default + config_manager + explicit config/file."""
        merged: JsonDict = {}

        try:
            merged.update(self._get_default_config() or {})
        except (RuntimeError, TypeError, ValueError, AttributeError):
            # Default config must never break construction.
            merged.update({})

        manager_config = self._get_config_from_config_manager(config_manager)
        if manager_config:
            merged.update(manager_config)

        if isinstance(config, Mapping):
            merged.update(dict(config))
        elif isinstance(config, str):
            file_config = self._load_config_from_file(config)
            if file_config:
                merged.update(file_config)

        return merged

    @staticmethod
    def _load_config_from_file(path: str) -> JsonDict | None:
        try:
            config_path = Path(path)
            if not config_path.exists() or not config_path.is_file():
                return None
            loaded: object = json.loads(config_path.read_text(encoding="utf-8"))
            return dict(loaded) if isinstance(loaded, Mapping) else None
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return None

    @staticmethod
    def _get_config_from_config_manager(config_manager: object | None) -> JsonDict | None:
        if config_manager is None:
            return None

        # Preferred: get_config() -> dict
        get_config = getattr(config_manager, "get_config", None)
        if callable(get_config):
            try:
                value = get_config()
                return dict(value) if isinstance(value, Mapping) else None
            except TypeError:
                # Old signature: get_config(key)
                _record_config_manager_compat("get_config_type_error_old_signature")
                pass
            except (RuntimeError, ValueError, AttributeError):
                _record_config_manager_compat("get_config_exception")
                return None

        # Backward compatibility: attribute-based config dict
        for attr_name in ("config", "test_config"):
            value = getattr(config_manager, attr_name, None)
            if isinstance(value, Mapping):
                return dict(value)

        return None

    @property
    def full_config(self) -> JsonDict:
        """Merged configuration (alias for current config)."""
        return self._config

    def get_config_value(self, key: str, default: object = None) -> object:
        """Get config value by key, support dotted path (e.g. 'a.b.c')."""
        if not key:
            return default

        current: object = self._config
        for part in key.split("."):
            if not isinstance(current, dict) or part not in current:
                return default
            current = current[part]
        return current

    def initialize(self, **kwargs: object) -> None:
        """Initialize manager (compat layer for `_initialize` hook).

        This overrides BaseManager.initialize() to support legacy managers that
        implement `_initialize(**kwargs)` rather than `_initialize_impl()`.
        """
        if self._initialized:
            return

        try:
            self._logger.info("初始化管理器 %s", self._name)

            # Prefer legacy hook if subclass defines it.
            initialize_hook = getattr(self, "_initialize", None)
            if (
                callable(initialize_hook)
                and initialize_hook.__func__ is not UnifiedManager._initialize
            ):
                initialize_hook(**kwargs)
            else:
                # Fall back to BaseManager-style implementation.
                self._initialize_impl()

            self._initialized = True
            self._logger.info("管理器 %s 初始化完成", self._name)
        except UNIFIED_BASE_MANAGER_EXCEPTIONS as e:
            self._logger.error("初始化管理器 %s 失败: %s", self._name, e)
            raise

    def _initialize(self, **kwargs: object) -> None:
        """Legacy initialization hook (subclasses may override)."""
        return None

    def register_sub_manager(self, name: str, manager: BaseManager) -> None:
        """注册子管理器

        Args:
            name: 子管理器名称
            manager: 子管理器实例

        Raises:
            ManagerError: 如果注册失败
        """
        if name in self._sub_managers:
            self._logger.warning("子管理器 %s 已存在，将被覆盖", name)

        try:
            self._sub_managers[name] = manager
            self._logger.info("注册子管理器 %s", name)

        except (TypeError, AttributeError) as e:
            raise ManagerError(f"注册子管理器失败: {e}") from e

    def unregister_sub_manager(self, name: str) -> None:
        """注销子管理器

        Args:
            name: 子管理器名称

        Raises:
            ManagerError: 如果注销失败
        """
        if name not in self._sub_managers:
            self._logger.warning("子管理器 %s 不存在", name)
            return

        try:
            del self._sub_managers[name]
            self._logger.info("注销子管理器 %s", name)

        except (KeyError, TypeError, AttributeError) as e:
            raise ManagerError(f"注销子管理器失败: {e}") from e

    def get_sub_manager(self, name: str) -> BaseManager | None:
        """获取子管理器

        Args:
            name: 子管理器名称

        Returns:
            Optional[BaseManager]: 子管理器实例，如果不存在则返回None
        """
        return self._sub_managers.get(name)

    def list_sub_managers(self) -> dict[str, str]:
        """列出所有子管理器

        Returns:
            Dict[str, str]: 子管理器名称到类型的映射
        """
        return {name: type(manager).__name__ for name, manager in self._sub_managers.items()}

    def has_sub_manager(self, name: str) -> bool:
        """检查是否存在子管理器

        Args:
            name: 子管理器名称

        Returns:
            bool: 是否存在
        """
        return name in self._sub_managers

    def add_dependency(self, dependent: str, dependency: str) -> None:
        """添加依赖关系

        Args:
            dependent: 依赖方名称
            dependency: 被依赖方名称
        """
        if dependent not in self._dependencies:
            self._dependencies[dependent] = set()

        self._dependencies[dependent].add(dependency)
        self._logger.info("添加依赖关系: %s -> %s", dependent, dependency)

    def remove_dependency(self, dependent: str, dependency: str) -> None:
        """移除依赖关系

        Args:
            dependent: 依赖方名称
            dependency: 被依赖方名称
        """
        if dependent in self._dependencies and dependency in self._dependencies[dependent]:
            self._dependencies[dependent].remove(dependency)
            self._logger.info("移除依赖关系: %s -> %s", dependent, dependency)

    def get_dependencies(self, name: str) -> set[str]:
        """获取依赖关系

        Args:
            name: 组件名称

        Returns:
            Set[str]: 依赖的组件名称集合
        """
        return self._dependencies.get(name, set())

    def _initialize_impl(self) -> None:
        """具体初始化实现

        Raises:
            ManagerError: 如果初始化失败
        """
        # 初始化所有子管理器
        for name, manager in self._sub_managers.items():
            try:
                self._logger.info("初始化子管理器 %s", name)
                manager.initialize()
            except UNIFIED_BASE_MANAGER_EXCEPTIONS as e:
                raise ManagerError(f"初始化子管理器 {name} 失败: {e}") from e

    def _start_impl(self) -> None:
        """具体启动实现

        Raises:
            ManagerError: 如果启动失败
        """
        # 根据依赖关系启动子管理器
        started_managers = set()

        def start_manager(name: str) -> None:
            """启动管理器及其依赖"""
            if name in started_managers:
                return

            # 先启动依赖
            dependencies = self.get_dependencies(name)
            for dependency in dependencies:
                if dependency in self._sub_managers:
                    start_manager(dependency)

            # 启动当前管理器
            manager = self._sub_managers[name]
            if not manager.is_started:
                self._logger.info("启动子管理器 %s", name)
                manager.start()

            started_managers.add(name)

        # 启动所有子管理器
        for name in self._sub_managers:
            start_manager(name)

    def _stop_impl(self) -> None:
        """具体停止实现

        Raises:
            ManagerError: 如果停止失败
        """
        # 停止所有子管理器（逆序）
        for name, manager in reversed(list(self._sub_managers.items())):
            if manager.is_started:
                try:
                    self._logger.info("停止子管理器 %s", name)
                    manager.stop()
                except UNIFIED_BASE_MANAGER_EXCEPTIONS as e:
                    self._logger.error("停止子管理器 %s 失败: %s", name, e)

    def __str__(self) -> str:
        """字符串表示

        Returns:
            str: 统一管理器的字符串表示
        """
        base_str = super().__str__()
        sub_manager_count = len(self._sub_managers)
        return f"{base_str}, 子管理器: {sub_manager_count}"

    def __repr__(self) -> str:
        """表示形式

        Returns:
            str: 统一管理器的表示形式
        """
        base_repr = super().__repr__()
        sub_manager_count = len(self._sub_managers)
        return f"{base_repr[:-1]}, sub_managers={sub_manager_count}>"
