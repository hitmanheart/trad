"""缓存优化器
负责自动优化缓存配置和性能，基于监控数据进行智能调优
"""

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Any

from zinfra.logging import get_logger

from .cache_monitor import CacheMonitor, CacheStats
from .cache_strategy_manager import CacheConfig, CacheStrategy


class OptimizationType(Enum):
    """优化类型"""

    SIZE_OPTIMIZATION = "size"  # 大小优化
    TTL_OPTIMIZATION = "ttl"  # TTL优化
    STRATEGY_OPTIMIZATION = "strategy"  # 策略优化
    PRIORITY_OPTIMIZATION = "priority"  # 优先级优化
    COMPRESSION_OPTIMIZATION = "compression"  # 压缩优化


@dataclass
class OptimizationResult:
    """优化结果"""

    cache_name: str
    optimization_type: OptimizationType
    old_config: dict[str, Any]
    new_config: dict[str, Any]
    expected_improvement: float  # 预期改进百分比
    confidence: float  # 置信度
    reason: str  # 优化原因
    timestamp: float | None = None

    def __post_init__(self) -> None:
        if self.timestamp is None:
            self.timestamp = time.time()


@dataclass
class OptimizationRule:
    """优化规则"""

    name: str
    condition: Callable[[CacheStats, CacheConfig], bool]
    optimizer: Callable[[CacheStats, CacheConfig], OptimizationResult]
    priority: int = 1
    enabled: bool = True
    description: str = ""


