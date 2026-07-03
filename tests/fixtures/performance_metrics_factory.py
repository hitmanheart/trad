#!/usr/bin/env python3
"""
PerformanceMetrics test data factory

Provide unified 40-field PerformanceMetrics test data creation and validation functions:
1. Preset scenario data (default, realistic, high performance, low performance)
2. Custom data creation
3. Batch data generation
4. Data validation functions
"""

from collections.abc import Mapping
from typing import Any, TypeAlias, cast

from share.contracts.unified_evaluator_schema import PerformanceMetrics

MetricValue: TypeAlias = float | int
MetricPayload: TypeAlias = Mapping[str, MetricValue]


class PerformanceMetricsFactory:
    """PerformanceMetrics test data factory"""

    REQUIRED_FIELDS = list(PerformanceMetrics.field_names())

    # Default value configuration
    DEFAULT_VALUES: MetricPayload = {
        # Basic return metrics
        "total_return": 0.0,
        "annualized_return": 0.0,
        "max_drawdown": 0.0,
        "sharpe_ratio": 0.0,
        # Risk metrics
        "volatility": 0.0,
        "downside_deviation": 0.0,
        "var_95": 0.0,
        "cvar_95": 0.0,
        "beta": 0.0,
        "alpha": 0.0,
        # Ratio metrics
        "information_ratio": 0.0,
        "calmar_ratio": 0.0,
        "sortino_ratio": 0.0,
        # Trading metrics
        "win_rate": 0.0,
        "profit_factor": 0.0,
        "stability_score": 0.0,
        "consistency_score": 0.0,
        # Trading statistics
        "total_trades": 0,
        "winning_trades": 0,
        "losing_trades": 0,
        "avg_trade_duration": 0.0,
        # Tracking metrics
        "tracking_error": 0.0,
        # Adaptation metrics
        "volatility_adaptation": 0.0,
        "trend_adaptation": 0.0,
        "trade_efficiency": 0.0,
        "position_efficiency": 0.0,
        # Innovation metrics
        "novelty_score": 0.0,
        "diversity_score": 0.0,
        "innovation_index": 0.0,
        # Reinforcement learning metrics
        "mean_reward": 0.0,
        "std_reward": 0.0,
        "policy_entropy": 0.0,
        "value_loss": 0.0,
        "policy_loss": 0.0,
        # Comprehensive metrics
        "overall_fitness": 0.0,
    }

    # Typical values for realistic market performance
    REALISTIC_VALUES: MetricPayload = {
        "total_return": 0.15,
        "annualized_return": 0.12,
        "max_drawdown": -0.08,
        "sharpe_ratio": 1.2,
        "volatility": 0.18,
        "downside_deviation": 0.12,
        "var_95": -0.05,
        "cvar_95": -0.07,
        "beta": 1.1,
        "alpha": 0.03,
        "information_ratio": 0.8,
        "calmar_ratio": 1.5,
        "sortino_ratio": 1.6,
        "win_rate": 0.55,
        "profit_factor": 1.4,
        "stability_score": 0.7,
        "consistency_score": 0.6,
        "total_trades": 100,
        "winning_trades": 55,
        "losing_trades": 45,
        "avg_trade_duration": 2.5,
        "tracking_error": 0.05,
        "volatility_adaptation": 0.7,
        "trend_adaptation": 0.6,
        "trade_efficiency": 0.65,
        "position_efficiency": 0.68,
        "novelty_score": 0.6,
        "diversity_score": 0.7,
        "innovation_index": 0.65,
        "mean_reward": 0.15,
        "std_reward": 0.08,
        "policy_entropy": 0.5,
        "value_loss": 0.02,
        "policy_loss": 0.01,
        "overall_fitness": 0.72,
    }

    # Typical values for high-performance strategies
    HIGH_PERFORMANCE_VALUES: MetricPayload = {
        "total_return": 0.35,
        "annualized_return": 0.28,
        "max_drawdown": -0.05,
        "sharpe_ratio": 2.5,
        "volatility": 0.15,
        "downside_deviation": 0.08,
        "var_95": -0.03,
        "cvar_95": -0.04,
        "beta": 0.9,
        "alpha": 0.08,
        "information_ratio": 1.8,
        "calmar_ratio": 5.6,
        "sortino_ratio": 3.5,
        "win_rate": 0.75,
        "profit_factor": 2.8,
        "stability_score": 0.9,
        "consistency_score": 0.85,
        "total_trades": 150,
        "winning_trades": 112,
        "losing_trades": 38,
        "avg_trade_duration": 1.8,
        "tracking_error": 0.02,
        "volatility_adaptation": 0.9,
        "trend_adaptation": 0.88,
        "trade_efficiency": 0.9,
        "position_efficiency": 0.93,
        "novelty_score": 0.85,
        "diversity_score": 0.9,
        "innovation_index": 0.88,
        "mean_reward": 0.35,
        "std_reward": 0.05,
        "policy_entropy": 0.8,
        "value_loss": 0.005,
        "policy_loss": 0.003,
        "overall_fitness": 0.88,
    }

    @classmethod
    def _create_metrics(cls, values: MetricPayload) -> PerformanceMetrics:
        return PerformanceMetrics(**cast(dict[str, Any], dict(values)))

    @classmethod
    def create_from_dict(cls, values: Mapping[str, Any]) -> PerformanceMetrics:
        """Create PerformanceMetrics instance from dictionary"""
        # Use default values to fill missing fields
        complete_values = dict(cls.DEFAULT_VALUES)
        complete_values.update(values)
        return cls._create_metrics(cast(MetricPayload, complete_values))

    @classmethod
    def create_custom(cls, **overrides: Any) -> PerformanceMetrics:
        """Create PerformanceMetrics instance with partial overrides (test helper)."""
        return cls.create_from_dict(overrides)

    @classmethod
    def create_default(cls) -> PerformanceMetrics:
        """Create default value instance"""
        return cls._create_metrics(cls.DEFAULT_VALUES)

    @classmethod
    def create_realistic(cls) -> PerformanceMetrics:
        """Create realistic scenario instance"""
        return cls._create_metrics(cls.REALISTIC_VALUES)

    @classmethod
    def create_high_performance(cls) -> PerformanceMetrics:
        """Create high performance scenario instance"""
        return cls._create_metrics(cls.HIGH_PERFORMANCE_VALUES)

    @classmethod
    def create_low_performance(cls) -> PerformanceMetrics:
        """Create low performance scenario instance"""
        low_values = dict(cls.DEFAULT_VALUES)
        low_values.update(
            {
                "total_return": -0.15,
                "annualized_return": -0.12,
                "max_drawdown": -0.25,
                "sharpe_ratio": -0.5,
                "win_rate": 0.35,
                "profit_factor": 0.6,
                "overall_fitness": 0.25,
            }
        )
        return cls._create_metrics(low_values)

    @classmethod
    def create_batch(cls, count: int, scenario: str = "realistic") -> list[PerformanceMetrics]:
        """Batch create instances"""
        scenario_map = {
            "default": cls.create_default,
            "realistic": cls.create_realistic,
            "high_performance": cls.create_high_performance,
            "low_performance": cls.create_low_performance,
        }

        if scenario not in scenario_map:
            raise ValueError(f"Unknown scenario: {scenario}")

        creator = scenario_map[scenario]
        return [creator() for _ in range(count)]

    @classmethod
    def validate_completeness(cls, metrics: PerformanceMetrics) -> bool:
        """Validate field completeness"""
        for field in cls.REQUIRED_FIELDS:
            if not hasattr(metrics, field):
                return False
        return True

    @classmethod
    def get_field_names(cls) -> list[str]:
        """Get all field names"""
        return cls.REQUIRED_FIELDS.copy()

    @classmethod
    def get_int_fields(cls) -> set[str]:
        """Get integer type fields"""
        return {"total_trades", "winning_trades", "losing_trades"}

    @classmethod
    def get_float_fields(cls) -> set[str]:
        """Get float type fields"""
        return set(cls.REQUIRED_FIELDS) - cls.get_int_fields()

    # Predefined test scenarios
    TEST_SCENARIOS = [
        {
            "name": "default",
            "description": "Default zero value scenario",
            "creator": lambda: PerformanceMetricsFactory.create_default(),
        },
        {
            "name": "realistic",
            "description": "Realistic market performance scenario",
            "creator": lambda: PerformanceMetricsFactory.create_realistic(),
        },
        {
            "name": "high_performance",
            "description": "High performance strategy scenario",
            "creator": lambda: PerformanceMetricsFactory.create_high_performance(),
        },
        {
            "name": "low_performance",
            "description": "Low performance strategy scenario",
            "creator": lambda: PerformanceMetricsFactory.create_low_performance(),
        },
    ]
