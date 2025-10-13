#!/usr/bin/env python3
"""
进化数据适配�?提供EvolutionMonitor数据到Web友好访问接口

设计目标�?1. 实现数据格式转换和缓�?2. 提供实时数据更新
3. 支持多种查询接口
4. 保证数据一致�?
Author: AI Assistant
Date: 2025-01-15
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

import pandas as pd

from contracts.evolution_monitoring_contracts import (
    EVOLUTION_DATA_MAPPING,
    EvolutionGenerationRecord,
    EvolutionSummaryStats,
    EvolutionTimeRange,
    EvolutionTribeKPI,
)
from zcore.enums import TraderType
from zcore.rules.governance.evolution_monitor import EvolutionMonitor
from zinfra.cache_compatibility_adapter import CacheCompatibilityAdapter
from zinfra.persistence.cache_strategy_manager import get_cache_strategy_manager
from zinfra.web_performance.contracts.i_refresh_manager import RefreshTrigger
from zinfra.web_performance.smart_refresh_engine.unified_refresh_manager import (
    get_unified_refresh_manager,
)


class EvolutionDataAdapter:
    """进化数据适配�?    提供EvolutionMonitor数据到Web友好访问接口
    实现数据缓存、格式转换和实时更新
    """

    def __init__(self, evolution_monitor: EvolutionMonitor | None = None):
        """初始化进化数据适配�?        Args:
            evolution_monitor: EvolutionMonitor实例，如果为None则创建新实例
        """
        self.logger = logging.getLogger(__name__)
        self.evolution_monitor = evolution_monitor or EvolutionMonitor()
        self.refresh_manager = get_unified_refresh_manager()

        # 使用统一缓存管理
        cache_manager = get_cache_strategy_manager().get_cache_manager("evolution_data")
        if cache_manager is None:
            # 如果缓存管理器为None，使用简单字典作为备�?            self._cache = {}
            self.logger.warning("缓存管理器为None，使用简单字典作为备用缓�?)
        else:
            self._cache = CacheCompatibilityAdapter(cache_manager, {})
        self._cache_timestamps: dict[str, datetime] = {}
        self._cache_ttl = timedelta(seconds=30)  # 缓存30�?        # 数据映射设置
        self.field_mappings = EVOLUTION_DATA_MAPPING[
            "EvolutionMonitor_to_WebDisplay"]["field_mappings"]

        self.logger.info("进化数据适配器初始化完成")

    def get_generation_records(
        self,
        time_range: EvolutionTimeRange,
        trader_types: list[TraderType] | None = None,
        start_generation: int | None = None,
        end_generation: int | None = None,
    ) -> list[EvolutionGenerationRecord]:
        """获取世代记录数据
        Args:
            time_range: 时间范围
            trader_types: 交易员类型过�?            start_generation: 起始代数
            end_generation: 结束代数
        Returns:
            世代记录列表
        """
        cache_key = (
            f"generation_records_{time_range}_{trader_types}_"
            f"{start_generation}_{end_generation}"
        )

        # 检查缓�?        if self._is_cache_valid(cache_key):
            return self._cache[cache_key]

        try:
            records = []
            performance_archive = self.evolution_monitor.performance_archive

            # 确定代数范围
            start_gen, end_gen = self._resolve_generation_range(
                time_range, start_generation, end_generation
            )

            # 获取指定范围的数�?            for generation in range(start_gen, end_gen + 1):
                if generation in performance_archive:
                    gen_data = performance_archive[generation]

                    # 应用交易员类型过�?                    if trader_types:
                        filtered_data = {
                            trader_id: data
                            for trader_id, data in gen_data.items()
                            if data.get("trader_type") in trader_types
                        }
                    else:
                        filtered_data = gen_data

                    # 转换为EvolutionGenerationRecord
                    if filtered_data:
                        generation_records = self._convert_to_generation_record(
                            generation, filtered_data
                        )
                        records.extend(generation_records)

            # 更新缓存
            self._update_cache(cache_key, records)

            self.logger.debug(f"获取{len(records)}条世代记�?)
            return records

        except Exception as e:
            self.logger.error(f"获取世代记录失败: {e}")
            return []

    def get_tribe_kpis(self) -> list[EvolutionTribeKPI]:
        """获取部落KPI数据
        Returns:
            部落KPI列表
        """
        cache_key = "tribe_kpis"

        # 检查缓�?        if self._is_cache_valid(cache_key):
            return self._cache[cache_key]

        try:
            kpis = []
            tribe_kpis_df = self.evolution_monitor.get_kpi_report()

            if tribe_kpis_df.empty:
                return []

            # 转换DataFrame为EvolutionTribeKPI对象
            for _, row in tribe_kpis_df.iterrows():
                kpi = EvolutionTribeKPI(
                    trader_type=row.get("trader_type", ""),
                    avg_fitness=float(row.get("avg_fitness", 0.0)),
                    best_fitness=float(row.get("best_fitness", 0.0)),
                    worst_fitness=float(row.get("worst_fitness", 0.0)),
                    fitness_std=float(row.get("fitness_std", 0.0)),
                    generations_tracked=int(row.get("generations_tracked", 0)),
                    improvement_rate=float(row.get("improvement_rate", 0.0)),
                    stability_score=float(row.get("stability_score", 0.0)),
                )
                kpis.append(kpi)

            # 更新缓存
            self._update_cache(cache_key, kpis)

            self.logger.debug(f"获取{len(kpis)}个部落KPI")
            return kpis

        except Exception as e:
            self.logger.error(f"获取部落KPI失败: {e}")
            return []

    def get_summary_stats(self, time_range: EvolutionTimeRange) -> EvolutionSummaryStats:
        """获取进化统计摘要
        Args:
            time_range: 时间范围
        Returns:
            进化统计摘要
        """
        cache_key = f"summary_stats_{time_range}"

        # 检查缓�?        if self._is_cache_valid(cache_key):
            return self._cache[cache_key]

        try:
            # 获取系统统计数据
            stats_data = self.evolution_monitor.get_evolution_summary(time_range)

            # 转换为EvolutionSummaryStats对象
            summary = EvolutionSummaryStats(
                total_generations=stats_data.get("total_generations", 0),
                active_tribes=stats_data.get("active_tribes", []),
                best_overall_fitness=stats_data.get("best_overall_fitness", 0.0),
                best_tribe=stats_data.get("best_tribe", ""),
                convergence_status=stats_data.get("convergence_status", "unknown"),
                diversity_index=stats_data.get("diversity_index", 0.0),
                last_update=stats_data.get("last_update", datetime.now()),
            )

            # 更新缓存
            self._update_cache(cache_key, summary)

            self.logger.debug(f"获取进化统计摘要: {time_range}")
            return summary

        except Exception as e:
            self.logger.error(f"获取进化统计摘要失败: {e}")
            # 返回默认�?EvolutionSummaryStats 对象
            return EvolutionSummaryStats(
                total_generations=0,
                active_tribes=[],
                best_overall_fitness=0.0,
                best_tribe="",
                convergence_status="unknown",
                diversity_index=0.0,
                last_update=datetime.now()
            )

    def get_fitness_trend_data(
        self, trader_types: list[TraderType] | None = None, generations: int = 50
    ) -> pd.DataFrame:
        """获取适应度趋势数�?        Args:
            trader_types: 交易员类型过�?            generations: 获取代数
        Returns:
            适应度趋势DataFrame
        """
        cache_key = f"fitness_trend_{trader_types}_{generations}"

        # 检查缓�?        if self._is_cache_valid(cache_key):
            return self._cache[cache_key]

        try:
            trend_data = self.evolution_monitor.get_fitness_trend(
                trader_types=trader_types, generations=generations
            )

            # 更新缓存
            self._update_cache(cache_key, trend_data)

            self.logger.debug(f"获取适应度趋势数�? {len(trend_data)}�?)
            return trend_data

        except Exception as e:
            self.logger.error(f"获取适应度趋势数据失�? {e}")
            return pd.DataFrame()

    def trigger_refresh(self, refresh_type: RefreshTrigger) -> bool:
        """触发数据刷新
        Args:
            refresh_type: 刷新类型
        Returns:
            是否成功触发刷新
        """
        try:
            success = self.refresh_manager.trigger_refresh(refresh_type)
            if success:
                self._clear_cache()  # 清空缓存以确保获取最新数�?                self.logger.info(f"成功触发进化数据刷新: {refresh_type}")
            else:
                self.logger.warning(f"触发进化数据刷新失败: {refresh_type}")
            return success

        except Exception as e:
            self.logger.error(f"触发进化数据刷新异常: {e}")
            return False

    def _resolve_generation_range(
        self,
        time_range: EvolutionTimeRange,
        start_generation: int | None,
        end_generation: int | None,
    ) -> tuple[int, int]:
        """解析世代范围
        Args:
            time_range: 时间范围
            start_generation: 起始代数
            end_generation: 结束代数
        Returns:
            (起始代数, 结束代数)
        """
        if start_generation is not None and end_generation is not None:
            return start_generation, end_generation

        # 根据时间范围确定默认范围
        current_gen = self.evolution_monitor.current_generation
        
        if time_range == EvolutionTimeRange.LAST_10_GENERATIONS:
            default_end = current_gen
            default_start = max(1, default_end - 9)  # 最�?0�?        elif time_range == EvolutionTimeRange.LAST_50_GENERATIONS:
            default_end = current_gen
            default_start = max(1, default_end - 49)  # 最�?0�?        elif time_range == EvolutionTimeRange.LAST_100_GENERATIONS:
            default_end = current_gen
            default_start = max(1, default_end - 99)  # 最�?00�?        elif time_range == EvolutionTimeRange.ALL_GENERATIONS:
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
        """转换为世代记录列�?        Args:
            generation: 代数
            generation_data: 世代数据
        Returns:
            世代记录对象列表
        """
        records = []
        
        for _trader_id, trader_data in generation_data.items():
            # 处理 trader_type 字段：如果是枚举则转换为字符�?            trader_type = trader_data.get("trader_type", "")
            if hasattr(trader_type, 'value'):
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
                timestamp=datetime.now(),  # 应该从数据中获取实际时间�?            )
            records.append(record)
            
        return records

    def _calculate_diversity(self, generation_data: dict[str, Any]) -> float:
        """计算多样性分�?        Args:
            generation_data: 世代数据
        Returns:
            多样性分�?        """
        if not generation_data:
            return 0.0

        # 简单的多样性计算：基于策略类型的分�?        strategy_types = [data.get("strategy_type", "unknown") for data in generation_data.values()]
        unique_types = set(strategy_types)
        return len(unique_types) / len(strategy_types)

    def _calculate_improvement_rate(self, generation: int) -> float:
        """计算改进�?        Args:
            generation: 当前代数
        Returns:
            改进�?        """
        if generation <= 1:
            return 0.0

        try:
            prev_gen_data = self.evolution_monitor.performance_archive.get(generation - 1, {})
            curr_gen_data = self.evolution_monitor.performance_archive.get(generation, {})

            if not prev_gen_data or not curr_gen_data:
                return 0.0

            # 计算平均适应度改�?            prev_avg = (
                sum(data.get("fitness", 0) for data in prev_gen_data.values()) / len(prev_gen_data)
            )
            curr_avg = (
                sum(data.get("fitness", 0) for data in curr_gen_data.values()) / len(curr_gen_data)
            )

            return (curr_avg - prev_avg) / prev_avg if prev_avg > 0 else 0.0

        except Exception as e:
            self.logger.warning(f"计算改进率失�? {e}")
            return 0.0

    def _is_cache_valid(self, cache_key: str) -> bool:
        """检查缓存是否有�?        Args:
            cache_key: 缓存�?        Returns:
            缓存是否有效
        """
        if cache_key not in self._cache_timestamps:
            return False

        timestamp = self._cache_timestamps[cache_key]
        return datetime.now() - timestamp < self._cache_ttl

    def _update_cache(self, cache_key: str, data: Any) -> None:
        """更新缓存
        Args:
            cache_key: 缓存�?            data: 缓存数据
        """
        self._cache[cache_key] = data
        self._cache_timestamps[cache_key] = datetime.now()

    def _clear_cache(self) -> None:
        """清空缓存"""
        self._cache.clear()
        self._cache_timestamps.clear()

    def __str__(self) -> str:
        """字符串表�?""
        return f"EvolutionDataAdapter(monitor={self.evolution_monitor})"

    def __repr__(self) -> str:
        """详细字符串表�?""
        return self.__str__()
