"""
文件路径：share/contracts/stock_selection_feature_supply_registry.py
文件名：stock_selection_feature_supply_registry.py
文件职责：
- 作为 `stock_selection_lgbm_ranker` 特征供给方式的共享注册表 SSOT；
- 明确每个特征属于“提前派生落盘 / 共享历史扫描 / 临时现算”哪一类；
- 同时记录本地数据源就绪状态、默认启用状态、退出/替代关系，避免未来新增特征时脑裂开发。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from typing import Literal

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION
from share.utils.stock_selection_feature_builders import (
    ENERGY_PROFILE_CANDIDATE_FEATURE_NAMES,
    LARGE_ORDER_FLOW_CANDIDATE_FEATURE_NAMES,
    MARKET_HEAT_CANDIDATE_FEATURE_NAMES,
    MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE_FEATURE_NAMES,
    MARKET_HEAT_STRUCTURE_ENERGY_CANDIDATE_FEATURE_NAMES,
    SECTOR_RESONANCE_CANDIDATE_FEATURE_NAMES,
    STOCK_SELECTION_FEATURES_V7_SECTOR_RESONANCE_CANDIDATE,
    STOCK_SELECTION_FEATURES_V8_LARGE_ORDER_FLOW_CANDIDATE,
    STOCK_SELECTION_FEATURES_V9_STRUCTURE_INTENT_CANDIDATE,
    STOCK_SELECTION_FEATURES_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE,
    STOCK_SELECTION_FEATURES_V10_2A_MARKET_HEAT_CANDIDATE,
    STOCK_SELECTION_FEATURES_V10_2B_STRUCTURE_CANDIDATE,
    STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_CANDIDATE,
    STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
    STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT,
    STRUCTURE_INTENT_CANDIDATE_FEATURE_NAMES,
)

SupplyMode = Literal["derived", "shared_scan", "on_the_fly"]
OwnerLayer = Literal["range-level", "day-level", "symbol-level"]
ReadinessStatus = Literal["ready", "partial", "missing"]
FeatureStatus = Literal["active", "candidate", "deprecated", "disabled", "diagnostic_only"]
JsonDict = dict[str, object]


@dataclass(frozen=True)
class StockSelectionFeatureSupplySpec:
    feature_name: str
    feature_set_version: str
    supply_mode: SupplyMode
    owner_layer: OwnerLayer
    source_provider: str
    readiness_status: ReadinessStatus
    status: FeatureStatus
    enabled_by_default: bool
    coverage_gate_required: bool
    refresh_requirement: str
    consumers: tuple[str, ...]
    local_source_hint: str
    replacement_feature: str = ""
    deprecation_note: str = ""
    business_purpose: str = ""
    notes: tuple[str, ...] = ()


_V6: str = "stock_selection_features_v6_sector_top3"
_V7: str = STOCK_SELECTION_FEATURES_V7_SECTOR_RESONANCE_CANDIDATE
_V8: str = STOCK_SELECTION_FEATURES_V8_LARGE_ORDER_FLOW_CANDIDATE
_V9: str = STOCK_SELECTION_FEATURES_V9_STRUCTURE_INTENT_CANDIDATE
_V10_1: str = STOCK_SELECTION_FEATURES_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE
_V10_2A: str = STOCK_SELECTION_FEATURES_V10_2A_MARKET_HEAT_CANDIDATE
_V10_2B: str = STOCK_SELECTION_FEATURES_V10_2B_STRUCTURE_CANDIDATE
_V11: str = STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT
_V11_1: str = STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_CANDIDATE
_V11_1_FORMAL: str = STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC
_V12_ADJUSTED_PRICE: str = STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION


def _spec(
    *,
    feature_name: str,
    supply_mode: SupplyMode,
    owner_layer: OwnerLayer,
    source_provider: str,
    readiness_status: ReadinessStatus,
    status: FeatureStatus,
    enabled_by_default: bool,
    coverage_gate_required: bool,
    refresh_requirement: str,
    consumers: tuple[str, ...],
    local_source_hint: str,
    replacement_feature: str = "",
    deprecation_note: str = "",
    business_purpose: str = "",
    notes: tuple[str, ...] = (),
    feature_set_version: str = _V6,
) -> StockSelectionFeatureSupplySpec:
    return StockSelectionFeatureSupplySpec(
        feature_name=feature_name,
        feature_set_version=feature_set_version,
        supply_mode=supply_mode,
        owner_layer=owner_layer,
        source_provider=source_provider,
        readiness_status=readiness_status,
        status=status,
        enabled_by_default=enabled_by_default,
        coverage_gate_required=coverage_gate_required,
        refresh_requirement=refresh_requirement,
        consumers=consumers,
        local_source_hint=local_source_hint,
        replacement_feature=replacement_feature,
        deprecation_note=deprecation_note,
        business_purpose=business_purpose,
        notes=notes,
    )


_LGBM_V6_FEATURE_SUPPLY_SPECS: tuple[StockSelectionFeatureSupplySpec, ...] = (
    # v2 基础主链
    _spec(
        feature_name="atr_20d",
        supply_mode="on_the_fly",
        owner_layer="symbol-level",
        source_provider="stock_daily_state",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=False,
        refresh_requirement="none(training_state_incremental)",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/stock_daily/daily",
        business_purpose="衡量波动与风险边界，帮助少踩大亏。",
    ),
    _spec(
        feature_name="avg_amount_60d",
        supply_mode="on_the_fly",
        owner_layer="symbol-level",
        source_provider="stock_daily_state",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=False,
        refresh_requirement="none(training_state_incremental)",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/stock_daily/daily",
        business_purpose="衡量成交活跃度，避免选到太难成交的票。",
    ),
    _spec(
        feature_name="avg_volume_60d",
        supply_mode="on_the_fly",
        owner_layer="symbol-level",
        source_provider="stock_daily_state",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=False,
        refresh_requirement="none(training_state_incremental)",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/stock_daily/daily",
    ),
    _spec(
        feature_name="return_5d",
        supply_mode="on_the_fly",
        owner_layer="symbol-level",
        source_provider="stock_daily_state",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=False,
        refresh_requirement="none(training_state_incremental)",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/stock_daily/daily",
    ),
    _spec(
        feature_name="return_10d",
        supply_mode="on_the_fly",
        owner_layer="symbol-level",
        source_provider="stock_daily_state",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=False,
        refresh_requirement="none(training_state_incremental)",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/stock_daily/daily",
    ),
    _spec(
        feature_name="return_20d",
        supply_mode="on_the_fly",
        owner_layer="symbol-level",
        source_provider="stock_daily_state",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=False,
        refresh_requirement="none(training_state_incremental)",
        consumers=("lgbm", "supervised"),
        local_source_hint="trad_data/unified/raw/stock/stock_daily/daily",
    ),
    _spec(
        feature_name="return_60d",
        supply_mode="on_the_fly",
        owner_layer="symbol-level",
        source_provider="stock_daily_state",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=False,
        refresh_requirement="none(training_state_incremental)",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/stock_daily/daily",
    ),
    _spec(
        feature_name="volatility_20d",
        supply_mode="on_the_fly",
        owner_layer="symbol-level",
        source_provider="stock_daily_state",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=False,
        refresh_requirement="none(training_state_incremental)",
        consumers=("lgbm", "supervised"),
        local_source_hint="trad_data/unified/raw/stock/stock_daily/daily",
    ),
    # v3 / v4
    _spec(
        feature_name="pe_ttm",
        supply_mode="shared_scan",
        owner_layer="day-level",
        source_provider="fundamental_snapshot",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="daily_snapshot_ready",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/fundamental/daily",
    ),
    _spec(
        feature_name="pb",
        supply_mode="shared_scan",
        owner_layer="day-level",
        source_provider="fundamental_snapshot",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="daily_snapshot_ready",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/fundamental/daily",
    ),
    _spec(
        feature_name="ps_ttm",
        supply_mode="shared_scan",
        owner_layer="day-level",
        source_provider="fundamental_snapshot",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="daily_snapshot_ready",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/fundamental/daily",
    ),
    _spec(
        feature_name="dv_ttm",
        supply_mode="shared_scan",
        owner_layer="day-level",
        source_provider="fundamental_snapshot",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="daily_snapshot_ready",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/fundamental/daily",
    ),
    _spec(
        feature_name="turnover_rate_f",
        supply_mode="shared_scan",
        owner_layer="day-level",
        source_provider="fundamental_snapshot",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="daily_snapshot_ready",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/fundamental/daily",
    ),
    _spec(
        feature_name="total_mv_log",
        supply_mode="shared_scan",
        owner_layer="day-level",
        source_provider="fundamental_snapshot",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="daily_snapshot_ready",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/fundamental/daily",
    ),
    _spec(
        feature_name="circ_mv_log",
        supply_mode="shared_scan",
        owner_layer="day-level",
        source_provider="fundamental_snapshot",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="daily_snapshot_ready",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/fundamental/daily",
    ),
    _spec(
        feature_name="industry_code",
        supply_mode="shared_scan",
        owner_layer="day-level",
        source_provider="stock_basic_snapshot",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="weekly_snapshot_ready",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/basic",
    ),
    _spec(
        feature_name="margin_balance_ratio",
        supply_mode="shared_scan",
        owner_layer="day-level",
        source_provider="margin_snapshot",
        readiness_status="partial",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="daily_snapshot_ready(optional_enhancement_audit)",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/margin/daily",
        notes=("margin 当前不是 stock_behavior P0 硬依赖，但仍保留在 LGBM 特征中。",),
    ),
    _spec(
        feature_name="margin_buy_chg_5d",
        supply_mode="shared_scan",
        owner_layer="day-level",
        source_provider="margin_snapshot",
        readiness_status="partial",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="daily_snapshot_ready(optional_enhancement_audit)",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/margin/daily",
    ),
    _spec(
        feature_name="roe",
        supply_mode="shared_scan",
        owner_layer="day-level",
        source_provider="fina_indicator_pit_provider",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="quarterly_period_ready",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/fina_indicator",
    ),
    _spec(
        feature_name="gross_margin",
        supply_mode="shared_scan",
        owner_layer="day-level",
        source_provider="fina_indicator_pit_provider",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="quarterly_period_ready",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/fina_indicator",
    ),
    _spec(
        feature_name="debt_to_assets",
        supply_mode="shared_scan",
        owner_layer="day-level",
        source_provider="fina_indicator_pit_provider",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="quarterly_period_ready",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/fina_indicator",
    ),
    _spec(
        feature_name="ocf_to_or",
        supply_mode="shared_scan",
        owner_layer="day-level",
        source_provider="fina_indicator_pit_provider",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="quarterly_period_ready",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/fina_indicator",
    ),
    _spec(
        feature_name="current_ratio",
        supply_mode="shared_scan",
        owner_layer="day-level",
        source_provider="fina_indicator_pit_provider",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="quarterly_period_ready",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/fina_indicator",
    ),
    # v5 票级
    _spec(
        feature_name="ma_spread_5_20",
        supply_mode="on_the_fly",
        owner_layer="symbol-level",
        source_provider="stock_daily_state",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="none(training_state_incremental)",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/stock_daily/daily",
    ),
    _spec(
        feature_name="ma_spread_20_60",
        supply_mode="on_the_fly",
        owner_layer="symbol-level",
        source_provider="stock_daily_state",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="none(training_state_incremental)",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/stock_daily/daily",
    ),
    _spec(
        feature_name="trend_persistence_10d",
        supply_mode="on_the_fly",
        owner_layer="symbol-level",
        source_provider="stock_daily_state",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="none(training_state_incremental)",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/stock_daily/daily",
    ),
    _spec(
        feature_name="pullback_from_20d_high",
        supply_mode="on_the_fly",
        owner_layer="symbol-level",
        source_provider="stock_daily_state",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="none(training_state_incremental)",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/stock_daily/daily",
    ),
    _spec(
        feature_name="upside_capture_5d",
        supply_mode="on_the_fly",
        owner_layer="symbol-level",
        source_provider="stock_daily_state",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="none(training_state_incremental)",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/stock_daily/daily",
    ),
    _spec(
        feature_name="downside_capture_5d",
        supply_mode="on_the_fly",
        owner_layer="symbol-level",
        source_provider="stock_daily_state",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="none(training_state_incremental)",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/stock_daily/daily",
    ),
    _spec(
        feature_name="mfe_5d",
        supply_mode="on_the_fly",
        owner_layer="symbol-level",
        source_provider="stock_daily_state",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="none(training_state_incremental)",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/stock_daily/daily",
    ),
    _spec(
        feature_name="mae_5d",
        supply_mode="on_the_fly",
        owner_layer="symbol-level",
        source_provider="stock_daily_state",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="none(training_state_incremental)",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/stock_daily/daily",
    ),
    _spec(
        feature_name="profit_loss_asymmetry_5d",
        supply_mode="on_the_fly",
        owner_layer="symbol-level",
        source_provider="stock_daily_state",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="none(training_state_incremental)",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/stock/stock_daily/daily",
        business_purpose="帮助模型偏向盈亏比更好的票，而不是只看涨跌。",
    ),
    # v7 MarketEnv 概率市场表达：概率核心字段正式主链 active；五轴候选字段只保留诊断专用。
    *(
        _spec(
            feature_name=name,
            supply_mode="derived",
            owner_layer="range-level",
            source_provider="market_env_daily_facts",
            readiness_status="ready",
            status="active",
            enabled_by_default=True,
            coverage_gate_required=True,
            refresh_requirement="market_env_probability_distribution_ready",
            consumers=("lgbm", "rl"),
            local_source_hint="runtime_data + market_env daily facts cache",
            business_purpose=purpose,
        )
        for name, purpose in (
            ("market_env_prob_high_volatility", "5类概率之一：高波动概率。"),
            ("market_env_prob_low_volatility", "5类概率之一：低波动概率。"),
            ("market_env_prob_trend_up", "5类概率之一：趋势上行概率。"),
            ("market_env_prob_trend_down", "5类概率之一：趋势下行概率。"),
            ("market_env_prob_neutral", "5类概率之一：中性/震荡概率。"),
            ("market_env_probability_top1", "5类概率分布最大值；仅作兼容摘要，不代表两轴业务置信。"),
            ("market_env_probability_top2_margin", "5类 Top1 与 Top2 差距；仅作兼容边界，正式行为优先读两轴组合置信。"),
            ("market_env_probability_entropy", "概率熵，用于判断状态是否分散。"),
            ("market_env_probability_missing_flag", "概率缺失显式标记；缺失不得静默退回标签市场。"),
        )
    ),
    *(
        _spec(
            feature_name=name,
            supply_mode="derived",
            owner_layer="range-level",
            source_provider="market_env_validation",
            readiness_status="ready",
            status="diagnostic_only",
            enabled_by_default=False,
            coverage_gate_required=False,
            refresh_requirement="market_env_validation_readonly_report",
            consumers=("diagnostic",),
            local_source_hint="runtime_data/market_env_validation_last.json",
            business_purpose=purpose,
            notes=(
                "diagnostic_only",
                "formal_consumers_zero",
                "do_not_use_for_lgbm_rl_trading_position_or_team_gate",
            ),
        )
        for name, purpose in (
            ("market_env_trend_axis_score_candidate", "趋势轴同日/过去事实候选分。"),
            ("market_env_volatility_axis_score_candidate", "波动轴同日/过去事实候选分。"),
            ("market_env_location_axis_score_candidate", "位置轴同日/过去事实候选分。"),
            ("market_env_transition_axis_score_candidate", "转折轴同日/过去事实候选分。"),
            ("market_env_confidence_stability_axis_score_candidate", "置信与稳定轴同日/过去事实候选分。"),
        )
    ),
    # v5 股性：正式主链 required；当前按“日更 + 周训前补缺”保证近期训练窗口可用，全历史补齐另行推进
    _spec(
        feature_name="amplitude_mean_20d",
        supply_mode="derived",
        owner_layer="day-level",
        source_provider="stock_behavior_daily_frame",
        readiness_status="partial",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="derived_stock_behavior_ready(daily_post_stock_price_refresh+weekly_prepare)",
        consumers=("lgbm", "rl", "compare"),
        local_source_hint="trad_data/unified/derived/stock_behavior/daily",
        business_purpose="衡量股性活跃度，帮助区别容易走趋势和容易乱抖的票。",
        notes=("近期正式训练窗口由每日股价更新后的股性刷新 + 周六补缺任务保证可用；全历史补齐可独立推进。",),
    ),
    _spec(
        feature_name="gap_up_freq_20d",
        supply_mode="derived",
        owner_layer="day-level",
        source_provider="stock_behavior_daily_frame",
        readiness_status="partial",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="derived_stock_behavior_ready(daily_post_stock_price_refresh+weekly_prepare)",
        consumers=("lgbm", "rl", "compare"),
        local_source_hint="trad_data/unified/derived/stock_behavior/daily",
    ),
    _spec(
        feature_name="limit_up_like_freq_60d",
        supply_mode="derived",
        owner_layer="day-level",
        source_provider="stock_behavior_daily_frame",
        readiness_status="partial",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="derived_stock_behavior_ready(daily_post_stock_price_refresh+weekly_prepare)",
        consumers=("lgbm", "compare"),
        local_source_hint="trad_data/unified/derived/stock_behavior/daily",
    ),
    _spec(
        feature_name="long_upper_shadow_freq_20d",
        supply_mode="derived",
        owner_layer="day-level",
        source_provider="stock_behavior_daily_frame",
        readiness_status="partial",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="derived_stock_behavior_ready(daily_post_stock_price_refresh+weekly_prepare)",
        consumers=("lgbm", "compare"),
        local_source_hint="trad_data/unified/derived/stock_behavior/daily",
    ),
    _spec(
        feature_name="long_lower_shadow_freq_20d",
        supply_mode="derived",
        owner_layer="day-level",
        source_provider="stock_behavior_daily_frame",
        readiness_status="partial",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="derived_stock_behavior_ready(daily_post_stock_price_refresh+weekly_prepare)",
        consumers=("lgbm", "compare"),
        local_source_hint="trad_data/unified/derived/stock_behavior/daily",
    ),
    _spec(
        feature_name="turnover_spike_freq_20d",
        supply_mode="derived",
        owner_layer="day-level",
        source_provider="stock_behavior_daily_frame",
        readiness_status="partial",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="derived_stock_behavior_ready(daily_post_stock_price_refresh+weekly_prepare)",
        consumers=("lgbm", "rl", "compare"),
        local_source_hint="trad_data/unified/derived/stock_behavior/daily",
    ),
    _spec(
        feature_name="return_skew_20d",
        supply_mode="derived",
        owner_layer="day-level",
        source_provider="stock_behavior_daily_frame",
        readiness_status="partial",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="derived_stock_behavior_ready(daily_post_stock_price_refresh+weekly_prepare)",
        consumers=("lgbm", "rl", "compare"),
        local_source_hint="trad_data/unified/derived/stock_behavior/daily",
    ),
    _spec(
        feature_name="crash_tail_ratio_20d",
        supply_mode="derived",
        owner_layer="day-level",
        source_provider="stock_behavior_daily_frame",
        readiness_status="partial",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=True,
        refresh_requirement="derived_stock_behavior_ready(daily_post_stock_price_refresh+weekly_prepare)",
        consumers=("lgbm", "rl", "compare"),
        local_source_hint="trad_data/unified/derived/stock_behavior/daily",
        business_purpose="帮助模型更早识别容易大亏的股性尾部。",
    ),
    # v5 板块热度 / 资金流：当前先标为 candidate / partial
    _spec(
        feature_name="sector_pct_change",
        supply_mode="shared_scan",
        owner_layer="range-level",
        source_provider="sector_feature_provider",
        readiness_status="partial",
        status="candidate",
        enabled_by_default=False,
        coverage_gate_required=False,
        refresh_requirement="sector_raw_history_backfill_required",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/sector/ths_daily/daily",
        replacement_feature="market_env_prob_neutral",
        deprecation_note="当前本地 sector 日级历史源缺口过大，先退出 formal gate。",
    ),
    _spec(
        feature_name="sector_turnover_rate",
        supply_mode="shared_scan",
        owner_layer="range-level",
        source_provider="sector_feature_provider",
        readiness_status="partial",
        status="candidate",
        enabled_by_default=False,
        coverage_gate_required=False,
        refresh_requirement="sector_raw_history_backfill_required",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/sector/ths_daily/daily",
    ),
    _spec(
        feature_name="sector_count",
        supply_mode="shared_scan",
        owner_layer="range-level",
        source_provider="sector_feature_provider",
        readiness_status="partial",
        status="candidate",
        enabled_by_default=False,
        coverage_gate_required=False,
        refresh_requirement="sector_raw_history_backfill_required",
        consumers=("lgbm",),
        local_source_hint="trad_data/unified/raw/sector/ths_member + ths_index",
    ),
    _spec(
        feature_name="industry_net_amount",
        supply_mode="shared_scan",
        owner_layer="range-level",
        source_provider="sector_feature_provider",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=False,
        refresh_requirement="moneyflow_ind_ths_recent_snapshot_ready",
        consumers=("lgbm", "rl"),
        local_source_hint="trad_data/unified/raw/sector/moneyflow_ind_ths/daily",
    ),
    _spec(
        feature_name="industry_net_amount_rate",
        supply_mode="shared_scan",
        owner_layer="range-level",
        source_provider="sector_feature_provider",
        readiness_status="missing",
        status="deprecated",
        enabled_by_default=False,
        coverage_gate_required=False,
        refresh_requirement="moneyflow_ind_ths_history_backfill_required",
        consumers=("lgbm", "research"),
        local_source_hint="trad_data/unified/raw/sector/moneyflow_ind_ths/daily",
        replacement_feature="industry_flow_balance_ratio",
        deprecation_note="真实 raw 契约与历史代码假设不一致；正式 RL 已禁用，只保留历史兼容/研究对照语义。",
        notes=("forbidden_in_formal_rl", "do_not_reintroduce_without_contract_update"),
    ),
    _spec(
        feature_name="industry_flow_balance_ratio",
        supply_mode="shared_scan",
        owner_layer="range-level",
        source_provider="sector_feature_provider",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=False,
        refresh_requirement="moneyflow_ind_ths_recent_snapshot_ready",
        consumers=("lgbm", "rl", "research"),
        local_source_hint="trad_data/unified/raw/sector/moneyflow_ind_ths/daily",
        business_purpose="用真实买卖额重建行业净流入强弱比例，替代旧 net_amount_rate 幻觉字段。",
        notes=("formal_top3", "candidate_family=moneyflow_balance_ratio"),
    ),
    _spec(
        feature_name="industry_net_amount_per_company",
        supply_mode="shared_scan",
        owner_layer="range-level",
        source_provider="sector_feature_provider",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=False,
        refresh_requirement="moneyflow_ind_ths_recent_snapshot_ready",
        consumers=("lgbm", "rl", "research"),
        local_source_hint="trad_data/unified/raw/sector/moneyflow_ind_ths/daily",
        business_purpose="衡量行业板块平均到单家公司后的净流入力度，替代旧 moneyflow_strength 空壳字段。",
        notes=("formal_top3", "candidate_family=net_amount_per_company"),
    ),
    _spec(
        feature_name="concept_net_amount",
        supply_mode="shared_scan",
        owner_layer="range-level",
        source_provider="sector_feature_provider",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=False,
        refresh_requirement="moneyflow_cnt_ths_recent_snapshot_ready",
        consumers=("lgbm", "rl"),
        local_source_hint="trad_data/unified/raw/sector/moneyflow_cnt_ths/daily",
    ),
    _spec(
        feature_name="concept_net_amount_rate",
        supply_mode="shared_scan",
        owner_layer="range-level",
        source_provider="sector_feature_provider",
        readiness_status="missing",
        status="deprecated",
        enabled_by_default=False,
        coverage_gate_required=False,
        refresh_requirement="moneyflow_cnt_ths_history_backfill_required",
        consumers=("lgbm", "research"),
        local_source_hint="trad_data/unified/raw/sector/moneyflow_cnt_ths/daily",
        replacement_feature="concept_flow_balance_ratio",
        deprecation_note="真实 raw 契约与历史代码假设不一致；正式 RL 已禁用，只保留历史兼容/研究对照语义。",
        notes=("forbidden_in_formal_rl", "do_not_reintroduce_without_contract_update"),
    ),
    _spec(
        feature_name="concept_flow_balance_ratio",
        supply_mode="shared_scan",
        owner_layer="range-level",
        source_provider="sector_feature_provider",
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=False,
        refresh_requirement="moneyflow_cnt_ths_recent_snapshot_ready",
        consumers=("lgbm", "rl", "research"),
        local_source_hint="trad_data/unified/raw/sector/moneyflow_cnt_ths/daily",
        business_purpose="用真实买卖额重建概念净流入强弱比例，替代旧 net_amount_rate 幻觉字段。",
        notes=("formal_top3", "candidate_family=moneyflow_balance_ratio"),
    ),
    _spec(
        feature_name="concept_net_amount_per_company",
        supply_mode="shared_scan",
        owner_layer="range-level",
        source_provider="sector_feature_provider_research",
        readiness_status="ready",
        status="candidate",
        enabled_by_default=False,
        coverage_gate_required=False,
        refresh_requirement="moneyflow_cnt_ths_recent_snapshot_ready",
        consumers=("research",),
        local_source_hint="trad_data/unified/raw/sector/moneyflow_cnt_ths/daily",
        business_purpose="衡量概念板块平均到单家公司后的净流入力度，替代旧 moneyflow_strength 空壳字段。",
        notes=("research_only", "candidate_family=net_amount_per_company"),
    ),
    _spec(
        feature_name="sector_heat_level_code",
        supply_mode="shared_scan",
        owner_layer="range-level",
        source_provider="sector_summary_frame",
        readiness_status="partial",
        status="deprecated",
        enabled_by_default=False,
        coverage_gate_required=False,
        refresh_requirement="sector_raw_history_backfill_required",
        consumers=("history_compat", "sector_env"),
        local_source_hint="trad_data/unified/raw/sector/ths_daily/daily",
        replacement_feature="sector_heat_strength",
        deprecation_note="低置信度人工分档状态码；新 LGBM 训练默认特征、RL observation、交易计划读板均不得消费，只保留旧模型/历史诊断兼容。",
        notes=("legacy_compat_only", "forbidden_in_new_training_and_trading_plan"),
    ),
    _spec(
        feature_name="sector_heat_strength",
        supply_mode="shared_scan",
        owner_layer="range-level",
        source_provider="sector_summary_frame",
        readiness_status="partial",
        status="candidate",
        enabled_by_default=False,
        coverage_gate_required=False,
        refresh_requirement="sector_raw_history_backfill_required",
        consumers=("lgbm", "sector_env"),
        local_source_hint="trad_data/unified/raw/sector/ths_daily/daily",
    ),
    _spec(
        feature_name="sector_heat_persistence",
        supply_mode="shared_scan",
        owner_layer="range-level",
        source_provider="sector_summary_frame",
        readiness_status="partial",
        status="candidate",
        enabled_by_default=False,
        coverage_gate_required=False,
        refresh_requirement="sector_raw_history_backfill_required",
        consumers=("lgbm", "sector_env"),
        local_source_hint="trad_data/unified/raw/sector/ths_daily/daily",
    ),
    _spec(
        feature_name="sector_breadth_ratio",
        supply_mode="shared_scan",
        owner_layer="range-level",
        source_provider="sector_summary_frame",
        readiness_status="partial",
        status="candidate",
        enabled_by_default=False,
        coverage_gate_required=False,
        refresh_requirement="sector_raw_history_backfill_required",
        consumers=("lgbm", "sector_env"),
        local_source_hint="trad_data/unified/raw/sector/ths_daily/daily",
    ),
    _spec(
        feature_name="sector_concentration_hhi",
        supply_mode="shared_scan",
        owner_layer="range-level",
        source_provider="sector_summary_frame",
        readiness_status="partial",
        status="candidate",
        enabled_by_default=False,
        coverage_gate_required=False,
        refresh_requirement="sector_raw_history_backfill_required",
        consumers=("lgbm", "sector_env"),
        local_source_hint="trad_data/unified/raw/sector/ths_daily/daily",
    ),
    _spec(
        feature_name="industry_moneyflow_strength",
        supply_mode="shared_scan",
        owner_layer="range-level",
        source_provider="sector_summary_frame",
        readiness_status="partial",
        status="deprecated",
        enabled_by_default=False,
        coverage_gate_required=False,
        refresh_requirement="sector_raw_history_backfill_required",
        consumers=("lgbm", "sector_env", "research"),
        local_source_hint="trad_data/unified/raw/sector/ths_daily/daily + moneyflow_ind_ths/daily",
        replacement_feature="industry_net_amount_per_company",
        deprecation_note="依赖旧 net_amount_rate 派生，当前已退化为常数 0；正式 RL 禁用，只保留历史兼容/研究对照语义。",
        notes=("forbidden_in_formal_rl", "do_not_reintroduce_without_contract_update"),
    ),
    _spec(
        feature_name="concept_moneyflow_strength",
        supply_mode="shared_scan",
        owner_layer="range-level",
        source_provider="sector_summary_frame",
        readiness_status="partial",
        status="deprecated",
        enabled_by_default=False,
        coverage_gate_required=False,
        refresh_requirement="sector_raw_history_backfill_required",
        consumers=("lgbm", "sector_env", "research"),
        local_source_hint="trad_data/unified/raw/sector/ths_daily/daily + moneyflow_cnt_ths/daily",
        replacement_feature="concept_net_amount_per_company",
        deprecation_note="依赖旧 net_amount_rate 派生，当前已退化为常数 0；正式 RL 禁用，只保留历史兼容/研究对照语义。",
        notes=("forbidden_in_formal_rl", "do_not_reintroduce_without_contract_update"),
    ),
)

_LGBM_V7_SECTOR_RESONANCE_CANDIDATE_FEATURE_SUPPLY_SPECS: tuple[StockSelectionFeatureSupplySpec, ...] = tuple(
    _spec(
        feature_name=str(feature_name),
        feature_set_version=_V7,
        supply_mode="shared_scan",
        owner_layer="range-level",
        source_provider="sector_resonance_candidate_frame",
        readiness_status="partial",
        status="candidate",
        enabled_by_default=False,
        coverage_gate_required=False,
        refresh_requirement="sector_resonance_shadow_summary_refresh_required",
        consumers=("lgbm", "research"),
        local_source_hint="zservices/sector/sector_feature_provider.py::build_global_sector_summary_feature_frame",
        business_purpose="候选 S2 板块共振特征，用于 paired-control 验证是否减少指数热但个股不参与的误选。",
        notes=("candidate_only", "no_formal_registry_adopt_without_paired_control"),
    )
    for feature_name in SECTOR_RESONANCE_CANDIDATE_FEATURE_NAMES
)

_LGBM_V8_LARGE_ORDER_FLOW_CANDIDATE_FEATURE_SUPPLY_SPECS: tuple[StockSelectionFeatureSupplySpec, ...] = tuple(
    _spec(
        feature_name=str(feature_name),
        feature_set_version=_V8,
        supply_mode="shared_scan",
        owner_layer="day-level",
        source_provider="fund_flow_snapshot",
        readiness_status="ready",
        status="candidate",
        enabled_by_default=False,
        coverage_gate_required=False,
        refresh_requirement="fund_flow_snapshot_ready",
        consumers=("lgbm", "research"),
        local_source_hint="trad_data/unified/raw/fund/flow/fund_flow_YYYYMMDD.csv",
        business_purpose="候选 S4 大单资金流特征，用于 paired-control 验证是否减少无大资金承接的虚涨误选。",
        notes=("candidate_only", "no_formal_registry_adopt_without_paired_control"),
    )
    for feature_name in LARGE_ORDER_FLOW_CANDIDATE_FEATURE_NAMES
)

_LGBM_V9_STRUCTURE_INTENT_CANDIDATE_FEATURE_SUPPLY_SPECS: tuple[StockSelectionFeatureSupplySpec, ...] = tuple(
    _spec(
        feature_name=str(feature_name),
        feature_set_version=_V9,
        supply_mode="shared_scan",
        owner_layer="day-level",
        source_provider="structure_intent_report",
        readiness_status="partial",
        status="candidate",
        enabled_by_default=False,
        coverage_gate_required=False,
        refresh_requirement="structure_intent_phase1c_report_refresh_required",
        consumers=("lgbm", "research"),
        local_source_hint=(
            "runtime_data/tmp/structure_intent_fullscope/structure_intent_report_last.json + "
            "runtime_data/tmp/structure_intent_fullscope/structure_intent_report_history/*.json"
        ),
        business_purpose="候选结构意图特征，用于 paired-control 验证高质量回踩和派发风险读数是否改善选股前排质量。",
        notes=("candidate_only", "research_only", "no_formal_registry_adopt_without_paired_control"),
    )
    for feature_name in STRUCTURE_INTENT_CANDIDATE_FEATURE_NAMES
)

_LGBM_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE_FEATURE_SUPPLY_SPECS: tuple[StockSelectionFeatureSupplySpec, ...] = tuple(
    _spec(
        feature_name=str(feature_name),
        feature_set_version=_V10_1,
        supply_mode="shared_scan",
        owner_layer="day-level",
        source_provider=(
            "stock_behavior_snapshot"
            if str(feature_name) in {"relative_strength_20d", "volume_ratio_10d"}
            else "structure_intent_report"
        ),
        readiness_status=(
            "ready"
            if str(feature_name) in {"relative_strength_20d", "volume_ratio_10d"}
            else "partial"
        ),
        status="candidate",
        enabled_by_default=False,
        coverage_gate_required=False,
        refresh_requirement=(
            "stock_behavior_daily_ready"
            if str(feature_name) in {"relative_strength_20d", "volume_ratio_10d"}
            else "structure_intent_phase1c_report_refresh_required"
        ),
        consumers=("lgbm", "research"),
        local_source_hint=(
            "trad_data/unified/derived/stock_behavior/daily"
            if str(feature_name) in {"relative_strength_20d", "volume_ratio_10d"}
            else (
                "runtime_data/tmp/structure_intent_fullscope/structure_intent_report_last.json + "
                "runtime_data/tmp/structure_intent_fullscope/structure_intent_report_history/*.json"
            )
        ),
        business_purpose=(
            "候选热门强度字段，用于 paired-control 验证是否更会识别强势主线票。"
            if str(feature_name) in {"relative_strength_20d", "volume_ratio_10d"}
            else "候选结构质量字段，用于 paired-control 验证是否更会识别高质量回踩。"
        ),
        notes=("candidate_only", "research_only", "no_formal_registry_adopt_without_paired_control"),
    )
    for feature_name in MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE_FEATURE_NAMES
)

_LGBM_V10_2A_MARKET_HEAT_CANDIDATE_FEATURE_SUPPLY_SPECS: tuple[StockSelectionFeatureSupplySpec, ...] = tuple(
    _spec(
        feature_name=str(feature_name),
        feature_set_version=_V10_2A,
        supply_mode="shared_scan",
        owner_layer="day-level",
        source_provider="stock_behavior_snapshot",
        readiness_status="ready",
        status="candidate",
        enabled_by_default=False,
        coverage_gate_required=False,
        refresh_requirement="stock_behavior_daily_ready",
        consumers=("lgbm", "research"),
        local_source_hint="trad_data/unified/derived/stock_behavior/daily",
        business_purpose="候选热门强度字段，用于 paired-control 单独验证热门强度是否改善选股前排质量。",
        notes=("candidate_only", "research_only", "no_formal_registry_adopt_without_paired_control"),
    )
    for feature_name in MARKET_HEAT_CANDIDATE_FEATURE_NAMES
)

_LGBM_V10_2B_STRUCTURE_CANDIDATE_FEATURE_SUPPLY_SPECS: tuple[StockSelectionFeatureSupplySpec, ...] = tuple(
    _spec(
        feature_name=str(feature_name),
        feature_set_version=_V10_2B,
        supply_mode="shared_scan",
        owner_layer="day-level",
        source_provider="structure_intent_report",
        readiness_status="ready",
        status="candidate",
        enabled_by_default=False,
        coverage_gate_required=False,
        refresh_requirement="structure_intent_fullscope_daily_ready",
        consumers=("lgbm", "research"),
        local_source_hint=(
            "runtime_data/tmp/structure_intent_fullscope/structure_intent_report_last.json + "
            "runtime_data/tmp/structure_intent_fullscope/structure_intent_report_history/*.json"
        ),
        business_purpose="候选结构质量字段，用于 paired-control 单独验证回踩质量和派发风险读数是否改善选股前排质量。",
        notes=("candidate_only", "research_only", "no_formal_registry_adopt_without_paired_control"),
    )
    for feature_name in STRUCTURE_INTENT_CANDIDATE_FEATURE_NAMES
)

_LGBM_V11_STRUCTURE_STABLE_HEAT_FEATURE_SUPPLY_SPECS: tuple[StockSelectionFeatureSupplySpec, ...] = tuple(
    _spec(
        feature_name=str(feature_name),
        feature_set_version=_V11,
        supply_mode="shared_scan",
        owner_layer="day-level",
        source_provider=(
            "stock_behavior_snapshot"
            if str(feature_name) in {"relative_strength_20d", "volume_ratio_10d"}
            else "structure_intent_fullscope_report"
        ),
        readiness_status="ready",
        status="active",
        enabled_by_default=(str(feature_name) not in {"relative_strength_20d", "volume_ratio_10d"}),
        coverage_gate_required=False,
        refresh_requirement=(
            "stock_behavior_daily_ready"
            if str(feature_name) in {"relative_strength_20d", "volume_ratio_10d"}
            else "structure_intent_fullscope_daily_ready"
        ),
        consumers=("lgbm", "research"),
        local_source_hint=(
            "trad_data/unified/derived/stock_behavior/daily"
            if str(feature_name) in {"relative_strength_20d", "volume_ratio_10d"}
            else (
                "runtime_data/tmp/structure_intent_fullscope/structure_intent_report_last.json + "
                "runtime_data/tmp/structure_intent_fullscope/structure_intent_report_history/*.json"
            )
        ),
        business_purpose=(
            "stable 专用正式热度/量能增强字段，用于降低弱势票暴露并改善 stable 前排真钱质量。"
            if str(feature_name) in {"relative_strength_20d", "volume_ratio_10d"}
            else "正式共享结构质量字段，用于识别高质量回踩并规避派发风险，改善 LGBM 前排真钱质量。"
        ),
        notes=(
            ("formal_stable_only", "excluded_by_default_for_non_stable", "paired_control_promoted_20260516")
            if str(feature_name) in {"relative_strength_20d", "volume_ratio_10d"}
            else ("formal_shared", "paired_control_promoted_20260516")
        ),
    )
    for feature_name in MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE_FEATURE_NAMES
)

_LGBM_V11_1_ENERGY_PROFILE_CANDIDATE_FEATURE_SUPPLY_SPECS: tuple[StockSelectionFeatureSupplySpec, ...] = tuple(
    _spec(
        feature_name=str(feature_name),
        feature_set_version=_V11_1,
        supply_mode="shared_scan",
        owner_layer="day-level",
        source_provider=(
            "structure_intent_fullscope_report"
            if str(feature_name) in STRUCTURE_INTENT_CANDIDATE_FEATURE_NAMES
            else "stock_behavior_snapshot"
        ),
        readiness_status="ready",
        status="candidate" if str(feature_name) in ENERGY_PROFILE_CANDIDATE_FEATURE_NAMES else "active",
        enabled_by_default=(str(feature_name) not in {"relative_strength_20d", "volume_ratio_10d"}),
        coverage_gate_required=False,
        refresh_requirement=(
            "structure_intent_fullscope_daily_ready"
            if str(feature_name) in STRUCTURE_INTENT_CANDIDATE_FEATURE_NAMES
            else "stock_behavior_daily_ready"
        ),
        consumers=("lgbm", "research"),
        local_source_hint=(
            "runtime_data/tmp/structure_intent_fullscope/structure_intent_report_last.json + "
            "runtime_data/tmp/structure_intent_fullscope/structure_intent_report_history/*.json"
            if str(feature_name) in STRUCTURE_INTENT_CANDIDATE_FEATURE_NAMES
            else "trad_data/unified/derived/stock_behavior/daily"
        ),
        business_purpose=(
            "候选量能画像字段，用于 paired-control 验证放量确认、放量滞涨和缩量回调质量是否改善 LGBM 前排真钱质量。"
            if str(feature_name) in ENERGY_PROFILE_CANDIDATE_FEATURE_NAMES
            else (
                "stable 专用正式热度/量能增强字段，v11.1 中沿用 v11 个性因子边界。"
                if str(feature_name) in {"relative_strength_20d", "volume_ratio_10d"}
                else "正式共享结构质量字段，v11.1 中沿用 v11 共享底座。"
            )
        ),
        notes=(
            ("candidate_energy_profile_v1", "paired_control_only", "no_formal_registry_adopt_without_review")
            if str(feature_name) in ENERGY_PROFILE_CANDIDATE_FEATURE_NAMES
            else (
                ("formal_stable_only", "excluded_by_default_for_non_stable", "inherited_from_v11")
                if str(feature_name) in {"relative_strength_20d", "volume_ratio_10d"}
                else ("formal_shared", "inherited_from_v11")
            )
        ),
    )
    for feature_name in MARKET_HEAT_STRUCTURE_ENERGY_CANDIDATE_FEATURE_NAMES
)

_LGBM_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC_FEATURE_SUPPLY_SPECS: tuple[StockSelectionFeatureSupplySpec, ...] = tuple(
    _spec(
        feature_name=str(feature_name),
        feature_set_version=_V11_1_FORMAL,
        supply_mode="shared_scan",
        owner_layer="day-level",
        source_provider=(
            "structure_intent_fullscope_report"
            if str(feature_name) in STRUCTURE_INTENT_CANDIDATE_FEATURE_NAMES
            else "stock_behavior_snapshot"
        ),
        readiness_status="ready",
        status="active",
        enabled_by_default=True,
        coverage_gate_required=False,
        refresh_requirement=(
            "structure_intent_fullscope_daily_ready"
            if str(feature_name) in STRUCTURE_INTENT_CANDIDATE_FEATURE_NAMES
            else "stock_behavior_daily_ready"
        ),
        consumers=("lgbm", "research"),
        local_source_hint=(
            "runtime_data/tmp/structure_intent_fullscope/structure_intent_report_last.json + "
            "runtime_data/tmp/structure_intent_fullscope/structure_intent_report_history/*.json"
            if str(feature_name) in STRUCTURE_INTENT_CANDIDATE_FEATURE_NAMES
            else "trad_data/unified/derived/stock_behavior/daily"
        ),
        business_purpose=(
            "trend/opportunistic/explorer 正式个性量能画像字段，用于放量确认、放量滞涨风险与缩量回调质量识别。"
            if str(feature_name) in ENERGY_PROFILE_CANDIDATE_FEATURE_NAMES
            else (
                "stable 专用正式热度/量能增强字段，v11.1 formal 中由 per-trader scope 排除给非 stable。"
                if str(feature_name) in {"relative_strength_20d", "volume_ratio_10d"}
                else "正式共享结构质量字段，v11.1 formal 中沿用 v11 共享底座。"
            )
        ),
        notes=(
            ("formal_trader_specific", "enabled_for_trend_opportunistic_explorer", "excluded_for_stable_by_scope")
            if str(feature_name) in ENERGY_PROFILE_CANDIDATE_FEATURE_NAMES
            else (
                ("formal_stable_only", "excluded_for_non_stable_by_scope", "inherited_from_v11")
                if str(feature_name) in {"relative_strength_20d", "volume_ratio_10d"}
                else ("formal_shared", "inherited_from_v11")
            )
        ),
    )
    for feature_name in MARKET_HEAT_STRUCTURE_ENERGY_CANDIDATE_FEATURE_NAMES
)


def get_stock_selection_feature_supply_specs(
    *,
    feature_set_version: str = _V6,
) -> list[StockSelectionFeatureSupplySpec]:
    if str(feature_set_version) == _V7:
        return [
            replace(spec, feature_set_version=_V7)
            for spec in _LGBM_V6_FEATURE_SUPPLY_SPECS
        ] + list(_LGBM_V7_SECTOR_RESONANCE_CANDIDATE_FEATURE_SUPPLY_SPECS)
    if str(feature_set_version) == _V8:
        return [
            replace(spec, feature_set_version=_V8)
            for spec in _LGBM_V6_FEATURE_SUPPLY_SPECS
        ] + list(_LGBM_V8_LARGE_ORDER_FLOW_CANDIDATE_FEATURE_SUPPLY_SPECS)
    if str(feature_set_version) == _V9:
        return [
            replace(spec, feature_set_version=_V9)
            for spec in _LGBM_V6_FEATURE_SUPPLY_SPECS
        ] + list(_LGBM_V9_STRUCTURE_INTENT_CANDIDATE_FEATURE_SUPPLY_SPECS)
    if str(feature_set_version) == _V10_1:
        return [
            replace(spec, feature_set_version=_V10_1)
            for spec in _LGBM_V6_FEATURE_SUPPLY_SPECS
        ] + list(_LGBM_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE_FEATURE_SUPPLY_SPECS)
    if str(feature_set_version) == _V10_2A:
        return [
            replace(spec, feature_set_version=_V10_2A)
            for spec in _LGBM_V6_FEATURE_SUPPLY_SPECS
        ] + list(_LGBM_V10_2A_MARKET_HEAT_CANDIDATE_FEATURE_SUPPLY_SPECS)
    if str(feature_set_version) == _V10_2B:
        return [
            replace(spec, feature_set_version=_V10_2B)
            for spec in _LGBM_V6_FEATURE_SUPPLY_SPECS
        ] + list(_LGBM_V10_2B_STRUCTURE_CANDIDATE_FEATURE_SUPPLY_SPECS)
    if str(feature_set_version) == _V11:
        return [
            replace(spec, feature_set_version=_V11)
            for spec in _LGBM_V6_FEATURE_SUPPLY_SPECS
        ] + list(_LGBM_V11_STRUCTURE_STABLE_HEAT_FEATURE_SUPPLY_SPECS)
    if str(feature_set_version) == _V11_1:
        return [
            replace(spec, feature_set_version=_V11_1)
            for spec in _LGBM_V6_FEATURE_SUPPLY_SPECS
        ] + list(_LGBM_V11_1_ENERGY_PROFILE_CANDIDATE_FEATURE_SUPPLY_SPECS)
    if str(feature_set_version) == _V11_1_FORMAL:
        return [
            replace(spec, feature_set_version=_V11_1_FORMAL)
            for spec in _LGBM_V6_FEATURE_SUPPLY_SPECS
        ] + list(_LGBM_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC_FEATURE_SUPPLY_SPECS)
    if str(feature_set_version) == _V12_ADJUSTED_PRICE:
        return [
            replace(spec, feature_set_version=_V12_ADJUSTED_PRICE)
            for spec in [
                *_LGBM_V6_FEATURE_SUPPLY_SPECS,
                *_LGBM_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC_FEATURE_SUPPLY_SPECS,
            ]
        ]
    if str(feature_set_version) != _V6:
        return []
    return list(_LGBM_V6_FEATURE_SUPPLY_SPECS)


def get_stock_selection_feature_supply_registry(
    *,
    feature_set_version: str = _V6,
) -> dict[str, JsonDict]:
    out: dict[str, JsonDict] = {}
    for spec in get_stock_selection_feature_supply_specs(feature_set_version=feature_set_version):
        out[str(spec.feature_name)] = {str(key): value for key, value in asdict(spec).items()}
    return out


def get_stock_selection_formal_coverage_gate_feature_names(
    *,
    feature_set_version: str = _V6,
    consumer: str = "lgbm",
) -> list[str]:
    target_consumer = str(consumer or "").strip().lower()
    out: list[str] = []
    for spec in get_stock_selection_feature_supply_specs(feature_set_version=feature_set_version):
        consumers = tuple(str(x).strip().lower() for x in tuple(spec.consumers or ()))
        if target_consumer and target_consumer not in consumers:
            continue
        if not bool(spec.coverage_gate_required):
            continue
        if str(spec.status or "") != "active":
            continue
        out.append(str(spec.feature_name))
    return out


def get_stock_selection_feature_supply_summary(
    *,
    feature_set_version: str = _V6,
) -> JsonDict:
    specs = get_stock_selection_feature_supply_specs(feature_set_version=feature_set_version)
    by_supply_mode: dict[str, int] = {}
    by_status: dict[str, int] = {}
    by_readiness: dict[str, int] = {}
    for spec in specs:
        by_supply_mode[spec.supply_mode] = int(by_supply_mode.get(spec.supply_mode, 0)) + 1
        by_status[spec.status] = int(by_status.get(spec.status, 0)) + 1
        by_readiness[spec.readiness_status] = int(by_readiness.get(spec.readiness_status, 0)) + 1
    return {
        "feature_set_version": str(feature_set_version),
        "feature_count_total": int(len(specs)),
        "by_supply_mode": by_supply_mode,
        "by_status": by_status,
        "by_readiness_status": by_readiness,
        "notes": [
            "当前股性特征属于正式主链 active；近期训练窗口依赖每日刷新 + 周六补缺保障可用，全历史补齐可独立推进。",
            "当前 sector 热度与 Top3 资金流特征已进入正式主链，但仍不进入 formal coverage gate；旧 4 个弱字段只保留 deprecated 语义，禁止重新接回正式主链。",
            "MarketEnv 五轴候选字段只保留 diagnostic_only，用于 validation 只读报告；不得作为 LGBM/RL/交易/仓位/Team Gate 正式消费者。",
        ],
    }


__all__ = [
    "StockSelectionFeatureSupplySpec",
    "get_stock_selection_formal_coverage_gate_feature_names",
    "get_stock_selection_feature_supply_specs",
    "get_stock_selection_feature_supply_registry",
    "get_stock_selection_feature_supply_summary",
]
