"""应用程序启动脚本测试

测试应用程序启动、配置加载、服务初始化及关闭：
- ApplicationBootstrap类的启动和关闭流程
- 配置加载和验证
- 服务初始化和健康检查
- 错误处理和资源清理
"""

import threading
import time
from datetime import datetime
from unittest.mock import Mock, call, patch

import pytest

from core.app_config import reset_app
from core.bootstrap import (
    ApplicationBootstrap,
    get_application_status,
    shutdown_application,
    start_application,
)
from core.enums import HealthStatus
from core.interfaces import ICacheManager, IConfigManager, IDataManager, IIndicatorCalculator


class TestApplicationBootstrap:
    """应用程序启动脚本测试"""

    def setup_method(self):
        """测试前设置"""
        # 重置全局状态
        reset_app()
        self.bootstrap = None

    def teardown_method(self):
        """测试后清理"""
        reset_app()
        # 清理启动实例
        if self.bootstrap and self.bootstrap.is_running:
            self.bootstrap.shutdown()
        reset_app()

    def test_bootstrap_initialization(self):
        """测试启动脚本初始化"""
        self.bootstrap = ApplicationBootstrap()

        # 验证基本属性
        assert self.bootstrap is not None
        assert not self.bootstrap.is_running
        assert self.bootstrap.start_time is None
        assert self.bootstrap.config is None

    @patch("core.bootstrap.initialize_app")
    def test_load_configuration(self, mock_initialize):
        """测试配置加载"""
        self.bootstrap = ApplicationBootstrap()

        # 模拟配置初始化
        mock_config = Mock()
        mock_initialize.return_value = mock_config

        # 加载配置
        self.bootstrap._load_configuration()

        # 验证配置加载
        mock_initialize.assert_called_once()
        assert self.bootstrap.config is not None

    @patch("core.bootstrap.get_app_config")
    def test_initialize_services(self, mock_get_instance):
        """测试服务初始化"""
        self.bootstrap = ApplicationBootstrap()

        # 模拟应用配置实例
        mock_app_config = Mock()
        mock_container = Mock()
        mock_app_config.get_container.return_value = mock_container
        mock_get_instance.return_value = mock_app_config

        # 模拟服务实例
        mock_config_manager = Mock()
        mock_cache_manager = Mock()
        mock_data_manager = Mock()
        mock_indicator_calculator = Mock()

        mock_container.resolve.side_effect = [
            mock_config_manager,
            mock_cache_manager,
            mock_data_manager,
            mock_indicator_calculator,
        ]

        # 初始化服务
        self.bootstrap._initialize_services()

        # 验证服务解析调用
        expected_calls = [
            call(IConfigManager),
            call(ICacheManager),
            call(IDataManager),
            call(IIndicatorCalculator),
        ]
        mock_container.resolve.assert_has_calls(expected_calls)

    @patch("core.bootstrap.get_app_config")
    def test_validate_services(self, mock_get_instance):
        """测试服务验证"""
        self.bootstrap = ApplicationBootstrap()

        # 模拟应用配置和容器
        mock_app_config = Mock()
        mock_container = Mock()
        mock_app_config.get_container.return_value = mock_container
        mock_get_instance.return_value = mock_app_config

        # 模拟服务健康检查
        mock_data_manager = Mock()
        mock_cache_manager = Mock()

        mock_data_manager.health_check.return_value = {
            "healthy": True,
            "message": "数据管理器正常",
            "details": {},
        }

        mock_cache_manager.health_check.return_value = {
            "healthy": True,
            "message": "缓存管理器正常",
            "details": {},
        }

        mock_container.resolve.side_effect = [mock_data_manager, mock_cache_manager]

        # 验证服务
        result = self.bootstrap._validate_services()

        # 验证结果
        assert result is True
        mock_data_manager.health_check.assert_called_once()
        mock_cache_manager.health_check.assert_called_once()

    @patch("core.app_config.get_app_config")
    def test_validate_services_failure(self, mock_get_instance):
        """测试服务验证失败"""
        self.bootstrap = ApplicationBootstrap()

        # 模拟应用配置和容器
        mock_app_config = Mock()
        mock_container = Mock()
        mock_app_config.get_container.return_value = mock_container
        mock_get_instance.return_value = mock_app_config

        # 模拟服务健康检查失败
        mock_data_manager = Mock()
        mock_data_manager.health_check.return_value = {
            "healthy": False,
            "message": "数据库连接失败",
            "details": {"error": "Connection timeout"},
        }

        mock_container.resolve.return_value = mock_data_manager

        # 验证服务
        result = self.bootstrap._validate_services()

        # 验证失败结果
        assert result is False

    @patch.object(ApplicationBootstrap, "_load_configuration")
    @patch.object(ApplicationBootstrap, "_initialize_services")
    @patch.object(ApplicationBootstrap, "_validate_services")
    @patch.object(ApplicationBootstrap, "_post_startup_initialization")
    def test_startup_success(
        self, mock_post_init, mock_validate, mock_init_services, mock_load_config
    ):
        """测试成功启动"""
        self.bootstrap = ApplicationBootstrap()

        # 模拟所有步骤成功
        mock_validate.return_value = True

        # 启动应用程序
        result = self.bootstrap.startup()

        # 验证启动成功
        assert result is True
        assert self.bootstrap.is_running is True
        assert self.bootstrap.start_time is not None

        # 验证调用顺序
        mock_load_config.assert_called_once()
        mock_init_services.assert_called_once()
        mock_validate.assert_called_once()
        mock_post_init.assert_called_once()

    @patch.object(ApplicationBootstrap, "_load_configuration")
    @patch.object(ApplicationBootstrap, "_initialize_services")
    @patch.object(ApplicationBootstrap, "_validate_services")
    def test_startup_validation_failure(self, mock_validate, mock_init_services, mock_load_config):
        """测试启动时验证失败"""
        self.bootstrap = ApplicationBootstrap()

        # 模拟验证失败
        mock_validate.return_value = False

        # 启动应用程序
        result = self.bootstrap.startup()

        # 验证启动失败
        assert result is False
        assert self.bootstrap.is_running is False
        assert self.bootstrap.start_time is None

    @patch.object(
        ApplicationBootstrap, "_load_configuration", side_effect=Exception("配置加载失败")
    )
    def test_startup_exception_handling(self, mock_load_config):
        """测试启动异常处理"""
        self.bootstrap = ApplicationBootstrap()

        # 启动应用程序（应该捕获异常）
        result = self.bootstrap.startup()

        # 验证异常处理
        assert result is False
        assert self.bootstrap.is_running is False

    @patch("core.app_config.get_app_config")
    def test_shutdown_process(self, mock_get_instance):
        """测试关闭流程"""
        self.bootstrap = ApplicationBootstrap()

        # 模拟应用配置
        mock_app_config = Mock()
        mock_container = Mock()
        mock_app_config.get_container.return_value = mock_container
        mock_get_instance.return_value = mock_app_config

        # 模拟服务实例
        mock_cache_manager = Mock()
        mock_data_manager = Mock()
        mock_container.resolve.side_effect = [mock_cache_manager, mock_data_manager]

        # 手动设置服务字典
        self.bootstrap._services = {
            "cache_manager": mock_cache_manager,
            "data_manager": mock_data_manager,
        }

        # 设置为运行状态
        self.bootstrap._initialized = True
        self.bootstrap.is_running = True
        self.bootstrap.start_time = datetime.now()

        # 关闭应用程序
        self.bootstrap.shutdown()

        # 验证关闭状态
        assert self.bootstrap.is_running is False

        # 验证资源清理调用
        mock_cache_manager.clear.assert_called_once()

    def test_shutdown_when_not_running(self):
        """测试未运行时关闭"""
        self.bootstrap = ApplicationBootstrap()

        # 关闭未运行的应用程序
        self.bootstrap.shutdown()

        # 验证状态未改变
        assert self.bootstrap.is_running is False

    def test_get_status(self):
        """测试获取状态"""
        self.bootstrap = ApplicationBootstrap()

        # 获取未启动状态
        status = self.bootstrap.get_status()
        assert status["running"] is False
        assert status["start_time"] is None
        assert status["uptime"] is None

        # 设置为运行状态
        self.bootstrap.is_running = True
        self.bootstrap.start_time = datetime.now()

        # 获取运行状态
        status = self.bootstrap.get_status()
        assert status["running"] is True
        assert status["start_time"] is not None
        assert status["uptime"] is not None


