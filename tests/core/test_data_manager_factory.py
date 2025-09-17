"""数据管理器工厂测试

测试DataManagerFactory的各种创建模式和配置功能。
"""

from unittest.mock import MagicMock, patch

import pytest

from core.data_manager_factory import (
    DataManagerFactory,
    create_test_manager,
    get_data_manager,
    get_loader,
)
from core.unified_data_manager import UnifiedDataManager
from trad_data.loader.data_loader import DataLoader


class TestDataManagerFactory:
    """数据管理器工厂测试类"""

    def setup_method(self):
        """每个测试方法前的设置"""
        # 重置工厂实例
        DataManagerFactory.reset_instances()

    def teardown_method(self):
        """每个测试方法后的清理"""
        # 清理工厂实例
        DataManagerFactory.reset_instances()

    def test_get_unified_data_manager_singleton(self):
        """测试单例模式获取增强数据管理器"""
        # 测试单例模式
        manager1 = DataManagerFactory.get_unified_data_manager(singleton=True)
        manager2 = DataManagerFactory.get_unified_data_manager(singleton=True)

        assert isinstance(manager1, UnifiedDataManager)
        assert manager1 is manager2  # 应该是同一个实例

    def test_get_unified_data_manager_non_singleton(self):
        """测试非单例模式获取增强数据管理器"""
        # 测试非单例模式
        manager1 = DataManagerFactory.get_unified_data_manager(
            singleton=False, instance_key="test1"
        )
        manager2 = DataManagerFactory.get_unified_data_manager(
            singleton=False, instance_key="test2"
        )

        assert isinstance(manager1, UnifiedDataManager)
        assert isinstance(manager2, UnifiedDataManager)
        assert manager1 is not manager2  # 应该是不同实例

    def test_get_unified_data_manager_with_key(self):
        """测试使用实例键获取管理器"""
        # 使用相同键应该返回相同实例
        manager1 = DataManagerFactory.get_unified_data_manager(
            singleton=False, instance_key="test_key"
        )
        manager2 = DataManagerFactory.get_unified_data_manager(
            singleton=False, instance_key="test_key"
        )

        assert manager1 is manager2

    @patch("trad_data.loader.data_loader.DataLoader.get_instance")
    def test_get_data_loader_singleton(self, mock_get_instance):
        """测试单例模式获取数据加载器"""
        mock_loader = MagicMock(spec=DataLoader)
        mock_get_instance.return_value = mock_loader

        loader = DataManagerFactory.get_data_loader(singleton=True)

        assert loader is mock_loader
        mock_get_instance.assert_called_once()

    def test_get_data_loader_non_singleton(self):
        """测试非单例模式获取数据加载器"""
        loader1 = DataManagerFactory.get_data_loader(singleton=False, instance_key="loader1")
        loader2 = DataManagerFactory.get_data_loader(singleton=False, instance_key="loader2")

        assert isinstance(loader1, DataLoader)
        assert isinstance(loader2, DataLoader)
        assert loader1 is not loader2

    def test_create_test_data_manager(self):
        """测试创建测试数据管理器"""
        test_manager = DataManagerFactory.create_test_data_manager(
            base_path="/tmp/test", cache_dir="/tmp/cache"
        )

        assert isinstance(test_manager, UnifiedDataManager)
        # 验证测试配置
        assert test_manager.base_path == "/tmp/test"
        assert test_manager.cache_dir == "/tmp/cache"

    def test_create_configured_manager_enhanced(self):
        """测试根据配置创建增强数据管理器"""
        config = {"base_path": "test_data", "cache_dir": "test_cache", "enable_cache": True}

        manager = DataManagerFactory.create_configured_manager(
            config=config, manager_type="enhanced"
        )

        assert isinstance(manager, UnifiedDataManager)
        assert manager.base_path == "test_data"
        assert manager.cache_dir == "test_cache"

    def test_create_configured_manager_loader(self):
        """测试根据配置创建数据加载器"""
        config = {"test_param": "test_value"}

        loader = DataManagerFactory.create_configured_manager(config=config, manager_type="loader")

        assert isinstance(loader, DataLoader)

    def test_create_configured_manager_invalid_type(self):
        """测试创建无效类型的管理器"""
        config = {}

        with pytest.raises(ValueError, match="不支持的管理器类型"):
            DataManagerFactory.create_configured_manager(config=config, manager_type="invalid")

    def test_reset_instances_specific(self):
        """测试重置特定实例"""
        # 创建多个实例
        DataManagerFactory.get_unified_data_manager(singleton=False, instance_key="test1")
        DataManagerFactory.get_unified_data_manager(singleton=False, instance_key="test2")

        # 验证实例存在
        info = DataManagerFactory.get_instance_info()
        assert "test1" in info
        assert "test2" in info

        # 重置特定实例
        DataManagerFactory.reset_instances("test1")

        # 验证只有test1被重置
        info = DataManagerFactory.get_instance_info()
        assert "test1" not in info
        assert "test2" in info

    def test_reset_instances_all(self):
        """测试重置所有实例"""
        # 创建多个实例
        DataManagerFactory.get_unified_data_manager(singleton=False, instance_key="test1")
        DataManagerFactory.get_data_loader(singleton=False, instance_key="loader1")

        # 验证实例存在
        info = DataManagerFactory.get_instance_info()
        assert len(info) > 0

        # 重置所有实例
        DataManagerFactory.reset_instances()

        # 验证所有实例被重置
        info = DataManagerFactory.get_instance_info()
        assert len(info) == 0

    def test_get_instance_info(self):
        """测试获取实例信息"""
        # 创建不同类型的实例
        DataManagerFactory.get_unified_data_manager(singleton=False, instance_key="manager1")
        DataManagerFactory.get_data_loader(singleton=False, instance_key="loader1")

        info = DataManagerFactory.get_instance_info()

        assert "manager1" in info
        assert "loader1" in info
        assert info["manager1"] == "UnifiedDataManager"
        assert info["loader1"] == "DataLoader"

    def test_configure_for_testing(self):
        """测试配置测试模式"""
        # 创建一些实例
        DataManagerFactory.get_unified_data_manager(singleton=False, instance_key="test")

        # 验证实例存在
        info = DataManagerFactory.get_instance_info()
        assert len(info) > 0

        # 配置测试模式
        DataManagerFactory.configure_for_testing()

        # 验证实例被清理
        info = DataManagerFactory.get_instance_info()
        assert len(info) == 0


class TestConvenienceFunctions:
    """便捷函数测试类"""

    def setup_method(self):
        """每个测试方法前的设置"""
        DataManagerFactory.reset_instances()

    def teardown_method(self):
        """每个测试方法后的清理"""
        DataManagerFactory.reset_instances()

    def test_get_data_manager(self):
        """测试get_data_manager便捷函数"""
        manager = get_data_manager(singleton=False)
        assert isinstance(manager, UnifiedDataManager)

    @patch("trad_data.loader.data_loader.DataLoader.get_instance")
    def test_get_loader(self, mock_get_instance):
        """测试get_loader便捷函数"""
        mock_loader = MagicMock(spec=DataLoader)
        mock_get_instance.return_value = mock_loader

        loader = get_loader(singleton=True)
        assert loader is mock_loader

    def test_create_test_manager(self):
        """测试create_test_manager便捷函数"""
        test_manager = create_test_manager(base_path="/tmp/test")
        assert isinstance(test_manager, UnifiedDataManager)
        assert test_manager.base_path == "/tmp/test"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
