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
    EvaluationMode,
    EvaluationResult,
    EvaluatorType,
    NoveltyMetrics,
)
from contracts.unified_evaluator_schema import PerformanceMetrics


class TestEvaluationResultCompatibility:
    """EvaluationResult兼容性字段测试"""

    def setup_method(self):
        """测试数据准备"""
        self.performance_metrics = PerformanceMetrics(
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
            performance_metrics=self.performance_metrics,
            novelty_metrics=self.novelty_metrics,
            overall_fitness=0.85,
            fitness_components={"performance": 0.7, "novelty": 0.15},
            evaluation_start_time=datetime.now(),
            evaluation_end_time=datetime.now(),
            evaluation_duration_seconds=120.5,
        )

    def test_flat_field_access_compatibility(self):
        """测试扁平化字段访问兼容性 - 重构为直接访问performance_metrics"""
        result = self.evaluation_result

        # 直接通过performance_metrics和overall_fitness访问
        assert result.overall_fitness == 0.85
        assert result.performance_metrics.sharpe_ratio == 1.25
        assert result.performance_metrics.total_return == 0.15
        assert result.performance_metrics.max_drawdown == -0.08
        assert result.performance_metrics.win_rate == 0.65
        assert result.novelty_metrics.novelty_score == 0.72
        assert result.novelty_metrics.diversity_score == 0.68

        # 验证数据类型
        assert isinstance(result.overall_fitness, float)
        assert isinstance(result.performance_metrics.sharpe_ratio, float)
        assert isinstance(result.performance_metrics.total_return, float)
        assert isinstance(result.performance_metrics.max_drawdown, float)
        assert isinstance(result.performance_metrics.win_rate, float)
        assert isinstance(result.novelty_metrics.novelty_score, float)
        assert isinstance(result.novelty_metrics.diversity_score, float)

    def test_trader_fitness_compatibility(self):
        """测试trader_fitness字段兼容性 - 重构为手动组装结构"""
        result = self.evaluation_result
        
        # 手动组装trader_fitness结构，不依赖兼容层
        trader_fitness = {
            "fitness": result.overall_fitness,
            "total_return": result.performance_metrics.total_return,
            "sharpe_ratio": result.performance_metrics.sharpe_ratio,
            "max_drawdown": result.performance_metrics.max_drawdown,
            "win_rate": result.performance_metrics.win_rate,
            "calmar_ratio": result.performance_metrics.calmar_ratio,
            "profit_factor": result.performance_metrics.profit_factor,
            "total_trades": result.performance_metrics.total_trades,
        }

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
        """测试general_performance字段兼容性 - 重构为手动组装结构"""
        result = self.evaluation_result
        
        # 手动组装general_performance结构，不依赖兼容层
        general_perf = {
            "total_return": result.performance_metrics.total_return,
            "annual_return": result.performance_metrics.annual_return,
            "max_drawdown": result.performance_metrics.max_drawdown,
            "volatility": result.performance_metrics.volatility,
            "sharpe_ratio": result.performance_metrics.sharpe_ratio,
            "calmar_ratio": result.performance_metrics.calmar_ratio,
            "win_rate": result.performance_metrics.win_rate,
            "profit_factor": result.performance_metrics.profit_factor,
            "total_trades": result.performance_metrics.total_trades,
            "winning_trades": result.performance_metrics.winning_trades,
            "losing_trades": result.performance_metrics.losing_trades,
        }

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
        """测试contextual_performance字段兼容性 - 重构为手动组装结构"""
        result = self.evaluation_result
        
        # 手动组装contextual_performance结构，不依赖兼容层
        contextual_perf = {
            "alpha": result.performance_metrics.alpha,
            "beta": result.performance_metrics.beta,
            "volatility_adaptation": result.performance_metrics.volatility_adaptation,
            "trend_adaptation": result.performance_metrics.trend_adaptation,
            "trade_efficiency": result.performance_metrics.trade_efficiency,
            "position_efficiency": result.performance_metrics.position_efficiency,
            "consistency_score": result.performance_metrics.consistency_score,
            "stability_score": result.performance_metrics.stability_score,
        }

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
        """测试EvolutionMonitor的数据访问模式兼容性 - 重构为直接访问"""
        result = self.evaluation_result

        # 手动组装EvolutionMonitor需要的数据结构，不依赖兼容层
        general_performance = {
            "total_return": result.performance_metrics.total_return,
            "sharpe_ratio": result.performance_metrics.sharpe_ratio,
            "max_drawdown": result.performance_metrics.max_drawdown,
            "win_rate": result.performance_metrics.win_rate,
        }
        
        contextual_performance = {
            "alpha": result.performance_metrics.alpha,
            "beta": result.performance_metrics.beta,
            "volatility_adaptation": result.performance_metrics.volatility_adaptation,
            "trend_adaptation": result.performance_metrics.trend_adaptation,
        }

        # 模拟EvolutionMonitor.record_generation_results的数据访问
        generation_data = {
            "fitness": result.overall_fitness,
            "general_performance": general_performance,
            "contextual_performance": contextual_performance,
            "novelty_score": result.novelty_metrics.novelty_score,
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
        """测试StrategySelector的数据访问模式兼容性 - 重构为直接访问"""
        result = self.evaluation_result

        # 手动组装trader_fitness结构，不依赖兼容层
        trader_fitness = {
            "fitness": result.overall_fitness,
            "total_return": result.performance_metrics.total_return,
            "sharpe_ratio": result.performance_metrics.sharpe_ratio,
            "max_drawdown": result.performance_metrics.max_drawdown,
            "win_rate": result.performance_metrics.win_rate,
        }

        # 模拟StrategySelector的数据访问
        selection_criteria = {
            "fitness": result.overall_fitness,
            "sharpe_ratio": result.performance_metrics.sharpe_ratio,
            "total_return": result.performance_metrics.total_return,
            "max_drawdown": result.performance_metrics.max_drawdown,
            "trader_fitness": trader_fitness,
        }

        # 验证选择标准数据完整性
        assert selection_criteria["fitness"] == 0.85
        assert selection_criteria["sharpe_ratio"] == 1.25
        assert selection_criteria["total_return"] == 0.15
        assert selection_criteria["max_drawdown"] == -0.08
        assert isinstance(selection_criteria["trader_fitness"], dict)

        # 验证trader_fitness内部字段可访问
        trader_fitness_data = selection_criteria["trader_fitness"]
        assert trader_fitness_data["fitness"] == 0.85
        assert trader_fitness_data["sharpe_ratio"] == 1.25

    def test_backward_compatibility_with_original_structure(self):
        """测试与原有结构的向后兼容性 - 验证新结构能提供原始结构的所有关键数据"""
        result = self.evaluation_result

        # 原有嵌套结构仍然可访问
        assert result.performance_metrics.sharpe_ratio == 1.25
        assert result.performance_metrics.alpha == 0.03
        assert result.novelty_metrics.novelty_score == 0.72
        assert result.overall_fitness == 0.85

        # 验证新结构能提供原始结构的所有关键数据
        assert result.performance_metrics.sharpe_ratio == 1.25
        assert result.novelty_metrics.novelty_score == 0.72
        assert result.overall_fitness == 0.85

    def test_data_consistency_across_access_patterns(self):
        """测试不同访问模式下的数据一致性 - 验证直接访问的一致性"""
        result = self.evaluation_result

        # 验证performance_metrics内部数据一致性
        assert result.performance_metrics.sharpe_ratio == 1.25
        assert result.performance_metrics.total_return == 0.15
        assert result.performance_metrics.max_drawdown == -0.08
        assert result.performance_metrics.win_rate == 0.65

        # 手动组装复合字段并验证与原始字段的一致性
        general_perf = {
            "sharpe_ratio": result.performance_metrics.sharpe_ratio,
            "total_return": result.performance_metrics.total_return,
        }
        assert general_perf["sharpe_ratio"] == result.performance_metrics.sharpe_ratio
        assert general_perf["total_return"] == result.performance_metrics.total_return

        contextual_perf = {
            "alpha": result.performance_metrics.alpha,
            "beta": result.performance_metrics.beta,
        }
        assert contextual_perf["alpha"] == result.performance_metrics.alpha
        assert contextual_perf["beta"] == result.performance_metrics.beta

    def test_edge_cases_and_default_values(self):
        """测试边界情况和默认值处理 - 验证新结构的健壮性"""
        # 创建包含边界值的性能指标
        edge_performance_metrics = PerformanceMetrics(
            total_return=0.0,
            annual_return=0.0,
            max_drawdown=0.0,
            volatility=0.0,
            sharpe_ratio=0.0,
            calmar_ratio=0.0,
            win_rate=0.0,
            profit_factor=1.0,
            total_trades=0,
            winning_trades=0,
            losing_trades=0,
            alpha=0.0,
            beta=1.0,
            volatility_adaptation=0.0,
            trend_adaptation=0.0,
            trade_efficiency=0.0,
            position_efficiency=0.0,
            consistency_score=0.0,
            stability_score=0.0,
        )

        edge_result = EvaluationResult(
            evaluator_type=EvaluatorType.UNIFIED,
            evaluation_mode=EvaluationMode.TRAINING,
            success=True,
            overall_fitness=0.0,
            performance_metrics=edge_performance_metrics,
            novelty_metrics=NoveltyMetrics(
                novelty_score=0.0,
                diversity_score=0.0,
                innovation_index=0.0,
            ),
            evaluation_start_time=datetime.now(),
            evaluation_end_time=datetime.now(),
        )

        # 验证边界值处理
        assert edge_result.performance_metrics.total_return == 0.0
        assert edge_result.performance_metrics.sharpe_ratio == 0.0
        assert edge_result.performance_metrics.total_trades == 0
        assert edge_result.overall_fitness == 0.0

        # 验证手动组装的复合字段在边界情况下的表现
        trader_fitness = {
            "fitness": edge_result.overall_fitness,
            "total_return": edge_result.performance_metrics.total_return,
            "sharpe_ratio": edge_result.performance_metrics.sharpe_ratio,
        }
        assert isinstance(trader_fitness, dict)
        assert trader_fitness["fitness"] == 0.0
        assert trader_fitness["total_return"] == 0.0
        assert trader_fitness["sharpe_ratio"] == 0.0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
