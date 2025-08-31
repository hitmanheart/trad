"""
资金行为事件驱动集成测试
验证资金事件到训练任务的完整链路
"""

from unittest.mock import AsyncMock, Mock

import pytest

from news.training_coordinator import TrainingCoordinator
from strategies.capital.event_response_templates import EventResponseManager
from strategies.capital.fund_event_integration import FundEventIntegration
from strategies.capital.fund_event_listener import FundEventListener


class TestFundEventIntegration:
    """资金行为事件集成测试"""

    @pytest.fixture
    def mock_training_coordinator(self):
        """模拟训练协调器"""
        coordinator = Mock(spec=TrainingCoordinator)
        coordinator.schedule_immediate_training = AsyncMock()
        coordinator.log_audit = AsyncMock()
        return coordinator

    @pytest.fixture
    def fund_integration(self, mock_training_coordinator):
        """创建资金事件集成实例"""
        return FundEventIntegration(mock_training_coordinator)

    @pytest.mark.asyncio
    async def test_integration_initialization(self, fund_integration):
        """测试集成初始化"""
        assert fund_integration.training_coordinator is not None
        assert fund_integration.event_listener is not None
        assert fund_integration.response_manager is not None
        assert fund_integration.event_task_mapping is not None

    @pytest.mark.asyncio
    async def test_validate_integration(self, fund_integration):
        """测试集成验证"""
        is_valid = await fund_integration.validate_integration()
        assert is_valid is True

    @pytest.mark.asyncio
    async def test_handle_large_order_event(self, fund_integration):
        """测试大单异常事件处理"""
        event_data = {
            "event_type": "large_order_anomaly",
            "severity": "high",
            "threshold": 2000000,
            "sector": "technology",
            "event_id": "test_001",
        }

        await fund_integration._handle_fund_event(event_data)

        # 验证训练任务被调度
        fund_integration.training_coordinator.schedule_immediate_training.assert_called_once()

        # 验证审计日志被记录
        fund_integration.training_coordinator.log_audit.assert_called_once()

    @pytest.mark.asyncio
    async def test_handle_margin_event(self, fund_integration):
        """测试融资融券异常事件处理"""
        event_data = {
            "event_type": "margin_expansion_anomaly",
            "severity": "medium",
            "change_ratio": 0.3,
            "market_cap": "large",
            "event_id": "test_002",
        }

        await fund_integration._handle_fund_event(event_data)

        # 验证训练任务参数
        call_args = fund_integration.training_coordinator.schedule_immediate_training.call_args[0][0]
        assert call_args["task_type"] == "margin_analysis_training"
        assert call_args["parameters"]["margin_change_threshold"] == 0.3

    @pytest.mark.asyncio
    async def test_get_analysis_period(self, fund_integration):
        """测试分析周期获取"""
        assert fund_integration._get_analysis_period("large_order_anomaly") == 3
        assert fund_integration._get_analysis_period("margin_expansion_anomaly") == 5
        assert fund_integration._get_analysis_period("unknown_event") == 5

    def test_event_task_mapping(self, fund_integration):
        """测试事件到任务映射"""
        mapping = fund_integration.event_task_mapping
        assert "large_order_anomaly" in mapping
        assert "margin_expansion_anomaly" in mapping
        assert "block_trade_discount_anomaly" in mapping
        assert "foreign_flow_anomaly" in mapping

    @pytest.mark.asyncio
    async def test_log_event_audit(self, fund_integration):
        """测试事件审计日志"""
        event_data = {"event_type": "test_event", "severity": "low", "event_id": "audit_test"}
        response_plan = {"primary_action": "monitor"}

        await fund_integration._log_event_audit(event_data, response_plan)

        fund_integration.training_coordinator.log_audit.assert_called_once()
        audit_entry = fund_integration.training_coordinator.log_audit.call_args[0][0]
        assert audit_entry["stage"] == "fund_event_integration"
        assert audit_entry["trace_id"] == "audit_test"


class TestEventResponseTemplates:
    """事件响应模板测试"""

    @pytest.fixture
    def response_manager(self):
        """创建响应管理器"""
        return EventResponseManager()

    def test_initialization(self, response_manager):
        """测试初始化"""
        assert len(response_manager.templates) > 0
        assert "large_order_anomaly" in response_manager.templates

    def test_get_response_template(self, response_manager):
        """测试获取响应模板"""
        template = response_manager.get_response_template("large_order_anomaly")
        assert template is not None
        assert template.event_type == "large_order_anomaly"
        assert template.severity == "high"

    def test_generate_response_plan_no_events(self, response_manager):
        """测试无事件时的响应计划"""
        plan = response_manager.generate_response_plan([])
        assert plan["action"] == "观望"
        assert plan["parameters"] == {}

    def test_generate_response_plan_with_events(self, response_manager):
        """测试有事件时的响应计划"""
        events = [
            {"event_type": "large_order_anomaly", "severity": "high"},
            {"event_type": "margin_expansion_anomaly", "severity": "medium"},
        ]

        plan = response_manager.generate_response_plan(events)
        assert plan["primary_action"] is not None
        assert plan["affected_events"] == 2
        assert "high" in plan["severity_distribution"]

    def test_adjust_parameters_by_market_context(self, response_manager):
        """测试市场环境参数调整"""
        response_plan = {"primary_action": "加仓", "parameters": {"position_adjustment": 0.1}}

        # 高波动环境
        adjusted = response_manager.adjust_parameters_by_market_context(response_plan, 0.4, "bull")
        assert adjusted["parameters"]["position_adjustment"] > 0.1

        # 低波动环境
        adjusted = response_manager.adjust_parameters_by_market_context(response_plan, 0.05, "bear")
        assert adjusted["parameters"]["position_adjustment"] < 0.1

    def test_create_custom_template(self, response_manager):
        """测试创建自定义模板"""
        template = response_manager.create_custom_template(
            event_type="custom_test", severity="medium", action="测试动作", parameters={"test": 1}, rationale="测试理由"
        )

        assert template.event_type == "custom_test"
        assert "custom_test_medium" in response_manager.templates


class TestFundEventListener:
    """资金事件监听器测试"""

    @pytest.fixture
    def event_listener(self):
        """创建事件监听器"""
        return FundEventListener()

    def test_initialization(self, event_listener):
        """测试初始化"""
        assert event_listener.thresholds is not None
        assert event_listener.event_count == 0
        assert event_listener.last_event_time is None

    def test_event_detection(self, event_listener):
        """测试事件检测"""
        # 模拟交易数据
        import pandas as pd

        transaction_data = pd.DataFrame(
            {"amount": [1000000, 2000000, 500000], "price": [10, 12, 9], "volume": [100000, 166667, 55556]}
        )

        events = event_listener.monitor_capital_events(transaction_data)

        # 验证事件被检测
        assert isinstance(events, list)
        if events:
            assert event_listener.event_count > 0
            assert event_listener.last_event_time is not None

    def test_threshold_configuration(self, event_listener):
        """测试阈值配置"""
        assert "large_order_ratio" in event_listener.thresholds
        assert "margin_expansion" in event_listener.thresholds
        assert "block_trade_discount" in event_listener.thresholds
        assert "foreign_flow_threshold" in event_listener.thresholds


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
