"""
文件路径：strategies/stock_selector_lgbm_feature_sets.py
文件名：stock_selector_lgbm_feature_sets.py
文件职责：
- 收口 LGBMRanker 选股 feature set 的 serving 版本识别与 marker 列推断；
- 让 stock_selector_lgbm_ranker.py 保持评分主流程职责，避免历史/候选 marker set 继续堆积在评分文件中。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from share.contracts.sector_moneyflow_feature_contracts import (
    SECTOR_MONEYFLOW_TOP3_FORMAL_FEATURE_NAMES,
    SECTOR_WEAK_MONEYFLOW_LEGACY_FEATURE_NAMES,
)
from share.utils.stock_selection_feature_builders import (
    STOCK_SELECTION_FEATURES_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE,
    STOCK_SELECTION_FEATURES_V10_2B_STRUCTURE_CANDIDATE,
    STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
    STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT,
)

STOCK_SELECTION_FEATURES_V2 = "stock_selection_features_v2"
STOCK_SELECTION_FEATURES_V3 = "stock_selection_features_v3"
STOCK_SELECTION_FEATURES_V4 = "stock_selection_features_v4"
STOCK_SELECTION_FEATURES_V5 = "stock_selection_features_v5"
STOCK_SELECTION_FEATURES_V6_SECTOR_TOP3 = "stock_selection_features_v6_sector_top3"
STOCK_SELECTION_FEATURES_V7_SECTOR_RESONANCE_CANDIDATE = (
    "stock_selection_features_v7_sector_resonance_candidate"
)
STOCK_SELECTION_FEATURES_V9_STRUCTURE_INTENT_CANDIDATE = "stock_selection_features_v9_structure_intent_candidate"

LGBM_RANKER_BUILDER_V2 = "v2"
LGBM_RANKER_BUILDER_V3 = "v3"
LGBM_RANKER_BUILDER_V4 = "v4"
LGBM_RANKER_BUILDER_V5 = "v5"
LGBM_RANKER_BUILDER_V6 = "v6"
LGBM_RANKER_BUILDER_V7 = "v7_sector_resonance"
LGBM_RANKER_BUILDER_V9_STRUCTURE = "v9_structure"
LGBM_RANKER_BUILDER_V10_1_MARKET_HEAT_STRUCTURE = "v10_1_market_heat_structure"
LGBM_RANKER_BUILDER_V11_1_ENERGY = "v11_1_energy"


@dataclass(frozen=True)
class LGBMRankerServingFeatureSetSpec:
    feature_set_version: str
    builder_family: str
    uses_v6_base_sources: bool = False
    uses_sector_summary: bool = False
    uses_fina_pit: bool = False
    uses_market_env_and_behavior: bool = False


SUPPORTED_LGBM_RANKER_SERVING_FEATURE_SET_VERSIONS: frozenset[str] = frozenset(
    {
        STOCK_SELECTION_FEATURES_V2,
        STOCK_SELECTION_FEATURES_V3,
        STOCK_SELECTION_FEATURES_V4,
        STOCK_SELECTION_FEATURES_V5,
        STOCK_SELECTION_FEATURES_V6_SECTOR_TOP3,
        STOCK_SELECTION_FEATURES_V7_SECTOR_RESONANCE_CANDIDATE,
        STOCK_SELECTION_FEATURES_V9_STRUCTURE_INTENT_CANDIDATE,
        STOCK_SELECTION_FEATURES_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE,
        STOCK_SELECTION_FEATURES_V10_2B_STRUCTURE_CANDIDATE,
        STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT,
        STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
    }
)

_V3_MARKER_FEATURES = frozenset(
    {
        "pe_ttm",
        "pb",
        "ps_ttm",
        "dv_ttm",
        "turnover_rate_f",
        "total_mv_log",
        "circ_mv_log",
        "industry_code",
        "sector_pct_change",
        "sector_turnover_rate",
        "sector_count",
        "margin_balance_ratio",
        "margin_buy_chg_5d",
    }
)
_V4_MARKER_FEATURES = frozenset(
    {
        "roe",
        "gross_margin",
        "debt_to_assets",
        "ocf_to_or",
        "current_ratio",
    }
)
_V5_MARKER_FEATURES = frozenset(
    {
        "ma_spread_5_20",
        "ma_spread_20_60",
        "trend_persistence_10d",
        "pullback_from_20d_high",
        "upside_capture_5d",
        "downside_capture_5d",
        "mfe_5d",
        "mae_5d",
        "profit_loss_asymmetry_5d",
        "industry_net_amount",
        "concept_net_amount",
        "sector_heat_level_code",
        "sector_heat_strength",
        "sector_heat_persistence",
        "sector_breadth_ratio",
        "sector_concentration_hhi",
        *SECTOR_WEAK_MONEYFLOW_LEGACY_FEATURE_NAMES,
        "market_env_prob_high_volatility",
        "market_env_prob_low_volatility",
        "market_env_prob_trend_up",
        "market_env_prob_trend_down",
        "market_env_prob_neutral",
        "market_env_probability_top2_margin",
        "amplitude_mean_20d",
        "gap_up_freq_20d",
        "limit_up_like_freq_60d",
        "long_upper_shadow_freq_20d",
        "long_lower_shadow_freq_20d",
        "turnover_spike_freq_20d",
        "return_skew_20d",
        "crash_tail_ratio_20d",
    }
)
_V6_MARKER_FEATURES = frozenset(SECTOR_MONEYFLOW_TOP3_FORMAL_FEATURE_NAMES)
_V7_MARKER_FEATURES = frozenset({"sector_heat_resonance_score"})
_V9_STRUCTURE_MARKER_FEATURES = frozenset(
    {
        "structure_pullback_quality",
        "structure_distribution_risk_score",
    }
)
_V10_MARKET_HEAT_MARKER_FEATURES = frozenset(
    {
        "relative_strength_20d",
        "volume_ratio_10d",
    }
)
_V11_1_ENERGY_MARKER_FEATURES = frozenset(
    {
        "amount_ratio_10v10",
        "volume_ratio_10v10",
        "energy_confirm_uptrend",
        "energy_stall_risk",
        "quiet_pullback_quality",
    }
)

_MARKER_FEATURE_SETS: dict[str, frozenset[str]] = {
    STOCK_SELECTION_FEATURES_V3: _V3_MARKER_FEATURES,
    STOCK_SELECTION_FEATURES_V4: _V4_MARKER_FEATURES,
    STOCK_SELECTION_FEATURES_V5: _V5_MARKER_FEATURES,
    STOCK_SELECTION_FEATURES_V6_SECTOR_TOP3: _V6_MARKER_FEATURES,
    STOCK_SELECTION_FEATURES_V7_SECTOR_RESONANCE_CANDIDATE: _V7_MARKER_FEATURES,
    STOCK_SELECTION_FEATURES_V9_STRUCTURE_INTENT_CANDIDATE: _V9_STRUCTURE_MARKER_FEATURES,
    STOCK_SELECTION_FEATURES_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE: _V10_MARKET_HEAT_MARKER_FEATURES,
    STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC: _V11_1_ENERGY_MARKER_FEATURES,
}

_SERVING_FEATURE_SET_SPECS: dict[str, LGBMRankerServingFeatureSetSpec] = {
    STOCK_SELECTION_FEATURES_V2: LGBMRankerServingFeatureSetSpec(
        feature_set_version=STOCK_SELECTION_FEATURES_V2,
        builder_family=LGBM_RANKER_BUILDER_V2,
    ),
    STOCK_SELECTION_FEATURES_V3: LGBMRankerServingFeatureSetSpec(
        feature_set_version=STOCK_SELECTION_FEATURES_V3,
        builder_family=LGBM_RANKER_BUILDER_V3,
        uses_v6_base_sources=True,
    ),
    STOCK_SELECTION_FEATURES_V4: LGBMRankerServingFeatureSetSpec(
        feature_set_version=STOCK_SELECTION_FEATURES_V4,
        builder_family=LGBM_RANKER_BUILDER_V4,
        uses_v6_base_sources=True,
        uses_fina_pit=True,
    ),
    STOCK_SELECTION_FEATURES_V5: LGBMRankerServingFeatureSetSpec(
        feature_set_version=STOCK_SELECTION_FEATURES_V5,
        builder_family=LGBM_RANKER_BUILDER_V5,
        uses_v6_base_sources=True,
        uses_sector_summary=True,
        uses_fina_pit=True,
        uses_market_env_and_behavior=True,
    ),
    STOCK_SELECTION_FEATURES_V6_SECTOR_TOP3: LGBMRankerServingFeatureSetSpec(
        feature_set_version=STOCK_SELECTION_FEATURES_V6_SECTOR_TOP3,
        builder_family=LGBM_RANKER_BUILDER_V6,
        uses_v6_base_sources=True,
        uses_sector_summary=True,
        uses_fina_pit=True,
        uses_market_env_and_behavior=True,
    ),
    STOCK_SELECTION_FEATURES_V7_SECTOR_RESONANCE_CANDIDATE: LGBMRankerServingFeatureSetSpec(
        feature_set_version=STOCK_SELECTION_FEATURES_V7_SECTOR_RESONANCE_CANDIDATE,
        builder_family=LGBM_RANKER_BUILDER_V7,
        uses_v6_base_sources=True,
        uses_sector_summary=True,
        uses_fina_pit=True,
        uses_market_env_and_behavior=True,
    ),
    STOCK_SELECTION_FEATURES_V9_STRUCTURE_INTENT_CANDIDATE: LGBMRankerServingFeatureSetSpec(
        feature_set_version=STOCK_SELECTION_FEATURES_V9_STRUCTURE_INTENT_CANDIDATE,
        builder_family=LGBM_RANKER_BUILDER_V9_STRUCTURE,
        uses_v6_base_sources=True,
        uses_sector_summary=True,
        uses_fina_pit=True,
        uses_market_env_and_behavior=True,
    ),
    STOCK_SELECTION_FEATURES_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE: LGBMRankerServingFeatureSetSpec(
        feature_set_version=STOCK_SELECTION_FEATURES_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE,
        builder_family=LGBM_RANKER_BUILDER_V10_1_MARKET_HEAT_STRUCTURE,
        uses_v6_base_sources=True,
        uses_sector_summary=True,
        uses_fina_pit=True,
        uses_market_env_and_behavior=True,
    ),
    STOCK_SELECTION_FEATURES_V10_2B_STRUCTURE_CANDIDATE: LGBMRankerServingFeatureSetSpec(
        feature_set_version=STOCK_SELECTION_FEATURES_V10_2B_STRUCTURE_CANDIDATE,
        builder_family=LGBM_RANKER_BUILDER_V9_STRUCTURE,
        uses_v6_base_sources=True,
        uses_sector_summary=True,
        uses_fina_pit=True,
        uses_market_env_and_behavior=True,
    ),
    STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT: LGBMRankerServingFeatureSetSpec(
        feature_set_version=STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT,
        builder_family=LGBM_RANKER_BUILDER_V10_1_MARKET_HEAT_STRUCTURE,
        uses_v6_base_sources=True,
        uses_sector_summary=True,
        uses_fina_pit=True,
        uses_market_env_and_behavior=True,
    ),
    STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC: LGBMRankerServingFeatureSetSpec(
        feature_set_version=STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
        builder_family=LGBM_RANKER_BUILDER_V11_1_ENERGY,
        uses_v6_base_sources=True,
        uses_sector_summary=True,
        uses_fina_pit=True,
        uses_market_env_and_behavior=True,
    ),
}


def get_lgbm_ranker_marker_feature_sets() -> dict[str, frozenset[str]]:
    return dict(_MARKER_FEATURE_SETS)


def get_lgbm_ranker_serving_feature_set_spec(
    feature_set_version: str | None,
) -> LGBMRankerServingFeatureSetSpec | None:
    version = str(feature_set_version or "").strip()
    return _SERVING_FEATURE_SET_SPECS.get(version)


def resolve_feature_set_version_from_payload(payload: Mapping[str, object]) -> tuple[str | None, str]:
    explicit = str(payload.get("feature_set_version") or "").strip()
    if explicit:
        if explicit in SUPPORTED_LGBM_RANKER_SERVING_FEATURE_SET_VERSIONS:
            return explicit, "payload_explicit"
        return None, f"unsupported_feature_set_version:{explicit}"

    raw_cols = payload.get("feature_cols")
    iterable_cols = raw_cols if isinstance(raw_cols, (list, tuple, set)) else ()
    cols = {
        str(col).strip()
        for col in iterable_cols
        if isinstance(col, str) and str(col).strip()
    }
    if not cols:
        return None, "missing_feature_set_version_and_feature_cols"
    if cols & _V7_MARKER_FEATURES:
        return STOCK_SELECTION_FEATURES_V7_SECTOR_RESONANCE_CANDIDATE, "inferred_from_v7_marker_cols"
    if cols & _V11_1_ENERGY_MARKER_FEATURES:
        return STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC, "inferred_from_v11_1_marker_cols"
    if cols & _V9_STRUCTURE_MARKER_FEATURES and cols & _V10_MARKET_HEAT_MARKER_FEATURES:
        return STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT, "inferred_from_v11_marker_cols"
    if cols & _V9_STRUCTURE_MARKER_FEATURES:
        return STOCK_SELECTION_FEATURES_V9_STRUCTURE_INTENT_CANDIDATE, "inferred_from_v9_marker_cols"
    if cols & _V6_MARKER_FEATURES:
        return STOCK_SELECTION_FEATURES_V6_SECTOR_TOP3, "inferred_from_v6_marker_cols"
    if cols & _V5_MARKER_FEATURES:
        return STOCK_SELECTION_FEATURES_V5, "inferred_from_v5_marker_cols"
    if cols & _V4_MARKER_FEATURES:
        return STOCK_SELECTION_FEATURES_V4, "inferred_from_v4_marker_cols"
    if cols & _V3_MARKER_FEATURES:
        return STOCK_SELECTION_FEATURES_V3, "inferred_from_v3_marker_cols"
    return None, "missing_feature_set_version_no_unique_marker_cols"
