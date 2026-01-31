#!/usr/bin/env python3
"""服务工厂抽象接口

定义统一的服务工厂契约，解决循环依赖问题。
提供服务创建、注册、发现的标准化接口。

设计原则：
1. 零依赖 - 不依赖任何具体实现
2. 抽象优先 - 面向接口编程
3. 类型安全 - 完整的类型注解
4. 扩展性 - 支持未来功能扩展

Author: AI Assistant
Date: 2024-12-19
"""

from abc import ABC, abstractmethod
from typing import Any, Protocol, TypeVar, runtime_checkable

# 类型变量
T = TypeVar("T")
ServiceType = TypeVar("ServiceType")


# 异常定义
class ServiceFactoryError(Exception):
    """服务工厂异常基类"""


class ServiceCreationError(ServiceFactoryError):
    """服务创建异常"""


class ServiceRegistrationError(ServiceFactoryError):
    """服务注册异常"""


class ServiceNotFoundError(ServiceFactoryError):
    """服务未找到异常"""


class IServiceFactory(Protocol[T]):
    """服务工厂协议接口

    定义服务工厂的基本契约，支持泛型类型安全。
    """

    def create_service(self, service_type: str, **kwargs) -> T | None:
        """创建服务实例

        Args:
            service_type: 服务类型标识
            **kwargs: 服务创建参数

        Returns:
            服务实例或None（创建失败时）

        """
        ...

    def get_service(self, service_name: str) -> T | None:
        """获取已注册的服务实例

        Args:
            service_name: 服务名称

        Returns:
            服务实例或None（不存在时）

        """
        ...

    def register_service(self, service_name: str, service_instance: T) -> bool:
        """注册服务实例

        Args:
            service_name: 服务名称
            service_instance: 服务实例

        Returns:
            是否注册成功

        """
        ...


class IServiceRegistry(ABC):
    """服务注册表抽象接口

    提供服务注册、发现、生命周期管理的标准化接口。
    """

    @abstractmethod
    def register_service(
        self,
        service_name: str,
        service_instance: Any,
        config: dict[str, Any] | None = None,
    ) -> bool:
        """注册服务实例

        Args:
            service_name: 服务名称
            service_instance: 服务实例
            config: 服务配置

        Returns:
            是否注册成功

        """

    @abstractmethod
    def get_service(self, service_name: str) -> Any | None:
        """获取服务实例

        Args:
            service_name: 服务名称

        Returns:
            服务实例或None

        """

    @abstractmethod
    def list_services(self) -> list[str]:
        """列出所有已注册的服务名称

        Returns:
            服务名称列表

        """

    @abstractmethod
    def unregister_service(self, service_name: str) -> bool:
        """注销服务

        Args:
            service_name: 服务名称

        Returns:
            是否注销成功

        """

    # Migration-friendly lifecycle helpers (non-abstract):
    # Some migration/integration tests expect these methods to exist on the registry surface.
    # Implementations may override them with real lifecycle control.
    def service_exists(self, service_name: str) -> bool:
        """Check whether a service exists in the registry."""
        raise NotImplementedError

    def start_service(self, service_name: str) -> bool:
        """Best-effort start for a named service."""
        raise NotImplementedError

    def stop_service(self, service_name: str) -> bool:
        """Best-effort stop for a named service."""
        raise NotImplementedError

    def health_check(self, service_name: str) -> dict[str, Any]:
        """Best-effort health check for a named service."""
        raise NotImplementedError


class IServiceCreator(ABC):
    """服务创建器抽象接口

    负责具体服务实例的创建逻辑。
    """

    @abstractmethod
    def create(self, service_type: str, **kwargs) -> Any | None:
        """创建服务实例

        Args:
            service_type: 服务类型
            **kwargs: 创建参数

        Returns:
            服务实例或None

        """

    @abstractmethod
    def supports(self, service_type: str) -> bool:
        """检查是否支持指定服务类型

        Args:
            service_type: 服务类型

        Returns:
            是否支持

        """


