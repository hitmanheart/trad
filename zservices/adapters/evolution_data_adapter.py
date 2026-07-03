#!/usr/bin/env python3
"""
Evolution Data Adapter

This module provides an adapter for evolution data operations, including
performance data retrieval, fitness trend analysis, and data refresh management.
"""

from dataclasses import asdict
from datetime import datetime, timedelta
from typing import Any, Protocol, cast

import pandas as pd

from share.contracts.evolution_monitoring_contracts import (
    EvolutionGenerationRecord,
    EvolutionSummaryStats,
    EvolutionTimeRange,
    EvolutionTribeKPI,
)
from share.types.business_types import TraderType
from zinfra.logging import get_logger
from zinfra.web_performance.contracts.i_refresh_manager import RefreshTrigger
from zinfra.web_performance.smart_refresh_engine import get_unified_refresh_manager

EVOLUTION_DATA_ADAPTER_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    TypeError,
    ValueError,
    AttributeError,
    KeyError,
)


class _EvolutionMonitorServiceLike(Protocol):
    current_generation: int
    performance_archive: dict[object, object]

    def get_kpi_report(self) -> pd.DataFrame: ...

    def get_evolution_summary(self, time_range: EvolutionTimeRange | None = None) -> dict[str, Any]: ...

    def get_fitness_trend(
        self,
        *,
        trader_types: list[TraderType] | None = None,
        generations: int,
    ) -> pd.DataFrame: ...


class _RefreshManager(Protocol):
    def trigger_refresh(self, refresh_type: RefreshTrigger) -> bool: ...


