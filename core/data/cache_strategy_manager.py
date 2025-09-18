"""统一缓存策略管理中心

整合系统中分散的缓存实现，提供统一的缓存策略配置和管理。
消除各服务独立的TTL配置，建立中心化的缓存治理机制。
"""

import hashlib
import json
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any

from core.interfaces.i_cache_manager import CacheStats, ICacheManager
from core.logging.log_config import get_logger


class CacheLevel(Enum):
    """缓存级别枚举"""

    MEMORY_ONLY = "memory_only"  # 仅内存缓存
    DISK_ONLY = "disk_only"  # 仅磁盘缓存
    HYBRID = "hybrid"  # 混合缓存（内存+磁盘）
    DISTRIBUTED = "distributed"  # 分布式缓存（Redis等）


class CachePriority(Enum):
    """缓存优先级枚举"""

    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


@dataclass
class CacheStrategy:
    """缓存策略配置"""

    name: str
    ttl_seconds: int
    level: CacheLevel
    priority: CachePriority
    max_size: int | None = None
    eviction_policy: str = "lru"  # lru, lfu, fifo
    compression: bool = False
    serialization: str = "pickle"  # pickle, json, msgpack
    tags: list[str] = field(default_factory=list)
    description: str = ""

    def __post_init__(self):
        """验证配置参数"""
        if self.ttl_seconds <= 0:
            raise ValueError(f"TTL必须大于0: {self.ttl_seconds}")
        if self.max_size is not None and self.max_size <= 0:
            raise ValueError(f"最大大小必须大于0: {self.max_size}")


@dataclass
class CacheMetrics:
    """缓存指标统计"""

    strategy_name: str
    hits: int = 0
    misses: int = 0
    evictions: int = 0
    memory_usage: int = 0
    disk_usage: int = 0
    last_access: datetime | None = None
    created_at: datetime = field(default_factory=datetime.now)

    @property
    def hit_rate(self) -> float:
        """命中率"""
        total = self.hits + self.misses
        return self.hits / total if total > 0 else 0.0

    @property
    def total_usage(self) -> int:
        """总使用量"""
        return self.memory_usage + self.disk_usage


