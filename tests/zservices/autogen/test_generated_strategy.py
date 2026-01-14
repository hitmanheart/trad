"""GeneratedStrategy 单元测试"""

from dataclasses import dataclass, field

import pandas as pd
import pytest

from zservices.autogen.generated_strategy import GeneratedStrategy


@dataclass
class GeneratedStrategyConfig:
    """临时配置类，用于测试"""

    id: str
    name: str
    version: str
    description: str = ""
    parameters: dict = field(default_factory=dict)
    indicators: dict = field(default_factory=dict)
    decision_logic: dict = field(default_factory=dict)
    risk_management: dict = field(default_factory=dict)

    def to_dict(self):
        """转为字典"""
        return {
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "parameters": self.parameters,
            "indicators": self.indicators,
            "decision_logic": self.decision_logic,
            "risk_management": self.risk_management,
        }


class TestGeneratedStrategy:
    """GeneratedStrategy 测试类"""

    @pytest.fixture
    def sample_config(self):
        """创建示例策略配置"""
        return GeneratedStrategyConfig(
            id="test_strategy_001",
            name="TestStrategy",
            version="1.0.0",
            description="Test generated strategy",
            parameters={
                "entry_threshold": 0.02,
                "exit_threshold": 0.01,
                "position_size": 0.1,
                "stop_loss": 0.05,
            },
            indicators={
                "sma_short": {"type": "sma", "period": 10},
                "sma_long": {"type": "sma", "period": 20},
                "rsi": {"type": "rsi", "period": 14},
            },
            decision_logic={
                "entry_conditions": ["sma_short > sma_long", "rsi < 30"],
                "exit_conditions": ["sma_short < sma_long", "rsi > 70"],
                "action_type": "long_only",
            },
            risk_management={"max_position": 0.2, "max_drawdown": 0.1, "stop_loss_pct": 0.05},
        )

    @pytest.fixture
    def strategy(self, sample_config):
        """创建策略实例"""
        return GeneratedStrategy(sample_config)

    @pytest.fixture
    def sample_market_data(self):
        """创建示例市场数据"""
        dates = pd.date_range("2023-01-01", periods=50, freq="D")
        return pd.DataFrame(
            {
                "timestamp": dates,
                "open": 100 + pd.Series(range(50)) * 0.2,
                "high": 102 + pd.Series(range(50)) * 0.2,
                "low": 98 + pd.Series(range(50)) * 0.2,
                "close": 101 + pd.Series(range(50)) * 0.2,
                "volume": 1000000,
            },
        )

    @pytest.fixture
    def sample_market_snapshot(self):
        """创建示例市场快照"""
        return {
            "AAPL": {"price": 150.0, "volume": 1000000},
            "GOOGL": {"price": 2500.0, "volume": 500000},
            "MSFT": {"price": 300.0, "volume": 800000},
        }

    def test_strategy_initialization(self, sample_config):
        """测试策略初始化"""
        strategy = GeneratedStrategy(sample_config)

        # 验证配置正确设置
        assert strategy.config == sample_config
        assert strategy.config.id == "test_strategy_001"
        assert strategy.config.name == "TestStrategy"

        # 验证参数正确设置
        assert strategy.config.parameters["entry_threshold"] == 0.02
        assert strategy.config.parameters["position_size"] == 0.1

    def test_config_to_dict(self, sample_config):
        """测试配置转为字典"""
        config_dict = sample_config.to_dict()

        # 验证字典结构
        assert isinstance(config_dict, dict)
        assert config_dict["id"] == "test_strategy_001"
        assert config_dict["name"] == "TestStrategy"
        assert "parameters" in config_dict
        assert "indicators" in config_dict
        assert "decision_logic" in config_dict
        assert "risk_management" in config_dict

    def test_generate_signals_interface(self, strategy, sample_market_data, sample_market_snapshot):
        """测试generate_signals接口（BaseStrategy兼容）"""
        timestamp = pd.Timestamp("2023-01-15")

        # 调用generate_signals方法
        signals = strategy.generate_signals(
            timestamp=timestamp,
            market_snapshot=sample_market_snapshot,
            market_data=sample_market_data,
        )

        # 验证返回格式
        assert isinstance(signals, dict)

        # 验证信号值为数值类型
        for symbol, position in signals.items():
            assert isinstance(symbol, str)
            assert isinstance(position, (int, float))
            assert -1.0 <= position <= 1.0  # 仓位应在合理范围内

    def test_generate_signal_interface(self, strategy, sample_market_data, sample_market_snapshot):
        """测试generate_signal接口"""
        timestamp = pd.Timestamp("2023-01-15")

        # 调用generate_signal方法
        signals = strategy.generate_signal(
            timestamp=timestamp,
            market_snapshot=sample_market_snapshot,
            market_data=sample_market_data,
        )

        # 验证返回格式
        assert isinstance(signals, dict)

        # 验证信号值为数值类型
        for symbol, position in signals.items():
            assert isinstance(symbol, str)
            assert isinstance(position, (int, float))

    def test_signal_generation_with_empty_snapshot(self, strategy, sample_market_data):
        """测试空市场快照的信号生成"""
        timestamp = pd.Timestamp("2023-01-15")
        empty_snapshot = {}

        # 调用方法
        signals = strategy.generate_signals(
            timestamp=timestamp,
            market_snapshot=empty_snapshot,
            market_data=sample_market_data,
        )

        # 验证能正常处理空快照
        assert isinstance(signals, dict)

        # 应该有默认symbol
        if signals:
            for _symbol, position in signals.items():
                assert isinstance(position, (int, float))

    def test_signal_generation_with_empty_data(self, strategy, sample_market_snapshot):
        """测试空市场数据的信号生成"""
        timestamp = pd.Timestamp("2023-01-15")
        empty_data = pd.DataFrame()

        # 调用方法
        signals = strategy.generate_signals(
            timestamp=timestamp,
            market_snapshot=sample_market_snapshot,
            market_data=empty_data,
        )

        # 验证能正常处理空数据
        assert isinstance(signals, dict)

        # 验证返回的信号
        for _symbol, position in signals.items():
            assert isinstance(position, (int, float))

    def test_core_decision_logic(self, strategy, sample_market_data):
        """测试核心决策逻辑"""
        # 调用内部决策逻辑
        decision = strategy._core_decision_logic(sample_market_data)

        # 验证决策结果
        assert isinstance(decision, dict)
        assert "action" in decision
        assert decision["action"] in ["buy", "sell", "hold"]

        # 验证其他字段
        if "position_size" in decision:
            assert isinstance(decision["position_size"], (int, float))
            assert decision["position_size"] >= 0

        if "confidence" in decision:
            assert isinstance(decision["confidence"], (int, float))
            assert 0 <= decision["confidence"] <= 1

    def test_apply_decision_logic(self, strategy, sample_market_data):
        """测试决策逻辑应用"""
        # 模拟指标值
        indicator_values = {"sma_short": 105.0, "sma_long": 100.0, "rsi": 25.0}

        # 调用决策逻辑
        decision = strategy._apply_decision_logic(indicator_values)

        # 验证决策结果
        assert isinstance(decision, dict)
        assert "action" in decision
        assert decision["action"] in ["buy", "sell", "hold"]

    def test_execute_method(self, strategy, sample_market_data):
        """测试execute方法"""
        timestamp = pd.Timestamp("2023-01-15")

        # 调用execute方法
        result = strategy.execute(timestamp, sample_market_data)

        # 验证返回结果
        assert isinstance(result, dict)
        assert "action" in result
        assert result["action"] in ["buy", "sell", "hold"]

    def test_error_handling_in_signal_generation(self, strategy):
        """测试信号生成中的错误处理"""
        timestamp = pd.Timestamp("2023-01-15")

        # 使用无效数据测试错误处理
        invalid_data = None
        invalid_snapshot = None

        # 应该不会抛出异常
        try:
            signals = strategy.generate_signals(
                timestamp=timestamp,
                market_snapshot=invalid_snapshot,
                market_data=invalid_data,
            )
            # 验证返回了安全的默认值
            assert isinstance(signals, dict)
        except Exception as e:
            pytest.fail(f"信号生成应该处理错误而不抛出异常: {e}")

    def test_interface_compatibility(self, strategy, sample_market_data, sample_market_snapshot):
        """测试接口兼容性"""
        timestamp = pd.Timestamp("2023-01-15")

        # 测试两个接口返回相同结果
        signals1 = strategy.generate_signal(timestamp, sample_market_snapshot, sample_market_data)
        signals2 = strategy.generate_signals(timestamp, sample_market_snapshot, sample_market_data)

        # 验证两个接口返回相同结果
        assert signals1 == signals2

    def test_position_size_constraints(self, strategy, sample_market_data, sample_market_snapshot):
        """测试仓位大小约束"""
        timestamp = pd.Timestamp("2023-01-15")

        signals = strategy.generate_signals(timestamp, sample_market_snapshot, sample_market_data)

        # 验证仓位大小在合理范围内
        for _symbol, position in signals.items():
            assert -1.0 <= position <= 1.0, f"仓位 {position} 超出合理范围 [-1.0, 1.0]"

    def test_config_validation(self):
        """测试配置验证"""
        # 测试最小配置
        minimal_config = GeneratedStrategyConfig(
            id="minimal",
            name="Minimal",
            version="1.0.0",
            description="Minimal config",
        )

        strategy = GeneratedStrategy(minimal_config)
        assert strategy.config.id == "minimal"

        # 验证默认值
        assert isinstance(strategy.config.parameters, dict)
        assert isinstance(strategy.config.indicators, dict)
        assert isinstance(strategy.config.decision_logic, dict)
        assert isinstance(strategy.config.risk_management, dict)
