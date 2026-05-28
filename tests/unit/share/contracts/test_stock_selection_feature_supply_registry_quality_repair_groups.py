"""
文件路径：tests/unit/share/contracts/test_stock_selection_feature_supply_registry_quality_repair_groups.py
文件名：test_stock_selection_feature_supply_registry_quality_repair_groups.py
文件职责：锁定 fix-rl-3 当前使用的弱组/保留组注册表边界，避免后续脑裂开发把默认启用、候选态或退役态误改乱。
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from share.contracts.stock_selection_feature_supply_registry import get_stock_selection_feature_supply_registry


def _provider_bucket() -> dict[str, list[dict[str, Any]]]:
    registry = get_stock_selection_feature_supply_registry()
    bucket: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in registry.values():
        bucket[str(item["source_provider"])].append(item)
    return bucket


def test_quality_repair_priority_groups_keep_expected_provider_boundaries() -> None:
    bucket = _provider_bucket()

    stock_behavior = bucket["stock_behavior_daily_frame"]
    assert len(stock_behavior) == 8
    assert sum(1 for item in stock_behavior if item["enabled_by_default"]) == 8
    assert {item["status"] for item in stock_behavior} == {"active"}

    fundamental = bucket["fundamental_snapshot"]
    assert len(fundamental) == 7
    assert sum(1 for item in fundamental if item["enabled_by_default"]) == 7
    assert {item["status"] for item in fundamental} == {"active"}

    sector = bucket["sector_feature_provider"]
    assert len(sector) == 10
    assert sum(1 for item in sector if item["enabled_by_default"]) == 5
    assert Counter(item["status"] for item in sector) == Counter({"active": 5, "candidate": 3, "deprecated": 2})


def test_quality_repair_keep_groups_remain_default_enabled_baseline() -> None:
    bucket = _provider_bucket()

    fina_indicator = bucket["fina_indicator_pit_provider"]
    assert len(fina_indicator) == 5
    assert sum(1 for item in fina_indicator if item["enabled_by_default"]) == 5
    assert {item["status"] for item in fina_indicator} == {"active"}

    stock_daily = bucket["stock_daily_state"]
    assert len(stock_daily) == 17
    assert sum(1 for item in stock_daily if item["enabled_by_default"]) == 17
    assert {item["status"] for item in stock_daily} == {"active"}

    margin = bucket["margin_snapshot"]
    assert len(margin) == 2
    assert sum(1 for item in margin if item["enabled_by_default"]) == 2
    assert {item["status"] for item in margin} == {"active"}
