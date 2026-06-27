"""缓存策略管理器
负责管理和协调不同的缓存策略，为统一缓存引擎提供策略支持
"""

import threading
import time
from abc import ABC, abstractmethod
from collections import OrderedDict, defaultdict
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from zinfra.logging import get_logger


class CacheLevel(Enum):
    """缓存级别"""

    MEMORY = "memory"  # 内存缓存
    SESSION = "session"  # 会话缓存
    PERSISTENT = "persistent"  # 持久化缓存
    DISTRIBUTED = "distributed"  # 分布式缓存


class CacheStrategy(Enum):
    """缓存策略"""

    LRU = "lru"  # 最近最少使用
    LFU = "lfu"  # 最少使用频率
    FIFO = "fifo"  # 先进先出
    TTL = "ttl"  # 基于时间
    ADAPTIVE = "adaptive"  # 自适应


class CachePriority(Enum):
    """缓存优先级"""

    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


@dataclass
class CacheConfig:
    """缓存配置"""

    name: str
    level: CacheLevel
    strategy: CacheStrategy
    priority: CachePriority = CachePriority.MEDIUM
    ttl_seconds: int | None = None
    max_size: int | None = None
    compression: bool = False
    tags: set[str] = field(default_factory=set)
    description: str = ""

    # 策略特定配置
    lru_capacity: int | None = None
    lfu_capacity: int | None = None
    adaptive_threshold: float = 0.8

    def __post_init__(self) -> None:
        if isinstance(self.tags, list):
            self.tags = set(self.tags)


@dataclass
class CacheEntry:
    """缓存条目"""

    key: str
    value: Any
    timestamp: float
    access_count: int = 0
    last_access: float = field(default_factory=time.time)
    ttl: int | None = None
    size: int = 0

    def is_expired(self) -> bool:
        """检查是否过期"""
        if self.ttl is None:
            return False
        return time.time() - self.timestamp > self.ttl

    def touch(self) -> None:
        """更新访问时间和次数"""
        self.last_access = time.time()
        self.access_count += 1


class CacheStrategyBase(ABC):
    """缓存策略基类"""

    def __init__(self, config: CacheConfig) -> None:
        self.config = config
        self.logger = get_logger(f"CacheStrategy_{config.name}")
        self._lock = threading.RLock()

    @abstractmethod
    def should_evict(self, entries: dict[str, CacheEntry]) -> list[str]:
        """确定应该驱逐的缓存项"""

    @abstractmethod
    def on_access(self, key: str, entry: CacheEntry) -> None:
        """访问时的回调"""

    @abstractmethod
    def on_insert(self, key: str, entry: CacheEntry) -> None:
        """插入时的回调"""


class LRUStrategy(CacheStrategyBase):
    """LRU（最近最少使用）策略"""

    def __init__(self, config: CacheConfig) -> None:
        super().__init__(config)
        self.access_order: OrderedDict[str, bool] = OrderedDict()

    def should_evict(self, entries: dict[str, CacheEntry]) -> list[str]:
        """LRU驱逐策略"""
        if not self.config.max_size:
            return []

        if len(entries) <= self.config.max_size:
            return []

        # 按访问时间排序，驱逐最久未访问项
        sorted_keys = sorted(
            entries.keys(),
            key=lambda k: entries[k].last_access,
        )

        evict_count = len(entries) - self.config.max_size
        return sorted_keys[:evict_count]

    def on_access(self, key: str, entry: CacheEntry) -> None:
        """更新访问顺序"""
        with self._lock:
            if key in self.access_order:
                del self.access_order[key]
            self.access_order[key] = True

    def on_insert(self, key: str, entry: CacheEntry) -> None:
        """记录插入"""
        with self._lock:
            self.access_order[key] = True


class LFUStrategy(CacheStrategyBase):
    """LFU（最少使用频率）策略"""

    def should_evict(self, entries: dict[str, CacheEntry]) -> list[str]:
        """LFU驱逐策略"""
        if not self.config.max_size:
            return []

        if len(entries) <= self.config.max_size:
            return []

        # 按访问次数排序，驱逐访问次数最少的
        sorted_keys = sorted(
            entries.keys(),
            key=lambda k: entries[k].access_count,
        )

        evict_count = len(entries) - self.config.max_size
        return sorted_keys[:evict_count]

    def on_access(self, key: str, entry: CacheEntry) -> None:
        """LFU不需要特殊处理，访问次数在CacheEntry中维护"""

    def on_insert(self, key: str, entry: CacheEntry) -> None:
        """LFU不需要特殊处理"""


