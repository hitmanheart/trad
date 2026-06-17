"""新闻分析器模块

提供新闻内容分析和影响评估功能
"""

from __future__ import annotations

from importlib import import_module
from typing import Any


def _load_analyzer_class(module_name: str, class_name: str) -> type[Any]:
    """Load an analyzer class lazily with an explicit public import surface."""
    try:
        module = import_module(module_name)
    except ModuleNotFoundError as exc:
        raise ImportError(f"新闻分析器模块不可用：{module_name}") from exc
    try:
        analyzer_class = getattr(module, class_name)
    except AttributeError as exc:
        raise ImportError(f"新闻分析器类不存在：{module_name}.{class_name}") from exc
    if not isinstance(analyzer_class, type):
        raise ImportError(f"新闻分析器不是 class：{module_name}.{class_name}")
    return analyzer_class


def get_news_policy_analyzer() -> type[Any]:
    """懒加载 NewsPolicyAnalyzer，避免新闻分析重依赖拖慢普通启动。"""
    return _load_analyzer_class("news.analyzers.news_policy_analyzer", "NewsPolicyAnalyzer")


__all__ = ["get_news_policy_analyzer"]
