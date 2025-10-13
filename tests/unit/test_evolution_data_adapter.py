#!/usr/bin/env python3
"""
进化数据适配器单元测�?

测试进化数据适配器的数据获取、处理和缓存功能
"""

from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import pandas as pd
import pytest

from contracts.evolution_monitoring_contracts import (
    EvolutionGenerationRecord,
    EvolutionSummaryStats,
    EvolutionTimeRange,
    EvolutionTribeKPI,
)
from zcore.enums import TraderType
from zservices.adapters.evolution_data_adapter import EvolutionDataAdapter


class TestEvolutionDataAdapter:
    """进化数据适配器测�?""

    @pytest.fixture
    def mock_evolution_monitor(self):
        """模拟进化监控�?""
        monitor = Mock()
        
        # 设置当前代数
        monitor.current_generation = 10
        
        # 模拟性能档案数据 - 按代数分�?
        monitor.performance_archive = {
            1: {
                "trader_1": {
                    "generation": 1,
                    "strategy_name": "test_strategy_1",
                    "trader_type": TraderType.STABLE,
                    "fitness": 0.85,
                    "total_return": 0.12,
                    "sharpe_ratio": 1.5,
                    "win_rate": 0.65,
                    "max_drawdown": 0.08,
                    "profit_factor": 1.8,
                    "alpha": 0.05,
                    "beta": 0.9,
                    "volatility": 0.15,
                    "novelty_score": 0.7
                },
                "trader_2": {
                    "generation": 1,
                    "strategy_name": "test_strategy_3",
                    "trader_type": TraderType.TREND,
                    "fitness": 0.78,
                    "total_return": 0.10,
                    "sharpe_ratio": 1.3,
                    "win_rate": 0.62,
                    "max_drawdown": 0.10,
                    "profit_factor": 1.6,
                    "alpha": 0.03,
                    "beta": 1.1,
                    "volatility": 0.18,
                    "novelty_score": 0.6
                }
            },
            2: {
                "trader_1": {
                    "generation": 2,
                    "strategy_name": "test_strategy_2",
                    "trader_type": TraderType.STABLE,
                    "fitness": 0.88,
                    "total_return": 0.14,
                    "sharpe_ratio": 1.6,
                    "win_rate": 0.67,
                    "max_drawdown": 0.07,
                    "profit_factor": 1.9,
                    "alpha": 0.06,
                    "beta": 0.85,
                    "volatility": 0.14,
                    "novelty_score": 0.75
                }
            }
        }
        
        # 设置当前代数
        monitor.current_generation = 10
        
        # 模拟KPI数据
        kpi_data = pd.DataFrame([
            {
                "trader_type": "stable",  # 修改字段名以匹配 EvolutionTribeKPI
                "avg_fitness": 0.82,
                "best_fitness": 0.90,
                "worst_fitness": 0.70,
                "fitness_std": 0.05,
                "generations_tracked": 10,
                "improvement_rate": 0.15,
                "stability_score": 0.85
            },
            {
                "trader_type": "trend",  # 修改字段名以匹配 EvolutionTribeKPI
                "avg_fitness": 0.75,
                "best_fitness": 0.85,
                "worst_fitness": 0.65,
                "fitness_std": 0.08,
                "generations_tracked": 8,
                "improvement_rate": 0.12,
                "stability_score": 0.78
            }
        ])
        monitor.get_kpi_report.return_value = kpi_data
        
        # 模拟进化摘要数据
        def mock_get_evolution_summary(time_range):
            return {
                "total_generations": 100,
                "active_tribes": ["stable", "trend"],
                "best_overall_fitness": 0.95,
                "best_tribe": "stable",
                "convergence_status": "converging",
                "diversity_index": 0.75,
                "last_update": datetime.now()
            }
        monitor.get_evolution_summary.side_effect = mock_get_evolution_summary
        
        # 模拟适应度趋势数�?
        trend_data = pd.DataFrame({
            "generation": [1, 2],
            "trader_type": ["stable", "trend"],
            "fitness": [0.815, 0.88],
            "total_return": [0.12, 0.15],
            "sharpe_ratio": [1.2, 1.5],
            "novelty_score": [0.6, 0.7]
        })
        monitor.get_fitness_trend.return_value = trend_data
        
        return monitor

    @pytest.fixture
    def mock_refresh_manager(self):
        """模拟刷新管理�?""
        manager = Mock()
        manager.request_refresh.return_value = True
        manager.trigger_refresh.return_value = True  # 添加 trigger_refresh 方法的模�?
        return manager

    @pytest.fixture
    def adapter(self, mock_evolution_monitor, mock_refresh_manager):
        """创建测试用的数据适配�?""
        with patch(
            'zservices.adapters.evolution_data_adapter.get_unified_refresh_manager',
            return_value=mock_refresh_manager
        ):
            return EvolutionDataAdapter(evolution_monitor=mock_evolution_monitor)

    def test_adapter_initialization(self, adapter):
        """测试适配器初始化"""
        assert adapter is not None
        assert hasattr(adapter, 'evolution_monitor')
        assert hasattr(adapter, 'refresh_manager')
        assert hasattr(adapter, '_cache')
        assert hasattr(adapter, '_cache_ttl')

    def test_get_generation_records_success(self, adapter, mock_evolution_monitor):
        """测试成功获取代际记录"""
        records = adapter.get_generation_records(
            time_range=EvolutionTimeRange.LAST_10_GENERATIONS,
            trader_types=[TraderType.STABLE, TraderType.TREND]
        )
        
        assert isinstance(records, list)
        # 修改断言：由于测试数据只�?代，期望至少�?条记�?
        assert len(records) >= 2  # 至少�?代记�?
        assert all(isinstance(record, EvolutionGenerationRecord) for record in records)
        
        # 验证记录内容
        if records:
            first_record = records[0]
            assert first_record.generation >= 1
            assert first_record.fitness >= 0.0  # 验证适应度�?

    def test_get_generation_records_with_defaults(self, adapter, mock_evolution_monitor):
        """测试使用默认参数获取代数记录"""
        records = adapter.get_generation_records(
            time_range=EvolutionTimeRange.ALL_GENERATIONS
        )
        
        assert isinstance(records, list)

    def test_get_generation_records_empty_result(self, adapter, mock_evolution_monitor):
        """测试获取空的代数记录"""
        # 清空性能档案
        mock_evolution_monitor.performance_archive = {}
        
        records = adapter.get_generation_records(
            time_range=EvolutionTimeRange.LAST_10_GENERATIONS
        )
        
        assert isinstance(records, list)
        assert len(records) == 0

    def test_get_generation_records_exception_handling(self, adapter, mock_evolution_monitor):
        """测试获取代数记录时的异常处理"""
        # 模拟异常
        mock_evolution_monitor.performance_archive = None
        
        records = adapter.get_generation_records(
            time_range=EvolutionTimeRange.LAST_10_GENERATIONS
        )
        
        # 应该返回空列表而不是抛出异�?
        assert isinstance(records, list)
        assert len(records) == 0

    def test_get_tribe_kpis_success(self, adapter, mock_evolution_monitor):
        """测试成功获取部落KPI"""
        kpis = adapter.get_tribe_kpis()
        
        assert isinstance(kpis, list)
        assert len(kpis) == 2  # stable和trend
        assert all(isinstance(kpi, EvolutionTribeKPI) for kpi in kpis)
        
        # 验证KPI内容
        stable_kpi = next((k for k in kpis if k.trader_type == "stable"), None)
        assert stable_kpi is not None
        assert stable_kpi.avg_fitness == 0.82

    def test_get_tribe_kpis_empty_result(self, adapter, mock_evolution_monitor):
        """测试获取空的部落KPI"""
        # 模拟空的KPI报告
        mock_evolution_monitor.get_kpi_report.return_value = pd.DataFrame()
        
        kpis = adapter.get_tribe_kpis()
        
        assert isinstance(kpis, list)
        assert len(kpis) == 0

    def test_get_summary_stats_success(self, adapter, mock_evolution_monitor):
        """测试成功获取汇总统�?""
        stats = adapter.get_summary_stats(EvolutionTimeRange.LAST_10_GENERATIONS)
        
        assert isinstance(stats, EvolutionSummaryStats)
        assert stats.total_generations >= 0
        assert isinstance(stats.active_tribes, list)
        assert stats.best_overall_fitness >= 0
        assert isinstance(stats.convergence_status, str)

    def test_get_summary_stats_exception_handling(self, adapter, mock_evolution_monitor):
        """测试获取汇总统计时的异常处�?""
        # 模拟异常 - �?get_evolution_summary 抛出异常
        mock_evolution_monitor.get_evolution_summary.side_effect = Exception("模拟异常")
        
        stats = adapter.get_summary_stats(EvolutionTimeRange.LAST_10_GENERATIONS)
        
        # 应该返回默认统计而不是抛出异�?
        assert isinstance(stats, EvolutionSummaryStats)
        assert stats.total_generations == 0

    def test_get_fitness_trend_data_success(self, adapter, mock_evolution_monitor):
        """测试成功获取适应度趋势数�?""
        df = adapter.get_fitness_trend_data(
            trader_types=[TraderType.STABLE],
            generations=5
        )
        
        assert isinstance(df, pd.DataFrame)
        assert not df.empty

    def test_refresh_data_success(self, adapter, mock_refresh_manager):
        """测试成功刷新数据"""
        from zinfra.web_performance.contracts.i_refresh_manager import RefreshTrigger
        result = adapter.trigger_refresh(RefreshTrigger.USER_ACTION)
        
        assert result is True
        mock_refresh_manager.trigger_refresh.assert_called_once_with(RefreshTrigger.USER_ACTION)

    def test_cache_functionality(self, adapter, mock_evolution_monitor):
        """测试缓存功能"""
        # 第一次调�?
        records1 = adapter.get_generation_records(
            time_range=EvolutionTimeRange.LAST_10_GENERATIONS
        )
        
        # 第二次调用（应该使用缓存�?
        records2 = adapter.get_generation_records(
            time_range=EvolutionTimeRange.LAST_10_GENERATIONS
        )
        
        # 验证结果一�?
        assert len(records1) == len(records2)

    def test_cache_expiration(self, adapter, mock_evolution_monitor):
        """测试缓存过期"""
        # 设置短的缓存TTL用于测试
        adapter._cache_ttl = timedelta(seconds=0.1)
        
        # 第一次调�?
        records1 = adapter.get_generation_records(
            time_range=EvolutionTimeRange.LAST_10_GENERATIONS
        )
        
        # 等待缓存过期
        import time
        time.sleep(0.2)
        
        # 第二次调用（缓存已过期，应该重新获取�?
        records2 = adapter.get_generation_records(
            time_range=EvolutionTimeRange.LAST_10_GENERATIONS
        )
        
        # 验证都能正常获取数据
        assert isinstance(records1, list)
        assert isinstance(records2, list)

    def test_clear_cache(self, adapter, mock_evolution_monitor):
        """测试清除缓存"""
        # 第一次调用建立缓�?
        adapter.get_generation_records(
            time_range=EvolutionTimeRange.LAST_10_GENERATIONS
        )
        
        # 清除缓存
        result = adapter._clear_cache()
        
        # 验证缓存已清�?
        assert result is None  # clear方法通常不返回�?
        assert len(adapter._cache) == 0
        assert len(adapter._cache_timestamps) == 0

    def test_data_transformation_fitness_trend(self, adapter, mock_evolution_monitor):
        """测试适应度趋势数据转�?""
        df = adapter.get_fitness_trend_data(
            trader_types=[TraderType.STABLE],
            generations=5
        )
        
        assert isinstance(df, pd.DataFrame)
        # 验证DataFrame结构（如果有数据的话�?
        if not df.empty:
            expected_columns = [
                'generation', 'trader_type', 'fitness', 'total_return',
                'sharpe_ratio', 'novelty_score'
            ]
            assert all(col in df.columns for col in expected_columns)

    def test_data_transformation_tribe_performance(self, adapter):
        """测试部落性能数据转换"""
        kpis = adapter.get_tribe_kpis()
        
        assert isinstance(kpis, list)
        # 验证KPI数据结构（如果有数据的话�?
        if kpis:
            kpi = kpis[0]
            # EvolutionTribeKPI是dataclass，检查其属�?
            assert hasattr(kpi, 'trader_type')
            assert hasattr(kpi, 'avg_fitness')
            assert hasattr(kpi, 'best_fitness')
            assert hasattr(kpi, 'worst_fitness')
            assert hasattr(kpi, 'fitness_std')
            assert hasattr(kpi, 'generations_tracked')
            assert hasattr(kpi, 'improvement_rate')
            assert hasattr(kpi, 'stability_score')

    def test_data_quality_assessment_normal(self, adapter):
        """测试正常数据的质量评�?""
        records = adapter.get_generation_records(
            time_range=EvolutionTimeRange.LAST_10_GENERATIONS
        )
        
        # 数据质量评估应该在内部进�?
        assert isinstance(records, list)

    def test_data_quality_assessment_empty(self, adapter, mock_evolution_monitor):
        """测试空数据的质量评估"""
        # 清空性能档案
        mock_evolution_monitor.performance_archive = {}
        
        records = adapter.get_generation_records(
            time_range=EvolutionTimeRange.LAST_10_GENERATIONS
        )
        
        assert isinstance(records, list)
        assert len(records) == 0

    def test_concurrent_access(self, adapter):
        """测试并发访问"""
        import threading
        
        results = []
        
        def fetch_data():
            try:
                records = adapter.get_generation_records(
                    time_range=EvolutionTimeRange.LAST_10_GENERATIONS
                )
                results.append(len(records))
            except Exception as e:
                results.append(f"Error: {e}")
        
        # 创建多个线程同时访问
        threads = []
        for _ in range(3):
            thread = threading.Thread(target=fetch_data)
            threads.append(thread)
            thread.start()
        
        # 等待所有线程完�?
        for thread in threads:
            thread.join()
        
        # 验证所有线程都成功获取了数�?
        assert len(results) == 3
        assert all(isinstance(result, int) for result in results)

    def test_memory_usage_large_dataset(self, adapter, mock_evolution_monitor):
        """测试大数据集的内存使�?""
        # 模拟大量数据
        large_archive = {}
        for gen in range(100):
            large_archive[gen] = {
                'stable': {
                    'strategies': [f'strategy_{i}' for i in range(50)],
                    'fitness_scores': [0.5 + i * 0.01 for i in range(50)],
                    'timestamps': [f'2024-01-{gen+1:02d}T10:00:00Z'] * 50
                }
            }
        
        mock_evolution_monitor.performance_archive = large_archive
        
        # 获取数据应该能正常处�?
        records = adapter.get_generation_records(
            time_range=EvolutionTimeRange.ALL_GENERATIONS
        )
        
        assert isinstance(records, list)
        # 验证能处理大量数据而不出现内存问题
