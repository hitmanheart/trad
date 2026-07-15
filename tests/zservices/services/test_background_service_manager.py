#!/usr/bin/env python3
"""
Background Service Manager Test Module
Test BackgroundServiceManager core functionality:
1. Singleton pattern implementation
2. Service registration and configuration management; Service lifecycle control (start, stop, restart)
3. Service status monitoring and health checks; Service dependency management
4. Automatic restart and fault recovery
"""

import threading
from unittest.mock import Mock, patch

from zinfra.di.bootstrap import reset_container
from zservices.services.background_service_manager import (
    BackgroundServiceManager,
    RestartPolicy,
    ServiceConfig,
    ServiceInfo,
    ServiceLifecycleState,
    ServiceType,
    clear_configured_background_service_manager_for_tests,
    configure_background_service_manager,
    get_service_manager,
    resolve_background_service_manager,
)


def _reset_background_service_manager_container() -> None:
    clear_configured_background_service_manager_for_tests()
    reset_container()


class TestBackgroundServiceManager:
    """Background Service Manager Test Class"""

    def setup_method(self):
        """Test setup method"""
        _reset_background_service_manager_container()
        with patch("zservices.services.background_service_manager.get_config", return_value={}):
            self._configured_manager = BackgroundServiceManager()
        configure_background_service_manager(lambda: self._configured_manager)

    def teardown_method(self):
        """Test teardown method"""
        self._configured_manager.shutdown()
        _reset_background_service_manager_container()

    def test_get_service_manager_returns_process_singleton(self):
        """Test process singleton access through public getter."""
        with patch("zservices.services.background_service_manager.get_config"):
            manager1 = get_service_manager()
            manager2 = get_service_manager()

            # Verify same instance
            assert manager1 is manager2
            assert id(manager1) == id(manager2)

    def test_get_service_manager_thread_safe_singleton(self):
        """Test thread-safe process singleton access."""
        instances = []

        def create_instance():
            with patch("zservices.services.background_service_manager.get_config"):
                instances.append(get_service_manager())

        # Create multiple threads to create instances simultaneously
        threads = []
        for _ in range(5):
            thread = threading.Thread(target=create_instance)
            threads.append(thread)
            thread.start()

        # Wait for all threads to complete
        for thread in threads:
            thread.join()

        # Verify all instances are the same instance
        first_instance = instances[0]
        for instance in instances[1:]:
            assert instance is first_instance

    def test_resolve_background_service_manager_prefers_explicit_manager(self):
        """Explicit manager injection should not touch the process singleton."""
        with patch("zservices.services.background_service_manager.get_config"):
            explicit = BackgroundServiceManager()

        try:
            assert resolve_background_service_manager(explicit) is explicit
        finally:
            explicit.shutdown()

    def test_resolve_background_service_manager_prefers_owner_manager(self):
        """Owner-held manager injection should be preferred over container fallback."""
        with patch("zservices.services.background_service_manager.get_config"):
            explicit = BackgroundServiceManager()

        owner = type("Owner", (), {"background_service_manager": explicit})()
        try:
            assert resolve_background_service_manager(owner=owner) is explicit
        finally:
            explicit.shutdown()

    @patch("zservices.services.background_service_manager.get_config")
    def test_initialization_with_default_config(self, mock_get_config):
        """Test initialization with default configuration"""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_register_default_services") as mock_register:
            with patch.object(BackgroundServiceManager, "_start_monitor") as mock_start_monitor:
                manager = BackgroundServiceManager()

                # Verify default services are registered
                mock_register.assert_called_once()
                mock_start_monitor.assert_called_once()
                assert hasattr(manager, "_services")
                assert hasattr(manager, "_monitor_thread")

    def test_service_config_creation(self):
        """Test service configuration creation"""
        config = ServiceConfig(
            service_id="test_service",
            service_type=ServiceType.DATA_UPDATE_SCHEDULER,
            display_name="Test Service",
            description="Test service description",
            auto_start=True,
            restart_policy=RestartPolicy.UNLESS_STOPPED,
            max_restart_attempts=3,
            restart_delay=10,
            health_check_interval=60,
        )

        assert config.service_id == "test_service"
        assert config.service_type == ServiceType.DATA_UPDATE_SCHEDULER
        assert config.auto_start is True
        assert config.restart_policy == RestartPolicy.UNLESS_STOPPED

    def test_service_info_creation(self):
        """Test service information creation"""
        config = ServiceConfig(
            service_id="test_service",
            service_type=ServiceType.DATA_UPDATE_SCHEDULER,
            display_name="Test Service",
        )

        service_info = ServiceInfo(config)

        assert service_info.config == config
        assert service_info.status == ServiceLifecycleState.STOPPED
        assert service_info.pid is None
        assert service_info.restart_count == 0

    @patch("zservices.services.background_service_manager.get_config")
    def test_register_service(self, mock_get_config):
        """Test service registration"""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            config = ServiceConfig(
                service_id="test_service",
                service_type=ServiceType.DATA_UPDATE_SCHEDULER,
                display_name="Test Service",
            )

            manager.register_service(config)

            # Verify service is registered
            assert "test_service" in manager._services
            assert manager._services["test_service"].config == config

    @patch("zservices.services.background_service_manager.get_config")
    def test_start_service_success(self, mock_get_config):
        """Test successful service startup"""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            # Register test service
            config = ServiceConfig(
                service_id="test_service",
                service_type=ServiceType.DATA_UPDATE_SCHEDULER,
                display_name="Test Service",
            )
            manager.register_service(config)

            # Mock service instance creation
            mock_service = Mock()
            with patch.object(manager, "_create_service_instance", return_value=mock_service):
                with patch.object(manager, "_run_service"):
                    # Mock service status change to RUNNING
                    def mock_status_change(*args):
                        manager._services["test_service"].status = ServiceLifecycleState.RUNNING

                    with patch("time.sleep", side_effect=mock_status_change):
                        result = manager.start_service("test_service")

                        # Verify startup success
                        assert result is True
                        service_info = manager._services["test_service"]
                        assert service_info._service_instance == mock_service

    @patch("zservices.services.background_service_manager.get_config")
    def test_start_service_not_exists(self, mock_get_config):
        """Test starting non-existent service"""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            result = manager.start_service("non_existent_service")

            # Verify startup failure
            assert result is False

    @patch("zservices.services.background_service_manager.get_config")
    def test_start_service_already_running(self, mock_get_config):
        """Test starting already running service"""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            # Register and set service to running status
            config = ServiceConfig(
                service_id="test_service",
                service_type=ServiceType.DATA_UPDATE_SCHEDULER,
                display_name="Test Service",
            )
            manager.register_service(config)
            manager._services["test_service"].status = ServiceLifecycleState.RUNNING

            result = manager.start_service("test_service")

            # Verify return True (already running)
            assert result is True

    @patch("zservices.services.background_service_manager.get_config")
    def test_start_service_dependency_missing(self, mock_get_config):
        """依赖未注册时应阻止启动"""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            cfg = ServiceConfig(
                service_id="main",
                service_type=ServiceType.DATA_UPDATE_SCHEDULER,
                display_name="Main",
                dependencies=["dep_missing"],
            )
            manager.register_service(cfg)

            result = manager.start_service("main")

            assert result is False
            assert manager._services["main"].status == ServiceLifecycleState.STOPPED

    @patch("zservices.services.background_service_manager.get_config")
    def test_start_service_dependency_not_running(self, mock_get_config):
        """依赖已注册但未运行时返回 False"""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            dep_cfg = ServiceConfig(
                service_id="dep",
                service_type=ServiceType.DATA_UPDATE_SCHEDULER,
                display_name="Dep",
            )
            main_cfg = ServiceConfig(
                service_id="main",
                service_type=ServiceType.DATA_UPDATE_SCHEDULER,
                display_name="Main",
                dependencies=["dep"],
            )
            manager.register_service(dep_cfg)
            manager.register_service(main_cfg)

            # 依赖保持 STOPPED
            result = manager.start_service("main")

            assert result is False
            assert manager._services["main"].status == ServiceLifecycleState.STOPPED

    @patch("zservices.services.background_service_manager.get_config")
    def test_stop_service_success(self, mock_get_config):
        """Test successful service stop"""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            # Register and set service to running status
            config = ServiceConfig(
                service_id="test_service",
                service_type=ServiceType.DATA_UPDATE_SCHEDULER,
                display_name="Test Service",
            )
            manager.register_service(config)
            service_info = manager._services["test_service"]
            service_info.status = ServiceLifecycleState.RUNNING
            service_info._service_instance = Mock()
            service_info._thread = Mock()

            result = manager.stop_service("test_service")

            # Verify stop success
            assert result is True
            assert service_info.status == ServiceLifecycleState.STOPPED

    @patch("zservices.services.background_service_manager.get_config")
    def test_get_service_status(self, mock_get_config):
        """Test getting service status"""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            # Register test service
            config = ServiceConfig(
                service_id="test_service",
                service_type=ServiceType.DATA_UPDATE_SCHEDULER,
                display_name="Test Service",
            )
            manager.register_service(config)

            status = manager.get_service_status("test_service")

            # Verify status information
            assert status is not None
            assert "service_id" in status
            assert "status" in status
            assert status["service_id"] == "test_service"

    @patch("zservices.services.background_service_manager.get_config")
    def test_get_service_status_not_exists(self, mock_get_config):
        """Test getting non-existent service status"""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            status = manager.get_service_status("non_existent_service")

            # Verify return None
            assert status is None

    @patch("zservices.services.background_service_manager.get_config")
    def test_get_all_services_status(self, mock_get_config):
        """Test getting all services status"""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            # Register multiple test services
            for i in range(3):
                config = ServiceConfig(
                    service_id=f"test_service_{i}",
                    service_type=ServiceType.DATA_UPDATE_SCHEDULER,
                    display_name=f"Test Service{i}",
                )
                manager.register_service(config)

            all_status = manager.get_all_services_status()

            # Verify return all services status
            assert len(all_status) >= 3  # May contain default service
            for i in range(3):
                assert f"test_service_{i}" in all_status

    @patch("zservices.services.background_service_manager.get_config")
    def test_restart_service(self, mock_get_config):
        """Test restart service"""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            # Register test service
            config = ServiceConfig(
                service_id="test_service",
                service_type=ServiceType.DATA_UPDATE_SCHEDULER,
                display_name="Test Service",
            )
            manager.register_service(config)

            with patch.object(manager, "stop_service", return_value=True) as mock_stop:
                with patch.object(manager, "start_service", return_value=True) as mock_start:
                    result = manager.restart_service("test_service")

                    # Verify restart success
                    assert result is True
                    mock_stop.assert_called_once_with("test_service")
                    mock_start.assert_called_once_with("test_service")

    @patch("zservices.services.background_service_manager.get_config")
    def test_start_all_auto_services(self, mock_get_config):
        """Test start all auto services"""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            # Register auto service and manual service
            auto_config = ServiceConfig(
                service_id="auto_service",
                service_type=ServiceType.DATA_UPDATE_SCHEDULER,
                display_name="Auto Service",
                auto_start=True,
            )
            manual_config = ServiceConfig(
                service_id="manual_service",
                service_type=ServiceType.TRAINING_SCHEDULER,
                display_name="Manual Service",
                auto_start=False,
            )

            manager.register_service(auto_config)
            manager.register_service(manual_config)

            with patch.object(manager, "start_service", return_value=True):
                results = manager.start_all_auto_services()

                # Verify only auto services are started
                assert "auto_service" in results
                assert results["auto_service"] is True

    @patch("zservices.services.background_service_manager.get_config")
    def test_stop_all_services(self, mock_get_config):
        """Test stop all services"""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            # Register test service
            config = ServiceConfig(
                service_id="test_service",
                service_type=ServiceType.DATA_UPDATE_SCHEDULER,
                display_name="Test Service",
            )
            manager.register_service(config)

            with patch.object(manager, "stop_service", return_value=True):
                results = manager.stop_all_services()

                # Verify all services are stopped
                assert "test_service" in results
                assert results["test_service"] is True

    @patch("zservices.services.background_service_manager.get_config")
    def test_service_dependency_check(self, mock_get_config):
        """Test service dependency check"""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            # Register dependency service
            dep_config = ServiceConfig(
                service_id="dependency_service",
                service_type=ServiceType.DATA_UPDATE_SCHEDULER,
                display_name="Dependency Service",
            )
            main_config = ServiceConfig(
                service_id="main_service",
                service_type=ServiceType.TRAINING_SCHEDULER,
                display_name="Main Service",
                dependencies=["dependency_service"],
            )

            manager.register_service(dep_config)
            manager.register_service(main_config)

            # Try to start main service (dependency service not started)
            result = manager.start_service("main_service")

            # Verify start failure (dependency not met)
            assert result is False

    def test_service_status_enum(self):
        """Test service status enum"""
        assert ServiceLifecycleState.STOPPED.value == "stopped"
        assert ServiceLifecycleState.STARTING.value == "starting"
        assert ServiceLifecycleState.RUNNING.value == "running"
        assert ServiceLifecycleState.STOPPING.value == "stopping"
        assert ServiceLifecycleState.ERROR.value == "error"

    def test_service_type_enum(self):
        """Test service type enum"""
        assert ServiceType.DATA_UPDATE_SCHEDULER.value == "data_update_scheduler"
        assert ServiceType.TRAINING_SCHEDULER.value == "training_scheduler"
        assert ServiceType.SYSTEM_MONITOR.value == "system_monitor"

    def test_restart_policy_enum(self):
        """Test restart policy enum"""
        assert RestartPolicy.NEVER.value == "never"
        assert RestartPolicy.ON_FAILURE.value == "on_failure"
        assert RestartPolicy.UNLESS_STOPPED.value == "unless_stopped"
        assert RestartPolicy.ALWAYS.value == "always"

    @patch("zservices.services.background_service_manager.get_config")
    def test_register_default_services_supports_canonical_background_services_shape(
        self, mock_get_config
    ):
        """正式 SSOT `background_services` 结构应能被正确归一化注册。"""
        mock_get_config.return_value = {
            "auto_start": ["data_scheduler"],
            "restart_policy": "on_failure",
            "health_check_interval": 30,
            "services": {
                "data_scheduler": {
                    "name": "数据更新调度器",
                    "description": "定期更新股票数据",
                    "type": "scheduler",
                    "max_restart_attempts": 5,
                    "health_check_timeout": 10,
                },
                "training_scheduler": {
                    "name": "模型训练调度器",
                    "description": "定期训练模型",
                    "type": "scheduler",
                    "max_restart_attempts": 3,
                    "health_check_timeout": 15,
                },
                "catalog_refresh_service": {
                    "name": "数据目录刷新服务",
                    "description": "自动同步元数据",
                    "type": "catalog_refresh",
                    "max_restart_attempts": 5,
                    "health_check_timeout": 20,
                },
            },
        }

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

        assert "data_scheduler" in manager._services
        assert "training_scheduler" in manager._services
        assert "catalog_refresh_service" in manager._services

        data_scheduler = manager._services["data_scheduler"].config
        training_scheduler = manager._services["training_scheduler"].config
        catalog_refresh = manager._services["catalog_refresh_service"].config

        assert data_scheduler.service_type == ServiceType.DATA_UPDATE_SCHEDULER
        assert data_scheduler.auto_start is True
        assert data_scheduler.timeout == 10
        assert data_scheduler.restart_policy == RestartPolicy.ON_FAILURE

        assert training_scheduler.service_type == ServiceType.TRAINING_SCHEDULER
        assert training_scheduler.auto_start is False
        assert training_scheduler.timeout == 15

        assert catalog_refresh.service_type == ServiceType.MONITORING_SERVICE
        assert catalog_refresh.display_name == "数据目录刷新服务"
        assert catalog_refresh.timeout == 20
