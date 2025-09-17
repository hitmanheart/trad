"""页面性能优化工具

提供页面加载性能优化功能，包括：
1. 延迟加载非关键资源
2. 数据缓存机制
3. 组件渲染优化
"""

import functools
import time
from collections.abc import Callable
from typing import Any, TypeVar

import pandas as pd
import streamlit as st

from core.audit import audit_logger

# 类型变量定义
T = TypeVar("T")
R = TypeVar("R")


def measure_execution_time(func: Callable[..., R]) -> Callable[..., R]:
    """测量函数执行时间的装饰器

    Args:
        func: 要测量的函数

    Returns:
        装饰后的函数
    """

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> R:
        start_time = time.time()
        result = func(*args, **kwargs)
        end_time = time.time()
        execution_time = end_time - start_time

        # 记录执行时间到审计日志
        audit_logger.log(
            "ui_performance",
            {
                "function": func.__name__,
                "execution_time": execution_time,
                "args_count": len(args),
                "kwargs_count": len(kwargs),
            },
        )

        return result

    return wrapper


def lazy_load(func: Callable[..., T]) -> Callable[..., T]:
    """延迟加载装饰器，仅在需要时执行函数

    Args:
        func: 要延迟加载的函数

    Returns:
        装饰后的函数
    """
    cache_key = f"lazy_load_{func.__name__}"

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> T:
        if cache_key not in st.session_state:
            st.session_state[cache_key] = func(*args, **kwargs)
        return st.session_state[cache_key]

    return wrapper


@st.cache_data(ttl=3600)  # 1小时缓存
def cache_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """缓存DataFrame数据

    Args:
        df: 要缓存的DataFrame

    Returns:
        缓存后的DataFrame
    """
    return df


@st.cache_data(ttl=3600)  # 1小时缓存
def cache_dict(data: dict[str, Any]) -> dict[str, Any]:
    """缓存字典数据

    Args:
        data: 要缓存的字典

    Returns:
        缓存后的字典
    """
    return data


@st.cache_data(ttl=3600)  # 1小时缓存
def cache_list(data: list[Any]) -> list[Any]:
    """缓存列表数据

    Args:
        data: 要缓存的列表

    Returns:
        缓存后的列表
    """
    return data


def optimize_dataframe_display(df: pd.DataFrame, max_rows: int = 1000) -> pd.DataFrame:
    """优化DataFrame显示，限制行数以提高性能

    Args:
        df: 要优化的DataFrame
        max_rows: 最大显示行数

    Returns:
        优化后的DataFrame
    """
    if df is None or df.empty:
        return pd.DataFrame()

    if len(df) > max_rows:
        return df.head(max_rows)

    return df


def batch_process(
    items: list[Any], batch_size: int = 100, process_func: Callable[[Any], Any] | None = None
) -> list[Any]:
    """批处理列表项，避免一次处理过多数据

    Args:
        items: 要处理的列表
        batch_size: 批处理大小
        process_func: 处理函数

    Returns:
        处理后的列表
    """
    if not items:
        return []

    results = []
    for i in range(0, len(items), batch_size):
        batch = items[i : i + batch_size]
        if process_func:
            batch = [process_func(item) for item in batch]
        results.extend(batch)

    return results


def optimize_component_rendering(component_func: Callable[..., Any]) -> Callable[..., Any]:
    """优化组件渲染，避免不必要的重新渲染

    Args:
        component_func: 组件渲染函数

    Returns:
        优化后的组件渲染函数
    """
    cache_key = f"component_{component_func.__name__}"

    @functools.wraps(component_func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        # 计算参数的哈希值作为缓存键
        args_str = str(args) + str(kwargs)
        cache_key_with_args = f"{cache_key}_{hash(args_str)}"

        # 检查缓存
        if cache_key_with_args in st.session_state:
            return st.session_state[cache_key_with_args]

        # 执行组件渲染
        result = component_func(*args, **kwargs)

        # 缓存结果
        st.session_state[cache_key_with_args] = result

        return result

    return wrapper


def clear_performance_cache() -> None:
    """清除性能优化相关的缓存"""
    # 清除session_state中的lazy_load缓存
    keys_to_clear = [
        k
        for k in st.session_state.keys()
        if k.startswith("lazy_load_") or k.startswith("component_")
    ]
    for key in keys_to_clear:
        del st.session_state[key]

    # 清除st.cache_data缓存
    st.cache_data.clear()
