#!/usr/bin/env python3
"""Unified Service Registry tests (SSOT aligned).

This test suite aligns with the current implementation in:
`zservices/services/unified_service_registry.py` and the interface models in:
`zservices/interfaces/i_unified_service_registry.py`.
"""

import threading
from unittest.mock import Mock

import pytest

from zservices.interfaces.i_unified_service_registry import (
    ServiceLifecycleState,
    ServiceMetadata,
    ServiceRegistration,
    ServiceType,
)
from zservices.services.unified_service_registry import UnifiedServiceRegistry


class TestUnifiedServiceRegistry:
    """Unified Service Registry tests"""

    def setup_method(self):
        """Test setup"""
        self.registry = UnifiedServiceRegistry()
        self.test_service = Mock(name="test_service_instance")

    def teardown_method(self):
        """Test cleanup"""
        self.registry.clear_all()

    def _make_registration(
        self,
        service_id: str,
        service_type: ServiceType = ServiceType.DATA_SERVICE,
        *,
        name: str | None = None,
        instance: object | None = None,
        state: ServiceLifecycleState = ServiceLifecycleState.UNKNOWN,
    ) -> ServiceRegistration[object]:
        metadata = ServiceMetadata(
            service_id=service_id,
            service_type=service_type,
            name=name or service_id,
            description="test",
            version="0.0.1",
            tags=["test"],
        )
        return ServiceRegistration(
            metadata=metadata,
            service_instance=instance if instance is not None else Mock(),
            state=state,
        )

    def test_register_service_success_sets_ready(self):
        """Registering a service should succeed and set state to READY."""
        registration = self._make_registration(
            "test_service",
            instance=self.test_service,
            state=ServiceLifecycleState.INITIALIZING,
        )

        assert self.registry.register_service(registration) is True

        stored = self.registry.get_service("test_service")
        assert stored is registration
        assert stored.state == ServiceLifecycleState.READY

    def test_register_service_duplicate_overwrites(self):
        """Current implementation overwrites duplicates (warns, but does not raise)."""
        reg1 = self._make_registration("dup", instance=Mock(name="svc1"))
        reg2 = self._make_registration("dup", instance=Mock(name="svc2"))

        assert self.registry.register_service(reg1) is True
        assert self.registry.register_service(reg2) is True
        assert self.registry.get_service("dup") is reg2

    def test_get_service_found_and_missing(self):
        """get_service returns stored registration or None."""
        assert self.registry.get_service("missing") is None

        reg = self._make_registration("s1", instance=self.test_service)
        self.registry.register_service(reg)
        assert self.registry.get_service("s1") is reg

    def test_list_services_filters_by_type(self):
        """list_services supports optional type filtering."""
        r1 = self._make_registration("d1", ServiceType.DATA_SERVICE)
        r2 = self._make_registration("d2", ServiceType.DATA_SERVICE)
        r3 = self._make_registration("ui1", ServiceType.UI_SERVICE)

        for reg in (r1, r2, r3):
            self.registry.register_service(reg)

        all_services = self.registry.list_services()
        assert {r.metadata.service_id for r in all_services} == {"d1", "d2", "ui1"}

        data_only = self.registry.list_services(ServiceType.DATA_SERVICE)
        assert {r.metadata.service_id for r in data_only} == {"d1", "d2"}

    def test_unregister_service_success(self):
        """unregister_service removes a registered service and returns True."""
        reg = self._make_registration("test_service", instance=self.test_service)
        self.registry.register_service(reg)

        assert self.registry.unregister_service("test_service") is True
        assert self.registry.get_service("test_service") is None

    def test_unregister_service_not_found(self):
        """unregister_service returns False for missing service."""
        assert self.registry.unregister_service("non_existent_service") is False

    def test_update_service_state(self):
        """update_service_state updates the stored state."""
        reg = self._make_registration(
            "test_service",
            instance=self.test_service,
            state=ServiceLifecycleState.INITIALIZING,
        )
        self.registry.register_service(reg)

        assert (
            self.registry.update_service_state("test_service", ServiceLifecycleState.RUNNING)
            is True
        )
        assert self.registry.get_service("test_service").state == ServiceLifecycleState.RUNNING

    def test_update_service_state_not_found(self):
        """update_service_state returns False for missing service."""
        assert (
            self.registry.update_service_state(
                "non_existent_service",
                ServiceLifecycleState.RUNNING,
            )
            is False
        )

    def test_health_check_default_and_custom_checker(self):
        """health_check uses default state check or a registered custom checker."""
        reg = self._make_registration("s1", instance=self.test_service)
        self.registry.register_service(reg)

        # Default: READY is considered healthy
        assert self.registry.health_check("s1") is True

        # Custom checker overrides default
        self.registry.register_health_checker("s1", lambda _: False)
        assert self.registry.health_check("s1") is False

        def raising_checker(_: object) -> bool:
            raise RuntimeError("boom")

        self.registry.register_health_checker("s1", raising_checker)
        assert self.registry.health_check("s1") is False

    def test_concurrent_service_registration(self):
        """register_service should be thread-safe under concurrent usage."""
        results: list[bool] = []

        def register_services(thread_index: int) -> None:
            for i in range(10):
                service_id = f"concurrent_{thread_index}_{i}"
                reg = self._make_registration(service_id, ServiceType.BACKGROUND_SERVICE)
                try:
                    results.append(self.registry.register_service(reg))
                except Exception:
                    results.append(False)

        threads = [threading.Thread(target=register_services, args=(i,)) for i in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(results) == 50
        assert all(results)
        assert self.registry.get_service_count() == 50

    def test_event_listener_is_called(self):
        """Event listeners should be invoked on register and unregister."""
        events: list[tuple[str, str, ServiceLifecycleState]] = []

        def listener(service_id: str, event_type: str, state: ServiceLifecycleState) -> None:
            events.append((service_id, event_type, state))

        self.registry.add_event_listener(listener)
        reg = self._make_registration("evt", ServiceType.UI_SERVICE)
        self.registry.register_service(reg)
        self.registry.unregister_service("evt")

        assert ("evt", "register", ServiceLifecycleState.READY) in events
        assert ("evt", "unregister", ServiceLifecycleState.STOPPED) in events

    def test_get_stats(self):
        """get_stats returns counts by type and internal component counts."""
        self.registry.register_service(self._make_registration("a", ServiceType.DATA_SERVICE))
        self.registry.register_service(self._make_registration("b", ServiceType.DATA_SERVICE))
        self.registry.register_service(self._make_registration("c", ServiceType.UI_SERVICE))
        self.registry.register_health_checker("a", lambda _: True)

        stats = self.registry.get_stats()
        assert stats["registry_name"] == "default"
        assert stats["total_services"] == 3
        assert stats["service_types"]["data_service"] == 2
        assert stats["service_types"]["ui_service"] == 1
        assert stats["health_checkers"] == 1


if __name__ == "__main__":
    pytest.main([__file__])
