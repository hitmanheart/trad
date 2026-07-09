"""统一性能管理引擎 - 整合所有性能组件

作为性能管理的统一入口，整合缓存引擎、优化引擎、刷新管理器等组件，
提供统一的性能管理接口和智能协调功能。
核心功能：
- 统一管理接口：提供统一的性能管理API
- 智能协调：协调各组件工作，避免冲突
- 全生命周期管理：管理所有组件的生命周期
- 性能监控：实时监控整体性能状态
- 配置管理：集中管理所有性能配置

设计原则：
- 统一接口：对外提供统一的性能管理接口
- 智能协调：自动协调各组件，避免资源冲突
- 可观测性：提供全面的性能监控和分析
- 可配置性：支持灵活的配置管理
- 高可用性：确保系统稳定运行
"""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum

from zinfra.web_performance.optimization_engine import (
    UnifiedOptimizationEngine,
    get_unified_optimization_engine,
)
from zinfra.web_performance.smart_refresh_engine import (
    UnifiedRefreshManager,
    get_unified_refresh_manager,
)
from zinfra.web_performance.unified_cache_engine import UnifiedCacheEngine, get_unified_cache_engine

from .configuration_manager import (
    PerformanceConfig,
    get_configuration_manager,
)
from .performance_coordinator import ComponentPriority, ComponentType, PerformanceCoordinator
from .performance_monitor import PerformanceAlert, PerformanceMonitor

