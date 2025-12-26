#!/usr/bin/env python3
"""
Event Types

Define event types used in event-driven backtesting framework.
Created based on usage patterns in backtest_engine.py and various test files.
"""

from enum import Enum


class EventType(Enum):
    """Event types for event-driven backtesting system"""

    # Market events
    MARKET_OPEN = "market_open"
    MARKET_CLOSE = "market_close"
    MARKET_DATA_UPDATE = "market_data_update"

    # Trading events
    ORDER_PLACED = "order_placed"
    ORDER_FILLED = "order_filled"
    ORDER_CANCELLED = "order_cancelled"
    POSITION_UPDATE = "position_update"

    # Strategy events
    STRATEGY_SIGNAL = "strategy_signal"
    STRATEGY_UPDATE = "strategy_update"
    STRATEGY_ERROR = "strategy_error"

    # Portfolio events
    PORTFOLIO_UPDATE = "portfolio_update"
    PORTFOLIO_REBALANCE = "portfolio_rebalance"

    # Risk management events
    RISK_LIMIT_BREACH = "risk_limit_breach"
    RISK_ALERT = "risk_alert"

    # Performance events
    PERFORMANCE_UPDATE = "performance_update"
    PERFORMANCE_REPORT = "performance_report"

    # System events
    SYSTEM_START = "system_start"
    SYSTEM_STOP = "system_stop"
    SYSTEM_ERROR = "system_error"

    # Data events
    DATA_LOADED = "data_loaded"
    DATA_ERROR = "data_error"
    DATA_GAP_DETECTED = "data_gap_detected"
    DATA_UPDATED = "data_updated"

    # Backtesting events
    BACKTEST_START = "backtest_start"
    BACKTEST_COMPLETE = "backtest_complete"
    BACKTEST_ERROR = "backtest_error"

    # Evolution events
    EVOLUTION_START = "evolution_start"
    EVOLUTION_GENERATION_COMPLETE = "evolution_generation_complete"
    EVOLUTION_COMPLETE = "evolution_complete"

    # Monitoring events
    MONITORING_ALERT = "monitoring_alert"
    MONITORING_STATUS_UPDATE = "monitoring_status_update"


class EventPriority(Enum):
    """Event priority levels"""

    LOW = 0
    NORMAL = 1
    HIGH = 2
    CRITICAL = 3
