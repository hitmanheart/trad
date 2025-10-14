#!/usr/bin/env python3
"""Unified Service Registry Tests

Test UnifiedServiceRegistry core functionality:
1. Service registration and discovery
2. Service lifecycle management
3. Health monitoring
4. Concurrent access safety
5. Service metadata management
"""

import threading
from unittest.mock import Mock

import pytest

from zinfra.exceptions import ServiceRegistrationError
from zservices.interfaces.i_unified_service_registry import (
    ServiceLifecycleState,
    ServiceRegistration,
    ServiceType,
)
from zservices.services.unified_service_registry import UnifiedServiceRegistry


class TestUnifiedServiceRegistry:
    """Unified Service Registry Tests"""

    def setup_method(self):
        """Test setup"""
        self.registry = UnifiedServiceRegistry()
        self.test_service = Mock()
        self.test_metadata = {
            "name": "test_service",
            "version": "1.0.0",
            "description": "Test service",
            "dependencies": [],
        }

    def teardown_method(self):
        """Test cleanup"""
        # Clear registry state
        self.registry._services.clear()
        self.registry._service_metadata.clear()

    def test_register_service_success(self):
        """Test successful service registration"""
        registration = ServiceRegistration(
            metadata=self.test_metadata,
            service_instance=self.test_service,
            state=ServiceLifecycleState.ACTIVE,
        )

        result = self.registry.register_service(registration)
        assert result is True

        # Verify service is registered
        assert "test_service" in self.registry._services
        assert self.registry._services["test_service"] is self.test_service

    def test_register_service_duplicate(self):
        """Test duplicate service registration"""
        registration = ServiceRegistration(
            metadata=self.test_metadata,
            service_instance=self.test_service,
            state=ServiceLifecycleState.ACTIVE,
        )

        # First registration should succeed
        result1 = self.registry.register_service(registration)
        assert result1 is True

        # Second registration should fail
        with pytest.raises(ServiceRegistrationError) as exc_info:
            self.registry.register_service(registration)

        assert "Service 'test_service' is already registered" in str(exc_info.value)

    def test_register_service_invalid_metadata(self):
        """Test service registration with invalid metadata"""
        invalid_metadata = {"invalid": "metadata"}
        registration = ServiceRegistration(
            metadata=invalid_metadata,
            service_instance=self.test_service,
            state=ServiceLifecycleState.ACTIVE,
        )

        with pytest.raises(ServiceRegistrationError) as exc_info:
            self.registry.register_service(registration)

        assert "Invalid service metadata" in str(exc_info.value)

    def test_discover_service_success(self):
        """Test successful service discovery"""
        registration = ServiceRegistration(
            metadata=self.test_metadata,
            service_instance=self.test_service,
            state=ServiceLifecycleState.ACTIVE,
        )
        self.registry.register_service(registration)

        # Discover service
        discovered_service = self.registry.discover_service("test_service")
        assert discovered_service is self.test_service

    def test_discover_service_not_found(self):
        """Test service discovery for non-existent service"""
        discovered_service = self.registry.discover_service("non_existent_service")
        assert discovered_service is None

    def test_discover_service_inactive(self):
        """Test service discovery for inactive service"""
        registration = ServiceRegistration(
            metadata=self.test_metadata,
            service_instance=self.test_service,
            state=ServiceLifecycleState.INACTIVE,
        )
        self.registry.register_service(registration)

        # Should not discover inactive service
        discovered_service = self.registry.discover_service("test_service")
        assert discovered_service is None

    def test_list_services(self):
        """Test listing all services"""
        # Register multiple services
        for i in range(3):
            metadata = {
                "name": f"test_service_{i}",
                "version": "1.0.0",
                "description": f"Test service {i}",
                "dependencies": [],
            }
            registration = ServiceRegistration(
                metadata=metadata,
                service_instance=Mock(),
                state=ServiceLifecycleState.ACTIVE,
            )
            self.registry.register_service(registration)

        # List services
        services = self.registry.list_services()
        assert len(services) == 3
        assert all(name.startswith("test_service_") for name in services)

    def test_list_services_by_type(self):
        """Test listing services by type"""
        # Register services of different types
        for service_type in [ServiceType.DATA_SERVICE, ServiceType.ANALYSIS_SERVICE]:
            metadata = {
                "name": f"service_{service_type.value}",
                "version": "1.0.0",
                "description": f"Service of type {service_type.value}",
                "dependencies": [],
                "type": service_type,
            }
            registration = ServiceRegistration(
                metadata=metadata,
                service_instance=Mock(),
                state=ServiceLifecycleState.ACTIVE,
            )
            self.registry.register_service(registration)

        # List data services
        data_services = self.registry.list_services_by_type(ServiceType.DATA_SERVICE)
        assert len(data_services) == 1
        assert "service_data" in data_services

    def test_unregister_service_success(self):
        """Test successful service unregistration"""
        registration = ServiceRegistration(
            metadata=self.test_metadata,
            service_instance=self.test_service,
            state=ServiceLifecycleState.ACTIVE,
        )
        self.registry.register_service(registration)

        # Unregister service
        result = self.registry.unregister_service("test_service")
        assert result is True

        # Verify service is removed
        assert "test_service" not in self.registry._services
        assert "test_service" not in self.registry._service_metadata

    def test_unregister_service_not_found(self):
        """Test unregistering non-existent service"""
        result = self.registry.unregister_service("non_existent_service")
        assert result is False

    def test_get_service_metadata(self):
        """Test getting service metadata"""
        registration = ServiceRegistration(
            metadata=self.test_metadata,
            service_instance=self.test_service,
            state=ServiceLifecycleState.ACTIVE,
        )
        self.registry.register_service(registration)

        # Get metadata
        metadata = self.registry.get_service_metadata("test_service")
        assert metadata == self.test_metadata

    def test_get_service_metadata_not_found(self):
        """Test getting metadata for non-existent service"""
        metadata = self.registry.get_service_metadata("non_existent_service")
        assert metadata is None

    def test_update_service_state(self):
        """Test updating service state"""
        registration = ServiceRegistration(
            metadata=self.test_metadata,
            service_instance=self.test_service,
            state=ServiceLifecycleState.INITIALIZING,
        )
        self.registry.register_service(registration)

        # Update state to active
        result = self.registry.update_service_state(
            "test_service", ServiceLifecycleState.ACTIVE
        )
        assert result is True

        # Verify state is updated
        metadata = self.registry.get_service_metadata("test_service")
        assert metadata["state"] == ServiceLifecycleState.ACTIVE

    def test_update_service_state_not_found(self):
        """Test updating state for non-existent service"""
        result = self.registry.update_service_state(
            "non_existent_service", ServiceLifecycleState.ACTIVE
        )
        assert result is False

    def test_health_check_all_services(self):
        """Test health check for all services"""
        # Register services with health check methods
        for i in range(3):
            service = Mock()
            service.health_check.return_value = {"status": "healthy"}
            metadata = {
                "name": f"test_service_{i}",
                "version": "1.0.0",
                "description": f"Test service {i}",
                "dependencies": [],
            }
            registration = ServiceRegistration(
                metadata=metadata,
                service_instance=service,
                state=ServiceLifecycleState.ACTIVE,
            )
            self.registry.register_service(registration)

        # Perform health check
        health_status = self.registry.health_check()
        assert len(health_status) == 3
        assert all(status["status"] == "healthy" for status in health_status.values())

    def test_health_check_service_without_method(self):
        """Test health check for service without health_check method"""
        service = Mock()
        del service.health_check  # Remove health_check method

        registration = ServiceRegistration(
            metadata=self.test_metadata,
            service_instance=service,
            state=ServiceLifecycleState.ACTIVE,
        )
        self.registry.register_service(registration)

        # Perform health check
        health_status = self.registry.health_check()
        assert "test_service" in health_status
        assert health_status["test_service"]["status"] == "unknown"

    def test_health_check_service_exception(self):
        """Test health check when service raises exception"""
        service = Mock()
        service.health_check.side_effect = Exception("Health check failed")

        registration = ServiceRegistration(
            metadata=self.test_metadata,
            service_instance=service,
            state=ServiceLifecycleState.ACTIVE,
        )
        self.registry.register_service(registration)

        # Perform health check
        health_status = self.registry.health_check()
        assert "test_service" in health_status
        assert health_status["test_service"]["status"] == "unhealthy"
        assert "Health check failed" in health_status["test_service"]["error"]

    def test_get_service_statistics(self):
        """Test getting service statistics"""
        # Register services in different states
        states = [
            ServiceLifecycleState.ACTIVE,
            ServiceLifecycleState.INACTIVE,
            ServiceLifecycleState.INITIALIZING,
        ]

        for i, state in enumerate(states):
            metadata = {
                "name": f"test_service_{i}",
                "version": "1.0.0",
                "description": f"Test service {i}",
                "dependencies": [],
            }
            registration = ServiceRegistration(
                metadata=metadata,
                service_instance=Mock(),
                state=state,
            )
            self.registry.register_service(registration)

        # Get statistics
        stats = self.registry.get_service_statistics()
        assert stats["total_services"] == 3
        assert stats["active_services"] == 1
        assert stats["inactive_services"] == 1
        assert stats["initializing_services"] == 1

    def test_concurrent_service_registration(self):
        """Test concurrent service registration"""
        results = []

        def register_services():
            for i in range(10):
                try:
                    metadata = {
                        "name": f"concurrent_service_{threading.current_thread().ident}_{i}",
                        "version": "1.0.0",
                        "description": f"Concurrent test service {i}",
                        "dependencies": [],
                    }
                    registration = ServiceRegistration(
                        metadata=metadata,
                        service_instance=Mock(),
                        state=ServiceLifecycleState.ACTIVE,
                    )
                    result = self.registry.register_service(registration)
                    results.append(result)
                except Exception:
                    results.append(False)

        # Create multiple threads
        threads = []
        for _ in range(5):
            thread = threading.Thread(target=register_services)
            threads.append(thread)
            thread.start()

        # Wait for all threads to complete
        for thread in threads:
            thread.join()

        # Verify concurrent safety
        assert len(results) == 50  # 5 threads * 10 services
        assert all(results)  # All registrations should succeed

    def test_service_lifecycle_state_transitions(self):
        """Test service lifecycle state transitions"""
        # Register service
        registration = ServiceRegistration(
            metadata=self.test_metadata,
            service_instance=self.test_service,
            state=ServiceLifecycleState.INITIALIZING,
        )
        self.registry.register_service(registration)

        # Test state transition sequence
        transitions = [
            ServiceLifecycleState.ACTIVE,
            ServiceLifecycleState.INACTIVE,
            ServiceLifecycleState.ACTIVE,
        ]

        for target_state in transitions:
            result = self.registry.update_service_state("test_service", target_state)
            assert result is True

            metadata = self.registry.get_service_metadata("test_service")
            assert metadata["state"] == target_state

    def test_service_dependency_validation(self):
        """Test service dependency validation"""
        # Register dependency service first
        dependency_metadata = {
            "name": "dependency_service",
            "version": "1.0.0",
            "description": "Dependency service",
            "dependencies": [],
        }
        dependency_registration = ServiceRegistration(
            metadata=dependency_metadata,
            service_instance=Mock(),
            state=ServiceLifecycleState.ACTIVE,
        )
        self.registry.register_service(dependency_registration)

        # Register service with dependency
        dependent_metadata = {
            "name": "dependent_service",
            "version": "1.0.0",
            "description": "Dependent service",
            "dependencies": ["dependency_service"],
        }
        dependent_registration = ServiceRegistration(
            metadata=dependent_metadata,
            service_instance=Mock(),
            state=ServiceLifecycleState.ACTIVE,
        )

        # Should succeed since dependency exists
        result = self.registry.register_service(dependent_registration)
        assert result is True

    def test_service_dependency_missing(self):
        """Test service registration with missing dependency"""
        # Register service with missing dependency
        dependent_metadata = {
            "name": "dependent_service",
            "version": "1.0.0",
            "description": "Dependent service",
            "dependencies": ["missing_dependency"],
        }
        dependent_registration = ServiceRegistration(
            metadata=dependent_metadata,
            service_instance=Mock(),
            state=ServiceLifecycleState.ACTIVE,
        )

        # Should fail due to missing dependency
        with pytest.raises(ServiceRegistrationError) as exc_info:
            self.registry.register_service(dependent_registration)

        assert "Missing dependency: missing_dependency" in str(exc_info.value)

    def test_service_discovery_with_filters(self):
        """Test service discovery with filters"""
        # Register services with different metadata
        services_data = [
            {"name": "data_service_1", "type": ServiceType.DATA_SERVICE, "version": "1.0.0"},
            {"name": "data_service_2", "type": ServiceType.DATA_SERVICE, "version": "2.0.0"},
            {"name": "analysis_service_1", "type": ServiceType.ANALYSIS_SERVICE, "version": "1.0.0"},
        ]

        for service_data in services_data:
            metadata = {
                "name": service_data["name"],
                "version": service_data["version"],
                "description": f"Test {service_data['name']}",
                "dependencies": [],
                "type": service_data["type"],
            }
            registration = ServiceRegistration(
                metadata=metadata,
                service_instance=Mock(),
                state=ServiceLifecycleState.ACTIVE,
            )
            self.registry.register_service(registration)

        # Test filtering by type
        data_services = self.registry.list_services_by_type(ServiceType.DATA_SERVICE)
        assert len(data_services) == 2
        assert "data_service_1" in data_services
        assert "data_service_2" in data_services

        analysis_services = self.registry.list_services_by_type(ServiceType.ANALYSIS_SERVICE)
        assert len(analysis_services) == 1
        assert "analysis_service_1" in analysis_services


if __name__ == "__main__":
    pytest.main([__file__])