class FIFOStrategy(CacheStrategyBase):
    """FIFO（先进先出）策略"""

    def should_evict(self, entries: dict[str, CacheEntry]) -> list[str]:
        """FIFO驱逐策略"""
        if not self.config.max_size:
            return []

        if len(entries) <= self.config.max_size:
            return []

        # 按插入时间排序，驱逐最早插入的
        sorted_keys = sorted(
            entries.keys(),
            key=lambda k: entries[k].timestamp,
        )

        evict_count = len(entries) - self.config.max_size
        return sorted_keys[:evict_count]

    def on_access(self, key: str, entry: CacheEntry) -> None:
        """FIFO不关心访问"""

    def on_insert(self, key: str, entry: CacheEntry) -> None:
        """FIFO不需要特殊处理"""


class TTLStrategy(CacheStrategyBase):
    """TTL（基于时间）策略"""

    def should_evict(self, entries: dict[str, CacheEntry]) -> list[str]:
        """TTL驱逐策略 - 驱逐过期的条目"""
        expired_keys = []

        for key, entry in entries.items():
            if entry.is_expired():
                expired_keys.append(key)

        return expired_keys

    def on_access(self, key: str, entry: CacheEntry) -> None:
        """TTL不需要特殊处理"""

    def on_insert(self, key: str, entry: CacheEntry) -> None:
        """TTL不需要特殊处理"""


class AdaptiveStrategy(CacheStrategyBase):
    """自适应策略 - 根据访问模式动态调整"""

    def __init__(self, config: CacheConfig) -> None:
        super().__init__(config)
        self.hit_rate_window: list[float] = []
        self.window_size: int = 100
        self.current_strategy: CacheStrategyBase = LRUStrategy(config)
        self.strategy_performance: dict[str, list[float]] = defaultdict(list)

    def should_evict(self, entries: dict[str, CacheEntry]) -> list[str]:
        """自适应驱逐策略"""
        # 评估当前策略性能
        self._evaluate_strategy_performance()

        # 如果性能不佳，切换策略
        if self._should_switch_strategy():
            self._switch_strategy()

        return self.current_strategy.should_evict(entries)

    def on_access(self, key: str, entry: CacheEntry) -> None:
        """委托给当前策略"""
        self.current_strategy.on_access(key, entry)

    def on_insert(self, key: str, entry: CacheEntry) -> None:
        """委托给当前策略"""
        self.current_strategy.on_insert(key, entry)

    def _evaluate_strategy_performance(self):
        """评估策略性能"""
        # 这里可以实现更复杂的性能评估逻辑

    def _should_switch_strategy(self) -> bool:
        """判断是否应该切换策略"""
        # 简单的切换逻辑，实际可以更复杂
        return (
            len(self.hit_rate_window) > self.window_size
            and sum(self.hit_rate_window[-10:]) / 10 < self.config.adaptive_threshold
        )

    def _switch_strategy(self):
        """切换策略"""
        # 简单的策略切换逻辑
        if isinstance(self.current_strategy, LRUStrategy):
            self.current_strategy = LFUStrategy(self.config)
        else:
            self.current_strategy = LRUStrategy(self.config)

        self.logger.info("切换到策略 %s", type(self.current_strategy).__name__)


