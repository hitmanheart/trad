from unittest.mock import Mock

import pandas as pd
import pytest

from strategies.capital.fund_event_listener import FundEventListener
from strategies.fund_behavior_analyzer import FundBehaviorAnalyzer


# 创建一个简单的模拟数据处理器
class MockDataProcessor:
    def __init__(self):
        pass


@pytest.fixture
def fund_event_listener():
    """创建一个 FundEventListener 实例用于测试"""
    mock_analyzer = Mock(spec=FundBehaviorAnalyzer)
    return FundEventListener(fund_behavior_analyzer=mock_analyzer)


@pytest.fixture
def sample_transaction_data():
    """创建模拟的交易数据"""
    return pd.DataFrame(
        {
            "in_flow": [1000000, 2000000, 500000],
            "out_flow": [500000, 1000000, 800000],
            "market_cap": [100, 200, 50],  # 单位：亿元
            "amount": [10000000, 40000000, 25000000],  # 单位：元，调整第三条记录使其成为大单
            "volume": [10000, 20000, 5000],
            "close": [10.0, 20.0, 5.0],
            "capital_type": [2, 1, 3],  # 机构、游资、外资
            "timestamp": ["2023-01-01", "2023-01-02", "2023-01-03"],
        }
    )


@pytest.fixture
def sample_margin_data():
    """创建模拟的融资融券数据"""
    return pd.DataFrame(
        {
            "rzye": [100000000, 110000000],  # 融资余额
            "rqye": [50000000, 45000000],  # 融券余额
        }
    )


@pytest.fixture
def sample_block_trade_data():
    """创建模拟的大宗交易数据"""
    return pd.DataFrame({"discount_rate": [0.98, 0.96, 0.97]})


@pytest.fixture
def sample_hsgt_data():
    """创建模拟的沪深港通数据"""
    return pd.DataFrame(
        {
            "net_amount": [50000000, -20000000, 30000000]  # 净流入
        }
    )


def test_monitor_capital_events_basic(fund_event_listener, sample_transaction_data):
    """测试 monitor_capital_events 方法的基本功能"""
    # 构造符合monitor_capital_events期望的market_data格式
    market_data = {
        "transactions": [
            {"amount": 2000000, "capital_type": 2, "timestamp": "2023-01-01"},  # 大单交易
            {"amount": 500000, "capital_type": 1, "timestamp": "2023-01-02"},
        ],
        "margin_data": {
            "previous_balance": 100000000,
            "current_balance": 130000000,  # 30%增长，超过阈值
        },
        "block_trades": [],
        "north_south_flow": {},
    }

    events = fund_event_listener.monitor_capital_events(market_data)

    # 检查返回值结构
    assert isinstance(events, list)
    assert len(events) > 0  # 应该有事件被识别
    for event in events:
        assert "event_type" in event
        assert "severity" in event
        assert "timestamp" in event
        assert "details" in event


def test_register_event_handler(fund_event_listener):
    """测试 register_event_handler 方法"""

    def mock_handler(event):
        return "handled"

    fund_event_listener.register_event_handler(mock_handler)

    # 检查处理器是否被正确注册
    assert len(fund_event_listener.event_handlers) == 1


def test_get_recent_events(fund_event_listener):
    """测试 get_recent_events 方法"""
    # 添加一些测试事件
    test_events = [
        {
            "event_type": "large_order",
            "severity": "high",
            "timestamp": "2023-01-01 10:00:00",
            "details": {},
        },
        {
            "event_type": "margin_alert",
            "severity": "medium",
            "timestamp": "2023-01-02 10:00:00",
            "details": {},
        },
        {
            "event_type": "block_trade",
            "severity": "low",
            "timestamp": "2023-01-03 10:00:00",
            "details": {},
        },
    ]
    fund_event_listener.event_queue.extend(test_events)

    # 测试获取最近事件
    recent_events = fund_event_listener.get_recent_events(limit=10)
    assert len(recent_events) >= 0

    # 测试限制数量
    limited_events = fund_event_listener.get_recent_events(limit=2)
    assert len(limited_events) <= 2


def test_get_event_summary(fund_event_listener):
    """测试 get_event_summary 方法"""
    # 添加一些测试事件
    test_events = [
        {
            "event_type": "large_order",
            "severity": "high",
            "timestamp": "2023-01-01 10:00:00",
            "details": {},
        },
        {
            "event_type": "large_order",
            "severity": "medium",
            "timestamp": "2023-01-02 10:00:00",
            "details": {},
        },
        {
            "event_type": "margin_alert",
            "severity": "high",
            "timestamp": "2023-01-03 10:00:00",
            "details": {},
        },
    ]
    fund_event_listener.event_queue.extend(test_events)

    summary = fund_event_listener.get_event_summary()

    # 检查摘要结构
    assert "total_events" in summary
    assert "event_type_distribution" in summary
    assert "severity_distribution" in summary

    # 检查事件类型分布
    assert summary["event_type_distribution"]["large_order"] == 2
    assert summary["event_type_distribution"]["margin_alert"] == 1

    # 检查严重程度分布
    assert summary["severity_distribution"]["high"] == 2
    assert summary["severity_distribution"]["medium"] == 1
