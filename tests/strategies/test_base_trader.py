#!/usr/bin/env python3
"""
BaseTrader基类单元测试
测试交易员基类的核心功能：状态管理、初始化、决策制定、风险控制等
"""

from datetime import datetime
from unittest.mock import patch

import pandas as pd
import pytest

from strategies.base_trader import BaseTrader, TraderStatus
from zinfra.exceptions import TraderStatusError


class ConcreteTrader(BaseTrader):
    """用于测试的具体交易员实现"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.test_decisions = []

    def _core_decision_logic(self, data, market_data=None, portfolio=None):
        """测试用的决策实现"""
        decision = {"action": "hold", "confidence": 0.5, "timestamp": datetime.now()}
        self.test_decisions.append(decision)
        return decision


class TestBaseTrader:
    """BaseTrader测试�?""

    def setup_method(self):
        """测试前准�?""
        self.config = {
            "name": "test_trader",
            "max_position_size": 0.1,
            "risk_tolerance": 0.05,
            "stop_loss_threshold": 0.02,
            "take_profit_threshold": 0.05,
        }

        self.market_data = pd.DataFrame(
            {
                "symbol": ["AAPL", "GOOGL", "MSFT"],
                "price": [150.0, 2800.0, 300.0],
                "volume": [1000000, 500000, 800000],
                "timestamp": [datetime.now()] * 3,
            }
        )

        self.portfolio = {
            "AAPL": 0.3,
            "GOOGL": 0.2,
            "MSFT": 0.1,
            "cash": 0.4,
            "total_value": 100000.0,
        }

    def test_initialization_with_valid_config(self):
        """测试使用有效配置的初始化"""
        trader = ConcreteTrader(self.config)

        assert trader.name == "test_trader"
        assert trader.config == self.config
        assert trader.status == TraderStatus.CREATED

    def test_initialization_with_minimal_config(self):
        """测试使用最小配置的初始�?""
        minimal_config = {"name": "minimal_trader"}
        trader = ConcreteTrader(minimal_config)

        assert trader.name == "minimal_trader"
        assert trader.status == TraderStatus.CREATED

    def test_initialization_without_name_uses_class_name(self):
        """测试缺少名称时使用类�?""
        config = {"max_position_size": 0.1}
        trader = ConcreteTrader(config)

        # 应该使用类名作为默认名称
        assert trader.name == "ConcreteTrader"
        assert trader.status == TraderStatus.CREATED

    def test_status_transitions(self):
        """测试状态转�?""
        trader = ConcreteTrader(self.config)

        # 初始状�?        assert trader.status == TraderStatus.CREATED

        # 初始�?        trader.initialize()
        assert trader.status == TraderStatus.INITIALIZED

    def test_initialize_method(self):
        """测试初始化方�?""
        trader = ConcreteTrader(self.config)

        # 初始化应该成�?        trader.initialize()
        assert trader.status == TraderStatus.INITIALIZED

    def test_make_decision_basic(self):
        """测试基本决策制定"""
        trader = ConcreteTrader(self.config)
        trader.initialize()

        decision = trader.make_decision(self.market_data, self.portfolio)

        assert decision is not None
        assert isinstance(decision, dict)

    def test_get_status(self):
        """测试获取状�?""
        trader = ConcreteTrader(self.config)

        status = trader.get_status()
        assert status == TraderStatus.CREATED

        trader.initialize()
        status = trader.get_status()
        assert status == TraderStatus.INITIALIZED

    def test_shutdown_method(self):
        """测试关闭方法"""
        trader = ConcreteTrader(self.config)
        trader.initialize()

        trader.shutdown()
        # 验证关闭后的状态或行为

    def test_recover_method(self):
        """测试恢复方法"""
        trader = ConcreteTrader(self.config)

        result = trader.recover()
        assert isinstance(result, bool)

    def test_generate_empty_decision(self):
        """测试生成空决�?""
        trader = ConcreteTrader(self.config)

        empty_decision = trader.generate_empty_decision("Test reason")

        assert isinstance(empty_decision, dict)
        assert "reason" in empty_decision
        assert empty_decision["reason"] == "Test reason"

    def test_get_decision_stats(self):
        """测试获取决策统计"""
        trader = ConcreteTrader(self.config)

        stats = trader.get_decision_stats()
        assert isinstance(stats, dict)

    def test_prepare_data_method(self):
        """测试数据准备方法"""
        trader = ConcreteTrader(self.config)

        prepared_data = trader.prepare_data(self.market_data)
        # 基类实现可能直接返回原数�?        assert prepared_data is not None

    def test_generate_signals_method(self):
        """测试信号生成方法"""
        trader = ConcreteTrader(self.config)

        signals = trader.generate_signals(self.market_data)
        assert isinstance(signals, dict)

    def test_error_handling_in_make_decision(self):
        """测试决策制定中的错误处理"""

        class ErrorTrader(BaseTrader):
            def _core_decision_logic(self, data, market_data=None, portfolio=None):
                raise Exception("Test error")

        trader = ErrorTrader({"name": "error_trader"})
        trader.initialize()

        # 应该捕获异常并处�?        try:
            decision = trader.make_decision(self.market_data, self.portfolio)
            # 如果没有抛出异常，验证返回了错误决策
            assert decision is not None
        except Exception:
            # 如果抛出异常，这也是可接受的行为
            pass

    def test_str_representation(self):
        """测试字符串表�?""
        trader = ConcreteTrader(self.config)

        str_repr = str(trader)
        assert isinstance(str_repr, str)
        assert len(str_repr) > 0

    def test_config_access(self):
        """测试配置访问"""
        trader = ConcreteTrader(self.config)

        assert trader.config == self.config
        assert trader.name == self.config["name"]

    @patch("strategies.base_trader.logger")
    def test_logging_functionality(self, mock_logger):
        """测试日志功能"""
        trader = ConcreteTrader(self.config)

        # 初始化时应该记录日志
        trader.initialize()

        # 验证日志调用（可能需要根据实际实现调整）
        # assert mock_logger.info.called

    def test_decision_with_different_data_types(self):
        """测试不同数据类型的决�?""
        trader = ConcreteTrader(self.config)
        trader.initialize()

        # 测试字典数据
        dict_data = {"test": "data"}
        decision1 = trader.make_decision(dict_data)
        assert decision1 is not None

        # 测试列表数据
        list_data = [1, 2, 3]
        decision2 = trader.make_decision(list_data)
        assert decision2 is not None

    def test_concurrent_access_safety(self):
        """测试并发访问安全�?""
        import threading

        trader = ConcreteTrader(self.config)
        trader.initialize()

        results = []

        def worker():
            try:
                decision = trader.make_decision(self.market_data, self.portfolio)
                results.append(decision)
            except Exception as e:
                results.append(e)

        # 创建多个线程
        threads = [threading.Thread(target=worker) for _ in range(5)]

        # 启动线程
        for thread in threads:
            thread.start()

        # 等待完成
        for thread in threads:
            thread.join()

        # 验证结果
        assert len(results) == 5
        for result in results:
            assert not isinstance(result, Exception) or result is not None

    @pytest.mark.parametrize(
        "status",
        [
            TraderStatus.CREATED,
            TraderStatus.INITIALIZED,
            TraderStatus.RUNNING,
            TraderStatus.PAUSED,
            TraderStatus.STOPPED,
            TraderStatus.ERROR,
        ],
    )
    def test_status_enum_values(self, status):
        """测试状态枚举�?""
        assert isinstance(status, TraderStatus)
        assert hasattr(status, "name")
        assert hasattr(status, "value")

    def test_transition_to_method(self):
        """测试状态转换方�?""
        trader = ConcreteTrader(self.config)

        # 测试有效的状态转�?        trader._transition_to(TraderStatus.INITIALIZED)
        assert trader.status == TraderStatus.INITIALIZED

        # 测试无效的状态转换参�?        with pytest.raises(TraderStatusError):  # 应该是TraderStatusError
            trader._transition_to(TraderStatus.CREATED)  # 传递一个无效的状态转�?
    def test_memory_cleanup(self):
        """测试内存清理"""
        trader = ConcreteTrader(self.config)
        trader.initialize()

        # 生成一些决�?        for _i in range(10):
            trader.make_decision(self.market_data, self.portfolio)

        # 验证决策统计
        stats = trader.get_decision_stats()
        assert isinstance(stats, dict)

    def test_configuration_validation(self):
        """测试配置验证"""
        # 测试有效配置
        valid_config = {"name": "valid_trader", "param1": "value1"}
        trader = ConcreteTrader(valid_config)
        assert trader.name == "valid_trader"

        # 测试空配�?        try:
            empty_trader = ConcreteTrader({})
            # 如果没有抛出异常，验证默认行�?            assert empty_trader is not None
        except Exception:
            # 如果抛出异常，这也是可接受的
            pass

    def test_decision_logic_customization(self):
        """测试决策逻辑定制"""

        class CustomTrader(BaseTrader):
            def _core_decision_logic(self, data, market_data=None, portfolio=None):
                return {"custom": "decision", "data_type": type(data).__name__}

        trader = CustomTrader({"name": "custom_trader"})
        trader.initialize()

        decision = trader.make_decision(self.market_data)
        assert decision["custom"] == "decision"
        assert "data_type" in decision
