"""
市场状态集成测试
测试市场环境官与新闻模块的市场状态映射和集成
"""

from unittest.mock import Mock

import pandas as pd
import pytest

from core.market_state.state_mapper import MarketStateMapper, UnifiedMarketState
from core.market_state.state_provider import MarketStateProvider
from strategies.market_env_judge import MarketEnv, MarketEnvJudge


class TestMarketStateMapper:
    """测试市场状态映射器"""

    def test_marketenv_to_unified_mapping(self):
        """测试市场环境官到统一状态的映射"""
        # 测试所有映射关系
        test_cases = [
            (MarketEnv.TREND_UP, UnifiedMarketState.TRENDING_UP),
            (MarketEnv.TREND_DOWN, UnifiedMarketState.TRENDING_DOWN),
            (MarketEnv.VOLATILE, UnifiedMarketState.VOLATILE),
            (MarketEnv.RANGE_BOUND, UnifiedMarketState.CHOPPY),
            (MarketEnv.UNKNOWN, UnifiedMarketState.STABLE),
        ]

        for market_env, expected_unified in test_cases:
            result = MarketStateMapper.marketenv_to_unified(market_env)
            assert result == expected_unified, f"映射错误: {market_env} -> {result}, 期望: {expected_unified}"

    def test_unified_to_news_mapping(self):
        """测试统一状态到新闻模块的映射"""
        test_cases = [
            (UnifiedMarketState.TRENDING_UP, "trending"),
            (UnifiedMarketState.TRENDING_DOWN, "trending"),
            (UnifiedMarketState.CHOPPY, "choppy"),
            (UnifiedMarketState.VOLATILE, "volatile"),
            (UnifiedMarketState.STABLE, "stable"),
        ]

        for unified_state, expected_news in test_cases:
            result = MarketStateMapper.unified_to_news(unified_state)
            assert result == expected_news, f"映射错误: {unified_state} -> {result}, 期望: {expected_news}"

    def test_news_to_unified_mapping(self):
        """测试新闻模块到统一状态的映射"""
        test_cases = [
            ("trending", UnifiedMarketState.TRENDING_UP),
            ("choppy", UnifiedMarketState.CHOPPY),
            ("volatile", UnifiedMarketState.VOLATILE),
            ("stable", UnifiedMarketState.STABLE),
        ]

        for news_state, expected_unified in test_cases:
            result = MarketStateMapper.news_to_unified(news_state)
            assert result == expected_unified, f"映射错误: {news_state} -> {result}, 期望: {expected_unified}"

    def test_marketenv_to_news_direct_mapping(self):
        """测试直接映射"""
        result = MarketStateMapper.marketenv_to_news(MarketEnv.TREND_UP)
        assert result == "trending"

        result = MarketStateMapper.marketenv_to_news(MarketEnv.RANGE_BOUND)
        assert result == "choppy"


class TestMarketStateProvider:
    """测试市场状态提供器"""

    def setup_method(self):
        """测试前的设置"""
        self.mock_market_env_judge = Mock(spec=MarketEnvJudge)
        self.provider = MarketStateProvider(self.mock_market_env_judge)

    def test_get_current_market_state_success(self):
        """测试成功获取市场状态"""
        # 模拟市场环境官返回状态
        mock_index_data = pd.DataFrame({"close": [100, 101, 102]})
        self.mock_market_env_judge.judge_market_state.return_value = (MarketEnv.TREND_UP, 0.85, {"trend_up": 0.85})

        result = self.provider.get_current_market_state(mock_index_data)
        assert result == "trending"

    def test_get_current_market_state_with_cache(self):
        """测试缓存功能"""
        mock_index_data = pd.DataFrame({"close": [100, 101, 102]})
        self.mock_market_env_judge.judge_market_state.return_value = (MarketEnv.VOLATILE, 0.75, {"volatile": 0.75})

        # 第一次调用
        result1 = self.provider.get_current_market_state(mock_index_data)
        assert result1 == "volatile"

        # 第二次调用应该使用缓存
        result2 = self.provider.get_current_market_state(mock_index_data)
        assert result2 == "volatile"

        # 验证只调用了一次judge_market_state
        self.mock_market_env_judge.judge_market_state.assert_called_once()

    def test_get_current_market_state_exception(self):
        """测试异常情况"""
        mock_index_data = pd.DataFrame({"close": [100, 101, 102]})
        self.mock_market_env_judge.judge_market_state.side_effect = Exception("测试异常")

        result = self.provider.get_current_market_state(mock_index_data)
        assert result == "stable"  # 异常时返回稳定状态

    def test_get_unified_market_state(self):
        """测试获取统一状态"""
        mock_index_data = pd.DataFrame({"close": [100, 101, 102]})
        self.mock_market_env_judge.judge_market_state.return_value = (
            MarketEnv.RANGE_BOUND,
            0.80,
            {"range_bound": 0.80},
        )

        result = self.provider.get_unified_market_state(mock_index_data)
        assert result == "choppy"

    def test_get_market_state_with_details(self):
        """测试获取详细信息"""
        mock_index_data = pd.DataFrame({"close": [100, 101, 102]})
        self.mock_market_env_judge.judge_market_state.return_value = (MarketEnv.TREND_DOWN, 0.90, {"trend_down": 0.90})

        result = self.provider.get_market_state_with_details(mock_index_data)

        assert result["original_state"] == "trend_down"
        assert result["unified_state"] == "trending_down"
        assert result["news_state"] == "trending"
        assert result["confidence"] == 0.90
        assert "timestamp" in result


class TestIntegrationWithNewsModule:
    """测试与新闻模块的集成"""

    def test_signal_fuser_integration(self):
        """测试信号融合器集成"""
        from news.signal_fuser import SignalFuser

        # 创建信号融合器
        fuser = SignalFuser()

        # 创建模拟的市场状态提供器
        mock_provider = Mock(spec=MarketStateProvider)
        mock_provider.get_current_market_state.return_value = "volatile"

        # 设置市场状态提供器
        fuser.set_market_state_provider(mock_provider)

        # 测试自动获取市场状态
        result = fuser._get_market_regime_auto(pd.DataFrame({"close": [100, 101]}))
        assert result == "volatile"

        # 测试融合信号
        fused_result = fuser.fuse_signals_auto(
            base_signal=0.5, news_signal=0.2, signal_type="news", index_data=pd.DataFrame({"close": [100, 101]})
        )

        assert "final_signal" in fused_result
        assert fused_result["audit_entry"]["market_regime"] == "volatile"


if __name__ == "__main__":
    pytest.main([__file__])
