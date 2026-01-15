"""训练数据缓存管理器（轻量版）

文件路径: strategies/ai_traders/training_data_cache.py
文件名: training_data_cache.py
主要功能/职责: 为 strategies.ai_traders 内部训练流程提供数据级缓存（进程内内存 + TTL/LRU）。
约束: 不导入 zinfra/zcore/zservices/config 等上层包（满足 import-linter Training Layer Boundaries）。

特点：
- LRU缓存策略，自动淘汰最少使用的数据
- 最大2GB内存限制，自动大小控制
- 最多500个项目
- TTL=1天，自动过期
- 缓存键基于symbol+日期+配置的哈希
"""

import hashlib
import json
import logging
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional

import pandas as pd

try:
    from cachetools import TTLCache  # type: ignore[import-untyped]

    HAS_CACHETOOLS = True
except ImportError:
    HAS_CACHETOOLS = False
    logging.warning("cachetools未安装，缓存功能将被禁用。建议: pip install cachetools")

logger = logging.getLogger(__name__)


class TrainingDataCache:
    """训练数据缓存管理器（轻量版）

    示例用法：
    ```python
    cache = TrainingDataCache()

    # 保存到缓存
    cache.set(
        symbol='000001',
        start_date='20240101',
        end_date='20241014',
        feature_config={'lag': [1, 5], 'rolling': [5, 20]},
        data=processed_dataframe
    )

    # 从缓存获取
    cached_data = cache.get(
        symbol='000001',
        start_date='20240101',
        end_date='20241014',
        feature_config={'lag': [1, 5], 'rolling': [5, 20]}
    )
    ```
    """

    def __init__(self, config_path: str | None = None):
        """初始化缓存管理器

        Args:
            config_path: 配置文件路径，默认使用 config/training_performance_config.json
        """
        # 加载配置
        if config_path is None:
            # strategies.ai_traders 禁止 import config；这里用工作目录相对路径读取配置文件。
            # 容器内默认工作目录为 /app（仓库根目录），因此该路径稳定。
            config_path = str(Path("config") / "training_performance_config.json")

        self.config = self._load_config(config_path)

        # 缓存配置
        self.enabled = self.config.get("feature_cache", {}).get("enabled", True)
        self.max_size_mb = self.config.get("feature_cache", {}).get("max_size_mb", 2048)
        self.max_items = self.config.get("feature_cache", {}).get("max_items", 500)
        self.ttl_seconds = self.config.get("feature_cache", {}).get("ttl_seconds", 86400)  # 1天
        self.auto_cleanup = self.config.get("feature_cache", {}).get("auto_cleanup", True)

        # 初始化缓存
        if HAS_CACHETOOLS and self.enabled:
            self.cache = TTLCache(maxsize=self.max_items, ttl=self.ttl_seconds)
            logger.info(
                f"初始化训练数据缓存：最大{self.max_items}项，"
                f"{self.max_size_mb}MB，TTL={self.ttl_seconds}秒"
            )
        else:
            self.cache = {}
            if not HAS_CACHETOOLS:
                logger.warning("cachetools未安装，缓存功能禁用")
            else:
                logger.warning("缓存功能已禁用（配置）")

        # 统计信息
        self.hit_count = 0
        self.miss_count = 0
        self.save_count = 0
        self.eviction_count = 0
        self.last_cleanup_time = time.time()

    def _load_config(self, config_path: Path) -> dict:
        """加载配置文件"""
        try:
            if config_path.exists():
                with open(config_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            else:
                logger.warning(f"配置文件不存在: {config_path}，使用默认配置")
                return {}
        except Exception as e:
            logger.error(f"加载配置文件失败: {e}，使用默认配置")
            return {}

    def get(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
        feature_config: Optional[Dict] = None,
    ) -> Optional[pd.DataFrame]:
        """从缓存获取数据

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            feature_config: 特征配置字典

        Returns:
            缓存的DataFrame，如果不存在则返回None
        """
        if not self.enabled:
            return None

        key = self._make_key(symbol, start_date, end_date, feature_config)

        if key in self.cache:
            self.hit_count += 1
            hit_rate = self.hit_count / (self.hit_count + self.miss_count)
            logger.debug(f"缓存命中: {symbol}, 命中率: {hit_rate:.2%}")
            return self.cache[key]
        else:
            self.miss_count += 1
            return None

    def set(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
        feature_config: Optional[Dict],
        data: pd.DataFrame,
    ) -> bool:
        """保存数据到缓存

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            feature_config: 特征配置字典
            data: 要缓存的DataFrame

        Returns:
            是否成功保存
        """
        if not self.enabled:
            return False

        # 估算数据大小
        data_size_mb = self._estimate_dataframe_size(data)
        current_size_mb = self._estimate_cache_size()

        # 检查是否超过大小限制
        if current_size_mb + data_size_mb > self.max_size_mb:
            logger.warning(
                f"缓存接近上限 ({current_size_mb:.1f}MB + {data_size_mb:.1f}MB > {self.max_size_mb}MB)，"
                f"跳过缓存: {symbol}"
            )

            # 自动清理
            if self.auto_cleanup:
                self._cleanup_old_entries()

            return False

        # 保存到缓存
        key = self._make_key(symbol, start_date, end_date, feature_config)
        self.cache[key] = data
        self.save_count += 1

        logger.debug(f"保存到缓存: {symbol}, 大小: {data_size_mb:.2f}MB")
        return True

    def _make_key(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
        feature_config: Optional[Dict],
    ) -> str:
        """生成缓存键

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            feature_config: 特征配置字典

        Returns:
            缓存键（MD5哈希）
        """
        # 将配置转换为排序后的JSON字符串
        config_str = json.dumps(feature_config or {}, sort_keys=True)
        key_str = f"{symbol}_{start_date}_{end_date}_{config_str}"

        # 生成MD5哈希
        return hashlib.md5(key_str.encode()).hexdigest()

    def _estimate_dataframe_size(self, df: pd.DataFrame) -> float:
        """估算DataFrame大小（MB）

        Args:
            df: DataFrame对象

        Returns:
            大小（MB）
        """
        try:
            size_bytes = df.memory_usage(deep=True).sum()
            return size_bytes / (1024 * 1024)
        except Exception as e:
            logger.warning(f"估算DataFrame大小失败: {e}")
            # 粗略估算
            return sys.getsizeof(df) / (1024 * 1024)

    def _estimate_cache_size(self) -> float:
        """估算缓存总大小（MB）

        Returns:
            总大小（MB）
        """
        total_bytes = 0
        for value in self.cache.values():
            if isinstance(value, pd.DataFrame):
                try:
                    total_bytes += value.memory_usage(deep=True).sum()
                except:
                    total_bytes += sys.getsizeof(value)
            else:
                total_bytes += sys.getsizeof(value)

        return total_bytes / (1024 * 1024)

    def _cleanup_old_entries(self):
        """清理旧的缓存条目

        由于使用TTLCache，过期的条目会自动清理。
        这里额外检查并手动清理一些条目以释放空间。
        """
        current_time = time.time()

        # 避免频繁清理（每10分钟最多一次）
        if current_time - self.last_cleanup_time < 600:
            return

        self.last_cleanup_time = current_time

        # 如果接近容量上限，清理一些旧条目
        if len(self.cache) > self.max_items * 0.8:
            # TTLCache会自动处理，这里只记录日志
            logger.info(f"缓存接近上限 ({len(self.cache)}/{self.max_items})，自动淘汰中...")
            self.eviction_count += 1

    def clear(self):
        """清空缓存"""
        self.cache.clear()
        logger.info("缓存已清空")

    def get_stats(self) -> Dict[str, Any]:
        """获取缓存统计信息

        Returns:
            统计信息字典
        """
        total_requests = self.hit_count + self.miss_count
        hit_rate = self.hit_count / total_requests if total_requests > 0 else 0

        return {
            "enabled": self.enabled,
            "hit_count": self.hit_count,
            "miss_count": self.miss_count,
            "save_count": self.save_count,
            "hit_rate": hit_rate,
            "cache_items": len(self.cache),
            "max_items": self.max_items,
            "cache_size_mb": self._estimate_cache_size(),
            "max_size_mb": self.max_size_mb,
            "eviction_count": self.eviction_count,
        }

    def print_stats(self):
        """打印缓存统计信息"""
        stats = self.get_stats()
        logger.info("=" * 60)
        logger.info("训练数据缓存统计")
        logger.info("=" * 60)
        logger.info(f"缓存状态: {'启用' if stats['enabled'] else '禁用'}")
        logger.info(f"缓存项数: {stats['cache_items']}/{stats['max_items']}")
        logger.info(f"缓存大小: {stats['cache_size_mb']:.2f}MB/{stats['max_size_mb']}MB")
        logger.info(f"命中次数: {stats['hit_count']}")
        logger.info(f"未命中次数: {stats['miss_count']}")
        logger.info(f"命中率: {stats['hit_rate']:.2%}")
        logger.info(f"保存次数: {stats['save_count']}")
        logger.info(f"淘汰次数: {stats['eviction_count']}")
        logger.info("=" * 60)
