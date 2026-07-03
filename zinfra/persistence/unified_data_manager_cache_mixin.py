"""
文件路径：zinfra/persistence/unified_data_manager_cache_mixin.py
文件名：unified_data_manager_cache_mixin.py
主要职责：UnifiedDataManager 的拆分实现（从 unified_data_manager.py 超大文件拆分，保持语义不变）。
"""


"""统一数据管理器
整合UnifiedDataManager和BacktestDataManager的功能, 提供:
1. 统一的数据加载和保存接口
2. 智能缓存管理
3. 技术指标集
4. 数据预处理和验证
"""

import logging
import os
from datetime import datetime
from typing import TYPE_CHECKING

import pandas as pd

# 移除对zcore的直接导入，改为延迟加载
# from zcore.indicators.technical_indicators import get_technical_indicators
# 移除对旧数据管理器的依赖

# 全局实例变量（单例模式）

if TYPE_CHECKING:
    pass


class UnifiedDataManagerCacheMixin:
    if TYPE_CHECKING:
        from share.interfaces.i_cache_manager import ICacheManager

        cache: ICacheManager
        cache_metadata: dict[str, dict[str, object]]
        cache_dir: str
        logger: logging.Logger

        def get_config_value(self, key: str, default: object = None) -> object: ...

    @staticmethod
    def _metadata_number(metadata: dict[str, object], key: str, default: float = 0.0) -> float:
        value = metadata.get(key, default)
        if isinstance(value, bool):
            return float(default)
        if isinstance(value, (int, float)):
            return float(value)
        return float(default)

    def _get_cache(self, key: str) -> object | None:
        """获取缓存数据"""
        cache_enabled = self.get_config_value(
            "enable_cache", self.get_config_value("cache_enabled", True)
        )
        if not cache_enabled:
            return None

        if self.cache.exists(key):
            # 检查缓存是否过期
            metadata = self.cache_metadata.get(key, {})
            if self._is_cache_valid(metadata):
                return self.cache.get(key)
            # 清理过期缓存
            self.cache.delete(key)
            if key in self.cache_metadata:
                del self.cache_metadata[key]

        return None

    def _set_cache(self, key: str, data: object) -> None:
        """设置缓存数据"""
        cache_enabled = self.get_config_value(
            "enable_cache", self.get_config_value("cache_enabled", True)
        )
        if not cache_enabled:
            return

        # 检查缓存大小限制
        self._check_cache_size()

        self.cache.set(key, data)
        self.cache_metadata[key] = {
            "timestamp": datetime.now().timestamp(),
            "size": self._estimate_size(data),
        }

        # 保存缓存元数据
        self._save_cache_metadata()

        # 再次检查数量限制，确保新增项后仍满足上限
        if isinstance(self.get_config_value("max_cache_size", None), (int, float)):
            self._check_cache_size()

    def _is_cache_valid(self, metadata: dict[str, object]) -> bool:
        """检查缓存是否有效"""
        if not metadata:
            return False

        cache_time = self._metadata_number(metadata, "timestamp")
        current_time = datetime.now().timestamp()
        ttl_seconds = self._get_cache_ttl_seconds()
        return ttl_seconds > 0 and (current_time - cache_time) < ttl_seconds

    def _get_cache_ttl_seconds(self) -> float:
        """获取 TTL（秒），兼容 cache_ttl（秒）与 cache_expiry_days（天）"""
        ttl = self.get_config_value("cache_ttl", None)
        if isinstance(ttl, (int, float)) and ttl > 0:
            return float(ttl)
        expiry_days = self.get_config_value("cache_expiry_days", 7)
        if isinstance(expiry_days, (int, float, str)):
            try:
                days = float(expiry_days)
                return days * 24 * 3600 if days > 0 else 0
            except ValueError:
                return 0
        return 0

    @staticmethod
    def _config_positive_float(value: object, default: float) -> float:
        if isinstance(value, bool):
            return default
        if isinstance(value, (int, float)) and value > 0:
            return float(value)
        return default

    @classmethod
    def _coerce_cache_metadata(cls, loaded: object) -> dict[str, dict[str, object]]:
        if not isinstance(loaded, dict):
            raise ValueError("缓存元数据格式错误")

        narrowed: dict[str, dict[str, object]] = {}
        for raw_key, raw_metadata in loaded.items():
            if not isinstance(raw_key, str) or not isinstance(raw_metadata, dict):
                continue
            metadata: dict[str, object] = {}
            for meta_key, meta_value in raw_metadata.items():
                if isinstance(meta_key, str):
                    metadata[meta_key] = meta_value
            narrowed[raw_key] = metadata
        return narrowed

    @staticmethod
    def _metadata_total_size_mb(cache_metadata: dict[str, dict[str, object]]) -> float:
        total_bytes = sum(
            UnifiedDataManagerCacheMixin._metadata_number(meta, "size")
            for meta in cache_metadata.values()
        )
        return total_bytes / (1024 * 1024)

    @staticmethod
    def _metadata_timestamp(cache_metadata: dict[str, dict[str, object]], key: str) -> float:
        return UnifiedDataManagerCacheMixin._metadata_number(
            cache_metadata.get(key, {}),
            "timestamp",
        )

    def _check_cache_size(self) -> None:
        """检查并清理缓存大小"""
        # 优先兼容测试使用的 "max_cache_size" （按条目数）
        max_items = self.get_config_value("max_cache_size", None)
        if isinstance(max_items, (int, float)) and max_items > 0:
            while len(self.cache_metadata) > max_items:
                # 按元数据时间戳淘汰最旧
                if self.cache_metadata:
                    oldest_key = sorted(
                        self.cache_metadata.keys(),
                        key=lambda k: self._metadata_timestamp(self.cache_metadata, k),
                    )[0]
                    self.cache.delete(oldest_key)
                    if oldest_key in self.cache_metadata:
                        del self.cache_metadata[oldest_key]
                else:
                    break
            return

        max_size_mb = self.get_config_value("max_cache_size_mb", 1000)
        max_size_mb_float = self._config_positive_float(max_size_mb, 1000.0)
        current_size_mb = self._metadata_total_size_mb(self.cache_metadata)

        if current_size_mb > max_size_mb_float:
            # 按时间戳排序，删除最旧的缓存
            sorted_keys = sorted(
                self.cache_metadata.keys(),
                key=lambda k: self._metadata_timestamp(self.cache_metadata, k),
            )

            # 删除一半的缓存
            keys_to_remove = sorted_keys[: len(sorted_keys) // 2]
            for key in keys_to_remove:
                if self.cache.exists(key):
                    self.cache.delete(key)
                if key in self.cache_metadata:
                    del self.cache_metadata[key]

            self.logger.info("清理缓存: 删除 %s 个缓存项", len(keys_to_remove))

    def _estimate_size(self, data: object) -> int:
        """估算数据大小(字节)"""
        try:
            if isinstance(data, pd.DataFrame):
                return int(data.memory_usage(deep=True).sum())
            if isinstance(data, dict):
                return sum(self._estimate_size(v) for v in data.values())
            return len(str(data).encode("utf-8"))
        except (TypeError, ValueError, AttributeError):
            return 1024  # 默认1KB

    def _load_cache_metadata(self) -> None:
        """加载缓存元数据（损坏时自愈为默认空字典）"""
        metadata_file = os.path.join(self.cache_dir, "cache_metadata.json")
        if not os.path.exists(metadata_file):
            return

        try:
            import json

            with open(metadata_file, encoding="utf-8") as f:
                loaded = json.load(f)

            narrowed = self._coerce_cache_metadata(loaded)
            self.cache_metadata.clear()
            self.cache_metadata.update(narrowed)
        except (OSError, json.JSONDecodeError, TypeError, ValueError, AttributeError) as e:
            # 自愈：损坏时重置为空，避免重复 WARN 噪声
            self.logger.warning("加载缓存元数据失败 %s: %s，将重置为空", metadata_file, e)
            self.cache_metadata.clear()
            try:
                import json

                with open(metadata_file, "w", encoding="utf-8") as f:
                    json.dump({}, f, ensure_ascii=False, indent=2)
            except (OSError, TypeError, ValueError) as reset_err:
                self.logger.warning(
                    "重置缓存元数据失败 %s: %s",
                    metadata_file,
                    reset_err,
                )

    def _save_cache_metadata(self) -> None:
        """保存缓存元数据"""
        metadata_file = os.path.join(self.cache_dir, "cache_metadata.json")
        try:
            import json

            with open(metadata_file, "w", encoding="utf-8") as f:
                json.dump(self.cache_metadata.copy(), f, ensure_ascii=False, indent=2)
        except (OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.warning("保存缓存元数据失败 %s", e)

    def clear_cache(self, pattern: str | None = None) -> int:
        """清空缓存

        说明：当前实现为全量清空；pattern 保留为将来的精细化清理入口。
        """
        _ = pattern
        cleared = self.cache.get_size()
        self.cache.clear()
        self.cache_metadata.clear()
        self._save_cache_metadata()
        self.logger.info("缓存已清空")
        return cleared

    def get_cache_info(self) -> dict:
        """获取缓存信息"""
        total_size_mb = self._metadata_total_size_mb(self.cache_metadata)

        return {
            "cache_count": self.cache.get_size(),
            "total_size_mb": round(total_size_mb, 2),
            "max_size_mb": self.get_config_value("max_cache_size_mb", 1000),
            "expiry_days": self.get_config_value("cache_expiry_days", 7),
            "enabled": self.get_config_value("enable_cache", True),
        }

    # ========== IUnifiedDataManager 抽象方法实现 ==========