class TestGlobalBootstrapFunctions:
    """全局启动函数测试"""

    def setup_method(self):
        """测试前设置"""
        reset_app()

    def teardown_method(self):
        """测试后清理"""
        # 确保应用程序已关闭
        try:
            shutdown_application()
        except Exception:
            # 忽略关闭异常，确保测试环境清理
            pass
        reset_app()

    @patch.object(ApplicationBootstrap, "startup")
    def test_start_application_function(self, mock_startup):
        """测试启动应用程序函数"""
        # 模拟启动成功
        mock_startup.return_value = True

        # 调用全局启动函数
        result = start_application()

        # 验证结果
        assert result is True
        mock_startup.assert_called_once()

    @patch.object(ApplicationBootstrap, "startup")
    def test_start_application_failure(self, mock_startup):
        """测试启动应用程序失败"""
        # 模拟启动失败
        mock_startup.return_value = False

        # 调用全局启动函数
        result = start_application()

        # 验证结果
        assert result is False

    @patch.object(ApplicationBootstrap, "shutdown")
    def test_shutdown_application_function(self, mock_shutdown):
        """测试关闭应用程序函数"""
        # 先启动应用程序（模拟）
        start_application()

        # 调用全局关闭函数
        shutdown_application()

        # 验证关闭被调用
        mock_shutdown.assert_called_once()

    @patch.object(ApplicationBootstrap, "get_status")
    def test_get_application_status_function(self, mock_get_status):
        """测试获取应用程序状态函数"""
        # 模拟状态返回
        expected_status = {"running": True, "start_time": datetime.now(), "uptime": 3600}
        mock_get_status.return_value = expected_status

        # 调用全局状态函数
        status = get_application_status()

        # 验证结果
        assert status == expected_status
        mock_get_status.assert_called_once()