class EvolutionDataAdapter:
    """Adapter for evolution data operations.

    This adapter provides a unified interface for accessing evolution data,
    including performance metrics, fitness trends, and generation records.
    """

    def __init__(
        self,
        evolution_monitor: _EvolutionMonitorServiceLike,
        refresh_manager: _RefreshManager | None = None,
        cache_ttl_seconds: int = 300,
    ) -> None:
        """Initialize the evolution data adapter.

        Args:
            evolution_monitor: Evolution monitor instance
            refresh_manager: Refresh manager instance
            cache_ttl_seconds: Cache time-to-live in seconds
        """
        self.evolution_monitor = evolution_monitor
        self.refresh_manager = refresh_manager or cast(_RefreshManager, get_unified_refresh_manager())
        self._cache_ttl = timedelta(seconds=cache_ttl_seconds)
        self._cache: dict[str, Any] = {}
        self._cache_timestamps: dict[str, datetime] = {}
        self.logger = get_logger(__name__)

    def get_generation_records(
        self,
        time_range: EvolutionTimeRange,
        trader_types: list[TraderType] | None = None,
        start_generation: int | None = None,
        end_generation: int | None = None,
    ) -> list[EvolutionGenerationRecord]:
        """Get evolution generation records.

        This is the primary adapter API expected by contract/unit tests.
        """
        try:
            start_gen, end_gen = self._resolve_generation_range(
                time_range, start_generation, end_generation
            )

            cache_key = f"generation_records_{start_gen}_{end_gen}_{trader_types}"
            if self._is_cache_valid(cache_key):
                return self._cache[cache_key]

            records: list[EvolutionGenerationRecord] = []
            allowed_types: set[str] | None = None
            if trader_types:
                allowed_types = {
                    (t.value if hasattr(t, "value") else str(t)).lower() for t in trader_types
                }

            for generation in range(start_gen, end_gen + 1):
                generation_data = self._get_generation_data(generation)
                if not generation_data:
                    continue

                if allowed_types is not None:
                    generation_data = {
                        trader_id: data
                        for trader_id, data in generation_data.items()
                        if str(data.get("trader_type", "")).lower() in allowed_types
                    }

                if generation_data:
                    records.extend(self._convert_to_generation_record(generation, generation_data))

            self._update_cache(cache_key, records)
            return records

        except EVOLUTION_DATA_ADAPTER_RECOVERABLE_EXCEPTIONS as e:
            self.logger.error("Failed to get generation records: %s", e)
            return []

    def get_tribe_kpis(self) -> list[EvolutionTribeKPI]:
        """Get tribe KPI list."""
        try:
            kpi_df = self.evolution_monitor.get_kpi_report()
            if kpi_df is None or getattr(kpi_df, "empty", True):
                return []

            kpis: list[EvolutionTribeKPI] = []
            for row in kpi_df.to_dict(orient="records"):
                row_data = {str(key): value for key, value in row.items()}
                kpis.append(EvolutionTribeKPI(**row_data))
            return kpis
        except (AttributeError, TypeError, ValueError) as e:
            self.logger.error("Failed to get tribe KPIs: %s", e)
            return []

    def get_summary_stats(self, time_range: EvolutionTimeRange) -> EvolutionSummaryStats:
        """Get summary stats for monitoring dashboard."""
        try:
            try:
                summary = self.evolution_monitor.get_evolution_summary()
            except TypeError:
                summary = self.evolution_monitor.get_evolution_summary(time_range=time_range)

            return EvolutionSummaryStats(
                total_generations=int(summary.get("total_generations", 0)),
                active_tribes=list(summary.get("active_tribes", [])),
                best_overall_fitness=float(summary.get("best_overall_fitness", 0.0)),
                best_tribe=str(summary.get("best_tribe", "")),
                convergence_status=str(summary.get("convergence_status", "")),
                diversity_index=float(summary.get("diversity_index", 0.0)),
                last_update=summary.get("last_update", datetime.now()),
                metadata=dict(summary.get("metadata") or {}) if isinstance(summary.get("metadata"), dict) else {},
            )
        except EVOLUTION_DATA_ADAPTER_RECOVERABLE_EXCEPTIONS as e:
            self.logger.error("Failed to get summary stats: %s", e)
            return EvolutionSummaryStats(
                total_generations=0,
                active_tribes=[],
                best_overall_fitness=0.0,
                best_tribe="",
                convergence_status="unknown",
                diversity_index=0.0,
                last_update=datetime.now(),
            )

    def get_performance_data(
        self,
        time_range: EvolutionTimeRange = EvolutionTimeRange.LAST_10_GENERATIONS,
        start_generation: int | None = None,
        end_generation: int | None = None,
        trader_types: list[TraderType] | None = None,
    ) -> pd.DataFrame:
        """Get performance data for specified generations.

        Args:
            time_range: Time range for data retrieval
            start_generation: Starting generation number
            end_generation: Ending generation number
            trader_types: Filter by trader types

        Returns:
            Performance data as DataFrame
        """
        # Resolve generation range
        start_gen, end_gen = self._resolve_generation_range(
            time_range, start_generation, end_generation
        )

        cache_key = f"performance_{start_gen}_{end_gen}_{trader_types}"

        # Check cache
        if self._is_cache_valid(cache_key):
            return self._cache[cache_key]

        try:
            records = []

            for generation in range(start_gen, end_gen + 1):
                generation_data = self._get_generation_data(generation)

                if not generation_data:
                    continue

                # Filter by trader types if specified
                if trader_types:
                    generation_data = {
                        trader_id: data
                        for trader_id, data in generation_data.items()
                        if data.get("trader_type") in trader_types
                    }

                generation_records = self._convert_to_generation_record(generation, generation_data)
                records.extend(generation_records)

            # Convert to DataFrame
            if records:
                df = pd.DataFrame([asdict(record) for record in records])
            else:
                df = pd.DataFrame()

            # Update cache
            self._update_cache(cache_key, df)

            self.logger.debug("Retrieved performance data: %s records", len(df))
            return df

        except EVOLUTION_DATA_ADAPTER_RECOVERABLE_EXCEPTIONS as e:
            self.logger.error("Failed to retrieve performance data: %s", e)
            return pd.DataFrame()

    def get_fitness_trend_data(
        self, trader_types: list[TraderType] | None = None, generations: int = 50
    ) -> pd.DataFrame:
        """Get fitness trend data.

        Args:
            trader_types: Filter by trader types
            generations: Number of generations to retrieve

        Returns:
            Fitness trend data as DataFrame
        """
        cache_key = f"fitness_trend_{trader_types}_{generations}"

        # Check cache
        if self._is_cache_valid(cache_key):
            return self._cache[cache_key]

        try:
            trend_data = self.evolution_monitor.get_fitness_trend(
                trader_types=trader_types, generations=generations
            )

            # Update cache
            self._update_cache(cache_key, trend_data)

            self.logger.debug("Retrieved fitness trend data: %s records", len(trend_data))
            return trend_data

        except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.error("Failed to retrieve fitness trend data: %s", e)
            return pd.DataFrame()

    def trigger_refresh(self, refresh_type: RefreshTrigger) -> bool:
        """Trigger data refresh.

        Args:
            refresh_type: Type of refresh to trigger

        Returns:
            True if refresh was successfully triggered
        """
        try:
            success = self.refresh_manager.trigger_refresh(refresh_type)
            if success:
                self._clear_cache()  # Clear cache to ensure fresh data
                self.logger.info("Successfully triggered evolution data refresh: %s", refresh_type)
            else:
                self.logger.warning("Failed to trigger evolution data refresh: %s", refresh_type)
            return success

        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("Error triggering evolution data refresh: %s", e)
            return False

    def _resolve_generation_range(
        self,
        time_range: EvolutionTimeRange,
        start_generation: int | None,
        end_generation: int | None,
    ) -> tuple[int, int]:
        """Resolve generation range based on time range.

        Args:
            time_range: Time range specification
            start_generation: Starting generation
            end_generation: Ending generation

        Returns:
            Tuple of (start_generation, end_generation)
        """
        if start_generation is not None and end_generation is not None:
            return start_generation, end_generation

        # Determine default range based on time range
        current_gen = self.evolution_monitor.current_generation

        if time_range == EvolutionTimeRange.LAST_10_GENERATIONS:
            default_end = current_gen
            default_start = max(1, default_end - 9)  # Up to 10 generations
        elif time_range == EvolutionTimeRange.LAST_50_GENERATIONS:
            default_end = current_gen
            default_start = max(1, default_end - 49)  # Up to 50 generations
        elif time_range == EvolutionTimeRange.LAST_100_GENERATIONS:
            default_end = current_gen
            default_start = max(1, default_end - 99)  # Up to 100 generations
        elif time_range == EvolutionTimeRange.ALL_GENERATIONS:
            default_start = 1
            default_end = current_gen
        else:  # CUSTOM_RANGE
            default_start = 1
            default_end = current_gen

        return (
            start_generation if start_generation is not None else default_start,
            end_generation if end_generation is not None else default_end,
        )

    def _convert_to_generation_record(
        self, generation: int, generation_data: dict[str, Any]
    ) -> list[EvolutionGenerationRecord]:
        """Convert generation data to generation records.

        Args:
            generation: Generation number
            generation_data: Generation data dictionary

        Returns:
            List of generation record objects
        """
        records = []

        for (
            _trader_id,
            trader_data,
        ) in generation_data.items():  # 修复B007: 循环控制变量trader_id未使用
            # Handle trader_type field: convert enum to string if necessary
            trader_type = trader_data.get("trader_type", "")
            if hasattr(trader_type, "value"):
                trader_type = trader_type.value

            record = EvolutionGenerationRecord(
                generation=generation,
                strategy_name=trader_data.get("strategy_name", ""),
                trader_type=trader_type,
                fitness=trader_data.get("fitness", 0.0),
                total_return=trader_data.get("total_return", 0.0),
                sharpe_ratio=trader_data.get("sharpe_ratio", 0.0),
                win_rate=trader_data.get("win_rate", 0.0),
                max_drawdown=trader_data.get("max_drawdown", 0.0),
                profit_factor=trader_data.get("profit_factor", 0.0),
                alpha=trader_data.get("alpha", 0.0),
                beta=trader_data.get("beta", 0.0),
                volatility=trader_data.get("volatility", 0.0),
                novelty_score=trader_data.get("novelty_score", 0.0),
                timestamp=datetime.now(),  # Should get actual timestamp from data
            )
            records.append(record)

        return records

    def _calculate_diversity(self, generation_data: dict[str, Any]) -> float:
        """Calculate diversity score for generation data.

        Args:
            generation_data: Generation data dictionary

        Returns:
            Diversity score
        """
        if not generation_data:
            return 0.0

        # Simple diversity calculation based on strategy types
        strategy_types = [data.get("strategy_type", "unknown") for data in generation_data.values()]
        unique_types = set(strategy_types)
        return len(unique_types) / len(strategy_types)

    def _calculate_improvement_rate(self, generation: int) -> float:
        """Calculate improvement rate for generation.

        Args:
            generation: Current generation number

        Returns:
            Improvement rate
        """
        if generation <= 1:
            return 0.0

        try:
            prev_gen_data = self._get_generation_data(generation - 1)
            curr_gen_data = self._get_generation_data(generation)

            if not prev_gen_data or not curr_gen_data:
                return 0.0

            # Calculate average fitness improvement
            prev_avg = sum(data.get("fitness", 0) for data in prev_gen_data.values()) / len(
                prev_gen_data
            )
            curr_avg = sum(data.get("fitness", 0) for data in curr_gen_data.values()) / len(
                curr_gen_data
            )

            return (curr_avg - prev_avg) / prev_avg if prev_avg > 0 else 0.0

        except (AttributeError, TypeError, ValueError, ZeroDivisionError) as e:
            self.logger.warning("Failed to calculate improvement rate: %s", e)
            return 0.0

    def _get_generation_data(self, generation: int) -> dict[str, Any]:
        """兼容读取单代数据的辅助方法。

        历史原因：策略监控数据在迁移期出现过两种 archive 形态：
        - vA（按 generation 聚合）：performance_archive[generation] -> {trader_id: record}
        - vB（按 trader_type 聚合）：performance_archive[trader_type][generation] -> [record, ...]

        当前正式 owner 是 EvolutionMonitorService，archive canonical 形态是 vB。
        本适配器继续兼容 vA，只用于读取历史测试/兼容样本。
        """
        try:
            archive = getattr(self.evolution_monitor, "performance_archive", None)
            if not isinstance(archive, dict) or not archive:
                return {}

            # vA: generation keys
            if any(isinstance(k, int) for k in archive.keys()):
                raw = archive.get(int(generation), {})
                return raw if isinstance(raw, dict) else {}

            # vB: trader_type keys
            out: dict[str, Any] = {}
            gen = int(generation)
            for trader_type, gen_map in archive.items():
                if not isinstance(gen_map, dict):
                    continue
                records = gen_map.get(gen)
                if not isinstance(records, list) or not records:
                    continue
                tt = str(trader_type)
                for idx, rec in enumerate(records):
                    if not isinstance(rec, dict):
                        continue
                    trader_id = str(rec.get("strategy_name") or f"{tt}_{idx}")
                    merged = {str(key): value for key, value in rec.items()}
                    merged.setdefault("generation", gen)
                    merged.setdefault("trader_type", tt)
                    out[f"{tt}:{trader_id}:{idx}"] = merged
            return out
        except (AttributeError, TypeError, ValueError):
            return {}

    def _is_cache_valid(self, cache_key: str) -> bool:
        """Check if cache is valid.

        Args:
            cache_key: Cache key identifier

        Returns:
            True if cache is valid
        """
        if cache_key not in self._cache_timestamps:
            return False

        timestamp = self._cache_timestamps[cache_key]
        ttl = self._cache_ttl
        if isinstance(ttl, (int, float)):
            ttl = timedelta(seconds=float(ttl))
        return datetime.now() - timestamp < ttl

    def _update_cache(self, cache_key: str, data: object) -> None:
        """Update cache with new data.

        Args:
            cache_key: Cache key identifier
            data: Data to cache
        """
        self._cache[cache_key] = data
        self._cache_timestamps[cache_key] = datetime.now()

    def _clear_cache(self) -> None:
        """Clear all cached data."""
        self._cache.clear()
        self._cache_timestamps.clear()

    def __str__(self) -> str:
        """String representation."""
        return f"EvolutionDataAdapter(monitor={self.evolution_monitor})"

    def __repr__(self) -> str:
        """Detailed string representation."""
        return self.__str__()
