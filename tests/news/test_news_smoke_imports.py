"""
File: tests/news/test_news_smoke_imports.py
Purpose: Smoke tests for news modules (importable; no network).
"""

import importlib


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

    factories = [
        loaders.get_akshare_news_loader,
        loaders.get_baidu_economic_loader,
        loaders.get_cls_xinhua_loader,
        loaders.get_eastmoney_news_loader,
        loaders.get_nbs_news_loader,
        loaders.get_reliable_news_loader,
    ]

    for f in factories:
        cls = f()
        assert isinstance(cls, type)


def test_signal_fuser_instantiable() -> None:
    from news.signal_fuser import SignalFuser

    fuser = SignalFuser(config_path="news/config/signal_caps.json")
    assert fuser is not None
