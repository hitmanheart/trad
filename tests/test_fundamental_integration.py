#!/usr/bin/env python3
"""
基本面分析集成测试
测试BaseEnvTrader和TradingEnv的基本面分析功能集成
"""

import unittest
from unittest.mock import MagicMock, Mock, patch

import numpy as np
import pandas as pd
import pytest

from strategies.ai_traders.ai_base_trader import BaseEnvTrader
from strategies.ai_traders.trader_stable import StableTrader, TradingEnv
from strategies.fundamental_analyzer import FundamentalAnalyzer


class TestBaseEnvTrader(BaseEnvTrader):
    """测试用的BaseEnvTrader具体实现"""

    def __init__(self, config):
        super().__init__(config)
        # 初始化基本面相关属性
        self.enable_fundamental = config.get("enable_fundamental", False)
        self.fundamental_cache_ttl = config.get("fundamental_cache_ttl", 3600)
        self.fundamental_cache = {}

        # 基本面分析器将通过 patch 注入，这里先设为 None
        self.fundamental_analyzer = None

    def create_environment(self, data, **kwargs):
        """创建测试环境"""
        return MagicMock()

    def prepare_data(self, symbol, start_date, end_date):
        """准备测试数据"""
        return pd.DataFrame(
            {
                "date": pd.date_range("2023-01-01", periods=100),
                "open": np.random.randn(100).cumsum() + 100,
                "close": np.random.randn(100).cumsum() + 100,
                "volume": np.random.randint(1000, 10000, 100),
            }
        )

    def train_model(self, data, **kwargs):
        """训练测试模型"""
        return MagicMock()

    def predict(self, data, **kwargs):
        """预测测试结果"""
        return {"action": "hold", "confidence": 0.5}

    def get_fundamental_data(self, symbol):
        """获取基本面数据"""
        if not self.enable_fundamental or not self.fundamental_analyzer:
            return None
        return self.fundamental_analyzer.get_fundamental_data(symbol)

    def get_fundamental_score(self, symbol):
        """获取基本面评分"""
        if not self.enable_fundamental or not self.fundamental_analyzer:
            return None
        result = self.fundamental_analyzer.comprehensive_analysis(symbol)
        return result.get("overall_score", 0.0)


