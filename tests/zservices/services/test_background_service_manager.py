#!/usr/bin/env python3
"""
后台服务管理器测�?
测试BackgroundServiceManager的核心功�?
1. 单例模式实现
2. 服务注册和配置管�?3. 服务生命周期控制(启动、停止、重�?
4. 服务状态监控和健康检�?5. 服务依赖管理
6. 自动重启和故障恢�?"""

import threading
from unittest.mock import Mock, patch

from zservices.services.background_service_manager import (
    BackgroundServiceManager,
    RestartPolicy,
    ServiceConfig,
    ServiceInfo,
    ServiceStatus,
    ServiceType,
)


class TestBackgroundServiceManager:
    """后台服务管理器测试类"""

    def setup_method(self):
        """测试前置设置"""
        # 重置单例实例
        BackgroundServiceManager._instance = None

    def teardown_method(self):
        """测试后置清理"""
        # 重置单例实例
        BackgroundServiceManager._instance = None

    def test_singleton_pattern(self):
        """测试单例模式实现"""
        with patch("zservices.services.background_service_manager.get_config"):
            manager1 = BackgroundServiceManager()
            manager2 = BackgroundServiceManager()

            # 验证是同一个实�?            assert manager1 is manager2
            assert id(manager1) == id(manager2)

    def test_thread_safe_singleton(self):
        """测试线程安全的单例实�?""
        instances = []

        def create_instance():
            with patch("zservices.services.background_service_manager.get_config"):
                instances.append(BackgroundServiceManager())

        # 创建多个线程同时创建实例
        threads = []
        for _ in range(5):
            thread = threading.Thread(target=create_instance)
            threads.append(thread)
            thread.start()

        # 等待所有线程完�?        for thread in threads:
            thread.join()

        # 验证所有实例都是同一�?        first_instance = instances[0]
        for instance in instances[1:]:
            assert instance is first_instance

    @patch("zservices.services.background_service_manager.get_config")
    def test_initialization_with_default_config(self, mock_get_config):
        """测试使用默认配置初始�?""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_register_default_services") as mock_register:
            with patch.object(BackgroundServiceManager, "_start_monitor") as mock_start_monitor:
                manager = BackgroundServiceManager()

                # 验证默认服务被注�?                mock_register.assert_called_once()
                mock_start_monitor.assert_called_once()
                assert hasattr(manager, "_services")
                assert hasattr(manager, "_monitor_thread")

    def test_service_config_creation(self):
        """测试服务配置创建"""
        config = ServiceConfig(
            service_id="test_service",
            service_type=ServiceType.DATA_UPDATE_SCHEDULER,
            display_name="测试服务",
            description="测试服务描述",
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
        """测试服务信息创建"""
        config = ServiceConfig(
            service_id="test_service",
            service_type=ServiceType.DATA_UPDATE_SCHEDULER,
            display_name="测试服务",
        )

        service_info = ServiceInfo(config)

        assert service_info.config == config
        assert service_info.status == ServiceStatus.STOPPED
        assert service_info.pid is None
        assert service_info.restart_count == 0

    @patch("zservices.services.background_service_manager.get_config")
    def test_register_service(self, mock_get_config):
        """测试服务注册"""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            config = ServiceConfig(
                service_id="test_service",
                service_type=ServiceType.DATA_UPDATE_SCHEDULER,
                display_name="测试服务",
            )

            manager.register_service(config)

            # 验证服务被注�?            assert "test_service" in manager._services
            assert manager._services["test_service"].config == config

    @patch("zservices.services.background_service_manager.get_config")
    def test_start_service_success(self, mock_get_config):
        """测试成功启动服务"""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            # 注册测试服务
            config = ServiceConfig(
                service_id="test_service",
                service_type=ServiceType.DATA_UPDATE_SCHEDULER,
                display_name="测试服务",
            )
            manager.register_service(config)

            # Mock服务实例创建
            mock_service = Mock()
            with patch.object(manager, "_create_service_instance", return_value=mock_service):
                with patch.object(manager, "_run_service"):
                    # Mock服务状态变化为RUNNING
                    def mock_status_change(*args):
                        manager._services["test_service"].status = ServiceStatus.RUNNING

                    with patch("time.sleep", side_effect=mock_status_change):
                        result = manager.start_service("test_service")

                        # 验证启动成功
                        assert result is True
                        service_info = manager._services["test_service"]
                        assert service_info._service_instance == mock_service

    @patch("zservices.services.background_service_manager.get_config")
    def test_start_service_not_exists(self, mock_get_config):
        """测试启动不存在的服务"""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            result = manager.start_service("non_existent_service")

            # 验证启动失败
            assert result is False

    @patch("zservices.services.background_service_manager.get_config")
    def test_start_service_already_running(self, mock_get_config):
        """测试启动已运行的服务"""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            # 注册并设置服务为运行状�?            config = ServiceConfig(
                service_id="test_service",
                service_type=ServiceType.DATA_UPDATE_SCHEDULER,
                display_name="测试服务",
            )
            manager.register_service(config)
            manager._services["test_service"].status = ServiceStatus.RUNNING

            result = manager.start_service("test_service")

            # 验证返回True(已运�?
            assert result is True

    @patch("zservices.services.background_service_manager.get_config")
    def test_stop_service_success(self, mock_get_config):
        """测试成功停止服务"""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            # 注册并设置服务为运行状�?            config = ServiceConfig(
                service_id="test_service",
                service_type=ServiceType.DATA_UPDATE_SCHEDULER,
                display_name="测试服务",
            )
            manager.register_service(config)
            service_info = manager._services["test_service"]
            service_info.status = ServiceStatus.RUNNING
            service_info._service_instance = Mock()
            service_info._thread = Mock()

            result = manager.stop_service("test_service")

            # 验证停止成功
            assert result is True
            assert service_info.status == ServiceStatus.STOPPED

    @patch("zservices.services.background_service_manager.get_config")
    def test_get_service_status(self, mock_get_config):
        """测试获取服务状�?""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            # 注册测试服务
            config = ServiceConfig(
                service_id="test_service",
                service_type=ServiceType.DATA_UPDATE_SCHEDULER,
                display_name="测试服务",
            )
            manager.register_service(config)

            status = manager.get_service_status("test_service")

            # 验证状态信�?            assert status is not None
            assert "service_id" in status
            assert "status" in status
            assert status["service_id"] == "test_service"

    @patch("zservices.services.background_service_manager.get_config")
    def test_get_service_status_not_exists(self, mock_get_config):
        """测试获取不存在服务的状�?""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            status = manager.get_service_status("non_existent_service")

            # 验证返回None
            assert status is None

    @patch("zservices.services.background_service_manager.get_config")
    def test_get_all_services_status(self, mock_get_config):
        """测试获取所有服务状�?""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            # 注册多个测试服务
            for i in range(3):
                config = ServiceConfig(
                    service_id=f"test_service_{i}",
                    service_type=ServiceType.DATA_UPDATE_SCHEDULER,
                    display_name=f"测试服务{i}",
                )
                manager.register_service(config)

            all_status = manager.get_all_services_status()

            # 验证返回所有服务状�?            assert len(all_status) >= 3  # 可能包含默认服务
            for i in range(3):
                assert f"test_service_{i}" in all_status

    @patch("zservices.services.background_service_manager.get_config")
    def test_restart_service(self, mock_get_config):
        """测试重启服务"""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            # 注册测试服务
            config = ServiceConfig(
                service_id="test_service",
                service_type=ServiceType.DATA_UPDATE_SCHEDULER,
                display_name="测试服务",
            )
            manager.register_service(config)

            with patch.object(manager, "stop_service", return_value=True) as mock_stop:
                with patch.object(manager, "start_service", return_value=True) as mock_start:
                    result = manager.restart_service("test_service")

                    # 验证重启成功
                    assert result is True
                    mock_stop.assert_called_once_with("test_service")
                    mock_start.assert_called_once_with("test_service")

    @patch("zservices.services.background_service_manager.get_config")
    def test_start_all_auto_services(self, mock_get_config):
        """测试启动所有自动启动服�?""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            # 注册自动启动和非自动启动服务
            auto_config = ServiceConfig(
                service_id="auto_service",
                service_type=ServiceType.DATA_UPDATE_SCHEDULER,
                display_name="自动服务",
                auto_start=True,
            )
            manual_config = ServiceConfig(
                service_id="manual_service",
                service_type=ServiceType.TRAINING_SCHEDULER,
                display_name="手动服务",
                auto_start=False,
            )

            manager.register_service(auto_config)
            manager.register_service(manual_config)

            with patch.object(manager, "start_service", return_value=True):
                results = manager.start_all_auto_services()

                # 验证只启动自动启动服�?                assert "auto_service" in results
                assert results["auto_service"] is True

    @patch("zservices.services.background_service_manager.get_config")
    def test_stop_all_services(self, mock_get_config):
        """测试停止所有服�?""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            # 注册测试服务
            config = ServiceConfig(
                service_id="test_service",
                service_type=ServiceType.DATA_UPDATE_SCHEDULER,
                display_name="测试服务",
            )
            manager.register_service(config)

            with patch.object(manager, "stop_service", return_value=True):
                results = manager.stop_all_services()

                # 验证所有服务被停止
                assert "test_service" in results
                assert results["test_service"] is True

    @patch("zservices.services.background_service_manager.get_config")
    def test_service_dependency_check(self, mock_get_config):
        """测试服务依赖检�?""
        mock_get_config.return_value = {}

        with patch.object(BackgroundServiceManager, "_start_monitor"):
            manager = BackgroundServiceManager()

            # 注册依赖服务
            dep_config = ServiceConfig(
                service_id="dependency_service",
                service_type=ServiceType.DATA_UPDATE_SCHEDULER,
                display_name="依赖服务",
            )
            main_config = ServiceConfig(
                service_id="main_service",
                service_type=ServiceType.TRAINING_SCHEDULER,
                display_name="主服�?,
                dependencies=["dependency_service"],
            )

            manager.register_service(dep_config)
            manager.register_service(main_config)

            # 尝试启动主服�?依赖服务未启�?
            result = manager.start_service("main_service")

            # 验证启动失败(依赖未满�?
            assert result is False

    def test_service_status_enum(self):
        """测试服务状态枚�?""
        assert ServiceStatus.STOPPED.value == "stopped"
        assert ServiceStatus.STARTING.value == "starting"
        assert ServiceStatus.RUNNING.value == "running"
        assert ServiceStatus.STOPPING.value == "stopping"
        assert ServiceStatus.ERROR.value == "error"

    def test_service_type_enum(self):
        """测试服务类型枚举"""
        assert ServiceType.DATA_UPDATE_SCHEDULER.value == "data_update_scheduler"
        assert ServiceType.TRAINING_SCHEDULER.value == "training_scheduler"
        assert ServiceType.SYSTEM_MONITOR.value == "system_monitor"

    def test_restart_policy_enum(self):
        """测试重启策略枚举"""
        assert RestartPolicy.NEVER.value == "never"
        assert RestartPolicy.ON_FAILURE.value == "on_failure"
        assert RestartPolicy.UNLESS_STOPPED.value == "unless_stopped"
        assert RestartPolicy.ALWAYS.value == "always"
