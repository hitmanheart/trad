#!/usr/bin/env python3
"""
遗留服务适配器单元测试

测试遗留服务适配器的功能，确保向后兼容性正常工作。

测试范围：
1. LegacyServiceAdapter 基础功能
2. UIServiceRegistryAdapter 适配功能
3. 状态转换和映射
4. 错误处理和异常情况
"""

from unittest.mock import Mock

import pytest

from config.unified_config import UnifiedConfigManager
from core.governance.adapters.legacy_service_adapter import (
    LegacyServiceAdapter,
    ServiceStatus,
    UIServiceRegistryAdapter,
)
from core.services.background_service_manager import (
    BackgroundServiceManager,
    ServiceConfig,
    ServiceInfo,
    ServiceType,
)
from ui.base.ui_base import ServiceRegistry


class TestLegacyServiceAdapter:
    """
    遗留服务适配器测试类
    """

    @pytest.fixture
    def mock_service_manager(self):
        """模拟后台服务管理器"""
        manager = Mock(spec=BackgroundServiceManager)
        service_config = ServiceConfig(
            service_id="test_service",
            service_type=ServiceType.DATA_UPDATE_SCHEDULER,
            display_name="Test Service",
        )
        service_info = ServiceInfo(service_config)
        service_info.status = ServiceStatus.RUNNING
        manager.get_service_status.return_value = service_info
        manager.start_service.return_value = True
        manager.stop_service.return_value = True
        manager.restart_service.return_value = True
        return manager

    @pytest.fixture
    def config_manager(self):
        """配置管理器fixture"""
        return UnifiedConfigManager()

    @pytest.fixture
    def legacy_adapter(self, mock_service_manager, config_manager):
        """遗留服务适配器fixture"""
        adapter = LegacyServiceAdapter(
            service_name="test_legacy_service",
            legacy_service_manager=mock_service_manager,
            config_manager=config_manager,
        )
        yield adapter
        adapter.shutdown()

    def test_adapter_initialization(self, legacy_adapter, mock_service_manager):
        """
        测试适配器初始化
        """
        assert legacy_adapter.service_name == "test_legacy_service"
        assert legacy_adapter.legacy_service_manager is mock_service_manager
        assert legacy_adapter.config_manager is not None
        assert legacy_adapter._stop_event is not None
        assert legacy_adapter._monitor_thread is None

    def test_adapter_initialize(self, legacy_adapter):
        """
        测试适配器初始化方法
        """
        result = legacy_adapter.initialize()
        assert result is True
        assert legacy_adapter._initialized is True

    def test_adapter_start(self, legacy_adapter, mock_service_manager):
        """
        测试适配器启动
        """
        # 先初始化
        legacy_adapter.initialize()

        # 启动服务
        result = legacy_adapter.start()
        assert result is True
        assert legacy_adapter._running is True

        # 验证调用了底层服务管理器
        mock_service_manager.start_service.assert_called_once_with("test_legacy_service")

        # 验证监控线程启动
        assert legacy_adapter._monitor_thread is not None
        assert legacy_adapter._monitor_thread.is_alive()

    def test_adapter_stop(self, legacy_adapter, mock_service_manager):
        """
        测试适配器停止
        """
        # 先初始化和启动
        legacy_adapter.initialize()
        legacy_adapter.start()

        # 停止服务
        result = legacy_adapter.stop()
        assert result is True
        assert legacy_adapter._running is False

        # 验证调用了底层服务管理器
        mock_service_manager.stop_service.assert_called_once_with("test_legacy_service")

        # 等待监控线程结束
        if legacy_adapter._monitor_thread:
            legacy_adapter._monitor_thread.join(timeout=1)
            assert not legacy_adapter._monitor_thread.is_alive()

    def test_adapter_restart(self, legacy_adapter, mock_service_manager):
        """
        测试适配器重启
        """
        # 先初始化和启动
        legacy_adapter.initialize()
        legacy_adapter.start()

        # 重启服务
        result = legacy_adapter.restart()
        assert result is True

        # 验证调用了底层服务管理器
        mock_service_manager.restart_service.assert_called_once_with("test_legacy_service")

    def test_get_health_status(self, legacy_adapter, mock_service_manager):
        """
        测试获取健康状态
        """
        # 初始化和启动
        legacy_adapter.initialize()
        legacy_adapter.start()

        # 获取健康状态
        health_status = legacy_adapter.get_health_status()

        assert health_status is not None
        assert hasattr(health_status, "is_healthy")
        assert hasattr(health_status, "status")
        assert hasattr(health_status, "last_check_time")

        # 验证调用了底层服务管理器
        mock_service_manager.get_service_status.assert_called_with("test_legacy_service")

    def test_status_conversion(self, legacy_adapter):
        """
        测试状态转换
        """
        # 测试各种状态转换
        test_cases = [
            (ServiceStatus.RUNNING, True, "running"),
            (ServiceStatus.STOPPED, False, "stopped"),
            (ServiceStatus.STARTING, False, "starting"),
            (ServiceStatus.STOPPING, False, "stopping"),
            (ServiceStatus.ERROR, False, "error"),
        ]

        for legacy_status, expected_healthy, expected_status in test_cases:
            is_healthy, status = legacy_adapter._convert_legacy_status(legacy_status)
            assert is_healthy == expected_healthy
            assert status == expected_status

    def test_error_handling(self, legacy_adapter, mock_service_manager):
        """
        测试错误处理
        """
        # 模拟底层服务管理器抛出异常
        mock_service_manager.start_service.side_effect = Exception("Service start failed")

        # 初始化
        legacy_adapter.initialize()

        # 启动应该处理异常并返回False
        result = legacy_adapter.start()
        assert result is False
        assert legacy_adapter._running is False

    def test_shutdown(self, legacy_adapter):
        """
        测试关闭适配器
        """
        # 初始化和启动
        legacy_adapter.initialize()
        legacy_adapter.start()

        # 关闭
        legacy_adapter.shutdown()

        assert legacy_adapter._running is False
        assert legacy_adapter._stop_event.is_set()

        # 监控线程应该结束
        if legacy_adapter._monitor_thread:
            legacy_adapter._monitor_thread.join(timeout=1)
            assert not legacy_adapter._monitor_thread.is_alive()