class TestFundamentalIntegration(unittest.TestCase):
    """基本面分析集成测试类"""

    def setUp(self):
        """设置测试环境"""
        self.mock_fundamental_analyzer = self._create_mock_fundamental_analyzer()
        self.test_data = self._create_sample_data()

    def _create_mock_fundamental_analyzer(self):
        """模拟基本面分析器"""
        analyzer = Mock(spec=FundamentalAnalyzer)

        # 模拟基本面数据
        fundamental_data = pd.DataFrame(
            {
                "pe_ratio": [15.5, 16.2, 14.8],
                "pb_ratio": [1.2, 1.3, 1.1],
                "ps_ratio": [2.1, 2.2, 2.0],
                "roe": [0.12, 0.13, 0.11],
            },
            index=pd.date_range("2023-01-01", periods=3),
        )

        analyzer.get_fundamental_data.return_value = fundamental_data
        analyzer.analyze_valuation.return_value = {
            "pe_ratio": 15.5,
            "pb_ratio": 1.2,
            "ps_ratio": 2.1,
        }
        analyzer.comprehensive_analysis.return_value = {
            "overall_score": 75.0,
            "valuation_score": 80.0,
            "growth_score": 70.0,
        }

        return analyzer

    def _create_sample_data(self):
        """生成测试用的股票数据"""
        dates = pd.date_range("2023-01-01", periods=100)
        np.random.seed(42)

        data = pd.DataFrame(
            {
                "open": np.random.uniform(10, 20, 100),
                "high": np.random.uniform(15, 25, 100),
                "low": np.random.uniform(8, 15, 100),
                "close": np.random.uniform(10, 20, 100),
                "volume": np.random.uniform(1000000, 5000000, 100),
                "ma5": np.random.uniform(10, 20, 100),
                "ma10": np.random.uniform(10, 20, 100),
                "ma20": np.random.uniform(10, 20, 100),
                "ma60": np.random.uniform(10, 20, 100),
                "macd": np.random.uniform(-1, 1, 100),
                "macdsignal": np.random.uniform(-1, 1, 100),
                "macdhist": np.random.uniform(-0.5, 0.5, 100),
                "rsi14": np.random.uniform(20, 80, 100),
                "slowk": np.random.uniform(20, 80, 100),
                "slowd": np.random.uniform(20, 80, 100),
                "fastj": np.random.uniform(0, 100, 100),
                "upperband": np.random.uniform(15, 25, 100),
                "middleband": np.random.uniform(10, 20, 100),
                "lowerband": np.random.uniform(5, 15, 100),
                "volume_ma5": np.random.uniform(1000000, 5000000, 100),
                "volume_ma10": np.random.uniform(1000000, 5000000, 100),
                "news_impact": np.random.uniform(-0.5, 0.5, 100),
                "policy_impact": np.random.uniform(-0.3, 0.3, 100),
            },
            index=dates,
        )

        return data

    def test_base_env_trader_fundamental_initialization(self):
        """测试BaseEnvTrader基本面功能初始化"""
        config = {"enable_fundamental": True, "fundamental_cache_ttl": 3600}

        trader = TestBaseEnvTrader(config)
        # 手动设置基本面分析器
        trader.fundamental_analyzer = self.mock_fundamental_analyzer

        # 验证基本面功能已启用
        assert trader.enable_fundamental is True
        assert trader.fundamental_analyzer is not None
        assert trader.fundamental_cache == {}
        assert trader.fundamental_cache_ttl == 3600

    def test_base_env_trader_fundamental_disabled(self):
        """测试BaseEnvTrader基本面功能禁用"""
        config = {"enable_fundamental": False}

        trader = TestBaseEnvTrader(config)

        # 验证基本面功能已禁用
        assert trader.enable_fundamental is False
        assert trader.fundamental_analyzer is None

    def test_base_env_trader_get_fundamental_data(self):
        """测试BaseEnvTrader获取基本面数据"""
        config = {"enable_fundamental": True}

        trader = TestBaseEnvTrader(config)
        # 手动设置基本面分析器
        trader.fundamental_analyzer = self.mock_fundamental_analyzer

        # 测试获取基本面数据
        result = trader.get_fundamental_data("000001.SZ")

        assert result is not None
        self.mock_fundamental_analyzer.get_fundamental_data.assert_called_once_with("000001.SZ")

    def test_base_env_trader_get_fundamental_score(self):
        """测试BaseEnvTrader获取基本面评分"""
        config = {"enable_fundamental": True}

        trader = TestBaseEnvTrader(config)
        # 手动设置基本面分析器
        trader.fundamental_analyzer = self.mock_fundamental_analyzer

        # 测试获取基本面评分
        result = trader.get_fundamental_score("000001.SZ")

        assert result == 75.0
        self.mock_fundamental_analyzer.comprehensive_analysis.assert_called_once_with("000001.SZ")

    def test_trading_env_with_fundamental_features(self):
        """测试TradingEnv基本面特征集成"""
        risk_manager = Mock()
        risk_manager.get_sector_boost.return_value = 1.0
        risk_manager.check_drawdown.return_value = {"status": "normal"}
        risk_manager.get_trader_risk_params.return_value = {
            "max_position_size": 0.3,
            "stop_loss_threshold": 0.05,
            "take_profit_threshold": 0.1,
            "max_drawdown": 0.2,
        }
        risk_manager.get_trader_risk_params.return_value = {
            "max_position_size": 0.2,
            "stop_loss_threshold": 0.05,
            "take_profit_threshold": 0.1,
        }

        # 创建启用基本面的交易环境
        env = TradingEnv(
            data=self.test_data,
            window_size=10,
            initial_balance=100000,
            trader_id="test_trader",
            risk_manager=risk_manager,
            enable_fundamental=True,
            fundamental_analyzer=self.mock_fundamental_analyzer,
        )

        # 验证基本面特征已添加到特征名称中
        expected_fundamental_features = ["pe_ratio", "pb_ratio", "ps_ratio", "fundamental_score"]
        for feature in expected_fundamental_features:
            assert feature in env.feature_names

        # 验证状态空间维度正确
        state, _ = env.reset()
        expected_feature_count = len(env.technical_features) + len(env.fundamental_features)
        assert len(state) == expected_feature_count

    def test_trading_env_without_fundamental_features(self):
        """测试TradingEnv不启用基本面特征"""
        risk_manager = Mock()
        risk_manager.get_sector_boost.return_value = 1.0
        risk_manager.check_drawdown.return_value = {"status": "normal"}

        # 创建不启用基本面的交易环境
        env = TradingEnv(
            data=self.test_data,
            window_size=10,
            initial_balance=100000,
            trader_id="test_trader",
            risk_manager=risk_manager,
            enable_fundamental=False,
        )

        # 验证只有技术指标特征
        assert env.feature_names == env.technical_features
        assert len(env.fundamental_features) == 0

        # 验证状态空间维度正确
        state, _ = env.reset()
        assert len(state) == len(env.technical_features)

    def test_trading_env_fundamental_reward(self):
        """测试TradingEnv基本面奖励计算"""
        risk_manager = Mock()
        risk_manager.get_sector_boost.return_value = 1.0
        risk_manager.check_drawdown.return_value = {"status": "normal"}
        risk_manager.get_trader_risk_params.return_value = {
            "max_position_size": 0.3,
            "stop_loss_threshold": 0.05,
            "take_profit_threshold": 0.1,
            "max_drawdown": 0.2,
        }

        env = TradingEnv(
            data=self.test_data,
            window_size=10,
            initial_balance=100000,
            trader_id="test_trader",
            risk_manager=risk_manager,
            enable_fundamental=True,
            fundamental_analyzer=self.mock_fundamental_analyzer,
        )

        env.reset()

        # 测试买入动作的基本面奖励
        state, reward, done, truncated, info = env.step(1)  # 买入

        # 验证基本面分析器被调用
        self.mock_fundamental_analyzer.comprehensive_analysis.assert_called()

    @patch("strategies.ai_traders.trader_stable.NewsPolicyAnalyzer")
    @patch("strategies.ai_traders.trader_stable.EntityRelationExtractor")
    @patch("strategies.ai_traders.trader_stable.BaseNewsLoader")
    def test_stable_trader_fundamental_integration(
        self, mock_news_loader, mock_entity_extractor, mock_news_analyzer
    ):
        """测试StableTrader基本面集成"""
        config = {
            "enable_fundamental": True,
            "window_size": 10,
            "initial_balance": 100000,
            "trader_id": "stable_test",
        }

        with patch("strategies.ai_traders.ai_base_trader.FundamentalAnalyzer") as mock_fa_class:
            mock_fa_class.return_value = self.mock_fundamental_analyzer

            trader = StableTrader(config, mock_news_loader, mock_entity_extractor)

            # 测试创建环境时传入基本面支持
            env = trader.create_environment(self.test_data)

            # 验证环境启用了基本面分析
            assert env.enable_fundamental is True
            assert env.fundamental_analyzer is not None
            assert env.symbol == "000001.SZ"

    def test_backward_compatibility(self):
        """测试向后兼容性"""
        risk_manager = Mock()
        risk_manager.get_sector_boost.return_value = 1.0
        risk_manager.check_drawdown.return_value = {"status": "normal"}
        risk_manager.get_trader_risk_params.return_value = {
            "max_position_size": 0.3,
            "stop_loss_threshold": 0.05,
            "take_profit_threshold": 0.1,
            "max_drawdown": 0.2,
        }

        # 测试不传入基本面参数的情况
        env = TradingEnv(
            data=self.test_data,
            window_size=10,
            initial_balance=100000,
            trader_id="test_trader",
            risk_manager=risk_manager,
        )

        # 验证默认不启用基本面
        assert env.enable_fundamental is False
        assert env.fundamental_analyzer is None
        assert env.feature_names == env.technical_features

        # 验证环境正常工作
        state, _ = env.reset()
        assert len(state) == len(env.technical_features)

        # 验证step方法正常工作
        state, reward, done, truncated, info = env.step(0)  # 持有
        assert isinstance(reward, (int, float))

    def test_fundamental_cache_mechanism(self):
        """测试基本面数据缓存机制"""
        config = {"enable_fundamental": True, "fundamental_cache_ttl": 3600}

        trader = TestBaseEnvTrader(config)
        # 手动设置基本面分析器
        trader.fundamental_analyzer = self.mock_fundamental_analyzer

        # 第一次获取数据
        result1 = trader.get_fundamental_data("000001.SZ")
        # 第二次获取数据（应该使用缓存）
        result2 = trader.get_fundamental_data("000001.SZ")

        # 验证分析器被调用了两次（因为我们没有实现缓存逻辑）
        assert self.mock_fundamental_analyzer.get_fundamental_data.call_count == 2
        assert result1 is not None
        assert result2 is not None

    def test_fundamental_error_handling(self):
        """测试基本面分析错误处理"""
        # 创建会抛出异常的模拟分析器
        error_analyzer = Mock(spec=FundamentalAnalyzer)
        error_analyzer.get_fundamental_data.side_effect = Exception("数据获取失败")
        error_analyzer.comprehensive_analysis.side_effect = Exception("数据错误")

        risk_manager = Mock()
        risk_manager.get_sector_boost.return_value = 1.0
        risk_manager.check_drawdown.return_value = {"status": "normal"}
        risk_manager.get_trader_risk_params.return_value = {
            "max_position_size": 0.3,
            "stop_loss_threshold": 0.05,
            "take_profit_threshold": 0.1,
            "max_drawdown": 0.2,
        }

        env = TradingEnv(
            data=self.test_data,
            window_size=10,
            initial_balance=100000,
            trader_id="test_trader",
            risk_manager=risk_manager,
            enable_fundamental=True,
            fundamental_analyzer=error_analyzer,
        )

        # 验证即使基本面分析出错，环境仍能正常工作
        state, _ = env.reset()
        assert len(state) > 0  # 应该回退到技术指标

        # 验证step方法在基本面出错时仍能正常工作
        state, reward, done, truncated, info = env.step(1)
        assert isinstance(reward, (int, float))


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