class UnifiedCacheManager(ICacheManager):
    """统一缓存管理器实现

    实现ICacheManager接口，提供统一的缓存操作。
    """

    def __init__(self, strategy: CacheStrategy):
        self.strategy = strategy
        self.logger = get_logger(f"UnifiedCacheManager_{strategy.name}")
        self._lock = threading.RLock()

        # 内存缓存
        self.memory_cache: dict[str, dict[str, Any]] = {}

        # 磁盘缓存目录
        self.disk_cache_dir = Path(f"cache/{strategy.name}")

        # 统计信息
        self.hit_count = 0
        self.miss_count = 0

        # 确保磁盘缓存目录存在
        self._ensure_disk_cache_dir()

    def get(self, key: str) -> Any | None:
        """获取缓存数据"""
        with self._lock:
            # 检查内存缓存
            if key in self.memory_cache:
                entry = self.memory_cache[key]
                if not self._is_expired(entry):
                    self.hit_count += 1
                    return entry["data"]
                else:
                    # 过期，删除内存缓存
                    del self.memory_cache[key]

            # 检查磁盘缓存（如果启用）
            if self.strategy.level in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
                disk_data = self._load_from_disk(key)
                if disk_data and not self._is_expired(disk_data):
                    # 加载到内存缓存
                    if self.strategy.level == CacheLevel.HYBRID:
                        self.memory_cache[key] = disk_data
                    self.hit_count += 1
                    return disk_data["data"]

            self.miss_count += 1
            return None

    def set(self, key: str, value: Any, ttl: int | None = None) -> bool:
        """设置缓存数据"""
        try:
            entry = {
                "data": value,
                "timestamp": datetime.now(),
                "ttl": ttl or self.strategy.ttl_seconds
            }

            with self._lock:
                # 内存缓存
                if self.strategy.level in [CacheLevel.MEMORY_ONLY, CacheLevel.HYBRID]:
                    self.memory_cache[key] = entry

                # 磁盘缓存
                if self.strategy.level in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
                    self._save_to_disk(key, entry)

            return True
        except Exception as e:
            self.logger.error(f"设置缓存失败 {key}: {e}")
            return False

    def delete(self, key: str) -> bool:
        """删除缓存数据"""
        try:
            with self._lock:
                # 删除内存缓存
                if key in self.memory_cache:
                    del self.memory_cache[key]

                # 删除磁盘缓存
                if self.strategy.level in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
                    self._remove_from_disk(key)

            return True
        except Exception as e:
            self.logger.error(f"删除缓存失败 {key}: {e}")
            return False

    def clear(self, pattern: str | None = None) -> bool:
        """清理缓存"""
        try:
            with self._lock:
                if pattern:
                    # 清理匹配模式的缓存
                    keys_to_remove = [k for k in self.memory_cache.keys() if pattern in k]
                    for key in keys_to_remove:
                        del self.memory_cache[key]
                        if self.strategy.level in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
                            self._remove_from_disk(key)
                else:
                    # 清理所有缓存
                    self.memory_cache.clear()

                    if self.strategy.level in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
                        disk_files = list(self.disk_cache_dir.glob("*.json"))
                        for cache_file in disk_files:
                            cache_file.unlink(missing_ok=True)

            return True
        except Exception as e:
            self.logger.error(f"清理缓存失败: {e}")
            return False

    def exists(self, key: str) -> bool:
        """检查缓存是否存在"""
        with self._lock:
            # 检查内存缓存
            if key in self.memory_cache:
                entry = self.memory_cache[key]
                if not self._is_expired(entry):
                    return True
                else:
                    del self.memory_cache[key]

            # 检查磁盘缓存
            if self.strategy.level in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
                disk_data = self._load_from_disk(key)
                if disk_data and not self._is_expired(disk_data):
                    return True

            return False

    def get_many(self, keys: list[str]) -> dict[str, Any]:
        """批量获取缓存"""
        result = {}
        for key in keys:
            value = self.get(key)
            if value is not None:
                result[key] = value
        return result

    def set_many(self, mapping: dict[str, Any], ttl: int | None = None) -> bool:
        """批量设置缓存"""
        try:
            for key, value in mapping.items():
                if not self.set(key, value, ttl):
                    return False
            return True
        except Exception as e:
            self.logger.error(f"批量设置缓存失败: {e}")
            return False

    def delete_many(self, keys: list[str]) -> int:
        """批量删除缓存"""
        deleted_count = 0
        for key in keys:
            if self.delete(key):
                deleted_count += 1
        return deleted_count

    def get_ttl(self, key: str) -> int | None:
        """获取缓存剩余过期时间"""
        with self._lock:
            entry = None

            # 检查内存缓存
            if key in self.memory_cache:
                entry = self.memory_cache[key]
            # 检查磁盘缓存
            elif self.strategy.level in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
                entry = self._load_from_disk(key)

            if entry and "timestamp" in entry and "ttl" in entry:
                age = (datetime.now() - entry["timestamp"]).total_seconds()
                remaining = entry["ttl"] - age
                return int(remaining) if remaining > 0 else 0

            return None

    def set_ttl(self, key: str, ttl: int | timedelta) -> bool:
        """设置缓存过期时间"""
        if isinstance(ttl, timedelta):
            ttl = int(ttl.total_seconds())

        with self._lock:
            # 更新内存缓存TTL
            if key in self.memory_cache:
                self.memory_cache[key]["ttl"] = ttl
                self.memory_cache[key]["timestamp"] = datetime.now()

                # 同步到磁盘缓存
                if self.strategy.level in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
                    self._save_to_disk(key, self.memory_cache[key])
                return True

            # 仅磁盘缓存的情况
            elif self.strategy.level in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
                entry = self._load_from_disk(key)
                if entry:
                    entry["ttl"] = ttl
                    entry["timestamp"] = datetime.now()
                    self._save_to_disk(key, entry)
                    return True

            return False

    def get_stats(self) -> CacheStats:
        """获取缓存统计信息"""
        with self._lock:
            memory_size = sum(len(str(entry["data"])) for entry in self.memory_cache.values())
            disk_entries = 0

            if self.strategy.level in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
                disk_files = list(self.disk_cache_dir.glob("*.json"))
                disk_entries = len(disk_files)

            total_requests = self.hit_count + self.miss_count
            hit_rate = self.hit_count / total_requests if total_requests > 0 else 0.0

            return CacheStats(
                hits=self.hit_count,
                misses=self.miss_count,
                hit_rate=hit_rate,
                miss_rate=1.0 - hit_rate,
                total_keys=len(self.memory_cache) + disk_entries,
                memory_usage=memory_size,
                memory_entries=len(self.memory_cache),
                disk_entries=disk_entries,
                total_memory_size=memory_size,
                total_disk_size=0,  # 暂时设为0，后续可以添加磁盘大小统计
                evictions=0,  # 暂时设为0，后续可以添加驱逐统计
                last_cleanup=None,  # 暂时设为None，后续可以添加清理时间统计
            )

    def get_size(self) -> int:
        """获取缓存大小"""
        with self._lock:
            disk_entries = 0
            if self.strategy.level in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
                disk_files = list(self.disk_cache_dir.glob("*.json"))
                disk_entries = len(disk_files)
            return len(self.memory_cache) + disk_entries

    def health_check(self) -> dict[str, Any]:
        """健康检查"""
        try:
            # 测试基本操作
            test_key = "__health_check__"
            test_value = "ok"

            # 测试写入
            write_ok = self.set(test_key, test_value, 60)

            # 测试读取
            read_value = self.get(test_key) if write_ok else None
            read_ok = read_value == test_value

            # 测试删除
            delete_ok = self.delete(test_key) if read_ok else False

            return {
                "status": "healthy" if (write_ok and read_ok and delete_ok) else "unhealthy",
                "write_ok": write_ok,
                "read_ok": read_ok,
                "delete_ok": delete_ok,
                "strategy": self.strategy.name,
                "level": self.strategy.level.value,
                "timestamp": datetime.now().isoformat(),
            }
        except Exception as e:
            return {
                "status": "error",
                "error": str(e),
                "strategy": self.strategy.name,
                "timestamp": datetime.now().isoformat(),
            }

    def clear_pattern(self, pattern: str) -> int:
        """根据模式清除缓存"""
        cleared_count = 0

        with self._lock:
            # 清理内存缓存
            keys_to_remove = []
            for key in self.memory_cache.keys():
                if self._match_pattern(key, pattern):
                    keys_to_remove.append(key)

            for key in keys_to_remove:
                del self.memory_cache[key]
                cleared_count += 1

            # 清理磁盘缓存
            if self.strategy.level in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
                for cache_file in self.disk_cache_dir.glob("*.json"):
                    # 从文件名反推原始key（这里简化处理）
                    if self._match_pattern(cache_file.stem, pattern):
                        cache_file.unlink(missing_ok=True)
                        cleared_count += 1

        return cleared_count

    def _match_pattern(self, key: str, pattern: str) -> bool:
        """简单的模式匹配"""
        import fnmatch

        return fnmatch.fnmatch(key, pattern)

    def _is_expired(self, entry: dict[str, Any]) -> bool:
        """检查缓存是否过期"""
        if "timestamp" not in entry or "ttl" not in entry:
            return True

        age = (datetime.now() - entry["timestamp"]).total_seconds()
        return age > entry["ttl"]

    def _load_from_disk(self, key: str) -> dict[str, Any] | None:
        """从磁盘加载缓存"""
        if self.strategy.level not in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
            return None

        try:
            cache_file = self.disk_cache_dir / f"{self._safe_filename(key)}.json"
            if cache_file.exists():
                with open(cache_file, encoding="utf-8") as f:
                    data = json.load(f)
                    # 反序列化时间戳
                    if "timestamp" in data:
                        data["timestamp"] = datetime.fromisoformat(data["timestamp"])
                    return data
        except Exception as e:
            self.logger.warning(f"加载磁盘缓存失败 {key}: {e}")
        return None

    def _save_to_disk(self, key: str, entry: dict[str, Any]) -> None:
        """保存到磁盘缓存"""
        if self.strategy.level not in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
            return

        try:
            # 确保目录存在
            self._ensure_disk_cache_dir()

            cache_file = self.disk_cache_dir / f"{self._safe_filename(key)}.json"
            # 序列化时间戳
            serializable_entry = entry.copy()
            if "timestamp" in serializable_entry:
                serializable_entry["timestamp"] = serializable_entry["timestamp"].isoformat()

            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump(serializable_entry, f, ensure_ascii=False, indent=2, default=str)
        except Exception as e:
            self.logger.warning(f"保存磁盘缓存失败 {key}: {e}")

    def _remove_from_disk(self, key: str) -> None:
        """从磁盘删除缓存"""
        try:
            cache_file = self.disk_cache_dir / f"{self._safe_filename(key)}.json"
            cache_file.unlink(missing_ok=True)
        except Exception as e:
            self.logger.warning(f"删除磁盘缓存失败 {key}: {e}")

    def _safe_filename(self, key: str) -> str:
        """生成安全的文件名（使用SHA256替代MD5）"""
        return hashlib.sha256(key.encode()).hexdigest()

    def _ensure_disk_cache_dir(self):
        """确保磁盘缓存目录存在"""
        if self.strategy.level in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
            try:
                self.disk_cache_dir.mkdir(parents=True, exist_ok=True)
                self.logger.debug(f"磁盘缓存目录已创建: {self.disk_cache_dir}")
            except Exception as e:
                self.logger.error(f"创建磁盘缓存目录失败: {e}")


