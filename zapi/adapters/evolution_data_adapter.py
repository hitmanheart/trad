"""进化数据适配器,负责将进化监控器的数据转换为Web显示格式"""

from datetime import datetime, timedelta
from typing import Any

# 修复导入问题，使用延迟导入或条件导入
# import pandas as pd
# from evolution.monitor import EvolutionMonitor
# from evolution.types import EvolutionTimeRange, TraderType
# from zapi.types.evolution_types import (
#     EVOLUTION_DATA_MAPPING,
#     EvolutionGenerationRecord,
#     EvolutionSummaryStats,
#     EvolutionTribeKPI,
# )
from zservices.monitoring.logging.log_config import get_logger

RECOVERABLE_EVOLUTION_READ_EXCEPTIONS = (
    AttributeError,
    KeyError,
    TypeError,
    ValueError,
    RuntimeError,
)


class EvolutionDataAdapter:
    """进化数据适配器"""

    def __init__(self, evolution_monitor):
        """初始化适配器

        Args:
            evolution_monitor: 进化监控器实例

        """
        self.evolution_monitor = evolution_monitor
        self.logger = get_logger(__name__)
        # 缓存管理
        self._cache: dict[str, Any] = {}
        self._cache_ttl = timedelta(seconds=30)  # 缓存30秒
        # 数据映射设置
        # self.field_mappings = EVOLUTION_DATA_MAPPING[
        #     "EvolutionMonitor_to_WebDisplay"
        # ]["field_mappings"]
        self.logger.info("进化数据适配器已初始化")

    def get_generation_records(
        self,
        time_range,
        trader_types=None,
        start_generation=None,
        end_generation=None,
    ):
        """获取世代记录

        Args:
            time_range: 时间范围
            trader_types: 交易员类型过滤
            start_generation: 起始代数
            end_generation: 结束代数

        Returns:
            世代记录列表

        """
        cache_key = (
            f"generation_records_{getattr(time_range, 'value', 'unknown')}_"
            f"{trader_types}_{start_generation}_{end_generation}"
        )
        # 检查缓存
        if self._is_cache_valid(cache_key):
            return self._cache[cache_key]["data"]

        try:
            records = []
            performance_archive = self.evolution_monitor.performance_archive
            # 确定代数范围
            start_gen, end_gen = self._resolve_generation_range(
                time_range,
                start_generation,
                end_generation,
            )
            # 过滤交易员类型
            target_types = trader_types or []
            for trader_type in target_types:
                trader_type_str = getattr(trader_type, "value", str(trader_type))
                if trader_type_str not in performance_archive:
                    continue
                tribe_archive = performance_archive[trader_type_str]
                for generation in range(start_gen, end_gen + 1):
                    if generation not in tribe_archive:
                        continue
                    for record_data in tribe_archive[generation]:
                        # 确保所有必需字段都存在
                        record = {
                            "generation": record_data.get("generation", 0),
                            "strategy_name": record_data.get("strategy_name", ""),
                            "trader_type": record_data.get("trader_type", ""),
                            "fitness": record_data.get("fitness", 0.0),
                            "total_return": record_data.get("total_return", 0.0),
                            "sharpe_ratio": record_data.get("sharpe_ratio", 0.0),
                            "win_rate": record_data.get("win_rate", 0.0),
                            "max_drawdown": record_data.get("max_drawdown", 0.0),
                            "profit_factor": record_data.get("profit_factor", 0.0),
                            "alpha": record_data.get("alpha", 0.0),
                            "beta": record_data.get("beta", 0.0),
                            "volatility": record_data.get("volatility", 0.0),
                            "novelty_score": record_data.get("novelty_score", 0.0),
                        }
                        records.append(record)
            # 按代数和适应度排序
            records.sort(key=lambda x: (x["generation"], -x["fitness"]))
            # 更新缓存
            self._update_cache(cache_key, records)
            self.logger.debug("获取到%s条世代记录", len(records))
            return records
        except RECOVERABLE_EVOLUTION_READ_EXCEPTIONS as e:
            self.logger.error("获取世代记录失败: %s", e)
            return []

    def get_tribe_kpis(self):
        """获取部落KPI

        Returns:
            部落KPI列表

        """
        cache_key = "tribe_kpis"
        # 检查缓存
        if self._is_cache_valid(cache_key):
            return self._cache[cache_key]["data"]

        try:
            kpis = []
            # 安全访问可能不存在的方法
            if hasattr(self.evolution_monitor, "get_kpi_report"):
                tribe_kpis_df = self.evolution_monitor.get_kpi_report()
                # 安全检查DataFrame是否存在
                if hasattr(tribe_kpis_df, "empty") and not tribe_kpis_df.empty:
                    for _, row in tribe_kpis_df.iterrows():
                        # 使用get方法安全访问字段
                        kpi = {
                            "trader_type": row.get("trader_type", ""),
                            "avg_fitness": row.get("avg_fitness", 0.0),
                            "best_fitness": row.get("best_fitness", 0.0),
                            "worst_fitness": row.get("worst_fitness", 0.0),
                            "fitness_std": row.get("fitness_std", 0.0),
                            "generations_tracked": row.get("generations_tracked", 0),
                            "improvement_rate": row.get("improvement_rate", 0.0),
                            "stability_score": row.get("stability_score", 0.0),
                        }
                        kpis.append(kpi)
            # 按平均适应度排序
            kpis.sort(key=lambda x: x.get("avg_fitness", 0.0), reverse=True)
            # 更新缓存
            self._update_cache(cache_key, kpis)
            self.logger.debug("获取到%s个部落KPI", len(kpis))
            return kpis
        except RECOVERABLE_EVOLUTION_READ_EXCEPTIONS as e:
            self.logger.error("获取部落KPI失败: %s", e)
            return []

    def get_summary_stats(self):
        """获取汇统计数据

        Returns:
            进化汇统计数据

        """
        cache_key = "summary_stats"
        # 检查缓存
        if self._is_cache_valid(cache_key):
            return self._cache[cache_key]["data"]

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
                        if record.get("fitness", 0.0) > best_fitness:
                            best_fitness = record.get("fitness", 0.0)
                            best_tribe = tribe_name
            # 收敛状态(简单判断)
            convergence_status = "进行中"
            if total_generations > 10:
                # 检查最近几代的适应度变化
                recent_fitness = []
                for tribe_archive in performance_archive.values():
                    for gen in range(max(0, max_generation - 4), max_generation + 1):
                        if gen in tribe_archive:
                            for record in tribe_archive[gen]:
                                recent_fitness.append(record.get("fitness", 0.0))
                if recent_fitness:
                    # 安全计算标准差，避免未定义变量错误
                    try:
                        # 尝试导入pandas，如果失败则使用内置方法
                        import pandas as pd

                        fitness_std = pd.Series(recent_fitness).std()
                        if fitness_std < 0.01:  # 适应度变化很小
                            convergence_status = "已收敛"
                        elif fitness_std > 0.1:  # 适应度变化较大
                            convergence_status = "发散中"
                    except (ImportError, ModuleNotFoundError):
                        # 如果没有pandas，使用简单的标准差计算
                        if len(recent_fitness) > 1:
                            mean = sum(recent_fitness) / len(recent_fitness)
                            variance = sum((x - mean) ** 2 for x in recent_fitness) / len(
                                recent_fitness
                            )
                            # 简单估算标准差
                            if variance < 0.0001:  # 适应度变化很小
                                convergence_status = "已收敛"
                            elif variance > 0.01:  # 适应度变化较大
                                convergence_status = "发散中"

            # 多样性指数(简单计算)
            # 假设TraderType有10个类型
            diversity_index = (
                min(
                    1.0,
                    len(active_tribes) / 10,
                )
                if active_tribes
                else 0.0
            )
            stats = {
                "total_generations": total_generations,
                "active_tribes": active_tribes,
                "best_overall_fitness": best_fitness,
                "best_tribe": best_tribe,
                "convergence_status": convergence_status,
                "diversity_index": diversity_index,
                "last_update": datetime.now(),
            }
            # 更新缓存
            self._update_cache(cache_key, stats)
            self.logger.debug("获取汇总统计完成")
            return stats
        except RECOVERABLE_EVOLUTION_READ_EXCEPTIONS as e:
            self.logger.error("获取汇总统计失败: %s", e)
            return {
                "total_generations": 0,
                "active_tribes": [],
                "best_overall_fitness": 0.0,
                "best_tribe": "未知",
                "convergence_status": "未知",
                "diversity_index": 0.0,
                "last_update": datetime.now(),
            }

    def _resolve_generation_range(
        self,
        time_range,
        start_generation,
        end_generation,
    ):
        """解析世代范围

        Args:
            time_range: 时间范围
            start_generation: 起始代数
            end_generation: 结束代数

        Returns:
            (起始代数, 结束代数)

        """
        performance_archive = self.evolution_monitor.performance_archive
        # 获取所有可用代数
        all_generations = set()
        for tribe_archive in performance_archive.values():
            all_generations.update(tribe_archive.keys())
        if not all_generations:
            return (0, 0)
        min_gen = min(all_generations)
        max_gen = max(all_generations)
        # 根据时间范围确定默认值
        time_range_value = getattr(time_range, "value", "all")
        if time_range_value == "all":
            default_start = min_gen
            default_end = max_gen
        elif time_range_value == "recent":
            default_start = max(0, max_gen - 9)  # 最近10代
            default_end = max_gen
        elif time_range_value == "latest":
            default_start = max_gen
            default_end = max_gen
        else:
            default_start = min_gen
            default_end = max_gen
        # 使用传入值或默认值
        start = start_generation if start_generation is not None else default_start
        end = end_generation if end_generation is not None else default_end
        # 确保范围有效
        start = max(min_gen, start)
        end = min(max_gen, end)
        return (start, end)

    def _is_cache_valid(self, cache_key: str) -> bool:
        """检查缓存是否有效

        Args:
            cache_key: 缓存键

        Returns:
            缓存是否有效

        """
        if cache_key not in self._cache:
            return False
        cache_data = self._cache[cache_key]
        if not isinstance(cache_data, dict) or "timestamp" not in cache_data:
            return False
        cache_time = cache_data["timestamp"]
        return datetime.now() - cache_time < self._cache_ttl

    def _update_cache(self, cache_key: str, data: Any):
        """更新缓存

        Args:
            cache_key: 缓存键
            data: 要缓存的数据

        """
        self._cache[cache_key] = {
            "data": data,
            "timestamp": datetime.now(),
        }

    def clear_cache(self):
        """清空缓存"""
        self._cache.clear()
        self.logger.info("进化数据适配器缓存已清空")
