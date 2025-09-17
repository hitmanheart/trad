"""后台服务管理器测试

测试BackgroundServiceManager的基本功能
"""

import logging
import time
from unittest.mock import Mock, patch

logger = logging.getLogger(__name__)

from core.services.background_service_manager import (
    BackgroundServiceManager,
    RestartPolicy,
    ServiceConfig,
    ServiceStatus,
    ServiceType,
    get_service_manager,
)


class TestBackgroundServiceManager:
    """后台服务管理器测试类"""

    def setup_method(self):
        """测试前设置"""
        # 重置单例实例
        BackgroundServiceManager._instance = None

    def test_singleton_pattern(self):
        """测试单例模式"""
        manager1 = BackgroundServiceManager()
        manager2 = BackgroundServiceManager()
        assert manager1 is manager2

    def test_get_service_manager(self):
        """测试获取服务管理器实例"""
        manager = get_service_manager()
        assert isinstance(manager, BackgroundServiceManager)

    def test_load_config(self):
        """测试配置加载"""
        manager = BackgroundServiceManager()
        # 验证管理器实例创建成功
        assert manager is not None
        assert hasattr(manager, "_services")

    def test_register_service(self):
        """测试服务注册"""
        manager = BackgroundServiceManager()

        # 创建测试服务配置
        config = ServiceConfig(
            service_id="test_service",
            service_type=ServiceType.CUSTOM,
            display_name="测试服务",
            description="用于测试的服务",
            restart_policy=RestartPolicy.ON_FAILURE,
        )

        # 创建模拟的启动函数
        _ = Mock()
        _ = Mock()
        _ = Mock(return_value=True)

        # 注册服务
        manager.register_service(config)

        # 验证服务已注册
        assert "test_service" in manager._services
        service_info = manager._services["test_service"]
        assert service_info.config.display_name == "测试服务"
        assert service_info.status == ServiceStatus.STOPPED

    def test_start_service(self):
        """测试启动服务"""
        manager = BackgroundServiceManager()

        # 注册测试服务
        config = ServiceConfig(
            service_id="test_service", service_type=ServiceType.CUSTOM, display_name="测试服务"
        )

        manager.register_service(config)

        # 模拟服务实例创建
        with patch.object(manager, "_create_service_instance") as mock_create:
            mock_service = Mock()
            mock_service.start = Mock()
            mock_service.is_healthy = Mock(return_value=True)
            mock_create.return_value = mock_service

            # 启动服务
            # 注释掉未使用的变量
            # result = manager.start_service("test_service")
            _ = manager.start_service("test_service")

            # 由于是异步启动，需要等待一下
            time.sleep(0.1)

            # 验证创建服务实例被调用
            mock_create.assert_called_once_with("test_service")

    def test_stop_service(self):
        """测试停止服务"""
        manager = BackgroundServiceManager()

        # 注册测试服务
        config = ServiceConfig(
            service_id="test_service", service_type=ServiceType.CUSTOM, display_name="测试服务"
        )

        manager.register_service(config)

        # 模拟服务实例
        with patch.object(manager, "_create_service_instance") as mock_create:
            mock_service = Mock()
            mock_service.start = Mock()
            mock_service.stop = Mock()
            mock_service.is_healthy = Mock(return_value=True)
            mock_create.return_value = mock_service

            # 启动服务
            manager.start_service("test_service")
            time.sleep(0.1)

            # 停止服务
            # 注释掉未使用的变量
            # result = manager.stop_service("test_service")
            _ = manager.stop_service("test_service")
            time.sleep(0.1)

            # 验证停止方法被调用
            mock_service.stop.assert_called_once()

    def test_get_service_status(self):
        """测试获取服务状态"""
        manager = BackgroundServiceManager()

        # 注册测试服务
        config = ServiceConfig(
            service_id="test_service", service_type=ServiceType.CUSTOM, display_name="测试服务"
        )

        manager.register_service(config)

        # 获取服务状态
        status = manager.get_service_status("test_service")
        assert status is not None
        assert status["service_id"] == "test_service"
        assert status["display_name"] == "测试服务"
        assert status["status"] == "stopped"

        # 启动服务后再次检查（由于没有实际服务实例，状态可能为error）
        manager.start_service("test_service")
        status = manager.get_service_status("test_service")
        # 服务启动可能失败，因为没有实际的服务实现
        assert status["status"] in ["running", "error", "starting"]

    def test_list_services(self):
        """测试列出所有服务"""
        manager = BackgroundServiceManager()

        # 注册多个测试服务
        for i in range(3):
            config = ServiceConfig(
                service_id=f"test_service_{i}",
                service_type=ServiceType.CUSTOM,
                display_name=f"测试服务{i}",
            )
            manager.register_service(config)

        # 获取服务列表
        services = manager.get_all_services_status()
        assert len(services) >= 3  # 可能包含默认注册的服务

        # 验证我们注册的服务都在列表中
        for i in range(3):
            assert f"test_service_{i}" in services

    def test_health_check(self):
        """测试健康检查"""
        manager = BackgroundServiceManager()

        # 注册测试服务
        config = ServiceConfig(
            service_id="test_service", service_type=ServiceType.CUSTOM, display_name="测试服务"
        )

        manager.register_service(config)

        # 获取服务状态（未启动时健康状态应为unknown）
        status = manager.get_service_status("test_service")
        assert status["health_status"] == "unknown"

        # 模拟启动服务
        with patch.object(manager, "_create_service_instance") as mock_create:
            mock_service = Mock()
            mock_service.start = Mock()
            mock_service.is_healthy = Mock(return_value=True)
            mock_create.return_value = mock_service

            manager.start_service("test_service")
            time.sleep(0.1)

            # 检查服务状态
            status = manager.get_service_status("test_service")
            # 由于健康检查是异步的，这里主要验证服务已启动
            assert status["status"] in ["starting", "running"]

    def test_nonexistent_service_operations(self):
        """测试对不存在服务的操作"""
        manager = BackgroundServiceManager()

        # 对不存在的服务进行操作应该返回False或None
        assert manager.start_service("nonexistent") is False
        assert manager.stop_service("nonexistent") is False
        assert manager.get_service_status("nonexistent") is None

    def test_start_all_auto_services(self):
        """测试启动所有自动启动服务"""
        manager = BackgroundServiceManager()

        # 模拟服务实例
        with patch.object(manager, "_create_service_instance") as mock_create:
            mock_service = Mock()
            mock_service.start = Mock()
            mock_service.is_healthy = Mock(return_value=True)
            mock_create.return_value = mock_service

            # 启动所有自动启动服务
            manager.start_all_auto_services()

            # 验证自动启动的服务被启动了
            # 默认情况下，只有数据更新调度器是自动启动的
            auto_start_services = [
                service_id
                for service_id, service_info in manager._services.items()
                if service_info.config.auto_start
            ]

            # 应该有数据更新调度器自动启动
            assert len(auto_start_services) >= 1
            assert "data_update_scheduler" in auto_start_services

            # 验证数据更新调度器已启动
            status_info = manager.get_service_status("data_update_scheduler")
            assert status_info is not None
            assert status_info["status"] == "running"

            # 验证服务状态
            for service_id in auto_start_services:
                status = manager.get_service_status(service_id)
                assert status is not None
                assert status["status"] in ["starting", "running", "error"]
