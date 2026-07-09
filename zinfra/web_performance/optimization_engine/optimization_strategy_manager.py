"""优化策略管理器
管理和协调不同类型的优化策略
"""

import threading
import time
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum

from zinfra.logging import get_logger
from zinfra.web_performance.contracts.optimization_types import (
    JsonDict,
    OptimizationResult,
    OptimizationType,
)


class OptimizationLevel(Enum):
    """优化级别"""

    MINIMAL = "minimal"  # 最小优化，保持稳定
    BALANCED = "balanced"  # 平衡性能和稳定
    AGGRESSIVE = "aggressive"  # 激进优化，最大性能
    ADAPTIVE = "adaptive"  # 自适应优化（由引擎/调度器动态选择策略强度）
    CUSTOM = "custom"  # 自定义优化


class OptimizationPriority(Enum):
    """优化优先级"""

    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


@dataclass
class OptimizationConfig:
    """优化配置"""

    name: str
    optimization_type: OptimizationType
    level: OptimizationLevel
    priority: OptimizationPriority
    enabled: bool = True
    parameters: JsonDict = field(default_factory=dict)
    thresholds: dict[str, float] = field(default_factory=dict)
    description: str = ""


@dataclass
class PerformanceMetrics:
    """性能指标"""

    cpu_usage: float = 0.0
    memory_usage: float = 0.0
    response_time: float = 0.0
    throughput: float = 0.0
    error_rate: float = 0.0
    cache_hit_rate: float = 0.0
    network_latency: float = 0.0
    database_query_time: float = 0.0
    ui_render_time: float = 0.0
    timestamp: float = field(default_factory=time.time)


class OptimizationStrategy(ABC):
    """优化策略基类"""

    def __init__(self, config: OptimizationConfig) -> None:
        self.config = config
        self.logger = get_logger(f"OptimizationStrategy_{config.name}")

    @abstractmethod
    def analyze(self, metrics: PerformanceMetrics) -> bool:
        """分析是否需要优化"""

    @abstractmethod
    def optimize(
        self,
        current_config: JsonDict,
        metrics: PerformanceMetrics,
    ) -> OptimizationResult:
        """执行优化"""

    def can_optimize(self, metrics: PerformanceMetrics) -> bool:
        """检查是否可以优化"""
        return self.config.enabled and self.analyze(metrics)


class UIRenderingOptimizationStrategy(OptimizationStrategy):
    """UI渲染优化策略"""

    def analyze(self, metrics: PerformanceMetrics) -> bool:
        """分析UI渲染性能"""
        threshold = self.config.thresholds.get("ui_render_time", 100.0)  # 100ms
        return metrics.ui_render_time > threshold

    def optimize(
        self,
        current_config: JsonDict,
        metrics: PerformanceMetrics,
    ) -> OptimizationResult:
        """优化UI渲染"""
        start_time = time.time()

        try:
            old_config = current_config.copy()
            new_config = current_config.copy()

            # 根据优化级别调整参数
            if self.config.level == OptimizationLevel.MINIMAL:
                new_config.update(
                    {
                        "lazy_loading": True,
                        "component_caching": True,
                        "render_batch_size": 10,
                    }
                )
                improvement = 0.15
            elif self.config.level == OptimizationLevel.BALANCED:
                new_config.update(
                    {
                        "lazy_loading": True,
                        "component_caching": True,
                        "virtual_scrolling": True,
                        "render_batch_size": 20,
                    }
                )
                improvement = 0.25
            else:  # AGGRESSIVE
                new_config.update(
                    {
                        "lazy_loading": True,
                        "component_caching": True,
                        "virtual_scrolling": True,
                        "render_batch_size": 50,
                        "preload_components": True,
                        "gpu_acceleration": True,
                    }
                )
                improvement = 0.40

            execution_time = time.time() - start_time

            return OptimizationResult(
                optimization_name=self.config.name,
                optimization_type=self.config.optimization_type,
                success=True,
                old_config=old_config,
                new_config=new_config,
                performance_improvement=improvement,
                execution_time=execution_time,
                timestamp=time.time(),
                metrics={"ui_render_time_before": metrics.ui_render_time},
            )

        except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            execution_time = time.time() - start_time
            return OptimizationResult(
                optimization_name=self.config.name,
                optimization_type=self.config.optimization_type,
                success=False,
                old_config=current_config,
                new_config=current_config,
                performance_improvement=0.0,
                execution_time=execution_time,
                timestamp=time.time(),
                error_message=str(e),
            )


