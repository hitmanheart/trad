"""
PerformanceMetrics契约测试

验证44字段指标体系的完整性和业务逻辑正确性
"""

from dataclasses import fields
from typing import get_type_hints

import numpy as np
import pytest

from share.contracts.unified_evaluator_schema import (
    MetricCategorySummary,
    MetricFieldMappingValidation,
    PerformanceMetrics,
)


class TestPerformanceMetricsContract:
    """PerformanceMetrics契约测试"""

    def test_field_completeness_40_fields(self) -> None:
        """测试44字段完整性"""
        metrics = PerformanceMetrics()

        expected_fields = [
            "total_return",
            "annualized_return",
            "cumulative_return",
            "profitability_after_fee",
            "offline_eval_window_average_return_20d",
            "volatility",
            "max_drawdown",
            "var_95",
            "cvar_95",
            "downside_deviation",
            "sharpe_ratio",
            "sortino_ratio",
            "calmar_ratio",
            "information_ratio",
            "win_rate",
            "profit_factor",
            "profitable_month_ratio_20d",
            "recovery_factor",
            "stability_score",
            "consistency_score",
            "trade_frequency",
            "avg_holding_period",
            "turnover_rate",
            "turnover_cost_ratio",
            "alpha",
            "beta",
            "tracking_error",
            "total_trades",
            "winning_trades",
            "losing_trades",
            "avg_trade_duration",
            "volatility_adaptation",
            "trend_adaptation",
            "trade_efficiency",
            "position_efficiency",
            "novelty_score",
            "diversity_score",
            "innovation_index",
            "mean_reward",
            "std_reward",
            "policy_entropy",
            "value_loss",
            "policy_loss",
            "overall_fitness",
        ]

        for field in expected_fields:
            assert hasattr(metrics, field), f"缺少必需字段: {field}"

        actual_fields = [field_meta.name for field_meta in fields(PerformanceMetrics)]
        assert len(actual_fields) == 44, f"字段数量错误: 实际{len(actual_fields)}, 期望44"
        assert set(actual_fields) == set(expected_fields)

    def test_field_types_consistency(self) -> None:
        """测试字段类型一致性"""
        metrics = PerformanceMetrics()

        # 浮点数字段
        float_fields = [
            "total_return",
            "annualized_return",
            "cumulative_return",
            "profitability_after_fee",
            "offline_eval_window_average_return_20d",
            "volatility",
            "max_drawdown",
            "var_95",
            "cvar_95",
            "downside_deviation",
            "sharpe_ratio",
            "sortino_ratio",
            "calmar_ratio",
            "information_ratio",
            "win_rate",
            "profit_factor",
            "profitable_month_ratio_20d",
            "recovery_factor",
            "stability_score",
            "consistency_score",
            "trade_frequency",
            "avg_holding_period",
            "turnover_rate",
            "turnover_cost_ratio",
            "alpha",
            "beta",
            "tracking_error",
            "avg_trade_duration",
            "volatility_adaptation",
            "trend_adaptation",
            "trade_efficiency",
            "position_efficiency",
            "novelty_score",
            "diversity_score",
            "innovation_index",
            "mean_reward",
            "std_reward",
            "policy_entropy",
            "value_loss",
            "policy_loss",
            "overall_fitness",
        ]

        # 整数字段
        int_fields = ["total_trades", "winning_trades", "losing_trades"]

        # 验证浮点数字段类型
        for field in float_fields:
            value = getattr(metrics, field)
            assert isinstance(value, (float, type(None))), (
                f"字段{field}应为float类型，实际为{type(value)}"
            )

        # 验证整数字段类型
        for field in int_fields:
            value = getattr(metrics, field)
            assert isinstance(value, (int, type(None))), (
                f"字段{field}应为int类型，实际为{type(value)}"
            )

    def test_default_values(self) -> None:
        """测试默认值设置"""
        metrics = PerformanceMetrics()

        # 验证所有字段都有默认值（None或0.0）
        for attr_name in dir(metrics):
            if not attr_name.startswith("_") and attr_name != "to_dict":
                value = getattr(metrics, attr_name)
                assert value is not None or value == 0.0, f"字段{attr_name}缺少默认值"

    def test_field_value_ranges(self) -> None:
        """测试字段值范围合理性"""
        # 创建具有合理值的指标实例
        metrics = PerformanceMetrics(
            total_return=0.15,
            volatility=0.20,
            sharpe_ratio=1.5,
            max_drawdown=0.10,
            win_rate=0.65,
            total_trades=100,
            winning_trades=65,
            losing_trades=35,
        )

        # 验证百分比字段范围
        assert 0.0 <= metrics.win_rate <= 1.0, "胜率应在0-1之间"
        assert metrics.max_drawdown >= 0.0, "最大回撤应为非负"

        # 验证交易统计一致性
        assert metrics.total_trades == metrics.winning_trades + metrics.losing_trades, (
            "总交易数应等于盈利交易数加亏损交易数"
        )

        # 验证非负字段
        assert metrics.volatility >= 0.0, "波动率应为非负"
        assert metrics.total_trades >= 0, "总交易数应为非负"
        assert metrics.winning_trades >= 0, "盈利交易数应为非负"
        assert metrics.losing_trades >= 0, "亏损交易数应为非负"

    def test_to_dict_method(self) -> None:
        """测试to_dict方法功能"""
        metrics = PerformanceMetrics(total_return=0.15, sharpe_ratio=1.2, max_drawdown=0.08)

        result_dict = metrics.to_dict()

        # 验证返回类型
        assert isinstance(result_dict, dict), "to_dict应返回字典类型"

        # 验证包含所有字段
        assert len(result_dict) == 44, f"字典应包含44个字段，实际包含{len(result_dict)}"

        # 验证特定字段
        assert result_dict["total_return"] == 0.15
        assert result_dict["sharpe_ratio"] == 1.2
        assert result_dict["max_drawdown"] == 0.08

    def test_metric_summary_contracts_are_typed(self) -> None:
        """测试指标映射诊断和分类摘要不再返回裸 JsonDict。"""
        mapping_hints = get_type_hints(PerformanceMetrics.validate_field_mapping)
        summary_hints = get_type_hints(PerformanceMetrics.get_category_summary)
        metrics = PerformanceMetrics(total_return=0.15, sharpe_ratio=1.2)

        mapping_validation = PerformanceMetrics.validate_field_mapping()
        category_summary = metrics.get_category_summary()

        assert mapping_hints["return"] == MetricFieldMappingValidation
        assert summary_hints["return"] == dict[str, MetricCategorySummary]
        assert mapping_validation["mapping_consistent"] is True
        assert mapping_validation["duplicate_fields"] == []
        assert category_summary["return"]["fields"][0] == "total_return"
        assert category_summary["return"]["sum"] >= 0.15

    def test_field_initialization_with_kwargs(self) -> None:
        """测试通过关键字参数初始化字段"""
        metrics = PerformanceMetrics(
            total_return=0.25, volatility=0.18, sharpe_ratio=1.8, win_rate=0.72, total_trades=150
        )

        assert metrics.total_return == 0.25
        assert metrics.volatility == 0.18
        assert metrics.sharpe_ratio == 1.8
        assert metrics.win_rate == 0.72
        assert metrics.total_trades == 150

    def test_field_groups_logical_consistency(self) -> None:
        """测试字段组逻辑一致性"""
        metrics = PerformanceMetrics(
            total_return=0.20,
            annualized_return=0.18,
            volatility=0.15,
            sharpe_ratio=1.2,
            max_drawdown=0.12,
            win_rate=0.68,
            total_trades=200,
            winning_trades=136,
            losing_trades=64,
        )

        # 验证收益指标组一致性
        assert metrics.total_return > 0, "正收益情况下总收益应为正"
        assert metrics.annualized_return > 0, "正收益情况下年化收益应为正"

        # 验证风险指标组一致性
        assert metrics.volatility > 0, "波动率应为正"
        assert 0 <= metrics.max_drawdown <= 1, "最大回撤应在0-1之间"

        # 验证效率指标组一致性
        if metrics.volatility > 0:
            expected_sharpe = metrics.total_return / metrics.volatility
            # 允许一定误差范围
            assert abs(metrics.sharpe_ratio - expected_sharpe) < 0.5, "夏普比率计算应合理"

        # 验证交易统计一致性
        assert metrics.total_trades == metrics.winning_trades + metrics.losing_trades
        calculated_win_rate = (
            metrics.winning_trades / metrics.total_trades if metrics.total_trades > 0 else 0
        )
        assert abs(metrics.win_rate - calculated_win_rate) < 0.01, "胜率计算应一致"

    def test_rl_specific_fields(self) -> None:
        """测试RL专用字段"""
        metrics = PerformanceMetrics(
            mean_reward=15.5, std_reward=8.2, policy_entropy=0.85, value_loss=0.12, policy_loss=0.08
        )

        # 验证RL字段存在且类型正确
        assert isinstance(metrics.mean_reward, float)
        assert isinstance(metrics.std_reward, float)
        assert isinstance(metrics.policy_entropy, float)
        assert isinstance(metrics.value_loss, float)
        assert isinstance(metrics.policy_loss, float)

        # 验证RL字段合理性
        assert metrics.std_reward >= 0, "奖励标准差应为非负"
        assert metrics.policy_entropy >= 0, "策略熵应为非负"
        assert metrics.value_loss >= 0, "价值损失应为非负"
        assert metrics.policy_loss >= 0, "策略损失应为非负"

    def test_overall_fitness_calculation(self) -> None:
        """测试整体适应度计算"""
        metrics = PerformanceMetrics(
            total_return=0.20,
            sharpe_ratio=1.5,
            max_drawdown=0.10,
            win_rate=0.70,
            overall_fitness=0.85,
        )

        # 验证整体适应度字段
        assert isinstance(metrics.overall_fitness, float)
        assert 0.0 <= metrics.overall_fitness <= 1.0, "整体适应度应在0-1之间"

    def test_edge_cases_and_special_values(self) -> None:
        """测试边界情况和特殊值"""
        # 测试零值情况
        metrics_zero = PerformanceMetrics(
            total_return=0.0, volatility=0.0, total_trades=0, winning_trades=0, losing_trades=0
        )

        assert metrics_zero.total_return == 0.0
        assert metrics_zero.volatility == 0.0
        assert metrics_zero.total_trades == 0

        # 测试负值情况
        metrics_negative = PerformanceMetrics(total_return=-0.15, sharpe_ratio=-0.8, alpha=-0.05)

        assert metrics_negative.total_return == -0.15
        assert metrics_negative.sharpe_ratio == -0.8
        assert metrics_negative.alpha == -0.05

    def test_contract_backward_compatibility(self) -> None:
        """测试契约向后兼容性"""
        # 验证旧版本代码仍能正常工作
        metrics = PerformanceMetrics()

        # 基本字段访问
        assert hasattr(metrics, "total_return")
        assert hasattr(metrics, "sharpe_ratio")
        assert hasattr(metrics, "max_drawdown")

        # to_dict方法
        result_dict = metrics.to_dict()
        assert isinstance(result_dict, dict)

        # 字段赋值
        metrics.total_return = 0.15
        assert metrics.total_return == 0.15


