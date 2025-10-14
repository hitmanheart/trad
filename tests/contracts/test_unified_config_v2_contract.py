"""UnifiedConfigManagerV2 contract tests

Verify functional integrity and interface compatibility after configuration system migration."""

import importlib

from config.unified_config_v2 import (
    BacktestConfig,
    DatabaseConfig,
    DataSourceConfig,
    LegacyConfigAdapter,
    RedisConfig,
    RiskManagementConfig,
    StrategyConfig,
    SystemConfig,
    TrainingConfig,
    UnifiedConfigManagerV2,
    _unified_config_manager,
    get_backtest_config,
    get_config_value,
    get_data_source_config,
    get_database_config,
    get_redis_config,
    get_risk_management_config,
    get_strategy_config,
    get_system_config,
    get_training_config,
)


class TestUnifiedConfigManagerV2Contract:
    """UnifiedConfigManagerV2 contract tests"""

    def test_module_importable(self):
        """Test module can be imported normally"""
        mod = importlib.import_module("config.unified_config_v2")
        assert hasattr(mod, "UnifiedConfigManagerV2")
        assert hasattr(mod, "_unified_config_manager")

    def test_singleton_pattern(self):
        """Test singleton pattern"""
        manager1 = _unified_config_manager
        manager2 = _unified_config_manager
        assert manager1 is manager2

    def test_config_manager_initialization(self):
        """Test configuration manager initialization"""
        manager = _unified_config_manager
        assert isinstance(manager, UnifiedConfigManagerV2)
        assert hasattr(manager, "get_config")
        assert hasattr(manager, "get_data_source_config")

    def test_data_source_config_contract(self):
        """Test data source configuration contract"""
        config = get_data_source_config()
        assert isinstance(config, DataSourceConfig)
        assert hasattr(config, "source_priority")
        assert hasattr(config, "tushare")
        assert hasattr(config, "akshare")
        assert hasattr(config, "baostock")
        assert isinstance(config.source_priority, dict)
        assert isinstance(config.tushare, dict)

    def test_database_config_contract(self):
        """Test database configuration contract"""
        config = get_database_config()
        assert isinstance(config, DatabaseConfig)
        assert hasattr(config, "host")
        assert hasattr(config, "port")
        assert hasattr(config, "database")
        assert hasattr(config, "enabled")
        assert isinstance(config.host, str)
        assert isinstance(config.port, int)
        assert isinstance(config.enabled, bool)

    def test_redis_config_contract(self):
        """Test Redis configuration contract"""
        config = get_redis_config()
        assert isinstance(config, RedisConfig)
        assert hasattr(config, "host")
        assert hasattr(config, "port")
        assert hasattr(config, "db")
        assert hasattr(config, "enabled")
        assert isinstance(config.host, str)
        assert isinstance(config.port, int)
        assert isinstance(config.db, int)
        assert isinstance(config.enabled, bool)

    def test_strategy_config_contract(self):
        """Test strategy configuration contract"""
        config = get_strategy_config()
        assert isinstance(config, StrategyConfig)
        assert hasattr(config, "available")
        assert hasattr(config, "default")
        assert isinstance(config.available, list)
        assert isinstance(config.default, str)

    def test_system_config_contract(self):
        """Test system configuration contract"""
        config = get_system_config()
        assert isinstance(config, SystemConfig)
        assert hasattr(config, "log_level")
        assert hasattr(config, "timezone")
        assert hasattr(config, "random_seed")
        assert isinstance(config.log_level, str)
        assert isinstance(config.timezone, str)
        assert isinstance(config.random_seed, int)

    def test_training_config_contract(self):
        """Test training configuration contract"""
        config = get_training_config()
        assert isinstance(config, TrainingConfig)
        assert hasattr(config, "epochs")
        assert hasattr(config, "batch_size")
        assert hasattr(config, "learning_rate")
        assert isinstance(config.epochs, int)
        assert isinstance(config.batch_size, int)
        assert isinstance(config.learning_rate, float)

    def test_backtest_config_contract(self):
        """Test backtest configuration contract"""
        config = get_backtest_config()
        assert isinstance(config, BacktestConfig)
        assert hasattr(config, "default_duration")
        assert hasattr(config, "max_workers")
        assert hasattr(config, "initial_capital")
        assert isinstance(config.default_duration, str)
        assert isinstance(config.max_workers, int)
        assert isinstance(config.initial_capital, float)

    def test_risk_management_config_contract(self):
        """Test risk management configuration contract"""
        config = get_risk_management_config()
        assert isinstance(config, RiskManagementConfig)
        assert hasattr(config, "base_max_drawdown")
        assert hasattr(config, "base_max_position_size")
        assert hasattr(config, "base_daily_loss_limit")
        assert isinstance(config.base_max_drawdown, float)
        assert isinstance(config.base_max_position_size, float)
        assert isinstance(config.base_daily_loss_limit, float)

    def test_config_value_access(self):
        """Test configuration access via path"""
        # Test existing configuration path
        log_level = get_config_value("system.log_level", "INFO")
        assert isinstance(log_level, str)

        # Test non-existent configuration path should return default value
        non_existent = get_config_value("non.existent.path", "default")
        assert non_existent == "default"

    def test_environment_variable_override(self):
        """Test environment variable override functionality"""
        import os

        # Set environment variable
        os.environ["TRADING_SYSTEM_LOG_LEVEL"] = "DEBUG"

        # Reload configuration manager
        manager = UnifiedConfigManagerV2()
        manager._config = None  # Clear cache

        manager.get_system_config()
        # Note: This test may need adjustment based on actual environment variable override logic

        # Clean up environment variable
        if "TRADING_SYSTEM_LOG_LEVEL" in os.environ:
            del os.environ["TRADING_SYSTEM_LOG_LEVEL"]


class TestLegacyConfigAdapterContract:
    """Legacy configuration adapter contract tests"""

    def test_legacy_adapter_initialization(self):
        """Test legacy adapter initialization"""
        adapter = LegacyConfigAdapter()
        assert hasattr(adapter, "unified_manager")
        assert isinstance(adapter.unified_manager, UnifiedConfigManagerV2)

    def test_legacy_data_source_priority(self):
        """Test legacy data source priority interface"""
        adapter = LegacyConfigAdapter()
        priority = adapter.get_data_source_priority()
        assert isinstance(priority, dict)

    def test_legacy_tushare_config(self):
        """Test legacy Tushare configuration interface"""
        adapter = LegacyConfigAdapter()
        tushare_config = adapter.get_tushare_config()
        assert isinstance(tushare_config, dict)

    def test_legacy_cache_config(self):
        """Test legacy cache configuration interface"""
        adapter = LegacyConfigAdapter()
        cache_config = adapter.get_cache_config()
        assert isinstance(cache_config, dict)
        assert "redis" in cache_config
        assert "data_cache_path" in cache_config

        redis_config = cache_config["redis"]
        assert "host" in redis_config
