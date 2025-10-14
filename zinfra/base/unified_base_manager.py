"""统一基础管理器模块

提供统一的基础管理器实现，支持配置管理、生命周期管理和插件扩展。
"""

import logging
from abc import ABC, abstractmethod
from typing import Any, TypeVar

from ..exceptions import ManagerError

T = TypeVar("T")


class BaseManager(ABC):
    """基础管理器类

    提供统一的管理器基类，支持配置管理、插件管理和生命周期管理。
    """

    def __init__(
        self, name: str, config: dict[str, Any] | None = None, logger: logging.Logger | None = None
    ):
        """初始化基础管理器

        Args:
            name: 管理器名称
            config: 配置字典，默认为None
            logger: 日志记录器，默认为None
        """
        self._name = name
        self._config = config or {}
        self._logger = logger or logging.getLogger(name)
        self._plugins = {}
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
    def config(self) -> dict[str, Any]:
        """获取配置

        Returns:
            Dict[str, Any]: 配置字典
        """
        return self._config.copy()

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
                self._logger.warning(f"管理器 {self._name} 已经初始化")
                return

            self._logger.info(f"初始化管理器 {self._name}")

            # 执行初始化前检查
            self._pre_initialize()

            # 执行具体初始化逻辑
            self._initialize_impl()

            # 执行初始化后处理
            self._post_initialize()

            self._initialized = True
            self._logger.info(f"管理器 {self._name} 初始化完成")

        except Exception as e:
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
                self._logger.warning(f"管理器 {self._name} 已经启动")
                return

            self._logger.info(f"启动管理器 {self._name}")

            # 执行启动前检查
            self._pre_start()

            # 执行具体启动逻辑
            self._start_impl()

            # 执行启动后处理
            self._post_start()

            self._started = True
            self._stopped = False
            self._logger.info(f"管理器 {self._name} 启动完成")

        except Exception as e:
            raise ManagerError(f"启动管理器失败: {e}") from e

    def stop(self) -> None:
        """停止管理器

        Raises:
            ManagerError: 如果停止失败
        """
        try:
            if not self._started:
                self._logger.warning(f"管理器 {self._name} 未启动")
                return

            if self._stopped:
                self._logger.warning(f"管理器 {self._name} 已经停止")
                return

            self._logger.info(f"停止管理器 {self._name}")

            # 执行停止前检查
            self._pre_stop()

            # 执行具体停止逻辑
            self._stop_impl()

            # 执行停止后处理
            self._post_stop()

            self._started = False
            self._stopped = True
            self._logger.info(f"管理器 {self._name} 停止完成")

        except Exception as e:
            raise ManagerError(f"停止管理器失败: {e}") from e

    def restart(self) -> None:
        """重启管理器

        Raises:
            ManagerError: 如果重启失败
        """
        try:
            self._logger.info(f"重启管理器 {self._name}")

            # 如果已启动，先停止
            if self._started:
                self.stop()

            # 重新启动
            self.start()

            self._logger.info(f"管理器 {self._name} 重启完成")

        except Exception as e:
            raise ManagerError(f"重启管理器失败: {e}") from e

    def update_config(self, config: dict[str, Any]) -> None:
        """更新配置

        Args:
            config: 新的配置字典
        """
        self._config.update(config)
        self._logger.info(f"更新管理器 {self._name} 的配置")

    def register_plugin(self, name: str, plugin: Any) -> None:
        """注册插件

        Args:
            name: 插件名称
            plugin: 插件实例

        Raises:
            ManagerError: 如果注册失败
        """
        try:
            if name in self._plugins:
                self._logger.warning(f"插件 {name} 已存在，将被覆盖")

            self._plugins[name] = plugin
            self._logger.info(f"注册插件 {name}")

        except Exception as e:
            raise ManagerError(f"注册插件失败: {e}") from e

    def unregister_plugin(self, name: str) -> None:
        """注销插件

        Args:
            name: 插件名称

        Raises:
            ManagerError: 如果注销失败
        """
        try:
            if name not in self._plugins:
                self._logger.warning(f"插件 {name} 不存在")
                return

            del self._plugins[name]
            self._logger.info(f"注销插件 {name}")

        except Exception as e:
            raise ManagerError(f"注销插件失败: {e}") from e

    def get_plugin(self, name: str) -> Any | None:
        """获取插件

        Args:
            name: 插件名称

        Returns:
            Optional[Any]: 插件实例，如果不存在则返回None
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

    @abstractmethod
    def _pre_initialize(self) -> None:
        """初始化前检查

        子类可以重写此方法来实现初始化前的检查逻辑。
        """
        pass

    @abstractmethod
    def _post_initialize(self) -> None:
        """初始化后处理

        子类可以重写此方法来实现初始化后的处理逻辑。
        """
        pass

    @abstractmethod
    def _pre_start(self) -> None:
        """启动前检查

        子类可以重写此方法来实现启动前的检查逻辑。
        """
        pass

    @abstractmethod
    def _post_start(self) -> None:
        """启动后处理

        子类可以重写此方法来实现启动后的处理逻辑。
        """
        pass

    @abstractmethod
    def _pre_stop(self) -> None:
        """停止前检查

        子类可以重写此方法来实现停止前的检查逻辑。
        """
        pass

    @abstractmethod
    def _post_stop(self) -> None:
        """停止后处理

        子类可以重写此方法来实现停止后的处理逻辑。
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
        self, name: str, config: dict[str, Any] | None = None, logger: logging.Logger | None = None
    ):
        """初始化统一管理器

        Args:
            name: 管理器名称
            config: 配置字典，默认为None
            logger: 日志记录器，默认为None
        """
        super().__init__(name, config, logger)
        self._sub_managers = {}
        self._dependencies = {}

    def register_sub_manager(self, name: str, manager: BaseManager) -> None:
        """注册子管理器

        Args:
            name: 子管理器名称
            manager: 子管理器实例

        Raises:
            ManagerError: 如果注册失败
        """
        try:
            if name in self._sub_managers:
                self._logger.warning(f"子管理器 {name} 已存在，将被覆盖")

            self._sub_managers[name] = manager
            self._logger.info(f"注册子管理器 {name}")

        except Exception as e:
            raise ManagerError(f"注册子管理器失败: {e}") from e

    def unregister_sub_manager(self, name: str) -> None:
        """注销子管理器

        Args:
            name: 子管理器名称

        Raises:
            ManagerError: 如果注销失败
        """
        try:
            if name not in self._sub_managers:
                self._logger.warning(f"子管理器 {name} 不存在")
                return

            del self._sub_managers[name]
            self._logger.info(f"注销子管理器 {name}")

        except Exception as e:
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
        self._logger.info(f"添加依赖关系: {dependent} -> {dependency}")

    def remove_dependency(self, dependent: str, dependency: str) -> None:
        """移除依赖关系

        Args:
            dependent: 依赖方名称
            dependency: 被依赖方名称
        """
        if dependent in self._dependencies and dependency in self._dependencies[dependent]:
            self._dependencies[dependent].remove(dependency)
            self._logger.info(f"移除依赖关系: {dependent} -> {dependency}")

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
                self._logger.info(f"初始化子管理器 {name}")
                manager.initialize()
            except Exception as e:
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
                self._logger.info(f"启动子管理器 {name}")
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
                    self._logger.info(f"停止子管理器 {name}")
                    manager.stop()
                except Exception as e:
                    self._logger.error(f"停止子管理器 {name} 失败: {e}")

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