class CacheStrategyManager:
    """统一缓存策略管理器

    功能：
    1. 中心化管理所有缓存策略配置
    2. 提供统一的缓存操作接口
    3. 支持动态策略调整和热更新
    4. 提供缓存性能监控和统计
    5. 支持缓存预热和批量操作
    """

    def __init__(self, config_path: str | None = None):
        self.logger = get_logger(__name__)
        self._lock = threading.RLock()

        # 策略配置存储
        self._strategies: dict[str, CacheStrategy] = {}
        self._metrics: dict[str, CacheMetrics] = {}
        self._cache_instances: dict[str, UnifiedCacheManager] = {}

        # 配置文件路径
        self._config_path = config_path or "config/cache_strategies.json"

        # 初始化默认策略
        self._initialize_default_strategies()

        # 加载配置文件
        self._load_strategies_from_config()

        self.logger.info(f"缓存策略管理器初始化完成，加载了 {len(self._strategies)} 个策略")

    def _initialize_default_strategies(self):
        """初始化默认缓存策略"""
        default_strategies = {
            # 数据状态相关缓存
            "data_status": CacheStrategy(
                name="data_status",
                ttl_seconds=300,  # 5分钟
                level=CacheLevel.HYBRID,
                priority=CachePriority.HIGH,
                max_size=500,  # 从1000优化到500
                tags=["data", "status"],
                description="数据状态信息缓存",
            ),
            # 任务状态缓存
            "task_status": CacheStrategy(
                name="task_status",
                ttl_seconds=120,  # 2分钟
                level=CacheLevel.MEMORY_ONLY,
                priority=CachePriority.HIGH,
                max_size=300,  # 从500优化到300
                tags=["task", "status"],
                description="任务状态缓存",
            ),
            # 下载进度缓存
            "download_progress": CacheStrategy(
                name="download_progress",
                ttl_seconds=60,  # 1分钟
                level=CacheLevel.MEMORY_ONLY,
                priority=CachePriority.CRITICAL,
                max_size=100,  # 从200优化到100
                tags=["download", "progress"],
                description="下载进度缓存",
            ),
            # 缺口分析缓存
            "gap_analysis": CacheStrategy(
                name="gap_analysis",
                ttl_seconds=1800,  # 30分钟
                level=CacheLevel.HYBRID,
                priority=CachePriority.MEDIUM,
                max_size=100,
                compression=True,
                tags=["gap", "analysis"],
                description="缺口分析结果缓存",
            ),
            # 元数据缓存
            "metadata": CacheStrategy(
                name="metadata",
                ttl_seconds=3600,  # 1小时（从24小时优化）
                level=CacheLevel.HYBRID,
                priority=CachePriority.MEDIUM,
                max_size=50,
                tags=["metadata"],
                description="元数据缓存",
            ),
            # UI状态缓存
            "ui_status": CacheStrategy(
                name="ui_status",
                ttl_seconds=300,  # 5分钟
                level=CacheLevel.MEMORY_ONLY,
                priority=CachePriority.LOW,
                max_size=100,
                tags=["ui", "status"],
                description="UI状态缓存",
            ),
            # 指标计算缓存
            "indicators": CacheStrategy(
                name="indicators",
                ttl_seconds=3600,  # 1小时
                level=CacheLevel.HYBRID,
                priority=CachePriority.MEDIUM,
                max_size=200,
                compression=True,
                tags=["indicators", "calculation"],
                description="技术指标计算缓存",
            ),
            # 市场状态缓存
            "market_state": CacheStrategy(
                name="market_state",
                ttl_seconds=300,  # 5分钟
                level=CacheLevel.DISTRIBUTED,
                priority=CachePriority.HIGH,
                max_size=50,
                tags=["market", "state"],
                description="市场状态缓存",
            ),
        }

        for name, strategy in default_strategies.items():
            self._strategies[name] = strategy
            self._metrics[name] = CacheMetrics(strategy_name=name)

    def _load_strategies_from_config(self):
        """从配置文件加载策略"""
        config_file = Path(self._config_path)
        if not config_file.exists():
            self.logger.info(f"配置文件不存在，使用默认策略: {self._config_path}")
            return

        try:
            with open(config_file, encoding="utf-8") as f:
                config_data = json.load(f)

            for name, strategy_data in config_data.get("strategies", {}).items():
                try:
                    # 处理字符串到枚举的转换
                    level_value = strategy_data["level"]
                    priority_value = strategy_data["priority"]

                    # 安全处理priority值的类型转换
                    if isinstance(priority_value, str):
                        priority_str = priority_value.upper()
                    elif isinstance(priority_value, int):
                        # 如果是整数，转换为对应的枚举名称
                        priority_mapping = {1: "LOW", 2: "MEDIUM", 3: "HIGH", 4: "CRITICAL"}
                        priority_str = priority_mapping.get(priority_value, "MEDIUM")
                    else:
                        priority_str = str(priority_value).upper()

                    strategy = CacheStrategy(
                        name=name,
                        ttl_seconds=strategy_data["ttl_seconds"],
                        level=CacheLevel(level_value),
                        priority=CachePriority[priority_str],
                        max_size=strategy_data.get("max_size"),
                        eviction_policy=strategy_data.get("eviction_policy", "lru"),
                        compression=strategy_data.get("compression", False),
                        serialization=strategy_data.get("serialization", "pickle"),
                        tags=strategy_data.get("tags", []),
                        description=strategy_data.get("description", ""),
                    )
                    self._strategies[name] = strategy
                    if name not in self._metrics:
                        self._metrics[name] = CacheMetrics(strategy_name=name)
                    self.logger.debug(f"加载缓存策略: {name}")
                except Exception as e:
                    self.logger.error(f"加载策略失败 {name}: {e}")

        except Exception as e:
            self.logger.error(f"加载配置文件失败: {e}")

    def save_strategies_to_config(self):
        """保存策略到配置文件"""
        config_data = {"strategies": {}, "updated_at": datetime.now().isoformat()}

        for name, strategy in self._strategies.items():
            config_data["strategies"][name] = {
                "ttl_seconds": strategy.ttl_seconds,
                "level": strategy.level.value,
                "priority": strategy.priority.value,
                "max_size": strategy.max_size,
                "eviction_policy": strategy.eviction_policy,
                "compression": strategy.compression,
                "serialization": strategy.serialization,
                "tags": strategy.tags,
                "description": strategy.description,
            }

        config_file = Path(self._config_path)
        config_file.parent.mkdir(parents=True, exist_ok=True)

        try:
            with open(config_file, "w", encoding="utf-8") as f:
                json.dump(config_data, f, indent=2, ensure_ascii=False)
            self.logger.info(f"策略配置已保存到: {self._config_path}")
        except Exception as e:
            self.logger.error(f"保存配置文件失败: {e}")

    def get_strategy(self, name: str) -> CacheStrategy | None:
        """获取缓存策略"""
        with self._lock:
            return self._strategies.get(name)

    def register_strategy(self, strategy: CacheStrategy) -> bool:
        """注册新的缓存策略"""
        try:
            with self._lock:
                self._strategies[strategy.name] = strategy
                if strategy.name not in self._metrics:
                    self._metrics[strategy.name] = CacheMetrics(strategy_name=strategy.name)
                self.logger.info(f"注册缓存策略: {strategy.name}")
                return True
        except Exception as e:
            self.logger.error(f"注册策略失败 {strategy.name}: {e}")
            return False

    def add_strategy(self, strategy: CacheStrategy) -> bool:
        """添加缓存策略（register_strategy的别名）"""
        return self.register_strategy(strategy)

    def update_strategy(self, name: str, strategy_or_kwargs=None, **kwargs) -> bool:
        """更新缓存策略

        Args:
            name: 策略名称
            strategy_or_kwargs: 可以是CacheStrategy对象或关键字参数
            **kwargs: 额外的关键字参数
        """
        try:
            with self._lock:
                if name not in self._strategies:
                    self.logger.warning(f"策略不存在: {name}")
                    return False

                current_strategy = self._strategies[name]

                # 如果传入的是CacheStrategy对象
                if isinstance(strategy_or_kwargs, CacheStrategy):
                    self._strategies[name] = strategy_or_kwargs
                    self.logger.info(f"替换缓存策略: {name}")
                    return True

                # 否则按关键字参数处理
                update_kwargs = kwargs.copy()
                if isinstance(strategy_or_kwargs, dict):
                    update_kwargs.update(strategy_or_kwargs)
                elif strategy_or_kwargs is not None:
                    self.logger.warning(f"无效的策略更新参数类型: {type(strategy_or_kwargs)}")
                    return False

                # 更新策略属性
                for key, value in update_kwargs.items():
                    if hasattr(current_strategy, key):
                        setattr(current_strategy, key, value)
                    else:
                        self.logger.warning(f"未知策略属性: {key}")

                self.logger.info(f"更新缓存策略: {name}")
                return True
        except Exception as e:
            self.logger.error(f"更新策略失败 {name}: {e}")
            return False

    def remove_strategy(self, name: str) -> bool:
        """移除缓存策略"""
        try:
            with self._lock:
                if name not in self._strategies:
                    self.logger.warning(f"策略不存在，无法移除: {name}")
                    return False

                del self._strategies[name]
                if name in self._metrics:
                    del self._metrics[name]
                if name in self._cache_instances:
                    del self._cache_instances[name]
                self.logger.info(f"移除缓存策略: {name}")
                return True
        except Exception as e:
            self.logger.error(f"移除策略失败 {name}: {e}")
            return False

    def get_ttl_for_strategy(self, strategy_name: str, default: int = 3600) -> int:
        """获取策略的TTL配置"""
        strategy = self.get_strategy(strategy_name)
        return strategy.ttl_seconds if strategy else default

    def get_cache_level_for_strategy(self, strategy_name: str) -> CacheLevel | None:
        """获取策略的缓存级别"""
        strategy = self.get_strategy(strategy_name)
        return strategy.level if strategy else None

    def list_strategies(self, tags: list[str] | None = None) -> list[CacheStrategy]:
        """列出所有策略，可按标签过滤"""
        with self._lock:
            strategies = list(self._strategies.values())

            if tags:
                filtered_strategies = []
                for strategy in strategies:
                    if any(tag in strategy.tags for tag in tags):
                        filtered_strategies.append(strategy)
                return filtered_strategies

            return strategies

    def save_config(self):
        """保存当前策略配置到文件"""
        try:
            config_data = {
                "strategies": {},
                "global_settings": {"default_ttl": 600, "max_memory_usage": 1073741824},
                "metadata": {"version": "1.0", "updated_at": datetime.now().isoformat()},
            }

            with self._lock:
                for name, strategy in self._strategies.items():
                    config_data["strategies"][name] = {
                        "name": strategy.name,
                        "ttl_seconds": strategy.ttl_seconds,
                        "level": strategy.level.value,
                        "priority": strategy.priority.name.lower(),
                        "max_size": strategy.max_size,
                        "eviction_policy": strategy.eviction_policy,
                        "compression": strategy.compression,
                        "serialization": strategy.serialization,
                        "tags": strategy.tags,
                        "description": strategy.description,
                    }

            config_file = Path(self._config_path)
            config_file.parent.mkdir(parents=True, exist_ok=True)

            with open(config_file, "w", encoding="utf-8") as f:
                json.dump(config_data, f, ensure_ascii=False, indent=2)

            self.logger.info(f"配置已保存到: {self._config_path}")

        except Exception as e:
            self.logger.error(f"保存配置失败: {e}")
            raise

    def get_metrics(self, strategy_name: str) -> CacheMetrics | None:
        """获取策略的性能指标"""
        with self._lock:
            return self._metrics.get(strategy_name)

    def update_metrics(
        self,
        strategy_name: str,
        hits: int = 0,
        misses: int = 0,
        evictions: int = 0,
        memory_usage: int = 0,
        disk_usage: int = 0,
    ):
        """更新策略的性能指标"""
        with self._lock:
            # 如果没有传入具体参数，从缓存实例获取统计数据
            # 检查是否需要从缓存实例获取统计数据
            if (hits == 0 and misses == 0 and evictions == 0 and
                memory_usage == 0 and disk_usage == 0):
                cache_instance = self._cache_instances.get(strategy_name)
                if cache_instance:
                    stats = cache_instance.get_stats()
                    # CacheStats没有hits/misses字段，需要从缓存实例直接获取
                    hits = getattr(cache_instance, "hit_count", 0)
                    misses = getattr(cache_instance, "miss_count", 0)
                    memory_usage = stats.memory_usage
                    disk_usage = 0  # 暂时设为0，因为CacheStats中没有disk_usage字段

            if strategy_name not in self._metrics:
                self._metrics[strategy_name] = CacheMetrics(
                    strategy_name=strategy_name,
                    hits=0,
                    misses=0,
                    evictions=0,
                    memory_usage=0,
                    disk_usage=0,
                    last_access=datetime.now(),
                )

            metrics = self._metrics[strategy_name]
            metrics.hits = hits  # 使用绝对值而不是累加
            metrics.misses = misses
            metrics.evictions = evictions
            metrics.memory_usage = memory_usage
            metrics.disk_usage = disk_usage
            metrics.last_access = datetime.now()

    def get_all_metrics(self) -> dict[str, CacheMetrics]:
        """获取所有策略的性能指标"""
        with self._lock:
            return self._metrics.copy()

    def register_cache_instance(self, strategy_name: str, cache_instance: UnifiedCacheManager):
        """注册缓存实例"""
        with self._lock:
            self._cache_instances[strategy_name] = cache_instance
            self.logger.debug(f"注册缓存实例: {strategy_name}")

    def get_cache_instance(self, strategy_name: str) -> UnifiedCacheManager | None:
        """获取缓存实例"""
        with self._lock:
            if strategy_name not in self._cache_instances:
                strategy = self.get_strategy(strategy_name)
                if strategy:
                    # 导入事件感知缓存管理器
                    from core.data.event_aware_unified_cache_manager import (
                        EventAwareUnifiedCacheManager,
                    )
                    self._cache_instances[strategy_name] = EventAwareUnifiedCacheManager(strategy)
                    self.logger.info(f"为策略 {strategy_name} 创建事件感知缓存实例")
            return self._cache_instances.get(strategy_name)

    def get_cache_manager(self, strategy_name: str) -> UnifiedCacheManager | None:
        """获取缓存管理器（别名方法，与get_cache_instance相同）"""
        return self.get_cache_instance(strategy_name)

    def cleanup_expired_strategies(self) -> int:
        """清理过期的策略指标"""
        cleaned_count = 0
        current_time = datetime.now()

        with self._lock:
            expired_strategies = []
            for name, metrics in self._metrics.items():
                # 检查是否超过24小时未访问
                if (metrics.last_access and
                    (current_time - metrics.last_access).total_seconds() > 86400):
                    expired_strategies.append(name)

            for name in expired_strategies:
                if name not in self._strategies:  # 只清理未注册的策略指标
                    del self._metrics[name]
                    cleaned_count += 1

        if cleaned_count > 0:
            self.logger.info(f"清理了 {cleaned_count} 个过期策略指标")

        return cleaned_count

    def get_strategy_summary(self) -> dict[str, Any]:
        """获取策略摘要信息"""
        with self._lock:
            summary = {
                "total_strategies": len(self._strategies),
                "strategies_by_level": {},
                "strategies_by_priority": {},
                "total_metrics": len(self._metrics),
                "active_cache_instances": len(self._cache_instances),
            }

            # 按级别统计
            for strategy in self._strategies.values():
                level = strategy.level.value
                summary["strategies_by_level"][level] = (
                    summary["strategies_by_level"].get(level, 0) + 1
                )

                priority = strategy.priority.name
                summary["strategies_by_priority"][priority] = (
                    summary["strategies_by_priority"].get(priority, 0) + 1
                )

            return summary

    def validate_all_strategies(self) -> dict[str, list[str]]:
        """验证所有策略配置"""
        validation_results = {"valid": [], "invalid": [], "warnings": []}

        with self._lock:
            for name, strategy in self._strategies.items():
                try:
                    # 基本验证
                    if strategy.ttl_seconds <= 0:
                        validation_results["invalid"].append(f"{name}: TTL必须大于0")
                        continue

                    if strategy.max_size is not None and strategy.max_size <= 0:
                        validation_results["invalid"].append(f"{name}: 最大大小必须大于0")
                        continue

                    # 警告检查
                    if strategy.ttl_seconds > 86400:  # 超过24小时
                        validation_results["warnings"].append(f"{name}: TTL过长可能影响数据新鲜度")

                    if strategy.level == CacheLevel.MEMORY_ONLY and strategy.max_size is None:
                        validation_results["warnings"].append(f"{name}: 内存缓存建议设置最大大小")

                    validation_results["valid"].append(name)

                except Exception as e:
                    validation_results["invalid"].append(f"{name}: {str(e)}")

        return validation_results

    def clear_all(self) -> int:
        """清理所有缓存实例的数据

        Returns:
            清理的缓存实例数量
        """
        cleared_count = 0

        with self._lock:
            for strategy_name, cache_instance in self._cache_instances.items():
                try:
                    cache_instance.clear()
                    cleared_count += 1
                    self.logger.debug(f"清理缓存实例: {strategy_name}")
                except Exception as e:
                    self.logger.error(f"清理缓存实例失败 {strategy_name}: {e}")

            # 重置所有指标
            for metrics in self._metrics.values():
                metrics.hits = 0
                metrics.misses = 0
                metrics.evictions = 0
                metrics.memory_usage = 0
                metrics.disk_usage = 0

        if cleared_count > 0:
            self.logger.info(f"清理了 {cleared_count} 个缓存实例")

        return cleared_count


# 全局缓存策略管理器实例
_cache_strategy_manager: CacheStrategyManager | None = None
_manager_lock = threading.Lock()


def get_cache_strategy_manager() -> CacheStrategyManager:
    """获取全局缓存策略管理器实例（单例模式）"""
    global _cache_strategy_manager

    if _cache_strategy_manager is None:
        with _manager_lock:
            if _cache_strategy_manager is None:
                _cache_strategy_manager = CacheStrategyManager()

    return _cache_strategy_manager


def reset_cache_strategy_manager():
    """重置全局缓存策略管理器（主要用于测试）"""
    global _cache_strategy_manager
    with _manager_lock:
        _cache_strategy_manager = None


# 创建全局实例供其他模块导入
cache_strategy_manager = get_cache_strategy_manager()
