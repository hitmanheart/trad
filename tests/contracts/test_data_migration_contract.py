#!/usr/bin/env python3
"""
文件路径：tests/contracts/test_data_migration_contract.py
文件名：test_data_migration_contract.py
文件职责：验证数据迁移相关正式入口与依赖注入契约。
"""

from __future__ import annotations

from tests.base.base_test_case import BaseTestCase
from trad_data.stock_pool_factory import StockPoolManagerFactory
from zinfra.persistence.unified_data_manager_factory import resolve_unified_data_manager_factory
from zservices.data.data_operation_service import DataOperationService
from zservices.trading.universe_resolver import UniverseResolver


class TestDataMigrationContract(BaseTestCase):
    """数据迁移契约测试类"""

    def setup_method(self, method: object | None = None) -> None:
        """测试前设置"""
        super().setup_method(method)

    def teardown_method(self, method: object | None = None) -> None:
        """测试后清理"""
        super().teardown_method(method)

    def test_data_operation_service_contract(self) -> None:
        """测试DataOperationService契约"""
        # 验证类存在性
        assert DataOperationService is not None

        # 验证核心方法存在
        service = DataOperationService()
        assert hasattr(service, "download_data")
        assert callable(service.download_data)

    def test_universe_resolver_contract(self) -> None:
        """测试UniverseResolver契约"""
        # 验证类存在性
        assert UniverseResolver is not None

        # 验证核心方法存在
        resolver = UniverseResolver()
        assert hasattr(resolver, "resolve")
        assert callable(resolver.resolve)

    def test_stock_pool_manager_factory_contract(self) -> None:
        """测试StockPoolManagerFactory契约"""
        # 验证类存在性
        assert StockPoolManagerFactory is not None

        # 验证核心方法存在
        factory = StockPoolManagerFactory()
        assert hasattr(factory, "create")
        assert callable(factory.create)

    def test_data_loader_interface_contract(self) -> None:
        """测试数据加载器接口契约"""
        # 验证工厂函数存在
        assert resolve_unified_data_manager_factory is not None
        assert callable(resolve_unified_data_manager_factory)

        # 创建数据加载器实例
        factory = resolve_unified_data_manager_factory()
        manager = factory.get_instance(source="local")
        loader = manager.get_loader()

        # 验证核心方法存在
        assert hasattr(loader, "load_stock_data")
        assert callable(loader.load_stock_data)