class TestPerformanceMetricsIntegration:
    """PerformanceMetrics集成测试"""

    def test_integration_with_evaluators(self) -> None:
        """测试与评估器的集成"""
        # 模拟评估器创建指标的场景
        portfolio_values = [10000, 10150, 10080, 10220, 10180]
        returns = np.diff(portfolio_values) / portfolio_values[:-1]

        # 计算基本指标
        total_return = (portfolio_values[-1] - portfolio_values[0]) / portfolio_values[0]
        volatility = np.std(returns) * np.sqrt(252)  # 年化波动率
        sharpe_ratio = total_return / volatility if volatility > 0 else 0

        # 创建指标实例
        metrics = PerformanceMetrics(
            total_return=total_return,
            volatility=volatility,
            sharpe_ratio=sharpe_ratio,
            total_trades=10,
            winning_trades=6,
            losing_trades=4,
        )

        # 验证指标合理性
        assert isinstance(metrics.total_return, float)
        assert isinstance(metrics.volatility, float)
        assert isinstance(metrics.sharpe_ratio, float)
        assert metrics.total_trades == metrics.winning_trades + metrics.losing_trades

    def test_serialization_deserialization(self) -> None:
        """测试序列化和反序列化"""
        import json

        # 创建指标实例
        original_metrics = PerformanceMetrics(
            total_return=0.18, sharpe_ratio=1.4, max_drawdown=0.09, win_rate=0.67
        )

        # 序列化
        metrics_dict = original_metrics.to_dict()
        json_str = json.dumps(metrics_dict)

        # 反序列化
        loaded_dict = json.loads(json_str)
        reconstructed_metrics = PerformanceMetrics(**loaded_dict)

        # 验证一致性
        assert reconstructed_metrics.total_return == original_metrics.total_return
        assert reconstructed_metrics.sharpe_ratio == original_metrics.sharpe_ratio
        assert reconstructed_metrics.max_drawdown == original_metrics.max_drawdown
        assert reconstructed_metrics.win_rate == original_metrics.win_rate


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
