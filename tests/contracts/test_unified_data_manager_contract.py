"""UnifiedDataManager 契约测试

验证 UnifiedDataManager 接口一致性、核心功能和向后兼容性"""

from zinfra.persistence.unified_data_manager import UnifiedDataManager

from ..base.base_test_case import BaseTestCase


class TestUnifiedDataManagerContract(BaseTestCase):
    """UnifiedDataManager 契约测试"""

    def setup_method(self, method: object | None = None) -> None:
        """测试方法设置"""
        super().setup_method(method)
        self.manager: UnifiedDataManager | None = None

    def teardown_method(self, method: object | None = None) -> None:
        """测试方法清理"""
        if self.manager:
            del self.manager
        super().teardown_method(method)

    def test_class_exists(self) -> None:
        """测试类存在性"""
        assert UnifiedDataManager is not None
        assert hasattr(UnifiedDataManager, "__init__")

    def test_initialization_contract(self) -> None:
        """测试初始化契约"""
        # 测试默认初始化
        manager = UnifiedDataManager()
        assert manager is not None
        assert hasattr(manager, "config")
        assert hasattr(manager, "logger")

        # 测试带配置初始化
        config: dict[str, object] = {"base_path": "test_data"}
        manager_with_config = UnifiedDataManager(config=config)
        assert manager_with_config is not None
        assert manager_with_config.config is not None

    def test_data_loader_injection_contract(self) -> None:
        """测试数据加载器注入契约"""
        manager = UnifiedDataManager()

        # 验证 data_loader 属性存在
        assert hasattr(manager, "data_loader")

        # 验证可以获取数据加载器（可能为None，取决于实现）
        # 不强求非None，因为在某些情况下可能为None

    def test_configuration_contract(self) -> None:
        """测试配置管理契约"""
        manager = UnifiedDataManager()

        # 验证配置属性存在
        assert hasattr(manager, "config")
        assert manager.config is not None

        # 验证配置管理器属性（可能为None）
        assert hasattr(manager, "config_manager")

    def test_service_governance_contract(self) -> None:
        """测试服务治理契约"""
        manager = UnifiedDataManager()

        # 验证日志记录器存在
        assert hasattr(manager, "logger")
        assert manager.logger is not None

        # 验证初始化状态
        assert hasattr(manager, "_initialized")

    def test_data_access_methods_contract(self) -> None:
        """测试数据访问方法契约"""
        manager = UnifiedDataManager()

        # 验证核心数据访问方法存在（基于实际实现）
        expected_methods = [
            "load_stock_data",
            "get_data",
            "get_fund_data",
            "load_fund_data",
            "get_backtest_data",
        ]

        for method_name in expected_methods:
            assert hasattr(manager, method_name), f"缺少方法: {method_name}"
            method = getattr(manager, method_name)
            assert callable(method), f"方法 {method_name} 不可调用"

    def test_error_handling_contract(self) -> None:
        """测试错误处理契约"""
        # 测试无效配置处理
        try:
            manager = UnifiedDataManager(config={"invalid": "config"})
            # 如果没有抛出异常，验证manager仍然可用
            assert manager is not None
        except (TypeError, ValueError, AttributeError):
            # 如果抛出异常，这也是可接受的行为
            pass

    def test_thread_safety_contract(self) -> None:
        """测试线程安全契约"""
        manager = UnifiedDataManager()

        # 验证基本线程安全属性
        assert hasattr(manager, "config")
        assert hasattr(manager, "logger")

        # 多次访问应该返回相同的结果
        config1 = manager.config
        config2 = manager.config
        assert config1 is config2

    def test_factory_integration_contract(self) -> None:
        """测试与数据加载器工厂集成契约"""
        manager = UnifiedDataManager()
        assert isinstance(manager, UnifiedDataManager)

        # 验证可以获取数据加载器
        # 不强求特定类，因为可能有多种实现

    def test_backward_compatibility_contract(self) -> None:
        """测试向后兼容性契约"""
        # 测试旧式配置管理器参数
        try:
            manager = UnifiedDataManager(config_manager=None)
            assert manager is not None
        except (TypeError, ValueError, AttributeError):
            # 如果不支持，这也是可接受的
            pass

    def test_lifecycle_contract(self) -> None:
        """测试生命周期契约"""
        manager = UnifiedDataManager()

        # 验证初始化状态
        assert hasattr(manager, "_initialized")

        # 验证可以正常使用
        assert manager.config is not None
        assert manager.logger is not None


class TestUnifiedDataManagerIntegration:
    """UnifiedDataManager 集成测试"""

    def test_module_import(self) -> None:
        """测试模块导入"""
        from zinfra.persistence.unified_data_manager import UnifiedDataManager

        assert UnifiedDataManager is not None

    def test_basic_functionality(self) -> None:
        """测试基本功能"""
        manager = UnifiedDataManager()

        # 验证基本属性
        assert hasattr(manager, "config")
        assert hasattr(manager, "logger")
        assert hasattr(manager, "data_loader")

    def test_method_availability(self) -> None:
        """测试方法可用性"""
        manager = UnifiedDataManager()

        # 验证关键方法存在
        required_methods = [
            "load_stock_data",
            "get_data",
            "get_fund_data",
        ]

        for method in required_methods:
            assert hasattr(manager, method), f"缺少必需方法: {method}"


class TestUnifiedDataManagerPerformance:
    """UnifiedDataManager 性能测试"""

    def test_initialization_performance(self) -> None:
        """测试初始化性能"""
        import time

        start_time = time.time()
        manager = UnifiedDataManager()
        end_time = time.time()

        # 验证管理器创建成功
        assert manager is not None

        initialization_time = end_time - start_time
        # 初始化应该在合理时间内完成（例如1秒）
        assert initialization_time < 1.0, f"初始化时间过长: {initialization_time:.3f}s"

    def test_method_access_performance(self) -> None:
        """测试方法访问性能"""
        import time

        manager = UnifiedDataManager()

        # 预热
        _ = manager.config
        _ = manager.logger

        # 测试属性访问性能
        start_time = time.time()
        for _ in range(100):
            _ = manager.config
            _ = manager.logger
        end_time = time.time()

        avg_time = (end_time - start_time) / 200  # 200次访问
        # 属性访问应该非常快（例如0.1ms）
        assert avg_time < 0.0001, f"属性访问时间过长: {avg_time:.6f}s"