class CacheStrategyManager:
    """缓存策略管理器"""

    def __init__(self) -> None:
        self.logger = get_logger(self.__class__.__name__)
        self._lock = threading.RLock()
        self._strategies: dict[str, CacheStrategyBase] = {}
        self._configs: dict[str, CacheConfig] = {}

        # 策略工厂
        self._strategy_factories: dict[CacheStrategy, type[CacheStrategyBase]] = {
            CacheStrategy.LRU: LRUStrategy,
            CacheStrategy.LFU: LFUStrategy,
            CacheStrategy.FIFO: FIFOStrategy,
            CacheStrategy.TTL: TTLStrategy,
            CacheStrategy.ADAPTIVE: AdaptiveStrategy,
        }

    def register_config(self, config: CacheConfig) -> None:
        """注册缓存配置"""
        with self._lock:
            self._configs[config.name] = config

            # 创建对应的策略实例
            strategy_class = self._strategy_factories.get(config.strategy)
            if strategy_class:
                self._strategies[config.name] = strategy_class(config)
                self.logger.info("注册缓存策略: %s (%s)", config.name, config.strategy.value)
            else:
                self.logger.warning("未知的缓存策略 %s", config.strategy)

    def get_strategy(self, name: str) -> CacheStrategyBase | None:
        """获取缓存策略"""
        with self._lock:
            return self._strategies.get(name)

    def get_config(self, name: str) -> CacheConfig | None:
        """获取缓存配置"""
        with self._lock:
            return self._configs.get(name)

    def list_configs(self) -> list[CacheConfig]:
        """列出所有配置"""
        with self._lock:
            return list(self._configs.values())

    def remove_config(self, name: str) -> bool:
        """移除配置"""
        with self._lock:
            if name in self._configs:
                del self._configs[name]
                if name in self._strategies:
                    del self._strategies[name]
                self.logger.info("移除缓存配置: %s", name)
                return True
            return False

    def get_configs_by_level(self, level: CacheLevel) -> list[CacheConfig]:
        """按级别获取配置"""
        with self._lock:
            return [config for config in self._configs.values() if config.level == level]

    def get_configs_by_tags(self, tags: set[str]) -> list[CacheConfig]:
        """按标签获取配置"""
        with self._lock:
            return [config for config in self._configs.values() if config.tags.intersection(tags)]

    def create_default_configs(self) -> None:
        """创建默认配置"""
        default_configs = [
            # UI相关缓存
            CacheConfig(
                name="ui_service_status",
                level=CacheLevel.MEMORY,
                strategy=CacheStrategy.TTL,
                priority=CachePriority.HIGH,
                ttl_seconds=30,
                max_size=100,
                tags={"ui", "service", "status"},
                description="UI服务状态缓存",
            ),
            CacheConfig(
                name="ui_system_metrics",
                level=CacheLevel.MEMORY,
                strategy=CacheStrategy.TTL,
                priority=CachePriority.CRITICAL,
                ttl_seconds=15,
                max_size=50,
                tags={"ui", "system", "metrics"},
                description="UI系统指标缓存",
            ),
            CacheConfig(
                name="ui_chart_data",
                level=CacheLevel.PERSISTENT,
                strategy=CacheStrategy.LRU,
                priority=CachePriority.MEDIUM,
                ttl_seconds=300,
                max_size=50,
                compression=True,
                tags={"ui", "chart", "data"},
                description="UI图表数据缓存",
            ),
            # 数据相关缓存
            CacheConfig(
                name="market_data",
                level=CacheLevel.PERSISTENT,
                strategy=CacheStrategy.ADAPTIVE,
                priority=CachePriority.HIGH,
                ttl_seconds=3600,
                max_size=1000,
                compression=True,
                tags={"market", "data"},
                description="市场数据缓存",
            ),
            CacheConfig(
                name="technical_indicators",
                level=CacheLevel.PERSISTENT,
                strategy=CacheStrategy.LRU,
                priority=CachePriority.MEDIUM,
                ttl_seconds=1800,
                max_size=500,
                compression=True,
                tags={"indicators", "calculation"},
                description="技术指标计算缓存",
            ),
            # 会话相关缓存
            CacheConfig(
                name="user_session",
                level=CacheLevel.SESSION,
                strategy=CacheStrategy.TTL,
                priority=CachePriority.HIGH,
                ttl_seconds=1800,
                max_size=100,
                tags={"session", "user"},
                description="用户会话缓存",
            ),
        ]

        for config in default_configs:
            self.register_config(config)

        self.logger.info("创建了 %s 个默认缓存配置", len(default_configs))


class _CacheStrategyManagerHolder:
    manager: CacheStrategyManager | None = None


_CACHE_STRATEGY_MANAGER_HOLDER = _CacheStrategyManagerHolder()
_manager_lock = threading.Lock()


def get_cache_strategy_manager() -> CacheStrategyManager:
    """获取全局缓存策略管理器实例（单例模式）"""
    if _CACHE_STRATEGY_MANAGER_HOLDER.manager is None:
        with _manager_lock:
            if _CACHE_STRATEGY_MANAGER_HOLDER.manager is None:
                _CACHE_STRATEGY_MANAGER_HOLDER.manager = CacheStrategyManager()
                _CACHE_STRATEGY_MANAGER_HOLDER.manager.create_default_configs()

    return _CACHE_STRATEGY_MANAGER_HOLDER.manager
