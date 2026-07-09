"""
文件路径: zinfra/persistence/stock_pool_cache.py
文件名: stock_pool_cache.py
主要功能/职责: 为 DataBaselineService 提供轻量"股票池缓存"（进程内内存）。
说明:
- 目前只缓存 DataFrame 快照，不做落盘（避免引入运行期产物）
- 仅用于减少重复拉取/重复解析成本，不引入业务规则
"""

import logging
from typing import TypeGuard

import pandas as pd

logger = logging.getLogger(__name__)
JsonDict = dict[str, object]


def _is_str_list(value: object) -> TypeGuard[list[str]]:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


class StockPoolCache:
    """股票池缓存"""

    def __init__(self) -> None:
        self._cache: dict[str, object] = {}
        logger.info("股票池缓存已初始化")

    def get_stock_pool(self, pool_name: str) -> list[str] | None:
        """获取股票池"""
        value = self._cache.get(pool_name)
        return value if _is_str_list(value) else None

    def set_stock_pool(self, pool_name: str, stocks: list[str]) -> None:
        """设置股票池"""
        self._cache[pool_name] = stocks

    # --- API used by zservices.data.data_baseline_service ---

    def get_cached_stock_pool(self) -> pd.DataFrame | None:
        """接口：获取缓存的全量股票池 DataFrame。"""
        value = self._cache.get("_stock_pool_df")
        return value if isinstance(value, pd.DataFrame) else None

    def save_stock_pool_to_cache(self, stocks_df: pd.DataFrame) -> bool:
        """接口：保存全量股票池 DataFrame。"""
        self._cache["_stock_pool_df"] = stocks_df
        return True

    def get_cache_stats(self) -> JsonDict:
        """获取缓存统计信息（最小实现）。"""
        df = self.get_cached_stock_pool()
        return {
            "has_df": df is not None,
            "df_rows": int(len(df)) if df is not None else 0,
            "keys": list(self._cache.keys()),
        }

    def clear_cache(self) -> bool:
        """清空缓存（接口）。"""
        self.clear()
        return True

    def is_cache_valid(self) -> bool:
        """检查缓存是否有效（接口）。"""
        df = self.get_cached_stock_pool()
        return df is not None and not df.empty

    def clear(self) -> None:
        """清空缓存"""
        self._cache.clear()
