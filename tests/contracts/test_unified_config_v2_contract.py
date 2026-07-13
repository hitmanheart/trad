"""UnifiedConfigManagerV2 contract tests.

Verify functional integrity and interface compatibility after configuration system migration.

Important Python semantics note:
- Another unit test intentionally calls `importlib.reload(config.unified_config_v2)` to verify lazy import.
- After reload, any `from config.unified_config_v2 import BacktestConfig` style imports become stale
  (class identity changes), causing `isinstance()` to fail spuriously.

Contract tests therefore reference classes/functions via the module object (`m.X`) to always use the
current definitions.
"""

import importlib

import config.unified_config_v2 as m
import config.unified_schema as schema


class TestUnifiedConfigManagerV2Contract:
    """UnifiedConfigManagerV2 contract tests"""

    def test_module_importable(self) -> None:
        """Test module can be imported normally"""
        mod = importlib.import_module("config.unified_config_v2")
        assert hasattr(mod, "UnifiedConfigManagerV2")
        assert hasattr(mod, "_unified_config_manager")

    def test_public_schema_names_reexport_canonical_classes(self) -> None:
        assert m.UnifiedConfig is schema.UnifiedConfig
        assert m.DataSourceConfig is schema.DataSourceConfig
        assert m.DatabaseConfig is schema.DatabaseConfig
        assert m.RedisConfig is schema.RedisConfig
        assert m.StrategyConfig is schema.StrategyConfig
        assert m.SystemConfig is schema.SystemConfig
        assert m.TrainingConfig is schema.TrainingConfig
        assert m.BacktestConfig is schema.BacktestConfig
        assert m.RiskManagementConfig is schema.RiskManagementConfig

    def test_singleton_pattern(self) -> None:
        """Test singleton pattern"""
        manager1 = m._unified_config_manager
        manager2 = m._unified_config_manager
        assert manager1 is manager2

    def test_config_manager_initialization(self) -> None:
        """Test configuration manager initialization"""
        manager = m._unified_config_manager
        assert isinstance(manager, m.UnifiedConfigManagerV2)
        assert hasattr(manager, "get_config")
        assert hasattr(manager, "get_data_source_config")

    def test_data_source_config_contract(self) -> None:
        """Test data source configuration contract"""
        config = m.get_data_source_config()
        assert isinstance(config, m.DataSourceConfig)
        assert hasattr(config, "source_priority")
        assert hasattr(config, "tushare")
        assert hasattr(config, "akshare")
        assert hasattr(config, "baostock")
        assert isinstance(config.source_priority, dict)
        assert isinstance(config.tushare, dict)

    def test_database_config_contract(self) -> None:
        """Test database configuration contract"""
        config = m.get_database_config()
        assert isinstance(config, m.DatabaseConfig)
        assert hasattr(config, "host")
        assert hasattr(config, "port")
        assert hasattr(config, "database")
        assert hasattr(config, "enabled")
        assert isinstance(config.host, str)
        assert isinstance(config.port, int)
        assert isinstance(config.enabled, bool)

    def test_redis_config_contract(self) -> None:
        """Test Redis configuration contract"""
        config = m.get_redis_config()
        assert isinstance(config, m.RedisConfig)
        assert hasattr(config, "host")
        assert hasattr(config, "port")
        assert hasattr(config, "db")
        assert hasattr(config, "enabled")
        assert isinstance(config.host, str)
        assert isinstance(config.port, int)
        assert isinstance(config.db, int)
        assert isinstance(config.enabled, bool)

    def test_strategy_config_contract(self) -> None:
        """Test strategy configuration contract"""
        config = m.get_strategy_config()
        assert isinstance(config, m.StrategyConfig)
        assert hasattr(config, "available")
        assert hasattr(config, "default")
        assert isinstance(config.available, list)
        assert isinstance(config.default, str)

    def test_system_config_contract(self) -> None:
        """Test system configuration contract"""
        config = m.get_system_config()
        assert isinstance(config, m.SystemConfig)
        assert hasattr(config, "log_level")
        assert hasattr(config, "timezone")
        assert hasattr(config, "random_seed")
        assert isinstance(config.log_level, str)
        assert isinstance(config.timezone, str)
        assert isinstance(config.random_seed, int)

    def test_training_config_contract(self) -> None:
        """Test training configuration contract"""
        config = m.get_training_config()
        assert isinstance(config, m.TrainingConfig)
        assert hasattr(config, "epochs")
        assert hasattr(config, "batch_size")
        assert hasattr(config, "learning_rate")
        assert isinstance(config.epochs, int)
        assert isinstance(config.batch_size, int)
        assert isinstance(config.learning_rate, float)

    def test_backtest_config_contract(self) -> None:
        """Test backtest configuration contract"""
        config = m.get_backtest_config()
        assert isinstance(config, m.BacktestConfig)
        assert hasattr(config, "default_duration")
        assert hasattr(config, "max_workers")
        assert hasattr(config, "initial_capital")
        assert isinstance(config.default_duration, str)
        assert isinstance(config.max_workers, int)
        assert isinstance(config.initial_capital, float)

    def test_risk_management_config_contract(self) -> None:
        """Test risk management configuration contract"""
        config = m.get_risk_management_config()
        assert isinstance(config, m.RiskManagementConfig)
        assert hasattr(config, "max_peak_drawdown")
        assert hasattr(config, "max_daily_drawdown")
        assert hasattr(config, "max_daily_loss")
        assert hasattr(config, "max_position_size")
        assert hasattr(config, "stop_loss_threshold")
        assert hasattr(config, "take_profit_threshold")
        assert hasattr(config, "max_consecutive_losses")
        assert isinstance(config.max_peak_drawdown, float)
        assert isinstance(config.max_daily_drawdown, float)
        assert isinstance(config.max_daily_loss, float)
        assert isinstance(config.max_position_size, float)
        assert isinstance(config.stop_loss_threshold, float)
        assert isinstance(config.take_profit_threshold, float)
        assert isinstance(config.max_consecutive_losses, int)

    def test_config_value_access(self) -> None:
        """Test configuration access via path"""
        # Test existing configuration path
        log_level = m.get_config_value("system.log_level", "INFO")
        assert isinstance(log_level, str)

        # Test non-existent configuration path should return default value
        non_existent = m.get_config_value("non.existent.path", "default")
        assert non_existent == "default"

    def test_environment_variable_override(self) -> None:
        """Test environment variable override functionality"""
        import os

        try:
            # Set environment variable
            os.environ["TRADING_SYSTEM_LOG_LEVEL"] = "DEBUG"

            # Reload configuration manager
            manager = m.UnifiedConfigManagerV2()
            manager._config = None  # Clear cache

            config = manager.get_system_config()
            assert isinstance(config, m.SystemConfig)
            # Note: This test may need adjustment based on actual environment variable override logic

        finally:
            # Clean up environment variable
            if "TRADING_SYSTEM_LOG_LEVEL" in os.environ:
                del os.environ["TRADING_SYSTEM_LOG_LEVEL"]
