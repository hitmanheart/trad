"""
File: tests/news/test_news_smoke_imports.py
Purpose: Smoke tests for news modules (importable; no network).
"""

import importlib
from collections.abc import Callable
from typing import Any, cast


def test_news_modules_importable() -> None:
    # Keep this list small: smoke only, no behavior assertions.
    modules = [
        "news.feature_bus",
        "news.structured_news_analyzer",
        "news.analyzers.news_policy_analyzer",
        "news.signal_fuser",
    ]
    for m in modules:
        importlib.import_module(m)


def test_news_loader_factories_return_classes() -> None:
    from news import loaders

    factories: list[Callable[[], type[Any]]] = [
        cast(Callable[[], type[Any]], loaders.get_akshare_news_loader),
        cast(Callable[[], type[Any]], loaders.get_baidu_economic_loader),
        cast(Callable[[], type[Any]], loaders.get_cls_xinhua_loader),
        cast(Callable[[], type[Any]], loaders.get_eastmoney_news_loader),
        cast(Callable[[], type[Any]], loaders.get_nbs_news_loader),
    ]

    for f in factories:
        cls = f()
        assert isinstance(cls, type)


def test_news_loader_public_lazy_surface_is_explicit() -> None:
    from news import loaders

    assert loaders._LOADER_CLASS_BY_KEY["akshare"] == (
        "news.loaders.akshare_news_loader",
        "AkShareNewsLoader",
    )
    load_loader_class = cast(Any, loaders._load_loader_class)
    assert load_loader_class("eastmoney").__name__ == "EastMoneyNewsLoader"


def test_news_analyzer_public_lazy_surface_is_explicit() -> None:
    from news import analyzers

    get_news_policy_analyzer = cast(Any, analyzers.get_news_policy_analyzer)
    cls = get_news_policy_analyzer()
    assert cls.__name__ == "NewsPolicyAnalyzer"


def test_signal_fuser_instantiable() -> None:
    from news.signal_fuser import SignalFuser

    fuser = SignalFuser(config_path="news/config/signal_caps.json")
    assert fuser is not None
