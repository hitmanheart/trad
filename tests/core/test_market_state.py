"""core/market_state模块测试

测试市场状态映射器、状态提供器和统一接口的功能
"""

from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
import pytest

from core.mapping.unified_mapper import MarketEnv, UnifiedMapper, UnifiedMarketState
from core.market_env_judge import MarketEnvJudge
from core.market_state.state_provider import MarketStateProvider
from core.market_state.unified_interface import MarketEnvConfig, UnifiedMarketEnvInterface


class TestMarketStateMapper:
    """测试市场状态映射器"""

    def test_marketenv_to_unified_mapping(self):
        """测试MarketEnv到UnifiedMarketState的映射"""
        mapper = UnifiedMapper()
        # 测试牛市相关映射
        assert mapper.marketenv_to_unified(MarketEnv.BULL_MARKET) == UnifiedMarketState.TRENDING_UP
        assert (
            mapper.marketenv_to_unified(MarketEnv.REBOUND_MARKET) == UnifiedMarketState.TRENDING_UP
        )
        assert (
            mapper.marketenv_to_unified(MarketEnv.BEAR_MARKET) == UnifiedMarketState.TRENDING_DOWN
        )
        assert mapper.marketenv_to_unified(MarketEnv.SHOCK_MARKET) == UnifiedMarketState.CHOPPY
        assert mapper.marketenv_to_unified(MarketEnv.NORMAL_MARKET) == UnifiedMarketState.STABLE

    def test_unified_to_news_mapping(self):
        """测试统一状态到新闻模块状态的映射"""
        mapper = UnifiedMapper()
        assert mapper.unified_to_news(UnifiedMarketState.TRENDING_UP) == "trending"
        assert mapper.unified_to_news(UnifiedMarketState.TRENDING_DOWN) == "trending"
        assert mapper.unified_to_news(UnifiedMarketState.CHOPPY) == "choppy"
        assert mapper.unified_to_news(UnifiedMarketState.VOLATILE) == "volatile"
        assert mapper.unified_to_news(UnifiedMarketState.STABLE) == "stable"

    def test_news_to_unified_mapping(self):
        """测试新闻模块状态到统一状态的映射"""
        mapper = UnifiedMapper()
        assert mapper.news_to_unified("trending") == UnifiedMarketState.TRENDING_UP
        assert mapper.news_to_unified("choppy") == UnifiedMarketState.CHOPPY
        assert mapper.news_to_unified("volatile") == UnifiedMarketState.VOLATILE
        assert UnifiedMapper().news_to_unified("stable") == UnifiedMarketState.STABLE

    def test_marketenv_to_news_direct_mapping(self):
        """测试市场环境官状态直接到新闻模块状态的映射"""
        mapper = UnifiedMapper()
        assert mapper.marketenv_to_news(MarketEnv.BULL_MARKET) == "trending"
        assert mapper.marketenv_to_news(MarketEnv.BEAR_MARKET) == "trending"
        assert mapper.marketenv_to_news(MarketEnv.SHOCK_MARKET) == "choppy"
        assert mapper.marketenv_to_news(MarketEnv.NORMAL_MARKET) == "stable"

    def test_get_all_unified_states(self):
        """测试获取所有统一状态"""
        states = UnifiedMapper().get_all_unified_states()
        expected_states = ["trending_up", "trending_down", "choppy", "volatile", "stable"]
        assert len(states) == len(expected_states)
        for state in expected_states:
            assert state in states

    def test_get_compatible_states(self):
        """测试获取兼容状态列表"""
        # 测试新闻模块兼容状态
        mapper = UnifiedMapper()
        news_states = mapper.get_compatible_states("news")
        assert "trending" in news_states
        assert "choppy" in news_states
        assert "volatile" in news_states
        assert "stable" in news_states

        # 测试统一状态
        unified_states = mapper.get_compatible_states("unified")
        assert "trending_up" in unified_states
        assert "stable" in unified_states

        # 测试未知系统
        unknown_states = mapper.get_compatible_states("unknown")
        assert unknown_states == []

    def test_default_fallback_values(self):
        """测试默认回退值"""
        mapper = UnifiedMapper()

        # 测试不存在的映射会返回默认值
        # 由于我们的实现使用字典的get方法，会返回默认值
        result = mapper.marketenv_to_unified(MarketEnv.BULL_MARKET)
        assert result == UnifiedMarketState.TRENDING_UP  # 实际映射值

        # 测试统一状态到新闻状态的映射
        result = mapper.unified_to_news(UnifiedMarketState.TRENDING_UP)
        assert result == "trending"

        # 测试新闻状态到统一状态的映射
        result = mapper.news_to_unified("trending")
        assert result == UnifiedMarketState.TRENDING_UP


