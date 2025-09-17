#!/usr/bin/env python3
"""
统一配置管理测试
验证配置整合和统一访问接口的正确性
"""

import json
from unittest.mock import mock_open, patch

import pytest

# 导入待测试的模块
from config.unified_config import (
    UnifiedConfigManager,
    get_backtest_config,
    get_config,
    get_mongodb_config,
    get_redis_config,
    get_strategy_config,
    reload_config,
)


class TestUnifiedConfigManager:
    """统一配置管理器测试"""

    @pytest.fixture
    def sample_config(self):
        """示例配置数据"""
        return {
            "data_sources": {
                "source_priority": {"stock_daily": ["tushare", "akshare", "baostock"]},
                "tushare": {"token": "test_token", "rate_limit": 1000},
            },
            "strategies": {
                "available": ["trader_opportunistic", "trader_stable"],
                "default": "trader_opportunistic",
            },
            "redis": {"host": "redis", "port": 6379, "enabled": True, "db": 0},
            "mongodb": {
                "host": "mongo",
                "port": 27017,
                "database": "trading_system",
                "enabled": True,
            },
            "backtest": {"default_duration": "3y", "max_workers": 4},
            "training": {"epochs": 100, "batch_size": 32, "learning_rate": 0.001},
            "strategy_configs": {"simple_trader_config": {"backtest": {"initial_capital": 100000}}},
            "hpo_configs": {
                "mock_hpo_config": {"study_name": "mock_study", "direction": "maximize"}
            },
            "minute_data": {"minute_data_settings": {"enabled": True, "permission_level": "trial"}},
            "redis_sizing": {"configs": {"production": {"memory_limit": "2GB"}}},
            "log_level": "INFO",
        }

    @pytest.fixture
    def config_manager(self, sample_config):
        """配置管理器实例"""
        # 重置单例和缓存
        UnifiedConfigManager._instance = None
        if hasattr(UnifiedConfigManager, "_config_cache"):
            UnifiedConfigManager._config_cache = None

        manager = UnifiedConfigManager()
        # 清除实例级别的缓存
        manager._config_cache = None

        with patch.object(manager, "_load_config", return_value=sample_config):
            yield manager

        # 测试后清理
        manager._config_cache = None

    def test_singleton_pattern(self):
        """测试单例模式"""
        manager1 = UnifiedConfigManager()
        manager2 = UnifiedConfigManager()
        assert manager1 is manager2

    def test_get_config_full(self, config_manager, sample_config):
        """测试获取完整配置"""
        config = config_manager.get_config()
        assert config == sample_config

    def test_get_config_with_key_path(self, config_manager):
        """测试通过键路径获取配置"""
        # 测试简单键
        log_level = config_manager.get_config("log_level")
        assert log_level == "INFO"

        # 测试嵌套键
        redis_host = config_manager.get_config("redis.host")
        assert redis_host == "redis"

        # 测试深层嵌套键
        tushare_rate_limit = config_manager.get_config("data_sources.tushare.rate_limit")
        assert tushare_rate_limit == 1000

    def test_get_config_with_default(self, config_manager):
        """测试获取不存在的配置时返回默认值"""
        # 不存在的键
        value = config_manager.get_config("nonexistent.key", "default_value")
        assert value == "default_value"

        # 存在的键不应返回默认值
        value = config_manager.get_config("log_level", "default_value")
        assert value == "INFO"

    def test_get_redis_config(self, config_manager):
        """测试获取Redis配置"""
        redis_config = config_manager.get_redis_config()
        expected = {"host": "redis", "port": 6379, "enabled": True, "db": 0}
        assert redis_config == expected

    def test_get_mongodb_config(self, config_manager):
        """测试获取MongoDB配置"""
        mongodb_config = config_manager.get_mongodb_config()
        expected = {"host": "mongo", "port": 27017, "database": "trading_system", "enabled": True}
        assert mongodb_config == expected

    def test_get_strategy_config(self, config_manager):
        """测试获取策略配置"""
        # 获取所有策略配置
        all_strategies = config_manager.get_strategy_config()
        assert "available" in all_strategies
        assert "default" in all_strategies

        # 获取特定策略配置（从strategy_configs）
        simple_trader = config_manager.get_strategy_config("simple_trader_config")
        assert "backtest" in simple_trader
        assert simple_trader["backtest"]["initial_capital"] == 100000

    def test_get_hpo_config(self, config_manager):
        """测试获取HPO配置"""
        # 获取所有HPO配置
        all_hpo = config_manager.get_hpo_config()
        assert "mock_hpo_config" in all_hpo

        # 获取特定HPO配置
        mock_hpo = config_manager.get_hpo_config("mock_hpo_config")
        assert mock_hpo["study_name"] == "mock_study"
        assert mock_hpo["direction"] == "maximize"

    def test_get_minute_data_config(self, config_manager):
        """测试获取分钟数据配置"""
        minute_config = config_manager.get_minute_data_config()
        assert "minute_data_settings" in minute_config
        assert minute_config["minute_data_settings"]["enabled"] is True

    def test_get_redis_sizing_config(self, config_manager):
        """测试获取Redis容量规划配置"""
        redis_sizing = config_manager.get_redis_sizing_config()
        assert "configs" in redis_sizing
        assert "production" in redis_sizing["configs"]

    def test_get_backtest_config(self, config_manager):
        """测试获取回测配置"""
        backtest_config = config_manager.get_backtest_config()
        assert backtest_config["default_duration"] == "3y"
        assert backtest_config["max_workers"] == 4

    def test_get_training_config(self, config_manager):
        """测试获取训练配置"""
        training_config = config_manager.get_training_config()
        assert training_config["epochs"] == 100
        assert training_config["batch_size"] == 32
        assert training_config["learning_rate"] == 0.001

    def test_boolean_helpers(self, config_manager):
        """测试布尔值辅助方法"""
        assert config_manager.is_redis_enabled() is True
        assert config_manager.is_mongodb_enabled() is True

    def test_get_default_strategy(self, config_manager):
        """测试获取默认策略"""
        default_strategy = config_manager.get_default_strategy()
        assert default_strategy == "trader_opportunistic"

    def test_get_available_strategies(self, config_manager):
        """测试获取可用策略列表"""
        strategies = config_manager.get_available_strategies()
        assert "trader_opportunistic" in strategies
        assert "trader_stable" in strategies

    def test_fallback_config(self):
        """测试回退配置"""
        with patch("builtins.open", side_effect=FileNotFoundError()):
            manager = UnifiedConfigManager()
            manager.reload_config()

            # 应该返回回退配置
            config = manager.get_config()
            assert "data_sources" in config
            assert "strategies" in config
            assert "redis" in config
            assert "mongodb" in config

    def test_reload_config(self, config_manager):
        """测试重新加载配置"""
        # 第一次获取配置
        config1 = config_manager.get_config("log_level")
        assert config1 == "INFO"

        # 重新加载配置
        config_manager.reload_config()

        # 再次获取配置（应该重新从文件加载）
        config2 = config_manager.get_config("log_level")
        assert config2 == "INFO"


