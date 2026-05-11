"""
文件路径：tests/unit/share/contracts/test_market_env_axis_candidate_diagnostic_only.py
文件名：test_market_env_axis_candidate_diagnostic_only.py
文件职责：
- 锁定 MarketEnv 五轴候选字段只允许作为诊断专用；
- 防止低质量五轴字段重新进入 LGBM/RL/交易/仓位/Team Gate 正式消费者。
"""

from __future__ import annotations

from share.contracts.market_env_contracts import D1_MARKET_ENV_AXIS_CANDIDATE_FEATURE_NAMES
from share.contracts.stock_selection_feature_supply_registry import (
    get_stock_selection_feature_supply_registry,
)
from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH_SECTOR_RAW
from strategies.ai_traders.trader_stable import build_trading_env_observation_contract
from zservices.training.lgbm_training_runtime import _resolve_lgbm_ranker_feature_contract


FORMAL_CONSUMERS = {"lgbm", "rl", "trading", "position_sizing", "team_gate"}


def test_market_env_axis_candidates_are_diagnostic_only_in_feature_registry() -> None:
    registry = get_stock_selection_feature_supply_registry()

    for feature_name in D1_MARKET_ENV_AXIS_CANDIDATE_FEATURE_NAMES:
        spec = registry[feature_name]
        assert spec["status"] == "diagnostic_only"
        assert spec["enabled_by_default"] is False
        assert tuple(spec["consumers"]) == ("diagnostic",)
        assert FORMAL_CONSUMERS.isdisjoint(set(spec["consumers"]))
        assert "formal_consumers_zero" in tuple(spec["notes"])


def test_market_env_axis_candidates_have_zero_formal_training_consumers() -> None:
    axis_fields = set(D1_MARKET_ENV_AXIS_CANDIDATE_FEATURE_NAMES)

    lgbm_contract = _resolve_lgbm_ranker_feature_contract()
    assert axis_fields.isdisjoint(set(lgbm_contract["feature_cols"]))

    rl_formal_contract = build_trading_env_observation_contract(
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_market_env_raw_facts=True,
        enable_stock_behavior_features=True,
    )
    formal_market_env_fields = set(rl_formal_contract["feature_groups"]["market_env"])
    assert axis_fields.isdisjoint(formal_market_env_fields)


def test_raw_sector_observation_excludes_sector_state_codes() -> None:
    forbidden_sector_state_fields = {
        "sector_heat_level_code",
        "sector_heat_resonance_level_code",
        "sector_heat_trend_phase_code",
    }
    contract = build_trading_env_observation_contract(
        enable_sector_features=True,
        enable_sector_raw_facts=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_market_env_raw_facts=True,
        enable_market_env_raw_breadth=True,
        enable_stock_behavior_features=True,
    )

    assert contract["schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH_SECTOR_RAW
    assert forbidden_sector_state_fields.isdisjoint(set(contract["feature_names"]))
    assert forbidden_sector_state_fields.isdisjoint(set(contract["feature_groups"]["sector"]))