class DataLoadingOptimizationStrategy(OptimizationStrategy):
    """数据加载优化策略"""

    def analyze(self, metrics: PerformanceMetrics) -> bool:
        """分析数据加载性能"""
        response_threshold = self.config.thresholds.get("response_time", 1000.0)  # 1s
        throughput_threshold = self.config.thresholds.get("min_throughput", 100.0)  # 100 req/s

        return (
            metrics.response_time > response_threshold or metrics.throughput < throughput_threshold
        )

    def optimize(
        self,
        current_config: JsonDict,
        metrics: PerformanceMetrics,
    ) -> OptimizationResult:
        """优化数据加载"""
        start_time = time.time()

        try:
            old_config = current_config.copy()
            new_config = current_config.copy()

            # 根据优化级别调整参数
            if self.config.level == OptimizationLevel.MINIMAL:
                new_config.update(
                    {
                        "connection_pool_size": 10,
                        "query_timeout": 30,
                        "enable_caching": True,
                        "cache_ttl": 300,
                    }
                )
                improvement = 0.20
            elif self.config.level == OptimizationLevel.BALANCED:
                new_config.update(
                    {
                        "connection_pool_size": 20,
                        "query_timeout": 15,
                        "enable_caching": True,
                        "cache_ttl": 600,
                        "parallel_queries": True,
                        "batch_size": 100,
                    }
                )
                improvement = 0.35
            else:  # AGGRESSIVE
                new_config.update(
                    {
                        "connection_pool_size": 50,
                        "query_timeout": 5,
                        "enable_caching": True,
                        "cache_ttl": 1800,
                        "parallel_queries": True,
                        "batch_size": 500,
                        "prefetch_data": True,
                        "compression": True,
                    }
                )
                improvement = 0.50

            execution_time = time.time() - start_time

            return OptimizationResult(
                optimization_name=self.config.name,
                optimization_type=self.config.optimization_type,
                success=True,
                old_config=old_config,
                new_config=new_config,
                performance_improvement=improvement,
                execution_time=execution_time,
                timestamp=time.time(),
                metrics={
                    "response_time_before": metrics.response_time,
                    "throughput_before": metrics.throughput,
                },
            )

        except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            execution_time = time.time() - start_time
            return OptimizationResult(
                optimization_name=self.config.name,
                optimization_type=self.config.optimization_type,
                success=False,
                old_config=current_config,
                new_config=current_config,
                performance_improvement=0.0,
                execution_time=execution_time,
                timestamp=time.time(),
                error_message=str(e),
            )


class MemoryOptimizationStrategy(OptimizationStrategy):
    """内存优化策略"""

    def analyze(self, metrics: PerformanceMetrics) -> bool:
        """分析内存使用"""
        threshold = self.config.thresholds.get("memory_usage", 80.0)  # 80%
        return metrics.memory_usage > threshold

    def optimize(
        self,
        current_config: JsonDict,
        metrics: PerformanceMetrics,
    ) -> OptimizationResult:
        """优化内存使用"""
        start_time = time.time()

        try:
            old_config = current_config.copy()
            new_config = current_config.copy()

            # 根据优化级别调整参数
            if self.config.level == OptimizationLevel.MINIMAL:
                new_config.update(
                    {
                        "gc_threshold": 0.7,
                        "cache_size_limit": "100MB",
                        "enable_memory_profiling": True,
                    }
                )
                improvement = 0.10
            elif self.config.level == OptimizationLevel.BALANCED:
                new_config.update(
                    {
                        "gc_threshold": 0.6,
                        "cache_size_limit": "50MB",
                        "enable_memory_profiling": True,
                        "object_pooling": True,
                        "lazy_initialization": True,
                    }
                )
                improvement = 0.20
            else:  # AGGRESSIVE
                new_config.update(
                    {
                        "gc_threshold": 0.5,
                        "cache_size_limit": "25MB",
                        "enable_memory_profiling": True,
                        "object_pooling": True,
                        "lazy_initialization": True,
                        "memory_compression": True,
                        "aggressive_gc": True,
                    }
                )
                improvement = 0.35

            execution_time = time.time() - start_time

            return OptimizationResult(
                optimization_name=self.config.name,
                optimization_type=self.config.optimization_type,
                success=True,
                old_config=old_config,
                new_config=new_config,
                performance_improvement=improvement,
                execution_time=execution_time,
                timestamp=time.time(),
                metrics={"memory_usage_before": metrics.memory_usage},
            )

        except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            execution_time = time.time() - start_time
            return OptimizationResult(
                optimization_name=self.config.name,
                optimization_type=self.config.optimization_type,
                success=False,
                old_config=current_config,
                new_config=current_config,
                performance_improvement=0.0,
                execution_time=execution_time,
                timestamp=time.time(),
                error_message=str(e),
            )


