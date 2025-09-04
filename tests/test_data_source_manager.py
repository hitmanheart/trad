import unittest

from unittest.mock import patch

from config.config_manager import ConfigManager

# Assuming DataSourceManager and ConfigManager paths from context
# This might need adjustment if the actual project structure is different.
from trad_data.loader.data_source_manager import DataSourceManager


class TestDataSourceManager(unittest.TestCase):
    def setUp(self):
        """Set up test environment before each test."""
        # Reset singletons to ensure test isolation
        DataSourceManager.reset_instance()
        ConfigManager.reset_instance()

        # Mock ConfigManager using patch
        self.mock_cm_patcher = patch("trad_data.loader.data_source_manager.ConfigManager")
        self.mock_cm_class = self.mock_cm_patcher.start()
        # Get the singleton instance mock
        self.mock_cm_instance = self.mock_cm_class.get_instance.return_value
        self.addCleanup(self.mock_cm_patcher.stop)

    def test_singleton_instance(self):
        """Test that get_instance returns the same object (singleton pattern)."""
        instance1 = DataSourceManager.get_instance()
        instance2 = DataSourceManager.get_instance()
        self.assertIs(instance1, instance2)

    def test_get_source_priority_from_config(self):
        """Test that source priority is correctly read from the configuration."""
        mock_config = {
            "data_sources": {
                "source_priority": {
                    "stock_daily": ["tushare", "baostock"],
                },
            },
        }
        self.mock_cm_instance.get_config.return_value = mock_config

        manager = DataSourceManager.get_instance()
        priority = manager.get_source_priority("stock_daily")
        self.assertEqual(priority, ["tushare", "baostock"])

    def test_get_source_priority_fallback(self):
        """Test fallback to default priority when the specific config is missing."""
        # Simulate an empty config
        self.mock_cm_instance.get_config.return_value = {}

        manager = DataSourceManager.get_instance()
        # The default priority is defined in DataSourceManager
        priority = manager.get_source_priority("stock_daily")

        # This default value is based on the broken file's content.
        # It might need to be updated if the default has changed.
        default_priority = ["tushare", "akshare", "baostock"]
        self.assertEqual(priority, default_priority)


if __name__ == "__main__":
    unittest.main()
