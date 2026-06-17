"""新闻加载器模块

提供从不同数据源获取新闻数据的功能
"""

from __future__ import annotations

from importlib import import_module
from typing import Any

_LOADER_CLASS_BY_KEY: dict[str, tuple[str, str]] = {
    "akshare": ("news.loaders.akshare_news_loader", "AkShareNewsLoader"),
    "baidu_economic": ("news.loaders.baidu_economic_loader", "BaiduEconomicLoader"),
    "cls_xinhua": ("news.loaders.cls_xinhua_loader", "CLSXinhuaNewsLoader"),
    "eastmoney": ("news.loaders.eastmoney_news_loader", "EastMoneyNewsLoader"),
    "nbs": ("news.loaders.nbs_news_loader", "NBSNewsLoader"),
}


def _load_loader_class(key: str) -> type[Any]:
    """Load a news loader class lazily with an explicit public import surface."""
    module_name, class_name = _LOADER_CLASS_BY_KEY[key]
    try:
        module = import_module(module_name)
    except ModuleNotFoundError as exc:
        raise ImportError(f"新闻加载器模块不可用：{module_name}") from exc
    try:
        loader_class = getattr(module, class_name)
    except AttributeError as exc:
        raise ImportError(f"新闻加载器类不存在：{module_name}.{class_name}") from exc
    if not isinstance(loader_class, type):
        raise ImportError(f"新闻加载器不是 class：{module_name}.{class_name}")
    return loader_class


def get_akshare_news_loader() -> type[Any]:
    """懒加载 AkShareNewsLoader，避免新闻重依赖拖慢普通启动。"""
    return _load_loader_class("akshare")


def get_baidu_economic_loader() -> type[Any]:
    """懒加载 BaiduEconomicLoader，避免新闻重依赖拖慢普通启动。"""
    return _load_loader_class("baidu_economic")


def get_cls_xinhua_loader() -> type[Any]:
    """懒加载 CLSXinhuaNewsLoader，避免新闻重依赖拖慢普通启动。"""
    return _load_loader_class("cls_xinhua")


def get_eastmoney_news_loader() -> type[Any]:
    """懒加载 EastMoneyNewsLoader，避免新闻重依赖拖慢普通启动。"""
    return _load_loader_class("eastmoney")


def get_nbs_news_loader() -> type[Any]:
    """懒加载 NBSNewsLoader，避免新闻重依赖拖慢普通启动。"""
    return _load_loader_class("nbs")


__all__ = [
    "get_akshare_news_loader",
    "get_baidu_economic_loader",
    "get_cls_xinhua_loader",
    "get_eastmoney_news_loader",
    "get_nbs_news_loader",
]
