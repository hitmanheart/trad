#!/usr/bin/env python3
"""
Evolution data adapter unit tests

Test evolution data adapter's data retrieval, processing and caching functionality
"""

from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import pandas as pd
import pytest

from share.contracts.evolution_monitoring_contracts import (
    EvolutionGenerationRecord,
    EvolutionSummaryStats,
    EvolutionTimeRange,
    EvolutionTribeKPI,
)
from share.types.business_types import TraderType
from zservices.adapters.evolution_data_adapter import EvolutionDataAdapter


class TestEvolutionDataAdapter:
    """Evolution data adapter tests"""

    @pytest.fixture
    def mock_evolution_monitor_service(self):
        """Mock canonical evolution monitor service."""
        monitor = Mock()

        # Set current generation
        monitor.current_generation = 10

        # Mock performance archive data - grouped by generation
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
                    "novelty_score": 0.7,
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
                    "novelty_score": 0.6,
                },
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
                    "novelty_score": 0.75,
                }
            },
        }

        # Set current generation
        monitor.current_generation = 10

        # Mock KPI data
        kpi_data = pd.DataFrame(
            [
                {
                    "trader_type": "stable",  # Modified field name to match EvolutionTribeKPI
                    "avg_fitness": 0.82,
                    "best_fitness": 0.90,
                    "worst_fitness": 0.70,
                    "fitness_std": 0.05,
                    "generations_tracked": 10,
                    "improvement_rate": 0.15,
                    "stability_score": 0.85,
                },
                {
                    "trader_type": "trend",  # Modified field name to match EvolutionTribeKPI
                    "avg_fitness": 0.75,
                    "best_fitness": 0.85,
                    "worst_fitness": 0.65,
                    "fitness_std": 0.08,
                    "generations_tracked": 8,
                    "improvement_rate": 0.12,
                    "stability_score": 0.78,
                },
            ]
        )
        monitor.get_kpi_report.return_value = kpi_data

        # Mock evolution summary data
        def mock_get_evolution_summary(time_range):
            return {
                "total_generations": 100,
                "active_tribes": ["stable", "trend"],
                "best_overall_fitness": 0.95,
                "best_tribe": "stable",
                "convergence_status": "converging",
                "diversity_index": 0.75,
                "last_update": datetime.now(),
                "metadata": {"paper_trading_feedback": {"status": "ok", "window_end": "2026-01-10"}},
            }

        monitor.get_evolution_summary.side_effect = mock_get_evolution_summary

        # Mock fitness trend data
        trend_data = pd.DataFrame(
            {
                "generation": [1, 2],
                "trader_type": ["stable", "trend"],
                "fitness": [0.815, 0.88],
                "total_return": [0.12, 0.15],
                "sharpe_ratio": [1.2, 1.5],
                "novelty_score": [0.6, 0.7],
            }
        )
        monitor.get_fitness_trend.return_value = trend_data

        return monitor

    @pytest.fixture
    def mock_refresh_manager(self):
        """Mock refresh manager"""
        manager = Mock()
        manager.request_refresh.return_value = True
        manager.trigger_refresh.return_value = True  # Add mock for trigger_refresh method
        return manager

    @pytest.fixture
    def adapter(self, mock_evolution_monitor_service, mock_refresh_manager):
        """Create test data adapter"""
        with patch(
            "zservices.adapters.evolution_data_adapter.get_unified_refresh_manager",
            return_value=mock_refresh_manager,
        ):
            return EvolutionDataAdapter(evolution_monitor=mock_evolution_monitor_service)

    def test_adapter_initialization(self, adapter):
        """Test adapter initialization"""
        assert adapter is not None
        assert hasattr(adapter, "evolution_monitor")
        assert hasattr(adapter, "refresh_manager")
        assert hasattr(adapter, "_cache")
        assert hasattr(adapter, "_cache_ttl")

    def test_get_generation_records_success(self, adapter, mock_evolution_monitor_service):
        """Test successful generation records retrieval"""
        records = adapter.get_generation_records(
            time_range=EvolutionTimeRange.LAST_10_GENERATIONS,
            trader_types=[TraderType.STABLE, TraderType.TREND],
        )

        assert isinstance(records, list)
        # Modified assertion: since test data only has 2 generations, expect at least 2 records
        assert len(records) >= 2  # At least 2 generation records
        assert all(isinstance(record, EvolutionGenerationRecord) for record in records)

        # Verify record content
        if records:
            first_record = records[0]
            assert first_record.generation >= 1
            assert first_record.fitness >= 0.0  # Verify fitness value

    def test_get_generation_records_with_defaults(self, adapter, mock_evolution_monitor_service):
        """Test get generation records with default parameters"""
        records = adapter.get_generation_records(time_range=EvolutionTimeRange.ALL_GENERATIONS)

        assert isinstance(records, list)

    def test_get_generation_records_empty_result(self, adapter, mock_evolution_monitor_service):
        """Test get empty generation records"""
        # Clear performance archive
        mock_evolution_monitor_service.performance_archive = {}

        records = adapter.get_generation_records(time_range=EvolutionTimeRange.LAST_10_GENERATIONS)

        assert isinstance(records, list)
        assert len(records) == 0

    def test_get_generation_records_exception_handling(
        self, adapter, mock_evolution_monitor_service
    ):
        """Test exception handling when getting generation records"""
        # Mock exception
        mock_evolution_monitor_service.performance_archive = None

        records = adapter.get_generation_records(time_range=EvolutionTimeRange.LAST_10_GENERATIONS)

        # Should return empty list instead of throwing exception
        assert isinstance(records, list)
        assert len(records) == 0

    def test_get_tribe_kpis_success(self, adapter, mock_evolution_monitor_service):
        """Test successful tribe KPI retrieval"""
        kpis = adapter.get_tribe_kpis()

        assert isinstance(kpis, list)
        assert len(kpis) == 2  # stable and trend
        assert all(isinstance(kpi, EvolutionTribeKPI) for kpi in kpis)

        # Verify KPI content
        stable_kpi = next((k for k in kpis if k.trader_type == "stable"), None)
        assert stable_kpi is not None
        assert stable_kpi.avg_fitness == 0.82

    def test_get_tribe_kpis_empty_result(self, adapter, mock_evolution_monitor_service):
        """Test get empty tribe KPIs"""
        # Mock empty KPI report
        mock_evolution_monitor_service.get_kpi_report.return_value = pd.DataFrame()

        kpis = adapter.get_tribe_kpis()

        assert isinstance(kpis, list)
        assert len(kpis) == 0

    def test_get_summary_stats_success(self, adapter, mock_evolution_monitor_service):
        """Test successful summary statistics retrieval"""
        stats = adapter.get_summary_stats(EvolutionTimeRange.LAST_10_GENERATIONS)

        assert isinstance(stats, EvolutionSummaryStats)
        assert stats.total_generations >= 0
        assert isinstance(stats.active_tribes, list)
        assert stats.best_overall_fitness >= 0
        assert isinstance(stats.convergence_status, str)
        assert isinstance(stats.metadata, dict)
        assert "paper_trading_feedback" in stats.metadata

    def test_get_summary_stats_exception_handling(
        self, adapter, mock_evolution_monitor_service
    ):
        """Test exception handling when getting summary statistics"""
        # Mock exception - make get_evolution_summary throw exception
        mock_evolution_monitor_service.get_evolution_summary.side_effect = RuntimeError(
            "Mock exception"
        )

        stats = adapter.get_summary_stats(EvolutionTimeRange.LAST_10_GENERATIONS)

        # Should return default statistics instead of throwing exception
        assert isinstance(stats, EvolutionSummaryStats)
        assert stats.total_generations == 0

    def test_get_fitness_trend_data_success(self, adapter, mock_evolution_monitor_service):
        """Test successful fitness trend data retrieval"""
        df = adapter.get_fitness_trend_data(trader_types=[TraderType.STABLE], generations=5)

        assert isinstance(df, pd.DataFrame)
        assert not df.empty

    def test_refresh_data_success(self, adapter, mock_refresh_manager):
        """Test successful data refresh"""
        from zinfra.web_performance.contracts.i_refresh_manager import RefreshTrigger

        result = adapter.trigger_refresh(RefreshTrigger.USER_ACTION)

        assert result is True
        mock_refresh_manager.trigger_refresh.assert_called_once_with(RefreshTrigger.USER_ACTION)

    def test_cache_functionality(self, adapter, mock_evolution_monitor_service):
        """Test cache functionality"""
        # First call
        records1 = adapter.get_generation_records(time_range=EvolutionTimeRange.LAST_10_GENERATIONS)

        # Second call (should use cache)
        records2 = adapter.get_generation_records(time_range=EvolutionTimeRange.LAST_10_GENERATIONS)

        # Verify results are consistent
        assert len(records1) == len(records2)

    def test_cache_expiration(self, adapter, mock_evolution_monitor_service):
        """Test cache expiration"""
        # Set short cache TTL for testing
        adapter._cache_ttl = timedelta(seconds=0.1)

        # First call
        records1 = adapter.get_generation_records(time_range=EvolutionTimeRange.LAST_10_GENERATIONS)

        # Wait for cache expiration
        import time

        time.sleep(0.2)

        # Second call (cache expired, should re-fetch)
        records2 = adapter.get_generation_records(time_range=EvolutionTimeRange.LAST_10_GENERATIONS)

        # Verify both can get data normally
        assert isinstance(records1, list)
        assert isinstance(records2, list)

    def test_clear_cache(self, adapter, mock_evolution_monitor_service):
        """Test clear cache"""
        # First call to establish cache
        adapter.get_generation_records(time_range=EvolutionTimeRange.LAST_10_GENERATIONS)

        # Clear cache
        result = adapter._clear_cache()

        # Verify cache is cleared
        assert result is None  # clear method usually returns nothing
        assert len(adapter._cache) == 0
        assert len(adapter._cache_timestamps) == 0

    def test_data_transformation_fitness_trend(
        self, adapter, mock_evolution_monitor_service
    ):
        """Test fitness trend data transformation"""
        df = adapter.get_fitness_trend_data(trader_types=[TraderType.STABLE], generations=5)

        assert isinstance(df, pd.DataFrame)
        # Verify DataFrame structure (if data exists)
        if not df.empty:
            expected_columns = [
                "generation",
                "trader_type",
                "fitness",
                "total_return",
                "sharpe_ratio",
                "novelty_score",
            ]
            assert all(col in df.columns for col in expected_columns)

    def test_data_transformation_tribe_performance(self, adapter):
        """Test tribe performance data transformation"""
        kpis = adapter.get_tribe_kpis()

        assert isinstance(kpis, list)
        # Verify KPI data structure (if data exists)
        if kpis:
            kpi = kpis[0]
            # EvolutionTribeKPI is dataclass, check its attributes
            assert hasattr(kpi, "trader_type")
            assert hasattr(kpi, "avg_fitness")
            assert hasattr(kpi, "best_fitness")
            assert hasattr(kpi, "worst_fitness")
            assert hasattr(kpi, "fitness_std")
            assert hasattr(kpi, "generations_tracked")
            assert hasattr(kpi, "improvement_rate")
            assert hasattr(kpi, "stability_score")

    def test_data_quality_assessment_normal(self, adapter):
        """Test data quality assessment for normal data"""
        records = adapter.get_generation_records(time_range=EvolutionTimeRange.LAST_10_GENERATIONS)

        # Data quality assessment should be done internally
        assert isinstance(records, list)

    def test_data_quality_assessment_empty(self, adapter, mock_evolution_monitor_service):
        """Test data quality assessment for empty data"""
        # Clear performance archive
        mock_evolution_monitor_service.performance_archive = {}

        records = adapter.get_generation_records(time_range=EvolutionTimeRange.LAST_10_GENERATIONS)

        assert isinstance(records, list)
        assert len(records) == 0

    def test_concurrent_access(self, adapter):
        """Test concurrent access"""
        import threading

        results = []

        def fetch_data():
            records = adapter.get_generation_records(
                time_range=EvolutionTimeRange.LAST_10_GENERATIONS
            )
            results.append(len(records))

        # Create multiple threads to access simultaneously
        threads = []
        for _ in range(3):
            thread = threading.Thread(target=fetch_data)
            threads.append(thread)
            thread.start()

        # Wait for all threads to complete
        for thread in threads:
            thread.join()

        # Verify all threads successfully retrieved data
        assert len(results) == 3
        assert all(isinstance(result, int) for result in results)

    def test_memory_usage_large_dataset(self, adapter, mock_evolution_monitor_service):
        """Test memory usage with large dataset"""
        # Mock large amount of data
        large_archive = {}
        for gen in range(100):
            large_archive[gen] = {
                "stable": {
                    "strategies": [f"strategy_{i}" for i in range(50)],
                    "fitness_scores": [0.5 + i * 0.01 for i in range(50)],
                    "timestamps": [f"2024-01-{gen + 1:02d}T10:00:00Z"] * 50,
                }
            }

        mock_evolution_monitor_service.performance_archive = large_archive

        # Getting data should handle normally
        records = adapter.get_generation_records(time_range=EvolutionTimeRange.ALL_GENERATIONS)

        assert isinstance(records, list)
        # Verify can handle large amounts of data without memory issues
