"""页面缓存管理器

提供页面级别的缓存管理功能，包括：
1. 页面渲染结果缓存
2. 页面数据缓存
3. 页面组件缓存
"""

import functools
import logging

from datetime import datetime
from typing import Any, Callable, Dict, Optional, TypeVar

import pandas as pd
import streamlit as st

# 类型变量定义
T = TypeVar("T")
R = TypeVar("R")

# 设置日志
logger = logging.getLogger(__name__)


class PageCacheManager:
    """页面缓存管理器

    提供页面级别的缓存管理功能，支持多种缓存策略。
    """

    def __init__(self, cache_ttl: int = 3600):
        """初始化页面缓存管理器

        Args:
            cache_ttl: 缓存过期时间（秒），默认1小时
        """
        self.cache_ttl = cache_ttl
        self.cache_stats: Dict[str, Dict[str, Any]] = {}

    def cache_page_data(self, page_id: str, data_key: str, data: Any) -> Any:
        """缓存页面数据

        Args:
            page_id: 页面ID
            data_key: 数据键名
            data: 要缓存的数据

        Returns:
            缓存后的数据
        """
        cache_key = f"page_cache_{page_id}_{data_key}"

        # 记录缓存统计
        if page_id not in self.cache_stats:
            self.cache_stats[page_id] = {}
        if data_key not in self.cache_stats[page_id]:
            self.cache_stats[page_id][data_key] = {
                "hits": 0,
                "misses": 0,
                "last_update": datetime.now().isoformat(),
            }

        # 更新缓存
        st.session_state[cache_key] = {
            "data": data,
            "timestamp": datetime.now().isoformat(),
        }

        # 记录缓存更新
        self.cache_stats[page_id][data_key]["last_update"] = datetime.now().isoformat()

        return data

    def get_page_data(self, page_id: str, data_key: str, default: Any = None) -> Any:
        """获取页面缓存数据

        Args:
            page_id: 页面ID
            data_key: 数据键名
            default: 默认值，缓存不存在时返回

        Returns:
            缓存数据或默认值
        """
        cache_key = f"page_cache_{page_id}_{data_key}"

        # 记录缓存统计
        if page_id not in self.cache_stats:
            self.cache_stats[page_id] = {}
        if data_key not in self.cache_stats[page_id]:
            self.cache_stats[page_id][data_key] = {
                "hits": 0,
                "misses": 0,
                "last_update": None,
            }

        # 检查缓存是否存在
        if cache_key in st.session_state:
            cache_entry = st.session_state[cache_key]
            cache_time = datetime.fromisoformat(cache_entry["timestamp"])

            # 检查缓存是否过期
            if (datetime.now() - cache_time).total_seconds() < self.cache_ttl:
                # 缓存命中
                self.cache_stats[page_id][data_key]["hits"] += 1
                return cache_entry["data"]

        # 缓存未命中
        self.cache_stats[page_id][data_key]["misses"] += 1
        return default

    def clear_page_cache(self, page_id: str, data_key: Optional[str] = None) -> None:
        """清除页面缓存

        Args:
            page_id: 页面ID
            data_key: 数据键名，为None时清除页面所有缓存
        """
        if data_key is None:
            # 清除页面所有缓存
            keys_to_clear = [k for k in st.session_state.keys() if k.startswith(f"page_cache_{page_id}_")]
            for key in keys_to_clear:
                del st.session_state[key]

            # 重置缓存统计
            if page_id in self.cache_stats:
                self.cache_stats[page_id] = {}
        else:
            # 清除指定数据缓存
            cache_key = f"page_cache_{page_id}_{data_key}"
            if cache_key in st.session_state:
                del st.session_state[cache_key]

            # 重置缓存统计
            if page_id in self.cache_stats and data_key in self.cache_stats[page_id]:
                self.cache_stats[page_id][data_key] = {
                    "hits": 0,
                    "misses": 0,
                    "last_update": None,
                }

    def clear_all_cache(self) -> None:
        """清除所有页面缓存"""
        # 清除所有页面缓存
        keys_to_clear = [k for k in st.session_state.keys() if k.startswith("page_cache_")]
        for key in keys_to_clear:
            del st.session_state[key]

        # 重置缓存统计
        self.cache_stats = {}

    def get_cache_stats(self) -> Dict[str, Dict[str, Any]]:
        """获取缓存统计信息

        Returns:
            缓存统计信息
        """
        return self.cache_stats.copy()

    def cache_dataframe(self, page_id: str, data_key: str, df: pd.DataFrame) -> pd.DataFrame:
        """缓存DataFrame数据

        Args:
            page_id: 页面ID
            data_key: 数据键名
            df: 要缓存的DataFrame

        Returns:
            缓存后的DataFrame
        """
        return self.cache_page_data(page_id, data_key, df)

    def get_dataframe(self, page_id: str, data_key: str) -> Optional[pd.DataFrame]:
        """获取缓存的DataFrame数据

        Args:
            page_id: 页面ID
            data_key: 数据键名

        Returns:
            缓存的DataFrame或None
        """
        df = self.get_page_data(page_id, data_key)
        if df is not None and isinstance(df, pd.DataFrame):
            return df
        return None

    def cache_component(self, page_id: str, component_key: str, args: tuple, kwargs: dict) -> str:
        """缓存组件渲染参数

        Args:
            page_id: 页面ID
            component_key: 组件键名
            args: 位置参数
            kwargs: 关键字参数

        Returns:
            缓存键名
        """
        # 计算参数哈希值
        args_str = str(args) + str(kwargs)
        cache_key = f"{component_key}_{hash(args_str)}"

        # 缓存组件参数
        self.cache_page_data(page_id, cache_key, {"args": args, "kwargs": kwargs})

        return cache_key

    def get_component_params(self, page_id: str, component_key: str, args_hash: str) -> Optional[Dict[str, Any]]:
        """获取缓存的组件参数

        Args:
            page_id: 页面ID
            component_key: 组件键名
            args_hash: 参数哈希值

        Returns:
            缓存的组件参数或None
        """
        cache_key = f"{component_key}_{args_hash}"
        return self.get_page_data(page_id, cache_key)


# 创建全局页面缓存管理器实例
page_cache_manager = PageCacheManager()


def cached_page_data(page_id: str, data_key: str, ttl: int = 3600):
    """页面数据缓存装饰器

    Args:
        page_id: 页面ID
        data_key: 数据键名
        ttl: 缓存过期时间（秒），默认1小时

    Returns:
        装饰后的函数
    """

    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> T:
            # 检查缓存
            cached_data = page_cache_manager.get_page_data(page_id, data_key)
            if cached_data is not None:
                return cached_data

            # 执行函数
            result = func(*args, **kwargs)

            # 缓存结果
            page_cache_manager.cache_page_data(page_id, data_key, result)

            return result

        return wrapper

    return decorator


def cached_component(page_id: str, component_key: str):
    """组件缓存装饰器

    Args:
        page_id: 页面ID
        component_key: 组件键名

    Returns:
        装饰后的函数
    """

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            # 计算参数哈希值
            args_str = str(args) + str(kwargs)
            args_hash = str(hash(args_str))

            # 检查缓存
            cached_params = page_cache_manager.get_component_params(page_id, component_key, args_hash)
            if cached_params is not None:
                # 比较参数是否相同
                if cached_params["args"] == args and cached_params["kwargs"] == kwargs:
                    # 参数相同，跳过渲染
                    return None

            # 缓存组件参数
            page_cache_manager.cache_component(page_id, component_key, args, kwargs)

            # 执行组件渲染
            return func(*args, **kwargs)

        return wrapper

    return decorator