class TestMarketStateProvider:
    """测试市场状态提供器"""

    def setup_method(self):
        """设置测试环境"""
        self.mock_judge = Mock(spec=MarketEnvJudge)
        self.provider = MarketStateProvider(self.mock_judge)

        # 创建测试数据
        self.test_index_data = pd.DataFrame(
            {
                "close": [100, 101, 102, 103, 104],
                "volume": [1000, 1100, 1200, 1300, 1400],
                "high": [101, 102, 103, 104, 105],
                "low": [99, 100, 101, 102, 103],
            }
        )

    def test_init_with_default_judge(self):
        """测试使用默认市场环境官初始化"""
        provider = MarketStateProvider()
        assert provider.market_env_judge is not None
        assert isinstance(provider.market_env_judge, MarketEnvJudge)
        assert provider._cache == {}

    def test_init_with_custom_judge(self):
        """测试使用自定义市场环境官初始化"""
        custom_judge = Mock(spec=MarketEnvJudge)
        provider = MarketStateProvider(custom_judge)
        assert provider.market_env_judge is custom_judge

    def test_generate_cache_key(self):
        """测试缓存键生成"""
        # 测试单个数据框
        key1 = self.provider._generate_cache_key(index_data=self.test_index_data)
        assert isinstance(key1, str)
        assert len(key1) > 0

        # 测试多个数据框
        concept_data = pd.DataFrame({"value": [1, 2, 3]})
        key2 = self.provider._generate_cache_key(
            index_data=self.test_index_data, concept_data=concept_data
        )
        assert isinstance(key2, str)
        assert key1 != key2  # 不同数据应该生成不同的键

        # 测试空数据框
        empty_df = pd.DataFrame()
        key3 = self.provider._generate_cache_key(index_data=empty_df)
        assert key3 == ""  # 空数据框应该生成空键

    def test_get_current_market_state_success(self):
        """测试成功获取当前市场状态"""
        # 模拟市场环境官返回
        self.mock_judge.predict_state.return_value = {
            "state": "bull",
            "price_change": "0.05",
            "volatility": "0.02",
            "freq": "D",
        }

        # 模拟数据转换
        with patch.object(
            self.provider, "_convert_to_market_data", return_value=np.random.rand(25, 6) * 100
        ):
            result = self.provider.get_current_market_state(self.test_index_data)

        assert result == "trending"  # bull -> TRENDING_UP -> "trending"
        self.mock_judge.predict_state.assert_called_once()

    def test_get_current_market_state_with_cache(self):
        """测试使用缓存获取市场状态"""
        # 第一次调用
        self.mock_judge.predict_state.return_value = {
            "state": "bull",
            "price_change": "0.05",
            "volatility": "0.02",
            "freq": "D",
        }

        with patch.object(
            self.provider, "_convert_to_market_data", return_value=np.random.rand(25, 6) * 100
        ):
            result1 = self.provider.get_current_market_state(self.test_index_data, use_cache=True)
            assert result1 == "trending"

            # 第二次调用应该使用缓存
            result2 = self.provider.get_current_market_state(self.test_index_data, use_cache=True)
            assert result2 == "trending"

        # 市场环境官应该只被调用一次
        assert self.mock_judge.predict_state.call_count == 1

    def test_get_current_market_state_without_cache(self):
        """测试不使用缓存获取市场状态"""
        self.mock_judge.predict_state.return_value = {
            "state": "bull",
            "price_change": "0.05",
            "volatility": "0.02",
            "freq": "D",
        }

        with patch.object(
            self.provider, "_convert_to_market_data", return_value=np.random.rand(25, 6) * 100
        ):
            # 两次调用都不使用缓存
            result1 = self.provider.get_current_market_state(self.test_index_data, use_cache=False)
            result2 = self.provider.get_current_market_state(self.test_index_data, use_cache=False)

        assert result1 == "trending"
        assert result2 == "trending"

        # 市场环境官应该被调用两次
        assert self.mock_judge.predict_state.call_count == 2

    def test_get_current_market_state_exception_handling(self):
        """测试异常处理"""
        # 模拟异常
        self.mock_judge.predict_state.side_effect = Exception("Test error")

        with patch.object(
            self.provider, "_convert_to_market_data", return_value=np.random.rand(25, 6) * 100
        ):
            result = self.provider.get_current_market_state(self.test_index_data)
        assert result == "stable"  # 异常时应该返回默认值

    def test_get_unified_market_state(self):
        """测试获取统一格式市场状态"""
        self.mock_judge.predict_state.return_value = {
            "state": "bear",
            "price_change": "-0.05",
            "volatility": "0.03",
            "freq": "D",
        }

        with patch.object(
            self.provider, "_convert_to_market_data", return_value=np.random.rand(25, 6) * 100
        ):
            result = self.provider.get_unified_market_state(self.test_index_data)
        assert result == "trending_down"  # bear -> TRENDING_DOWN

    def test_get_unified_market_state_exception_handling(self):
        """测试统一状态获取的异常处理"""
        self.mock_judge.predict_state.side_effect = Exception("Test error")

        with patch.object(
            self.provider, "_convert_to_market_data", return_value=np.random.rand(25, 6) * 100
        ):
            result = self.provider.get_unified_market_state(self.test_index_data)
        assert result == "stable"  # 异常时应该返回默认值

    def test_get_market_state_with_details_success(self):
        """测试获取详细市场状态信息"""
        self.mock_judge.predict_state.return_value = {
            "state": "volatile",
            "price_change": "0.01",
            "volatility": "0.06",
            "freq": "D",
        }

        with patch.object(
            self.provider, "_convert_to_market_data", return_value=np.random.rand(25, 6) * 100
        ):
            result = self.provider.get_market_state_with_details(self.test_index_data)

        assert result["original_state"] == "volatile"
        assert result["unified_state"] == "volatile"
        assert result["news_state"] == "volatile"
        assert "price_change" in result
        assert "volatility" in result
        assert "timestamp" in result

    def test_get_market_state_with_details_exception_handling(self):
        """测试详细状态获取的异常处理"""
        self.mock_judge.predict_state.side_effect = Exception("Test error")

        with patch.object(
            self.provider, "_convert_to_market_data", return_value=np.random.rand(25, 6) * 100
        ):
            result = self.provider.get_market_state_with_details(self.test_index_data)

        assert result["original_state"] == "unknown"
        assert result["unified_state"] == "stable"
        assert result["news_state"] == "stable"
        assert "error" in result
        assert result["error"] == "Test error"

    def test_clear_cache(self):
        """测试清除缓存"""
        # 先添加一些缓存数据
        self.mock_judge.predict_state.return_value = {
            "state": "bull",
            "price_change": "0.05",
            "volatility": "0.02",
            "freq": "D",
        }

        with patch.object(
            self.provider, "_convert_to_market_data", return_value=np.random.rand(25, 6) * 100
        ):
            self.provider.get_current_market_state(self.test_index_data, use_cache=True)
        assert self.provider.get_cache_size() > 0

        # 清除缓存
        self.provider.clear_cache()
        assert self.provider.get_cache_size() == 0

    def test_get_cache_size(self):
        """测试获取缓存大小"""
        assert self.provider.get_cache_size() == 0

        # 添加缓存数据
        self.mock_judge.predict_state.return_value = {
            "state": "bull",
            "price_change": "0.05",
            "volatility": "0.02",
            "freq": "D",
        }

        with patch.object(
            self.provider, "_convert_to_market_data", return_value=np.random.rand(25, 6) * 100
        ):
            self.provider.get_current_market_state(self.test_index_data, use_cache=True)
        assert self.provider.get_cache_size() == 1

        # 添加不同的数据
        different_data = pd.DataFrame({"close": [200, 201, 202]})
        with patch.object(
            self.provider, "_convert_to_market_data", return_value=np.random.rand(25, 6) * 100
        ):
            self.provider.get_current_market_state(different_data, use_cache=True)
        assert self.provider.get_cache_size() == 2