class TestBootstrapIntegration:
    """启动脚本集成测试"""

    def setup_method(self):
        """测试前设置"""
        reset_app()

    def teardown_method(self):
        """测试后清理"""
        try:
            shutdown_application()
        except Exception:
            # 忽略关闭异常，确保测试环境清理
            pass
        reset_app()

    @patch("config.config_manager.ConfigManager")
    @patch("core.interfaces.i_cache_manager.ICacheManager")
    @patch("core.data.enhanced_data_manager_impl.EnhancedDataManagerImpl")
    @patch("core.indicators.cached_indicator_calculator.CachedIndicatorCalculator")
    def test_full_startup_shutdown_cycle(
        self, mock_calculator, mock_data_manager, mock_cache_manager, mock_config_manager
    ):
        """测试完整启动关闭周期"""
        # 模拟所有组件
        mock_config_instance = Mock()
        mock_cache_instance = Mock()
        mock_data_instance = Mock()
        mock_calculator_instance = Mock()

        mock_config_manager.return_value = mock_config_instance
        mock_cache_manager.return_value = mock_cache_instance
        mock_data_manager.return_value = mock_data_instance
        mock_calculator.return_value = mock_calculator_instance

        # 模拟健康检查
        mock_data_instance.health_check.return_value = HealthStatus(
            healthy=True, message="正常", details={}
        )
        mock_cache_instance.health_check.return_value = HealthStatus(
            healthy=True, message="正常", details={}
        )

        # 启动应用程序
        startup_result = start_application()
        assert startup_result is True

        # 检查状态
        status = get_application_status()
        assert status["running"] is True

        # 关闭应用程序
        shutdown_application()

        # 检查关闭后状态
        status = get_application_status()
        assert status["running"] is False

    def test_concurrent_startup_attempts(self):
        """测试并发启动尝试"""
        results = []

        def attempt_startup():
            """尝试启动"""
            result = start_application()
            results.append(result)

        # 创建多个线程并发启动
        threads = []
        for _ in range(3):
            thread = threading.Thread(target=attempt_startup)
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证只有一个启动成功（或都失败）
        # 具体行为取决于实现的并发控制策略
        assert len(results) == 3

        # 清理
        shutdown_application()

    @patch("core.app_config.get_app_config")
    def test_startup_with_service_failure(self, mock_get_app_config):
        """测试服务失败时的启动"""
        # 模拟应用配置和容器
        mock_app_config = Mock()
        mock_container = Mock()
        mock_app_config.get_container.return_value = mock_container
        mock_get_app_config.return_value = mock_app_config

        # 模拟数据管理器健康检查失败
        mock_data_manager = Mock()
        mock_data_manager.health_check.return_value = HealthStatus(
            healthy=False, message="数据库连接失败", details={"error": "Connection refused"}
        )

        # 模拟缓存管理器健康检查成功
        mock_cache_manager = Mock()
        mock_cache_manager.health_check.return_value = HealthStatus(healthy=True, message="正常")

        # 设置容器解析返回值
        def resolve_side_effect(interface):
            if interface.__name__ == "IDataManager":
                return mock_data_manager
            elif interface.__name__ == "ICacheManager":
                return mock_cache_manager
            else:
                return Mock()

        mock_container.resolve.side_effect = resolve_side_effect

        # 尝试启动应用程序
        result = start_application()

        # 验证启动失败
        assert result is False

        # 验证状态
        status = get_application_status()
        assert status["running"] is False

    def test_graceful_shutdown_with_cleanup(self):
        """测试优雅关闭和资源清理"""
        # 启动应用程序
        start_application()

        # 获取启动时间
        status_before = get_application_status()
        start_time = status_before["start_time"]

        # 等待一小段时间
        time.sleep(0.1)

        # 关闭应用程序
        shutdown_application()

        # 验证关闭状态
        status_after = get_application_status()
        assert status_after["running"] is False
        assert status_after["start_time"] is None
        assert status_after["uptime"] is None


