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

from share.contracts.model_version_contracts import (
    STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION,
    STOCK_SELECTION_LGBM_FEATURE_SET_VERSION,
)

LGBM_RANKER_BUILDER_V11_1_ENERGY = "v11_1_energy"
LGBM_RANKER_BUILDER_V12_ADJUSTED_PRICE = "v12_adjusted_price"

ARCHIVED_LGBM_RANKER_SERVING_FEATURE_SET_VERSIONS: frozenset[str] = frozenset(
    {
        "stock_selection_features_v2",
        "stock_selection_features_v3",
        "stock_selection_features_v4",
        "stock_selection_features_v5",
        "stock_selection_features_v6_sector_top3",
        "stock_selection_features_v7_sector_resonance_candidate",
        "stock_selection_features_v9_structure_intent_candidate",
        "stock_selection_features_v10_1_market_heat_plus_structure_candidate",
        "stock_selection_features_v10_2b_structure_candidate",
        "stock_selection_features_v11_structure_stable_heat",
    }
)


@dataclass(frozen=True)
class LGBMRankerServingFeatureSetSpec:
    feature_set_version: str
    builder_family: str
    uses_v6_base_sources: bool = False
    uses_sector_summary: bool = False
    uses_fina_pit: bool = False
    uses_market_env_and_behavior: bool = False


SUPPORTED_LGBM_RANKER_SERVING_FEATURE_SET_VERSIONS: frozenset[str] = frozenset(
    {STOCK_SELECTION_LGBM_FEATURE_SET_VERSION, STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION}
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
    STOCK_SELECTION_LGBM_FEATURE_SET_VERSION: _V11_1_ENERGY_MARKER_FEATURES,
    STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION: _V11_1_ENERGY_MARKER_FEATURES,
}

_SERVING_FEATURE_SET_SPECS: dict[str, LGBMRankerServingFeatureSetSpec] = {
    STOCK_SELECTION_LGBM_FEATURE_SET_VERSION: LGBMRankerServingFeatureSetSpec(
        feature_set_version=STOCK_SELECTION_LGBM_FEATURE_SET_VERSION,
        builder_family=LGBM_RANKER_BUILDER_V11_1_ENERGY,
        uses_v6_base_sources=True,
        uses_sector_summary=True,
        uses_fina_pit=True,
        uses_market_env_and_behavior=True,
    ),
    STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION: LGBMRankerServingFeatureSetSpec(
        feature_set_version=STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION,
        builder_family=LGBM_RANKER_BUILDER_V12_ADJUSTED_PRICE,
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
        if explicit in ARCHIVED_LGBM_RANKER_SERVING_FEATURE_SET_VERSIONS:
            return None, f"archived_feature_set_version:{explicit}"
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
    if cols & _V11_1_ENERGY_MARKER_FEATURES:
        return STOCK_SELECTION_LGBM_FEATURE_SET_VERSION, "inferred_from_v11_1_marker_cols"
    return None, "missing_feature_set_version_no_unique_marker_cols"
