"""
进化数据适配器

连接EvolutionMonitor与Web展示层，提供标准化的数据访问接口
负责数据格式转换、缓存管理和实时更新机制
"""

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
from core.enums import TraderType
from core.governance.evolution_monitor import EvolutionMonitor
from ui.utils.smart_refresh_manager import RefreshTrigger, get_smart_refresh_manager


class EvolutionDataAdapter:
    """进化数据适配器
    
    提供EvolutionMonitor数据的Web友好访问接口
    支持数据缓存、格式转换和实时更新
    """
    
    def __init__(self, evolution_monitor: EvolutionMonitor | None = None):
        """初始化进化数据适配器
        
        Args:
            evolution_monitor: EvolutionMonitor实例，如果为None则创建新实例
        """
        self.logger = logging.getLogger(__name__)
        self.evolution_monitor = evolution_monitor or EvolutionMonitor()
        self.refresh_manager = get_smart_refresh_manager()
        
        # 数据缓存
        self._cache: dict[str, Any] = {}
        self._cache_timestamps: dict[str, datetime] = {}
        self._cache_ttl = timedelta(seconds=30)  # 缓存30秒
        
        # 数据映射配置
        self.field_mappings = EVOLUTION_DATA_MAPPING["EvolutionMonitor_to_WebDisplay"]["field_mappings"]
        
        self.logger.info("进化数据适配器已初始化")
    
    def get_generation_records(
        self, 
        time_range: EvolutionTimeRange,
        trader_types: list[TraderType] | None = None,
        start_generation: int | None = None,
        end_generation: int | None = None
    ) -> list[EvolutionGenerationRecord]:
        """获取代际记录
        
        Args:
            time_range: 时间范围
            trader_types: 交易者类型过滤
            start_generation: 起始代数
            end_generation: 结束代数
            
        Returns:
            代际记录列表
        """
        cache_key = f"generation_records_{time_range.value}_{trader_types}_{start_generation}_{end_generation}"
        
        # 检查缓存
        if self._is_cache_valid(cache_key):
            return self._cache[cache_key]
        
        try:
            records = []
            performance_archive = self.evolution_monitor.performance_archive
            
            # 确定代数范围
            start_gen, end_gen = self._resolve_generation_range(
                time_range, start_generation, end_generation
            )
            
            # 过滤交易者类型
            target_types = trader_types or list(TraderType)
            
            for trader_type in target_types:
                trader_type_str = trader_type.value if isinstance(trader_type, TraderType) else str(trader_type)
                
                if trader_type_str not in performance_archive:
                    continue
                
                tribe_archive = performance_archive[trader_type_str]
                
                for generation in range(start_gen, end_gen + 1):
                    if generation not in tribe_archive:
                        continue
                    
                    for record_data in tribe_archive[generation]:
                        record = EvolutionGenerationRecord(
                            generation=record_data["generation"],
                            strategy_name=record_data["strategy_name"],
                            trader_type=record_data["trader_type"],
                            fitness=record_data["fitness"],
                            total_return=record_data["total_return"],
                            sharpe_ratio=record_data["sharpe_ratio"],
                            win_rate=record_data["win_rate"],
                            max_drawdown=record_data["max_drawdown"],
                            profit_factor=record_data["profit_factor"],
                            alpha=record_data["alpha"],
                            beta=record_data["beta"],
                            volatility=record_data["volatility"],
                            novelty_score=record_data["novelty_score"]
                        )
                        records.append(record)
            
            # 按代数和适应度排序
            records.sort(key=lambda x: (x.generation, -x.fitness))
            
            # 更新缓存
            self._update_cache(cache_key, records)
            
            self.logger.debug(f"获取到 {len(records)} 条代际记录")
            return records
            
        except Exception as e:
            self.logger.error(f"获取代际记录失败: {e}")
            return []
    
    def get_tribe_kpis(self) -> list[EvolutionTribeKPI]:
        """获取部落KPI
        
        Returns:
            部落KPI列表
        """
        cache_key = "tribe_kpis"
        
        # 检查缓存
        if self._is_cache_valid(cache_key):
            return self._cache[cache_key]
        
        try:
            kpis = []
            tribe_kpis_df = self.evolution_monitor.get_kpi_report()
            
            if tribe_kpis_df.empty:
                return []
            
            for _, row in tribe_kpis_df.iterrows():
                kpi = EvolutionTribeKPI(
                    trader_type=row["trader_type"],
                    avg_fitness=row["avg_fitness"],
                    best_fitness=row.get("best_fitness", 0.0),
                    worst_fitness=row.get("worst_fitness", 0.0),
                    fitness_std=row.get("fitness_std", 0.0),
                    generations_tracked=row["generations_tracked"],
                    improvement_rate=row.get("improvement_rate", 0.0),
                    stability_score=row.get("stability_score", 0.0)
                )
                kpis.append(kpi)
            
            # 按平均适应度排序
            kpis.sort(key=lambda x: x.avg_fitness, reverse=True)
            
            # 更新缓存
            self._update_cache(cache_key, kpis)
            
            self.logger.debug(f"获取到 {len(kpis)} 个部落KPI")
            return kpis
            
        except Exception as e:
            self.logger.error(f"获取部落KPI失败: {e}")
            return []
    
    def get_summary_stats(self) -> EvolutionSummaryStats:
        """获取汇总统计
        
        Returns:
            进化汇总统计
        """
        cache_key = "summary_stats"
        
        # 检查缓存
        if self._is_cache_valid(cache_key):
            return self._cache[cache_key]
        
        try:
            performance_archive = self.evolution_monitor.performance_archive
            
            # 计算总代数
            all_generations = set()
            for tribe_archive in performance_archive.values():
                all_generations.update(tribe_archive.keys())
            
            total_generations = len(all_generations)
            max_generation = max(all_generations) if all_generations else 0
            
            # 活跃部落
            active_tribes = list(performance_archive.keys())
            
            # 最佳整体适应度和部落
            best_fitness = 0.0
            best_tribe = ""
            
            for tribe_name, tribe_archive in performance_archive.items():
                for records in tribe_archive.values():
                    for record in records:
                        if record["fitness"] > best_fitness:
                            best_fitness = record["fitness"]
                            best_tribe = tribe_name
            
            # 收敛状态（简化判断）
            convergence_status = "进行中"
            if total_generations > 10:
                # 检查最近5代的适应度变化
                recent_fitness = []
                for tribe_archive in performance_archive.values():
                    for gen in range(max(0, max_generation - 4), max_generation + 1):
                        if gen in tribe_archive:
                            for record in tribe_archive[gen]:
                                recent_fitness.append(record["fitness"])
                
                if recent_fitness:
                    fitness_std = pd.Series(recent_fitness).std()
                    if fitness_std < 0.01:  # 适应度变化很小
                        convergence_status = "已收敛"
                    elif fitness_std > 0.1:  # 适应度变化较大
                        convergence_status = "发散中"
            
            # 多样性指数（简化计算）
            diversity_index = min(1.0, len(active_tribes) / len(TraderType)) if active_tribes else 0.0
            
            stats = EvolutionSummaryStats(
                total_generations=total_generations,
                active_tribes=active_tribes,
                best_overall_fitness=best_fitness,
                best_tribe=best_tribe,
                convergence_status=convergence_status,
                diversity_index=diversity_index,
                last_update=datetime.now()
            )
            
            # 更新缓存
            self._update_cache(cache_key, stats)
            
            self.logger.debug("获取汇总统计完成")
            return stats
            
        except Exception as e:
            self.logger.error(f"获取汇总统计失败: {e}")
            return EvolutionSummaryStats(
                total_generations=0,
                active_tribes=[],
                best_overall_fitness=0.0,
                best_tribe="",
                convergence_status="未知",
                diversity_index=0.0,
                last_update=datetime.now()
            )
    
    def get_fitness_trend_data(
        self, 
        trader_types: list[TraderType] | None = None,
        generations: int = 50
    ) -> pd.DataFrame:
        """获取适应度趋势数据
        
        Args:
            trader_types: 交易者类型过滤
            generations: 最近代数
            
        Returns:
            适应度趋势DataFrame
        """
        cache_key = f"fitness_trend_{trader_types}_{generations}"
        
        # 检查缓存
        if self._is_cache_valid(cache_key):
            return self._cache[cache_key]
        
        try:
            records = self.get_generation_records(
                time_range=EvolutionTimeRange.CUSTOM_RANGE,
                trader_types=trader_types,
                start_generation=max(0, self._get_max_generation() - generations + 1),
                end_generation=self._get_max_generation()
            )
            
            if not records:
                return pd.DataFrame()
            
            # 转换为DataFrame
            data = []
            for record in records:
                data.append({
                    "generation": record.generation,
                    "trader_type": record.trader_type,
                    "fitness": record.fitness,
                    "total_return": record.total_return,
                    "sharpe_ratio": record.sharpe_ratio,
                    "novelty_score": record.novelty_score
                })
            
            df = pd.DataFrame(data)
            
            # 更新缓存
            self._update_cache(cache_key, df)
            
            self.logger.debug(f"获取适应度趋势数据: {len(df)} 行")
            return df
            
        except Exception as e:
            self.logger.error(f"获取适应度趋势数据失败: {e}")
            return pd.DataFrame()
    
    def refresh_data(self, force: bool = False) -> bool:
        """刷新数据
        
        Args:
            force: 是否强制刷新
            
        Returns:
            是否成功刷新
        """
        try:
            if force:
                self._clear_cache()
            
            # 触发智能刷新
            self.refresh_manager.request_refresh(
                trigger=RefreshTrigger.USER_ACTION,
                current_state={"source": "evolution_data_adapter", "timestamp": datetime.now().isoformat()}
            )
            
            self.logger.info("进化数据刷新完成")
            return True
            
        except Exception as e:
            self.logger.error(f"进化数据刷新失败: {e}")
            return False
    
    def _resolve_generation_range(
        self, 
        time_range: EvolutionTimeRange,
        start_generation: int | None,
        end_generation: int | None
    ) -> tuple[int, int]:
        """解析代数范围"""
        max_gen = self._get_max_generation()
        
        if time_range == EvolutionTimeRange.CUSTOM_RANGE:
            start = start_generation or 0
            end = end_generation or max_gen
        elif time_range == EvolutionTimeRange.LAST_10_GENERATIONS:
            start = max(0, max_gen - 9)
            end = max_gen
        elif time_range == EvolutionTimeRange.LAST_50_GENERATIONS:
            start = max(0, max_gen - 49)
            end = max_gen
        elif time_range == EvolutionTimeRange.LAST_100_GENERATIONS:
            start = max(0, max_gen - 99)
            end = max_gen
        else:  # ALL_GENERATIONS
            start = 0
            end = max_gen
        
        return start, end
    
    def _get_max_generation(self) -> int:
        """获取最大代数"""
        max_gen = 0
        for tribe_archive in self.evolution_monitor.performance_archive.values():
            if tribe_archive:
                max_gen = max(max_gen, max(tribe_archive.keys()))
        return max_gen
    
    def _is_cache_valid(self, cache_key: str) -> bool:
        """检查缓存是否有效"""
        if cache_key not in self._cache:
            return False
        
        timestamp = self._cache_timestamps.get(cache_key)
        if not timestamp:
            return False
        
        return datetime.now() - timestamp < self._cache_ttl
    
    def _update_cache(self, cache_key: str, data: Any) -> None:
        """更新缓存"""
        self._cache[cache_key] = data
        self._cache_timestamps[cache_key] = datetime.now()
    
    def _clear_cache(self) -> None:
        """清空缓存"""
        self._cache.clear()
        self._cache_timestamps.clear()
        self.logger.debug("进化数据缓存已清空")


# 全局适配器实例
_global_evolution_adapter = None


def get_evolution_data_adapter() -> EvolutionDataAdapter:
    """获取全局进化数据适配器实例"""
    global _global_evolution_adapter
    if _global_evolution_adapter is None:
        _global_evolution_adapter = EvolutionDataAdapter()
    return _global_evolution_adapter