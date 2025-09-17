#!/usr/bin/env python3
"""
配置管理集成测试
使用实际配置文件验证统一配置接口
"""

from pathlib import Path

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


class TestConfigIntegration:
    """配置管理集成测试"""

    @pytest.fixture(autouse=True)
    def setup(self):
        """测试前重新加载配置"""
        reload_config()

    def test_config_file_exists(self):
        """测试配置文件存在"""
        config_path = Path("config/config.json")
        assert config_path.exists(), "配置文件不存在"

    def test_get_full_config(self):
        """测试获取完整配置"""
        config = get_config()
        assert isinstance(config, dict), "配置应该是字典类型"
        assert "data_sources" in config, "配置应包含data_sources"
        assert "strategies" in config, "配置应包含strategies"

    def test_get_data_sources_config(self):
        """测试获取数据源配置"""
        data_sources = get_config("data_sources")
        assert isinstance(data_sources, dict), "数据源配置应该是字典"
        assert "source_priority" in data_sources, "应包含source_priority"
        assert "tushare" in data_sources, "应包含tushare配置"

        # 测试Tushare配置
        tushare_config = get_config("data_sources.tushare")
        assert "token" in tushare_config, "Tushare配置应包含token"
        assert "rate_limit" in tushare_config, "Tushare配置应包含rate_limit"
        assert isinstance(tushare_config["rate_limit"], int), "rate_limit应该是整数"

    def test_get_redis_config(self):
        """测试获取Redis配置"""
        redis_config = get_redis_config()
        assert isinstance(redis_config, dict), "Redis配置应该是字典"

        # 检查必要的Redis配置项
        if redis_config:  # 如果Redis配置存在
            assert "host" in redis_config or "enabled" in redis_config, "Redis配置应包含基本信息"

    def test_get_mongodb_config(self):
        """测试获取MongoDB配置"""
        mongodb_config = get_mongodb_config()
        assert isinstance(mongodb_config, dict), "MongoDB配置应该是字典"

        # 检查必要的MongoDB配置项
        if mongodb_config:  # 如果MongoDB配置存在
            assert "host" in mongodb_config or "enabled" in mongodb_config, (
                "MongoDB配置应包含基本信息"
            )

    def test_get_strategy_config(self):
        """测试获取策略配置"""
        strategy_config = get_strategy_config()
        assert isinstance(strategy_config, dict), "策略配置应该是字典"

        # 检查策略配置结构
        if "available" in strategy_config:
            assert isinstance(strategy_config["available"], list), "available应该是列表"

        if "default" in strategy_config:
            assert isinstance(strategy_config["default"], str), "default应该是字符串"

    def test_get_backtest_config(self):
        """测试获取回测配置"""
        backtest_config = get_backtest_config()
        assert isinstance(backtest_config, dict), "回测配置应该是字典"

    def test_get_config_with_default(self):
        """测试获取不存在的配置时返回默认值"""
        # 测试不存在的键
        value = get_config("nonexistent.key", "default_value")
        assert value == "default_value", "不存在的键应返回默认值"

        # 测试存在的键不应返回默认值
        data_sources = get_config("data_sources", "default_value")
        assert data_sources != "default_value", "存在的键不应返回默认值"
        assert isinstance(data_sources, dict), "data_sources应该是字典"

    def test_nested_key_access(self):
        """测试嵌套键访问"""
        # 测试多层嵌套访问
        source_priority = get_config("data_sources.source_priority")
        assert isinstance(source_priority, dict), "source_priority应该是字典"

        # 测试更深层的嵌套
        if "stock_daily" in source_priority:
            stock_daily_priority = get_config("data_sources.source_priority.stock_daily")
            assert isinstance(stock_daily_priority, list), "stock_daily优先级应该是列表"

    def test_unified_config_manager_singleton(self):
        """测试统一配置管理器的单例模式"""
        manager1 = UnifiedConfigManager()
        manager2 = UnifiedConfigManager()
        assert manager1 is manager2, "配置管理器应该是单例"

    def test_config_reload(self):
        """测试配置重新加载"""
        # 获取初始配置
        initial_config = get_config()

        # 重新加载配置
        reload_config()

        # 获取重新加载后的配置
        reloaded_config = get_config()

        # 配置内容应该相同（因为文件没有改变）
        assert initial_config == reloaded_config, "重新加载后配置应该相同"

    def test_config_structure_integrity(self):
        """测试配置结构完整性"""
        config = get_config()

        # 检查主要配置节点
        expected_sections = ["data_sources", "strategies"]
        for section in expected_sections:
            assert section in config, f"配置应包含{section}节点"

        # 检查数据源配置结构
        data_sources = config["data_sources"]
        assert "source_priority" in data_sources, "数据源配置应包含source_priority"

        # 检查策略配置结构
        strategies = config["strategies"]
        assert isinstance(strategies, dict), "策略配置应该是字典"

    def test_integrated_configs_exist(self):
        """测试整合的配置是否存在"""
        config = get_config()

        # 检查整合的配置节点
        integrated_sections = ["strategy_configs", "hpo_configs", "minute_data", "redis_sizing"]

        for section in integrated_sections:
            if section in config:
                assert isinstance(config[section], dict), f"{section}应该是字典类型"
                print(f"✓ 发现整合的配置节点: {section}")
            else:
                print(f"⚠ 未发现整合的配置节点: {section}")

    def test_legacy_compatibility(self):
        """测试遗留兼容性"""
        # 测试原有的配置访问方式仍然有效
        try:
            from config.unified_config import get_data_source_priority, get_tushare_config

            # 测试数据源优先级
            priority = get_data_source_priority("stock_daily")
            if priority:
                assert isinstance(priority, list), "数据源优先级应该是列表"

            # 测试Tushare配置
            tushare_config = get_tushare_config()
            if tushare_config:
                assert isinstance(tushare_config, dict), "Tushare配置应该是字典"

        except ImportError:
            pytest.skip("遗留兼容性函数未实现")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
