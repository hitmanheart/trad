"""
文件路径：tests/unit/share/contracts/test_stock_selection_feature_supply_registry_sector_moneyflow.py
文件名：test_stock_selection_feature_supply_registry_sector_moneyflow.py
文件职责：验证板块资金流旧字段退役与新候选字段 research-only 契约，避免未来误回归到正式主链。
"""

from __future__ import annotations

from share.contracts.stock_selection_feature_supply_registry import get_stock_selection_feature_supply_registry


def _require_string_tuple(value: object) -> tuple[str, ...]:
    assert isinstance(value, (list, tuple))
    assert all(isinstance(item, str) for item in value)
    return tuple(value)


def test_sector_moneyflow_registry_marks_deprecated_and_candidate_features() -> None:
    registry = get_stock_selection_feature_supply_registry()

    industry_rate = registry["industry_net_amount_rate"]
    assert industry_rate["status"] == "deprecated"
    assert industry_rate["replacement_feature"] == "industry_flow_balance_ratio"
    assert "forbidden_in_formal_rl" in _require_string_tuple(industry_rate["notes"])

    concept_strength = registry["concept_moneyflow_strength"]
    assert concept_strength["status"] == "deprecated"
    assert concept_strength["replacement_feature"] == "concept_net_amount_per_company"
    assert "do_not_reintroduce_without_contract_update" in _require_string_tuple(concept_strength["notes"])

    industry_balance = registry["industry_flow_balance_ratio"]
    assert industry_balance["status"] == "active"
    assert industry_balance["source_provider"] == "sector_feature_provider"
    assert _require_string_tuple(industry_balance["consumers"]) == ("lgbm", "rl", "research")
    assert industry_balance["enabled_by_default"] is True
    assert "formal_top3" in _require_string_tuple(industry_balance["notes"])

    concept_per_company = registry["concept_net_amount_per_company"]
    assert concept_per_company["status"] == "candidate"
    assert concept_per_company["source_provider"] == "sector_feature_provider_research"
    assert _require_string_tuple(concept_per_company["consumers"]) == ("research",)
    assert "candidate_family=net_amount_per_company" in _require_string_tuple(concept_per_company["notes"])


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
        assert _require_string_tuple(spec["consumers"]) == ("lgbm", "research")
        assert "candidate_only" in _require_string_tuple(spec["notes"])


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
        assert _require_string_tuple(spec["consumers"]) == ("lgbm", "research")
        assert "research_only" in _require_string_tuple(spec["notes"])


def test_market_heat_plus_structure_candidate_registry_is_research_only() -> None:
    registry = get_stock_selection_feature_supply_registry(
        feature_set_version="stock_selection_features_v10_1_market_heat_plus_structure_candidate",
    )

    for name, source_provider in (
        ("relative_strength_20d", "stock_behavior_snapshot"),
        ("volume_ratio_10d", "stock_behavior_snapshot"),
        ("structure_pullback_quality", "structure_intent_report"),
        ("structure_distribution_risk_score", "structure_intent_report"),
    ):
        spec = registry[name]
        assert spec["feature_set_version"] == "stock_selection_features_v10_1_market_heat_plus_structure_candidate"
        assert spec["source_provider"] == source_provider
        assert spec["status"] == "candidate"
        assert spec["enabled_by_default"] is False
        assert _require_string_tuple(spec["consumers"]) == ("lgbm", "research")
        assert "research_only" in _require_string_tuple(spec["notes"])


def test_v11_structure_stable_heat_registry_marks_formal_shared_and_stable_only_fields() -> None:
    registry = get_stock_selection_feature_supply_registry(
        feature_set_version="stock_selection_features_v11_structure_stable_heat",
    )

    for name in ("structure_pullback_quality", "structure_distribution_risk_score"):
        spec = registry[name]
        assert spec["feature_set_version"] == "stock_selection_features_v11_structure_stable_heat"
        assert spec["source_provider"] == "structure_intent_fullscope_report"
        assert spec["status"] == "active"
        assert spec["enabled_by_default"] is True
        assert "formal_shared" in _require_string_tuple(spec["notes"])

    for name in ("relative_strength_20d", "volume_ratio_10d"):
        spec = registry[name]
        assert spec["feature_set_version"] == "stock_selection_features_v11_structure_stable_heat"
        assert spec["source_provider"] == "stock_behavior_snapshot"
        assert spec["status"] == "active"
        assert spec["enabled_by_default"] is False
        assert "formal_stable_only" in _require_string_tuple(spec["notes"])


def test_v11_1_energy_profile_candidate_registry_marks_energy_fields_candidate_only() -> None:
    registry = get_stock_selection_feature_supply_registry(
        feature_set_version="stock_selection_features_v11_1_energy_profile_candidate",
    )

    for name in (
        "amount_ratio_10v10",
        "volume_ratio_10v10",
        "energy_confirm_uptrend",
        "energy_stall_risk",
        "quiet_pullback_quality",
    ):
        spec = registry[name]
        assert spec["feature_set_version"] == "stock_selection_features_v11_1_energy_profile_candidate"
        assert spec["source_provider"] == "stock_behavior_snapshot"
        assert spec["status"] == "candidate"
        assert spec["enabled_by_default"] is True
        assert _require_string_tuple(spec["consumers"]) == ("lgbm", "research")
        assert "candidate_energy_profile_v1" in _require_string_tuple(spec["notes"])


def test_v11_1_energy_profile_trader_specific_registry_marks_energy_fields_formal() -> None:
    registry = get_stock_selection_feature_supply_registry(
        feature_set_version="stock_selection_features_v11_1_energy_profile_trader_specific",
    )

    for name in (
        "amount_ratio_10v10",
        "volume_ratio_10v10",
        "energy_confirm_uptrend",
        "energy_stall_risk",
        "quiet_pullback_quality",
    ):
        spec = registry[name]
        assert spec["feature_set_version"] == "stock_selection_features_v11_1_energy_profile_trader_specific"
        assert spec["source_provider"] == "stock_behavior_snapshot"
        assert spec["status"] == "active"
        assert spec["enabled_by_default"] is True
        assert _require_string_tuple(spec["consumers"]) == ("lgbm", "research")
        assert "formal_trader_specific" in _require_string_tuple(spec["notes"])
        assert "enabled_for_trend_opportunistic_explorer" in _require_string_tuple(spec["notes"])

    for name in ("relative_strength_20d", "volume_ratio_10d"):
        spec = registry[name]
        assert spec["status"] == "active"
        assert "formal_stable_only" in _require_string_tuple(spec["notes"])
