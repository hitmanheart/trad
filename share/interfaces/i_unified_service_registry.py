"""统一服务注册表接口

定义服务注册、发现和生命周期管理的统一抽象。
"""

from abc import ABC, abstractmethod
from typing import Generic, TypeVar

# 该接口用于“DI/Factory 风格”的统一服务注册表：以 ServiceRegistration(factory) 为 SSOT。
# 因此类型必须来自 share.types.service_types（避免与 share.types.system.service_types 混用）。
from share.types.service_types import ServiceLifecycleState, ServiceRegistration, ServiceType

T = TypeVar("T")


class IUnifiedServiceRegistry(ABC, Generic[T]):
    """统一服务注册表接口"""

    @abstractmethod
    def register(self, registration: ServiceRegistration[T]) -> bool:
        """注册服务

        Args:
            registration: 服务注册信息

        Returns:
            是否注册成功
        """
        pass

    @abstractmethod
    def unregister(self, service_type: ServiceType, name: str | None = None) -> bool:
        """注销服务

        Args:
            service_type: 服务类型
            name: 服务名称

        Returns:
            是否注销成功
        """
        pass

    @abstractmethod
    def resolve(self, service_type: ServiceType, name: str | None = None) -> T | None:
        """解析服务实例

        Args:
            service_type: 服务类型
            name: 服务名称

        Returns:
            服务实例，如果不存在返回None
        """
        pass

    @abstractmethod
    def get_registrations(
        self, service_type: ServiceType | None = None
    ) -> list[ServiceRegistration[T]]:
        """获取服务注册信息

        Args:
            service_type: 服务类型过滤器，None表示获取所有

        Returns:
            服务注册信息列表
        """
        pass

    @abstractmethod
    def get_state(
        self, service_type: ServiceType, name: str | None = None
    ) -> ServiceLifecycleState | None:
        """获取服务状态

        Args:
            service_type: 服务类型
            name: 服务名称

        Returns:
            服务状态，如果不存在返回None
        """
        pass

    @abstractmethod
    def set_state(
        self, service_type: ServiceType, state: ServiceLifecycleState, name: str | None = None
    ) -> bool:
        """设置服务状态

        Args:
            service_type: 服务类型
            state: 新状态
            name: 服务名称

        Returns:
            是否设置成功
        """
        pass

    @abstractmethod
    def validate_dependencies(self) -> list[str]:
        """验证服务依赖关系

        Returns:
            验证错误列表，空列表表示验证通过
        """
        pass
