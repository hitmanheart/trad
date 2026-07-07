#!/usr/bin/env python3
"""
Unified Service Registry Interface
Define core interfaces for unified service registry, responsible for service registration,
discovery and management.
Core functions: 1. Service Registration - Register various data services
2. Service Discovery - Discover available service instances
3. Service Management - Manage service lifecycle
4. Service Monitoring - Monitor service health status
Design principles: - Support multiple service types
- Provide configurable registration rules
- Integrate with service governance framework
- Ensure reliability and consistency of service registration"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Generic, TypeVar

# Generic type definition
T = TypeVar("T")
JsonDict = dict[str, object]


class ServiceLifecycleState(Enum):
    """Service lifecycle state enumeration"""

    UNKNOWN = "unknown"
    INITIALIZING = "initializing"
    READY = "ready"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"
    ERROR = "error"
    DEGRADED = "degraded"


class ServiceType(Enum):
    """Service type enumeration"""

    DATA_SERVICE = "data_service"
    UI_SERVICE = "ui_service"
    API_SERVICE = "api_service"
    STRATEGY_SERVICE = "strategy_service"
    BACKGROUND_SERVICE = "background_service"
    ADAPTER_SERVICE = "adapter_service"
    ORCHESTRATION_SERVICE = "orchestration_service"


@dataclass
class ServiceMetadata:
    """Service metadata"""

    service_id: str
    service_type: ServiceType
    name: str
    description: str | None = None
    version: str | None = None
    tags: list[str] | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.created_at is None:
            self.created_at = datetime.now()
        if self.updated_at is None:
            self.updated_at = self.created_at


@dataclass
class ServiceRegistration(Generic[T]):
    """Service registration information"""

    metadata: ServiceMetadata
    service_instance: T
    state: ServiceLifecycleState = ServiceLifecycleState.UNKNOWN
    health_check_url: str | None = None
    dependencies: list[str] | None = None
    properties: JsonDict | None = None


class IUnifiedServiceRegistry(ABC, Generic[T]):
    """Unified Service Registry Abstract Interface
    Define core operation specifications for service registry, support generics to adapt
    to different service instance types
    All concrete service registry implementations should inherit this interface
    """

    @abstractmethod
    def register_service(self, registration: ServiceRegistration[T]) -> bool:
        """Register service

        Args:
            registration: Service registration information

        Returns:
            bool: Whether registration was successful

        Raises:
            ServiceRegistrationError: Raised when service registration fails
        """
        pass

    @abstractmethod
    def unregister_service(self, service_id: str) -> bool:
        """Unregister service

        Args:
            service_id: Service ID

        Returns:
            bool: Whether unregistration was successful
        """
        pass

    @abstractmethod
    def get_service(self, service_id: str) -> ServiceRegistration[T] | None:
        """Get service registration information

        Args:
            service_id: Service ID

        Returns:
            Optional[ServiceRegistration[T]]: Service registration information,
            returns None if not exists
        """
        pass

    @abstractmethod
    def list_services(
        self, service_type: ServiceType | None = None
    ) -> list[ServiceRegistration[T]]:
        """List all services
        Args:
            service_type: Optional service type filter condition

        Returns:
            List[ServiceRegistration[T]]: Service registration information list
        """
        pass

    @abstractmethod
    def update_service_state(self, service_id: str, state: ServiceLifecycleState) -> bool:
        """Update service state
        Args:
            service_id: Service ID
            state: New service state
        Returns:
            bool: Whether update was successful
        """
        pass

    @abstractmethod
    def health_check(self, service_id: str) -> bool:
        """Service health check
        Args:
            service_id: Service ID

        Returns:
            bool: Whether service is healthy
        """
        pass

    @abstractmethod
    def clear_all(self) -> bool:
        """Clear all service registration information
        Returns:
            bool: Whether clear was successful
        """
        pass

    @abstractmethod
    def get_service_count(self) -> int:
        """Get number of registered services
        Returns:
            int: Service count
        """
        pass


class IServiceRegistryFacade(ABC):
    """Service Registry Facade Interface
    Provide unified service registry access entry for application layer,
    shield underlying implementation details.
    Support unified management of multiple service types and cross-service type operations.
    """

    @abstractmethod
    def register_data_service(self, service_id: str, service_instance: object, **kwargs: object) -> bool:
        """Register data service"""
        pass

    @abstractmethod
    def register_ui_service(self, service_id: str, service_instance: object, **kwargs: object) -> bool:
        """Register UI service"""
        pass

    @abstractmethod
    def register_strategy_service(self, service_id: str, service_instance: object, **kwargs: object) -> bool:
        """Register strategy service"""
        pass

    @abstractmethod
    def get_service_by_type(self, service_type: ServiceType, service_id: str) -> object | None:
        """Get service instance by type"""
        pass

    @abstractmethod
    def list_all_services(self) -> dict[ServiceType, list[ServiceRegistration[Any]]]:
        """List all services"""
        pass

    @abstractmethod
    def health_check_all(self) -> dict[str, bool]:
        """Health check all services"""
        pass