class TestBootstrapErrorHandling:
    """启动脚本错误处理测试"""

    def setup_method(self):
        """测试前设置"""
        reset_app()

    def teardown_method(self):
        """测试后清理"""
        try:
            shutdown_application()
        except Exception:
            # 忽略关闭异常，确保测试环境清理
            pass
        reset_app()

    @patch("core.bootstrap.initialize_app", side_effect=Exception("初始化失败"))
    def test_configuration_load_failure(self, mock_initialize):
        """测试配置加载失败"""
        # 尝试启动应用程序
        result = start_application()

        # 验证启动失败
        assert result is False

        # 验证状态
        status = get_application_status()
        assert status["running"] is False

    @patch("core.app_config.get_app_config")
    def test_service_resolution_failure(self, mock_get_instance):
        """测试服务解析失败"""
        # 模拟容器解析失败
        mock_app_config = Mock()
        mock_container = Mock()
        mock_container.resolve.side_effect = Exception("服务解析失败")
        mock_app_config.get_container.return_value = mock_container
        mock_get_instance.return_value = mock_app_config

        # 尝试启动应用程序
        result = start_application()

        # 验证启动失败
        assert result is False

    def test_shutdown_exception_handling(self):
        """测试关闭异常处理"""
        # 启动应用程序
        start_application()

        # 模拟关闭时异常（通过修改内部状态）
        bootstrap = ApplicationBootstrap._instance
        if bootstrap:
            # 模拟异常情况
            original_cleanup = bootstrap._cleanup_resources
            bootstrap._cleanup_resources = Mock(side_effect=Exception("清理失败"))

        # 关闭应用程序（应该处理异常）
        shutdown_application()

        # 验证应用程序仍然标记为已关闭
        status = get_application_status()
        assert status["running"] is False


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
