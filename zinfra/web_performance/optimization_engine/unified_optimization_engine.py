"""Unified optimization engine

Integrates all optimization functions, providing a unified optimization interface."""

import functools
import importlib
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol, TypeVar, cast

import streamlit as st

from zinfra.base.audit import audit_logger
from zinfra.logging import get_logger
from zinfra.web_performance.contracts.i_optimizer import (
    IOptimizer,
    OptimizationResult,
    OptimizationType,
)

from .optimization_scheduler import (
    OptimizationScheduler,
    OptimizationTask,
    ScheduleMode,
    TaskPriority,
)
from .optimization_strategy_manager import (
    OptimizationLevel,
    OptimizationStrategyManager,
    PerformanceMetrics,
)
from .performance_analyzer import PerformanceAnalyzer, PerformanceIssue

# 类型变量
T = TypeVar("T")
R = TypeVar("R")
JsonDict = dict[str, object]


class _VirtualMemoryLike(Protocol):
    percent: float


class _PsutilLike(Protocol):
    def cpu_percent(self, interval: float | None = None) -> float: ...

    def virtual_memory(self) -> _VirtualMemoryLike: ...


OPTIMIZATION_ENGINE_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


def _mapping_or_empty(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


def _recommendations_from(value: object) -> list[str]:
    recommendations = getattr(value, "recommendations", ())
    if not isinstance(recommendations, Sequence) or isinstance(recommendations, str):
        return []
    return [item for item in recommendations if isinstance(item, str)]


@dataclass
class OptimizationSession:
    """优化会话"""

    session_id: str
    start_time: float
    end_time: float | None = None
    optimization_types: set[OptimizationType] = field(default_factory=set)
    optimization_level: OptimizationLevel = OptimizationLevel.BALANCED

    # 结果统计
    total_optimizations: int = 0
    successful_optimizations: int = 0
    failed_optimizations: int = 0
    total_improvement: float = 0.0

    # 任务ID列表
    task_ids: list[str] = field(default_factory=list)

    # 元数据
    metadata: JsonDict = field(default_factory=dict)


@dataclass
class OptimizationReport:
    """优化报告"""

    session_id: str
    timestamp: float
    duration: float

    # 性能改进
    performance_before: PerformanceMetrics
    performance_after: PerformanceMetrics
    improvement_percentage: float

    # 优化详情
    optimizations_performed: list[OptimizationResult]
    issues_resolved: list[PerformanceIssue]

    # 建议
    recommendations: list[str]

    # 元数据
    metadata: JsonDict = field(default_factory=dict)


class UnifiedOptimizationEngine(IOptimizer):
    """统一优化引擎"""

    def __init__(self) -> None:
        self.logger = get_logger(self.__class__.__name__)
        self._lock = threading.RLock()

        # 核心组件
        self._strategy_manager = OptimizationStrategyManager()
        self._performance_analyzer = PerformanceAnalyzer()
        self._scheduler = OptimizationScheduler()

        # 引擎状态
        self._is_initialized = False
        self._is_running = False

        # 会话管理
        self._active_sessions: dict[str, OptimizationSession] = {}
        self._session_counter = 0

        # 配置
        self._config: JsonDict = {
            "auto_optimization": True,
            "continuous_monitoring": True,
            "adaptive_thresholds": True,
            "performance_tracking": True,
            "report_generation": True,
        }

        # 性能基线
        self._performance_baseline: PerformanceMetrics | None = None
        # 记录指标采集覆盖率，避免"随机/模拟"指标污染 UI/诊断证据链路。
        # 约束：缺失指标必须显式记录（metadata），而不是伪造看起来像真的数值。
        self._performance_baseline_meta: JsonDict = {}
        self._last_metrics_sources: dict[str, str] = {}
        self._last_metrics_missing: list[str] = []
        self._metrics_warning_emitted = False
        self._last_performance_check = 0.0

        # 回调函数
        self._optimization_callbacks: list[Callable[[OptimizationResult], None]] = []
        self._session_callbacks: list[Callable[[OptimizationSession], None]] = []

        # 统计信息
        self._engine_stats = {
            "total_sessions": 0,
            "total_optimizations": 0,
            "total_improvement": 0.0,
            "average_improvement": 0.0,
            "uptime": 0.0,
        }

        self.logger.info("统一优化引擎初始化完成")

    def initialize(self) -> None:
        """初始化引擎"""
        with self._lock:
            if self._is_initialized:
                self.logger.warning("引擎已初始化")
                return

            try:
                # 初始化组件
                self._strategy_manager.initialize_default_strategies()
                self._scheduler.set_performance_analyzer(self._performance_analyzer)

                # 启动调度器
                self._scheduler.start()

                # 设置性能基线
                self._establish_performance_baseline()

                self._is_initialized = True
                self._is_running = True

                self.logger.info("统一优化引擎初始化成功")

            except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
                self.logger.error("引擎初始化失败: %s", e, exc_info=True)
                raise

    def shutdown(self) -> None:
        """关闭引擎"""
        with self._lock:
            if not self._is_running:
                return

            try:
                # 停止调度器
                self._scheduler.stop(wait_for_completion=True)

                # 完成所有活跃会话
                for session in list(self._active_sessions.values()):
                    self._end_session(session.session_id)

                self._is_running = False

                self.logger.info("统一优化引擎已关闭")

            except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
                self.logger.error("引擎关闭失败: %s", e, exc_info=True)

    def optimize(
        self,
        optimization_type: OptimizationType,
        target: str | None = None,
        params: Mapping[str, object] | None = None,
    ) -> OptimizationResult:
        """执行单次优化"""
        if not self._is_running:
            raise RuntimeError("优化引擎未运行")

        start_time = time.time()

        try:
            # 获取优化策略
            strategy = self._strategy_manager.get_strategy(optimization_type)
            if not strategy:
                raise ValueError(f"未找到优化策略: {optimization_type}")

            # 获取当前性能指标
            current_metrics = self._get_current_performance_metrics()

            # 执行优化
            current_config: JsonDict = dict(self._config)
            if target is not None:
                current_config["target"] = target
            if params:
                current_config.update(params)

            result = strategy.optimize(current_config, current_metrics)

            # 更新统计
            self._update_optimization_stats(result)

            # 执行回调
            self._execute_optimization_callbacks(result)

            self.logger.info(
                "优化完成: %s, 改进: %.2f%%",
                optimization_type.value,
                result.performance_improvement * 100,
            )
            return result

        except OPTIMIZATION_ENGINE_RECOVERABLE_EXCEPTIONS as e:
            self.logger.error("优化失败: %s, 错误: %s", optimization_type.value, e)

            # 返回失败结果
            return OptimizationResult(
                optimization_name=f"{optimization_type.value}_optimization",
                optimization_type=optimization_type,
                success=False,
                error_message=str(e),
                old_config={},
                new_config={},
                performance_improvement=0.0,
                execution_time=time.time() - start_time,
                timestamp=time.time(),
                metrics={},
            )

    def start_optimization_session(
        self,
        optimization_types: list[OptimizationType],
        optimization_level: OptimizationLevel = OptimizationLevel.BALANCED,
        config: Mapping[str, object] | None = None,
    ) -> str:
        """开始优化会话"""
        if not self._is_running:
            raise RuntimeError("优化引擎未运行")

        with self._lock:
            # 生成会话ID
            self._session_counter += 1
            session_id = f"opt_session_{self._session_counter}_{int(time.time())}"

            # 创建会话
            session = OptimizationSession(
                session_id=session_id,
                start_time=time.time(),
                optimization_types=set(optimization_types),
                optimization_level=optimization_level,
                metadata=dict(config or {}),
            )

            self._active_sessions[session_id] = session

            # 创建优化任务
            task_ids = []
            for opt_type in optimization_types:
                task = OptimizationTask(
                    task_id=f"{session_id}_{opt_type.value}",
                    optimization_type=opt_type,
                    optimization_level=optimization_level,
                    priority=TaskPriority.MEDIUM,
                    schedule_mode=ScheduleMode.IMMEDIATE,
                    target_config=dict(config or {}),
                    metadata={"session_id": session_id},
                )

                task_id = self._scheduler.submit_task(task)
                task_ids.append(task_id)
                session.task_ids.append(task_id)

            self.logger.info("优化会话已开启: %s, 任务数: %s", session_id, len(task_ids))
            return session_id

    def end_optimization_session(self, session_id: str) -> OptimizationReport:
        """结束优化会话"""
        return self._end_session(session_id)

    def get_session_status(self, session_id: str) -> JsonDict | None:
        """获取会话状态"""
        session = self._active_sessions.get(session_id)
        if not session:
            return None

        # 获取任务状态
        task_statuses: JsonDict = {}
        for task_id in session.task_ids:
            status = self._scheduler.get_task_status(task_id)
            result = self._scheduler.get_task_result(task_id)
            task_statuses[task_id] = {
                "status": status.value if status else "unknown",
                "result": result,
            }

        return {
            "session_id": session_id,
            "start_time": session.start_time,
            "duration": time.time() - session.start_time,
            "optimization_types": [t.value for t in session.optimization_types],
            "optimization_level": session.optimization_level.value,
            "total_optimizations": session.total_optimizations,
            "successful_optimizations": session.successful_optimizations,
            "failed_optimizations": session.failed_optimizations,
            "total_improvement": session.total_improvement,
            "task_statuses": task_statuses,
        }

    def analyze_performance(self) -> JsonDict:
        """分析当前性能"""
        if not self._is_running:
            raise RuntimeError("优化引擎未运行")

        # 获取当前性能指标
        current_metrics = self._get_current_performance_metrics()
        self._performance_analyzer.add_metrics(current_metrics)

        # 执行分析
        analysis_summary = self._performance_analyzer.get_analysis_summary()

        return dict(analysis_summary)

    def get_optimization_recommendations(self) -> list[str]:
        """获取优化建议"""
        if not self._is_running:
            return ["优化引擎未运行"]

        try:
            # 分析性能
            analysis_summary = self.analyze_performance()

            recommendations = []

            # 基于分析结果生成建议
            if analysis_summary.get("status") == "analyzed":
                analyses = _mapping_or_empty(analysis_summary.get("analyses"))

                # 当前问题建议
                current_analysis = analyses.get("current")
                recommendations.extend(_recommendations_from(current_analysis))

                # 趋势分析建议
                trend_analysis = analyses.get("trends")
                recommendations.extend(_recommendations_from(trend_analysis))

                # 瓶颈分析建议
                bottleneck_analysis = analyses.get("bottlenecks")
                recommendations.extend(_recommendations_from(bottleneck_analysis))

                # 优化优先级建议
                optimization_priorities = _mapping_or_empty(
                    analysis_summary.get("optimization_priorities")
                )
                if optimization_priorities:
                    sorted_priorities = sorted(
                        optimization_priorities.items(),
                        key=lambda item: item[1] if isinstance(item[1], (int, float)) else 0,
                        reverse=True,
                    )

                    for opt_type, count in sorted_priorities[:3]:
                        recommendations.append(f"优先优化 {opt_type} (发现 {count} 个相关问题)")

            # 去重并限制数量
            unique_recommendations = list(dict.fromkeys(recommendations))[:10]

            return (
                unique_recommendations
                if unique_recommendations
                else [
                    "当前性能良好，无需特别优化",
                ]
            )

        except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.error("获取优化建议失败: %s", e)
            return [f"获取建议失败: {e}"]

    def schedule_adaptive_optimization(self) -> str:
        """调度自适应优化"""
        if not self._is_running:
            raise RuntimeError("优化引擎未运行")

        # 触发调度器的自适应优化
        task_ids = self._scheduler.schedule_adaptive_optimization()

        if task_ids:
            # 创建自适应优化会话
            session_id = self.start_optimization_session(
                optimization_types=[OptimizationType.CPU_USAGE, OptimizationType.MEMORY_USAGE],
                optimization_level=OptimizationLevel.ADAPTIVE,
                config={"adaptive": True, "auto_generated": True},
            )

            self.logger.info("自适应优化已调度: %s, 任务数: %s", session_id, len(task_ids))
            return session_id
        self.logger.info("当前无需自适应优化")
        return ""

    def get_engine_stats(self) -> JsonDict:
        """获取引擎统计信息"""
        with self._lock:
            # 更新运行时间
            if self._is_running:
                self._engine_stats["uptime"] = time.time() - getattr(
                    self,
                    "_start_time",
                    time.time(),
                )

            # 获取调度器统计
            scheduler_stats = self._scheduler.get_scheduler_stats()

            return {
                "engine_stats": self._engine_stats.copy(),
                "scheduler_stats": scheduler_stats,
                "active_sessions": len(self._active_sessions),
                "performance_baseline": self._performance_baseline,
                "last_performance_check": self._last_performance_check,
                "is_running": self._is_running,
                "is_initialized": self._is_initialized,
            }

    def add_optimization_callback(self, callback: Callable[[OptimizationResult], None]) -> None:
        """添加优化回调"""
        self._optimization_callbacks.append(callback)

    def add_session_callback(self, callback: Callable[[OptimizationSession], None]) -> None:
        """添加会话回调"""
        self._session_callbacks.append(callback)

    def update_config(self, config: Mapping[str, object]) -> None:
        """更新配置"""
        with self._lock:
            self._config.update(config)
            self.logger.info("配置已更新: %s", config)

    def _establish_performance_baseline(self) -> None:
        """建立性能基线"""
        try:
            # 获取当前性能指标作为基线
            baseline_metrics = self._get_current_performance_metrics()
            self._performance_baseline = baseline_metrics
            self._performance_baseline_meta = {
                "metrics_sources": dict(self._last_metrics_sources),
                "metrics_missing": list(self._last_metrics_missing),
            }
            self._last_performance_check = time.time()

            # 添加到分析器
            self._performance_analyzer.add_metrics(baseline_metrics)

            self.logger.info("性能基线已建立")

        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("建立性能基线失败: %s", e)

    def _get_current_performance_metrics(self) -> PerformanceMetrics:
        """获取当前性能指标"""
        # 设计原则：只能返回"可证据化"的真实指标；禁止 random/uniform 这类模拟数据。
        # 非关键指标（如 UI 渲染耗时/吞吐/错误率等）如果尚未接入真实观测，则保持 0.0
        # 并在 report.metadata 中显式记录缺失项，避免误导。
        sources: dict[str, str] = {}
        missing: list[str] = []

        cpu_usage = 0.0
        memory_usage = 0.0

        try:
            psutil = cast(_PsutilLike, importlib.import_module("psutil"))

            cpu_usage = float(psutil.cpu_percent(interval=0.1))
            memory_usage = float(psutil.virtual_memory().percent)
            sources["cpu_usage"] = "psutil"
            sources["memory_usage"] = "psutil"
        except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            missing.extend(["cpu_usage", "memory_usage"])
            if not self._metrics_warning_emitted:
                # 只提示一次，避免刷屏；同时确保不会用模拟指标"冒充真实能力"。
                self.logger.warning("性能指标采集不可用（psutil/系统权限等原因）: %s", e)
                self._metrics_warning_emitted = True

        # 这些指标当前未接入真实采集：保持默认 0.0，但必须显式声明为 missing。
        missing.extend(
            [
                "response_time",
                "throughput",
                "error_rate",
                "cache_hit_rate",
                "network_latency",
                "database_query_time",
                "ui_render_time",
            ]
        )

        self._last_metrics_sources = sources
        self._last_metrics_missing = missing

        return PerformanceMetrics(
            timestamp=time.time(),
            cpu_usage=cpu_usage,
            memory_usage=memory_usage,
        )

    def _end_session(self, session_id: str) -> OptimizationReport:
        """结束会话"""
        with self._lock:
            session = self._active_sessions.get(session_id)
            if not session:
                raise ValueError(f"会话不存在: {session_id}")

            # 更新会话状态
            session.end_time = time.time()

            # 收集优化结果
            optimizations_performed = []
            for task_id in session.task_ids:
                result = self._scheduler.get_task_result(task_id)
                if result:
                    optimizations_performed.append(result)

                    if result.success:
                        session.successful_optimizations += 1
                        session.total_improvement += result.performance_improvement
                    else:
                        session.failed_optimizations += 1

                    session.total_optimizations += 1

            # 获取性能对比
            performance_after = self._get_current_performance_metrics()

            # 生成报告
            report_metadata: JsonDict = dict(session.metadata)
            performance_metrics_value = report_metadata.get("performance_metrics")
            performance_metrics: JsonDict = (
                dict(performance_metrics_value)
                if isinstance(performance_metrics_value, Mapping)
                else {}
            )
            performance_metrics.update(
                {
                    "baseline": dict(self._performance_baseline_meta),
                    "after": {
                        "metrics_sources": dict(self._last_metrics_sources),
                        "metrics_missing": list(self._last_metrics_missing),
                        "missing_semantics": "missing metrics are left as default 0.0 (not simulated)",
                    },
                }
            )
            report_metadata["performance_metrics"] = performance_metrics
            report = OptimizationReport(
                session_id=session_id,
                timestamp=session.end_time,
                duration=session.end_time - session.start_time,
                performance_before=self._performance_baseline or performance_after,
                performance_after=performance_after,
                improvement_percentage=session.total_improvement,
                optimizations_performed=optimizations_performed,
                issues_resolved=[],  # 需要从分析器获取
                recommendations=self.get_optimization_recommendations(),
                metadata=report_metadata,
            )

            # 移除活跃会话
            del self._active_sessions[session_id]

            # 更新统计
            self._engine_stats["total_sessions"] += 1
            self._engine_stats["total_optimizations"] += session.total_optimizations
            self._engine_stats["total_improvement"] += session.total_improvement

            if self._engine_stats["total_optimizations"] > 0:
                self._engine_stats["average_improvement"] = (
                    self._engine_stats["total_improvement"]
                    / self._engine_stats["total_optimizations"]
                )

            # 执行会话回调
            self._execute_session_callbacks(session)

            self.logger.info(
                "优化会话已结束: %s, 改进: %.2f%%",
                session_id,
                session.total_improvement * 100,
            )
            return report

    def _update_optimization_stats(self, result: OptimizationResult) -> None:
        """更新优化统计"""
        self._engine_stats["total_optimizations"] += 1

        if result.success:
            self._engine_stats["total_improvement"] += result.performance_improvement

            if self._engine_stats["total_optimizations"] > 0:
                self._engine_stats["average_improvement"] = (
                    self._engine_stats["total_improvement"]
                    / self._engine_stats["total_optimizations"]
                )

    def _execute_optimization_callbacks(self, result: OptimizationResult) -> None:
        """执行优化回调"""
        for callback in self._optimization_callbacks:
            try:
                callback(result)
            except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                self.logger.error("优化回调执行失败: %s", e)

    def _execute_session_callbacks(self, session: OptimizationSession) -> None:
        """执行会话回调"""
        for callback in self._session_callbacks:
            try:
                callback(session)
            except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                self.logger.error("会话回调执行失败: %s", e)

    # ========== 性能装饰器方法 ==========
    def measure_execution_time(self, func: Callable[..., R]) -> Callable[..., R]:
        """测量函数执行时间装饰器
        Args:
            func: 要测量的函数

        Returns:
            装饰后的函数

        """

        @functools.wraps(func)
        def wrapper(*args: object, **kwargs: object) -> R:
            start_time = time.time()
            result = func(*args, **kwargs)
            end_time = time.time()
            execution_time = end_time - start_time

            # 记录执行时间审计
            audit_logger.log(
                stage="ui_performance",
                event="function_execution",
                data={
                    "function": func.__name__,
                    "execution_time": execution_time,
                    "args_count": len(args),
                    "kwargs_count": len(kwargs),
                },
            )
            return result

        return wrapper

    def lazy_load(self, func: Callable[..., T]) -> Callable[..., T]:
        """懒加载装饰器，缓存函数结果

        Args:
            func: 要装饰的函数

        Returns:
            装饰后的函数

        """

        @functools.wraps(func)
        def wrapper(*args: object, **kwargs: object) -> T:
            # 生成缓存键
            cache_key = f"lazy_load_{func.__name__}"
            args_str = str(args) + str(kwargs)
            cache_key_with_args = f"{cache_key}_{hash(args_str)}"

            # 检查缓存
            if cache_key_with_args in st.session_state:
                return st.session_state[cache_key_with_args]

            # 执行函数并缓存结果
            result = func(*args, **kwargs)
            st.session_state[cache_key_with_args] = result
            return result

        return wrapper

    def debounce(self, wait_time: float) -> Callable[[Callable[..., R]], Callable[..., R]]:
        """防抖装饰器，防止函数被频繁调用

        Args:
            wait_time: 等待时间（秒）

        Returns:
            装饰器函数

        """

        def decorator(func: Callable[..., R]) -> Callable[..., R]:
            @functools.wraps(func)
            def wrapper(*args: object, **kwargs: object) -> R:
                # 生成缓存键
                cache_key = f"debounce_{func.__name__}"
                last_call_key = f"{cache_key}_last_call"
                current_time = time.time()

                # 检查上次调用时间
                if last_call_key in st.session_state:
                    last_call_time = st.session_state[last_call_key]
                    if current_time - last_call_time < wait_time:
                        # 如果距离上次调用时间太短，返回缓存结果
                        result_key = f"{cache_key}_result"
                        if result_key in st.session_state:
                            return st.session_state[result_key]

                # 执行函数
                result = func(*args, **kwargs)

                # 更新缓存
                st.session_state[last_call_key] = current_time
                st.session_state[f"{cache_key}_result"] = result
                return result

            return wrapper

        return decorator

    def optimize_component_rendering(self, component_func: Callable[..., T]) -> Callable[..., T]:
        """优化组件渲染性能

        Args:
            component_func: 组件渲染函数

        Returns:
            优化后的组件函数

        """

        @functools.wraps(component_func)
        def wrapper(*args: object, **kwargs: object) -> T:
            # 生成缓存键
            cache_key = f"component_{component_func.__name__}"
            args_str = str(args) + str(kwargs)
            cache_key_with_args = f"{cache_key}_{hash(args_str)}"

            # 检查缓存
            if cache_key_with_args in st.session_state:
                return st.session_state[cache_key_with_args]

            # 组件渲染
            result = component_func(*args, **kwargs)

            # 缓存结果
            st.session_state[cache_key_with_args] = result
            return result

        return wrapper

    def clear_performance_cache(self) -> None:
        """清除性能优化相关的缓存"""
        # 清除session_state中的lazy_load缓存
        keys_to_clear = [
            k
            for k in st.session_state.keys()
            if isinstance(k, str) and (k.startswith("lazy_load_") or k.startswith("component_") or k.startswith("debounce_"))
        ]
        for key in keys_to_clear:
            del st.session_state[key]

        # 清除st.cache_data缓存
        st.cache_data.clear()

        self.logger.info("性能缓存已清除")

    @st.cache_data(ttl=300)  # 缓存5分钟
    def cached_data_loader(_self, data_source: str, **kwargs: object) -> object:
        """缓存数据加载器

        Args:
            _self: 实例引用（不参与哈希）
            data_source: 数据源名称
            **kwargs: 其他参数

        Returns:
            加载的数据

        """
        # 这里应该根据data_source加载实际数据
        # 暂时返回空DataFrame作为示例
        import pandas as pd

        return pd.DataFrame()

    def optimize_dataframe_display(self, df: object, max_rows: int = 1000) -> object:
        """优化DataFrame显示性能

        Args:
            df: 要显示的DataFrame
            max_rows: 最大显示行数

        Returns:
            优化后的DataFrame

        """
        import pandas as pd

        if isinstance(df, pd.DataFrame) and len(df) > max_rows:
            # 如果数据量太大，只显示前N行
            return df.head(max_rows)
        return df

    def batch_process_data(
        self,
        data: list[object],
        batch_size: int = 100,
        progress_callback: Callable[[float], None] | None = None,
    ) -> list[object]:
        """批量处理数据以提高性能

        Args:
            data: 要处理的数据列表
            batch_size: 批次大小
            progress_callback: 进度回调函数

        Returns:
            处理后的数据列表

        """
        results = []
        total_batches = len(data) // batch_size + (1 if len(data) % batch_size else 0)

        for i in range(0, len(data), batch_size):
            batch = data[i : i + batch_size]
            # 这里应该实现实际的批处理逻辑
            results.extend(batch)

            if progress_callback:
                current_batch = i // batch_size + 1
                progress_callback(current_batch / total_batches)

        return results

    def optimize_all(
        self,
        exclude_types: list[OptimizationType] | None = None,
    ) -> list[OptimizationResult]:
        """执行所有类型的优化"""
        available_types = self.get_available_optimizations()
        if exclude_types:
            available_types = [t for t in available_types if t not in exclude_types]

        results: list[OptimizationResult] = []
        for opt_type in available_types:
            try:
                result = self.optimize(opt_type)
                results.append(result)
            except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                self.logger.error("优化失败 %s: %s", opt_type, e)
                results.append(
                    OptimizationResult(
                        optimization_name=f"{opt_type.value}_optimization",
                        optimization_type=opt_type,
                        success=False,
                        old_config={},
                        new_config={},
                        performance_improvement=0.0,
                        execution_time=0.0,
                        timestamp=time.time(),
                        error_message=str(e),
                        metrics={},
                    )
                )
        return results

    def get_optimization_suggestions(self) -> list[JsonDict]:
        """获取优化建议"""
        recommendations = self.get_optimization_recommendations()
        return [{"message": message} for message in recommendations]

    def register_optimization_strategy(
        self, optimization_type: OptimizationType, strategy: Callable[..., object]
    ) -> None:
        """注册优化策略"""
        # 委托给策略管理器

    def unregister_optimization_strategy(self, optimization_type: OptimizationType) -> None:
        """注销优化策略"""
        # 委托给策略管理器

    def get_available_optimizations(self) -> list[OptimizationType]:
        """获取可用的优化类型"""
        return list(OptimizationType)

    def measure_performance(
        self,
        func: Callable[..., object],
        *args: object,
        **kwargs: object,
    ) -> JsonDict:
        """测量性能"""
        start_time = time.time()
        try:
            result = func(*args, **kwargs)
            execution_time = time.time() - start_time
            return {
                "success": True,
                "execution_time": execution_time,
                "result": result,
            }
        except OPTIMIZATION_ENGINE_RECOVERABLE_EXCEPTIONS as e:
            execution_time = time.time() - start_time
            return {
                "success": False,
                "execution_time": execution_time,
                "error": str(e),
            }

    def create_performance_decorator(
        self, optimization_type: OptimizationType
    ) -> Callable[[Callable[..., object]], Callable[..., JsonDict]]:
        """创建性能装饰器"""

        def decorator(func: Callable[..., object]) -> Callable[..., JsonDict]:
            @functools.wraps(func)
            def wrapper(*args: object, **kwargs: object) -> JsonDict:
                return self.measure_performance(func, *args, **kwargs)

            return wrapper

        return decorator

    def get_optimization_history(
        self,
        optimization_type: OptimizationType | None = None,
    ) -> list[OptimizationResult]:
        """获取优化历史"""
        # 从会话中获取历史记录
        history: list[OptimizationResult] = []
        for _session in self._active_sessions.values():
            # 这里应该从会话中提取优化结果
            pass
        return history

    def rollback_optimization(self, optimization_id: str) -> bool:
        """回滚优化"""
        # 实现优化回滚逻辑
        return False

    def set_optimization_threshold(
        self, optimization_type: OptimizationType, threshold: Mapping[str, object]
    ) -> None:
        """设置优化阈值"""
        # 设置优化阈值

    def auto_optimize(self, enable: bool = True) -> None:
        """启用/禁用自动优化"""
        self._config["auto_optimization"] = enable


_UNIFIED_OPTIMIZATION_ENGINE_KEY = "zinfra.web_performance.UnifiedOptimizationEngine"


def get_unified_optimization_engine() -> UnifiedOptimizationEngine:
    """获取统一优化引擎的单例实例"""
    from zinfra.web_performance.di_lifecycle import get_or_register_container_singleton

    return get_or_register_container_singleton(
        _UNIFIED_OPTIMIZATION_ENGINE_KEY,
        UnifiedOptimizationEngine,
    )
