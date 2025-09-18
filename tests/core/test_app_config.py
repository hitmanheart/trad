"""应用程序配置测试

测试应用程序配置和依赖注入设置：
- AppConfig类的初始化和配置
- 依赖注入容器的配置
- 核心组件的注册和解析
- 全局实例管理
"""

from unittest.mock import Mock, patch

import pytest

from core.app_config import AppConfig, get_app_config, initialize_app, reset_app
from core.di import Container, get_container, reset_container
from core.di.exceptions import DependencyResolutionError
from core.interfaces import ICacheManager, IConfigManager, IDataManager, IIndicatorCalculator


class TestAppConfig:
    """应用程序配置测试"""

    def setup_method(self):
        """测试前设置"""
        # 重置全局容器状态
        reset_container()
        self.app_config = None

    def teardown_method(self):
        """测试后清理"""
        # 清理全局状态
        reset_container()
        if self.app_config:
            self.app_config = None

    def test_app_config_initialization(self):
        """测试AppConfig初始化"""
        self.app_config = AppConfig()

        # 验证基本属性
        assert self.app_config is not None
        container = self.app_config.get_container()
        assert container is not None
        assert isinstance(container, Container)

    def test_configure_dependencies(self):
        """测试依赖配置"""
        self.app_config = AppConfig()

        # 配置依赖
        self.app_config.initialize()

        # 验证核心接口已注册
        container = self.app_config.get_container()

        # 检查是否注册了核心接口
        assert container.is_registered(IConfigManager)
        assert container.is_registered(ICacheManager)
        assert container.is_registered(IDataManager)
        assert container.is_registered(IIndicatorCalculator)

    @patch("config.config_manager.ConfigManager")
    def test_register_config_manager(self, mock_config_manager):
        """测试配置管理器注册"""
        self.app_config = AppConfig()

        # 模拟ConfigManager实例
        mock_instance = Mock()
        mock_config_manager.return_value = mock_instance

        # 配置依赖
        self.app_config.initialize()

        # 解析配置管理器
        resolved_config = self.app_config.get_container().resolve(IConfigManager)

        # 验证解析成功
        assert resolved_config is not None

    @patch("core.cache.MultiLevelCacheManager")
    def test_register_cache_manager(self, mock_cache_manager):
        """测试缓存管理器注册"""
        self.app_config = AppConfig()

        # 模拟CacheManager实例
        mock_instance = Mock()
        mock_cache_manager.return_value = mock_instance

        # 配置依赖
        self.app_config.initialize()

        # 解析缓存管理器
        resolved_cache = self.app_config.get_container().resolve(ICacheManager)

        # 验证解析成功
        assert resolved_cache is not None

    @patch("core.data.EnhancedDataManagerImpl")
    def test_register_data_manager(self, mock_data_manager):
        """测试数据管理器注册"""
        self.app_config = AppConfig()

        # 模拟EnhancedDataManager实例
        mock_instance = Mock()
        mock_data_manager.return_value = mock_instance

        # 配置依赖
        self.app_config.initialize()

        # 解析数据管理器
        resolved_data = self.app_config.get_container().resolve(IDataManager)

        # 验证解析成功
        assert resolved_data is not None

    @patch("core.indicators.CachedIndicatorCalculator")
    def test_register_indicator_calculator(self, mock_calculator):
        """测试技术指标计算器注册"""
        self.app_config = AppConfig()

        # 模拟CachedIndicatorCalculator实例
        mock_instance = Mock()
        mock_calculator.return_value = mock_instance

        # 配置依赖
        self.app_config.initialize()

        # 解析技术指标计算器
        resolved_calculator = self.app_config.get_container().resolve(IIndicatorCalculator)

        # 验证解析成功
        assert resolved_calculator is not None

    def test_singleton_behavior(self):
        """测试单例行为"""
        self.app_config = AppConfig()
        self.app_config.initialize()

        # 多次解析同一接口
        container = self.app_config.get_container()
        config1 = container.resolve(IConfigManager)
        config2 = container.resolve(IConfigManager)

        # 验证返回同一实例（单例模式）
        assert config1 is config2

    def test_dependency_injection_chain(self):
        """测试依赖注入链"""
        self.app_config = AppConfig()
        self.app_config.initialize()

        # 解析需要其他依赖的组件
        container = self.app_config.get_container()
        data_manager = container.resolve(IDataManager)
        cache_manager = container.resolve(ICacheManager)

        # 验证依赖注入成功
        assert data_manager is not None
        assert cache_manager is not None

    def test_container_validation(self):
        """测试容器验证"""
        self.app_config = AppConfig()
        self.app_config.initialize()

        # 验证容器依赖关系
        validation_result = self.app_config.get_container().validate_dependencies()

        # 应该没有循环依赖或缺失依赖
        assert validation_result is True or validation_result == []