class ContainerOptimizationStrategy(OptimizationStrategy):
    """容器优化策略"""

    def analyze(self, metrics: PerformanceMetrics) -> bool:
        """分析容器性能"""
        cpu_threshold = self.config.thresholds.get("cpu_usage", 70.0)  # 70%
        memory_threshold = self.config.thresholds.get("memory_usage", 80.0)  # 80%

        return metrics.cpu_usage > cpu_threshold or metrics.memory_usage > memory_threshold

    def optimize(
        self,
        current_config: JsonDict,
        metrics: PerformanceMetrics,
    ) -> OptimizationResult:
        """优化容器性能"""
        start_time = time.time()

        try:
            old_config = current_config.copy()
            new_config = current_config.copy()

            # 根据优化级别调整参数
            if self.config.level == OptimizationLevel.MINIMAL:
                new_config.update(
                    {
                        "startup_timeout": 45,
                        "health_check_interval": 3,
                        "resource_limits": {
                            "memory": "512MB",
                            "cpu": "0.5",
                        },
                    }
                )
                improvement = 0.15
            elif self.config.level == OptimizationLevel.BALANCED:
                new_config.update(
                    {
                        "startup_timeout": 30,
                        "health_check_interval": 2,
                        "resource_limits": {
                            "memory": "1GB",
                            "cpu": "1.0",
                        },
                        "enable_container_reuse": True,
                    }
                )
                improvement = 0.25
            else:  # AGGRESSIVE
                new_config.update(
                    {
                        "startup_timeout": 20,
                        "health_check_interval": 1,
                        "resource_limits": {
                            "memory": "2GB",
                            "cpu": "2.0",
                        },
                        "enable_container_reuse": True,
                        "parallel_startup": True,
                        "preload_images": True,
                    }
                )
                improvement = 0.40

            execution_time = time.time() - start_time

            return OptimizationResult(
                optimization_name=self.config.name,
                optimization_type=self.config.optimization_type,
                success=True,
                old_config=old_config,
                new_config=new_config,
                performance_improvement=improvement,
                execution_time=execution_time,
                timestamp=time.time(),
                metrics={
                    "cpu_usage_before": metrics.cpu_usage,
                    "memory_usage_before": metrics.memory_usage,
                },
            )

        except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            execution_time = time.time() - start_time
            return OptimizationResult(
                optimization_name=self.config.name,
                optimization_type=self.config.optimization_type,
                success=False,
                old_config=current_config,
                new_config=current_config,
                performance_improvement=0.0,
                execution_time=execution_time,
                timestamp=time.time(),
                error_message=str(e),
            )


OptimizationStrategyClass = (
    type[UIRenderingOptimizationStrategy]
    | type[DataLoadingOptimizationStrategy]
    | type[MemoryOptimizationStrategy]
    | type[ContainerOptimizationStrategy]
)


