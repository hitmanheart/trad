#!/usr/bin/env python3
"""
进化监控模块契约测试

测试进化监控相关的数据契约、接口签名和字段完整性
"""

from datetime import datetime

from share.contracts.evolution_monitoring_contracts import (
    EvolutionGenerationRecord,
    EvolutionSummaryStats,
    EvolutionTimeRange,
    EvolutionTribeKPI,
    EvolutionVisualizationRequest,
    EvolutionVisualizationResponse,
    EvolutionVisualizationType,
)
from share.types.business_types import TraderType


class TestEvolutionMonitoringContracts:
    """进化监控契约测试"""

    def test_contract_matrix_prefers_evolution_monitor_service_keys(self) -> None:
        from share.contracts.evolution_monitoring_contracts import (
            EVOLUTION_DATA_MAPPING,
            EVOLUTION_MONITOR_IO_MATRIX,
        )

        assert "EvolutionMonitorService.performance_archive" in EVOLUTION_MONITOR_IO_MATRIX
        assert "EvolutionMonitorService.tribe_kpis" in EVOLUTION_MONITOR_IO_MATRIX
        assert "EvolutionMonitorService_to_WebDisplay" in EVOLUTION_DATA_MAPPING
        assert (
            EVOLUTION_MONITOR_IO_MATRIX["EvolutionMonitor.performance_archive"]
            is EVOLUTION_MONITOR_IO_MATRIX["EvolutionMonitorService.performance_archive"]
        )
        assert (
            EVOLUTION_DATA_MAPPING["EvolutionMonitor_to_WebDisplay"]
            is EVOLUTION_DATA_MAPPING["EvolutionMonitorService_to_WebDisplay"]
        )

    def test_evolution_visualization_type_enum(self) -> None:
        """测试进化可视化类型枚举"""
        # 验证枚举值存在        assert hasattr(EvolutionVisualizationType, 'FITNESS_TREND')
        assert hasattr(EvolutionVisualizationType, "GENERATION_COMPARISON")
        assert hasattr(EvolutionVisualizationType, "TRIBE_PERFORMANCE")
        assert hasattr(EvolutionVisualizationType, "CONVERGENCE_ANALYSIS")

        # 验证枚举值类型        assert isinstance(EvolutionVisualizationType.FITNESS_TREND, EvolutionVisualizationType)
        assert isinstance(
            EvolutionVisualizationType.GENERATION_COMPARISON, EvolutionVisualizationType
        )
        assert isinstance(EvolutionVisualizationType.TRIBE_PERFORMANCE, EvolutionVisualizationType)
        assert isinstance(
            EvolutionVisualizationType.CONVERGENCE_ANALYSIS, EvolutionVisualizationType
        )

    def test_evolution_time_range_enum(self) -> None:
        """测试进化时间范围枚举"""
        # 验证枚举值存在        assert hasattr(EvolutionTimeRange, 'LAST_10_GENERATIONS')
        assert hasattr(EvolutionTimeRange, "LAST_50_GENERATIONS")
        assert hasattr(EvolutionTimeRange, "LAST_100_GENERATIONS")
        assert hasattr(EvolutionTimeRange, "ALL_GENERATIONS")
        assert hasattr(EvolutionTimeRange, "CUSTOM_RANGE")

        # 验证枚举值类型        assert isinstance(EvolutionTimeRange.LAST_10_GENERATIONS, EvolutionTimeRange)
        assert isinstance(EvolutionTimeRange.LAST_50_GENERATIONS, EvolutionTimeRange)
        assert isinstance(EvolutionTimeRange.LAST_100_GENERATIONS, EvolutionTimeRange)
        assert isinstance(EvolutionTimeRange.ALL_GENERATIONS, EvolutionTimeRange)
        assert isinstance(EvolutionTimeRange.CUSTOM_RANGE, EvolutionTimeRange)

    def test_evolution_generation_record_structure(self) -> None:
        """测试进化代数记录数据结构"""
        # 创建测试数据
        record = EvolutionGenerationRecord(
            generation=1,
            strategy_name="test_strategy",
            trader_type="momentum",
            fitness=0.85,
            total_return=0.12,
            sharpe_ratio=1.5,
            win_rate=0.65,
            max_drawdown=0.08,
            profit_factor=1.8,
            alpha=0.05,
            beta=0.9,
            volatility=0.15,
            novelty_score=0.7,
        )

        # 验证字段存在性和类型
        assert hasattr(record, "generation")
        assert hasattr(record, "strategy_name")
        assert hasattr(record, "trader_type")
        assert hasattr(record, "fitness")
        assert hasattr(record, "total_return")
        assert hasattr(record, "sharpe_ratio")
        assert hasattr(record, "win_rate")
        assert hasattr(record, "max_drawdown")
        assert hasattr(record, "profit_factor")
        assert hasattr(record, "alpha")
        assert hasattr(record, "beta")
        assert hasattr(record, "volatility")
        assert hasattr(record, "novelty_score")
        assert hasattr(record, "timestamp")

        # 验证字段类型
        assert isinstance(record.generation, int)
        assert isinstance(record.strategy_name, str)
        assert isinstance(record.trader_type, str)
        assert isinstance(record.fitness, float)
        assert isinstance(record.total_return, float)
        assert isinstance(record.sharpe_ratio, float)
        assert isinstance(record.win_rate, float)
        assert isinstance(record.max_drawdown, float)
        assert isinstance(record.profit_factor, float)
        assert isinstance(record.alpha, float)
        assert isinstance(record.beta, float)
        assert isinstance(record.volatility, float)
        assert isinstance(record.novelty_score, float)
        assert isinstance(record.timestamp, datetime)

    def test_evolution_tribe_kpi_structure(self) -> None:
        """测试进化 Trader KPI 数据结构"""
        # 创建测试数据
        kpi = EvolutionTribeKPI(
            trader_type="momentum",
            avg_fitness=0.78,
            best_fitness=0.92,
            worst_fitness=0.45,
            fitness_std=0.12,
            generations_tracked=50,
            improvement_rate=0.15,
            stability_score=0.85,
        )

        # 验证字段存在性和类型
        assert hasattr(kpi, "trader_type")
        assert hasattr(kpi, "avg_fitness")
        assert hasattr(kpi, "best_fitness")
        assert hasattr(kpi, "worst_fitness")
        assert hasattr(kpi, "fitness_std")
        assert hasattr(kpi, "generations_tracked")
        assert hasattr(kpi, "improvement_rate")
        assert hasattr(kpi, "stability_score")

        # 验证字段类型
        assert isinstance(kpi.trader_type, str)
        assert isinstance(kpi.avg_fitness, float)
        assert isinstance(kpi.best_fitness, float)
        assert isinstance(kpi.worst_fitness, float)
        assert isinstance(kpi.fitness_std, float)
        assert isinstance(kpi.generations_tracked, int)
        assert isinstance(kpi.improvement_rate, float)
        assert isinstance(kpi.stability_score, float)

    def test_evolution_summary_stats_structure(self) -> None:
        """测试进化汇总统计数据结构"""
        # 创建测试数据
        stats = EvolutionSummaryStats(
            total_generations=100,
            active_tribes=["momentum", "mean_reversion"],
            best_overall_fitness=0.95,
            best_tribe="momentum",
            convergence_status="converged",
            diversity_index=0.68,
            last_update=datetime.now(),
        )

        # 验证字段存在性和类型
        assert hasattr(stats, "total_generations")
        assert hasattr(stats, "active_tribes")
        assert hasattr(stats, "best_overall_fitness")
        assert hasattr(stats, "best_tribe")
        assert hasattr(stats, "convergence_status")
        assert hasattr(stats, "diversity_index")
        assert hasattr(stats, "last_update")

        # 验证字段类型
        assert isinstance(stats.total_generations, int)
        assert isinstance(stats.active_tribes, list)
        assert isinstance(stats.best_overall_fitness, float)
        assert isinstance(stats.best_tribe, str)
        assert isinstance(stats.convergence_status, str)
        assert isinstance(stats.diversity_index, float)
        assert isinstance(stats.last_update, datetime)

    def test_evolution_visualization_request_structure(self) -> None:
        """测试进化可视化请求数据结构"""
        # 创建测试数据
        request = EvolutionVisualizationRequest(
            visualization_type=EvolutionVisualizationType.FITNESS_TREND,
            time_range=EvolutionTimeRange.LAST_50_GENERATIONS,
            trader_types=[TraderType.STABLE, TraderType.TREND],
            start_generation=1,
            end_generation=100,
            metrics_filter=["fitness", "sharpe_ratio"],
            show_annotations=True,
            interactive=True,
        )

        # 验证字段存在性和类型
        assert hasattr(request, "visualization_type")
        assert hasattr(request, "time_range")
        assert hasattr(request, "trader_types")
        assert hasattr(request, "start_generation")
        assert hasattr(request, "end_generation")
        assert hasattr(request, "metrics_filter")
        assert hasattr(request, "show_annotations")
        assert hasattr(request, "interactive")

        # 验证字段类型
        assert isinstance(request.visualization_type, EvolutionVisualizationType)
        assert isinstance(request.time_range, EvolutionTimeRange)
        assert isinstance(request.trader_types, list)
        assert isinstance(request.start_generation, int)
        assert isinstance(request.end_generation, int)
        assert isinstance(request.metrics_filter, list)
        assert isinstance(request.show_annotations, bool)
        assert isinstance(request.interactive, bool)

        # 验证可选字段处理
        request_minimal = EvolutionVisualizationRequest(
            visualization_type=EvolutionVisualizationType.TRIBE_PERFORMANCE,
            time_range=EvolutionTimeRange.ALL_GENERATIONS,
        )
        assert request_minimal.trader_types is None
        assert request_minimal.start_generation is None
        assert request_minimal.end_generation is None
        assert request_minimal.metrics_filter is None

    def test_evolution_visualization_response_structure(self) -> None:
        """测试进化可视化响应数据结构"""
        # 创建测试数据
        summary_stats = EvolutionSummaryStats(
            total_generations=50,
            active_tribes=["momentum"],
            best_overall_fitness=0.9,
            best_tribe="momentum",
            convergence_status="converging",
            diversity_index=0.7,
            last_update=datetime.now(),
        )

        response = EvolutionVisualizationResponse(
            chart_data={"x": [1, 2, 3], "y": [0.5, 0.6, 0.7]},
            chart_config={"type": "line", "title": "Fitness Trend"},
            summary_stats=summary_stats,
            metadata={"data_source": "evolution_engine"},
            generation_count=50,
            data_quality_score=0.95,
        )

        # 验证字段存在性和类型
        assert hasattr(response, "chart_data")
        assert hasattr(response, "chart_config")
        assert hasattr(response, "summary_stats")
        assert hasattr(response, "metadata")
        assert hasattr(response, "generation_count")
        assert hasattr(response, "data_quality_score")

        # 验证字段类型
        assert isinstance(response.chart_data, dict)
        assert isinstance(response.chart_config, dict)
        assert isinstance(response.summary_stats, EvolutionSummaryStats)
        assert isinstance(response.metadata, dict)
        assert isinstance(response.generation_count, int)
        assert isinstance(response.data_quality_score, float)

    def test_contract_field_constraints(self) -> None:
        """测试契约字段约束"""
        # 测试正常创建
        record = EvolutionGenerationRecord(
            generation=1,
            strategy_name="test",
            trader_type="momentum",
            fitness=0.5,
            total_return=0.1,
            sharpe_ratio=1.0,
            win_rate=0.6,
            max_drawdown=0.05,
            profit_factor=1.5,
            alpha=0.02,
            beta=1.0,
            volatility=0.2,
            novelty_score=0.8,
        )
        assert record.generation == 1
        assert record.fitness == 0.5

    def test_contract_serialization_compatibility(self) -> None:
        """测试契约序列化兼容性"""
        # 创建完整的数据结构
        record = EvolutionGenerationRecord(
            generation=1,
            strategy_name="test",
            trader_type="momentum",
            fitness=0.85,
            total_return=0.12,
            sharpe_ratio=1.5,
            win_rate=0.65,
            max_drawdown=0.08,
            profit_factor=1.8,
            alpha=0.05,
            beta=0.9,
            volatility=0.15,
            novelty_score=0.7,
        )

        # 验证可以转换为字典（用于JSON序列化）
        if hasattr(record, "__dict__"):
            record_dict = record.__dict__
            assert isinstance(record_dict, dict)
            assert "generation" in record_dict
            assert "strategy_name" in record_dict
