"""服务相关类型定义

定义服务注册、生命周期管理相关的数据类型。
"""

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Any, Generic, TypeVar

T = TypeVar("T")


class ServiceType(Enum):
    """服务类型枚举"""

    DATA_MANAGER = "data_manager"
    CONFIG_MANAGER = "config_manager"
    CACHE_MANAGER = "cache_manager"
    AUDIT_SERVICE = "audit_service"
    INDICATOR_CALCULATOR = "indicator_calculator"
    TRAINING_SERVICE = "training_service"
    MARKET_ENV_SERVICE = "market_env_service"
    VALIDATION_SERVICE = "validation_service"
    VISUALIZATION_SERVICE = "visualization_service"
    COMMAND_BUS = "command_bus"
    DATA_CATALOG_SERVICE = "data_catalog_service"
    CUSTOM = "custom"


class ServiceLifecycleState(Enum):
    """服务生命周期状态"""

    REGISTERED = "registered"
    INITIALIZING = "initializing"
    ACTIVE = "active"
    STOPPING = "stopping"
    STOPPED = "stopped"
    ERROR = "error"


@dataclass
class ServiceRegistration(Generic[T]):
    """服务注册信息"""

    service_type: ServiceType
    name: str | None
    factory: Callable[[], T]
    singleton: bool = True
    dependencies: dict[str, ServiceType] | None = None
    metadata: dict[str, Any] | None = None

    def __post_init__(self):
        if self.dependencies is None:
            self.dependencies = {}
        if self.metadata is None:
            self.metadata = {}