@runtime_checkable
class IUnifiedServiceFactory(Protocol):
    """统一服务工厂接口

    定义统一的服务工厂契约，支持直接导入模式。
    替代适配器模式，通过share层抽象解耦。
    """

    def create_service(
        self,
        service_class: type[T],
        service_name: str,
        service_config: dict[str, Any] | None = None,
        auto_register: bool = True,
        **kwargs,
    ) -> T:
        """创建服务实例

        Args:
            service_class: 服务类型
            service_name: 服务名称
            service_config: 服务专用配置
            auto_register: 是否自动注册
            **kwargs: 服务构造参数

        Returns:
            服务实例

        Raises:
            ServiceCreationError: 创建失败时

        """
        ...

    def get_service_instance(
        self,
        service_class: type[T],
        service_name: str,
        service_config: dict[str, Any] | None = None,
        **kwargs,
    ) -> T:
        """获取服务实例（可能是单例）

        Args:
            service_class: 服务类型
            service_name: 服务名称
            service_config: 服务专用配置
            **kwargs: 服务构造参数

        Returns:
            服务实例

        """
        ...

    def get_service(self, service_name: str) -> Any | None:
        """获取已注册的服务实例

        Args:
            service_name: 服务名称

        Returns:
            服务实例或None

        """
        ...

    def register_service(
        self,
        service: Any,
        config: dict[str, Any] | None = None,
    ) -> None:
        """注册服务实例

        Args:
            service: 服务实例
            config: 服务配置

        """
        ...

    def list_services(self) -> list[str]:
        """列出已注册的服务名称

        Returns:
            服务名称列表

        """
        ...


class IServiceFactoryAdapter(ABC):
    """服务工厂适配器抽象接口

    用于适配不同的服务工厂实现，解决循环依赖。
    注意：此接口将被废弃，推荐使用IUnifiedServiceFactory。
    """

    @abstractmethod
    def create_service(self, service_type: str, **kwargs) -> Any | None:
        """创建服务实例（通用方法）

        Args:
            service_type: 服务类型标识
            **kwargs: 创建参数

        Returns:
            服务实例或None

        """

    @abstractmethod
    def create_data_downloader(self, **kwargs) -> Any | None:
        """创建数据下载器

        Args:
            **kwargs: 创建参数

        Returns:
            数据下载器实例或None

        """

    @abstractmethod
    def create_gap_analysis_service(self, **kwargs) -> Any | None:
        """创建缺口分析服务

        Args:
            **kwargs: 创建参数

        Returns:
            缺口分析服务实例或None

        """

    @abstractmethod
    def get_data_catalog_service(self) -> Any | None:
        """获取数据目录服务

        Returns:
            数据目录服务实例或None

        """


# I/O 对齐矩阵
class ServiceFactoryContract:
    """服务工厂契约定义

    定义服务工厂的输入输出契约，确保接口一致性。
    """

    # 统一服务工厂契约
    UNIFIED_CREATE_SERVICE_INPUT = {
        "service_class": type,  # 必需，服务类型
        "service_name": str,  # 必需，服务名称
        "service_config": dict[str, Any] | None,  # 可选，服务配置
        "auto_register": bool,  # 可选，是否自动注册，默认True
        "kwargs": dict[str, Any],  # 可选，服务构造参数
    }

    UNIFIED_CREATE_SERVICE_OUTPUT = {
        "success": Any,  # 成功时返回服务实例
        "exception": ServiceCreationError,  # 失败时抛出异常
    }

    UNIFIED_GET_SERVICE_INPUT = {
        "service_name": str,  # 必需，服务名称
    }

    UNIFIED_GET_SERVICE_OUTPUT = {
        "success": Any | None,  # 成功时返回服务实例或None
    }

    UNIFIED_REGISTER_SERVICE_INPUT = {
        "service": Any,  # 必需，服务实例
        "config": dict[str, Any] | None,  # 可选，服务配置
    }

    UNIFIED_REGISTER_SERVICE_OUTPUT = {
        "success": None,  # 注册成功无返回值
        "exception": ServiceRegistrationError,  # 失败时抛出异常
    }

    # 原有契约（向后兼容）
    CREATE_SERVICE_INPUT = {
        "service_type": str,  # 必需，服务类型标识
        "kwargs": dict[str, Any],  # 可选，服务创建参数
    }

    # 输出契约
    CREATE_SERVICE_OUTPUT = {
        "success": Any | None,  # 成功时返回服务实例
        "failure": None,  # 失败时返回None
    }

    # 注册服务契约
    REGISTER_SERVICE_INPUT = {
        "service_name": str,  # 必需，服务名称
        "service_instance": Any,  # 必需，服务实例
        "config": dict[str, Any] | None,  # 可选，服务配置
    }

    REGISTER_SERVICE_OUTPUT = {
        "success": bool,  # 注册结果
    }


# 异常定义（已移到文件开头）
