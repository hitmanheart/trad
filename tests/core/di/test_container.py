"""Dependency injection container unit tests

Test Container class core functionality, including service registration, resolution and lifecycle management."""

import pytest

from zinfra.di.container import (
    CircularDependencyError,
    Container,
    DependencyResolutionError,
    LifecycleScope,
)


class CircularServiceA:
    def __init__(self, service_b: "CircularServiceB"):
        self.service_b = service_b


class CircularServiceB:
    def __init__(self, service_a: CircularServiceA):
        self.service_a = service_a


class TestContainer:
    """Container tests"""

    def setup_method(self) -> None:
        """Test setup"""
        # Create new container instance for each test
        self.container = Container()

        # Clean up possible singleton instance
        if hasattr(Container, "_instance"):
            Container._instance = None

    def teardown_method(self) -> None:
        """Test cleanup"""
        # Clean up container
        self.container.clear()

        # Clean up singleton instance
        if hasattr(Container, "_instance"):
            Container._instance = None

    def test_singleton_instance(self) -> None:
        """Test singleton instance retrieval"""
        # Get singleton instance
        instance1 = Container.get_instance()
        instance2 = Container.get_instance()

        # Verify it's the same instance
        assert instance1 is instance2

        # Verify it's Container type
        assert isinstance(instance1, Container)

    def test_register_and_resolve_transient_service(self) -> None:
        """Test register and resolve transient service"""

        # Define test service class
        class TestService:
            def __init__(self, value: str = "default") -> None:
                self.value = value

        # Register service
        self.container.register(TestService, TestService, LifecycleScope.TRANSIENT)

        # Resolve service
        service1 = self.container.resolve(TestService)
        service2 = self.container.resolve(TestService)

        # Verify service type
        assert isinstance(service1, TestService)
        assert isinstance(service2, TestService)

        # Verify different instances (transient)
        assert service1 is not service2

        # Verify default value
        assert service1.value == "default"
        assert service2.value == "default"

    def test_register_and_resolve_singleton_service(self) -> None:
        """Test register and resolve singleton service"""

        # Define test service class
        class TestService:
            def __init__(self, value: str = "default") -> None:
                self.value = value

        # Register singleton service
        self.container.register(TestService, TestService, LifecycleScope.SINGLETON)

        # Resolve service
        service1 = self.container.resolve(TestService)
        service2 = self.container.resolve(TestService)

        # Verify service type
        assert isinstance(service1, TestService)
        assert isinstance(service2, TestService)

        # Verify it's the same instance (singleton)
        assert service1 is service2

        # Verify default value
        assert service1.value == "default"
        assert service2.value == "default"

    def test_register_and_resolve_instance(self) -> None:
        """Test register and resolve instance"""

        # Create test instance
        class TestService:
            def __init__(self, value: str = "default") -> None:
                self.value = value

        instance = TestService("test_value")

        # Register instance
        self.container.register_instance(TestService, instance)

        # Resolve service
        service = self.container.resolve(TestService)

        # Verify it's the same instance
        assert service is instance

        # Verify value
        assert service.value == "test_value"

    def test_register_factory(self) -> None:
        """Test register factory method"""

        # Create test instance
        class TestService:
            def __init__(self, value: str = "default") -> None:
                self.value = value

        # Create factory method
        def factory(container: Container) -> TestService:
            _ = container
            return TestService("factory_value")

        # Register factory
        self.container.register_factory(TestService, factory, LifecycleScope.TRANSIENT)

        # Resolve service
        service = self.container.resolve(TestService)

        # Verify type and value
        assert isinstance(service, TestService)
        assert service.value == "factory_value"

    def test_is_registered(self) -> None:
        """Test service registration check"""

        # Define test service class
        class TestService:
            pass

        # Initial state should be unregistered
        assert not self.container.is_registered(TestService)

        # Register service
        self.container.register(TestService, TestService)

        # Now should show as registered
        assert self.container.is_registered(TestService)

    def test_get_registrations(self) -> None:
        """Test get registration information"""

        # Define test service classes
        class ServiceA:
            pass

        class ServiceB:
            pass

        # Register services
        self.container.register(ServiceA, ServiceA, LifecycleScope.SINGLETON)
        self.container.register(ServiceB, ServiceB, LifecycleScope.TRANSIENT)

        # Get all registration information
        registrations = self.container.get_registrations()

        # Verify registration count
        assert len(registrations) == 2

        # Verify registration information content
        interfaces = [reg["interface"] for reg in registrations]
        assert "ServiceA" in interfaces
        assert "ServiceB" in interfaces

        # Get specific registration information by interface
        service_a_registrations = self.container.get_registrations(ServiceA)
        assert len(service_a_registrations) == 1
        assert service_a_registrations[0]["interface"] == "ServiceA"
        assert service_a_registrations[0]["scope"] == "singleton"

    def test_get_diagnostics_and_registration_specs(self) -> None:
        """Test public diagnostics snapshot avoids private field access."""

        class ServiceA:
            pass

        singleton_instance = ServiceA()
        self.container.register(ServiceA, ServiceA, LifecycleScope.TRANSIENT)
        self.container.register_instance("dummy_singleton", singleton_instance)

        diagnostics = self.container.get_diagnostics()
        registration_specs = self.container.get_registration_specs()

        assert diagnostics["registrations_count"] == 2
        assert diagnostics["singletons_count"] == 1
        assert len(diagnostics["registration_keys"]) == 2
        assert (ServiceA, None) in registration_specs
        assert ("dummy_singleton", None) in registration_specs

    def test_circular_dependency_detection(self) -> None:
        """Test circular dependency detection"""

        # Register services
        self.container.register(CircularServiceA, CircularServiceA)
        self.container.register(CircularServiceB, CircularServiceB)

        # Verify circular dependency detection
        with pytest.raises(CircularDependencyError):
            self.container.resolve(CircularServiceA)

    def test_dependency_resolution_error(self) -> None:
        """Test dependency resolution error"""

        # Define service with non-existent dependency
        class NonExistentService:
            pass

        class ServiceA:
            def __init__(self, non_existent_service: NonExistentService):
                self.non_existent_service = non_existent_service

        # Register service
        self.container.register(ServiceA, ServiceA)

        # Verify dependency resolution error
        with pytest.raises(DependencyResolutionError):
            self.container.resolve(ServiceA)

    def test_clear_container(self) -> None:
        """Test clear container"""

        # Define test service class
        class TestService:
            pass

        # Register service
        self.container.register(TestService, TestService)

        # Verify service is registered
        assert self.container.is_registered(TestService)

        # Clear container
        self.container.clear()

        # Verify service is cleared
        assert not self.container.is_registered(TestService)

    def test_scope_validation(self) -> None:
        """Test scope validation"""

        # Define test service class
        class TestService:
            pass

        # Test invalid scope
        with pytest.raises(ValueError):
            self.container.register(
                TestService,
                TestService,
                scope=LifecycleScope("invalid_scope"),
            )

    def test_factory_resolution(self) -> None:
        """Test factory resolution"""

        # Define test service class
        class TestService:
            def __init__(self, value: str = "default") -> None:
                self.value = value

        # Create factory method
        def factory(container: Container) -> TestService:
            _ = container
            return TestService("factory_created")

        # Register factory
        self.container.register_factory(TestService, factory)

        # Resolve service
        service = self.container.resolve(TestService)

        # Verify factory created service
        assert isinstance(service, TestService)
        assert service.value == "factory_created"

    def test_instance_registration(self) -> None:
        """Test instance registration"""

        # Define test service class
        class TestService:
            def __init__(self, value: str = "default") -> None:
                self.value = value

        # Create instance
        instance = TestService("custom_value")

        # Register instance
        self.container.register_instance(TestService, instance)

        # Resolve service
        service = self.container.resolve(TestService)

        # Verify it's the same instance
        assert service is instance
        assert service.value == "custom_value"

    def test_multiple_registrations(self) -> None:
        """Test multiple registrations"""

        # Define test service class
        class TestService:
            def __init__(self, value: str = "default") -> None:
                self.value = value

        # First registration
        self.container.register(TestService, TestService)

        # Second registration (should override first)
        self.container.register(TestService, TestService, LifecycleScope.SINGLETON, allow_override=True)

        # Resolve service
        service = self.container.resolve(TestService)

        # Verify service type
        assert isinstance(service, TestService)

    def test_nested_dependencies(self) -> None:
        """Test nested dependencies"""

        # Define nested dependent service classes
        class ServiceA:
            def __init__(self) -> None:
                self.name = "ServiceA"

        class ServiceB:
            def __init__(self, service_a: ServiceA):
                self.service_a = service_a

        class ServiceC:
            def __init__(self, service_b: ServiceB):
                self.service_b = service_b

        # Register services
        self.container.register(ServiceA, ServiceA)
        self.container.register(ServiceB, ServiceB)
        self.container.register(ServiceC, ServiceC)

        # Resolve nested dependencies
        service_c = self.container.resolve(ServiceC)

        # Verify dependency relationships
        assert isinstance(service_c, ServiceC)
        assert isinstance(service_c.service_b, ServiceB)
        assert isinstance(service_c.service_b.service_a, ServiceA)
        assert service_c.service_b.service_a.name == "ServiceA"

    def test_lifecycle_scope_behavior(self) -> None:
        """Test lifecycle scope behavior"""

        # Define test service class
        class TestService:
            instance_count = 0

            def __init__(self) -> None:
                TestService.instance_count += 1
                self.id = TestService.instance_count

        # Register transient service
        self.container.register(TestService, TestService, LifecycleScope.TRANSIENT)

        # Resolve multiple times
        service1 = self.container.resolve(TestService)
        service2 = self.container.resolve(TestService)

        # Verify different instances
        assert service1 is not service2
        assert service1.id != service2.id

        # Reset counter
        TestService.instance_count = 0

        # Register singleton service
        self.container.clear()
        self.container.register(TestService, TestService, LifecycleScope.SINGLETON)

        # Resolve multiple times
        service1 = self.container.resolve(TestService)
        service2 = self.container.resolve(TestService)

        # Verify it's the same instance
        assert service1 is service2
        assert service1.id == service2.id

    def test_container_as_singleton(self) -> None:
        """Test container as singleton"""

        # Get singleton instance
        instance1 = Container.get_instance()
        instance2 = Container.get_instance()

        # Verify it's the same instance
        assert instance1 is instance2

        # Verify can register and resolve service
        class TestService:
            pass

        instance1.register(TestService, TestService)
        service = instance2.resolve(TestService)

        # Verify service type
        assert isinstance(service, TestService)

    def test_error_handling(self) -> None:
        """Test error handling"""

        # Test unregistered service
        class UnregisteredService:
            pass

        with pytest.raises(DependencyResolutionError):
            self.container.resolve(UnregisteredService)

        # Test invalid factory method
        class TestService:
            pass

        def invalid_factory(container: Container) -> str:
            _ = container
            return "not_a_service"

        # Register invalid factory and try to resolve
        self.container.register_factory(TestService, invalid_factory)

        with pytest.raises(ValueError):
            self.container.resolve(TestService)

    def test_complex_dependency_scenario(self) -> None:
        """Test complex dependency scenario"""

        # Define complex dependency relationships
        class Database:
            def __init__(self) -> None:
                self.connected = True

        class Repository:
            def __init__(self, database: Database):
                self.database = database

        class Service:
            def __init__(self, repository: Repository):
                self.repository = repository

        class Controller:
            def __init__(self, service: Service):
                self.service = service

        # Register all services
        self.container.register(Database, Database)
        self.container.register(Repository, Repository)
        self.container.register(Service, Service)
        self.container.register(Controller, Controller)

        # Resolve top-level service
        controller = self.container.resolve(Controller)

        # Verify complete dependency chain
        assert isinstance(controller, Controller)
        assert isinstance(controller.service, Service)
        assert isinstance(controller.service.repository, Repository)
        assert isinstance(controller.service.repository.database, Database)
        assert controller.service.repository.database.connected is True
