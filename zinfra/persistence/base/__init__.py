"""核心基础模块

提供核心基础类和接口定义, 包括统一的数据加载器基类和工厂模式
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from zinfra.base import BaseDataLoader
    from zinfra.persistence.data_loader_factory import DataLoaderFactory


def __getattr__(name: str) -> object:
    if name == "BaseDataLoader":
        from zinfra.base import BaseDataLoader

        return BaseDataLoader
    if name == "DataLoaderFactory":
        from zinfra.persistence.data_loader_factory import DataLoaderFactory

        return DataLoaderFactory
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = [
    "BaseDataLoader",
    "DataLoaderFactory",
]