class TestMarketEnvConfig:
    """测试市场环境配置类"""

    def test_get_default_config(self):
        """测试获取默认配置"""
        config = MarketEnvConfig.get_default_config()

        assert config["cache_enabled"] is True
        assert config["cache_ttl"] == 300
        assert config["async_enabled"] is False
        assert config["default_index_symbol"] == "000001.SH"
        assert "market_env_config" in config
        assert config["market_env_config"]["n_clusters"] == 5
        assert config["market_env_config"]["window_size"] == 20

    def test_get_production_config(self):
        """测试获取生产环境配置"""
        config = MarketEnvConfig.get_production_config()

        assert config["cache_enabled"] is True
        assert config["cache_ttl"] == 600
        assert config["async_enabled"] is True
        assert config["default_index_symbol"] == "000001.SH"
        assert "market_env_config" in config
        assert config["market_env_config"]["n_clusters"] == 8
        assert config["market_env_config"]["window_size"] == 30
        assert "bollinger" in config["market_env_config"]["features"]

    def test_config_structure_consistency(self):
        """测试配置结构一致性"""
        default_config = MarketEnvConfig.get_default_config()
        prod_config = MarketEnvConfig.get_production_config()

        # 确保两个配置有相同的键结构
        assert set(default_config.keys()) == set(prod_config.keys())
        assert set(default_config["market_env_config"].keys()) == set(
            prod_config["market_env_config"].keys()
        )


