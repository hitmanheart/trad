"""
统一市场环境接口测试
测试UnifiedMarketEnvInterface类的功能
"""

from unittest.mock import patch

import pandas as pd

from core.market_state.state_mapper import UnifiedMarketState
from core.market_state.unified_interface import MarketEnvConfig, UnifiedMarketEnvInterface


class TestUnifiedMarketEnvInterface:
    """测试统一市场环境接口"""

    def setup_method(self):
        """测试前设置"""
        self.interface = UnifiedMarketEnvInterface()
        self.interface.invalidate_cache()  # 清空缓存

    def test_initialization(self):
        """测试初始化"""
        interface = UnifiedMarketEnvInterface()
        assert interface.cache_enabled is True
        assert interface.cache_ttl == 300
        assert interface.default_index_symbol == "000001.SH"
        assert interface._cache_stats["hits"] == 0
        assert interface._cache_stats["misses"] == 0

    def test_get_market_state_unified_format(self):
        """测试统一格式返回"""
        result = self.interface.get_market_state(return_format="unified")

        assert "market_state" in result
        assert "confidence" in result
        assert "timestamp" in result
        assert "data_sources" in result

        market_state = result["market_state"]
        assert "original" in market_state
        assert "unified" in market_state
        assert "news" in market_state

    def test_get_market_state_news_format(self):
        """测试新闻模块格式返回"""
        result = self.interface.get_market_state(return_format="news")

        assert "market_state" in result
        assert isinstance(result["market_state"], str)
        assert "confidence" in result
        assert "timestamp" in result

    def test_get_market_state_original_format(self):
        """测试原始格式返回"""
        result = self.interface.get_market_state(return_format="original")

        assert "market_state" in result
        assert isinstance(result["market_state"], str)
        assert "confidence" in result
        assert "state_probabilities" in result

    def test_cache_functionality(self):
        """测试缓存功能"""
        # 第一次调用应该缓存
        result1 = self.interface.get_market_state(use_cache=True)

        # 第二次调用应该命中缓存
        result2 = self.interface.get_market_state(use_cache=True)

        assert result1 == result2

        # 检查缓存统计
        stats = self.interface.get_cache_stats()
        assert stats["cache_hits"] > 0 or stats["cache_misses"] > 0

    def test_get_market_state_with_context(self):
        """测试上下文数据调用"""
        context_data = {
            "index_data": pd.DataFrame({"close": [100, 101, 102]}),
            "concept_data": pd.DataFrame({"score": [0.5, 0.6, 0.7]}),
        }

        result = self.interface.get_market_state_with_context(context_data)

        assert "market_state" in result
        assert "data_sources" in result
        assert result["data_sources"]["index_data_provided"] is True
        assert result["data_sources"]["concept_data_provided"] is True

    def test_error_handling(self):
        """测试错误处理"""
        # 模拟市场环境官调用失败
        with patch.object(self.interface.market_env_judge, "judge_market_state", side_effect=Exception("Test error")):
            result = self.interface.get_market_state()

            assert "error" in result
            assert "Test error" in result["error"]
            assert result["confidence"] == 0.0

    def test_market_env_config(self):
        """测试配置类"""
        default_config = MarketEnvConfig.get_default_config()
        prod_config = MarketEnvConfig.get_production_config()

        assert "cache_enabled" in default_config
        assert "cache_ttl" in default_config
        assert "market_env_config" in default_config

        assert prod_config["cache_ttl"] > default_config["cache_ttl"]

    def test_reverse_mapping(self):
        """测试反向映射"""
        # 测试从统一状态到新闻状态的映射
        test_unified = UnifiedMarketState.TRENDING_UP

        # 使用状态映射器进行反向验证
        mapper = self.interface.market_state_mapper
        news_state = mapper.unified_to_news(test_unified)

        assert isinstance(news_state, str)
        assert len(news_state) > 0

    def test_cache_key_generation(self):
        """测试缓存键生成"""
        # 测试空数据
        key1 = self.interface._generate_cache_key(return_format="unified")
        assert "no_data" in key1

        # 测试有数据
        index_data = pd.DataFrame({"close": [100, 101, 102]})
        key2 = self.interface._generate_cache_key(index_data=index_data, return_format="unified")
        assert "index_" in key2
        assert "no_data" not in key2

    def test_empty_data_handling(self):
        """测试空数据处理"""
        empty_df = pd.DataFrame()
        result = self.interface.get_market_state(index_data=empty_df, concept_data=empty_df, return_format="unified")

        assert "data_sources" in result
        assert result["data_sources"]["index_data_provided"] is False
        assert result["data_sources"]["concept_data_provided"] is False

    def test_data_source_tracking(self):
        """测试数据源追踪"""
        index_data = pd.DataFrame({"close": [100, 101, 102]})

        result = self.interface.get_market_state(index_data=index_data, return_format="unified")

        assert "data_sources" in result
        sources = result["data_sources"]
        assert sources["index_data_provided"] is True
        assert sources["concept_data_provided"] is False
        assert sources["macro_data_provided"] is False
        assert sources["industry_data_provided"] is False
        assert "timestamp" in sources


class TestIntegrationWithMarketStateMapper:
    """测试与市场状态映射器的集成"""

    def setup_method(self):
        """测试前设置"""
        self.interface = UnifiedMarketEnvInterface()

    def test_state_mapping_consistency(self):
        """测试状态映射一致性"""
        # 获取统一格式结果
        result = self.interface.get_market_state(return_format="unified")

        # 验证状态映射的一致性
        market_state = result["market_state"]
        market_state["original"]
        unified = market_state["unified"]
        news = market_state["news"]

        # 验证unified状态是有效的UnifiedMarketState
        assert unified in [state.value for state in UnifiedMarketState]

        # 验证news状态是字符串
        assert isinstance(news, str)
