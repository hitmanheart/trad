"""
EvaluationResult向后兼容性测试

验证方案C实施后，新增的计算属性字段能正确映射到业务系统需要的格式，
确保EvolutionMonitor、StrategySelector等系统能无缝访问所需数据。

测试覆盖：
1. 扁平化字段访问（fitness、sharpe_ratio等）
2. 复合字段访问（trader_fitness、general_performance等）
3. 数据类型和值的正确性
4. 向后兼容性保证
"""

from datetime import datetime

import pytest

from contracts.evaluation_contracts import (
    BasePerformanceMetrics,
    ContextualPerformanceMetrics,
    EvaluationMode,
    EvaluationResult,
    EvaluatorType,
    NoveltyMetrics,
)


class TestEvaluationResultCompatibility:
    """EvaluationResult兼容性字段测试"""

    def setup_method(self):
        """测试数据准备"""
        self.base_metrics = BasePerformanceMetrics(
            total_return=0.15,
            annual_return=0.12,
            max_drawdown=-0.08,
            volatility=0.18,
            sharpe_ratio=1.25,
            calmar_ratio=1.5,
            win_rate=0.65,
            profit_factor=1.8,
            total_trades=100,
            winning_trades=65,
            losing_trades=35,
        )

        self.contextual_metrics = ContextualPerformanceMetrics(
            alpha=0.03,
            beta=0.95,
            volatility_adaptation=0.75,
            trend_adaptation=0.82,
            trade_efficiency=0.68,
            position_efficiency=0.71,
            consistency_score=0.78,
            stability_score=0.85,
        )

        self.novelty_metrics = NoveltyMetrics(
            novelty_score=0.72, diversity_score=0.68, innovation_index=0.75
        )

        self.evaluation_result = EvaluationResult(
            evaluator_type=EvaluatorType.BACKTEST,
            evaluation_mode=EvaluationMode.TRAINING,
            success=True,
            base_metrics=self.base_metrics,
            contextual_metrics=self.contextual_metrics,
            novelty_metrics=self.novelty_metrics,
            overall_fitness=0.85,
            fitness_components={"base": 0.4, "contextual": 0.3, "novelty": 0.15},
            evaluation_start_time=datetime.now(),
            evaluation_end_time=datetime.now(),
            evaluation_duration_seconds=120.5,
        )

    def test_flat_field_access_compatibility(self):
        """测试扁平化字段访问兼容性"""
        result = self.evaluation_result

        # EvolutionMonitor期望的扁平化字段
        assert result.fitness == 0.85
        assert result.sharpe_ratio == 1.25
        assert result.total_return == 0.15
        assert result.max_drawdown == -0.08
        assert result.win_rate == 0.65
        assert result.novelty_score == 0.72
        assert result.diversity_score == 0.68

        # 验证数据类型
        assert isinstance(result.fitness, float)
        assert isinstance(result.sharpe_ratio, float)
        assert isinstance(result.total_return, float)
        assert isinstance(result.max_drawdown, float)
        assert isinstance(result.win_rate, float)
        assert isinstance(result.novelty_score, float)
        assert isinstance(result.diversity_score, float)

    def test_trader_fitness_compatibility(self):
        """测试trader_fitness字段兼容性"""
        result = self.evaluation_result
        trader_fitness = result.trader_fitness

        # 验证字段存在性和类型
        assert isinstance(trader_fitness, dict)

        # 验证必需字段
        expected_fields = [
            "fitness",
            "total_return",
            "sharpe_ratio",
            "max_drawdown",
            "win_rate",
            "calmar_ratio",
            "profit_factor",
            "total_trades",
        ]
        for field in expected_fields:
            assert field in trader_fitness, f"Missing field: {field}"

        # 验证字段值正确性
        assert trader_fitness["fitness"] == 0.85
        assert trader_fitness["total_return"] == 0.15
        assert trader_fitness["sharpe_ratio"] == 1.25
        assert trader_fitness["max_drawdown"] == -0.08
        assert trader_fitness["win_rate"] == 0.65
        assert trader_fitness["calmar_ratio"] == 1.5
        assert trader_fitness["profit_factor"] == 1.8
        assert trader_fitness["total_trades"] == 100

    def test_general_performance_compatibility(self):
        """测试general_performance字段兼容性"""
        result = self.evaluation_result
        general_perf = result.general_performance

        # 验证字段存在性和类型
        assert isinstance(general_perf, dict)

        # 验证必需字段
        expected_fields = [
            "total_return",
            "annual_return",
            "max_drawdown",
            "volatility",
            "sharpe_ratio",
            "calmar_ratio",
            "win_rate",
            "profit_factor",
            "total_trades",
            "winning_trades",
            "losing_trades",
        ]
        for field in expected_fields:
            assert field in general_perf, f"Missing field: {field}"

        # 验证字段值正确性
        assert general_perf["total_return"] == 0.15
        assert general_perf["annual_return"] == 0.12
        assert general_perf["max_drawdown"] == -0.08
        assert general_perf["volatility"] == 0.18
        assert general_perf["sharpe_ratio"] == 1.25
        assert general_perf["calmar_ratio"] == 1.5
        assert general_perf["win_rate"] == 0.65
        assert general_perf["profit_factor"] == 1.8
        assert general_perf["total_trades"] == 100
        assert general_perf["winning_trades"] == 65
        assert general_perf["losing_trades"] == 35

    def test_contextual_performance_compatibility(self):
        """测试contextual_performance字段兼容性"""
        result = self.evaluation_result
        contextual_perf = result.contextual_performance

        # 验证字段存在性和类型
        assert isinstance(contextual_perf, dict)

        # 验证必需字段
        expected_fields = [
            "alpha",
            "beta",
            "volatility_adaptation",
            "trend_adaptation",
            "trade_efficiency",
            "position_efficiency",
            "consistency_score",
            "stability_score",
        ]
        for field in expected_fields:
            assert field in contextual_perf, f"Missing field: {field}"

        # 验证字段值正确性
        assert contextual_perf["alpha"] == 0.03
        assert contextual_perf["beta"] == 0.95
        assert contextual_perf["volatility_adaptation"] == 0.75
        assert contextual_perf["trend_adaptation"] == 0.82
        assert contextual_perf["trade_efficiency"] == 0.68
        assert contextual_perf["position_efficiency"] == 0.71
        assert contextual_perf["consistency_score"] == 0.78
        assert contextual_perf["stability_score"] == 0.85

    def test_evolution_monitor_data_access_pattern(self):
        """测试EvolutionMonitor的数据访问模式兼容性"""
        result = self.evaluation_result

        # 模拟EvolutionMonitor.record_generation_results的数据访问
        generation_data = {
            "fitness": result.fitness,
            "general_performance": result.general_performance,
            "contextual_performance": result.contextual_performance,
            "novelty_score": result.novelty_score,
        }

        # 验证数据结构完整性
        assert "fitness" in generation_data
        assert "general_performance" in generation_data
        assert "contextual_performance" in generation_data
        assert "novelty_score" in generation_data

        # 验证数据类型
        assert isinstance(generation_data["fitness"], float)
        assert isinstance(generation_data["general_performance"], dict)
        assert isinstance(generation_data["contextual_performance"], dict)
        assert isinstance(generation_data["novelty_score"], float)

        # 验证关键指标可访问
        assert generation_data["general_performance"]["sharpe_ratio"] == 1.25
        assert generation_data["contextual_performance"]["alpha"] == 0.03

    def test_strategy_selector_data_access_pattern(self):
        """测试StrategySelector的数据访问模式兼容性"""
        result = self.evaluation_result

        # 模拟StrategySelector的数据访问
        selection_criteria = {
            "fitness": result.fitness,
            "sharpe_ratio": result.sharpe_ratio,
            "total_return": result.total_return,
            "max_drawdown": result.max_drawdown,
            "trader_fitness": result.trader_fitness,
        }

        # 验证选择标准数据完整性
        assert selection_criteria["fitness"] == 0.85
        assert selection_criteria["sharpe_ratio"] == 1.25
        assert selection_criteria["total_return"] == 0.15
        assert selection_criteria["max_drawdown"] == -0.08
        assert isinstance(selection_criteria["trader_fitness"], dict)

        # 验证trader_fitness内部字段可访问
        trader_fitness = selection_criteria["trader_fitness"]
        assert trader_fitness["fitness"] == 0.85
        assert trader_fitness["sharpe_ratio"] == 1.25

    def test_backward_compatibility_with_original_structure(self):
        """测试与原有结构的向后兼容性"""
        result = self.evaluation_result

        # 原有嵌套结构仍然可访问
        assert result.base_metrics.sharpe_ratio == 1.25
        assert result.contextual_metrics.alpha == 0.03
        assert result.novelty_metrics.novelty_score == 0.72
        assert result.overall_fitness == 0.85

        # 新增扁平化字段与原有字段值一致
        assert result.sharpe_ratio == result.base_metrics.sharpe_ratio
        assert result.novelty_score == result.novelty_metrics.novelty_score
        assert result.fitness == result.overall_fitness

    def test_data_consistency_across_access_patterns(self):
        """测试不同访问模式下的数据一致性"""
        result = self.evaluation_result

        # 扁平化访问 vs 嵌套访问
        assert result.sharpe_ratio == result.base_metrics.sharpe_ratio
        assert result.total_return == result.base_metrics.total_return
        assert result.max_drawdown == result.base_metrics.max_drawdown
        assert result.win_rate == result.base_metrics.win_rate

        # 复合字段 vs 原始字段
        general_perf = result.general_performance
        assert general_perf["sharpe_ratio"] == result.base_metrics.sharpe_ratio
        assert general_perf["total_return"] == result.base_metrics.total_return

        contextual_perf = result.contextual_performance
        assert contextual_perf["alpha"] == result.contextual_metrics.alpha
        assert contextual_perf["beta"] == result.contextual_metrics.beta

    def test_edge_cases_and_default_values(self):
        """测试边界情况和默认值处理"""
        # 创建最小化的EvaluationResult
        minimal_result = EvaluationResult(
            evaluator_type=EvaluatorType.SSOT, evaluation_mode=EvaluationMode.TESTING
        )

        # 验证默认值访问不会出错
        assert minimal_result.fitness == 0.0  # overall_fitness默认值
        assert minimal_result.sharpe_ratio == 0.0  # base_metrics.sharpe_ratio默认值
        assert minimal_result.novelty_score == 0.5  # novelty_metrics.novelty_score默认值

        # 验证复合字段返回有效字典
        assert isinstance(minimal_result.trader_fitness, dict)
        assert isinstance(minimal_result.general_performance, dict)
        assert isinstance(minimal_result.contextual_performance, dict)

        # 验证字典包含预期字段
        assert "fitness" in minimal_result.trader_fitness
        assert "sharpe_ratio" in minimal_result.general_performance
        assert "alpha" in minimal_result.contextual_performance


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
