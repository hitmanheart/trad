"""
File: tests/news/test_news_smoke_imports.py
Purpose: Smoke tests for news modules (importable; no network).
"""

import importlib
from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path

import pandas as pd


def test_news_modules_importable() -> None:
    # Keep this list small: smoke only, no behavior assertions.
    modules = [
        "news.adaptive_news_weight_engine",
        "news.ab_testing.news_policy_ab_tester",
        "news.feature_bus",
        "news.structured_news_analyzer",
        "news.analyzers.news_policy_analyzer",
        "news.signal_fuser",
    ]
    for m in modules:
        module = importlib.import_module(m)
        assert module.__name__ == m


def test_news_loader_factories_return_classes() -> None:
    from news import loaders

    factories: list[Callable[[], type[object]]] = [
        loaders.get_akshare_news_loader,
        loaders.get_baidu_economic_loader,
        loaders.get_cls_xinhua_loader,
        loaders.get_eastmoney_news_loader,
        loaders.get_nbs_news_loader,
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
    assert loaders._load_loader_class("eastmoney").__name__ == "EastMoneyNewsLoader"


def test_news_analyzer_public_lazy_surface_is_explicit() -> None:
    from news import analyzers

    cls = analyzers.get_news_policy_analyzer()
    assert cls.__name__ == "NewsPolicyAnalyzer"


def test_signal_fuser_instantiable() -> None:
    from news.signal_fuser import SignalFuser

    fuser = SignalFuser(config_path="news/config/signal_caps.json")
    assert fuser is not None


def test_news_placeholder_services_use_object_payloads() -> None:
    from news.event_chain_tracker import EventChainTracker
    from news.policy_impact_evaluator import PolicyImpactEvaluator
    from news.structured_news_analyzer import StructuredNewsAnalyzer

    assert StructuredNewsAnalyzer().analyze_news({"title": "demo"}) == {}
    assert PolicyImpactEvaluator().evaluate_impact({"policy": "demo"}) == {}
    assert EventChainTracker().track_event_chain([{"event": "demo"}]) == []

    assert StructuredNewsAnalyzer.analyze_news.__annotations__ == {
        "news_data": dict[str, object],
        "return": dict[str, object],
    }
    assert PolicyImpactEvaluator.evaluate_impact.__annotations__ == {
        "policy_data": dict[str, object],
        "return": dict[str, object],
    }
    assert EventChainTracker.track_event_chain.__annotations__ == {
        "events": list[object],
        "return": list[object],
    }


def test_feature_bus_uses_object_payloads_and_keeps_stats_behavior() -> None:
    from news.feature_bus import FeatureBus, FeatureRows, FeatureStats

    bus = FeatureBus()
    aligned = bus.align_features_to_dates(
        [{"date": date(2026, 1, 1), "news_signal": 1.0}],
        [date(2026, 1, 1), date(2026, 1, 2)],
    )
    assert list(aligned["news_signal"]) == [1.0, 1.0]

    stats = bus.get_feature_stats(pd.DataFrame({"score": [1.0, 3.0]}))
    assert stats["score"]["mean"] == 2.0
    assert stats["score"]["count"] == 2

    assert FeatureBus.align_features_to_dates.__annotations__["features"] == FeatureRows
    assert FeatureBus.get_feature_stats.__annotations__["return"] == FeatureStats


def test_adaptive_news_weight_engine_uses_object_config_payload(tmp_path: Path) -> None:
    from news.adaptive_news_weight_engine import (
        AdaptiveNewsWeightEngine,
        JsonDict,
        TrainingTrigger,
    )

    engine = AdaptiveNewsWeightEngine(
        {
            "data_dir": str(tmp_path),
            "default_weight": 0.7,
            "performance_window": 10,
        }
    )

    assert engine.get_weight("missing-source") == 0.7
    engine.trigger_training("manual", {"reason": "smoke"})

    assert TrainingTrigger.__annotations__["details"] == JsonDict
    assert AdaptiveNewsWeightEngine.trigger_training.__annotations__["details"] == (
        Mapping[str, object] | None
    )


def test_news_policy_ab_tester_uses_object_payloads() -> None:
    from news.ab_testing.news_policy_ab_tester import JsonDict, NewsPolicyABTester

    tester = NewsPolicyABTester({"experiment_duration_days": "3"})
    experiment = tester.setup_news_experiment(["champion", "challenger"])
    result = tester.evaluate_news_impact(
        pd.DataFrame({"returns": [0.01, 0.02]}),
        pd.DataFrame({"returns": [0.02, 0.03]}),
    )
    summary = tester.get_experiment_summary("exp-1")

    assert experiment["status"] == "active"
    assert result["experiment_type"] == "news_weight"
    assert summary["experiment_id"] == "exp-1"
    assert NewsPolicyABTester.setup_news_experiment.__annotations__["return"] == JsonDict
    assert NewsPolicyABTester.evaluate_news_impact.__annotations__["return"] == JsonDict
    assert NewsPolicyABTester.get_experiment_summary.__annotations__["return"] == JsonDict
