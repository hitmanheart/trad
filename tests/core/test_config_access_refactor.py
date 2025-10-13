"""
配置访问重构相关的单元测�?
测试重构后的配置访问方法是否正常工作，确保：
1. UnifiedDataManager 的统一配置访问方法
2. DataLoader 的依赖注入配置访�?3. 向后兼容�?"""

import unittest
from unittest.mock import Mock, patch

from config.unified_config_v2 import DataSourceConfig
from trad_data.loader.data_loader import DataLoader
from zinfra.persistence.unified_data_manager import UnifiedDataManager


class TestConfigAccessRefactor(unittest.TestCase):
    """配置访问重构测试�?""

    def setUp(self):
        """测试前准�?""
        self.mock_config = {
            "data_sources": {
                "tushare": {
                    "token": "test_token",
                    "enabled": True
                }
            }
        }
        # 创建 DataSourceConfig 对象用于 mock
        self.mock_data_source_config = DataSourceConfig(
            source_priority={"default": ["tushare"]},
            tushare={"token": "test_token", "enabled": True},
            akshare={},
            baostock={}
        )

    @patch('zinfra.persistence.unified_data_manager.get_technical_indicators')
    @patch('config.unified_config_v2.get_data_source_config')
    def test_unified_data_manager_config_access(self, mock_config, mock_indicators):
        """测试 UnifiedDataManager 的统一配置访问方法"""
        # 设置 mock
        mock_config.return_value = self.mock_data_source_config
        mock_indicators.return_value = {}

        # 创建 UnifiedDataManager 实例
        manager = UnifiedDataManager()

        # 测试配置访问
        config = manager._get_data_sources_config()

        # 验证配置正确获取
        self.assertIsInstance(config, dict)
        self.assertEqual(config["tushare"]["token"], "test_token")
        # 由于 UnifiedDataManager 初始化时可能多次调用配置，不检查调用次�?
    @patch('zinfra.persistence.unified_data_manager.get_technical_indicators')
    @patch('trad_data.sources.tushare.tushare_config.TushareConfig.from_unified_config')
    @patch('trad_data.sources.tushare.tushare_loader.TushareLoader')
    @patch('config.unified_config_v2.get_data_source_config')
    def test_unified_data_manager_create_tushare_loader(
        self, mock_config, mock_tushare_loader, mock_tushare_config, mock_indicators
    ):
        """测试 UnifiedDataManager 创建 Tushare 加载�?""
        # 设置 mock
        mock_config.return_value = self.mock_data_source_config
        mock_indicators.return_value = {}
        mock_tushare_config.return_value = Mock()
        mock_loader_instance = Mock()
        mock_tushare_loader.return_value = mock_loader_instance

        # 创建 UnifiedDataManager 实例
        manager = UnifiedDataManager()

        # 测试创建 Tushare 加载�?        loader = manager._create_tushare_loader()

        # 验证加载器创建成�?        self.assertEqual(loader, mock_loader_instance)
        # 由于 UnifiedDataManager 初始化时可能多次调用配置，不检查调用次�?        mock_tushare_config.assert_called_once()
        mock_tushare_loader.assert_called_once()

    def test_data_loader_with_injected_config(self):
        """测试 DataLoader 使用注入的配�?""
        # 创建 DataLoader 实例，注入配�?        data_loader = DataLoader(
            source="tushare",
            data_sources_config=self.mock_config["data_sources"]
        )

        # 测试 _get_data_sources_config 方法
        config = data_loader._get_data_sources_config()

        # 验证使用注入的配�?        self.assertEqual(config, self.mock_config["data_sources"])

    @patch('config.unified_config_v2.get_data_source_config')
    def test_data_loader_fallback_to_env_loader(self, mock_config):
        """测试 DataLoader 在没有注入配置时回退到统一配置系统"""
        # 设置 mock
        mock_config.return_value = self.mock_data_source_config

        # 创建 DataLoader 实例，不注入配置
        data_loader = DataLoader(source="tushare")

        # 测试 _get_data_sources_config 方法
        config = data_loader._get_data_sources_config()

        # 验证回退到统一配置系统，返回的是字�?        self.assertIsInstance(config, dict)
        self.assertEqual(config["tushare"]["token"], "test_token")
        mock_config.assert_called_once()

    @patch('trad_data.sources.tushare.tushare_config.TushareConfig.from_unified_config')
    @patch('trad_data.sources.tushare.tushare_loader.TushareLoader')
    def test_data_loader_get_loader_with_injected_config(
        self, mock_tushare_loader, mock_tushare_config
    ):
        """测试 DataLoader �?_get_loader 方法使用注入的配�?""
        # 设置 mock
        mock_tushare_config.return_value = Mock()
        mock_loader_instance = Mock()
        mock_tushare_loader.return_value = mock_loader_instance

        # 创建 DataLoader 实例，注入配�?        data_loader = DataLoader(
            source="tushare",
            data_sources_config=self.mock_config["data_sources"]
        )

        # 测试 _get_loader 方法
        loader = data_loader._get_loader("tushare")

        # 验证使用注入的配置创建加载器
        self.assertEqual(loader, mock_loader_instance)
        mock_tushare_config.assert_called_once_with(self.mock_config["data_sources"])

    @patch('zinfra.persistence.unified_data_manager.get_technical_indicators')
    @patch('zinfra.persistence.unified_data_manager_factory.get_loader')
    @patch('zinfra.config.data_source_helper.get_preferred_data_source')
    def test_unified_data_manager_passes_config_to_data_loader(
        self, mock_get_preferred_source, mock_get_loader, mock_indicators
    ):
        """测试 UnifiedDataManager 在创�?DataLoader 时传入配�?""
        # 设置 mock
        mock_get_preferred_source.return_value = "tushare"
        mock_loader_instance = Mock()
        mock_get_loader.return_value = mock_loader_instance
        mock_indicators.return_value = Mock()

        with patch.object(UnifiedDataManager, '_get_data_sources_config') as mock_get_config:
            mock_get_config.return_value = self.mock_config["data_sources"]

            # 创建 UnifiedDataManager 实例
            UnifiedDataManager()

            # 验证 get_loader 被正确调用，包含配置参数
            mock_get_loader.assert_called_once_with(
                singleton=True,
                source="tushare",
                data_sources_config=self.mock_config["data_sources"]
            )

    def test_backward_compatibility(self):
        """测试向后兼容�?- 不传入配置参数时仍能正常工作"""
        # 创建 DataLoader 实例，不传入任何配置
        data_loader = DataLoader()

        # 验证实例创建成功
        self.assertIsInstance(data_loader, DataLoader)
        self.assertIsNone(data_loader._data_sources_config)


if __name__ == "__main__":
    unittest.main()