class OptimizationStrategyManager:
    """优化策略管理器"""

    def __init__(self) -> None:
        self.logger = get_logger(self.__class__.__name__)
        self._lock = threading.RLock()

        # 策略注册
        self._strategies: dict[str, OptimizationStrategy] = {}
        self._configs: dict[str, OptimizationConfig] = {}

        # 策略类型映射
        self._strategy_classes: dict[OptimizationType, OptimizationStrategyClass] = {
            OptimizationType.UI_RENDERING: UIRenderingOptimizationStrategy,
            OptimizationType.DATA_LOADING: DataLoadingOptimizationStrategy,
            OptimizationType.MEMORY_USAGE: MemoryOptimizationStrategy,
            OptimizationType.CONTAINER: ContainerOptimizationStrategy,
        }

        # 初始化默认策略
        self._init_default_strategies()

        self.logger.info("优化策略管理器初始化完成")

    def register_strategy(self, config: OptimizationConfig) -> None:
        """注册优化策略"""
        with self._lock:
            strategy_class = self._strategy_classes.get(config.optimization_type)
            if not strategy_class:
                raise ValueError(f"不支持的优化类型: {config.optimization_type}")

            strategy = strategy_class(config)
            self._strategies[config.name] = strategy
            self._configs[config.name] = config

            self.logger.info(
                "注册优化策略: %s (%s)",
                config.name,
                config.optimization_type.value,
            )

    def unregister_strategy(self, name: str) -> bool:
        """注销优化策略"""
        with self._lock:
            if name in self._strategies:
                del self._strategies[name]
                del self._configs[name]
                self.logger.info("注销优化策略: %s", name)
                return True
            return False

    def get_strategy(self, name: str | OptimizationType) -> OptimizationStrategy | None:
        """获取优化策略"""
        if isinstance(name, OptimizationType):
            strategies = self.get_strategies_by_type(name)
            return strategies[0] if strategies else None
        return self._strategies.get(name)

    def list_strategies(self) -> list[OptimizationConfig]:
        """列出所有策略配置"""
        with self._lock:
            return list(self._configs.values())

    def get_strategies_by_type(
        self,
        optimization_type: OptimizationType,
    ) -> list[OptimizationStrategy]:
        """根据类型获取策略"""
        with self._lock:
            return [
                strategy
                for strategy in self._strategies.values()
                if strategy.config.optimization_type == optimization_type
            ]

    def get_strategies_by_priority(
        self,
        min_priority: OptimizationPriority,
    ) -> list[OptimizationStrategy]:
        """根据优先级获取策略"""
        with self._lock:
            return [
                strategy
                for strategy in self._strategies.values()
                if strategy.config.priority.value >= min_priority.value
            ]

    def analyze_optimization_needs(self, metrics: PerformanceMetrics) -> list[OptimizationStrategy]:
        """分析优化需求"""
        needed_strategies = []

        with self._lock:
            for strategy in self._strategies.values():
                if strategy.can_optimize(metrics):
                    needed_strategies.append(strategy)

        # 按优先级排序
        needed_strategies.sort(key=lambda s: s.config.priority.value, reverse=True)

        return needed_strategies

    def update_strategy_config(self, name: str, updates: Mapping[str, object]) -> bool:
        """更新策略配置"""
        with self._lock:
            if name not in self._configs:
                return False

            config = self._configs[name]

            # 更新配置
            for key, value in updates.items():
                if key == "parameters":
                    if isinstance(value, Mapping):
                        config.parameters.update(dict(value))
                elif key == "thresholds":
                    if isinstance(value, Mapping):
                        config.thresholds.update(
                            {
                                str(threshold_key): float(threshold_value)
                                for threshold_key, threshold_value in value.items()
                                if isinstance(threshold_value, (int, float))
                            }
                        )
                elif key == "enabled" and isinstance(value, bool):
                    config.enabled = value
                elif key == "description" and isinstance(value, str):
                    config.description = value
                elif key == "level" and isinstance(value, OptimizationLevel):
                    config.level = value
                elif key == "priority" and isinstance(value, OptimizationPriority):
                    config.priority = value
                elif key == "name" and isinstance(value, str):
                    setattr(config, key, value)

            # 重新创建策略
            strategy_class = self._strategy_classes.get(config.optimization_type)
            if strategy_class:
                self._strategies[name] = strategy_class(config)
                self.logger.info("更新优化策略配置: %s", name)
                return True

            return False

    def _init_default_strategies(self) -> None:
        """初始化默认策略"""
        default_configs = [
            OptimizationConfig(
                name="ui_rendering_balanced",
                optimization_type=OptimizationType.UI_RENDERING,
                level=OptimizationLevel.BALANCED,
                priority=OptimizationPriority.HIGH,
                thresholds={"ui_render_time": 100.0},
                description="UI渲染平衡优化",
            ),
            OptimizationConfig(
                name="data_loading_balanced",
                optimization_type=OptimizationType.DATA_LOADING,
                level=OptimizationLevel.BALANCED,
                priority=OptimizationPriority.HIGH,
                thresholds={"response_time": 1000.0, "min_throughput": 100.0},
                description="数据加载平衡优化",
            ),
            OptimizationConfig(
                name="memory_usage_balanced",
                optimization_type=OptimizationType.MEMORY_USAGE,
                level=OptimizationLevel.BALANCED,
                priority=OptimizationPriority.MEDIUM,
                thresholds={"memory_usage": 80.0},
                description="内存使用平衡优化",
            ),
            OptimizationConfig(
                name="container_balanced",
                optimization_type=OptimizationType.CONTAINER,
                level=OptimizationLevel.BALANCED,
                priority=OptimizationPriority.MEDIUM,
                thresholds={"cpu_usage": 70.0, "memory_usage": 80.0},
                description="容器平衡优化",
            ),
        ]

        for config in default_configs:
            try:
                self.register_strategy(config)
            except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                self.logger.warning("注册默认策略失败 %s: %s", config.name, e)

    def initialize_default_strategies(self) -> None:
        """初始化默认策略（对外兼容入口）。

        说明：
        - UnifiedOptimizationEngine.initialize 期望存在该方法；
        - 实际实现为内部 `_init_default_strategies`。
        """

        self._init_default_strategies()


_OPTIMIZATION_STRATEGY_MANAGER_KEY = "zinfra.web_performance.OptimizationStrategyManager"


def get_optimization_strategy_manager() -> OptimizationStrategyManager:
    """获取优化策略管理器的单例实例"""
    from zinfra.web_performance.di_lifecycle import get_or_register_container_singleton

    return get_or_register_container_singleton(
        _OPTIMIZATION_STRATEGY_MANAGER_KEY,
        OptimizationStrategyManager,
    )