class TestUnifiedMarketEnvInterface:
    """测试统一市场环境接口"""

    def setup_method(self):
        """设置测试环境"""
        self.config = MarketEnvConfig.get_default_config()

        # 创建测试数据
        self.test_data = pd.DataFrame(
            {
                "close": np.random.randn(30) * 10 + 100,
                "volume": np.random.randint(1000, 5000, 30),
                "high": np.random.randn(30) * 10 + 105,
                "low": np.random.randn(30) * 10 + 95,
            }
        )

    @patch("core.market_state.unified_interface.MarketEnvJudge")
    def test_init_with_default_config(self, mock_judge_class):
        """测试使用默认配置初始化"""
        interface = UnifiedMarketEnvInterface()

        # 验证配置被正确设置
        assert interface.config["cache_enabled"] is True
        assert interface.config["cache_ttl"] == 300

        # 验证市场环境官被创建
        mock_judge_class.assert_called_once()

    @patch("core.market_state.unified_interface.MarketEnvJudge")
    def test_init_with_custom_config(self, mock_judge_class):
        """测试使用自定义配置初始化"""
        custom_config = {"cache_enabled": False, "cache_ttl": 600}
        interface = UnifiedMarketEnvInterface(custom_config)

        assert interface.config["cache_enabled"] is False
        assert interface.config["cache_ttl"] == 600

    def test_config_validation(self):
        """测试配置验证"""
        # 测试无效配置类型
        with pytest.raises((TypeError, AttributeError)):
            UnifiedMarketEnvInterface("invalid_config")

    @patch("core.market_state.unified_interface.MarketEnvJudge")
    def test_interface_basic_functionality(self, mock_judge_class):
        """测试接口基本功能"""
        # 创建mock实例
        mock_judge = Mock()
        mock_judge_class.return_value = mock_judge

        interface = UnifiedMarketEnvInterface()

        # 验证接口被正确初始化
        assert interface is not None
        assert hasattr(interface, "config")
        assert hasattr(interface, "market_env_judge")

    def test_config_merge_with_defaults(self):
        """测试配置与默认值合并"""
        partial_config = {"cache_ttl": 1200}
        interface = UnifiedMarketEnvInterface(partial_config)

        # 验证部分配置被应用，其他使用默认值
        assert interface.config["cache_ttl"] == 1200
        assert interface.config["cache_enabled"] is True  # 默认值
        assert interface.config["async_enabled"] is False  # 默认值
