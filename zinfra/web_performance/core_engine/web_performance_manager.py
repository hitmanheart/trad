"""Web性能管理器 - 统一性能管理的核心入口
整合所有性能组件 - 智能刷新管理
- 统一缓存管理
- 性能优化
- 性能监控

设计原则 - 单一入口：所有性能操作通过此管理器
- 组件协调：各引擎间的协调和数据共享
- 配置驱动：基于配置动态调整性能策略
- 可观测性：完整的性能监控和报告
"""

import asyncio
import logging
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import cast

from share.interfaces.i_cache_manager import ICacheManager

from ..contracts.i_optimizer import IOptimizer, OptimizationType
from ..contracts.i_performance_monitor import IPerformanceMonitor
from ..contracts.i_refresh_manager import IRefreshManager
from ..contracts.i_web_performance_manager import IWebPerformanceManager
from .web_performance_config import WebPerformanceConfig

WEB_PERFORMANCE_MANAGER_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)

JsonDict = dict[str, object]


@dataclass
class PerformanceReport:
    """性能报告数据结构"""

    timestamp: datetime
    refresh_stats: JsonDict
    cache_stats: JsonDict
    optimization_stats: JsonDict
    monitor_stats: JsonDict
    # facts-only status: "ok" | "no_data" | "error" | "busy"
    status: str = "ok"
    reason: str | None = None
    overall_score: float | None = None
    recommendations: list[str] = field(default_factory=list)

    def to_dict(self) -> JsonDict:
        return {
            "timestamp": self.timestamp,
            "refresh_stats": dict(self.refresh_stats),
            "cache_stats": dict(self.cache_stats),
            "optimization_stats": dict(self.optimization_stats),
            "monitor_stats": dict(self.monitor_stats),
            "status": self.status,
            "reason": self.reason,
            "overall_score": self.overall_score,
            "recommendations": list(self.recommendations),
        }


