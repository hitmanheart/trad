"""
File: tools/diagnostics/sentiment_feature_integration_check.py
Purpose: Manual sentiment feature integration check (NOT part of pytest).

Design:
- Default is offline + deterministic. It validates that FeatureBuilder can
  produce sentiment feature keys/metadata without requiring network access.
- Optional --live tries a real NewsPolicyAnalyzer call; it may require network
  and local config, and will fail-fast if it cannot run.
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    # Ensure in-repo packages (e.g., config/) win over any site-packages name conflicts.
    sys.path.insert(0, str(_REPO_ROOT))

# Guard against third-party packages polluting sys.modules["config"].
cfg_mod = sys.modules.get("config")
cfg_file = str(getattr(cfg_mod, "__file__", "") or "")
expected_cfg = str((_REPO_ROOT / "config" / "__init__.py").resolve())
if cfg_mod is not None and cfg_file and cfg_file != expected_cfg:
    sys.modules.pop("config", None)

# Eagerly import the in-repo config package to stabilize subsequent imports.

importlib.import_module("config")



EXPECTED_FEATURES = [
    "news_sentiment",
    "policy_sentiment",
    "composite_sentiment",
    "media_attention",
    "sentiment_volatility",
]


def _build_deterministic_market_data() -> pd.DataFrame:
    dates = pd.date_range(start="2024-01-01", end="2024-01-10", freq="D")
    rng = np.random.default_rng(42)
    return pd.DataFrame(
        {
            "open": rng.uniform(10, 20, len(dates)),
            "high": rng.uniform(15, 25, len(dates)),
            "low": rng.uniform(8, 15, len(dates)),
            "close": rng.uniform(12, 22, len(dates)),
            "volume": rng.uniform(1_000_000, 5_000_000, len(dates)),
        },
        index=dates,
    )


def _offline_feature_builder_check() -> dict[str, Any]:
    from strategies.moe.feature_builder import FeatureBuilder

    fb = FeatureBuilder()
    # Force offline/fallback behavior if the builder caches analyzers.
    if hasattr(fb, "_news_analyzer"):
        fb._news_analyzer = None  # type: ignore[attr-defined]

    market_data = _build_deterministic_market_data()
    features, metadata = fb._build_sentiment_features(market_data=market_data, stock_code="000001.SZ")

    missing = [k for k in EXPECTED_FEATURES if k not in features]
    if missing:
        raise AssertionError(f"Missing sentiment features: {missing}")

    # Offline expectation: values should be bounded. Many implementations return
    # neutral defaults when analyzers are unavailable.
    for k in EXPECTED_FEATURES:
        v = float(features[k])
        if "sentiment" in k:
            if not (-1.0 <= v <= 1.0):
                raise AssertionError(f"{k} out of range [-1, 1]: {v}")
        else:
            if not (0.0 <= v <= 1.0):
                raise AssertionError(f"{k} out of range [0, 1]: {v}")

    # Metadata should exist and be typed as SENTIMENT.
    for k in EXPECTED_FEATURES:
        if k not in metadata:
            raise AssertionError(f"Missing sentiment metadata: {k}")
        m = metadata[k]
        if getattr(getattr(m, "feature_type", None), "name", None) != "SENTIMENT":
            raise AssertionError(f"metadata.feature_type for {k} is not SENTIMENT: {getattr(m, 'feature_type', None)}")

    return {"ok": True, "missing": [], "features": {k: float(features[k]) for k in EXPECTED_FEATURES}}


def _live_analyzer_check() -> dict[str, Any]:
    # Import inside live mode to avoid accidental network/config dependency.
    from news.analyzers.news_policy_analyzer import NewsPolicyAnalyzer
    from news.entity_relation_extractor import EntityRelationExtractor
    from news.loaders.akshare_news_loader import AkShareNewsLoader

    analyzer = NewsPolicyAnalyzer(news_loader=AkShareNewsLoader(), entity_extractor=EntityRelationExtractor())
    target_date = datetime.now().date()
    impacts = analyzer.get_impact_on_date(target_date)
    composite_signal = analyzer.calculate_composite_signal(target_date)
    return {
        "ok": True,
        "target_date": str(target_date),
        "impact_events": int(len(impacts)),
        "composite_signal": float(composite_signal),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Manual sentiment feature integration check.")
    parser.add_argument(
        "--live",
        action="store_true",
        help="Run a real NewsPolicyAnalyzer call (may require network/config).",
    )
    args = parser.parse_args()

    report: dict[str, Any] = {"offline": None, "live": None}
    report["offline"] = _offline_feature_builder_check()

    if args.live:
        report["live"] = _live_analyzer_check()

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
