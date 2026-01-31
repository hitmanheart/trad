#!/usr/bin/env python3
"""数据迁移契约测试"""

from unittest.mock import Mock, patch

import pytest

from tests.base.base_test_case import BaseTestCase


class TestDataMigrationContract(BaseTestCase):
    """数据迁移契约测试类"""

    def setup_method(self, method=None):
        """测试前设置"""
        super().setup_method(method)

    def teardown_method(self, method=None):
        """测试后清理"""
        super().teardown_method(method)

    def test_data_operation_service_contract(self):
        """测试DataOperationService契约"""
        try:
            from zservices.data.data_operation_service import DataOperationService

            # 验证类存在性
            assert DataOperationService is not None

            # 验证核心方法存在
            service = DataOperationService()
            assert hasattr(service, "download_data")
            assert callable(service.download_data)

        except ImportError:
            # 如果模块不存在，跳过测试
            pytest.skip("DataOperationService not available")

    def test_universe_resolver_contract(self):
        """测试UniverseResolver契约"""
        try:
            from zservices.trading.universe_resolver import UniverseResolver

            # 验证类存在性
            assert UniverseResolver is not None

            # 验证核心方法存在
            resolver = UniverseResolver()
            assert hasattr(resolver, "resolve")
            assert callable(resolver.resolve)

        except ImportError:
            # 如果模块不存在，跳过测试
            pytest.skip("UniverseResolver not available")

    def test_stock_pool_manager_factory_contract(self):
        """测试StockPoolManagerFactory契约"""
        try:
            from trad_data.stock_pool_factory import StockPoolManagerFactory

            # 验证类存在性
            assert StockPoolManagerFactory is not None

            # 验证核心方法存在
            factory = StockPoolManagerFactory()
            assert hasattr(factory, "create")
            assert callable(factory.create)

        except ImportError:
            # 如果模块不存在，跳过测试
            pytest.skip("StockPoolManagerFactory not available")

    def test_training_manager_contract(self):
        """测试TrainingManager契约"""
        try:
            from strategies.training_manager import TrainingManager

            # 验证类存在性
            assert TrainingManager is not None

            # 验证核心方法存在
            manager = TrainingManager()
            assert hasattr(manager, "train")
            assert callable(manager.train)

        except ImportError:
            # 如果模块不存在，跳过测试
            pytest.skip("TrainingManager not available")

    def test_trader_opportunistic_contract(self):
        """测试OpportunisticTrader契约"""
        try:
            from strategies.ai_traders.trader_opportunistic import OpportunisticTrader

            # 验证类存在性
            assert OpportunisticTrader is not None

            # 验证核心方法存在
            config = {"trader_id": "test", "version": "1.0"}
            trader = OpportunisticTrader(config=config)
            assert hasattr(trader, "generate_trading_signals")
            assert callable(trader.generate_trading_signals)

        except ImportError:
            # 如果模块不存在，跳过测试
            pytest.skip("OpportunisticTrader not available")

    def test_unified_data_manager_injection_contract(self):
        """测试统一数据管理器注入契约（更新：trader 域禁止隐式依赖基础设施）"""
        with patch(
            "zinfra.persistence.unified_data_manager.get_unified_data_manager"
        ) as mock_get_manager:
            mock_manager = Mock()
            mock_get_manager.return_value = mock_manager

            try:
                from strategies.ai_traders.trader_opportunistic import OpportunisticTrader

                config = {"trader_id": "test", "version": "1.0"}
                trader = OpportunisticTrader(config=config)

                # 真实语义：OpportunisticTrader 不应在属性访问时隐式创建/回退数据加载器，
                # 否则会引入隐式下载/不可回放副作用。必须通过构造注入 data_loader。
                with pytest.raises(ValueError):
                    _ = trader.data_loader

                # 验证不会触发基础设施依赖（保持分层与可回放）
                mock_get_manager.assert_not_called()

            except ImportError:
                pytest.skip("OpportunisticTrader not available")

    def test_fallback_mechanism_contract(self):
        """测试降级机制契约（更新：不允许 trader 隐式回退到基础设施工厂）"""
        with patch(
            "zinfra.persistence.unified_data_manager.get_unified_data_manager"
        ) as mock_get_manager:
            # 模拟统一数据管理器获取失败
            mock_get_manager.side_effect = Exception("统一数据管理器不可用")

            with patch(
                "zinfra.persistence.data_loader_factory.get_data_loader_factory"
            ) as mock_get_factory:
                mock_loader = Mock()
                mock_factory = Mock()
                mock_factory.get_loader.return_value = mock_loader
                mock_get_factory.return_value = mock_factory

                try:
                    from strategies.ai_traders.trader_opportunistic import OpportunisticTrader

                    config = {"trader_id": "test", "version": "1.0"}
                    trader = OpportunisticTrader(config=config)

                    # 真实语义：必须显式注入 data_loader；不允许在 trader 内部做回退导入/工厂创建。
                    with pytest.raises(ValueError):
                        _ = trader.data_loader

                    mock_get_factory.assert_not_called()
                    mock_factory.get_loader.assert_not_called()

                except ImportError:
                    pytest.skip("OpportunisticTrader not available")

    def test_data_loader_interface_contract(self):
        """测试数据加载器接口契约"""
        try:
            from zinfra.persistence.unified_data_manager_factory import (
                get_unified_data_manager_factory,
            )

            # 验证工厂函数存在
            assert get_unified_data_manager_factory is not None
            assert callable(get_unified_data_manager_factory)

            # 创建数据加载器实例
            factory = get_unified_data_manager_factory()
            manager = factory.get_instance(source="local")
            loader = manager.get_loader()

            # 验证核心方法存在
            assert hasattr(loader, "load_stock_data")
            assert callable(loader.load_stock_data)

        except ImportError:
            pytest.skip("DataLoader not available")

    def test_configuration_injection_contract(self):
        """测试配置注入契约"""
        try:
            from strategies.ai_traders.trader_opportunistic import OpportunisticTrader

            # 测试配置注入
            config = {
                "trader_id": "test_trader",
                "version": "2.0",
                "enable_fundamental": True,
                "fundamental_config": {"key": "value"},
            }

            trader = OpportunisticTrader(config=config)

            # 验证配置被正确注入
            assert trader.config == config
            assert trader.trader_id == "test_trader"
            assert trader.version == "2.0"

        except ImportError:
            pytest.skip("OpportunisticTrader not available")

    def test_error_handling_contract(self):
        """测试错误处理契约"""
        try:
            from strategies.ai_traders.trader_opportunistic import OpportunisticTrader

            # 测试错误处理
            trader = OpportunisticTrader(config=None)

            # 测试错误处理
            assert trader.trader_id == "OpportunisticTrader"
            assert trader.version == "1.0.0"

        except ImportError:
            pytest.skip("OpportunisticTrader not available")

    def test_metadata_persistence_contract(self):
        """测试元数据持久性契约"""
        try:
            from strategies.ai_traders.trader_opportunistic import OpportunisticTrader

            config = {"trader_id": "test", "version": "1.0"}
            trader = OpportunisticTrader(config=config)

            # 测试元数据属性存在
            assert hasattr(trader, "metadata")
            assert hasattr(trader, "model_version")
            assert hasattr(trader, "training_history")

        except ImportError:
            pytest.skip("OpportunisticTrader not available")

    def test_service_dependency_injection_contract(self):
        """测试服务依赖注入契约"""
        try:
            from strategies.ai_traders.trader_opportunistic import OpportunisticTrader

            config = {"trader_id": "test", "version": "1.0"}
            trader = OpportunisticTrader(config=config)

            # 测试核心服务依赖存在
            # 注意：data_loader 是 property；hasattr 会触发属性求值并抛出 ValueError。
            assert isinstance(getattr(type(trader), "data_loader", None), property)
            assert hasattr(trader, "risk_manager")
            assert hasattr(trader, "portfolio_manager")

        except ImportError:
            pytest.skip("OpportunisticTrader not available")

    def test_backward_compatibility_interface(self):
        """测试向后兼容性接口"""
        try:
            from strategies.ai_traders.trader_opportunistic import OpportunisticTrader

            config = {"trader_id": "test", "version": "1.0"}
            trader = OpportunisticTrader(config=config)

            # 向后兼容性接口
            assert hasattr(trader, "generate_trading_signals")
            assert callable(trader.generate_trading_signals)

            # 向后兼容性接口
            # 这里只测试方法存在，不测试具体逻辑
            assert trader.trader_id is not None
            assert trader.version is not None

        except ImportError:
            pytest.skip("OpportunisticTrader not available")

    def test_performance_monitoring_interface(self):
        """测试性能监控接口"""
        try:
            from strategies.ai_traders.trader_opportunistic import OpportunisticTrader

            config = {"trader_id": "test", "version": "1.0"}
            trader = OpportunisticTrader(config=config)

            # 测试性能监控接口存在
            assert hasattr(trader, "get_performance_metrics")
            assert hasattr(trader, "log_performance")

        except ImportError:
            pytest.skip("OpportunisticTrader not available")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