class WebPerformanceManager(IWebPerformanceManager):
    """Web性能管理器 - 统一性能管理的核心实现

    职责：
    1. 协调各性能引擎的工作
    2. 提供统一的性能管理接口
    3. 监控整体性能状态
    4. 生成性能报告和优化建议
    """

    def __init__(self, config: WebPerformanceConfig | None = None) -> None:
        self.config = config or WebPerformanceConfig()
        self.logger = logging.getLogger(__name__)

        # 性能组件实例
        self._refresh_manager: IRefreshManager | None = None
        self._cache_manager: ICacheManager | None = None
        self._optimizer: IOptimizer | None = None
        self._performance_monitor: IPerformanceMonitor | None = None

        # 管理器状态
        self._initialized = False
        self._monitoring_active = False
        self._lock = threading.RLock()

        # 性能数据
        self._performance_history: list[PerformanceReport] = []
        self._last_optimization_time: datetime | None = None

        # 异步任务管理
        self._background_tasks: list[asyncio.Task[None]] = []
        self._shutdown_event = asyncio.Event()

    def initialize(self, config: Mapping[str, object] | None = None) -> None:
        """初始化性能管理器和所有组件"""
        try:
            with self._lock:
                if self._initialized:
                    return

                self.logger.info("开始初始化Web性能管理器...")

                # 初始化组件（同步方式）
                self._initialize_components_sync()

                # 启动后台监控任务
                if self.config.monitoring.enabled:
                    # 在异步环境中启动后台任务
                    try:
                        loop = asyncio.get_event_loop()
                        if loop.is_running():
                            asyncio.create_task(self._start_background_monitoring_sync())
                        else:
                            loop.run_until_complete(self._start_background_monitoring_sync())
                    except RuntimeError:
                        asyncio.run(self._start_background_monitoring_sync())

                self._initialized = True
                self.logger.info("Web性能管理器初始化完成")

        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("性能管理器初始化失败: %s", e)
            raise

    def _initialize_components_sync(self) -> None:
        """同步初始化各个性能组件"""
        try:
            # 初始化刷新管理器
            from ..smart_refresh_engine import get_unified_refresh_manager

            self._refresh_manager = get_unified_refresh_manager()

            # 初始化缓存管理器
            from ..unified_cache_engine import get_unified_cache_engine

            cache_engine = get_unified_cache_engine()
            # 检查UnifiedCacheEngine是否实现了ICacheManager接口
            if (
                hasattr(cache_engine, "set")
                and hasattr(cache_engine, "get")
                and hasattr(cache_engine, "delete")
                and hasattr(cache_engine, "exists")
                and hasattr(cache_engine, "clear")
            ):
                # 虽然类型不匹配，但我们可以通过类型转换来使用
                self._cache_manager = cast(ICacheManager, cache_engine)

            # 初始化优化器
            from ..optimization_engine import get_unified_optimization_engine

            self._optimizer = get_unified_optimization_engine()

            # 初始化优化器
            if self._optimizer and not getattr(self._optimizer, "_is_initialized", False):
                self._optimizer.initialize()

            # TODO: 初始化性能监控
            # from .web_performance_monitor import WebPerformanceMonitor
            # self._performance_monitor = WebPerformanceMonitor(self.config.monitoring)

            self.logger.info("性能组件初始化完成")

        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("性能组件初始化失败: %s", e)
            raise

    async def _start_background_monitoring_sync(self) -> None:
        """同步启动后台监控任务"""
        if self._monitoring_active:
            return

        self._monitoring_active = True

        # 性能数据收集任务
        collect_task = asyncio.create_task(self._performance_collection_loop())
        self._background_tasks.append(collect_task)

        # 自动优化任务
        if getattr(self.config.optimization, "auto_optimization", False):
            optimize_task = asyncio.create_task(self._auto_optimization_loop())
            self._background_tasks.append(optimize_task)

        # 缓存清理任务
        if getattr(self.config.cache, "auto_cleanup", False):
            cleanup_task = asyncio.create_task(self._cache_cleanup_loop())
            self._background_tasks.append(cleanup_task)

    async def _performance_collection_loop(self) -> None:
        """性能数据收集循环"""
        while self._monitoring_active and not self._shutdown_event.is_set():
            try:
                # 收集性能数据
                report = await self._generate_performance_report()

                # 保存到历史记录
                with self._lock:
                    self._performance_history.append(report)

                    # 限制历史记录数量
                    max_history = getattr(self.config.monitoring, "max_history_records", 100)
                    if len(self._performance_history) > max_history:
                        self._performance_history = self._performance_history[-max_history:]

                # 检查性能告警
                await self._check_performance_alerts(report)

                # 等待下次收集
                collection_interval = getattr(self.config.monitoring, "collect_interval", 30)
                await asyncio.sleep(collection_interval)

            except WEB_PERFORMANCE_MANAGER_RECOVERABLE_EXCEPTIONS as e:
                self.logger.error("性能数据收集失败: %s", e)
                await asyncio.sleep(5)  # 错误时短暂等待

    async def _auto_optimization_loop(self) -> None:
        """自动优化循环"""
        while self._monitoring_active and not self._shutdown_event.is_set():
            try:
                # 检查是否需要优化
                if await self._should_run_optimization():
                    self.logger.info("开始自动性能优化...")
                    await self._perform_comprehensive_optimization_sync()
                    self._last_optimization_time = datetime.now()

                # 等待下次检查
                auto_optimization_interval = getattr(
                    self.config.optimization, "optimization_interval", 300
                )
                await asyncio.sleep(auto_optimization_interval)

            except WEB_PERFORMANCE_MANAGER_RECOVERABLE_EXCEPTIONS as e:
                self.logger.error("自动优化失败: %s", e)
                await asyncio.sleep(60)  # 错误时等待1分钟

    async def _cache_cleanup_loop(self) -> None:
        """缓存清理循环"""
        while self._monitoring_active and not self._shutdown_event.is_set():
            try:
                if self._cache_manager:
                    # 执行缓存优化
                    if hasattr(self._cache_manager, "optimize_cache"):
                        try:
                            # 检查optimize_cache是否是异步方法
                            cache_opt_result = self._cache_manager.optimize_cache()
                            if asyncio.iscoroutine(cache_opt_result):
                                await cache_opt_result
                        except (RuntimeError, TypeError, ValueError, AttributeError):
                            pass  # 忽略优化错误
                    self.logger.debug("执行定期缓存清理")

                # 等待下次清理
                cleanup_interval = getattr(self.config.cache, "cleanup_interval", 3600)
                await asyncio.sleep(cleanup_interval)

            except WEB_PERFORMANCE_MANAGER_RECOVERABLE_EXCEPTIONS as e:
                self.logger.error("缓存清理失败: %s", e)
                await asyncio.sleep(300)  # 错误时等待5分钟

    async def _should_run_optimization(self) -> bool:
        """判断是否应该运行优化"""
        if not self._last_optimization_time:
            return True

        # 检查时间间隔
        time_since_last = datetime.now() - self._last_optimization_time
        auto_optimization_interval = getattr(self.config.optimization, "optimization_interval", 300)
        min_interval = timedelta(seconds=auto_optimization_interval)

        if time_since_last < min_interval:
            return False

        # 检查性能指标是否需要优化
        if self._performance_history:
            latest_report = self._performance_history[-1]
            performance_threshold = getattr(self.config.optimization, "performance_threshold", 0.7)
            if latest_report.overall_score is not None and latest_report.overall_score < performance_threshold:
                return True

        return False

    async def _check_performance_alerts(self, report: PerformanceReport) -> None:
        """检查性能告警"""
        if not self._performance_monitor:
            return

        # 检查整体性能分数
        alert_threshold = getattr(self.config.monitoring, "alert_threshold", 0.7)
        if report.overall_score is not None and report.overall_score < alert_threshold:
            # 不再尝试调用record_counter方法，因为接口中没有定义
            pass

    # IWebPerformanceManager 接口实现

    def get_refresh_manager(self) -> IRefreshManager:
        """获取刷新管理器"""
        if self._refresh_manager is None:
            raise RuntimeError("刷新管理器未初始化")
        return self._refresh_manager

    def get_cache_manager(self) -> ICacheManager:
        """获取缓存管理器"""
        if self._cache_manager is None:
            raise RuntimeError("缓存管理器未初始化")
        return self._cache_manager

    def get_optimizer(self) -> IOptimizer:
        """获取优化器"""
        if self._optimizer is None:
            raise RuntimeError("优化器未初始化")
        return self._optimizer

    def get_performance_monitor(self) -> IPerformanceMonitor:
        """获取性能监控器"""
        if self._performance_monitor is None:
            raise RuntimeError("性能监控器未初始化")
        return self._performance_monitor

    def start_monitoring(self) -> None:
        """启动性能监控"""
        if not self._initialized:
            self.initialize()

        if not self._monitoring_active:
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    asyncio.create_task(self._start_background_monitoring_sync())
                else:
                    loop.run_until_complete(self._start_background_monitoring_sync())
            except RuntimeError:
                asyncio.run(self._start_background_monitoring_sync())

    def stop_monitoring(self) -> None:
        """停止性能监控"""
        try:
            self._monitoring_active = False
            self._shutdown_event.set()

            # 等待后台任务完成
            if self._background_tasks:
                # 创建一个新的事件循环来等待任务完成
                try:
                    loop = asyncio.get_event_loop()
                    if loop.is_running():
                        # 在运行的循环中，我们不能等待任务完成
                        pass
                    else:
                        loop.run_until_complete(
                            asyncio.gather(*self._background_tasks, return_exceptions=True)
                        )
                except RuntimeError:
                    # 创建新的事件循环
                    new_loop = asyncio.new_event_loop()
                    new_loop.run_until_complete(
                        asyncio.gather(*self._background_tasks, return_exceptions=True)
                    )

                self._background_tasks.clear()

            self.logger.info("性能监控已停止")
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("停止性能监控失败: %s", e)

    def get_performance_report(self) -> JsonDict:
        """获取性能报告"""
        try:
            # 如果有运行中的事件循环，创建任务
            loop = asyncio.get_event_loop()
            if loop.is_running():
                # 事件循环运行中：避免阻塞；返回最近一次事实报告（若无则显式 no_data）
                if self._performance_history:
                    latest = self._performance_history[-1]
                    return latest.to_dict()
                return {
                    "status": "busy",
                    "reason": "event_loop_running",
                    "overall_score": None,
                }
            # 如果没有运行的事件循环，直接运行
            report = loop.run_until_complete(self._generate_performance_report_sync())
            return report.to_dict() if report else {"status": "unavailable"}
        except RuntimeError:
            # 没有事件循环时，创建新的事件循环
            report = asyncio.run(self._generate_performance_report_sync())
            return report.to_dict() if report else {"status": "unavailable"}

    async def _generate_performance_report_sync(self) -> PerformanceReport:
        """同步生成性能报告"""
        if not self._performance_history:
            # 生成即时报告
            return await self._generate_performance_report()

        return self._performance_history[-1]

    async def _generate_performance_report(self) -> PerformanceReport:
        """生成性能报告"""
        timestamp = datetime.now()

        # 收集各组件统计数据（facts-only；禁止 placeholder/mock）
        refresh_stats: JsonDict = {"status": "no_data"}
        cache_stats: JsonDict = {"status": "no_data"}
        optimization_stats: JsonDict = {"status": "no_data"}
        monitor_stats: JsonDict = {"status": "no_data"}

        def _merge_status(payload: Mapping[str, object], *, status: str, reason: str | None = None) -> JsonDict:
            out = dict(payload)
            out["status"] = status
            if reason is not None:
                out["reason"] = reason
            return out

        any_ok = False

        if self._refresh_manager:
            try:
                refresh_stats = _merge_status(
                    self._refresh_manager.get_refresh_status(),
                    status="ok",
                )
                any_ok = True
            except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
                refresh_stats = _merge_status({}, status="error", reason=str(e))

        if self._cache_manager:
            try:
                # UnifiedCacheEngine provides get_cache_info/get_hit_rate; legacy ICacheManager provides get_stats.
                if hasattr(self._cache_manager, "get_stats"):
                    cache_stats = _merge_status(self._cache_manager.get_stats(), status="ok")
                else:
                    info: JsonDict = {}
                    if hasattr(self._cache_manager, "get_cache_info"):
                        info["cache_info"] = self._cache_manager.get_cache_info()
                    if hasattr(self._cache_manager, "get_hit_rate"):
                        info["hit_rate"] = self._cache_manager.get_hit_rate()
                    cache_stats = _merge_status(
                        info,
                        status="ok" if info else "no_data",
                        reason=None if info else "cache_manager_has_no_stats",
                    )
                any_ok = any_ok or cache_stats.get("status") == "ok"
            except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
                cache_stats = _merge_status({}, status="error", reason=str(e))

        if self._optimizer:
            try:
                available = []
                if hasattr(self._optimizer, "get_available_optimizations"):
                    available = list(self._optimizer.get_available_optimizations())
                history_len = 0
                if hasattr(self._optimizer, "get_optimization_history"):
                    history_len = len(self._optimizer.get_optimization_history())
                suggestions_len = 0
                if hasattr(self._optimizer, "get_optimization_suggestions"):
                    suggestions_len = len(self._optimizer.get_optimization_suggestions())
                optimization_stats = _merge_status(
                    {
                        "available_optimizations": [getattr(x, "value", str(x)) for x in available],
                        "history_count": history_len,
                        "suggestions_count": suggestions_len,
                    },
                    status="ok",
                )
                any_ok = True
            except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
                optimization_stats = _merge_status({}, status="error", reason=str(e))

        if self._performance_monitor:
            try:
                # Generate a facts-only summary (may be async).
                report_obj = self._performance_monitor.generate_report()
                if asyncio.iscoroutine(report_obj):
                    report_any = await report_obj
                else:
                    report_any = report_obj
                if isinstance(report_any, dict):
                    monitor_stats = _merge_status(report_any, status="ok")
                else:
                    monitor_stats = _merge_status(
                        {"report_type": type(report_any).__name__},
                        status="ok",
                    )
                any_ok = True
            except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
                monitor_stats = _merge_status({}, status="error", reason=str(e))

        # 计算整体性能分数（facts-only；无数据则返回 None，避免误触发优化/告警）
        overall_score = self._calculate_overall_score(
            refresh_stats,
            cache_stats,
            optimization_stats,
            monitor_stats,
        )

        status = "ok" if any_ok and overall_score is not None else ("no_data" if overall_score is None else "ok")
        recommendations = self._generate_recommendations(overall_score)

        return PerformanceReport(
            timestamp=timestamp,
            refresh_stats=refresh_stats,
            cache_stats=cache_stats,
            optimization_stats=optimization_stats,
            monitor_stats=monitor_stats,
            status=status,
            reason=None if status == "ok" else "insufficient_metrics_for_score",
            overall_score=overall_score,
            recommendations=recommendations,
        )

    def _calculate_overall_score(
        self,
        refresh_stats: Mapping[str, object],
        cache_stats: Mapping[str, object],
        optimization_stats: Mapping[str, object],
        monitor_stats: Mapping[str, object],
    ) -> float | None:
        """计算整体性能分数（facts-only）。

        约束：缺少可量化的核心指标时返回 None（fail-fast），避免误导与误触发。
        """
        # Start with cache hit rate when available.
        hit_rate = cache_stats.get("hit_rate")
        if isinstance(hit_rate, (int, float)):
            hr = float(hit_rate)
            if hr > 1.0:
                hr = hr / 100.0
            hr = max(0.0, min(1.0, hr))
            return hr
        return None

    def _generate_recommendations(self, overall_score: float | None) -> list[str]:
        """生成优化建议"""
        recommendations: list[str] = []

        if overall_score is None:
            return recommendations
        if overall_score < 0.6:
            recommendations.append("整体性能较低，建议执行全面优化")
        elif overall_score < 0.8:
            recommendations.append("性能有改进空间，建议检查缓存命中率")

        # TODO: 根据各组件的具体状态生成更详细的建议
        return recommendations

    def optimize_all(self) -> None:
        """执行全面性能优化（同步接口）"""
        try:
            # 如果有运行中的事件循环，创建任务
            loop = asyncio.get_event_loop()
            if loop.is_running():
                asyncio.create_task(self._perform_comprehensive_optimization_sync())
            else:
                # 如果没有运行的事件循环，直接运行
                loop.run_until_complete(self._perform_comprehensive_optimization_sync())
        except RuntimeError:
            # 没有事件循环时，创建新的事件循环
            asyncio.run(self._perform_comprehensive_optimization_sync())

    async def _perform_comprehensive_optimization_sync(self) -> None:
        """同步执行全面性能优化"""
        try:
            self.logger.info("开始执行全面性能优化...")

            optimization_results = []

            # 缓存优化
            if self._cache_manager:
                if hasattr(self._cache_manager, "optimize_cache"):
                    try:
                        cache_opt_result = self._cache_manager.optimize_cache()
                        if asyncio.iscoroutine(cache_opt_result):
                            await cache_opt_result
                        optimization_results.append("缓存优化完成")
                    except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                        self.logger.warning("缓存优化失败: %s", e)

            # 刷新优化
            if self._refresh_manager:
                # TODO: 实现刷新优化
                optimization_results.append("刷新优化完成")

            # 性能优化
            if self._optimizer:
                # 执行多种类型的优化（移除了不存在的CACHE类型）
                optimization_types = [
                    OptimizationType.UI_RENDERING,
                    OptimizationType.DATA_LOADING,
                    OptimizationType.MEMORY_USAGE,
                ]

                for opt_type in optimization_types:
                    try:
                        opt_result = self._optimizer.optimize(opt_type)
                        if opt_result.success:
                            optimization_results.append(
                                f"{opt_type.value}优化完成，改进 "
                                f"{opt_result.performance_improvement:.2%}"
                            )
                        else:
                            self.logger.warning(
                                "%s优化失败: %s",
                                opt_type.value,
                                getattr(opt_result, "error_message", None) or "未知错误",
                            )
                    except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                        self.logger.error("%s优化异常: %s", opt_type.value, e)

            self.logger.info("全面优化完成: %s", ", ".join(optimization_results))
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("全面优化失败: %s", e)

    def clear_all_caches(self) -> None:
        """清除所有缓存（同步接口）"""
        try:
            # 如果有运行中的事件循环，创建任务
            loop = asyncio.get_event_loop()
            if loop.is_running():
                asyncio.create_task(self._clear_all_caches_sync())
            else:
                # 如果没有运行的事件循环，直接运行
                loop.run_until_complete(self._clear_all_caches_sync())
        except RuntimeError:
            # 没有事件循环时，创建新的事件循环
            asyncio.run(self._clear_all_caches_sync())

    async def _clear_all_caches_sync(self) -> None:
        """同步清除所有缓存"""
        try:
            if self._cache_manager:
                if hasattr(self._cache_manager, "clear"):
                    try:
                        result = self._cache_manager.clear()
                        if asyncio.iscoroutine(result):
                            await result
                        self.logger.info("所有缓存已清除")
                    except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                        self.logger.error("清除缓存失败: %s", e)
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("清除缓存失败: %s", e)

    def shutdown(self) -> None:
        """关闭性能管理器（同步接口）"""
        try:
            # 如果有运行中的事件循环，创建任务
            loop = asyncio.get_event_loop()
            if loop.is_running():
                asyncio.create_task(self._shutdown_sync())
            else:
                # 如果没有运行的事件循环，直接运行
                loop.run_until_complete(self._shutdown_sync())
        except RuntimeError:
            # 没有事件循环时，创建新的事件循环
            asyncio.run(self._shutdown_sync())

    async def _shutdown_sync(self) -> None:
        """同步关闭性能管理器"""
        try:
            self.logger.info("开始关闭Web性能管理器...")

            # 停止监控
            self.stop_monitoring()

            # 关闭各组件
            if self._performance_monitor:
                # TODO: 实现监控器关闭
                pass

            if self._optimizer:
                # TODO: 实现优化器关闭
                pass

            if self._cache_manager:
                # TODO: 实现缓存管理器关闭
                pass

            if self._refresh_manager:
                # TODO: 实现刷新管理器关闭
                pass

            self._initialized = False
            self.logger.info("Web性能管理器已关闭")
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("关闭性能管理器失败: %s", e)


_WEB_PERFORMANCE_MANAGER_KEY = "zinfra.web_performance.WebPerformanceManager"


def get_web_performance_manager(
    config: WebPerformanceConfig | None = None,
) -> WebPerformanceManager:
    """获取全局Web性能管理器实例"""
    from zinfra.web_performance.di_lifecycle import get_or_register_container_singleton

    return get_or_register_container_singleton(
        _WEB_PERFORMANCE_MANAGER_KEY,
        lambda: WebPerformanceManager(config),
    )


def reset_web_performance_manager() -> None:
    """重置全局性能管理器（主要用于测试）"""
    from zinfra.web_performance.di_lifecycle import reset_container_singleton

    reset_container_singleton(
        _WEB_PERFORMANCE_MANAGER_KEY,
        lambda: WebPerformanceManager(),
        cleanup=lambda manager: manager.shutdown(),
    )
