#!/usr/bin/env python3
"""
BaseStrategy 基础策略类单元测试
测试策略基类的核心功能：
1. 策略初始化和配置管理
2. 抽象方法定义和继承机制
3. 配置参数解析和验证
4. 策略接口规范性测试
"""

import inspect
from collections.abc import Mapping
from datetime import datetime
from unittest.mock import Mock

import pytest

from zcore.algorithms.strategies.base_strategy import BaseStrategy


def test_base_strategy_annotations_use_object_payload_boundaries():
    init_signature = inspect.signature(BaseStrategy.__init__)
    signal_signature = inspect.signature(BaseStrategy.generate_signals)

    assert init_signature.parameters["config"].annotation == Mapping[str, object]
    assert signal_signature.parameters["market_snapshot"].annotation == Mapping[str, object]
    assert signal_signature.parameters["market_data"].annotation is object


class ConcreteStrategy(BaseStrategy):
    """具体策略实现，用于测试抽象基类"""

    def generate_signals(self, timestamp, market_snapshot, market_data):
        """实现抽象方法"""
        # 简单的测试实现
        signals = {}
        for symbol in self.symbols:
            # 基于配置参数生成信号
            threshold = self.params.get("threshold", 0.5)
            price = market_snapshot.get(symbol, {}).get("close", 100)
            signals[symbol] = threshold if price > 100 else -threshold
        return signals


class TestBaseStrategy:
    """BaseStrategy 基础策略类测试"""

    @pytest.fixture
    def basic_config(self):
        """基础策略配置"""
        return {
            "params": {"threshold": 0.3, "lookback_period": 20, "risk_factor": 0.02},
            "symbols": ["AAPL", "GOOGL", "MSFT"],
        }

    @pytest.fixture
    def empty_config(self):
        """空配置"""
        return {}

    @pytest.fixture
    def concrete_strategy(self, basic_config):
        """具体策略实例"""
        return ConcreteStrategy(basic_config)

    def test_strategy_initialization_with_config(self, basic_config):
        """测试策略初始化和配置解析"""
        strategy = ConcreteStrategy(basic_config)

        # 验证配置正确解析
        assert strategy.config == basic_config
        assert strategy.params == basic_config["params"]
        assert strategy.symbols == basic_config["symbols"]

        # 验证参数访问
        assert strategy.params["threshold"] == 0.3
        assert strategy.params["lookback_period"] == 20
        assert strategy.params["risk_factor"] == 0.02

    def test_strategy_initialization_with_empty_config(self, empty_config):
        """测试空配置初始化"""
        strategy = ConcreteStrategy(empty_config)

        # 验证默认值处理
        assert strategy.config == empty_config
        assert strategy.params == {}
        assert strategy.symbols == []

    def test_strategy_initialization_with_partial_config(self):
        """测试部分配置初始化"""
        config = {"params": {"threshold": 0.5}}
        strategy = ConcreteStrategy(config)

        # 验证部分配置处理
        assert strategy.params == {"threshold": 0.5}
        assert strategy.symbols == []

    def test_abstract_method_implementation(self, concrete_strategy):
        """测试抽象方法实现"""
        timestamp = datetime.now()
        market_snapshot = {
            "AAPL": {"close": 150.0, "volume": 1000000},
            "GOOGL": {"close": 95.0, "volume": 800000},
            "MSFT": {"close": 120.0, "volume": 1200000},
        }
        market_data = Mock()

        # 调用信号生成方法
        signals = concrete_strategy.generate_signals(timestamp, market_snapshot, market_data)

        # 验证信号生成结果
        assert isinstance(signals, dict)
        assert len(signals) == 3

        # 验证信号逻辑（基于价格阈值）
        assert signals["AAPL"] == 0.3  # 价格 > 100
        assert signals["GOOGL"] == -0.3  # 价格 < 100
        assert signals["MSFT"] == 0.3  # 价格 > 100

    def test_base_strategy_is_abstract(self):
        """测试基类是抽象类，不能直接实例化"""
        with pytest.raises(TypeError):
            BaseStrategy({})

    def test_strategy_config_modification(self, concrete_strategy):
        """测试策略配置修改"""
        # 修改参数
        concrete_strategy.params["threshold"] = 0.8
        concrete_strategy.symbols.append("TSLA")

        # 验证修改生效
        assert concrete_strategy.params["threshold"] == 0.8
        assert "TSLA" in concrete_strategy.symbols

    def test_strategy_with_complex_config(self):
        """测试复杂配置场景"""
        complex_config = {
            "params": {
                "ma_short": 5,
                "ma_long": 20,
                "rsi_period": 14,
                "rsi_overbought": 70,
                "rsi_oversold": 30,
                "position_size": 0.1,
                "stop_loss": 0.05,
                "take_profit": 0.15,
            },
            "symbols": ["SPY", "QQQ", "IWM", "GLD", "TLT"],
        }

        strategy = ConcreteStrategy(complex_config)

        # 验证复杂参数解析
        assert strategy.params["ma_short"] == 5
        assert strategy.params["ma_long"] == 20
        assert strategy.params["rsi_period"] == 14
        assert len(strategy.symbols) == 5

    def test_strategy_signal_generation_edge_cases(self):
        """测试信号生成边界情况"""
        config = {"params": {"threshold": 0.0}, "symbols": []}
        strategy = ConcreteStrategy(config)

        # 空符号列表
        signals = strategy.generate_signals(datetime.now(), {}, Mock())
        assert signals == {}

        # 缺失市场数据
        config["symbols"] = ["TEST"]
        strategy = ConcreteStrategy(config)
        signals = strategy.generate_signals(datetime.now(), {}, Mock())
        assert signals["TEST"] == 0.0  # 默认价格100，阈值0

    def test_strategy_parameter_access_patterns(self, concrete_strategy):
        """测试参数访问模式"""
        # 使用get方法访问参数
        threshold = concrete_strategy.params.get("threshold", 0.5)
        assert threshold == 0.3

        # 访问不存在的参数
        unknown_param = concrete_strategy.params.get("unknown", "default")
        assert unknown_param == "default"

        # 直接访问参数
        assert concrete_strategy.params["lookback_period"] == 20

    def test_strategy_inheritance_pattern(self):
        """测试策略继承模式"""
        # 验证继承关系
        assert issubclass(ConcreteStrategy, BaseStrategy)

        # 验证抽象方法覆盖
        assert hasattr(ConcreteStrategy, "generate_signals")
        assert callable(ConcreteStrategy.generate_signals)

        # 验证基类方法可用
        strategy = ConcreteStrategy({})
        assert hasattr(strategy, "config")
        assert hasattr(strategy, "params")
        assert hasattr(strategy, "symbols")
