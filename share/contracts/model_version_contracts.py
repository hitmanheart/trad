"""
文件路径：share/contracts/model_version_contracts.py
文件名：model_version_contracts.py
文件职责：
- 作为项目内“训练模型版本号”的共享 SSOT；
- 统一声明当前正式/候选版本锚点，避免 README、脚本、manifest、测试各写各的；
- 为新窗口/新 AI 提供一眼可读的版本总表入口与同步清单。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import SupportsIndex, SupportsInt

JsonDict = dict[str, object]

STOCK_SELECTION_LGBM_DESIGN_VERSION = "stock_selection_lgbm_fix_lgbm_2_v1"
STOCK_SELECTION_LGBM_FEATURE_SET_VERSION = "stock_selection_features_v11_1_energy_profile_trader_specific"
STOCK_SELECTION_LGBM_LABEL_FAMILY_VERSION = "label_v7"
STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION = (
    "stock_selection_features_v12_adjusted_price_dual_view_candidate"
)
STOCK_SELECTION_LGBM_ADJUSTED_PRICE_LABEL_FAMILY_VERSION = "label_v7_adjusted_price_dual_view_v1"
STOCK_SELECTION_PRICE_ADJUSTMENT_RAW = "raw_ohlcv_v1"
STOCK_SELECTION_PRICE_ADJUSTMENT_EXACT_ADJ_FACTOR = "raw_ohlc_times_same_day_adj_factor_v1"
STOCK_SELECTION_LGBM_TRAINING_PROFILE_ID = "stock_selection_lgbm_profile_6m_td42_msw_soft_v2"
STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES = ("stable", "trend", "opportunistic", "explorer")
STOCK_SELECTION_LGBM_DEFAULT_MARKET_ENV_INDEX_SYMBOL = "000001.SH"
STOCK_SELECTION_LGBM_FORMAL_TRAINING_HORIZON_DAYS_BY_TRADER = {
    "stable": 12,
    "trend": 10,
    "opportunistic": 5,
    "explorer": 5,
}
STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID = "shared_scope_all_traders"
STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS = 6
STOCK_SELECTION_LGBM_DEFAULT_VAL_WINDOW_MONTHS = 1
STOCK_SELECTION_LGBM_DEFAULT_TEST_WINDOW_MONTHS = 1
STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_ENABLED = True
STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_HALF_LIFE_DAYS = 42
STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MIN = 0.35
STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MAX = 2.00
STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_ENABLED = True
STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_PROFILE = "market_state_soft_v1"
STOCK_SELECTION_LGBM_EVALUATION_WEIGHT_ANCHOR_POLICY = "train_split_latest_group_v1"
STOCK_SELECTION_LGBM_DEPLOYMENT_REFIT_WEIGHT_ANCHOR_POLICY = (
    "all_mature_splits_latest_group_v1"
)
STOCK_SELECTION_LGBM_PREQUENTIAL_OOS_SCHEMA_VERSION = (
    "stock_selector_prequential_oos_v7_pit_market_env_source_scope"
)
STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK = 20
STOCK_SELECTION_LGBM_PREQUENTIAL_PROMOTION_TOPK = STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK
STOCK_SELECTION_LGBM_PREQUENTIAL_PROMOTION_HORIZON_DAYS_BY_TRADER = {
    "stable": 12,
    "trend": 10,
    "opportunistic": 5,
    "explorer": 20,
}
POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION = "policy_raw_equal_seat_200k_four_50k_nav_v3"
POLICY_RAW_EQUAL_SEAT_TOTAL_CAPITAL = 200_000.0
POLICY_RAW_EQUAL_SEAT_PER_SEAT_CAPITAL = (
    POLICY_RAW_EQUAL_SEAT_TOTAL_CAPITAL
    / float(len(STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES))
)


def get_stock_selection_lgbm_formal_recipe() -> JsonDict:
    """Return the only recipe allowed to create formal LGBM selector artifacts."""

    return {
        "train_window_months": int(STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS),
        "val_window_months": int(STOCK_SELECTION_LGBM_DEFAULT_VAL_WINDOW_MONTHS),
        "test_window_months": int(STOCK_SELECTION_LGBM_DEFAULT_TEST_WINDOW_MONTHS),
        "feature_warmup_trading_days": 80,
        "sample_time_decay_half_life_days": int(STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_HALF_LIFE_DAYS),
        "training_profile_id": STOCK_SELECTION_LGBM_TRAINING_PROFILE_ID,
    }


def validate_stock_selection_lgbm_formal_recipe(recipe: Mapping[str, object]) -> str:
    """Reject metadata that attempts to reopen retired LGBM training windows."""

    for key, expected in get_stock_selection_lgbm_formal_recipe().items():
        actual = recipe.get(key)
        if key == "training_profile_id" and actual is None:
            continue
        if isinstance(expected, int):
            try:
                if actual is None:
                    normalized_actual = int(expected)
                elif isinstance(actual, (str, bytes, bytearray, SupportsInt, SupportsIndex)):
                    normalized_actual = int(actual)
                else:
                    normalized_actual = None
            except (TypeError, ValueError):
                normalized_actual = None
            if normalized_actual != int(expected):
                return f"formal_lgbm_recipe_locked:{key}={actual}:expected={expected}"
        elif str(actual or "").strip() != str(expected):
            return f"formal_lgbm_recipe_locked:{key}={actual}:expected={expected}"
    return ""

STOCK_SELECTION_SUPERVISED_DESIGN_VERSION = "stock_selection_supervised_baseline_v1"
STOCK_SELECTION_SUPERVISED_FEATURE_SET_VERSION = "stock_selection_supervised_features_v1"
STOCK_SELECTION_SUPERVISED_LABEL_VERSION = "label_v2_open_open_h5"
STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION = "style_fit_shadow_supervised_v3"
STYLE_FIT_SHADOW_SUPERVISED_FEATURE_SET_VERSION = "stock_selection_supervised_features_v1"
STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION = "style_fit_shadow_label_trader_aligned_v1"
HELD_ACTION_SHADOW_SUPERVISED_DESIGN_VERSION = "held_action_shadow_supervised_v1"
HELD_ACTION_SHADOW_SUPERVISED_FEATURE_SET_VERSION = "held_action_shadow_features_v2"
HELD_ACTION_SHADOW_SUPERVISED_LABEL_VERSION = "held_action_shadow_label_hold_quality_v3"
HELD_ACTION_RL_FEEDBACK_POLICY_ID = "forbid_direct_feedback_except_auxiliary_context_experiment"
HELD_ACTION_RL_ALLOWED_RESEARCH_MODE = "auxiliary_context_experiment"
HELD_ACTION_RL_FORBIDDEN_SURFACES = ("reward", "observation", "training_label", "serving")
HELD_ACTION_RL_DIRECT_SOURCE_KEYS = (
    "held_action_score",
    "held_action_score_report",
    "held_action_formal_candidate_evidence",
    "held_quality_for_team_gate_shadow",
    "final_held_decision",
    "team_gate_formal_weight_from_held",
)
STOCK_SELECTION_QUALITY_SCHEMA_VERSION = "stock_selection_quality_v1"
DISTRIBUTION_RISK_FACT_SCHEMA_VERSION = "distribution_risk_fact_v1"
DISTRIBUTION_PLAN_ADJUSTMENT_SCHEMA_VERSION = "distribution_plan_adjustment_v1"

RL_OBSERVATION_SCHEMA_VERSION_LEGACY = "d1_observation_v3"
RL_OBSERVATION_SCHEMA_VERSION_BASE = "d1_observation_v4"
RL_OBSERVATION_SCHEMA_VERSION_STOCK_BEHAVIOR = "d1_observation_v5"
RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE = "d1_observation_v6_market4_probe"
RL_OBSERVATION_SCHEMA_VERSION_BEHAVIOR_MARKET4 = "d1_observation_v7_behavior5_market4"
RL_OBSERVATION_SCHEMA_VERSION_FORMAL = "d1_observation_v10_3_raw_env_sector_facts"
RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE = "d1_observation_v11_global_market_env_candidate"
RL_OBSERVATION_SCHEMA_VERSION_HOLDING_AGE_CANDIDATE = "d1_observation_v12_holding_age_candidate"
RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE = "d1_observation_v13_execution_lot_candidate"
RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE = "d1_observation_v14_execution_quantity_candidate"
RL_OBSERVATION_SCHEMA_VERSION_FORMAL_BY_TRADER: dict[str, str] = {
    "stable": RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE,
    "trend": RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE,
    "opportunistic": RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE,
    "explorer": RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE,
}
RL_OBSERVATION_SCHEMA_VERSION_FORMAL_ROLLBACK_BY_TRADER: dict[str, tuple[str, ...]] = {
    "stable": (),
    "trend": (RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE,),
    "opportunistic": (),
    "explorer": (),
}
RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS = "d1_observation_v10_raw_env_facts"
RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH = "d1_observation_v10_1_raw_env_facts"
RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH_SECTOR_RAW = "d1_observation_v10_2_raw_env_sector_raw"
RL_REWARD_MODE_LOG_RETURN = "log_return"
RL_REWARD_MODE_FORMAL = "log_return_net_fee"
RL_REWARD_MODE_NET_FEE = RL_REWARD_MODE_FORMAL
RL_REWARD_MODE_LEGACY = "legacy_sharpe_like"
RL_TRAINING_STEP_TIMING_SEMANTICS = "observation_t_close_trade_t_plus_1_open_mtm_t_plus_1_close_v3"
RL_TRAINING_CALENDAR_VERSION = "market_calendar_active_basket_warmup_v2"
RL_SERVING_DATE_SEMANTICS = "as_of_aligned_latest_window_v3_stock_behavior"
RL_SECTOR_CALIBRATION_BINDING_VERSION = "frozen_heat_thresholds_v1"
RL_REWARD_CONTRACT_VERSION = "causal_daily_mtm_net_fee_cash_accounted_v4"
RL_RETIRED_NONCAUSAL_REWARD_PACK_IDS = frozenset(
    {
        "explorer_portfolio_exposure_reward_candidate_v1",
        "explorer_reward_regression_v1",
        "explorer_reward_regression_v1_1",
        "explorer_reward_regression_v1_2",
        "explorer_short_horizon_capture_candidate_v1",
        "opportunistic_future_peak_guard_off_candidate_v1",
        "opportunistic_future_peak_retrace_maturity_candidate_v1",
        "opportunistic_no_multihorizon_shaping_candidate_v1",
        "opportunistic_portfolio_exposure_return_candidate_v1",
        "opportunistic_position_weighted_guard_scale_candidate_v1",
        "opportunistic_position_weighted_return_candidate_v1",
        "opportunistic_reward_regression_v1",
        "opportunistic_reward_regression_v2a",
        "opportunistic_reward_regression_v2a1",
        "opportunistic_shaping_scale_010_candidate_v1",
        "opportunistic_short_horizon_capture_candidate_v1",
        "stable_future_peak_guard_off_candidate_v1",
        "stable_nonrisk_reduce_continuity_candidate_v1",
        "stable_reward_regression_v1",
        "stable_reward_regression_v2",
        "stable_short_horizon_capture_candidate_v1",
        "trend_cross_sectional_excess_reward_candidate_v1",
        "trend_entry_horizon_split_candidate_v1",
        "trend_portfolio_exposure_reward_candidate_v1",
        "trend_reward_continuity_candidate_v1",
        "trend_reward_horizon_maturity_candidate_v1",
        "trend_reward_regression_v1",
        "trend_shaping_scale_010_candidate_v1",
        "trend_strict_horizon_maturity_candidate_v1",
        "trend_strict_horizon_maturity_clean_seed1_20260802",
        "trend_strict_horizon_maturity_clean_smoke_20260802",
        "trend_strict_horizon_preserve_mass_candidate_v1",
        "trend_strict_horizon_scale010_candidate_v1",
    }
)

MARKET_ENV_MODEL_FAMILY_VERSION = "market_env_kmeans_transformer_v1"
MARKET_ENV_FEATURE_PROFILE_VERSION = "market_env_feature_profile_v4"
MARKET_ENV_MANIFEST_SCHEMA_VERSION = "market_env_training_manifest_v1"

SECTOR_ENV_CALIBRATION_VERSION = "sector_env_calibration_v1"
SECTOR_ENV_SUMMARY_FEATURE_SET_VERSION = "sector_summary_features_v1"
SECTOR_ENV_MANIFEST_SCHEMA_VERSION = "sector_env_training_manifest_v1"

_STOCK_SELECTION_FEATURE_SET_LIFECYCLE: dict[str, str] = {
    "stock_selection_features_v2": "history_only",
    "stock_selection_features_v3": "history_only",
    "stock_selection_features_v4": "history_only",
    "stock_selection_features_v5": "history_only",
    "stock_selection_features_v6_sector_top3": "history_only",
    "stock_selection_features_v7_sector_resonance_candidate": "candidate",
    "stock_selection_features_v8_large_order_flow_candidate": "candidate",
    "stock_selection_features_v9_structure_intent_candidate": "candidate",
    "stock_selection_features_v10_1_market_heat_plus_structure_candidate": "candidate",
    "stock_selection_features_v10_2a_market_heat_candidate": "candidate",
    "stock_selection_features_v10_2b_structure_candidate": "candidate",
    "stock_selection_features_v11_structure_stable_heat": "history_only",
    "stock_selection_features_v11_1_energy_profile_candidate": "candidate",
    STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION: "candidate",
    STOCK_SELECTION_LGBM_FEATURE_SET_VERSION: "formal",
}

_RL_OBSERVATION_SCHEMA_LIFECYCLE: dict[str, str] = {
    RL_OBSERVATION_SCHEMA_VERSION_LEGACY: "history_only",
    RL_OBSERVATION_SCHEMA_VERSION_BASE: "history_only",
    RL_OBSERVATION_SCHEMA_VERSION_STOCK_BEHAVIOR: "history_only",
    RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE: "history_only",
    RL_OBSERVATION_SCHEMA_VERSION_BEHAVIOR_MARKET4: "history_only",
    "d1_observation_v8_sector10": "history_only",
    "d1_observation_v9_sector13": "history_only",
    RL_OBSERVATION_SCHEMA_VERSION_FORMAL: "formal",
    RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE: "candidate",
    RL_OBSERVATION_SCHEMA_VERSION_HOLDING_AGE_CANDIDATE: "candidate",
    RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE: "candidate",
    RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE: "candidate",
    RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS: "candidate",
    RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH: "candidate",
    RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH_SECTOR_RAW: "candidate",
}


def get_stock_selection_feature_set_lifecycle(feature_set_version: str | None) -> JsonDict:
    version = str(feature_set_version or "").strip()
    lifecycle = str(_STOCK_SELECTION_FEATURE_SET_LIFECYCLE.get(version) or "unknown")
    return {
        "feature_set_version": version,
        "lifecycle": lifecycle,
        "history_only": bool(lifecycle == "history_only"),
        "is_candidate": bool(lifecycle == "candidate"),
        "is_formal": bool(lifecycle == "formal"),
    }


def get_rl_observation_schema_lifecycle(schema_version: str | None) -> JsonDict:
    version = str(schema_version or "").strip()
    lifecycle = str(_RL_OBSERVATION_SCHEMA_LIFECYCLE.get(version) or "unknown")
    return {
        "observation_schema_version": version,
        "lifecycle": lifecycle,
        "history_only": bool(lifecycle == "history_only"),
        "is_formal": bool(lifecycle == "formal"),
    }


def get_stock_selection_price_contract(feature_set_version: str | None) -> JsonDict:
    version = str(feature_set_version or "").strip()
    adjusted = version == STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION
    return {
        "price_adjustment_semantics": (
            STOCK_SELECTION_PRICE_ADJUSTMENT_EXACT_ADJ_FACTOR
            if adjusted
            else STOCK_SELECTION_PRICE_ADJUSTMENT_RAW
        ),
        "label_family_version": (
            STOCK_SELECTION_LGBM_ADJUSTED_PRICE_LABEL_FAMILY_VERSION
            if adjusted
            else STOCK_SELECTION_LGBM_LABEL_FAMILY_VERSION
        ),
        "requires_exact_adj_factor": bool(adjusted),
    }


def get_formal_rl_observation_schema_version(trader_type: str | None) -> str:
    trader = str(trader_type or "").strip().lower()
    return str(RL_OBSERVATION_SCHEMA_VERSION_FORMAL_BY_TRADER.get(trader) or RL_OBSERVATION_SCHEMA_VERSION_FORMAL)


def get_rl_observation_schema_lifecycle_for_trader(
    schema_version: str | None,
    *,
    trader_type: str | None,
    allow_formal_rollback: bool = False,
) -> JsonDict:
    version = str(schema_version or "").strip()
    trader = str(trader_type or "").strip().lower()
    base = get_rl_observation_schema_lifecycle(version)
    if trader not in RL_OBSERVATION_SCHEMA_VERSION_FORMAL_BY_TRADER:
        return {
            **base,
            "trader_type": trader,
            "formal_scope": "generic",
            "formal_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        }

    formal_version = get_formal_rl_observation_schema_version(trader)
    rollback_versions = tuple(RL_OBSERVATION_SCHEMA_VERSION_FORMAL_ROLLBACK_BY_TRADER.get(trader) or ())
    if version == formal_version:
        lifecycle = "formal"
        is_formal = True
        formal_scope = "current"
    elif bool(allow_formal_rollback) and version in rollback_versions:
        lifecycle = "formal_rollback"
        is_formal = True
        formal_scope = "rollback"
    else:
        lifecycle = str(base.get("lifecycle") or "unknown")
        if bool(base.get("is_formal")):
            lifecycle = "formal_for_other_trader"
        is_formal = False
        formal_scope = "not_formal_for_trader"
    return {
        "observation_schema_version": version,
        "lifecycle": lifecycle,
        "history_only": bool(base.get("history_only")),
        "is_formal": bool(is_formal),
        "trader_type": trader,
        "formal_scope": formal_scope,
        "formal_schema_version": formal_version,
        "formal_rollback_schema_versions": list(rollback_versions),
    }


def get_stock_selection_lgbm_version_contract() -> JsonDict:
    return {
        "status": "formal",
        "design_version": STOCK_SELECTION_LGBM_DESIGN_VERSION,
        "feature_set_version": STOCK_SELECTION_LGBM_FEATURE_SET_VERSION,
        "label_family_version": STOCK_SELECTION_LGBM_LABEL_FAMILY_VERSION,
        "price_adjustment_semantics": STOCK_SELECTION_PRICE_ADJUSTMENT_RAW,
        "adjusted_price_candidate": {
            "feature_set_version": STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION,
            "label_family_version": STOCK_SELECTION_LGBM_ADJUSTED_PRICE_LABEL_FAMILY_VERSION,
            "price_adjustment_semantics": STOCK_SELECTION_PRICE_ADJUSTMENT_EXACT_ADJ_FACTOR,
        },
        "training_profile_id": STOCK_SELECTION_LGBM_TRAINING_PROFILE_ID,
        "train_window_months": int(STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS),
        "val_window_months": int(STOCK_SELECTION_LGBM_DEFAULT_VAL_WINDOW_MONTHS),
        "test_window_months": int(STOCK_SELECTION_LGBM_DEFAULT_TEST_WINDOW_MONTHS),
        "sample_time_decay": {
            "enabled": bool(STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_ENABLED),
            "half_life_days": int(STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_HALF_LIFE_DAYS),
            "weight_min": float(STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MIN),
            "weight_max": float(STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MAX),
        },
        "market_state_weight": {
            "enabled": bool(STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_ENABLED),
            "profile": STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_PROFILE,
        },
        "notes": [
            "正式 LGBM 训练固定使用 6m 学习窗、1m 验证窗、1m 检验窗和 42 个交易日时间衰减。",
            "训练模型必须同时留痕 design_version + training_profile_id + 参数快照。",
            "若 manifest / adopt 未显式写出该 design_version 与 training_profile_id，则不能当作 fix-lgbm-2 正式证据。",
            "label_v7 起，explorer 默认标签族从 discovery_balance_v2 升级为 structural_repair_v1；当前默认进一步收窄为 explorer_repair_horizon_confirmation_v1。",
            "旧 18m/84d manifest 只允许作为历史版本读取或既有同窗证据的对照来源；正式训练、重建和自动周训不得再使用该配方。",
            (
                "自 2026-04-06 起，LGBM 正式特征主线升级为 v6_sector_top3："
                "保留 v5 的市场环境/股性/板块热度主干，但正式撤出 4 个弱板块资金流字段，"
                "改为接入 industry_flow_balance_ratio / concept_flow_balance_ratio / "
                "industry_net_amount_per_company 三个经 research-only 验证后的 Top3 板块资金流字段。"
            ),
            (
                "自 2026-05-16 起，LGBM 正式特征主线升级为 v11_structure_stable_heat："
                "四个 trader 共享接入 structure_pullback_quality / structure_distribution_risk_score；"
                "stable 额外启用 relative_strength_20d / volume_ratio_10d，其他 trader 默认排除这两个热度字段。"
            ),
            (
                "自 2026-05-17 起，LGBM 正式特征主线升级为 v11_1_energy_profile_trader_specific："
                "stable 继续沿用 v11 的结构 + 热度个性边界并默认排除 5 个 energy profile 字段；"
                "trend/opportunistic/explorer 在结构底座上启用 amount_ratio_10v10 / volume_ratio_10v10 / "
                "energy_confirm_uptrend / energy_stall_risk / quiet_pullback_quality，"
                "同时继续排除 stable 专用 relative_strength_20d / volume_ratio_10d。"
            ),
            "运行时已 adopted 的 selector_version_id 仍可能指向旧 label_v6 产物；必须重训并 adopt 新 manifest 后，生产才会吃到 label_v7。",
            "自 2026-03-31 起，正式训练实现入口固定为 zservices/training/lgbm_training_runtime.py；旧 MOE 命名训练入口已删除，不得再作为正式实现说明。",
        ],
    }


def get_stock_selection_supervised_version_contract() -> JsonDict:
    return {
        "status": "retired_history_only",
        "design_version": STOCK_SELECTION_SUPERVISED_DESIGN_VERSION,
        "feature_set_version": STOCK_SELECTION_SUPERVISED_FEATURE_SET_VERSION,
        "label_version": STOCK_SELECTION_SUPERVISED_LABEL_VERSION,
        "notes": [
            "旧 SL baseline 已退出正式选股主链，不再参与自动训练、自动 compare、正式部署。",
            "仅保留历史产物与历史文档语义，避免旧结果无法解释。",
            "相关历史训练 helper 已并入 zservices/training/lgbm_training_runtime.py；旧 MOE 命名训练入口已删除。",
        ],
    }


def get_style_fit_shadow_supervised_version_contract() -> JsonDict:
    return {
        "status": "formal_blend_enabled",
        "design_version": STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION,
        "feature_set_version": STYLE_FIT_SHADOW_SUPERVISED_FEATURE_SET_VERSION,
        "label_version": STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION,
        "notes": [
            "正式排序允许在监督式来源门禁下按小权重混入 LGBM 主分，并继续保留 diagnostics 留痕。",
            "缺监督式模型、缺单票特征、缺标定或来源不是 supervised_shadow_model 时必须 fail-fast，禁止回退纯 LGBM 分位排序冒充混分结果。",
            "v2 起训练排序必须保持特征、标签和样本权重的同一行身份；v1 产物受历史行错位影响，不得作为可信回滚模型或新晋级证据。",
            "v3 按完整 as_of_date 划分内部时间验证集，并清除 label_exit_date 进入验证期的训练行；v2 的行级 80/20 validation_corr 不得作为独立时间 OOS 或新晋级证据。",
            "v3 当前只允许作为研究挑战者写入 runtime_data/research；未取得独立同窗证据并显式采用前，LGBM 自动晋级必须继承现任 style-fit 元数据。",
            "监督式训练允许按 trader 留痕 sample_weight_policy_by_trader；当前 explorer 可使用 explorer_repair_focus_v1 强化修复型样本。",
            "当前仍不得直接进入真钱裁决或 RL 真值标签。",
        ],
    }


def get_held_action_shadow_supervised_version_contract() -> JsonDict:
    return {
        "status": "shadow_candidate",
        "design_version": HELD_ACTION_SHADOW_SUPERVISED_DESIGN_VERSION,
        "feature_set_version": HELD_ACTION_SHADOW_SUPERVISED_FEATURE_SET_VERSION,
        "label_version": HELD_ACTION_SHADOW_SUPERVISED_LABEL_VERSION,
        "notes": [
            "当前 held_action_score 监督学习只允许作为 shadow 解释能力，禁止直接进入正式持仓裁决。",
            "第一批最小实现优先覆盖 trend/explorer；stable/opportunistic 样本不足时允许继续停留在 rule_shadow_baseline。",
            "训练失败时必须保留上一版成功 artifact，并显式写 stale_previous_version_kept。",
            "监督式 held 允许进入读板、review case pack、AI 归因，但不得进入 RL 训练 label、Team Gate 正式权重或最终下单。",
            "H3 Step 4 起，held 到 RL 的反馈边界固定由 get_held_action_rl_feedback_policy_contract() 管理。",
        ],
    }


def get_held_action_rl_feedback_policy_contract() -> JsonDict:
    return {
        "policy_id": HELD_ACTION_RL_FEEDBACK_POLICY_ID,
        "status": "formal_guardrail",
        "default_rl_feedback_allowed": False,
        "formal_rl_feedback_allowed": False,
        "allowed_research_mode": HELD_ACTION_RL_ALLOWED_RESEARCH_MODE,
        "forbidden_surfaces": list(HELD_ACTION_RL_FORBIDDEN_SURFACES),
        "direct_source_keys": list(HELD_ACTION_RL_DIRECT_SOURCE_KEYS),
        "metric_semantics": {
            "same_direction_rate": (
                "compatibility_with_current_formal_plan_direction_only_not_correctness_or_profitability"
            ),
            "conflict_rate": "conflict_with_current_formal_plan_direction_only_not_correctness_or_profitability",
            "baseline_warning": (
                "if_current_formal_plan_direction_is_wrong_same_direction_only_means_consistent_with_wrong_baseline"
            ),
        },
        "notes": [
            "held_action_score / H3 readiness / Team Gate held shadow 默认不得进入 RL reward、observation、训练 label 或 serving。",
            "仅允许显式 auxiliary_context_experiment 做只读研究上下文，不得改变默认训练、默认推理或正式交易行为。",
            "same_direction_rate / conflict_rate 只表示与当前正式计划原始方向的相容性或冲突度，不代表正确性、收益能力或原始方向合理。",
        ],
    }


def validate_held_action_rl_feedback_request(
    *,
    source_key: str | None,
    target_surface: str | None,
    research_mode: str | None = None,
) -> JsonDict:
    source = str(source_key or "").strip()
    surface = str(target_surface or "").strip()
    mode = str(research_mode or "").strip()
    source_lower = source.lower()
    surface_lower = surface.lower()
    source_is_held_feedback = any(marker in source_lower for marker in HELD_ACTION_RL_DIRECT_SOURCE_KEYS)
    surface_is_forbidden = surface_lower in HELD_ACTION_RL_FORBIDDEN_SURFACES
    auxiliary_allowed = bool(
        source_is_held_feedback
        and surface_is_forbidden
        and mode == HELD_ACTION_RL_ALLOWED_RESEARCH_MODE
    )
    blocked = bool(source_is_held_feedback and surface_is_forbidden and not auxiliary_allowed)
    if blocked:
        status = "blocked_direct_held_feedback_to_rl"
    elif auxiliary_allowed:
        status = "allowed_auxiliary_context_experiment_only"
    elif source_is_held_feedback:
        status = "allowed_non_rl_forbidden_surface"
    else:
        status = "allowed_not_held_action_feedback"
    hard_blockers: list[str] = []
    if blocked:
        hard_blockers.append("held_action_feedback_to_rl_mainline_forbidden")
    return {
        "allowed": not blocked,
        "status": status,
        "policy_id": HELD_ACTION_RL_FEEDBACK_POLICY_ID,
        "source_key": source,
        "target_surface": surface,
        "research_mode": mode,
        "default_rl_feedback_allowed": False,
        "formal_rl_feedback_allowed": False,
        "hard_blockers": hard_blockers,
        "allowed_research_mode": HELD_ACTION_RL_ALLOWED_RESEARCH_MODE,
        "forbidden_surfaces": list(HELD_ACTION_RL_FORBIDDEN_SURFACES),
    }


def get_rl_observation_version_contract() -> JsonDict:
    return {
        "status": "formal_per_trader_plus_candidate",
        "reward_contract_version": RL_REWARD_CONTRACT_VERSION,
        "legacy_schema_version": RL_OBSERVATION_SCHEMA_VERSION_LEGACY,
        "base_schema_version": RL_OBSERVATION_SCHEMA_VERSION_BASE,
        # Compatibility alias: older read-only consumers use this public key.
        # Keep it while the per-trader field remains the authoritative formal
        # serving contract and the historical global label is explicit.
        "formal_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        "historical_global_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        "formal_schema_version_by_trader": dict(RL_OBSERVATION_SCHEMA_VERSION_FORMAL_BY_TRADER),
        "formal_rollback_schema_versions_by_trader": {
            trader: list(versions)
            for trader, versions in RL_OBSERVATION_SCHEMA_VERSION_FORMAL_ROLLBACK_BY_TRADER.items()
        },
        "stock_behavior_intermediate_schema_version": RL_OBSERVATION_SCHEMA_VERSION_STOCK_BEHAVIOR,
        "raw_env_facts_schema_version": RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS,
        "raw_env_facts_breadth_schema_version": RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH,
        "raw_env_facts_breadth_sector_raw_schema_version": RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH_SECTOR_RAW,
        "holding_age_candidate_schema_version": RL_OBSERVATION_SCHEMA_VERSION_HOLDING_AGE_CANDIDATE,
        "execution_lot_candidate_schema_version": RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE,
        "execution_quantity_candidate_schema_version": RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE,
        "market12_probe_history_schema_version": RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE,
        "behavior_market4_superset_schema_version": RL_OBSERVATION_SCHEMA_VERSION_BEHAVIOR_MARKET4,
        "notes": [
            "从 2026-03-25 起，旧正式 v3 作为历史兼容保留；当前正式主线重命名为 v4。",
            "自 2026-04-01 起，RL 正式主线回切为 v5（v4 + stock_behavior 5 维）；marketprobe4 退出正式 observation 主链。",
            "v5 表示 v4 + stock_behavior 5 维，当前同时承担正式主线与历史 compare / 解释语义。",
            (
                "自 2026-05-10 起，RL 正式 observation 升级为 v10.3："
                "保留 stock_behavior 5 维和 sector13 主干，同时把 market_env 主线收束到 raw facts，"
                "并补入 market_index_volume_ratio_20d、volume_ratio_10d、relative_strength_20d 三个更直接的统计字段；"
                "v10.2 sector raw no-state 仅保留为 candidate / 历史对照。"
            ),
            (
                "自 2026-07-30 起，四席正式 registry 与 serving 已统一使用 v11 输入结构；"
                "v10.3 只保留为历史 artifact 解释来源，不属于正式回退或 serving 白名单。"
            ),
            (
                "2026-11-18 工作区仅将 trend 的 formal observation 目标切到 v14 execution quantity，"
                "并将 trend v11 保留为 serving rollback；其余三席仍以 v11 为 current。"
                "正式 runner 发布及 v14 冠军替换均未由该契约声明自动完成。"
            ),
            (
                "v6_market4_probe 只包含 v4 + market4 probe 4 维，明确缺少 v5 的股性 5 维；"
                "它是已知存在输入缺陷的隔离实验版本，只允许用于历史回顾 / probe / regression / isolated formal，"
                "不得再冒充正式赚钱主链。"
            ),
            "v7_behavior5_market4 保留为历史实验版本：它表示 v5 + market4 probe 4 维，便于继续解释已存在 run 与回归对照。",
            "从 2026-03-30 起，RL reward_mode 不再允许未知值静默回退；legacy_sharpe_like 仅允许显式历史对照。",
            "自 2026-04-01 起，RL 正式默认 reward_mode 升级为 log_return_net_fee：在 log_return 基础上显式扣除逐步费率成本；旧 log_return 仅保留为历史兼容可选口径。",
            (
                "fix-menv-2 起，v10.2 raw breadth + sector raw no-state 继续保留为 candidate 对照线："
                "只保留可追溯板块涨跌/换手/广度/集中度连续事实，"
                "不读取 sector_heat_level_code / sector_heat_resonance_level_code / sector_heat_trend_phase_code。"
            ),
            "stock_behavior 5 维当前继续保留在正式 RL observation 内，本轮不删除 amplitude_mean_20d / turnover_spike_freq_20d。",
        ],
    }


def get_market_env_version_contract() -> JsonDict:
    return {
        "status": "formal",
        "model_family_version": MARKET_ENV_MODEL_FAMILY_VERSION,
        "feature_profile_version": MARKET_ENV_FEATURE_PROFILE_VERSION,
        "manifest_schema_version": MARKET_ENV_MANIFEST_SCHEMA_VERSION,
        "notes": [
            "market_env 当前是单一 active 模型主线。",
            "运行时唯一动态 version_id 负责区分具体训练产物，family/version 负责说明语义族。",
            (
                "自 2026-04-07 起，market_env 正式 active profile 升级为 `index_core_v5`："
                "保留 v2 + 4 条中长期结构增强，正式撤出 `ma60_slope_20d / ma20_ma60_persistence_days / "
                "ma20_ma60_cross_recency`。"
            ),
            (
                "升级依据：V5 在验证层同时改善语义一致率、转折点捕获率，并在校准后显著降低"
                " 假性低置信度 / 过度自信。"
            ),
            (
                "历史 `index_core_v2 / v3 / v4` 的 profile 定义仍保留给回放/对照；旧训练产物不再作为正式 active 入口。"
                "候选 profile 统一复用 training_runtime + validation CLI，通过 extra_metadata 指定 profile/pointer，禁止新建第二套训练脚本。"
            ),
        ],
    }


def get_sector_env_version_contract() -> JsonDict:
    return {
        "status": "formal",
        "calibration_version": SECTOR_ENV_CALIBRATION_VERSION,
        "summary_feature_set_version": SECTOR_ENV_SUMMARY_FEATURE_SET_VERSION,
        "manifest_schema_version": SECTOR_ENV_MANIFEST_SCHEMA_VERSION,
        "notes": [
            "sector_env 当前产物是轻量校准，不是独立复杂模型。",
            "运行时唯一 model_version_id 负责区分具体校准批次，语义版本负责说明校准口径。",
        ],
    }


def get_model_version_registry() -> dict[str, JsonDict]:
    return {
        "stock_selection_lgbm_ranker": {
            **get_stock_selection_lgbm_version_contract(),
            "sync_files": [
                "README.md",
                "docs/architecture/LGBM_FORMAL_MAINLINE_ARCHIVE.md",
                "docs/architecture/MODEL_VERSION_REGISTRY.md",
                "docs/architecture/MODEL_FEATURE_INTEGRATION_GUIDE.md",
                "share/contracts/stock_selection_feature_supply_registry.py",
                "zservices/training/lgbm_training_runtime.py",
                "tools/train_stock_selection_lgbm_ranker_ssot_p0.py",
                "tools/adopt_stock_selector_lgbm_candidate.py",
                "tools/report_model_versions.py",
                "zservices/trading/stock_selector_config_registry.py",
            ],
        },
        "stock_selection_supervised": {
            **get_stock_selection_supervised_version_contract(),
            "sync_files": [
                "README.md",
                "docs/architecture/MODEL_VERSION_REGISTRY.md",
                "zservices/training/lgbm_training_runtime.py",
                "tools/report_model_versions.py",
                "models/stock_selection_supervised/",
                "runtime_data/stock_selection_supervised/",
            ],
        },
        "style_fit_shadow_supervised": {
            **get_style_fit_shadow_supervised_version_contract(),
            "sync_files": [
                "README.md",
                "docs/architecture/PROJECT_CONTRACTS.md",
                "docs/architecture/MODEL_VERSION_REGISTRY.md",
                "fix-rl-3.md",
                "share/contracts/model_version_contracts.py",
                "zservices/training/style_fit_shadow_training_service.py",
                "zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_lgbm_weekly_training.py",
                "zservices/trading/stock_selector_config_registry.py",
                "zservices/preflight/style_fit_shadow_report_service.py",
                "tools/report_model_versions.py",
            ],
        },
        "held_action_shadow_supervised": {
            **get_held_action_shadow_supervised_version_contract(),
            "sync_files": [
                "README.md",
                "AGENTS.md",
                "DESIGN.md",
                "docs/architecture/PROJECT_CONTRACTS.md",
                "docs/architecture/MODEL_VERSION_REGISTRY.md",
                "docs/architecture/RL_MAINLINE_GUIDE.md",
                "share/contracts/model_version_contracts.py",
                "zservices/training/held_action_shadow_shared.py",
                "zservices/training/held_action_shadow_training_service.py",
                "zservices/preflight/held_action_score_report_service.py",
                "tools/diagnostics/train_held_action_shadow_supervised.py",
                "tools/report_model_versions.py",
            ],
        },
        "rl_trader_training": {
            **get_rl_observation_version_contract(),
            "sync_files": [
                "README.md",
                "docs/architecture/PROJECT_CONTRACTS.md",
                "docs/architecture/MODEL_VERSION_REGISTRY.md",
                "config/training_schedule.json",
                "zservices/training/rl_training_runtime_observation.py",
                "strategies/ai_traders/trader_stable_observation.py",
                "tools/run_rl_training_from_schedule.py",
                "tools/report_model_versions.py",
                "tests/unit/zservices/training/test_rl_training_env_enable_fundamental.py",
            ],
        },
        "market_env_training": {
            **get_market_env_version_contract(),
            "sync_files": [
                "README.md",
                "docs/architecture/PROJECT_CONTRACTS.md",
                "docs/architecture/MODEL_VERSION_REGISTRY.md",
                "zservices/market_env/training_runtime.py",
                "tools/report_model_versions.py",
                "zservices/market_env/daily_facts_runtime.py",
            ],
        },
        "sector_env_training": {
            **get_sector_env_version_contract(),
            "sync_files": [
                "README.md",
                "docs/architecture/PROJECT_CONTRACTS.md",
                "docs/architecture/MODEL_VERSION_REGISTRY.md",
                "zservices/market_env/sector_env_training_runtime.py",
                "tools/report_model_versions.py",
            ],
        },
    }


__all__ = [
    "STOCK_SELECTION_LGBM_DESIGN_VERSION",
    "STOCK_SELECTION_LGBM_FEATURE_SET_VERSION",
    "STOCK_SELECTION_LGBM_LABEL_FAMILY_VERSION",
    "STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION",
    "STOCK_SELECTION_LGBM_ADJUSTED_PRICE_LABEL_FAMILY_VERSION",
    "STOCK_SELECTION_PRICE_ADJUSTMENT_RAW",
    "STOCK_SELECTION_PRICE_ADJUSTMENT_EXACT_ADJ_FACTOR",
    "STOCK_SELECTION_LGBM_TRAINING_PROFILE_ID",
    "STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES",
    "STOCK_SELECTION_LGBM_DEFAULT_MARKET_ENV_INDEX_SYMBOL",
    "STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK",
    "POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION",
    "POLICY_RAW_EQUAL_SEAT_TOTAL_CAPITAL",
    "POLICY_RAW_EQUAL_SEAT_PER_SEAT_CAPITAL",
    "STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID",
    "STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS",
    "STOCK_SELECTION_LGBM_DEFAULT_VAL_WINDOW_MONTHS",
    "STOCK_SELECTION_LGBM_DEFAULT_TEST_WINDOW_MONTHS",
    "STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_ENABLED",
    "STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_HALF_LIFE_DAYS",
    "STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MIN",
    "STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MAX",
    "STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_ENABLED",
    "STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_PROFILE",
    "get_stock_selection_lgbm_formal_recipe",
    "validate_stock_selection_lgbm_formal_recipe",
    "STOCK_SELECTION_SUPERVISED_DESIGN_VERSION",
    "STOCK_SELECTION_SUPERVISED_FEATURE_SET_VERSION",
    "STOCK_SELECTION_SUPERVISED_LABEL_VERSION",
    "STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION",
    "STYLE_FIT_SHADOW_SUPERVISED_FEATURE_SET_VERSION",
    "STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION",
    "HELD_ACTION_SHADOW_SUPERVISED_DESIGN_VERSION",
    "HELD_ACTION_SHADOW_SUPERVISED_FEATURE_SET_VERSION",
    "HELD_ACTION_SHADOW_SUPERVISED_LABEL_VERSION",
    "HELD_ACTION_RL_FEEDBACK_POLICY_ID",
    "HELD_ACTION_RL_ALLOWED_RESEARCH_MODE",
    "HELD_ACTION_RL_FORBIDDEN_SURFACES",
    "HELD_ACTION_RL_DIRECT_SOURCE_KEYS",
    "STOCK_SELECTION_QUALITY_SCHEMA_VERSION",
    "DISTRIBUTION_RISK_FACT_SCHEMA_VERSION",
    "DISTRIBUTION_PLAN_ADJUSTMENT_SCHEMA_VERSION",
    "RL_OBSERVATION_SCHEMA_VERSION_LEGACY",
    "RL_OBSERVATION_SCHEMA_VERSION_BASE",
    "RL_OBSERVATION_SCHEMA_VERSION_FORMAL",
    "RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE",
    "RL_OBSERVATION_SCHEMA_VERSION_HOLDING_AGE_CANDIDATE",
    "RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE",
    "RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE",
    "RL_OBSERVATION_SCHEMA_VERSION_FORMAL_BY_TRADER",
    "RL_OBSERVATION_SCHEMA_VERSION_FORMAL_ROLLBACK_BY_TRADER",
    "RL_OBSERVATION_SCHEMA_VERSION_STOCK_BEHAVIOR",
    "RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE",
    "RL_OBSERVATION_SCHEMA_VERSION_BEHAVIOR_MARKET4",
    "RL_REWARD_CONTRACT_VERSION",
    "RL_RETIRED_NONCAUSAL_REWARD_PACK_IDS",
    "MARKET_ENV_MODEL_FAMILY_VERSION",
    "MARKET_ENV_FEATURE_PROFILE_VERSION",
    "MARKET_ENV_MANIFEST_SCHEMA_VERSION",
    "SECTOR_ENV_CALIBRATION_VERSION",
    "SECTOR_ENV_SUMMARY_FEATURE_SET_VERSION",
    "SECTOR_ENV_MANIFEST_SCHEMA_VERSION",
    "get_stock_selection_lgbm_version_contract",
    "get_stock_selection_price_contract",
    "get_stock_selection_supervised_version_contract",
    "get_formal_rl_observation_schema_version",
    "get_rl_observation_schema_lifecycle_for_trader",
    "get_style_fit_shadow_supervised_version_contract",
    "get_held_action_shadow_supervised_version_contract",
    "get_held_action_rl_feedback_policy_contract",
    "validate_held_action_rl_feedback_request",
    "get_rl_observation_version_contract",
    "get_market_env_version_contract",
    "get_sector_env_version_contract",
    "get_model_version_registry",
]
