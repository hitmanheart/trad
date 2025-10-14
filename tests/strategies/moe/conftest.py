#!/usr/bin/env python3
"""
Configuration and fixtures for MOE strategy tests.

Provides common test fixtures and configuration for MOE strategy testing.
"""


import numpy as np
import pandas as pd
import pytest


@pytest.fixture
def sample_market_data():
    """Generate sample market data for testing"""
    dates = pd.date_range(start='2023-01-01', end='2023-01-31', freq='D')
    data = pd.DataFrame({
        'open': np.random.normal(100, 5, len(dates)),
        'high': np.random.normal(105, 5, len(dates)),
        'low': np.random.normal(95, 5, len(dates)),
        'close': np.random.normal(100, 5, len(dates)),
        'volume': np.random.randint(1000, 10000, len(dates))
    }, index=dates)
    return data


@pytest.fixture
def sample_expert_config():
    """Sample expert configuration for testing"""
    return {
        'momentum_expert': {
            'lookback_period': 20,
            'signal_threshold': 0.1
        },
        'mean_reversion_expert': {
            'lookback_period': 10,
            'reversion_threshold': 0.05
        }
    }


@pytest.fixture
def sample_gating_config():
    """Sample gating network configuration"""
    return {
        'gating_type': 'softmax',
        'learning_rate': 0.01,
        'temperature': 1.0
    }


@pytest.fixture
def sample_strategy_config():
    """Complete MOE strategy configuration"""
    return {
        'experts': ['momentum', 'mean_reversion', 'trend_following'],
        'gating_network': 'softmax',
        'risk_limits': {
            'max_position_size': 0.1,
            'max_drawdown': 0.05,
            'stop_loss': 0.03
        },
        'performance_metrics': ['sharpe_ratio', 'max_drawdown', 'win_rate']
    }
