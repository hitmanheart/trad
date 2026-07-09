"""
文件路径：tests/unit/zcore/test_market_state_provider_type_boundaries.py
文件名：test_market_state_provider_type_boundaries.py
主要功能/职责：约束 MarketStateProvider 的只读状态 payload/cache 类型边界，不改变 no_data fail-fast 语义。
"""

from __future__ import annotations

import inspect

import pandas as pd

from zcore.market_state.state_provider import JsonDict, MarketStateProvider


def test_market_state_provider_details_annotation_uses_json_dict() -> None:
    assert (
        inspect.signature(MarketStateProvider.get_market_state_with_details).return_annotation
        == JsonDict
    )


def test_market_state_provider_cache_reads_string_news_state() -> None:
    provider = MarketStateProvider(market_env_judge=None)
    data = pd.DataFrame({"close": [1.0, 2.0]})
    cache_key = provider._generate_cache_key(data, None)
    provider._cache[cache_key] = {"news_state": "volatile"}

    assert provider.get_current_market_state(data, use_cache=True) == "volatile"


def test_market_state_provider_no_judge_returns_no_data_payload() -> None:
    provider = MarketStateProvider(market_env_judge=None)

    payload = provider.get_market_state_with_details(pd.DataFrame({"close": [1.0]}))

    assert payload["status"] == "no_data"
    assert payload["unified_state"] == "no_data"
    assert payload["news_state"] == "no_data"
