"""架构集成测试

测试重构后的架构组件之间的集成：
- 依赖注入容器与数据管理层的集成
- 接口抽象层的正确实现
- 组件生命周期管理
- 配置驱动的组件装配
"""

from unittest.mock import Mock

import pytest

from core.bootstrap import ApplicationBootstrap
from core.di import Container, get_container, reset_container
from core.interfaces.i_cache_manager import ICacheManager
from core.interfaces.i_config_manager import IConfigManager
from core.interfaces.i_data_manager import IDataManager
from core.interfaces.i_dependency_container import LifecycleScope
from core.interfaces.i_indicator_calculator import IIndicatorCalculator


class TestArchitectureIntegration:
    """架构集成测试类"""

    def setup_method(self):
        """测试前设置"""
        reset_container()
        self.container = Container()

    def teardown_method(self):
        """测试后清理"""
        reset_container()

    def test_bootstrap_container_setup(self):
        """测试Bootstrap正确设置容器"""
        # 创建ApplicationBootstrap实例并启动
        bootstrap = ApplicationBootstrap()
        bootstrap.start()

        # 验证容器已初始化
        container = get_container()
        assert container is not None

        # 验证核心接口已注册
        registrations = container.get_registrations()
        interface_names = [reg["interface"] for reg in registrations]

        # 检查关键接口是否已注册
        expected_interfaces = [
            "IConfigManager",
            "ICacheManager",
            "IDataManager",
            "IIndicatorCalculator",
        ]

        for interface_name in expected_interfaces:
            assert any(interface_name in name for name in interface_names), (
                f"接口 {interface_name} 未注册。已注册的接口: {interface_names}"
            )

    def test_data_manager_dependency_injection(self):
        """测试数据管理器的依赖注入"""
        # 模拟依赖
        mock_cache = Mock()
        mock_config = Mock()

        # 注册依赖
        self.container.register(ICacheManager, lambda: mock_cache)
        self.container.register(IConfigManager, lambda: mock_config)

        # 注册数据管理器（假设有具体实现）
        try:
            from core.data.enhanced_data_manager_impl import EnhancedDataManagerImpl

            self.container.register(IDataManager, EnhancedDataManagerImpl)

            # 解析数据管理器
            data_manager = self.container.resolve(IDataManager)

            # 验证依赖注入成功
            assert data_manager is not None
            assert hasattr(data_manager, "cache_manager") or hasattr(data_manager, "_cache_manager")

        except ImportError:
            # 如果实现类不存在，跳过此测试
            pytest.skip("EnhancedDataManagerImpl 未找到")

    def test_technical_indicators_integration(self):
        """测试技术指标与数据管理器的集成"""
        # 模拟数据管理器
        mock_data_manager = Mock()
        mock_data_manager.get_stock_data.return_value = Mock()

        # 注册依赖
        self.container.register(IDataManager, lambda: mock_data_manager)

        # 尝试注册技术指标管理器
        try:
            from indicators.manager import TechnicalIndicatorManager

            self.container.register(IIndicatorCalculator, TechnicalIndicatorManager)

            # 解析技术指标管理器
            indicators = self.container.resolve(IIndicatorCalculator)

            # 验证集成成功
            assert indicators is not None

        except ImportError:
            pytest.skip("TechnicalIndicatorManager 未找到")

    def test_singleton_lifecycle_management(self):
        """测试单例生命周期管理"""

        # 创建测试服务
        class TestSingletonService:
            def __init__(self):
                self.instance_id = id(self)

        # 注册为单例
        self.container.register(
            TestSingletonService, TestSingletonService, LifecycleScope.SINGLETON
        )

        # 多次解析
        service1 = self.container.resolve(TestSingletonService)
        service2 = self.container.resolve(TestSingletonService)
        service3 = self.container.resolve(TestSingletonService)

        # 验证是同一个实例
        assert service1 is service2
        assert service2 is service3
        assert service1.instance_id == service2.instance_id == service3.instance_id

    def test_transient_lifecycle_management(self):
        """测试瞬态生命周期管理"""

        # 创建测试服务
        class TestTransientService:
            def __init__(self):
                self.instance_id = id(self)

        # 注册为瞬态
        self.container.register(
            TestTransientService, TestTransientService, LifecycleScope.TRANSIENT
        )

        # 多次解析
        service1 = self.container.resolve(TestTransientService)
        service2 = self.container.resolve(TestTransientService)
        service3 = self.container.resolve(TestTransientService)

        # 验证是不同实例
        assert service1 is not service2
        assert service2 is not service3
        assert service1.instance_id != service2.instance_id != service3.instance_id

    def test_complex_dependency_chain(self):
        """测试复杂依赖链"""

        # 创建依赖链：ServiceA -> ServiceB -> ServiceC
        class ServiceC:
            def __init__(self):
                self.name = "ServiceC"

        class ServiceB:
            def __init__(self, service_c: ServiceC):
                self.service_c = service_c
                self.name = "ServiceB"

        class ServiceA:
            def __init__(self, service_b: ServiceB):
                self.service_b = service_b
                self.name = "ServiceA"

        # 注册服务
        self.container.register(ServiceC, ServiceC)
        self.container.register(ServiceB, ServiceB)
        self.container.register(ServiceA, ServiceA)

        # 解析顶层服务
        service_a = self.container.resolve(ServiceA)

        # 验证依赖链正确构建
        assert service_a.name == "ServiceA"
        assert service_a.service_b.name == "ServiceB"
        assert service_a.service_b.service_c.name == "ServiceC"

    def test_configuration_driven_assembly(self):
        """测试配置驱动的组件装配"""
        # 模拟配置
        config_data = {
            "data_manager": {"type": "enhanced", "cache_enabled": True},
            "cache_manager": {"type": "redis", "ttl": 3600},
        }

        mock_config = Mock()
        mock_config.get.side_effect = lambda key, default=None: config_data.get(key, default)

        # 注册配置管理器
        self.container.register(IConfigManager, lambda: mock_config)

        # 验证可以基于配置解析组件
        config_manager = self.container.resolve(IConfigManager)
        assert config_manager is not None

        # 验证配置访问
        data_config = config_manager.get("data_manager")
        assert data_config["type"] == "enhanced"
        assert data_config["cache_enabled"] is True

    def test_interface_abstraction_compliance(self):
        """测试接口抽象合规性"""

        # 创建符合接口的实现
        class MockDataManager:
            def get_stock_data(self, symbol: str, start_date: str = None, end_date: str = None):
                return Mock()

            def get_fund_data(self, symbol: str, start_date: str = None, end_date: str = None):
                return Mock()

            def get_index_data(self, symbol: str, start_date: str = None, end_date: str = None):
                return Mock()

        # 注册实现
        self.container.register(IDataManager, MockDataManager)

        # 解析并验证接口合规性
        data_manager = self.container.resolve(IDataManager)

        # 验证接口方法存在
        assert hasattr(data_manager, "get_stock_data")
        assert hasattr(data_manager, "get_fund_data")
        assert hasattr(data_manager, "get_index_data")

        # 验证方法可调用
        assert callable(data_manager.get_stock_data)
        assert callable(data_manager.get_fund_data)
        assert callable(data_manager.get_index_data)

    def test_container_thread_safety_integration(self):
        """测试容器在集成环境下的线程安全性"""
        import threading
        import time

        # 创建测试服务
        class ThreadSafeService:
            def __init__(self):
                self.created_at = time.time()
                self.thread_id = threading.current_thread().ident

        # 注册为单例
        self.container.register(ThreadSafeService, ThreadSafeService, LifecycleScope.SINGLETON)

        # 多线程解析
        results = []

        def resolve_service():
            service = self.container.resolve(ThreadSafeService)
            results.append(service)

        threads = []
        for _ in range(10):
            thread = threading.Thread(target=resolve_service)
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证所有线程获得同一个实例
        assert len(results) == 10
        first_service = results[0]
        for service in results[1:]:
            assert service is first_service
            assert service.created_at == first_service.created_at

    def test_error_handling_integration(self):
        """测试集成环境下的错误处理"""
        from core.interfaces.i_dependency_container import DependencyResolutionError

        # 创建有问题的服务
        class ProblematicService:
            def __init__(self, missing_dependency):
                self.dependency = missing_dependency

        # 注册有问题的服务（缺少依赖）
        self.container.register(ProblematicService, ProblematicService)

        # 验证解析时抛出正确异常
        with pytest.raises((DependencyResolutionError, TypeError)) as exc_info:
            self.container.resolve(ProblematicService)

        # 验证异常信息包含有用信息
        error_message = str(exc_info.value)
        assert "ProblematicService" in error_message or "missing_dependency" in error_message