class TestConvenienceFunctions:
    """便捷函数测试"""

    @pytest.fixture
    def sample_config(self):
        return {
            "redis": {"host": "redis", "port": 6379, "enabled": True, "db": 0},
            "mongodb": {
                "host": "mongo",
                "port": 27017,
                "database": "trading_system",
                "enabled": True,
            },
            "strategies": {"default": "trader_opportunistic"},
            "backtest": {"default_duration": "3y", "max_workers": 4},
            "log_level": "INFO",
        }

    def test_convenience_functions(self, sample_config):
        """测试便捷函数"""
        with patch("builtins.open", mock_open(read_data=json.dumps(sample_config))):
            # 重新加载配置
            reload_config()

            # 测试便捷函数
            assert get_config("log_level") == "INFO"

            redis_config = get_redis_config()
            assert redis_config["host"] == "redis"

            mongodb_config = get_mongodb_config()
            assert mongodb_config["host"] == "mongo"

            strategy_config = get_strategy_config()
            assert strategy_config["default"] == "trader_opportunistic"

            backtest_config = get_backtest_config()
            assert backtest_config["default_duration"] == "3y"


class TestLegacyCompatibility:
    """遗留兼容性测试"""

    @pytest.fixture
    def sample_config(self):
        return {
            "data_sources": {
                "source_priority": {"stock_daily": ["tushare", "akshare", "baostock"]},
                "tushare": {"token": "test_token", "rate_limit": 1000},
            },
            "redis": {"host": "redis", "port": 6379, "enabled": True, "db": 0},
        }

    def test_legacy_functions(self, sample_config):
        """测试遗留兼容性函数"""
        from config.unified_config import (
            get_cache_config,
            get_data_source_priority,
            get_tushare_config,
        )

        with patch("builtins.open", mock_open(read_data=json.dumps(sample_config))):
            reload_config()

            # 测试数据源优先级
            priority = get_data_source_priority("stock_daily")
            assert priority == ["tushare", "akshare", "baostock"]

            # 测试Tushare配置
            tushare_config = get_tushare_config()
            assert tushare_config["token"] == "test_token"
            assert tushare_config["rate_limit"] == 1000

            # 测试缓存配置
            cache_config = get_cache_config()
            assert "redis" in cache_config
            assert cache_config["ttl_seconds"] == 3600


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
