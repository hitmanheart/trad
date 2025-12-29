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

import os
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any, TYPE_CHECKING

import pandas as pd

# 移除对zcore的直接导入，改为延迟加载
# from zcore.indicators.technical_indicators import get_technical_indicators
# 移除对旧数据管理器的依赖
from share.interfaces.i_unified_data_manager import IUnifiedDataManager
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager
from zinfra.config.path_settings import resolve_data_dir

# 全局实例变量（单例模式）
_unified_data_manager_instance = None

if TYPE_CHECKING:
    from .unified_data_manager import UnifiedDataManager


def _normalize_date_arg(value: str | datetime | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    return value


class StockDataLoader:
    """兼容性加载器（测试 patch 点）：统一股票数据加载入口。

    约束：薄封装，仅做委托，禁止引入新业务规则。
    """

    def __init__(self, data_loader):
        self._data_loader = data_loader

    def load_data(self, symbol: str, start_date: str | None = None, end_date: str | None = None):
        return self._data_loader.load_stock_data(
            symbol=symbol, start_date=start_date, end_date=end_date
        )


class IndexDataLoader:
    """兼容性加载器（测试 patch 点）：统一指数数据加载入口。"""

    def __init__(self, data_loader):
        self._data_loader = data_loader

    def load_data(self, symbol: str, start_date: str | None = None, end_date: str | None = None):
        return self._data_loader.load_index_data(
            symbol=symbol, start_date=start_date, end_date=end_date
        )


class FundDataLoader:
    """兼容性加载器（测试 patch 点）：向后兼容的资金数据 DataFrame 入口。

    说明：系统内部更推荐通过 `get_fund_data()` 获取分类型字典；该类仅用于
    支撑 legacy 测试/调用方期望的 “load_data -> DataFrame” 模式。
    """

    def __init__(self, manager: "UnifiedDataManager"):
        self._manager = manager

    def load_data(self, symbol: str, start_date: str | None = None, end_date: str | None = None):
        fund_data = self._manager.get_fund_data(
            symbol=symbol, start_date=start_date, end_date=end_date
        )
        if not fund_data:
            return pd.DataFrame()

        for value in fund_data.values():
            if isinstance(value, pd.DataFrame) and not value.empty:
                return value

        return pd.DataFrame()




class UnifiedDataManagerCacheMixin:
    if TYPE_CHECKING:
        cache: dict[str, Any]
        _cache: dict[str, Any]
        cache_metadata: dict[str, dict[str, Any]]
        cache_dir: str
        logger: Any

        def get_config_value(self, key: str, default: Any = None) -> Any: ...

    def _get_cache(self, key: str) -> Any:
        """获取缓存数据"""
        cache_enabled = self.get_config_value(
            "enable_cache", self.get_config_value("cache_enabled", True)
        )
        if not cache_enabled:
            return None

        if key in self.cache:
            # 检查缓存是否过期
            metadata = self.cache_metadata.get(key, {})
            if self._is_cache_valid(metadata):
                return self.cache[key]
            # 清理过期缓存
            del self.cache[key]
            if key in self._cache:
                del self._cache[key]
            if key in self.cache_metadata:
                del self.cache_metadata[key]

        return None

    def _set_cache(self, key: str, data: Any) -> None:
        """设置缓存数据"""
        cache_enabled = self.get_config_value(
            "enable_cache", self.get_config_value("cache_enabled", True)
        )
        if not cache_enabled:
            return

        # 检查缓存大小限制
        self._check_cache_size()

        self.cache[key] = data
        self._cache[key] = data
        self.cache_metadata[key] = {
            "timestamp": datetime.now().timestamp(),
            "size": self._estimate_size(data),
        }

        # 保存缓存元数据
        self._save_cache_metadata()

        # 再次检查数量限制，确保新增项后仍满足上限
        if isinstance(self.get_config_value("max_cache_size", None), (int, float)):
            self._check_cache_size()

    def _is_cache_valid(self, metadata: dict) -> bool:
        """检查缓存是否有效"""
        if not metadata:
            return False

        cache_time = metadata.get("timestamp", 0)
        current_time = datetime.now().timestamp()
        ttl_seconds = self._get_cache_ttl_seconds()
        return ttl_seconds > 0 and (current_time - cache_time) < ttl_seconds

    def _get_cache_ttl_seconds(self) -> float:
        """获取 TTL（秒），兼容 cache_ttl（秒）与 cache_expiry_days（天）"""
        ttl = self.get_config_value("cache_ttl", None)
        if isinstance(ttl, (int, float)) and ttl > 0:
            return float(ttl)
        expiry_days = self.get_config_value("cache_expiry_days", 7)
        try:
            days = float(expiry_days)
            return days * 24 * 3600 if days > 0 else 0
        except Exception:
            return 0

    def _check_cache_size(self) -> None:
        """检查并清理缓存大小"""
        # 优先兼容测试使用的 “max_cache_size” （按条目数）
        max_items = self.get_config_value("max_cache_size", None)
        if isinstance(max_items, (int, float)) and max_items > 0:
            while len(self.cache_metadata) > max_items:
                # 按元数据时间戳淘汰最旧
                if self.cache_metadata:
                    oldest_key = sorted(
                        self.cache_metadata.keys(),
                        key=lambda k: self.cache_metadata[k].get("timestamp", 0),
                    )[0]
                    del self.cache[oldest_key]
                    self._cache.pop(oldest_key, None)
                    if oldest_key in self.cache_metadata:
                        del self.cache_metadata[oldest_key]
                else:
                    break
            return

        max_size_mb = self.get_config_value("max_cache_size_mb", 1000)
        current_size_mb = sum(meta.get("size", 0) for meta in self.cache_metadata.values()) / (
            1024 * 1024
        )

        if current_size_mb > max_size_mb:
            # 按时间戳排序，删除最旧的缓存
            sorted_keys = sorted(
                self.cache_metadata.keys(),
                key=lambda k: self.cache_metadata[k].get("timestamp", 0),
            )

            # 删除一半的缓存
            keys_to_remove = sorted_keys[: len(sorted_keys) // 2]
            for key in keys_to_remove:
                if key in self.cache:
                    del self.cache[key]
                self._cache.pop(key, None)
                if key in self.cache_metadata:
                    del self.cache_metadata[key]

            self.logger.info(f"清理缓存: 删除 {len(keys_to_remove)} 个缓存项")

    def _estimate_size(self, data: Any) -> int:
        """估算数据大小(字节)"""
        try:
            if isinstance(data, pd.DataFrame):
                return int(data.memory_usage(deep=True).sum())
            if isinstance(data, dict):
                return sum(self._estimate_size(v) for v in data.values())
            return len(str(data).encode("utf-8"))
        except Exception:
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

            if isinstance(loaded, dict):
                self.cache_metadata.clear()
                self.cache_metadata.update(loaded)
            else:
                raise ValueError("缓存元数据格式错误")
        except Exception as e:
            # 自愈：损坏时重置为空，避免重复 WARN 噪声
            self.logger.warning(f"加载缓存元数据失败 {metadata_file}: {e}，将重置为空")
            self.cache_metadata.clear()
            try:
                import json

                with open(metadata_file, "w", encoding="utf-8") as f:
                    json.dump({}, f, ensure_ascii=False, indent=2)
            except Exception as reset_err:
                self.logger.warning(f"重置缓存元数据失败 {metadata_file}: {reset_err}")

    def _save_cache_metadata(self) -> None:
        """保存缓存元数据"""
        metadata_file = os.path.join(self.cache_dir, "cache_metadata.json")
        try:
            import json

            with open(metadata_file, "w", encoding="utf-8") as f:
                json.dump(self.cache_metadata.copy(), f, ensure_ascii=False, indent=2)
        except Exception as e:
            self.logger.warning(f"保存缓存元数据失败 {e}")

    def clear_cache(self, pattern: str | None = None) -> int:
        """清空缓存

        说明：当前实现为全量清空；pattern 保留为将来的精细化清理入口。
        """
        _ = pattern
        cleared = len(self.cache)
        self.cache.clear()
        self.cache_metadata.clear()
        self._cache.clear()
        self._save_cache_metadata()
        self.logger.info("缓存已清空")
        return cleared

    def get_cache_info(self) -> dict:
        """获取缓存信息"""
        total_size_mb = sum(meta.get("size", 0) for meta in self.cache_metadata.values()) / (
            1024 * 1024
        )

        return {
            "cache_count": len(self.cache),
            "total_size_mb": round(total_size_mb, 2),
            "max_size_mb": self.get_config_value("max_cache_size_mb", 1000),
            "expiry_days": self.get_config_value("cache_expiry_days", 7),
            "enabled": self.get_config_value("enable_cache", True),
        }

    # ========== IUnifiedDataManager 抽象方法实现 ==========