class TestGlobalAppConfig:
    """全局应用程序配置测试"""

    def setup_method(self):
        """测试前设置"""
        # 重置全局状态
        reset_container()

    def teardown_method(self):
        """测试后清理"""
        # 清理全局状态
        reset_container()

    def test_get_global_instance(self):
        """测试获取全局实例"""
        from core.app_config import get_app_config

        # 获取全局实例
        instance1 = get_app_config()
        instance2 = get_app_config()

        # 验证单例行为
        assert instance1 is instance2
        assert isinstance(instance1, AppConfig)

    def test_initialize_global_config(self):
        """测试初始化全局配置"""
        from core.app_config import get_app_config

        # 获取全局实例并初始化
        app_config = get_app_config()
        app_config.initialize()

        # 验证配置已初始化
        assert app_config is not None
        assert app_config.get_container() is not None

        # 验证核心服务已注册
        container = app_config.get_container()
        assert container.is_registered(IConfigManager)
        assert container.is_registered(ICacheManager)

    def test_reset_global_config(self):
        """测试重置全局配置"""
        from core.app_config import get_app_config, reset_app

        # 初始化配置
        instance1 = get_app_config()
        instance1.initialize()

        # 重置配置
        reset_app()

        # 获取新实例
        instance2 = get_app_config()

        # 验证实例已重置
        assert instance1 is not instance2

    def test_global_container_access(self):
        """测试全局容器访问"""
        from core.app_config import get_app_config

        # 初始化配置
        app_config = get_app_config()
        app_config.initialize()

        # 通过全局函数获取容器
        global_container = get_container()
        app_container = app_config.get_container()

        # 验证是同一个容器
        assert global_container is app_container

    def test_service_resolution_through_global_config(self):
        """测试通过全局配置解析服务"""
        from core.app_config import get_app_config

        # 初始化配置
        app_config = get_app_config()
        app_config.initialize()

        # 通过全局容器解析服务
        container = get_container()
        config_manager = container.resolve(IConfigManager)
        cache_manager = container.resolve(ICacheManager)

        # 验证服务解析成功
        assert config_manager is not None
        assert cache_manager is not None


class TestAppConfigErrorHandling:
    """应用程序配置错误处理测试"""

    def setup_method(self):
        """测试前设置"""
        reset_container()

    def teardown_method(self):
        """测试后清理"""
        reset_container()

    def test_missing_dependency_handling(self):
        """测试缺失依赖处理"""
        app_config = AppConfig()

        # 尝试解析未注册的服务
        with pytest.raises(DependencyResolutionError):  # 应该抛出依赖解析异常
            app_config.get_container().resolve(type("IUnknownService", (), {}))

    @patch("core.app_config.ConfigManager", side_effect=Exception("配置管理器初始化失败"))
    def test_component_initialization_failure(self, mock_config_manager):
        """测试组件初始化失败处理"""
        app_config = AppConfig()

        # 配置依赖时应该处理初始化失败
        with pytest.raises(DependencyResolutionError):
            app_config.initialize()

    def test_container_state_consistency(self):
        """测试容器状态一致性"""
        app_config = AppConfig()

        # 部分配置后重置
        container = app_config.get_container()
        container.register(IConfigManager, Mock)
        container.clear()

        # 重新配置
        app_config.initialize()

        # 验证状态一致
        assert app_config.get_container().is_registered(IConfigManager)


class TestAppConfigIntegration:
    """应用程序配置集成测试"""

    def setup_method(self):
        """测试前设置"""
        reset_container()

    def teardown_method(self):
        """测试后清理"""
        reset_container()

    @patch("config.config_manager.ConfigManager")
    @patch("core.cache.MultiLevelCacheManager")
    @patch("core.unified_data_manager.EnhancedDataManager")
    @patch("core.indicators.CachedIndicatorCalculator")
    def test_full_application_setup(
        self, mock_calculator, mock_data_manager, mock_cache_manager, mock_config_manager
    ):
        """测试完整应用程序设置"""
        # 模拟所有组件
        mock_config_manager.return_value = Mock()
        mock_cache_manager.return_value = Mock()
        mock_data_manager.return_value = Mock()
        mock_calculator.return_value = Mock()

        # 初始化应用程序配置
        initialize_app()

        # 获取所有核心服务
        app_config = get_app_config()
        container = app_config.get_container()
        config_service = container.resolve(IConfigManager)
        cache_service = container.resolve(ICacheManager)
        data_service = container.resolve(IDataManager)
        indicator_service = container.resolve(IIndicatorCalculator)

        # 验证所有服务都已正确解析
        assert config_service is not None
        assert cache_service is not None
        assert data_service is not None
        assert indicator_service is not None

        # 验证服务间的依赖关系
        # 例如：数据管理器应该依赖缓存管理器
        # 这里可以添加更具体的依赖验证逻辑

    def test_configuration_reload(self):
        """测试配置重新加载"""
        # 初始化配置
        initialize_app()
        original_container = get_app_config().get_container()

        # 重置并重新初始化
        reset_app()
        initialize_app()
        new_container = get_app_config().get_container()

        # 验证容器已更新
        assert original_container is not new_container

        # 验证新容器功能正常
        assert new_container.is_registered(IConfigManager)
        assert new_container.is_registered(ICacheManager)

    def test_concurrent_access(self):
        """测试并发访问"""
        import threading

        results = []

        def access_config():
            """并发访问配置"""
            initialize_app()
            instance = get_app_config()
            results.append(instance)

        # 创建多个线程并发访问
        threads = []
        for _ in range(5):
            thread = threading.Thread(target=access_config)
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证所有线程获得同一实例
        assert len(results) == 5
        assert all(instance is results[0] for instance in results)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
