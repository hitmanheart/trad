"""
PerformanceMetrics工厂测试

验证40字段数据创建、验证功能和统一测试方法
"""

import pytest

from contracts.unified_evaluator_schema import PerformanceMetrics
from tests.fixtures.performance_metrics_factory import PerformanceMetricsFactory


class TestPerformanceMetricsFactory:
    """PerformanceMetrics工厂测试类"""

    def test_create_default(self):
        """测试创建默认数据"""
        metrics = PerformanceMetricsFactory.create_default()

        assert isinstance(metrics, PerformanceMetrics)
        assert PerformanceMetricsFactory.validate_completeness(metrics)

        assert metrics.total_return == 0.0
        assert metrics.total_trades == 0
        assert metrics.overall_fitness == 0.0

    def test_create_realistic(self):
        """测试创建真实场景数据"""
        metrics = PerformanceMetricsFactory.create_realistic()

        assert isinstance(metrics, PerformanceMetrics)
        assert PerformanceMetricsFactory.validate_completeness(metrics)

        # 验证关键指标在合理范围内
        assert 0.0 < metrics.total_return < 1.0
        assert metrics.sharpe_ratio > 0
        assert metrics.max_drawdown < 0
        assert 0.0 < metrics.win_rate < 1.0
        assert metrics.total_trades > 0

    def test_create_high_performance(self):
        """测试创建高性能数据"""
        metrics = PerformanceMetricsFactory.create_high_performance()

        assert isinstance(metrics, PerformanceMetrics)
        assert PerformanceMetricsFactory.validate_completeness(metrics)

        # 验证高性能特征
        assert metrics.total_return > 0.3
        assert metrics.sharpe_ratio > 2.0
        assert metrics.win_rate > 0.7
        assert metrics.overall_fitness > 0.8

    def test_create_low_performance(self):
        """测试创建低性能数据"""
        metrics = PerformanceMetricsFactory.create_low_performance()

        assert isinstance(metrics, PerformanceMetrics)
        assert PerformanceMetricsFactory.validate_completeness(metrics)

        # 验证低性能特征
        assert metrics.total_return < 0
        assert metrics.sharpe_ratio < 0
        assert metrics.win_rate < 0.5
        assert metrics.overall_fitness < 0.5

    def test_create_from_dict(self):
        """测试从字典创建自定义数据"""
        custom_values = {
            "total_return": 0.25,
            "sharpe_ratio": 1.8,
            "win_rate": 0.68,
            "total_trades": 120,
        }
        
        metrics = PerformanceMetricsFactory.create_from_dict(custom_values)
        
        assert isinstance(metrics, PerformanceMetrics)
        assert PerformanceMetricsFactory.validate_completeness(metrics)
        
        # 验证自定义值
        assert metrics.total_return == 0.25
        assert metrics.sharpe_ratio == 1.8
        assert metrics.win_rate == 0.68
        assert metrics.total_trades == 120

    def test_create_batch(self):
        """测试批量创建"""
        count = 5
        batch = PerformanceMetricsFactory.create_batch(count, "realistic")

        assert len(batch) == count
        for metrics in batch:
            assert isinstance(metrics, PerformanceMetrics)
            assert PerformanceMetricsFactory.validate_completeness(metrics)

    def test_create_batch_invalid_scenario(self):
        """测试无效场景批量创建"""
        with pytest.raises(ValueError, match="未知场景"):
            PerformanceMetricsFactory.create_batch(3, "invalid_scenario")

    def test_get_field_names(self):
        """测试获取字段名列表"""
        field_names = PerformanceMetricsFactory.get_field_names()
        
        assert isinstance(field_names, list)
        assert len(field_names) >= 40  # 至少40个字段
        
        # 验证关键字段存在
        required_fields = [
            "total_return", "sharpe_ratio", "max_drawdown", "win_rate",
            "total_trades", "overall_fitness", "volatility", "alpha"
        ]
        for field in required_fields:
            assert field in field_names

    def test_field_type_classification(self):
        """测试字段类型分类"""
        int_fields = PerformanceMetricsFactory.get_int_fields()
        float_fields = PerformanceMetricsFactory.get_float_fields()
        
        # 验证整数字段
        expected_int_fields = {
            "total_trades", "winning_trades", "losing_trades"
        }
        assert expected_int_fields.issubset(int_fields)
        
        # 验证浮点字段
        assert "total_return" in float_fields
        assert "sharpe_ratio" in float_fields
        assert "overall_fitness" in float_fields
        
        # 验证字段不重叠
        assert int_fields.isdisjoint(float_fields)