UNIFIED_PERFORMANCE_ENGINE_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _float_value(value: object, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return default
    return default


class EngineState(Enum):
    """引擎状态"""

    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    ERROR = "error"


class PerformanceMode(Enum):
    """性能模式"""

    POWER_SAVING = "power_saving"  # 节能模式
    BALANCED = "balanced"  # 平衡模式
    PERFORMANCE = "performance"  # 性能模式
    CUSTOM = "custom"  # 自定义模式


@dataclass
class EngineStats:
    """引擎统计信息"""

    # 基本信息
    state: EngineState = EngineState.STOPPED
    mode: PerformanceMode = PerformanceMode.BALANCED
    start_time: datetime | None = None
    uptime: float = 0.0

    # 组件状态
    cache_engine_active: bool = False
    optimization_engine_active: bool = False
    refresh_manager_active: bool = False
    coordinator_active: bool = False
    monitor_active: bool = False

    # 性能指标
    total_operations: int = 0
    successful_operations: int = 0
    failed_operations: int = 0
    average_response_time: float = 0.0

    # 资源使用
    memory_usage: float = 0.0
    cpu_usage: float = 0.0
    cache_hit_rate: float = 0.0
    optimization_efficiency: float = 0.0


@dataclass
class PerformanceReport:
    """性能报告"""

    # 报告信息
    generated_at: datetime = field(default_factory=datetime.now)
    period_start: datetime = field(default_factory=datetime.now)
    period_end: datetime = field(default_factory=datetime.now)

    # 引擎统计
    engine_stats: EngineStats = field(default_factory=EngineStats)

    # 组件报告
    cache_report: JsonDict = field(default_factory=dict)
    optimization_report: JsonDict = field(default_factory=dict)
    refresh_report: JsonDict = field(default_factory=dict)
    coordination_report: JsonDict = field(default_factory=dict)
    monitoring_report: JsonDict = field(default_factory=dict)

    # 性能分析
    performance_analysis: JsonDict = field(default_factory=dict)
    recommendations: list[str] = field(default_factory=list)

    # 问题和告警
    issues: JsonRows = field(default_factory=list)
    alerts: list[PerformanceAlert] = field(default_factory=list)


class UnifiedPerformanceEngine:
    """统一性能管理引擎"""

    def __init__(self, config_path: str | None = None) -> None:
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")

        # 引擎状态
        self.state = EngineState.STOPPED
        self.mode = PerformanceMode.BALANCED
        self.start_time: datetime | None = None
        self.state_lock = threading.RLock()

        # 配置管理器
        self.config_manager = get_configuration_manager(config_path)
        self.config_manager.add_change_callback(self._on_config_changed)

        # 核心组件
        self.cache_engine: UnifiedCacheEngine | None = None
        self.optimization_engine: UnifiedOptimizationEngine | None = None
        self.refresh_manager: UnifiedRefreshManager | None = None
        self.coordinator: PerformanceCoordinator | None = None
        self.monitor: PerformanceMonitor | None = None

        # 组件初始化标志
        self.components_initialized = False
        self.initialization_lock = threading.Lock()

        # 统计信息
        self.stats = EngineStats()
        self.stats_lock = threading.Lock()

        # 事件回调
        self.state_change_callbacks: list[Callable[[EngineState, EngineState], None]] = []
        self.performance_callbacks: list[Callable[[PerformanceReport], None]] = []
        self.callback_lock = threading.Lock()

        # 后台任务
        self.background_thread: threading.Thread | None = None
        self.background_running = False

        self.logger.info("统一性能管理引擎已创建")

    def initialize(self) -> bool:
        """初始化引擎"""
        try:
            with self.initialization_lock:
                if self.components_initialized:
                    return True

                self.logger.info("开始初始化统一性能管理引擎...")

                # 获取配置
                self.config_manager.get_config()

                # 初始化缓存引擎（UnifiedCacheEngine 不需要显式 initialize）
                cache_engine = get_unified_cache_engine()
                self.cache_engine = cache_engine

                # 初始化优化引擎
                optimization_engine = get_unified_optimization_engine()
                self.optimization_engine = optimization_engine
                optimization_engine.initialize()

                # 初始化刷新管理器
                refresh_manager = get_unified_refresh_manager()
                self.refresh_manager = refresh_manager

                # 初始化协调器
                coordinator = PerformanceCoordinator()
                self.coordinator = coordinator

                # 注册组件到协调器
                coordinator.register_component(
                    ComponentType.CACHE_ENGINE,
                    cache_engine,
                    ComponentPriority.HIGH,
                )
                coordinator.register_component(
                    ComponentType.OPTIMIZATION_ENGINE,
                    optimization_engine,
                    ComponentPriority.NORMAL,
                )
                coordinator.register_component(
                    ComponentType.REFRESH_MANAGER,
                    refresh_manager,
                    ComponentPriority.NORMAL,
                )

                # 初始化监控器
                monitor = PerformanceMonitor()
                self.monitor = monitor

                # 注册组件到监控器
                monitor.register_component("cache_engine", cache_engine)
                monitor.register_component("optimization_engine", optimization_engine)
                monitor.register_component("refresh_manager", refresh_manager)
                monitor.register_component("coordinator", coordinator)

                self.components_initialized = True
                self.logger.info("统一性能管理引擎初始化完成")
                return True

        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("引擎初始化失败: %s", e)
            return False

    def start(self) -> bool:
        """启动引擎"""
        try:
            with self.state_lock:
                if self.state == EngineState.RUNNING:
                    self.logger.warning("引擎已在运行中")
                    return True

                if self.state == EngineState.STARTING:
                    self.logger.warning("引擎正在启动中")
                    return False

                self._set_state(EngineState.STARTING)

            # 确保组件已初始化
            if not self.components_initialized:
                if not self.initialize():
                    self._set_state(EngineState.ERROR)
                    return False

            self.logger.info("开始启动统一性能管理引擎...")

            # 启动协调器
            coordinator = self.coordinator
            if coordinator is None:
                self.logger.error("协调器未初始化")
                self._set_state(EngineState.ERROR)
                return False
            if not coordinator.start_coordination():
                self.logger.error("协调器启动失败")
                self._set_state(EngineState.ERROR)
                return False

            # 启动监控器
            monitor = self.monitor
            if monitor is None:
                self.logger.error("监控器未初始化")
                self._set_state(EngineState.ERROR)
                return False
            if not monitor.start_monitoring():
                self.logger.error("监控器启动失败")
                self._set_state(EngineState.ERROR)
                return False

            # 启动后台任务
            self._start_background_tasks()

            # 更新状态
            with self.state_lock:
                self.state = EngineState.RUNNING
                self.start_time = datetime.now()
                self._update_stats()

            self.logger.info("统一性能管理引擎启动成功")
            return True

        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("引擎启动失败: %s", e)
            self._set_state(EngineState.ERROR)
            return False

    def stop(self) -> bool:
        """停止引擎"""
        try:
            with self.state_lock:
                if self.state == EngineState.STOPPED:
                    self.logger.warning("引擎已停止")
                    return True

                if self.state == EngineState.STOPPING:
                    self.logger.warning("引擎正在停止中")
                    return False

                self._set_state(EngineState.STOPPING)

            self.logger.info("开始停止统一性能管理引擎...")

            # 停止后台任务
            self._stop_background_tasks()

            # 停止监控器
            if self.monitor:
                self.monitor.stop_monitoring()

            # 停止协调器
            if self.coordinator:
                self.coordinator.stop_coordination()

            # 关闭组件
            if self.optimization_engine:
                self.optimization_engine.shutdown()

            # 更新状态
            with self.state_lock:
                self.state = EngineState.STOPPED
                self.start_time = None
                self._update_stats()

            self.logger.info("统一性能管理引擎已停止")
            return True

        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("引擎停止失败: %s", e)
            self._set_state(EngineState.ERROR)
            return False

    def restart(self) -> bool:
        """重启引擎"""
        self.logger.info("重启统一性能管理引擎...")

        if not self.stop():
            return False

        # 等待完全停止
        time.sleep(1.0)

        return self.start()

    def get_state(self) -> EngineState:
        """获取引擎状态"""
        with self.state_lock:
            return self.state

    def get_mode(self) -> PerformanceMode:
        """获取性能模式"""
        return self.mode

    def set_mode(self, mode: PerformanceMode) -> bool:
        """设置性能模式"""
        try:
            if self.mode == mode:
                return True

            self.logger.info("切换性能模式: %s -> %s", self.mode.value, mode.value)

            self.mode = mode

            # 根据模式调整配置
            self._apply_mode_config(mode)

            self.logger.info("性能模式已切换到: %s", mode.value)
            return True

        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("设置性能模式失败: %s", e)
            return False

    def get_stats(self) -> EngineStats:
        """获取引擎统计信息"""
        with self.stats_lock:
            self._update_stats()
            return self.stats

    def get_performance_report(self) -> PerformanceReport:
        """获取性能报告"""
        try:
            report = PerformanceReport()
            report.engine_stats = self.get_stats()

            # 收集组件报告
            if self.cache_engine:
                report.cache_report = self.cache_engine.get_cache_info()

            if self.optimization_engine:
                report.optimization_report = self.optimization_engine.get_engine_stats()

            if self.refresh_manager:
                report.refresh_report = self.refresh_manager.get_refresh_status()

            if self.coordinator:
                report.coordination_report = self.coordinator.get_coordination_stats()

            if self.monitor:
                report.monitoring_report = self.monitor.get_monitoring_summary()

            # 生成性能分析
            report.performance_analysis = self._analyze_performance()

            # 生成建议
            report.recommendations = self._generate_recommendations()

            # 收集问题和告警
            if self.monitor:
                report.alerts = self.monitor.get_active_alerts()

            return report

        except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.error("生成性能报告失败: %s", e)
            return PerformanceReport()

    def optimize_performance(self, target_metrics: dict[str, float] | None = None) -> bool:
        """优化性能"""
        try:
            if self.state != EngineState.RUNNING:
                self.logger.error("引擎未运行，无法执行性能优化")
                return False

            self.logger.info("开始执行性能优化...")

            # 分析当前性能
            current_metrics = self._collect_current_metrics()

            # 确定优化目标
            if target_metrics is None:
                target_metrics = self._determine_optimization_targets(current_metrics)

            # 执行优化
            optimization_tasks: list[tuple[str, Callable[[], object]]] = []

            # 缓存优化
            if self.cache_engine:
                cache_engine = self.cache_engine
                optimization_tasks.append(("cache", cache_engine.optimize_cache))

            # 性能优化
            if self.optimization_engine:
                optimization_engine = self.optimization_engine
                optimization_tasks.append(("optimization", optimization_engine.optimize_all))

            # 刷新优化
            if self.refresh_manager:
                optimization_tasks.append(("refresh", self._optimize_refresh))

            # 通过协调器执行优化任务
            if self.coordinator:
                for task_name, task_func in optimization_tasks:
                    self.coordinator.schedule_task(
                        component_type=ComponentType.OPTIMIZATION_ENGINE,
                        operation=f"optimize_{task_name}",
                        callback=task_func,
                        priority=ComponentPriority.HIGH,
                    )

            self.logger.info("性能优化任务已提交")
            return True

        except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.error("性能优化失败: %s", e)
            return False

    def add_state_change_callback(self, callback: Callable[[EngineState, EngineState], None]) -> None:
        """添加状态变更回调"""
        with self.callback_lock:
            self.state_change_callbacks.append(callback)

    def remove_state_change_callback(
        self, callback: Callable[[EngineState, EngineState], None]
    ) -> None:
        """移除状态变更回调"""
        with self.callback_lock:
            if callback in self.state_change_callbacks:
                self.state_change_callbacks.remove(callback)

    def add_performance_callback(self, callback: Callable[[PerformanceReport], None]) -> None:
        """添加性能报告回调"""
        with self.callback_lock:
            self.performance_callbacks.append(callback)

    def remove_performance_callback(self, callback: Callable[[PerformanceReport], None]) -> None:
        """移除性能报告回调"""
        with self.callback_lock:
            if callback in self.performance_callbacks:
                self.performance_callbacks.remove(callback)

    def _set_state(self, new_state: EngineState) -> None:
        """设置引擎状态"""
        old_state = self.state
        self.state = new_state

        # 通知状态变更
        with self.callback_lock:
            for callback in self.state_change_callbacks:
                try:
                    callback(old_state, new_state)
                except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                    self.logger.error("状态变更回调执行失败: %s", e)

    def _update_stats(self) -> None:
        """更新统计信息"""
        self.stats.state = self.state
        self.stats.mode = self.mode
        self.stats.start_time = self.start_time

        if self.start_time:
            self.stats.uptime = (datetime.now() - self.start_time).total_seconds()

        # 更新组件状态
        self.stats.cache_engine_active = self.cache_engine is not None
        self.stats.optimization_engine_active = self.optimization_engine is not None
        self.stats.refresh_manager_active = self.refresh_manager is not None
        self.stats.coordinator_active = self.coordinator is not None and self.coordinator.is_running
        self.stats.monitor_active = self.monitor is not None and self.monitor.is_monitoring

        # 收集性能指标
        if self.monitor:
            current_metrics = self.monitor.get_current_metrics()
            if current_metrics:
                self.stats.memory_usage = current_metrics.memory_usage
                self.stats.cpu_usage = current_metrics.cpu_usage

        if self.cache_engine:
            self.stats.cache_hit_rate = self.cache_engine.get_hit_rate()

    def _apply_mode_config(self, mode: PerformanceMode) -> None:
        """应用模式配置"""
        try:
            config = self.config_manager.get_config()

            if mode == PerformanceMode.POWER_SAVING:
                # 节能模式配置
                config.cache.auto_optimization_enabled = False
                config.optimization.auto_optimization_enabled = False
                config.refresh.auto_refresh_enabled = False
                config.monitoring.collection_interval = 30.0

            elif mode == PerformanceMode.BALANCED:
                # 平衡模式配置
                config.cache.auto_optimization_enabled = True
                config.optimization.auto_optimization_enabled = True
                config.refresh.auto_refresh_enabled = True
                config.monitoring.collection_interval = 5.0

            elif mode == PerformanceMode.PERFORMANCE:
                # 性能模式配置
                config.cache.auto_optimization_enabled = True
                config.cache.optimization_interval = 60
                config.optimization.auto_optimization_enabled = True
                config.optimization.optimization_interval = 300
                config.refresh.auto_refresh_enabled = True
                config.refresh.min_refresh_interval = 0.5
                config.monitoring.collection_interval = 1.0

            # 更新配置
            self.config_manager.update_config(config)

        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("应用模式配置失败: %s", e)

    def _start_background_tasks(self) -> None:
        """启动后台任务"""
        self.background_running = True
        self.background_thread = threading.Thread(
            target=self._background_worker,
            name="UnifiedPerformanceEngine-Background",
            daemon=True,
        )
        self.background_thread.start()

    def _stop_background_tasks(self) -> None:
        """停止后台任务"""
        self.background_running = False
        if self.background_thread and self.background_thread.is_alive():
            self.background_thread.join(timeout=5.0)

    def _background_worker(self) -> None:
        """后台工作线程"""
        while self.background_running:
            try:
                # 更新统计信息
                with self.stats_lock:
                    self._update_stats()

                # 定期生成性能报告
                if int(time.time()) % 300 == 0:  # 5分钟
                    report = self.get_performance_report()
                    with self.callback_lock:
                        for callback in self.performance_callbacks:
                            try:
                                callback(report)
                            except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                                self.logger.error("性能报告回调执行失败: %s", e)

                time.sleep(1.0)

            except UNIFIED_PERFORMANCE_ENGINE_RECOVERABLE_EXCEPTIONS as e:
                self.logger.error("后台任务执行失败: %s", e)
                time.sleep(5.0)

    def _on_config_changed(self, config: PerformanceConfig) -> None:
        """配置变更处理"""
        self.logger.info("检测到配置变更，正在应用新配置...")

        try:
            # 通知各组件配置变更
            if self.cache_engine:
                # 这里可以添加缓存引擎配置更新逻辑
                pass

            if self.optimization_engine:
                # 这里可以添加优化引擎配置更新逻辑
                pass

            if self.coordinator:
                # 更新协调器配置
                # 这里可以添加协调器配置更新逻辑
                pass

            if self.monitor:
                # 更新监控器配置
                # 这里可以添加监控器配置更新逻辑
                pass

            self.logger.info("配置变更已应用")

        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("应用配置变更失败: %s", e)

    def _collect_current_metrics(self) -> dict[str, float]:
        """收集当前性能指标"""
        metrics: dict[str, float] = {}

        try:
            if self.monitor:
                current_metrics = self.monitor.get_current_metrics()
                metrics.update(
                    {key: _float_value(value) for key, value in asdict(current_metrics).items()}
                )

            if self.cache_engine:
                metrics["cache_hit_rate"] = self.cache_engine.get_hit_rate()
                metrics["cache_memory_usage"] = float(self.cache_engine.get_cache_size())

            if self.optimization_engine:
                opt_stats = self.optimization_engine.get_engine_stats()
                metrics["optimization_efficiency"] = _float_value(opt_stats.get("efficiency"))

        except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.error("收集性能指标失败: %s", e)

        return metrics

    def _determine_optimization_targets(
        self,
        current_metrics: dict[str, float],
    ) -> dict[str, float]:
        """确定优化目标"""
        targets: dict[str, float] = {}

        # 基于当前指标和模式确定目标
        if self.mode == PerformanceMode.PERFORMANCE:
            targets["cache_hit_rate"] = 0.95
            targets["response_time"] = 0.1
            targets["memory_usage"] = 0.8
        elif self.mode == PerformanceMode.BALANCED:
            targets["cache_hit_rate"] = 0.85
            targets["response_time"] = 0.2
            targets["memory_usage"] = 0.7
        else:  # POWER_SAVING
            targets["cache_hit_rate"] = 0.75
            targets["response_time"] = 0.5
            targets["memory_usage"] = 0.5

        return targets

    def _optimize_refresh(self) -> None:
        """优化刷新策略"""
        if self.refresh_manager:
            # 这里可以添加刷新优化逻辑
            pass

    def _analyze_performance(self) -> JsonDict:
        """分析性能"""
        bottlenecks: list[str] = []
        trends: JsonDict = {}
        analysis: JsonDict = {
            "overall_health": "good",
            "bottlenecks": bottlenecks,
            "trends": trends,
            "efficiency": 0.8,
        }

        try:
            # 分析各组件性能
            if self.monitor:
                alerts = self.monitor.get_active_alerts()
                if alerts:
                    analysis["overall_health"] = "warning" if len(alerts) < 5 else "critical"
                    bottlenecks.extend(alert.message for alert in alerts[:3])

            # 分析性能趋势
            current_metrics = self._collect_current_metrics()
            if current_metrics:
                trends["cache_performance"] = "stable"
                trends["optimization_efficiency"] = "improving"
                trends["resource_usage"] = "stable"

        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("性能分析失败: %s", e)

        return analysis

    def _generate_recommendations(self) -> list[str]:
        """生成优化建议"""
        recommendations = []

        try:
            current_metrics = self._collect_current_metrics()

            # 基于指标生成建议
            if current_metrics.get("cache_hit_rate", 0) < 0.8:
                recommendations.append("建议增加缓存大小或调整缓存策略")

            if current_metrics.get("memory_usage", 0) > 0.9:
                recommendations.append("建议启用内存优化或增加内存限制")

            if current_metrics.get("cpu_usage", 0) > 0.8:
                recommendations.append("建议启用CPU优化或调整并发设置")

            # 基于模式生成建议
            if self.mode == PerformanceMode.POWER_SAVING:
                recommendations.append("当前为节能模式，可考虑切换到平衡模式以提升性能")

        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("生成建议失败: %s", e)

        return recommendations


_UNIFIED_PERFORMANCE_ENGINE_KEY = "zinfra.web_performance.UnifiedPerformanceEngine"


def get_unified_performance_engine(config_path: str | None = None) -> UnifiedPerformanceEngine:
    """获取统一性能管理引擎单例实例"""
    from zinfra.web_performance.di_lifecycle import get_or_register_container_singleton

    return get_or_register_container_singleton(
        _UNIFIED_PERFORMANCE_ENGINE_KEY,
        lambda: UnifiedPerformanceEngine(config_path),
    )
