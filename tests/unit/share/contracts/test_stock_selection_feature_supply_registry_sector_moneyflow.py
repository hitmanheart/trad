"""
文件路径：tests/unit/share/contracts/test_stock_selection_feature_supply_registry_sector_moneyflow.py
文件名：test_stock_selection_feature_supply_registry_sector_moneyflow.py
文件职责：验证板块资金流旧字段退役与新候选字段 research-only 契约，避免未来误回归到正式主链。
"""

from __future__ import annotations

from share.contracts.stock_selection_feature_supply_registry import get_stock_selection_feature_supply_registry


def test_sector_moneyflow_registry_marks_deprecated_and_candidate_features() -> None:
    registry = get_stock_selection_feature_supply_registry()

    industry_rate = registry["industry_net_amount_rate"]
    assert industry_rate["status"] == "deprecated"
    assert industry_rate["replacement_feature"] == "industry_flow_balance_ratio"
    assert "forbidden_in_formal_rl" in tuple(industry_rate["notes"])

    concept_strength = registry["concept_moneyflow_strength"]
    assert concept_strength["status"] == "deprecated"
    assert concept_strength["replacement_feature"] == "concept_net_amount_per_company"
    assert "do_not_reintroduce_without_contract_update" in tuple(concept_strength["notes"])

    industry_balance = registry["industry_flow_balance_ratio"]
    assert industry_balance["status"] == "active"
    assert industry_balance["source_provider"] == "sector_feature_provider"
    assert tuple(industry_balance["consumers"]) == ("lgbm", "rl", "research")
    assert industry_balance["enabled_by_default"] is True
    assert "formal_top3" in tuple(industry_balance["notes"])

    concept_per_company = registry["concept_net_amount_per_company"]
    assert concept_per_company["status"] == "candidate"
    assert concept_per_company["source_provider"] == "sector_feature_provider_research"
    assert tuple(concept_per_company["consumers"]) == ("research",)
    assert "candidate_family=net_amount_per_company" in tuple(concept_per_company["notes"])


def test_large_order_flow_candidate_registry_is_candidate_only() -> None:
    registry = get_stock_selection_feature_supply_registry(
        feature_set_version="stock_selection_features_v8_large_order_flow_candidate",
    )

    for name in (
        "large_order_buy_ratio",
        "large_order_net_buy_ratio",
        "large_order_net_buy_amount",
    ):
        spec = registry[name]
        assert spec["feature_set_version"] == "stock_selection_features_v8_large_order_flow_candidate"
        assert spec["source_provider"] == "fund_flow_snapshot"
        assert spec["status"] == "candidate"
        assert spec["enabled_by_default"] is False
        assert tuple(spec["consumers"]) == ("lgbm", "research")
        assert "candidate_only" in tuple(spec["notes"])


def test_structure_intent_candidate_registry_is_research_only() -> None:
    registry = get_stock_selection_feature_supply_registry(
        feature_set_version="stock_selection_features_v9_structure_intent_candidate",
    )

    for name in (
        "structure_pullback_quality",
        "structure_distribution_risk_score",
    ):
        spec = registry[name]
        assert spec["feature_set_version"] == "stock_selection_features_v9_structure_intent_candidate"
        assert spec["source_provider"] == "structure_intent_report"
        assert spec["status"] == "candidate"
        assert spec["enabled_by_default"] is False
        assert tuple(spec["consumers"]) == ("lgbm", "research")
        assert "research_only" in tuple(spec["notes"])
