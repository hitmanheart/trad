import pytest
from strategies.base_trader import BaseTrader, TraderStatus
from core.exceptions import (
    TraderInitializationError,
    TraderStatusError,
    DataValidationError,
    TraderConfigError,
)

class TestTraderExceptions:
    """测试 BaseTrader 的异常处理"""

    def test_initialization_with_invalid_config(self):
        """测试使用无效配置初始化时是否引发 TraderInitializationError"""
        with pytest.raises(TraderInitializationError, match="Failed to initialize trader"):
            BaseTrader(config="not a dict")

    def test_transition_to_invalid_status_type(self):
        """测试向无效状态类型转换时是否引发 TraderStatusError"""
        trader = BaseTrader()
        with pytest.raises(TraderStatusError, match="Invalid status type"):
            trader._transition_to("invalid_status")

    def test_validate_data_with_none(self):
        """测试使用 None 数据调用 _validate_data 时是否引发 DataValidationError"""
        trader = BaseTrader()
        with pytest.raises(DataValidationError, match="Input data cannot be None"):
            trader._validate_data(None)

    def test_make_decision_handles_data_validation_error(self, caplog):
        """测试 make_decision 是否能正确处理 DataValidationError"""
        trader = BaseTrader()
        trader.initialize()
        
        # 模拟 _validate_data 引发 DataValidationError
        with pytest.raises(DataValidationError):
            trader._validate_data(None)

        # 验证在 make_decision 中是否捕获并处理了异常
        decision = trader.make_decision(None)
        
        assert trader.get_status() == TraderStatus.ERROR
        assert "An error occurred during decision making" in caplog.text
        assert decision == trader.generate_empty_decision()