class TestUIServiceRegistryAdapter:
    """
    UI服务注册表适配器测试类
    """

    @pytest.fixture
    def mock_ui_registry(self):
        """模拟UI服务注册表"""
        registry = Mock(spec=ServiceRegistry)
        registry.register_service.return_value = None
        registry.get_service.return_value = Mock()
        registry.is_service_available.return_value = True
        registry.get_all_services.return_value = {"test_service": Mock()}
        return registry

    @pytest.fixture
    def config_manager(self):
        """配置管理器fixture"""
        return UnifiedConfigManager()

    @pytest.fixture
    def ui_adapter(self, mock_ui_registry, config_manager):
        """UI适配器fixture"""
        adapter = UIServiceRegistryAdapter(
            service_name="test_ui_service",
            ui_service_registry=mock_ui_registry,
            config_manager=config_manager,
        )
        yield adapter
        adapter.shutdown()

    def test_ui_adapter_initialization(self, ui_adapter, mock_ui_registry):
        """
        测试UI适配器初始化
        """
        assert ui_adapter.service_name == "test_ui_service"
        assert ui_adapter.ui_service_registry is mock_ui_registry
        assert ui_adapter.config_manager is not None

    def test_ui_adapter_initialize(self, ui_adapter, mock_ui_registry):
        """
        测试UI适配器初始化方法
        """
        result = ui_adapter.initialize()
        assert result is True
        assert ui_adapter._initialized is True

        # 验证服务已注册到UI注册表
        mock_ui_registry.register_service.assert_called_once()

    def test_ui_adapter_start(self, ui_adapter):
        """
        测试UI适配器启动
        """
        # 先初始化
        ui_adapter.initialize()

        # 启动服务
        result = ui_adapter.start()
        assert result is True
        assert ui_adapter._running is True

    def test_ui_adapter_stop(self, ui_adapter):
        """
        测试UI适配器停止
        """
        # 先初始化和启动
        ui_adapter.initialize()
        ui_adapter.start()

        # 停止服务
        result = ui_adapter.stop()
        assert result is True
        assert ui_adapter._running is False

    def test_ui_adapter_health_status(self, ui_adapter, mock_ui_registry):
        """
        测试UI适配器健康状态
        """
        # 初始化和启动
        ui_adapter.initialize()
        ui_adapter.start()

        # 获取健康状态
        health_status = ui_adapter.get_health_status()

        assert health_status is not None
        assert hasattr(health_status, "is_healthy")
        assert hasattr(health_status, "status")
        assert health_status.is_healthy is True
        assert health_status.status == "running"

        # 验证调用了UI注册表
        mock_ui_registry.is_service_available.assert_called_with("test_ui_service")

    def test_ui_adapter_service_unavailable(self, ui_adapter, mock_ui_registry):
        """
        测试UI服务不可用的情况
        """
        # 模拟服务不可用
        mock_ui_registry.is_service_available.return_value = False

        # 初始化和启动
        ui_adapter.initialize()
        ui_adapter.start()

        # 获取健康状态
        health_status = ui_adapter.get_health_status()

        assert health_status is not None
        assert health_status.is_healthy is False
        assert health_status.status == "unavailable"

    def test_ui_adapter_error_handling(self, ui_adapter, mock_ui_registry):
        """
        测试UI适配器错误处理
        """
        # 模拟UI注册表抛出异常
        mock_ui_registry.register_service.side_effect = Exception("Registration failed")

        # 初始化应该处理异常并返回False
        result = ui_adapter.initialize()
        assert result is False
        assert ui_adapter._initialized is False


if __name__ == "__main__":
    # 运行测试
    pytest.main([__file__, "-v"])