class CacheOptimizer:
    """缓存优化器"""

    def __init__(self, monitor: CacheMonitor | None = None) -> None:
        self.logger = get_logger(self.__class__.__name__)
        self._lock = threading.RLock()

        # 依赖组件
        self.monitor = monitor

        # 优化配置
        self._optimization_enabled = True
        self._optimization_interval = 300  # 5分钟
        self._last_optimization_time = time.time()

        # 优化规则
        self._optimization_rules: list[OptimizationRule] = []
        self._init_default_rules()

        # 优化历史
        self._optimization_history: list[OptimizationResult] = []
        self._max_history_size = 1000

        # 性能基线
        self._performance_baselines: dict[str, dict[str, float]] = {}

        # 优化阈值
        self._thresholds = {
            "low_hit_rate": 0.6,  # 低命中率阈值
            "high_memory_usage": 0.8,  # 高内存使用率阈值
            "slow_response": 0.5,  # 慢响应阈值
            "high_eviction_rate": 0.1,  # 高驱逐率阈值
            "min_improvement": 0.05,  # 最小改进阈值
        }

        # 自动优化开关
        self._auto_optimization_enabled = False

        self.logger.info("缓存优化器初始化完成")

    def set_monitor(self, monitor: CacheMonitor) -> None:
        """设置监控器"""
        with self._lock:
            self.monitor = monitor

    def enable_optimization(self) -> None:
        """启用优化"""
        with self._lock:
            self._optimization_enabled = True
            self.logger.info("启用缓存优化")

    def disable_optimization(self) -> None:
        """禁用优化"""
        with self._lock:
            self._optimization_enabled = False
            self.logger.info("禁用缓存优化")

    def enable_auto_optimization(self) -> None:
        """启用自动优化"""
        with self._lock:
            self._auto_optimization_enabled = True
            self.logger.info("启用自动缓存优化")

    def disable_auto_optimization(self) -> None:
        """禁用自动优化"""
        with self._lock:
            self._auto_optimization_enabled = False
            self.logger.info("禁用自动缓存优化")

    def set_threshold(self, threshold_name: str, value: float) -> None:
        """设置优化阈值"""
        with self._lock:
            self._thresholds[threshold_name] = value
            self.logger.info("设置优化阈值 %s = %s", threshold_name, value)

    def analyze_cache_performance(self, cache_name: str) -> dict[str, Any]:
        """分析缓存性能"""
        if not self.monitor:
            return {}

        stats = self.monitor.get_cache_stats(cache_name)
        if not stats or cache_name not in stats:
            return {}

        cache_stats = stats[cache_name]

        analysis = {
            "cache_name": cache_name,
            "hit_rate": cache_stats.hit_rate,
            "total_requests": cache_stats.total_requests,
            "current_size": cache_stats.current_size,
            "memory_usage_mb": cache_stats.memory_usage / 1024 / 1024,
            "avg_get_time": cache_stats.avg_get_time,
            "avg_set_time": cache_stats.avg_set_time,
            "eviction_count": cache_stats.eviction_count,
        }

        # 计算性能指标
        if cache_stats.total_requests > 0:
            analysis["eviction_rate"] = cache_stats.eviction_count / cache_stats.total_requests
        else:
            analysis["eviction_rate"] = 0.0

        # 性能评估
        analysis["performance_issues"] = self._identify_performance_issues(cache_stats)
        analysis["optimization_suggestions"] = self._generate_optimization_suggestions(cache_stats)

        return analysis

    def optimize_cache(self, cache_name: str, config: CacheConfig) -> list[OptimizationResult]:
        """优化单个缓存"""
        if not self._optimization_enabled or not self.monitor:
            return []

        stats = self.monitor.get_cache_stats(cache_name)
        if not stats or cache_name not in stats:
            return []

        cache_stats = stats[cache_name]
        optimizations = []

        # 应用优化规则
        for rule in self._optimization_rules:
            if not rule.enabled:
                continue

            try:
                if rule.condition(cache_stats, config):
                    result = rule.optimizer(cache_stats, config)
                    if (
                        result
                        and result.expected_improvement >= self._thresholds["min_improvement"]
                    ):
                        optimizations.append(result)
                        self.logger.info("应用优化规则 %s 到缓存 %s", rule.name, cache_name)
            except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
                self.logger.warning("优化规则 %s 执行失败: %s", rule.name, e)

        # 按预期改进排序
        optimizations.sort(key=lambda x: x.expected_improvement, reverse=True)

        # 记录优化历史
        with self._lock:
            self._optimization_history.extend(optimizations)
            if len(self._optimization_history) > self._max_history_size:
                self._optimization_history = self._optimization_history[
                    -self._max_history_size // 2 :
                ]

        return optimizations

    def optimize_all_caches(
        self,
        configs: dict[str, CacheConfig],
    ) -> dict[str, list[OptimizationResult]]:
        """优化所有缓存"""
        if not self._optimization_enabled:
            return {}

        all_optimizations = {}

        for cache_name, config in configs.items():
            optimizations = self.optimize_cache(cache_name, config)
            if optimizations:
                all_optimizations[cache_name] = optimizations

        self._last_optimization_time = time.time()
        return all_optimizations

    def should_auto_optimize(self) -> bool:
        """判断是否应该自动优化"""
        if not self._auto_optimization_enabled or not self._optimization_enabled:
            return False

        return time.time() - self._last_optimization_time >= self._optimization_interval

    def get_optimization_history(
        self, cache_name: str | None = None, limit: int | None = None
    ) -> list[OptimizationResult]:
        """获取优化历史"""
        with self._lock:
            history = self._optimization_history

            if cache_name:
                history = [opt for opt in history if opt.cache_name == cache_name]

            if limit:
                history = history[-limit:]

            return history.copy()

    def clear_optimization_history(self) -> None:
        """清除优化历史"""
        with self._lock:
            self._optimization_history.clear()

    def add_optimization_rule(self, rule: OptimizationRule) -> None:
        """添加优化规则"""
        with self._lock:
            self._optimization_rules.append(rule)
            self._optimization_rules.sort(key=lambda x: x.priority, reverse=True)
            self.logger.info("添加优化规则: %s", rule.name)

    def remove_optimization_rule(self, rule_name: str) -> bool:
        """移除优化规则"""
        with self._lock:
            for i, rule in enumerate(self._optimization_rules):
                if rule.name == rule_name:
                    del self._optimization_rules[i]
                    self.logger.info("移除优化规则: %s", rule_name)
                    return True
            return False

    def get_optimization_rules(self) -> list[OptimizationRule]:
        """获取优化规则"""
        with self._lock:
            return self._optimization_rules.copy()

    def _init_default_rules(self) -> None:
        """初始化默认优化规则"""

        # 规则1: TTL优化 - 基于命中率调整TTL
        def ttl_condition(stats: CacheStats, config: CacheConfig) -> bool:
            return stats.total_requests > 100 and (
                stats.hit_rate < self._thresholds["low_hit_rate"] or stats.hit_rate > 0.9
            )

        def ttl_optimizer(stats: CacheStats, config: CacheConfig) -> OptimizationResult:
            old_ttl = config.ttl_seconds or 300

            if stats.hit_rate < self._thresholds["low_hit_rate"]:
                # 命中率低，增加TTL
                new_ttl = min(old_ttl * 1.5, 3600)
                improvement = 0.1
                reason = f"命中率低({stats.hit_rate:.2%})，增加TTL以提高命中率"
            else:
                # 命中率高，可以减少TTL节省内存
                new_ttl = max(old_ttl * 0.8, 60)
                improvement = 0.05
                reason = f"命中率高({stats.hit_rate:.2%})，减少TTL以节省内存"

            # Confidence is a heuristic signal (monitoring-only), not a model probability.
            confidence = min(0.9, 0.4 + float(stats.hit_rate) * 0.5)
            return OptimizationResult(
                cache_name=config.name,
                optimization_type=OptimizationType.TTL_OPTIMIZATION,
                old_config={"ttl_seconds": old_ttl},
                new_config={"ttl_seconds": int(new_ttl)},
                expected_improvement=improvement,
                confidence=confidence,
                reason=reason,
            )

        self._optimization_rules.append(
            OptimizationRule(
                name="ttl_optimization",
                condition=ttl_condition,
                optimizer=ttl_optimizer,
                priority=3,
                description="基于命中率调整TTL",
            )
        )

        # 规则2: 大小优化 - 基于驱逐率调整缓存大小
        def size_condition(stats: CacheStats, config: CacheConfig) -> bool:
            if stats.total_requests < 50:
                return False
            eviction_rate = (
                stats.eviction_count / stats.total_requests if stats.total_requests > 0 else 0
            )
            return eviction_rate > self._thresholds["high_eviction_rate"]

        def size_optimizer(stats: CacheStats, config: CacheConfig) -> OptimizationResult:
            old_size = config.max_size or 100
            eviction_rate = stats.eviction_count / stats.total_requests

            # 根据驱逐率调整大小
            if eviction_rate > 0.2:
                new_size = int(old_size * 1.5)
                improvement = 0.15
            else:
                new_size = int(old_size * 1.2)
                improvement = 0.08

            # Confidence grows with eviction pressure (heuristic), capped.
            confidence = min(0.9, 0.5 + min(float(eviction_rate) / 0.3, 1.0) * 0.4)
            return OptimizationResult(
                cache_name=config.name,
                optimization_type=OptimizationType.SIZE_OPTIMIZATION,
                old_config={"max_size": old_size},
                new_config={"max_size": new_size},
                expected_improvement=improvement,
                confidence=confidence,
                reason=f"驱逐率高({eviction_rate:.2%})，增加缓存大小",
            )

        self._optimization_rules.append(
            OptimizationRule(
                name="size_optimization",
                condition=size_condition,
                optimizer=size_optimizer,
                priority=4,
                description="基于驱逐率调整缓存大小",
            )
        )

        # 规则3: 策略优化 - 基于访问模式调整缓存策略
        def strategy_condition(stats: CacheStats, config: CacheConfig) -> bool:
            return (
                stats.total_requests > 200
                and stats.hit_rate < self._thresholds["low_hit_rate"]
                and config.strategy != CacheStrategy.ADAPTIVE
            )

        def strategy_optimizer(stats: CacheStats, config: CacheConfig) -> OptimizationResult:
            old_strategy = config.strategy

            # 根据性能选择更好的策略
            if stats.avg_get_time > self._thresholds["slow_response"]:
                new_strategy = CacheStrategy.LRU  # LRU通常性能更好
                improvement = 0.12
                reason = "响应时间慢，切换到LRU策略"
            else:
                new_strategy = CacheStrategy.ADAPTIVE  # 自适应策略
                improvement = 0.08
                reason = "切换到自适应策略以优化性能"

            # Confidence is heuristic (monitoring-only), not a calibrated probability.
            # More requests + stronger signal => higher confidence, capped to avoid false certainty.
            evidence = min(float(stats.total_requests) / 1000.0, 1.0)  # 0..1
            low_hit = float(self._thresholds["low_hit_rate"])
            hit_gap = max(0.0, low_hit - float(stats.hit_rate))
            signal = min(hit_gap / max(low_hit, 1e-9), 1.0)  # 0..1
            confidence = min(0.85, 0.35 + 0.35 * evidence + 0.15 * signal)

            return OptimizationResult(
                cache_name=config.name,
                optimization_type=OptimizationType.STRATEGY_OPTIMIZATION,
                old_config={"strategy": old_strategy.value},
                new_config={"strategy": new_strategy.value},
                expected_improvement=improvement,
                confidence=confidence,
                reason=reason,
            )

        self._optimization_rules.append(
            OptimizationRule(
                name="strategy_optimization",
                condition=strategy_condition,
                optimizer=strategy_optimizer,
                priority=2,
                description="基于访问模式调整缓存策略",
            )
        )

        # 规则4: 压缩优化 - 基于内存使用启用压缩
        def compression_condition(stats: CacheStats, config: CacheConfig) -> bool:
            memory_mb = stats.memory_usage / 1024 / 1024
            return memory_mb > 50 and not config.compression

        def compression_optimizer(stats: CacheStats, config: CacheConfig) -> OptimizationResult:
            memory_mb = stats.memory_usage / 1024 / 1024
            # Confidence grows with memory pressure (heuristic), capped.
            confidence = min(0.9, 0.5 + min(float(memory_mb) / 200.0, 1.0) * 0.4)
            return OptimizationResult(
                cache_name=config.name,
                optimization_type=OptimizationType.COMPRESSION_OPTIMIZATION,
                old_config={"compression": config.compression},
                new_config={"compression": True},
                expected_improvement=0.3,  # 压缩可以节省大量内存
                confidence=confidence,
                reason=f"内存使用过高({memory_mb:.1f}MB)，启用压缩",
            )

        self._optimization_rules.append(
            OptimizationRule(
                name="compression_optimization",
                condition=compression_condition,
                optimizer=compression_optimizer,
                priority=5,
                description="基于内存使用启用压缩",
            )
        )

        self.logger.info("初始化了 %s 个默认优化规则", len(self._optimization_rules))

    def _identify_performance_issues(self, stats: CacheStats) -> list[str]:
        """识别性能问题"""
        issues = []

        if stats.hit_rate < self._thresholds["low_hit_rate"]:
            issues.append(f"命中率过低: {stats.hit_rate:.2%}")

        if stats.avg_get_time > self._thresholds["slow_response"]:
            issues.append(f"获取响应时间过慢: {stats.avg_get_time:.3f}s")

        if stats.avg_set_time > self._thresholds["slow_response"]:
            issues.append(f"设置响应时间过慢: {stats.avg_set_time:.3f}s")

        if stats.total_requests > 0:
            eviction_rate = stats.eviction_count / stats.total_requests
            if eviction_rate > self._thresholds["high_eviction_rate"]:
                issues.append(f"驱逐率过高: {eviction_rate:.2%}")

        memory_mb = stats.memory_usage / 1024 / 1024
        if memory_mb > 100:
            issues.append(f"内存使用过高: {memory_mb:.1f}MB")

        return issues

    def _generate_optimization_suggestions(self, stats: CacheStats) -> list[str]:
        """生成优化建议"""
        suggestions = []

        if stats.hit_rate < self._thresholds["low_hit_rate"]:
            suggestions.append("考虑增加TTL或缓存大小以提高命中率")

        if stats.avg_get_time > self._thresholds["slow_response"]:
            suggestions.append("考虑切换到更快的缓存策略(如LRU)")

        if stats.total_requests > 0:
            eviction_rate = stats.eviction_count / stats.total_requests
            if eviction_rate > self._thresholds["high_eviction_rate"]:
                suggestions.append("考虑增加缓存大小以减少驱逐")

        memory_mb = stats.memory_usage / 1024 / 1024
        if memory_mb > 50:
            suggestions.append("考虑启用压缩以节省内存")

        if not suggestions:
            suggestions.append("缓存性能良好，无需优化")

        return suggestions


class _CacheOptimizerHolder:
    optimizer: CacheOptimizer | None = None


_CACHE_OPTIMIZER_HOLDER = _CacheOptimizerHolder()
_optimizer_lock = threading.Lock()


def get_cache_optimizer(monitor: CacheMonitor | None = None) -> CacheOptimizer:
    """获取全局缓存优化器实例（单例模式）"""
    if _CACHE_OPTIMIZER_HOLDER.optimizer is None:
        with _optimizer_lock:
            if _CACHE_OPTIMIZER_HOLDER.optimizer is None:
                _CACHE_OPTIMIZER_HOLDER.optimizer = CacheOptimizer(monitor)

    return _CACHE_OPTIMIZER_HOLDER.optimizer
