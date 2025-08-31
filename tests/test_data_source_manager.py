import unittest

from unittest.mock import patch


class TestDataSourceManager(unittest.TestCase):
    def setUp(self):
        from config.config_manager import ConfigManager
        from trad_data.loader.data_source_manager import DataSourceManager

        # Reset singletons to ensure test isolation
        DataSourceManager.reset_instance()
        ConfigManager.reset_instance()

        # Mock ConfigManager
        self.mock_cm_patcher = patch("config.config_manager.ConfigManager")
        mock_config_manager = self.mock_cm_patcher.start()
        self.addCleanup(self.mock_cm_patcher.stop)
        self.mock_cm = mock_config_manager.get_instance()

    def test_singleton_instance(self):
        from trad_data.loader.data_source_manager import DataSourceManager

        # Test that get_instance returns the same object
        instance1 = DataSourceManager.get_instance(config_manager=self.mock_cm)
        instance2 = DataSourceManager.get_instance(config_manager=self.mock_cm)
        self.assertIs(instance1, instance2)

    def test_get_source_priority_from_config(self):
        from trad_data.loader.data_source_manager import DataSourceManager

        # Test that source priority is correctly read from config
        self.mock_cm.get_config.return_value = {
            "data_sources": {
                "source_priority": {
                    "stock_daily": ["tushare", "baostock"],
                }
            }
        }
        manager = DataSourceManager.get_instance(config_manager=self.mock_cm)
        priority = manager.get_source_priority("stock_daily")
        self.assertEqual(priority, ["tushare", "baostock"])

    def test_get_source_priority_fallback(self):
        from trad_data.loader.data_source_manager import DataSourceManager

        # Test fallback to default priority when config is missing
        self.mock_cm.get_config.return_value = {}
        manager = DataSourceManager.get_instance(config_manager=self.mock_cm)
        # The default priority is ["akshare", "tushare", "baostock"]
        priority = manager.get_source_priority("stock_daily")
        self.assertEqual(priority, ["akshare", "tushare", "baostock"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