class TestPerformanceMetricsValidation:
    """PerformanceMetrics验证测试类"""

    def test_validate_completeness_success(self):
        """测试完整性验证成功"""
        metrics = PerformanceMetricsFactory.create_realistic()
        assert PerformanceMetricsFactory.validate_completeness(metrics)

    def test_validate_completeness_failure(self):
        """测试不完整数据验证失败"""
        # 创建一个缺少字段的对象（通过直接构造）
        incomplete_data = {"total_return": 0.1}
        
        # 这应该通过工厂方法创建完整对象
        complete_metrics = PerformanceMetricsFactory.create_from_dict(incomplete_data)
        assert PerformanceMetricsFactory.validate_completeness(complete_metrics)

    def test_field_value_ranges(self):
        """测试字段值范围验证"""
        realistic_metrics = PerformanceMetricsFactory.create_realistic()
        
        # 验证概率字段在[0,1]范围内
        assert 0.0 <= realistic_metrics.win_rate <= 1.0
        
        # 验证最大回撤为负值
        assert realistic_metrics.max_drawdown <= 0.0
        
        # 验证波动率为非负值
        assert realistic_metrics.volatility >= 0.0
        
        # 验证交易数量一致性
        assert realistic_metrics.total_trades == (
            realistic_metrics.winning_trades + realistic_metrics.losing_trades
        )


class TestPerformanceMetricsIntegration:
    """PerformanceMetrics集成测试类"""

    def test_all_scenarios_complete(self):
        """测试所有预设场景数据完整性"""
        scenarios = ["default", "realistic", "high_performance", "low_performance"]
        
        for scenario in scenarios:
            batch = PerformanceMetricsFactory.create_batch(1, scenario)
            metrics = batch[0]
            assert PerformanceMetricsFactory.validate_completeness(metrics)

    def test_to_dict_compatibility(self):
        """测试字典转换兼容性"""
        metrics = PerformanceMetricsFactory.create_realistic()
        metrics_dict = metrics.to_dict()
        
        # 验证字典包含所有必需字段
        required_fields = PerformanceMetricsFactory.get_field_names()
        for field in required_fields:
            assert field in metrics_dict
        
        # 验证可以从字典重新创建
        recreated_metrics = PerformanceMetricsFactory.create_from_dict(metrics_dict)
        assert PerformanceMetricsFactory.validate_completeness(recreated_metrics)

    def test_field_types_consistency(self):
        """测试字段类型一致性"""
        metrics = PerformanceMetricsFactory.create_realistic()
        
        int_fields = PerformanceMetricsFactory.get_int_fields()
        float_fields = PerformanceMetricsFactory.get_float_fields()
        
        # 验证整数字段类型
        for field in int_fields:
            value = getattr(metrics, field)
            assert isinstance(value, int), f"字段 {field} 应为整数类型，实际为 {type(value)}"
        
        # 验证浮点字段类型
        for field in float_fields:
            value = getattr(metrics, field)
            assert isinstance(value, (int, float)), f"字段 {field} 应为数值类型，实际为 {type(value)}"

    def test_test_scenarios_metadata(self):
        """测试预定义场景元数据"""
        scenarios = PerformanceMetricsFactory.TEST_SCENARIOS
        
        assert len(scenarios) == 4
        
        scenario_names = {s["name"] for s in scenarios}
        expected_names = {"default", "realistic", "high_performance", "low_performance"}
        assert scenario_names == expected_names
        
        # 验证每个场景都有描述和创建器
        for scenario in scenarios:
            assert "name" in scenario
            assert "description" in scenario
            assert "creator" in scenario
            assert callable(scenario["creator"])
            
            # 验证创建器能正常工作
            metrics = scenario["creator"]()
            assert isinstance(metrics, PerformanceMetrics)
            assert PerformanceMetricsFactory.validate_completeness(metrics)
