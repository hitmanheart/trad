#!/usr/bin/env python3
"""
PerformanceMetrics测试数据工厂

提供统一的40字段PerformanceMetrics测试数据创建和验证功能：
1. 预设场景数据（默认、真实、高性能、低性能）
2. 自定义数据创建
3. 批量数据生成
4. 数据验证功能
"""

from collections.abc import Mapping
from typing import Any

from contracts.unified_evaluator_schema import PerformanceMetrics


class PerformanceMetricsFactory:
    """PerformanceMetrics测试数据工厂"""

    REQUIRED_FIELDS = list(PerformanceMetrics.field_names())

    # 默认值配置
    DEFAULT_VALUES = {
        # 基础指标
        "total_return": 0.0,
        "annualized_return": 0.0,
        "max_drawdown": 0.0,
        "sharpe_ratio": 0.0,
        
        # 风险指标
        "volatility": 0.0,
        "downside_deviation": 0.0,
        "var_95": 0.0,
        "cvar_95": 0.0,
        "beta": 0.0,
        "alpha": 0.0,
        
        # 效率指标
        "information_ratio": 0.0,
        "calmar_ratio": 0.0,
        "sortino_ratio": 0.0,
        
        # 稳定性指标
        "win_rate": 0.0,
        "profit_factor": 0.0,
        "stability_score": 0.0,
        "consistency_score": 0.0,
        
        # 行为指标
        "total_trades": 0,
        "winning_trades": 0,
        "losing_trades": 0,
        "avg_trade_duration": 0.0,
        
        # 相对指标
        "alpha": 0.0,
        "beta": 0.0,
        "tracking_error": 0.0,
        
        # 适应性指标
        "volatility_adaptation": 0.0,
        "trend_adaptation": 0.0,
        "trade_efficiency": 0.0,
        "position_efficiency": 0.0,
        
        # 新颖性指标
        "novelty_score": 0.0,
        "diversity_score": 0.0,
        "innovation_index": 0.0,
        
        # 强化学习指标
        "mean_reward": 0.0,
        "std_reward": 0.0,
        "policy_entropy": 0.0,
        "value_loss": 0.0,
        "policy_loss": 0.0,
        
        # 整体适应度
        "overall_fitness": 0.0,
    }

    # 真实场景值
    REALISTIC_VALUES = {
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
        "alpha": 0.03,
        "beta": 1.1,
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

    # 高性能场景值
    HIGH_PERFORMANCE_VALUES = {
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
        "alpha": 0.08,
        "beta": 0.9,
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
    def create_from_dict(cls, values: Mapping[str, Any]) -> PerformanceMetrics:
        """从字典创建PerformanceMetrics实例"""
        # 使用默认值填充缺失字段
        complete_values = cls.DEFAULT_VALUES.copy()
        complete_values.update(values)
        return PerformanceMetrics(**complete_values)

    @classmethod
    def create_default(cls) -> PerformanceMetrics:
        """创建默认值实例"""
        return PerformanceMetrics(**cls.DEFAULT_VALUES)

    @classmethod
    def create_realistic(cls) -> PerformanceMetrics:
        """创建真实场景实例"""
        return PerformanceMetrics(**cls.REALISTIC_VALUES)

    @classmethod
    def create_high_performance(cls) -> PerformanceMetrics:
        """创建高性能场景实例"""
        return PerformanceMetrics(**cls.HIGH_PERFORMANCE_VALUES)

    @classmethod
    def create_low_performance(cls) -> PerformanceMetrics:
        """创建低性能场景实例"""
        low_values = cls.DEFAULT_VALUES.copy()
        low_values.update({
            "total_return": -0.15,
            "annualized_return": -0.12,
            "max_drawdown": -0.25,
            "sharpe_ratio": -0.5,
            "win_rate": 0.35,
            "profit_factor": 0.6,
            "overall_fitness": 0.25,
        })
        return PerformanceMetrics(**low_values)

    @classmethod
    def create_batch(cls, count: int, scenario: str = "realistic") -> list[PerformanceMetrics]:
        """批量创建实例"""
        scenario_map = {
            "default": cls.create_default,
            "realistic": cls.create_realistic,
            "high_performance": cls.create_high_performance,
            "low_performance": cls.create_low_performance,
        }
        
        if scenario not in scenario_map:
            raise ValueError(f"未知场景: {scenario}")
        
        creator = scenario_map[scenario]
        return [creator() for _ in range(count)]

    @classmethod
    def validate_completeness(cls, metrics: PerformanceMetrics) -> bool:
        """验证字段完整性"""
        for field in cls.REQUIRED_FIELDS:
            if not hasattr(metrics, field):
                return False
        return True

    @classmethod
    def get_field_names(cls) -> list[str]:
        """获取所有字段名"""
        return cls.REQUIRED_FIELDS.copy()

    @classmethod
    def get_int_fields(cls) -> set[str]:
        """获取整数类型字段"""
        return {
            "total_trades",
            "winning_trades", 
            "losing_trades"
        }

    @classmethod
    def get_float_fields(cls) -> set[str]:
        """获取浮点数类型字段"""
        return set(cls.REQUIRED_FIELDS) - cls.get_int_fields()

    # 预定义测试场景
    TEST_SCENARIOS = [
        {
            "name": "default",
            "description": "默认零值场景",
            "creator": lambda: PerformanceMetricsFactory.create_default(),
        },
        {
            "name": "realistic",
            "description": "真实市场表现场景",
            "creator": lambda: PerformanceMetricsFactory.create_realistic(),
        },
        {
            "name": "high_performance",
            "description": "高性能策略场景",
            "creator": lambda: PerformanceMetricsFactory.create_high_performance(),
        },
        {
            "name": "low_performance", 
            "description": "低性能策略场景",
            "creator": lambda: PerformanceMetricsFactory.create_low_performance(),
        },
    ]
