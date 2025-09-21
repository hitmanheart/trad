"""Trace上下文管理

提供trace_id在整个调用链中的传递和管理机制:
1. 线程本地存储的trace_id管理
2. 上下文管理器支持
3. 装饰器支持
4. 与现有审计系统的集成
"""

import functools
import threading
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Any, TypeVar

from core.audit import generate_trace_id

F = TypeVar("F", bound=Callable[..., Any])


class TraceContext:
    """Trace上下文管理器"""

    _local = threading.local()
    _context = _local  # 为了兼容性添加_context属性

    @classmethod
    def get_trace_id(cls) -> str | None:
        """获取当前线程的trace_id"""
        return getattr(cls._local, "trace_id", None)

    @classmethod
    def set_trace_id(cls, trace_id: str) -> None:
        """设置当前线程的trace_id"""
        cls._local.trace_id = trace_id

    @classmethod
    def clear_trace_id(cls) -> None:
        """清除当前线程的trace_id"""
        if hasattr(cls._local, "trace_id"):
            delattr(cls._local, "trace_id")

    @classmethod
    def get_or_create_trace_id(cls) -> str:
        """获取或创建trace_id"""
        trace_id = cls.get_trace_id()
        if trace_id is None:
            trace_id = generate_trace_id()
            cls.set_trace_id(trace_id)
        return trace_id

    @classmethod
    def inherit_trace_id(cls, parent_trace_id: str | None = None) -> str:
        """继承或创建新的trace_id

        Args:
            parent_trace_id: 父级trace_id, 如果为None则使用当前线程的trace_id

        Returns:
            继承的或新创建的trace_id
        """
        if parent_trace_id:
            cls.set_trace_id(parent_trace_id)
            return parent_trace_id

        current_trace_id = cls.get_trace_id()
        if current_trace_id:
            return current_trace_id

        new_trace_id = generate_trace_id()
        cls.set_trace_id(new_trace_id)
        return new_trace_id

    @classmethod
    def clear(cls) -> None:
        """清理当前线程的trace_id"""
        if hasattr(cls._local, "trace_id"):
            delattr(cls._local, "trace_id")


@contextmanager
def trace_context(
    trace_id: str | None = None,
    inherit_parent: bool = True,
) -> Generator[str, None, None]:
    """Trace上下文管理器

    Args:
        trace_id: 指定的trace_id, 如果为None则自动生成或继承
        inherit_parent: 是否继承父级trace_id

    Yields:
        当前上下文的trace_id

    Example:
        with trace_context() as trace_id:
            # 在此上下文中, 所有操作都会使用相同的trace_id
            some_operation()
    """
    # 保存原始trace_id
    original_trace_id = TraceContext.get_trace_id()

    try:
        if trace_id:
            # 使用指定的trace_id
            current_trace_id = trace_id
        elif inherit_parent and original_trace_id:
            # 继承父级trace_id
            current_trace_id = original_trace_id
        else:
            # 生成新的trace_id
            current_trace_id = generate_trace_id()

        TraceContext.set_trace_id(current_trace_id)
        yield current_trace_id

    finally:
        # 恢复原始trace_id
        if original_trace_id:
            TraceContext.set_trace_id(original_trace_id)
        else:
            TraceContext.clear_trace_id()


def with_trace(
    trace_id: str | None = None,
    inherit_parent: bool = True,
    generate_if_missing: bool = True,
) -> Callable[[F], F]:
    """Trace装饰器

    Args:
        trace_id: 指定的trace_id
        inherit_parent: 是否继承父级trace_id
        generate_if_missing: 如果没有trace_id是否自动生成

    Example:
        @with_trace()
        def some_function():
            # 此函数执行时会自动设置trace_id
            pass
    """

    def decorator(func: F) -> F:
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            with trace_context(trace_id, inherit_parent) as current_trace_id:
                # 将trace_id作为关键字参数传递（如果函数支持）
                import inspect

                sig = inspect.signature(func)
                if "trace_id" in sig.parameters:
                    kwargs["trace_id"] = current_trace_id

                return func(*args, **kwargs)

        return wrapper

    return decorator


def ensure_trace_id(func: F) -> F:
    """确保函数执行时有trace_id的装饰器

    如果当前没有trace_id, 会自动生成一个

    Example:
        @ensure_trace_id
        def some_function():
            trace_id = TraceContext.get_trace_id()  # 保证不为None
    """

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        if TraceContext.get_trace_id() is None:
            with trace_context():
                return func(*args, **kwargs)
        else:
            return func(*args, **kwargs)

    return wrapper


class TraceableOperation:
    """可追踪的操作基类

    提供统一的trace_id管理接口
    """

    def __init__(self, trace_id: str | None = None):
        self.trace_id = trace_id or TraceContext.get_or_create_trace_id()

    def execute_with_trace(self, operation: Callable[[], Any]) -> Any:
        """在trace上下文中执行操作"""
        with trace_context(self.trace_id):
            return operation()

    def get_trace_id(self) -> str:
        """获取当前操作的trace_id"""
        # 优先返回当前线程上下文的trace_id, 如果没有则返回实例的trace_id
        current_trace_id = TraceContext.get_trace_id()
        return current_trace_id or self.trace_id


def propagate_trace_id(
    source_trace_id: str | None = None,
    target_kwargs: dict | None = None,
) -> str:
    """传播trace_id到目标参数中

    Args:
        source_trace_id: trace_id, 如果为None则使用当前线程的trace_id
        target_kwargs: 目标参数字典, 会自动添加trace_id参数

    Returns:
        使用的trace_id

    Example:
        kwargs = {"param1": "value1"}
        trace_id = propagate_trace_id(target_kwargs=kwargs)
        # kwargs现在包含trace_id参数
    """
    trace_id = source_trace_id or TraceContext.get_or_create_trace_id()

    if target_kwargs is not None:
        target_kwargs["trace_id"] = trace_id

    return trace_id


# 便捷函数
def get_current_trace_id() -> str | None:
    """获取当前trace_id的便捷函数"""
    return TraceContext.get_trace_id()


def set_current_trace_id(trace_id: str) -> None:
    """设置当前trace_id的便捷函数"""
    TraceContext.set_trace_id(trace_id)


def create_child_trace_id(parent_trace_id: str | None = None) -> str:
    """创建子trace_id

    Args:
        parent_trace_id: 父级trace_id, 如果为None则使用当前线程的trace_id

    Returns:
        新的子trace_id, 格式为 parent_trace_id.child_suffix
    """
    parent = parent_trace_id or TraceContext.get_trace_id()
    if parent:
        # 生成子trace_id, 添加时间戳后缀
        import time

        child_suffix = str(int(time.time() * 1000) % 100000)  # 取毫秒时间戳的后5位
        return f"{parent}.{child_suffix}"
    else:
        # 如果没有父级trace_id, 生成新的
        return generate_trace_id()
