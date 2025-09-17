from unittest.mock import AsyncMock, Mock, patch

import pytest

from strategies.capital.fund_event_integration import FundEventIntegration


# --- Mock Fixtures ---
@pytest.fixture
def mock_training_coordinator():
    """创建一个模拟的训练协调器。"""
    mock_tc = Mock()
    mock_tc.log_audit = Mock()
    mock_tc.schedule_immediate_training = AsyncMock()
    mock_tc.schedule_training = Mock()
    return mock_tc


@pytest.fixture
def fund_event_integration(mock_training_coordinator):
    """创建一个 FundEventIntegration 实例。"""
    return FundEventIntegration(training_coordinator=mock_training_coordinator)


@pytest.fixture
def sample_transaction_data():
    """模拟交易数据。"""
    return {
        "large_orders": [
            {
                "capital_type": 0,  # 机构
                "amount_ratio": 0.08,
                "net_flow": 5000000,
                "timestamp": "2024-06-15 10:30:00",
            }
        ]
    }


@pytest.fixture
def sample_event_data():
    """模拟一个资金事件。"""
    return {
        "event_type": "large_order_anomaly",
        "severity": "high",
        "event_id": "evt_12345",
        "details": {"capital_type": "机构", "amount_ratio": 0.08, "net_flow": 5000000},
    }


# --- Tests ---
@pytest.mark.asyncio
async def test_start_monitoring(fund_event_integration):
    """测试启动监控功能。"""
    with patch.object(
        fund_event_integration.event_listener, "start_monitoring", new_callable=AsyncMock
    ) as mock_start:
        await fund_event_integration.start_event_monitoring()
        mock_start.assert_called_once()


@pytest.mark.asyncio
async def test_handle_event(fund_event_integration, sample_event_data):
    """测试处理事件的核心逻辑。"""
    with patch.object(
        fund_event_integration.response_manager, "get_response_plan"
    ) as mock_get_plan:
        with patch.object(
            fund_event_integration, "_trigger_training_task", new_callable=AsyncMock
        ) as mock_trigger:
            with patch.object(
                fund_event_integration, "_log_event_audit", new_callable=AsyncMock
            ) as mock_log:
                mock_get_plan.return_value = {
                    "primary_action": "analyze_fund_flow",
                    "parameters": {},
                }

                await fund_event_integration._handle_fund_event(sample_event_data)

                mock_get_plan.assert_called_once_with("large_order_anomaly", "high")
                mock_trigger.assert_called_once()
                mock_log.assert_called_once()


def test_get_response_strategy(fund_event_integration):
    """测试事件到训练任务的映射。"""
    strategy = fund_event_integration.event_task_mapping.get("large_order_anomaly")
    assert strategy == "fund_behavior_training"

    unknown_strategy = fund_event_integration.event_task_mapping.get("unknown_event")
    assert unknown_strategy is None


@pytest.mark.asyncio
async def test_verify_integration(fund_event_integration):
    """测试集成验证功能。"""
    is_valid = await fund_event_integration.validate_integration()
    assert is_valid is True

    # 测试失败情况
    fund_event_integration.training_coordinator = None
    is_valid = await fund_event_integration.validate_integration()
    assert is_valid is False
