"""
文件路径：zservices/training/rl_training_runtime_metadata.py
文件名：rl_training_runtime_metadata.py
文件职责：
- 承载 `rl_training_runtime.py` 中 optimization context、manifest/result payload 相关纯 helper；
- 保持 `zservices/training/rl_training_runtime.py` 作为 Trader RL 正式训练入口；
- 不改变模型训练、晋级门禁、manifest 字段、latest/history 路径或 registry 落盘语义。

补充统一口径（2026-05-26）：
- 本文件里各 trader 的 reward candidate pack，只能服务于仓库统一认可的跨年目标持有窗口；
- 当前固定目标：
  - `stable`：`20d > 10d > 5d`，`60d` 只做利润保留参考
  - `trend`：`20d ~= 10d > 5d`，`60d` 做趋势续航参考
  - `opportunistic`：`10d > 5d > 20d`
  - `explorer`：`20d > 10d > 5d`，`60d` 做修复续航参考
- 这些窗口是 reward / 训练参数 / model gate 的共同设计目标，不是固定持有天数规则。
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Mapping, MutableMapping
from datetime import date
from pathlib import Path
from typing import Protocol, TypedDict

import pandas as pd

from config.path_manager import get_path_manager
from share.contracts.model_version_contracts import (
    RL_TRAINING_STEP_TIMING_SEMANTICS,
    get_formal_rl_observation_schema_version,
    get_rl_observation_schema_lifecycle_for_trader,
)
from share.utils.json_mapping import as_json_dict as _json_dict
from share.utils.runtime_parse_utils import normalize_trader_type, safe_float
from zservices.training.rl_training_runtime_data import _resolve_symbol_daily_dir
from zservices.training.rl_training_runtime_observation import (
    _DEFAULT_SEAT_SYMBOL_COUNT,
    _LEGACY_ACTION_SPACE_FAMILY_ID,
    _SEAT_ENV_FAMILY_ID,
    _resolve_action_space_family,
    _resolve_env_family,
    _resolve_observation_profile,
)

_OPTIMIZATION_LANE_LABELS = {
    "baseline": "基线续训",
    "algo_tune": "算法调优",
    "reward_candidate": "奖励候选",
}
_TRAINING_RELEASE_CONTEXT_FIELDS = (
    "training_release_lane",
    "scratch_challenger_cycle_id",
    "scratch_challenger_schedule_mode",
    "scratch_challenger_expected_container",
    "scratch_challenger_replace_gate_version",
    "scratch_challenger_parent_incumbent_artifact_id",
    "scratch_challenger_parent_incumbent_run_id",
)
READONLY_METADATA_EXCEPTIONS = (OSError, json.JSONDecodeError, TypeError, ValueError)
_LEGACY_ENV_FAMILY_ID = "single_symbol_episode_v1"
_RL_REWARD_MODE_NET_FEE = "log_return_net_fee"
JsonDict = dict[str, object]


class RewardCandidatePack(TypedDict, total=False):
    target_trader: str
    algo_overrides: JsonDict
    reward_shaping_config: JsonDict


class RewardCandidatePackApplication(TypedDict, total=False):
    status: str
    pack_id: str
    lane: str
    target_trader: str
    trader_type: str
    applied_algo_override_keys: list[str]
    applied_reward_shaping_keys: list[str]


class RewardStateEffectiveMetadata(TypedDict):
    reward_mode_eff: str
    turnover_penalty_coef_eff: float
    invalid_action_penalty_eff: float
    preferred_holding_count_min_eff: int | None
    preferred_holding_count_max_eff: int | None
    holding_count_penalty_coef_eff: float
    risk_pressure_reward_scale_eff: float
    risk_pressure_semantics_eff: str
    state_std_eff: str


class AlgoOverrideRejection(TypedDict):
    requested_value: object
    reason: str


class AlgoOverrideContractBase(TypedDict):
    trader_type: str
    algo_name: str
    allowed_keys: list[str]
    requested_keys: list[str]
    accepted_keys: list[str]
    accepted_overrides: JsonDict
    rejected_overrides: dict[str, AlgoOverrideRejection]
    status: str


class AlgoOverrideContract(AlgoOverrideContractBase, total=False):
    summary_line: str


class _OptionalFundamentalAnalyzerResolver(Protocol):
    def __call__(
        self,
        *,
        enable_requested: bool,
        fundamental_analyzer: object | None = None,
        fundamental_config: Mapping[str, object] | None,
    ) -> tuple[bool, object | None, str | None, str]: ...


class _FeatureProviderInitializer(Protocol):
    def __call__(self, *, enabled_requested: bool) -> tuple[bool, object | None, str | None]: ...


class _NormalizeRewardModeFn(Protocol):
    def __call__(self, raw: object) -> str: ...


class _SafeFloatFn(Protocol):
    def __call__(self, value: object, default: float = 0.0) -> float: ...


class _NormalizePreferredHoldingCountBandFn(Protocol):
    def __call__(
        self,
        *,
        seat_symbol_count: int,
        preferred_min: object,
        preferred_max: object,
    ) -> tuple[int | None, int | None]: ...


class _RewardModeUsesRateOnlyFeeRewardFn(Protocol):
    def __call__(self, reward_mode: str) -> bool: ...


class _SectorFeatureProvider(Protocol):
    def attach_sector_features_to_stock_df(
        self,
        *,
        stock_df: pd.DataFrame,
        con_code: str,
        member_date: str,
    ) -> pd.DataFrame: ...


class _CyqFeatureProvider(Protocol):
    def attach_cyq_features_to_stock_df(self, *, stock_df: pd.DataFrame, symbol: str) -> pd.DataFrame: ...


class _BuildObservationProfileEffectiveIdFn(Protocol):
    def __call__(self, *, base_profile: str, switches: dict[str, bool]) -> str: ...


class _AlgoLikeClass(Protocol):
    __name__: str


class FundamentalRuntimeMetadata(TypedDict):
    enabled_requested: bool
    enabled_effective: bool
    disabled_reason: str | None
    mode: str
    mode_note: str
    analyzer_source: str
    compatibility_boundary: str
    formal_mainline_dependency: str
    formal_mainline_default: str
    mainline_policy: str


class VectorEnvConsistencyMetadata(TypedDict):
    observation_contract_check_passed: bool
    action_space_contract_check_passed: bool
    env_family: str
    action_space_family: str
    diagnostic_notes: list[str]


class WarmStartMetadata(TypedDict, total=False):
    enabled: bool
    source: str
    disabled_reason: str
    obs_builder_id: str


class ServingModelSnapshotsMetadata(TypedDict):
    status: str
    reason: str
    trader_type: str


class EvaluationAlignmentMetadata(TypedDict):
    evaluation_engine_family: str
    production_reference_engine_family: str
    policy_raw_compare: dict[str, object]
    evaluation_alignment_review: dict[str, object]


class TraderTrainingBasicParams(TypedDict):
    tt: str
    window: int
    trigger: str
    seed: int
    as_of_date: str
    max_broad: int
    max_fine: int
    stage1_steps: int
    stage2_steps: int
    window_size: int
    min_rows_required: int
    eval_episodes: int
    initial_balance: float
    device: str


class FineSelectionPolicy(TypedDict):
    mode: str
    preserve_candidate_order: bool
    priority_ratio: float
    min_ordered_count: int
    ordered_prefix_target: int
    backfill_shuffle: bool
    max_loaded: int


# 设计提醒：下面各 pack 的多周期权重，只允许朝统一跨年目标窗口靠拢，
# 不允许因为当前 RL 本体 run 偏短，就反过来把 trader 风格写窄。
_REWARD_CANDIDATE_PACK_OVERRIDES: dict[str, RewardCandidatePack] = {
    "opportunistic_reward_regression_v1": {
        "target_trader": "opportunistic",
        "algo_overrides": {
            "ent_coef": 0.013,
        },
        "reward_shaping_config": {
            "enabled": True,
            "pack_family": "opportunistic_reward_regression",
            "multi_horizon_return_weights": {
                "h5": 0.40,
                "h10": 0.45,
                "h20": 0.15,
            },
            "retrace_penalty_coef": 0.35,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.06,
                "min_take_profit_progress_ratio": 0.45,
                "max_retrace_from_peak_ratio": 0.35,
                "bonus": 0.012,
            },
            "early_peak_decay_guard": {
                "min_peak_pnl_ratio": 0.05,
                "min_drawdown_from_peak_ratio": 0.03,
                "penalty": 0.018,
            },
        },
    },
    "opportunistic_reward_regression_v2a": {
        "target_trader": "opportunistic",
        "algo_overrides": {
            "ent_coef": 0.011,
        },
        "reward_shaping_config": {
            "enabled": True,
            "pack_family": "opportunistic_reward_regression",
            "multi_horizon_return_weights": {
                "h5": 0.30,
                "h10": 0.50,
                "h20": 0.20,
            },
            "retrace_penalty_coef": 0.42,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.08,
                "min_take_profit_progress_ratio": 0.55,
                "max_retrace_from_peak_ratio": 0.25,
                "bonus": 0.008,
            },
            "early_peak_decay_guard": {
                "min_peak_pnl_ratio": 0.06,
                "min_drawdown_from_peak_ratio": 0.025,
                "penalty": 0.024,
            },
        },
    },
    "opportunistic_reward_regression_v2a1": {
        "target_trader": "opportunistic",
        "algo_overrides": {
            "ent_coef": 0.011,
        },
        "reward_shaping_config": {
            "enabled": True,
            "pack_family": "opportunistic_reward_regression",
            "multi_horizon_return_weights": {
                "h5": 0.25,
                "h10": 0.60,
                "h20": 0.15,
            },
            "retrace_penalty_coef": 0.34,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.06,
                "min_take_profit_progress_ratio": 0.48,
                "max_retrace_from_peak_ratio": 0.30,
                "bonus": 0.012,
            },
            "early_peak_decay_guard": {
                "min_peak_pnl_ratio": 0.06,
                "min_drawdown_from_peak_ratio": 0.05,
                "penalty": 0.020,
            },
        },
    },
    "opportunistic_position_weighted_return_candidate_v1": {
        "target_trader": "opportunistic",
        "algo_overrides": {
            "ent_coef": 0.011,
        },
        "reward_shaping_config": {
            "enabled": True,
            "pack_family": "opportunistic_reward_regression",
            "pack_style": "position_weighted_multi_horizon_return_candidate",
            "multi_horizon_return_aggregation": "position_weighted_v1",
            "multi_horizon_return_weights": {
                "h5": 0.25,
                "h10": 0.60,
                "h20": 0.15,
            },
            "retrace_penalty_coef": 0.34,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.06,
                "min_take_profit_progress_ratio": 0.48,
                "max_retrace_from_peak_ratio": 0.30,
                "bonus": 0.012,
            },
            "early_peak_decay_guard": {
                "min_peak_pnl_ratio": 0.06,
                "min_drawdown_from_peak_ratio": 0.05,
                "penalty": 0.020,
            },
        },
    },
    "opportunistic_position_weighted_guard_scale_candidate_v1": {
        "target_trader": "opportunistic",
        "algo_overrides": {
            "ent_coef": 0.011,
        },
        "reward_shaping_config": {
            "enabled": True,
            "pack_family": "opportunistic_reward_regression",
            "pack_style": "position_weighted_guard_scale_candidate",
            "multi_horizon_return_aggregation": "position_weighted_v1",
            "multi_horizon_return_weights": {
                "h5": 0.25,
                "h10": 0.60,
                "h20": 0.15,
            },
            "retrace_penalty_coef": 0.34,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.06,
                "min_take_profit_progress_ratio": 0.48,
                "max_retrace_from_peak_ratio": 0.30,
                "bonus": 0.012,
            },
            "early_peak_decay_guard": {
                "min_peak_pnl_ratio": 0.06,
                "min_drawdown_from_peak_ratio": 0.05,
                "penalty": 0.004,
            },
        },
    },
    "opportunistic_portfolio_exposure_return_candidate_v1": {
        "target_trader": "opportunistic",
        "algo_overrides": {
            "ent_coef": 0.011,
        },
        "reward_shaping_config": {
            "enabled": True,
            "pack_family": "opportunistic_reward_regression",
            "pack_style": "portfolio_exposure_weighted_multi_horizon_return_candidate",
            "multi_horizon_return_aggregation": "portfolio_exposure_weighted_v1",
            "multi_horizon_return_weights": {
                "h5": 0.25,
                "h10": 0.60,
                "h20": 0.15,
            },
            "retrace_penalty_coef": 0.34,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.06,
                "min_take_profit_progress_ratio": 0.48,
                "max_retrace_from_peak_ratio": 0.30,
                "bonus": 0.012,
            },
            "early_peak_decay_guard": {
                "min_peak_pnl_ratio": 0.06,
                "min_drawdown_from_peak_ratio": 0.05,
                "penalty": 0.020,
            },
            "false_breakout_penalty": {
                "min_peak_pnl_ratio": 0.08,
                "min_drawdown_from_peak_ratio": 0.06,
                "penalty": 0.0024,
            },
        },
    },
    "opportunistic_future_peak_guard_off_candidate_v1": {
        "target_trader": "opportunistic",
        "algo_overrides": {
            "ent_coef": 0.011,
        },
        "reward_shaping_config": {
            "enabled": True,
            "pack_family": "opportunistic_reward_regression",
            "pack_style": "future_peak_guard_off_candidate",
            "multi_horizon_return_weights": {
                "h5": 0.25,
                "h10": 0.60,
                "h20": 0.15,
            },
            "retrace_penalty_coef": 0.34,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.06,
                "min_take_profit_progress_ratio": 0.48,
                "max_retrace_from_peak_ratio": 0.30,
                "bonus": 0.012,
            },
            "early_peak_decay_guard": {},
        },
    },
    "opportunistic_future_peak_retrace_maturity_candidate_v1": {
        "target_trader": "opportunistic",
        "algo_overrides": {
            "ent_coef": 0.011,
        },
        "reward_shaping_config": {
            "enabled": True,
            "pack_family": "opportunistic_reward_regression",
            "pack_style": "future_peak_retrace_maturity_candidate",
            "multi_horizon_return_weights": {
                "h5": 0.25,
                "h10": 0.60,
                "h20": 0.15,
            },
            "retrace_penalty_coef": 0.34,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.06,
                "min_take_profit_progress_ratio": 0.48,
                "max_retrace_from_peak_ratio": 0.30,
                "bonus": 0.012,
            },
            "early_peak_decay_guard": {},
            "false_breakout_penalty": {
                "min_peak_pnl_ratio": 0.08,
                "min_drawdown_from_peak_ratio": 0.06,
                "penalty": 0.0024,
            },
            "future_peak_maturity_mode": "strict_weighted_horizons_v1",
        },
    },
    "opportunistic_short_horizon_capture_candidate_v1": {
        "target_trader": "opportunistic",
        "algo_overrides": {
            "ent_coef": 0.011,
        },
        "reward_shaping_config": {
            "enabled": True,
            "pack_family": "opportunistic_reward_regression",
            "pack_style": "short_horizon_capture_candidate",
            "multi_horizon_return_weights": {
                "h5": 0.60,
                "h10": 0.25,
                "h20": 0.15,
            },
            "retrace_penalty_coef": 0.34,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.06,
                "min_take_profit_progress_ratio": 0.48,
                "max_retrace_from_peak_ratio": 0.30,
                "bonus": 0.012,
            },
            "early_peak_decay_guard": {
                "min_peak_pnl_ratio": 0.06,
                "min_drawdown_from_peak_ratio": 0.05,
                "penalty": 0.020,
            },
        },
    },
    "stable_reward_regression_v1": {
        "target_trader": "stable",
        "reward_shaping_config": {
            "enabled": True,
            "pack_family": "stable_reward_regression",
            "multi_horizon_return_weights": {
                "h5": 0.15,
                "h10": 0.35,
                "h20": 0.50,
            },
            "retrace_penalty_coef": 0.28,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.05,
                "min_take_profit_progress_ratio": 0.45,
                "max_retrace_from_peak_ratio": 0.24,
                "bonus": 0.008,
            },
            "early_peak_decay_guard": {
                "min_peak_pnl_ratio": 0.05,
                "min_drawdown_from_peak_ratio": 0.03,
                "penalty": 0.018,
            },
        },
    },
    "stable_reward_regression_v2": {
        "target_trader": "stable",
        "algo_overrides": {
            "gamma": 0.992,
        },
        "reward_shaping_config": {
            "enabled": True,
            "pack_family": "stable_reward_regression",
            "multi_horizon_return_weights": {
                "h5": 0.05,
                "h10": 0.20,
                "h20": 0.65,
                "h60": 0.10,
            },
            "retrace_penalty_coef": 0.20,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.07,
                "min_take_profit_progress_ratio": 0.45,
                "max_retrace_from_peak_ratio": 0.22,
                "bonus": 0.012,
            },
            "early_peak_decay_guard": {
                "min_peak_pnl_ratio": 0.07,
                "min_drawdown_from_peak_ratio": 0.06,
                "penalty": 0.020,
            },
        },
    },
    "stable_short_horizon_capture_candidate_v1": {
        "target_trader": "stable",
        "algo_overrides": {
            "gamma": 0.992,
        },
        "reward_shaping_config": {
            "enabled": True,
            "pack_family": "stable_reward_regression",
            "pack_style": "short_horizon_capture_candidate",
            "multi_horizon_return_weights": {
                "h5": 0.20,
                "h10": 0.50,
                "h20": 0.30,
                "h60": 0.0,
            },
            "retrace_penalty_coef": 0.20,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.07,
                "min_take_profit_progress_ratio": 0.45,
                "max_retrace_from_peak_ratio": 0.22,
                "bonus": 0.012,
            },
            "early_peak_decay_guard": {
                "min_peak_pnl_ratio": 0.07,
                "min_drawdown_from_peak_ratio": 0.06,
                "penalty": 0.020,
            },
        },
    },
    "stable_future_peak_guard_off_candidate_v1": {
        "target_trader": "stable",
        "algo_overrides": {
            "gamma": 0.992,
        },
        "reward_shaping_config": {
            "enabled": True,
            "pack_family": "stable_reward_regression",
            "pack_style": "short_horizon_capture_without_future_peak_guard_candidate",
            "multi_horizon_return_weights": {
                "h5": 0.20,
                "h10": 0.50,
                "h20": 0.30,
                "h60": 0.0,
            },
            "retrace_penalty_coef": 0.20,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.07,
                "min_take_profit_progress_ratio": 0.45,
                "max_retrace_from_peak_ratio": 0.22,
                "bonus": 0.012,
            },
            "early_peak_decay_guard": {},
        },
    },
    "stable_nonrisk_reduce_continuity_candidate_v1": {
        "target_trader": "stable",
        "algo_overrides": {
            "gamma": 0.992,
        },
        "reward_shaping_config": {
            "enabled": True,
            "pack_family": "stable_reward_regression",
            "pack_style": "short_horizon_capture_with_nonrisk_reduce_continuity_candidate",
            "multi_horizon_return_weights": {
                "h5": 0.20,
                "h10": 0.50,
                "h20": 0.30,
                "h60": 0.0,
            },
            "retrace_penalty_coef": 0.20,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.07,
                "min_take_profit_progress_ratio": 0.45,
                "max_retrace_from_peak_ratio": 0.22,
                "bonus": 0.012,
            },
            "early_peak_decay_guard": {
                "min_peak_pnl_ratio": 0.07,
                "min_drawdown_from_peak_ratio": 0.06,
                "penalty": 0.020,
            },
            "nonrisk_reduce_continuity_penalty": {
                "coef": 0.004,
                "free_delta": 0.15,
            },
        },
    },
    "explorer_reward_regression_v1": {
        "target_trader": "explorer",
        "algo_overrides": {
            "ent_coef": 0.032,
        },
        "reward_shaping_config": {
            "enabled": True,
            "pack_family": "explorer_reward_regression",
            "multi_horizon_return_weights": {
                "h5": 0.10,
                "h10": 0.20,
                "h20": 0.35,
                "h60": 0.35,
            },
            "retrace_penalty_coef": 0.24,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.05,
                "min_take_profit_progress_ratio": 0.42,
                "max_retrace_from_peak_ratio": 0.28,
                "bonus": 0.010,
            },
            "false_repair_penalty": {
                "min_peak_pnl_ratio": 0.04,
                "decay_confirm_window": "short",
                "penalty": 0.020,
            },
        },
    },
    "explorer_reward_regression_v1_1": {
        "target_trader": "explorer",
        "algo_overrides": {
            "ent_coef": 0.032,
        },
        "reward_shaping_config": {
            "enabled": True,
            "pack_family": "explorer_reward_regression",
            "multi_horizon_return_weights": {
                "h5": 0.10,
                "h10": 0.20,
                "h20": 0.45,
                "h60": 0.25,
            },
            "retrace_penalty_coef": 0.18,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.05,
                "min_take_profit_progress_ratio": 0.35,
                "max_retrace_from_peak_ratio": 0.30,
                "bonus": 0.008,
            },
            "false_repair_penalty": {
                "min_peak_pnl_ratio": 0.07,
                "min_drawdown_from_peak_ratio": 0.08,
                "penalty": 0.010,
            },
        },
    },
    "explorer_reward_regression_v1_2": {
        "target_trader": "explorer",
        "algo_overrides": {
            "ent_coef": 0.024,
            "gamma": 0.992,
        },
        "reward_shaping_config": {
            "enabled": True,
            "pack_family": "explorer_reward_regression",
            "pack_style": "strong_repair_confirmation",
            "multi_horizon_return_weights": {
                "h5": 0.05,
                "h10": 0.35,
                "h20": 0.50,
                "h60": 0.10,
            },
            "retrace_penalty_coef": 0.24,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.06,
                "min_take_profit_progress_ratio": 0.45,
                "max_retrace_from_peak_ratio": 0.22,
                "bonus": 0.007,
            },
            "false_repair_penalty": {
                "min_peak_pnl_ratio": 0.05,
                "min_drawdown_from_peak_ratio": 0.05,
                "penalty": 0.018,
            },
        },
    },
    "trend_reward_regression_v1": {
        "target_trader": "trend",
        "algo_overrides": {
            "ent_coef": 0.0105,
        },
        "reward_shaping_config": {
            "enabled": True,
            "pack_family": "trend_reward_regression",
            "multi_horizon_return_weights": {
                "h5": 0.10,
                "h10": 0.25,
                "h20": 0.40,
                "h60": 0.25,
            },
            "retrace_penalty_coef": 0.30,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.05,
                "min_take_profit_progress_ratio": 0.50,
                "max_retrace_from_peak_ratio": 0.22,
                "bonus": 0.008,
            },
            "false_breakout_penalty": {
                "min_peak_pnl_ratio": 0.05,
                "min_drawdown_from_peak_ratio": 0.04,
                "penalty": 0.026,
            },
        },
    },
    "trend_reward_regression_v1_1": {
        "target_trader": "trend",
        "algo_overrides": {
            "ent_coef": 0.0105,
        },
        "reward_shaping_config": {
            "enabled": True,
            "pack_family": "trend_reward_regression",
            "multi_horizon_return_weights": {
                "h5": 0.05,
                "h10": 0.20,
                "h20": 0.45,
                "h60": 0.30,
            },
            "retrace_penalty_coef": 0.36,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.05,
                "min_take_profit_progress_ratio": 0.50,
                "max_retrace_from_peak_ratio": 0.18,
                "bonus": 0.008,
            },
            "false_breakout_penalty": {
                "min_peak_pnl_ratio": 0.05,
                "min_drawdown_from_peak_ratio": 0.03,
                "penalty": 0.034,
            },
        },
    },
    "trend_reward_horizon_maturity_candidate_v1": {
        "target_trader": "trend",
        "algo_overrides": {
            "ent_coef": 0.0105,
        },
        "reward_shaping_config": {
            "enabled": True,
            "pack_family": "trend_reward_regression",
            "pack_style": "strict_available_horizon_maturity_candidate",
            "future_horizon_maturity_mode": "strict_available_renormalized_v1",
            "multi_horizon_return_weights": {
                "h5": 0.05,
                "h10": 0.20,
                "h20": 0.45,
                "h60": 0.30,
            },
            "retrace_penalty_coef": 0.36,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.05,
                "min_take_profit_progress_ratio": 0.50,
                "max_retrace_from_peak_ratio": 0.18,
                "bonus": 0.008,
            },
            "false_breakout_penalty": {
                "min_peak_pnl_ratio": 0.05,
                "min_drawdown_from_peak_ratio": 0.03,
                "penalty": 0.034,
            },
        },
    },
    "trend_portfolio_exposure_reward_candidate_v1": {
        "target_trader": "trend",
        "algo_overrides": {
            "ent_coef": 0.0105,
        },
        "reward_shaping_config": {
            "enabled": True,
            "pack_family": "trend_reward_regression",
            "pack_style": "portfolio_exposure_aligned_horizon_candidate",
            "future_horizon_maturity_mode": "strict_available_renormalized_v1",
            "multi_horizon_return_aggregation": "portfolio_exposure_weighted_v1",
            "multi_horizon_return_weights": {
                "h5": 0.05,
                "h10": 0.20,
                "h20": 0.45,
                "h60": 0.30,
            },
            "retrace_penalty_coef": 0.36,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.05,
                "min_take_profit_progress_ratio": 0.50,
                "max_retrace_from_peak_ratio": 0.18,
                "bonus": 0.008,
            },
            "false_breakout_penalty": {
                "min_peak_pnl_ratio": 0.05,
                "min_drawdown_from_peak_ratio": 0.03,
                "penalty": 0.034,
            },
        },
    },
    "trend_cross_sectional_excess_reward_candidate_v1": {
        "target_trader": "trend",
        "algo_overrides": {
            "ent_coef": 0.0105,
        },
        "reward_shaping_config": {
            "enabled": True,
            "pack_family": "trend_reward_regression",
            "pack_style": "portfolio_exposure_cross_sectional_excess_candidate",
            "future_horizon_maturity_mode": "strict_available_renormalized_v1",
            "multi_horizon_return_aggregation": "portfolio_exposure_weighted_cross_sectional_v1",
            "multi_horizon_return_weights": {
                "h5": 0.05,
                "h10": 0.20,
                "h20": 0.45,
                "h60": 0.30,
            },
            "retrace_penalty_coef": 0.36,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.05,
                "min_take_profit_progress_ratio": 0.50,
                "max_retrace_from_peak_ratio": 0.18,
                "bonus": 0.008,
            },
            "false_breakout_penalty": {
                "min_peak_pnl_ratio": 0.05,
                "min_drawdown_from_peak_ratio": 0.03,
                "penalty": 0.034,
            },
        },
    },
    "trend_entry_horizon_split_candidate_v1": {
        "target_trader": "trend",
        "algo_overrides": {
            "ent_coef": 0.0105,
        },
        "reward_shaping_config": {
            "enabled": True,
            "pack_family": "trend_reward_regression",
            "pack_style": "new_entry_horizon_split_candidate",
            "future_horizon_maturity_mode": "strict_available_renormalized_v1",
            "multi_horizon_return_aggregation": "portfolio_exposure_weighted_v1",
            "multi_horizon_return_weights": {
                "h5": 0.05,
                "h10": 0.20,
                "h20": 0.45,
                "h60": 0.30,
            },
            "new_entry_horizon_weights": {
                "h5": 0.30,
                "h10": 0.45,
                "h20": 0.25,
                "h60": 0.0,
            },
            "retrace_penalty_coef": 0.36,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.05,
                "min_take_profit_progress_ratio": 0.50,
                "max_retrace_from_peak_ratio": 0.18,
                "bonus": 0.008,
            },
            "false_breakout_penalty": {
                "min_peak_pnl_ratio": 0.05,
                "min_drawdown_from_peak_ratio": 0.03,
                "penalty": 0.034,
            },
        },
    },
    "trend_reward_continuity_candidate_v1": {
        "target_trader": "trend",
        "algo_overrides": {
            "ent_coef": 0.0105,
        },
        "reward_shaping_config": {
            "enabled": True,
            "pack_family": "trend_reward_regression",
            "multi_horizon_return_weights": {
                "h5": 0.05,
                "h10": 0.20,
                "h20": 0.45,
                "h60": 0.30,
            },
            "retrace_penalty_coef": 0.36,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.05,
                "min_take_profit_progress_ratio": 0.50,
                "max_retrace_from_peak_ratio": 0.18,
                "bonus": 0.008,
            },
            "false_breakout_penalty": {
                "min_peak_pnl_ratio": 0.05,
                "min_drawdown_from_peak_ratio": 0.03,
                "penalty": 0.034,
            },
            "nonrisk_reduce_continuity_penalty": {
                "coef": 0.004,
                "free_delta": 0.15,
            },
        },
    },
}


def _safe_str(v: object) -> str:
    try:
        if v is None:
            return ""
        return str(v).strip()
    except (TypeError, ValueError):
        return ""




def _read_json_dict(path: Path | None) -> JsonDict | None:
    if not isinstance(path, Path):
        return None
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except READONLY_METADATA_EXCEPTIONS:
        return None
    return _json_dict(obj) if isinstance(obj, dict) else None


def _resolve_training_run_manifest_path_from_run_id(run_id: str) -> str:
    normalized_run_id = _safe_str(run_id)
    if not normalized_run_id:
        return ""
    candidate_paths = [
        Path("runtime_data") / "training_runs" / normalized_run_id / "manifest.json",
        Path("/app/runtime_data") / "training_runs" / normalized_run_id / "manifest.json",
    ]
    for candidate in candidate_paths:
        if candidate.exists():
            return str(candidate)
    return ""


def _resolve_selection_reuse_manifest_path(meta: Mapping[str, object], *, baseline_run_id: str) -> str:
    selection_reuse_run_id = _safe_str(meta.get("selection_reuse_run_id"))
    if not selection_reuse_run_id or selection_reuse_run_id != _safe_str(baseline_run_id):
        return ""
    selection_reuse_artifact_path = _safe_str(meta.get("selection_reuse_artifact_path"))
    if not selection_reuse_artifact_path:
        selection_control = _json_dict(meta.get("selection_control"))
        selection_reuse_artifact_path = _safe_str(selection_control.get("selection_reuse_artifact_path"))
    if not selection_reuse_artifact_path:
        return ""
    manifest_path = Path(selection_reuse_artifact_path).parent / "manifest.json"
    try:
        if manifest_path.exists():
            return str(manifest_path)
    except READONLY_METADATA_EXCEPTIONS:
        return ""
    return ""


def _resolve_baseline_identity_from_manifest(
    *,
    baseline_manifest_path: str,
    baseline_run_id: str,
    baseline_as_of_date: str,
) -> tuple[str, str]:
    manifest_path = _safe_str(baseline_manifest_path)
    run_id = _safe_str(baseline_run_id)
    as_of_date = _safe_str(baseline_as_of_date)
    if not manifest_path or (run_id and as_of_date):
        return run_id, as_of_date
    manifest = _read_json_dict(Path(manifest_path))
    if not run_id:
        run_id = _safe_str((manifest or {}).get("run_id"))
    if not as_of_date:
        as_of_date = _safe_str((manifest or {}).get("as_of_date"))
    return run_id, as_of_date


def _normalize_optimization_lane(raw: object) -> str:
    lane = _safe_str(raw).lower()
    if lane in _OPTIMIZATION_LANE_LABELS:
        return lane
    return "baseline"


def _apply_reward_candidate_pack_overrides(
    *,
    meta: MutableMapping[str, object],
    trader_type: str,
) -> RewardCandidatePackApplication:
    frozen_handoff = meta.get("frozen_optuna_handoff")
    if isinstance(frozen_handoff, Mapping) and bool(frozen_handoff.get("configuration_lock")):
        return {
            "status": "skipped_frozen_optuna_configuration",
            "pack_id": _safe_str(meta.get("optimization_pack_id")),
            "lane": _normalize_optimization_lane(meta.get("optimization_lane")),
        }
    lane = _normalize_optimization_lane(meta.get("optimization_lane"))
    pack_id = _safe_str(meta.get("optimization_pack_id"))
    if lane != "reward_candidate" or not pack_id:
        return {
            "status": "inactive",
            "pack_id": pack_id,
            "lane": lane,
        }
    preset = _REWARD_CANDIDATE_PACK_OVERRIDES.get(pack_id)
    if not preset:
        return {
            "status": "unregistered_pack",
            "pack_id": pack_id,
            "lane": lane,
        }
    target_trader = _safe_str(preset.get("target_trader")).lower()
    tt = _safe_str(trader_type).lower()
    if target_trader and tt and target_trader != tt:
        return {
            "status": "target_trader_mismatch",
            "pack_id": pack_id,
            "lane": lane,
            "target_trader": target_trader,
            "trader_type": tt,
        }
    raw_algo_overrides = meta.get("algo_overrides")
    algo_overrides: JsonDict = dict(raw_algo_overrides) if isinstance(raw_algo_overrides, Mapping) else {}
    raw_reward_shaping_config = meta.get("reward_shaping_config")
    reward_shaping_config: JsonDict = (
        dict(raw_reward_shaping_config) if isinstance(raw_reward_shaping_config, Mapping) else {}
    )
    preset_algo_overrides: JsonDict = dict(preset.get("algo_overrides") or {})
    preset_reward_shaping: JsonDict = dict(preset.get("reward_shaping_config") or {})
    for key, value in preset_algo_overrides.items():
        algo_overrides[str(key)] = value
    for key, value in preset_reward_shaping.items():
        reward_shaping_config[str(key)] = value
    if preset_algo_overrides:
        meta["algo_overrides"] = dict(algo_overrides)
    if preset_reward_shaping:
        reward_shaping_config["pack_id"] = pack_id
        reward_shaping_config["lane"] = lane
        reward_shaping_config["target_trader"] = tt
        meta["reward_shaping_config"] = dict(reward_shaping_config)
    return {
        "status": "applied",
        "pack_id": pack_id,
        "lane": lane,
        "target_trader": tt,
        "applied_algo_override_keys": sorted(str(x) for x in preset_algo_overrides.keys()),
        "applied_reward_shaping_keys": sorted(str(x) for x in preset_reward_shaping.keys()),
    }


def _build_fundamental_runtime_metadata(
    *,
    enabled_requested: bool,
    enabled_effective: bool,
    disabled_reason: str | None,
    resolution_mode: str | None,
) -> FundamentalRuntimeMetadata:
    """构建训练 runtime 的基本面留痕摘要，不改变旧 analyzer 解析策略。"""
    mode = str(resolution_mode or "disabled_by_request")
    analyzer_source = "disabled"
    if mode == "legacy_injected_analyzer":
        analyzer_source = "historical_injected_analyzer"
    elif mode == "legacy_runtime_auto_init_disabled":
        analyzer_source = "historical_runtime_auto_init_disabled"

    return {
        "enabled_requested": bool(enabled_requested),
        "enabled_effective": bool(enabled_effective),
        "disabled_reason": disabled_reason,
        "mode": mode,
        "mode_note": "legacy_mode_name_retained_for_manifest_compatibility",
        "analyzer_source": analyzer_source,
        "compatibility_boundary": "historical_optional_only",
        "formal_mainline_dependency": "not_required",
        "formal_mainline_default": "disabled",
        "mainline_policy": "default_off_legacy_opt_in",
    }


def _build_training_budget_effective_metadata(
    *,
    training_mode: str,
    cold_start_stage1_steps: int,
    cold_start_stage2_steps: int,
    continue_stage1_scale: float,
    continue_stage2_scale: float,
    continue_lr_scale: float,
    shadow_reset_stage1_steps: int,
    shadow_reset_stage2_steps: int,
) -> JsonDict:
    """构建训练预算留痕字段；只写 metadata，不改变实际训练预算解析。"""
    return {
        "training_mode": str(training_mode),
        "scratch": {
            "stage1_timesteps": int(cold_start_stage1_steps),
            "stage2_timesteps": int(cold_start_stage2_steps),
        },
        "self_bootstrap_continue": {
            "stage1_scale": float(continue_stage1_scale),
            "stage2_scale": float(continue_stage2_scale),
            "continue_lr_scale": float(continue_lr_scale),
        },
        "shadow_reset_candidate": {
            "stage1_timesteps": int(shadow_reset_stage1_steps),
            "stage2_timesteps": int(shadow_reset_stage2_steps),
        },
    }


def _clamp_unit_float(value: object, default: float = 0.0) -> float:
    parsed = safe_float(value, default)
    if parsed is None:
        parsed = float(default)
    return float(max(0.0, min(1.0, float(parsed))))


def _safe_float_with_default(value: object, default: float) -> float:
    parsed = safe_float(value, default)
    if parsed is None:
        return float(default)
    return float(parsed)


def _safe_int(value: object, default: int) -> int:
    try:
        if isinstance(value, int):
            return int(value)
        if isinstance(value, float):
            return int(value)
        if isinstance(value, str):
            return int(value.strip())
        return int(default)
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _str_list(value: object) -> list[str]:
    if not isinstance(value, (list, tuple, set)):
        return []
    return [str(item) for item in value]


def _build_env_cost_proxy_notes(*, reward_mode: str) -> str:
    if str(reward_mode or "") == _RL_REWARD_MODE_NET_FEE:
        return (
            "RL env uses fee-aware reward (broker_min5_v1) plus turnover/invalid_action proxy; "
            "slippage remains disabled in formal baseline"
        )
    return "RL env uses proxy costs (turnover/invalid_action); realistic fee model below is diagnostics-only"


def _build_runtime_risk_metadata_view(
    *,
    risk_params: Mapping[str, object] | None,
    runtime_state_status: object = None,
    runtime_state_error: object = None,
) -> JsonDict:
    risk_params = _json_dict(risk_params)
    return {
        "max_position_size": _clamp_unit_float(risk_params.get("max_position_size"), 0.8),
        "buy_step_ratio": _clamp_unit_float(risk_params.get("buy_step_ratio"), 0.1),
        "runtime_state_status": str(runtime_state_status or "unknown"),
        "runtime_state_error": runtime_state_error,
    }


def _hash_symbols(symbols: list[str]) -> str:
    h = hashlib.md5()
    for s in symbols:
        h.update(str(s).encode("utf-8"))
        h.update(b"\n")
    return h.hexdigest()


def _assert_formal_schedule_does_not_use_legacy_env_family(
    *,
    meta: Mapping[str, object],
    trigger: str,
    normalize_env_family_id_fn: Callable[[object], str],
    legacy_env_family_id: str,
) -> None:
    env_family = normalize_env_family_id_fn(meta.get("env_family"))
    if str(env_family) != str(legacy_env_family_id):
        return

    schedule_source = str(meta.get("schedule_source") or "").strip().lower()
    schedule_trigger = str(meta.get("training_schedule_trigger_source") or "").strip().lower()
    trigger_effective = str(trigger or "").strip().lower()
    formal_schedule_triggers = {
        "training_schedule_runner",
        "weekly_env_training_workflow",
    }
    is_formal_schedule = bool(
        schedule_source == "training_schedule.json"
        or schedule_trigger in formal_schedule_triggers
        or trigger_effective in formal_schedule_triggers
    )
    if not is_formal_schedule:
        return

    raise ValueError(
        "legacy_env_family_not_allowed_for_formal_schedule:"
        f"{env_family}"
    )


def _initialize_training_runtime_contract_metadata(
    meta: MutableMapping[str, object],
    *,
    trader_type: str | None = None,
) -> JsonDict:
    effective_trader_type = normalize_trader_type(trader_type or meta.get("trader_type"))
    formal_observation_schema_version = get_formal_rl_observation_schema_version(effective_trader_type)
    observation_profile_diag = _json_dict(_resolve_observation_profile(dict(meta)))
    env_family_diag = _json_dict(_resolve_env_family(dict(meta)))
    meta["observation_profile"] = str(
        observation_profile_diag.get("observation_profile") or formal_observation_schema_version
    )
    meta["observation_schema_version"] = str(
        observation_profile_diag.get("observation_schema_version")
        or meta.get("observation_profile")
        or formal_observation_schema_version
    )
    observation_schema_lifecycle = get_rl_observation_schema_lifecycle_for_trader(
        str(meta.get("observation_schema_version") or ""),
        trader_type=effective_trader_type,
    )
    meta["observation_schema_lifecycle"] = str(observation_schema_lifecycle.get("lifecycle") or "unknown")
    meta["observation_schema_history_only"] = bool(observation_schema_lifecycle.get("history_only"))
    meta["observation_selector_source"] = str(observation_profile_diag.get("selector_source") or "observation_profile")
    meta["observation_profile_alias_status"] = str(observation_profile_diag.get("profile_alias_status") or "exact")
    meta["observation_profile_expected_switches"] = _json_dict(observation_profile_diag.get("expected_switches"))
    meta["env_family"] = str(env_family_diag.get("env_family") or _SEAT_ENV_FAMILY_ID)
    meta["seat_symbol_count"] = _safe_int(env_family_diag.get("seat_symbol_count"), _DEFAULT_SEAT_SYMBOL_COUNT)
    action_space_family_diag = _resolve_action_space_family(
        dict(meta),
        env_family=str(meta.get("env_family") or _SEAT_ENV_FAMILY_ID),
    )
    meta["action_space_family"] = str(
        action_space_family_diag.get("action_space_family") or _LEGACY_ACTION_SPACE_FAMILY_ID
    )
    return observation_profile_diag


def _resolve_trader_rl_training_runtime_paths(meta: Mapping[str, object]) -> tuple[Path, Path, Path]:
    pm = get_path_manager()
    runtime_dir = Path(str(meta.get("runtime_dir") or pm.get_runtime_dir()))
    raw_root = pm.get_data_dir("raw")
    default_symbol_dir = raw_root / "stock" / "stock_daily" / "symbol"
    data_root = Path(str(meta.get("data_root") or default_symbol_dir))
    return runtime_dir, raw_root, _resolve_symbol_daily_dir(raw_or_symbol_dir=data_root)


def _resolve_default_training_as_of_date(meta: MutableMapping[str, object]) -> str:
    explicit = str(meta.get("as_of_date") or "").strip()
    if explicit:
        meta["as_of_date_source"] = "explicit"
        return explicit
    runtime_dir = Path(str(meta.get("runtime_dir") or get_path_manager().get_runtime_dir()))
    snapshot_root = runtime_dir / "stock_selection_history"
    latest_snapshot_date = ""
    try:
        for path in snapshot_root.glob("*_stock_selection_by_trader.json"):
            name = str(path.name)
            candidate = name[:10]
            if len(candidate) == 10 and candidate[4] == "-" and candidate[7] == "-":
                latest_snapshot_date = max(latest_snapshot_date, candidate)
    except OSError:
        latest_snapshot_date = ""
    if latest_snapshot_date:
        meta["as_of_date_source"] = "latest_stock_selection_history"
        meta["as_of_date_fallback_requested_date"] = date.today().isoformat()
        meta["as_of_date_fallback_snapshot_root"] = str(snapshot_root.as_posix())
        return latest_snapshot_date
    meta["as_of_date_source"] = "system_date_fallback"
    return date.today().isoformat()


def _initialize_fundamental_runtime(
    *,
    meta: MutableMapping[str, object],
    observation_profile_diag: Mapping[str, object],
    resolve_optional_fundamental_analyzer_fn: _OptionalFundamentalAnalyzerResolver,
) -> tuple[bool, bool, object | None, JsonDict | None, str | None, str]:
    enable_fundamental_requested = bool(
        _json_dict(observation_profile_diag.get("requested_switches")).get("enable_fundamental", False)
    )
    fundamental_config = meta.get("fundamental_config")
    fundamental_config = _json_dict(fundamental_config) if isinstance(fundamental_config, Mapping) else None
    (
        enable_fundamental,
        fundamental_analyzer,
        fundamental_disabled_reason,
        fundamental_resolution_mode,
    ) = resolve_optional_fundamental_analyzer_fn(
        enable_requested=bool(enable_fundamental_requested),
        fundamental_analyzer=None,
        fundamental_config=fundamental_config,
    )
    meta.setdefault(
        "fundamental",
        _build_fundamental_runtime_metadata(
            enabled_requested=bool(enable_fundamental_requested),
            enabled_effective=bool(enable_fundamental),
            disabled_reason=fundamental_disabled_reason,
            resolution_mode=fundamental_resolution_mode,
        ),
    )
    return (
        bool(enable_fundamental_requested),
        bool(enable_fundamental),
        fundamental_analyzer,
        fundamental_config,
        fundamental_disabled_reason,
        str(fundamental_resolution_mode),
    )


def _initialize_cyq_feature_runtime(
    *,
    meta: MutableMapping[str, object],
    observation_profile_diag: Mapping[str, object],
    init_cyq_feature_provider_fn: _FeatureProviderInitializer,
) -> tuple[bool, bool, object | None, str | None]:
    enable_cyq_features_requested = bool(
        _json_dict(observation_profile_diag.get("requested_switches")).get("enable_cyq_features", True)
    )
    enable_cyq_features, cyq_provider, cyq_disabled_reason = init_cyq_feature_provider_fn(
        enabled_requested=bool(enable_cyq_features_requested),
    )
    meta.setdefault(
        "cyq_features",
        {
            "enabled_requested": bool(enable_cyq_features_requested),
            "enabled_effective": bool(enable_cyq_features),
            "disabled_reason": cyq_disabled_reason,
            "coverage": {},
        },
    )
    return (
        bool(enable_cyq_features_requested),
        bool(enable_cyq_features),
        cyq_provider,
        cyq_disabled_reason,
    )


def _initialize_stock_behavior_feature_runtime(
    *,
    meta: MutableMapping[str, object],
    observation_profile_diag: Mapping[str, object],
    init_stock_behavior_feature_provider_fn: _FeatureProviderInitializer,
) -> tuple[bool, bool, object | None, str | None]:
    enable_stock_behavior_features_requested = bool(
        _json_dict(observation_profile_diag.get("requested_switches")).get("enable_stock_behavior_features", False)
    )
    (
        enable_stock_behavior_features,
        stock_behavior_provider,
        stock_behavior_disabled_reason,
    ) = init_stock_behavior_feature_provider_fn(
        enabled_requested=bool(enable_stock_behavior_features_requested),
    )
    meta.setdefault(
        "stock_behavior_features",
        {
            "enabled_requested": bool(enable_stock_behavior_features_requested),
            "enabled_effective": bool(enable_stock_behavior_features),
            "disabled_reason": stock_behavior_disabled_reason,
            "coverage": {},
        },
    )
    return (
        bool(enable_stock_behavior_features_requested),
        bool(enable_stock_behavior_features),
        stock_behavior_provider,
        stock_behavior_disabled_reason,
    )


def _initialize_reward_and_state_effective_metadata(
    *,
    meta: MutableMapping[str, object],
    seat_symbol_count: int,
    seat_target_position_buckets_eff: list[float],
    normalize_reward_mode_fn: _NormalizeRewardModeFn,
    safe_float_fn: _SafeFloatFn,
    normalize_preferred_holding_count_band_fn: _NormalizePreferredHoldingCountBandFn,
    reward_mode_uses_rate_only_fee_reward_fn: _RewardModeUsesRateOnlyFeeRewardFn,
    formal_risk_pressure_reward_scale_cap: float,
    formal_holding_count_penalty_coef_cap: float,
) -> RewardStateEffectiveMetadata:
    reward_mode_req = str(meta.get("reward_mode") or "").strip()
    reward_mode_eff = normalize_reward_mode_fn(reward_mode_req)
    turnover_penalty_coef_eff = max(0.0, safe_float_fn(meta.get("turnover_penalty_coef"), 0.0))
    invalid_action_penalty_eff = max(0.0, safe_float_fn(meta.get("invalid_action_penalty"), 0.0))
    preferred_holding_count_min_eff, preferred_holding_count_max_eff = normalize_preferred_holding_count_band_fn(
        seat_symbol_count=int(seat_symbol_count),
        preferred_min=meta.get("preferred_holding_count_min"),
        preferred_max=meta.get("preferred_holding_count_max"),
    )
    holding_count_penalty_coef_requested = max(0.0, safe_float_fn(meta.get("holding_count_penalty_coef"), 0.0))
    reward_shaping_guardrail_source = "unspecified"
    reward_shaping_guardrail_mode = ""
    for mode_key in ("run_mode", "schedule_mode", "mode"):
        mode_value = str(meta.get(mode_key) or "").strip()
        if mode_value:
            reward_shaping_guardrail_source = str(mode_key)
            reward_shaping_guardrail_mode = str(mode_value)
            break
    reward_shaping_guardrail_mode_low = str(reward_shaping_guardrail_mode).lower()
    risk_pressure_reward_scale_default = (
        float(formal_risk_pressure_reward_scale_cap)
        if reward_shaping_guardrail_mode_low == "formal"
        else 0.0
    )
    risk_pressure_reward_scale_requested = max(
        0.0,
        safe_float_fn(meta.get("risk_pressure_reward_scale"), risk_pressure_reward_scale_default),
    )
    risk_pressure_semantics_raw = str(meta.get("risk_pressure_semantics") or "").strip()
    risk_pressure_semantics_eff = "formal_trading_policy_v1"
    if preferred_holding_count_min_eff is None and preferred_holding_count_max_eff is None:
        holding_count_penalty_coef_eff = 0.0
        meta["holding_count_penalty_status"] = "inactive_missing_preferred_band"
    else:
        holding_count_penalty_coef_eff = float(holding_count_penalty_coef_requested)
        if reward_shaping_guardrail_mode_low == "formal":
            formal_holding_cap = max(
                0.0,
                safe_float_fn(
                    meta.get("formal_holding_count_penalty_coef_cap"),
                    float(formal_holding_count_penalty_coef_cap),
                ),
            )
            holding_count_penalty_coef_eff = float(
                min(float(holding_count_penalty_coef_requested), float(formal_holding_cap))
            )
            meta["formal_holding_count_penalty_coef_cap"] = float(formal_holding_cap)
            if holding_count_penalty_coef_requested > float(formal_holding_cap):
                meta["holding_count_penalty_status"] = "clamped_to_formal_cap"
            else:
                meta["holding_count_penalty_status"] = "formal_within_cap"
        else:
            meta["holding_count_penalty_status"] = "non_formal_requested"

    reward_shaping_guardrail_status = "inactive"
    reward_shaping_guardrail_reason = "non_formal_mode"
    risk_pressure_reward_scale_eff = float(risk_pressure_reward_scale_requested)
    if reward_shaping_guardrail_mode_low == "formal":
        formal_cap = max(
            0.0,
            safe_float_fn(
                meta.get("formal_risk_pressure_reward_scale_cap"),
                float(formal_risk_pressure_reward_scale_cap),
            ),
        )
        risk_pressure_reward_scale_eff = float(
            min(float(risk_pressure_reward_scale_requested), float(formal_cap))
        )
        meta["formal_risk_pressure_reward_scale_cap"] = float(formal_cap)
        if risk_pressure_reward_scale_requested > float(formal_cap):
            reward_shaping_guardrail_status = "clamped_to_formal_cap"
            reward_shaping_guardrail_reason = "formal_training_caps_runtime_reward_shaping"
        elif risk_pressure_reward_scale_requested > 0.0:
            reward_shaping_guardrail_status = "formal_within_cap"
            reward_shaping_guardrail_reason = "formal_training_allows_weak_runtime_reward_shaping_with_cap"
        else:
            reward_shaping_guardrail_status = "formal_zero_requested"
            reward_shaping_guardrail_reason = "formal_training_zero_requested_runtime_reward_shaping"

    state_std_req = str(meta.get("state_standardization_mode") or "window").strip()
    state_std_low = state_std_req.lower()
    if state_std_low in ("global", "scaler", "global_scaler", "legacy"):
        state_std_eff = "global"
    else:
        state_std_eff = "window"
        if state_std_low not in ("window", "rolling", "per_window"):
            meta.setdefault("state_standardization_mode_invalid_requested", state_std_req)

    meta["reward_mode"] = reward_mode_eff
    meta["turnover_penalty_coef"] = float(turnover_penalty_coef_eff)
    meta["invalid_action_penalty"] = float(invalid_action_penalty_eff)
    meta["preferred_holding_count_min"] = preferred_holding_count_min_eff
    meta["preferred_holding_count_max"] = preferred_holding_count_max_eff
    meta["holding_count_penalty_coef"] = float(holding_count_penalty_coef_eff)
    meta["holding_count_penalty_coef_requested"] = float(holding_count_penalty_coef_requested)
    meta["risk_pressure_reward_scale"] = float(risk_pressure_reward_scale_eff)
    meta["risk_pressure_reward_scale_requested"] = float(risk_pressure_reward_scale_requested)
    meta["risk_pressure_reward_scale_effective"] = float(risk_pressure_reward_scale_eff)
    meta["risk_pressure_semantics"] = str(risk_pressure_semantics_eff)
    meta["risk_pressure_semantics_requested"] = str(risk_pressure_semantics_raw or "formal_trading_policy_v1")
    meta["risk_pressure_semantics_effective"] = str(risk_pressure_semantics_eff)
    meta["reward_shaping_guardrail_status"] = str(reward_shaping_guardrail_status)
    meta["reward_shaping_guardrail_reason"] = str(reward_shaping_guardrail_reason)
    meta["reward_shaping_guardrail_mode_source"] = str(reward_shaping_guardrail_source)
    meta["reward_shaping_guardrail_mode_value"] = str(reward_shaping_guardrail_mode)
    meta["seat_target_position_buckets"] = [float(x) for x in seat_target_position_buckets_eff]
    meta["seat_target_bucket_count"] = int(len(seat_target_position_buckets_eff))
    meta["state_standardization_mode"] = state_std_eff

    meta["reward_mode_effective"] = str(reward_mode_eff)
    raw_reward_shaping_config = meta.get("reward_shaping_config")
    meta["reward_params_effective"] = {
        "turnover_penalty_coef": float(turnover_penalty_coef_eff),
        "invalid_action_penalty": float(invalid_action_penalty_eff),
        "preferred_holding_count_min": preferred_holding_count_min_eff,
        "preferred_holding_count_max": preferred_holding_count_max_eff,
        "holding_count_penalty_coef": float(holding_count_penalty_coef_eff),
        "risk_pressure_reward_scale": float(risk_pressure_reward_scale_eff),
        "risk_pressure_semantics": str(risk_pressure_semantics_eff),
        "fee_reward_model": (
            "broker_min5_v1" if reward_mode_uses_rate_only_fee_reward_fn(reward_mode_eff) else "disabled"
        ),
        "seat_target_position_buckets": [float(x) for x in seat_target_position_buckets_eff],
        "reward_shaping_config": (
            dict(raw_reward_shaping_config)
            if isinstance(raw_reward_shaping_config, Mapping)
            else {}
        ),
    }
    meta["state_standardization_mode_effective"] = str(state_std_eff)
    return {
        "reward_mode_eff": str(reward_mode_eff),
        "turnover_penalty_coef_eff": float(turnover_penalty_coef_eff),
        "invalid_action_penalty_eff": float(invalid_action_penalty_eff),
        "preferred_holding_count_min_eff": preferred_holding_count_min_eff,
        "preferred_holding_count_max_eff": preferred_holding_count_max_eff,
        "holding_count_penalty_coef_eff": float(holding_count_penalty_coef_eff),
        "risk_pressure_reward_scale_eff": float(risk_pressure_reward_scale_eff),
        "risk_pressure_semantics_eff": str(risk_pressure_semantics_eff),
        "state_std_eff": str(state_std_eff),
    }


def _build_nonnull_coverage_payload(
    *,
    symbol_map: Mapping[str, pd.DataFrame],
    column_ratio_keys: Mapping[str, str],
) -> JsonDict:
    total_rows = 0
    nonnull_counts = {str(column): 0 for column in column_ratio_keys}
    for df in list(symbol_map.values()):
        if not isinstance(df, pd.DataFrame) or df.empty:
            continue
        total_rows += int(len(df))
        for column in nonnull_counts:
            if column in df.columns:
                nonnull_counts[column] += int(df[column].notna().sum())
    payload: JsonDict = {"rows_total": int(total_rows)}
    for column, ratio_key in column_ratio_keys.items():
        payload[str(ratio_key)] = float(nonnull_counts[str(column)] / total_rows) if total_rows > 0 else 0.0
    return payload


def _attach_sector_features_to_fine_map(
    *,
    fine_map: dict[str, pd.DataFrame],
    sector_provider: _SectorFeatureProvider,
    as_of_date: str,
    meta: Mapping[str, object],
) -> dict[str, pd.DataFrame]:
    end_s = str(as_of_date or "").replace("-", "")
    if not (len(end_s) == 8 and end_s.isdigit()):
        sector_features = _json_dict(meta.get("sector_features"))
        sector_coverage = _json_dict(sector_features.get("coverage"))
        end_s = str(sector_coverage.get("range_end") or "")
    if not (len(end_s) == 8 and end_s.isdigit()):
        end_s = pd.Timestamp(max(df.index.max() for df in fine_map.values())).strftime("%Y%m%d")
    for sym, df in list(fine_map.items()):
        fine_map[sym] = sector_provider.attach_sector_features_to_stock_df(
            stock_df=df,
            con_code=str(sym),
            member_date=end_s,
        )
    return fine_map


def _attach_cyq_features_to_fine_map(
    *,
    fine_map: dict[str, pd.DataFrame],
    cyq_provider: _CyqFeatureProvider,
) -> dict[str, pd.DataFrame]:
    for sym, df in list(fine_map.items()):
        fine_map[sym] = cyq_provider.attach_cyq_features_to_stock_df(stock_df=df, symbol=str(sym))
    return fine_map


def _resolve_trader_rl_training_basic_params(
    *,
    meta: MutableMapping[str, object],
    trader_type: str,
    window_days: int | None,
    trigger_source: str | None,
) -> TraderTrainingBasicParams:
    window_size = _safe_int(meta.get("window_size"), 20)
    return {
        "tt": str(normalize_trader_type(trader_type)),
        "window": int(window_days) if window_days is not None else _safe_int(meta.get("window_days"), 80),
        "trigger": str(trigger_source or meta.get("trigger_source") or "manual"),
        "seed": _safe_int(meta.get("seed"), 42),
        "as_of_date": _resolve_default_training_as_of_date(meta),
        "max_broad": _safe_int(meta.get("max_broad_symbols"), 200),
        "max_fine": _safe_int(meta.get("max_fine_symbols"), 300),
        "stage1_steps": _safe_int(meta.get("stage1_timesteps"), 50_000),
        "stage2_steps": _safe_int(meta.get("stage2_timesteps"), 20_000),
        "window_size": int(window_size),
        "min_rows_required": _safe_int(meta.get("min_rows_required"), max(int(window_size) + 2, 30)),
        "eval_episodes": _safe_int(meta.get("eval_episodes"), 15),
        "initial_balance": _safe_float_with_default(meta.get("initial_balance"), 200000.0),
        "device": str(meta.get("device") or "cpu"),
    }


def _apply_observation_profile_effective_metadata(
    *,
    meta: MutableMapping[str, object],
    observation_profile_diag: Mapping[str, object],
    effective_switches: Mapping[str, bool],
    build_observation_profile_effective_id_fn: _BuildObservationProfileEffectiveIdFn,
    formal_observation_schema_version: str,
) -> None:
    observation_profile_status_parts: list[str] = []
    explicit_override_keys = _str_list(observation_profile_diag.get("explicit_override_keys"))
    if explicit_override_keys:
        observation_profile_status_parts.append("explicit_flag_override")
    requested_switches = {
        str(key): bool(value)
        for key, value in _json_dict(observation_profile_diag.get("requested_switches")).items()
    }
    ignored_compat_only_keys = _str_list(observation_profile_diag.get("ignored_compat_only_keys"))
    if ignored_compat_only_keys:
        observation_profile_status_parts.append("compat_only_override_ignored")
    effective_requested_switches = {
        key: bool(effective_switches.get(key, False))
        for key in requested_switches
    }
    if effective_requested_switches != requested_switches:
        observation_profile_status_parts.append("runtime_degraded")

    meta["observation_profile_effective_switches"] = dict(effective_switches)
    meta["observation_profile_effective"] = build_observation_profile_effective_id_fn(
        base_profile=str(meta.get("observation_profile") or formal_observation_schema_version),
        switches=dict(effective_switches),
    )
    meta["observation_profile_status"] = (
        "__and__".join(observation_profile_status_parts)
        if observation_profile_status_parts
        else "exact"
    )
    if explicit_override_keys:
        meta["observation_profile_override_keys"] = list(explicit_override_keys)
    else:
        meta.pop("observation_profile_override_keys", None)
    if ignored_compat_only_keys:
        meta["observation_profile_ignored_compat_only_keys"] = list(ignored_compat_only_keys)
    else:
        meta.pop("observation_profile_ignored_compat_only_keys", None)


def _build_algo_override_contract(
    *,
    trader_type: str,
    algo_name: str,
    overrides: Mapping[str, object] | None,
    allowed_keys: tuple[str, ...],
) -> AlgoOverrideContract:
    requested = dict(overrides or {})
    return {
        "trader_type": str(normalize_trader_type(trader_type)),
        "algo_name": str(algo_name or ""),
        "allowed_keys": list(allowed_keys),
        "requested_keys": sorted(str(k) for k in requested.keys()),
        "accepted_keys": [],
        "accepted_overrides": {},
        "rejected_overrides": {},
        "status": "no_overrides" if not requested else "pending",
    }


def _apply_algo_overrides(
    *,
    trader_type: str,
    algo_name: str,
    algo_cfg: Mapping[str, object],
    algo_overrides: Mapping[str, object] | None,
    algo_family_override: str,
    allowed_keys: tuple[str, ...],
    opportunistic_locked: bool = False,
) -> tuple[JsonDict, AlgoOverrideContract]:
    overrides: Mapping[str, object] = algo_overrides or {}
    out = dict(algo_cfg)
    override_contract = _build_algo_override_contract(
        trader_type=trader_type,
        algo_name=algo_name,
        overrides=overrides,
        allowed_keys=allowed_keys,
    )

    def _reject_override(key: str, *, reason: str, requested_value: object) -> None:
        override_contract["rejected_overrides"][str(key)] = {
            "requested_value": requested_value,
            "reason": str(reason),
        }

    for key, value in overrides.items():
        if str(key) not in allowed_keys:
            _reject_override(str(key), reason="not_in_formal_allowlist", requested_value=value)

    if bool(opportunistic_locked):
        _reject_override(
            "algo_family_override",
            reason="opportunistic_locked_to_ppo",
            requested_value=algo_family_override,
        )

    def _apply_float_override(
        key: str,
        *,
        min_exclusive: float | None = None,
        min_inclusive: float | None = None,
        max_exclusive: float | None = None,
        max_inclusive: float | None = None,
    ) -> None:
        raw = overrides.get(key)
        if raw is None:
            return
        if key not in allowed_keys:
            return
        if not isinstance(raw, str | int | float):
            _reject_override(key, reason="not_a_float", requested_value=raw)
            return
        try:
            val = float(raw)
        except (TypeError, ValueError, OverflowError):
            _reject_override(key, reason="not_a_float", requested_value=raw)
            return
        if min_exclusive is not None and not (val > float(min_exclusive)):
            _reject_override(key, reason=f"must_be_gt_{min_exclusive}", requested_value=raw)
            return
        if min_inclusive is not None and not (val >= float(min_inclusive)):
            _reject_override(key, reason=f"must_be_gte_{min_inclusive}", requested_value=raw)
            return
        if max_exclusive is not None and not (val < float(max_exclusive)):
            _reject_override(key, reason=f"must_be_lt_{max_exclusive}", requested_value=raw)
            return
        if max_inclusive is not None and not (val <= float(max_inclusive)):
            _reject_override(key, reason=f"must_be_lte_{max_inclusive}", requested_value=raw)
            return
        out[key] = float(val)
        override_contract["accepted_overrides"][str(key)] = float(val)
        override_contract["accepted_keys"].append(str(key))

    def _apply_int_override(
        key: str,
        *,
        min_inclusive: int | None = None,
        max_inclusive: int | None = None,
    ) -> None:
        raw = overrides.get(key)
        if raw is None:
            return
        if key not in allowed_keys:
            return
        if not isinstance(raw, str | int | float):
            _reject_override(key, reason="not_an_int", requested_value=raw)
            return
        try:
            val = int(raw)
        except (TypeError, ValueError, OverflowError):
            _reject_override(key, reason="not_an_int", requested_value=raw)
            return
        if min_inclusive is not None and val < int(min_inclusive):
            _reject_override(key, reason=f"must_be_gte_{min_inclusive}", requested_value=raw)
            return
        if max_inclusive is not None and val > int(max_inclusive):
            _reject_override(key, reason=f"must_be_lte_{max_inclusive}", requested_value=raw)
            return
        out[key] = int(val)
        override_contract["accepted_overrides"][str(key)] = int(val)
        override_contract["accepted_keys"].append(str(key))

    _apply_float_override("gamma", min_exclusive=0.0, max_exclusive=1.0)
    _apply_float_override("ent_coef", min_inclusive=0.0, max_inclusive=1.0)
    _apply_float_override("learning_rate", min_exclusive=0.0, max_inclusive=1.0)
    _apply_float_override("gae_lambda", min_exclusive=0.0, max_inclusive=1.0)
    _apply_float_override("vf_coef", min_inclusive=0.0, max_inclusive=10.0)
    _apply_float_override("max_grad_norm", min_exclusive=0.0, max_inclusive=10.0)
    if str(algo_name or "").upper() == "PPO":
        _apply_float_override("clip_range", min_exclusive=0.0, max_exclusive=1.0)
        _apply_int_override("n_epochs", min_inclusive=1, max_inclusive=128)
    elif "clip_range" in overrides:
        _reject_override("clip_range", reason="algo_not_supported", requested_value=overrides.get("clip_range"))
    elif "n_epochs" in overrides:
        _reject_override("n_epochs", reason="algo_not_supported", requested_value=overrides.get("n_epochs"))
    _apply_int_override("n_steps", min_inclusive=8, max_inclusive=8192)
    _apply_int_override("batch_size", min_inclusive=8, max_inclusive=8192)

    accepted_keys = sorted({str(x) for x in list(override_contract.get("accepted_keys") or []) if str(x)})
    override_contract["accepted_keys"] = accepted_keys
    if not overrides:
        override_contract["status"] = "no_overrides"
    elif accepted_keys and not (override_contract.get("rejected_overrides") or {}):
        override_contract["status"] = "all_accepted"
    elif accepted_keys:
        override_contract["status"] = "partially_rejected"
    else:
        override_contract["status"] = "all_rejected"
    override_contract["summary_line"] = (
        f"algo_overrides={override_contract['status']}"
        f"｜accepted={','.join(accepted_keys) if accepted_keys else '-'}"
        f"｜rejected={','.join(sorted((override_contract.get('rejected_overrides') or {}).keys())) if (override_contract.get('rejected_overrides') or {}) else '-'}"
    )
    return out, override_contract


def _build_model_compatibility_signature(
    *,
    trader_type: str,
    observation_contract: Mapping[str, object],
    action_space_identity: Mapping[str, object],
    algo_name: str,
    policy_arch: str = "MlpPolicy",
    buy_execution_projection_mode: str = "training_cash_only_v1",
    active_symbol_permutation_policy: str = "episode_static_v1",
) -> JsonDict:
    signature: JsonDict = {
        "trader_type": str(trader_type),
        "observation_schema_version": str(observation_contract.get("schema_version") or ""),
        "feature_set_id": str(observation_contract.get("feature_set_id") or ""),
        "observation_feature_count": _safe_int(observation_contract.get("feature_count"), 0),
        "env_family": str(observation_contract.get("env_family") or ""),
        "seat_symbol_count": _safe_int(observation_contract.get("seat_symbol_count"), 0),
        "action_space_family": str(action_space_identity.get("family") or ""),
        "action_space_version": str(action_space_identity.get("version") or ""),
        "action_space_projection_mode": str(action_space_identity.get("projection_mode") or ""),
        "policy_arch": str(policy_arch),
        "algo": str(algo_name or ""),
        "training_step_timing_semantics": str(RL_TRAINING_STEP_TIMING_SEMANTICS),
    }
    if str(buy_execution_projection_mode) != "training_cash_only_v1":
        signature["buy_execution_projection_mode"] = str(buy_execution_projection_mode)
    if str(active_symbol_permutation_policy) != "episode_static_v1":
        signature["active_symbol_permutation_policy"] = str(active_symbol_permutation_policy)
    return signature


def _normalize_env_family_id(raw: object) -> str:
    family = _safe_str(raw)
    if family in {_LEGACY_ENV_FAMILY_ID, _SEAT_ENV_FAMILY_ID}:
        return family
    return _SEAT_ENV_FAMILY_ID


def _build_vector_env_consistency_metadata(
    *,
    env_family: str,
    action_space_family: str,
) -> VectorEnvConsistencyMetadata:
    return {
        "observation_contract_check_passed": True,
        "action_space_contract_check_passed": True,
        "env_family": str(_normalize_env_family_id(env_family)),
        "action_space_family": str(action_space_family),
        "diagnostic_notes": [],
    }


def _update_observation_and_vector_env_consistency(
    *,
    meta: MutableMapping[str, object],
    env_consistency: Mapping[str, object],
    env_action_consistency: Mapping[str, object],
    env_family: str,
    action_space_family: str,
) -> None:
    raw_observation_runtime_consistency = meta.get("observation_runtime_consistency")
    observation_runtime_consistency: MutableMapping[str, object]
    if isinstance(raw_observation_runtime_consistency, MutableMapping):
        observation_runtime_consistency = raw_observation_runtime_consistency
    else:
        observation_runtime_consistency = {"status": "pending", "failure_reason": None, "entries": []}
        meta["observation_runtime_consistency"] = observation_runtime_consistency
    raw_entries = observation_runtime_consistency.get("entries")
    entries = raw_entries if isinstance(raw_entries, list) else []
    entries.append(dict(env_consistency))
    observation_runtime_consistency["entries"] = entries
    observation_runtime_consistency["status"] = "ok"
    raw_vector_env_consistency = meta.get("vector_env_consistency")
    vector_env_consistency: MutableMapping[str, object]
    if isinstance(raw_vector_env_consistency, MutableMapping):
        vector_env_consistency = raw_vector_env_consistency
    else:
        vector_env_consistency = dict(
            _build_vector_env_consistency_metadata(
                env_family=env_family,
                action_space_family=action_space_family,
            )
        )
        meta["vector_env_consistency"] = vector_env_consistency
    vector_env_consistency["observation_contract_check_passed"] = bool(
        vector_env_consistency.get("observation_contract_check_passed", True)
    ) and str(env_consistency.get("status") or "") == "ok"
    vector_env_consistency["action_space_contract_check_passed"] = bool(
        vector_env_consistency.get("action_space_contract_check_passed", True)
    ) and str(env_action_consistency.get("status") or "") == "ok"


def _build_warm_start_metadata(
    *,
    disabled_reason: str,
    obs_builder_id: str | None = None,
) -> WarmStartMetadata:
    """构建 warm_start 兼容留痕字段；不参与 incumbent 选择或模型加载。"""
    payload: WarmStartMetadata = {
        "enabled": False,
        "source": "none",
        "disabled_reason": str(disabled_reason),
    }
    if obs_builder_id is not None:
        payload["obs_builder_id"] = str(obs_builder_id)
    return payload


def _default_fine_selection_priority_ratio(trader_type: str) -> float:
    tt = normalize_trader_type(trader_type)
    if tt == "stable":
        return 0.45
    if tt == "trend":
        return 0.35
    if tt == "opportunistic":
        return 0.30
    if tt == "explorer":
        return 0.20
    return 0.35


def _default_fine_selection_min_ordered_count(trader_type: str, *, max_loaded: int) -> int:
    tt = normalize_trader_type(trader_type)
    if tt == "stable":
        return min(int(max_loaded), 96)
    if tt == "trend":
        return min(int(max_loaded), 80)
    if tt == "opportunistic":
        return min(int(max_loaded), 64)
    if tt == "explorer":
        return min(int(max_loaded), 48)
    return min(int(max_loaded), 64)


def _resolve_fine_selection_policy(
    *,
    trader_type: str,
    meta: Mapping[str, object],
    max_loaded: int,
) -> FineSelectionPolicy:
    raw_mode = str(meta.get("fine_selection_priority_mode") or "").strip().lower()
    allowed_modes = {
        "candidate_order_prefix_then_seeded_backfill",
        "seeded_shuffle_scan",
    }
    if raw_mode not in allowed_modes:
        raw_mode = "candidate_order_prefix_then_seeded_backfill"
    ratio_default = _default_fine_selection_priority_ratio(trader_type)
    raw_ratio = meta.get("fine_selection_priority_ratio")
    ratio = _safe_float_with_default(raw_ratio, ratio_default) if raw_ratio is not None else float(ratio_default)
    ratio = min(1.0, max(0.0, float(ratio)))
    min_count_default = _default_fine_selection_min_ordered_count(trader_type, max_loaded=int(max_loaded))
    min_ordered_count = max(0, _safe_int(meta.get("fine_selection_min_ordered_count"), int(min_count_default)))
    backfill_shuffle = bool(meta.get("fine_selection_backfill_shuffle", True))
    ordered_target = 0
    preserve_candidate_order = False
    if raw_mode == "candidate_order_prefix_then_seeded_backfill":
        preserve_candidate_order = True
        ordered_target = min(
            int(max_loaded),
            max(int(min_ordered_count), int(math.ceil(float(max_loaded) * float(ratio)))),
        )
    return {
        "mode": str(raw_mode),
        "preserve_candidate_order": bool(preserve_candidate_order),
        "priority_ratio": float(ratio),
        "min_ordered_count": int(min_ordered_count),
        "ordered_prefix_target": int(ordered_target),
        "backfill_shuffle": bool(backfill_shuffle),
        "max_loaded": int(max_loaded),
    }


def _build_trader_style_profile(
    *,
    trader_type: str,
    algo_cls: _AlgoLikeClass,
    algo_cfg_effective: Mapping[str, object],
    turnover_penalty_coef: float,
    continue_stage1_scale: float,
    continue_stage2_scale: float,
    buy_step_ratio: float,
    fine_selection_policy: Mapping[str, object],
) -> JsonDict:
    tt = normalize_trader_type(trader_type)
    style_goal = {
        "stable": "偏稳健，优先控制回撤与无效换手",
        "trend": "偏趋势，优先在更清晰的主线里持续持有",
        "opportunistic": "偏机会，优先前排高赔率弹性，逆风更快降风险",
        "explorer": "偏修复探索，优先结构修复确认，不鼓励宽池乱试与高位追涨",
    }.get(tt, "未定义")
    turnover_bias = "high"
    if float(turnover_penalty_coef) <= 0.00005:
        turnover_bias = "low"
    elif float(turnover_penalty_coef) <= 0.00012:
        turnover_bias = "medium"
    ent_coef = _safe_float_with_default(algo_cfg_effective.get("ent_coef"), 0.0)
    exploration_bias = "low"
    if ent_coef >= 0.03:
        exploration_bias = "high"
    elif ent_coef >= 0.01:
        exploration_bias = "medium"
    return {
        "facts_only": True,
        "trader_type": str(tt),
        "style_goal": str(style_goal),
        "algo_class": str(getattr(algo_cls, "__name__", "unknown")),
        "algo_cfg_effective": dict(algo_cfg_effective),
        "turnover_penalty_coef": float(turnover_penalty_coef),
        "turnover_bias": str(turnover_bias),
        "exploration_bias": str(exploration_bias),
        "buy_step_ratio": float(buy_step_ratio),
        "continue_stage1_scale": float(continue_stage1_scale),
        "continue_stage2_scale": float(continue_stage2_scale),
        "stage1_pool_strategy": "broad_universe_shared",
        "stage2_pool_strategy": str(fine_selection_policy.get("mode") or ""),
        "stage2_preserve_candidate_order": bool(fine_selection_policy.get("preserve_candidate_order")),
        "stage2_priority_ratio": _safe_float_with_default(fine_selection_policy.get("priority_ratio"), 0.0),
        "stage2_min_ordered_count": _safe_int(fine_selection_policy.get("min_ordered_count"), 0),
        "stage2_backfill_shuffle": bool(fine_selection_policy.get("backfill_shuffle")),
    }


def _build_optimization_summary_line(
    *,
    lane: str,
    pack_id: str,
    compare_baseline_run_id: str | None,
    compare_baseline_artifact_id: str | None,
) -> str:
    label = str(_OPTIMIZATION_LANE_LABELS.get(str(lane), "基线续训"))
    parts = [f"优化类型={label}", f"优化包={str(pack_id)}"]
    baseline_run_id = _safe_str(compare_baseline_run_id)
    baseline_artifact_id = _safe_str(compare_baseline_artifact_id)
    if baseline_run_id:
        parts.append(f"对照基线={baseline_run_id}")
    elif baseline_artifact_id:
        parts.append(f"对照基线工件={baseline_artifact_id}")
    else:
        parts.append("对照基线=无 incumbent（首轮冷启动）")
    return "｜".join(parts)


def _build_selection_reuse_summary_line(
    *,
    selection_reuse_run_id: str | None,
    selection_reuse_required: bool,
) -> str:
    run_id = _safe_str(selection_reuse_run_id)
    if run_id:
        return f"选股池=复用 run_id={run_id}"
    if selection_reuse_required:
        return "选股池=要求复用，但未提供 run_id"
    return "选股池=独立采样"


def _resolve_optimization_context(
    *,
    meta: Mapping[str, object],
    trader_type: str,
    as_of_date: str | None,
    incumbent_candidate: Mapping[str, object] | None,
    incumbent_source: str,
) -> JsonDict:
    lane = _normalize_optimization_lane(meta.get("optimization_lane"))
    pack_id = _safe_str(meta.get("optimization_pack_id")) or f"{lane}__{str(trader_type)}__{str(as_of_date or 'unknown')}"
    explicit_baseline_run_id = _safe_str(meta.get("compare_baseline_run_id"))
    explicit_baseline_artifact_id = _safe_str(meta.get("compare_baseline_artifact_id"))
    baseline_manifest_path = _safe_str(meta.get("compare_baseline_manifest_path"))
    explicit_baseline_as_of_date = _safe_str(meta.get("compare_baseline_as_of_date"))
    explicit_baseline_source = _safe_str(meta.get("compare_baseline_source"))
    selection_reuse_run_id = _safe_str(meta.get("selection_reuse_run_id"))
    selection_reuse_required = bool(meta.get("selection_reuse_required"))
    baseline_as_of_date = ""
    baseline_source = "none"
    baseline_run_id = explicit_baseline_run_id
    baseline_artifact_id = explicit_baseline_artifact_id
    if baseline_run_id or baseline_artifact_id:
        baseline_source = explicit_baseline_source or "explicit_metadata"
        if (
            selection_reuse_required
            and selection_reuse_run_id
            and baseline_run_id
            and selection_reuse_run_id == baseline_run_id
        ):
            baseline_source = "selection_reuse_control"
        if not baseline_manifest_path and baseline_run_id:
            baseline_manifest_path = _resolve_selection_reuse_manifest_path(meta, baseline_run_id=baseline_run_id)
        if not baseline_manifest_path and baseline_run_id:
            baseline_manifest_path = _resolve_training_run_manifest_path_from_run_id(baseline_run_id)
        baseline_as_of_date = explicit_baseline_as_of_date
        if not baseline_as_of_date:
            baseline_manifest = _read_json_dict(Path(baseline_manifest_path)) if baseline_manifest_path else None
            baseline_as_of_date = _safe_str((baseline_manifest or {}).get("as_of_date"))
    else:
        incumbent = dict(incumbent_candidate) if isinstance(incumbent_candidate, Mapping) else {}
        baseline_artifact_id = _safe_str(incumbent.get("artifact_id"))
        baseline_manifest_path = _safe_str(incumbent.get("manifest_path"))
        incumbent_manifest = _read_json_dict(Path(baseline_manifest_path)) if baseline_manifest_path else None
        baseline_run_id = _safe_str((incumbent_manifest or {}).get("run_id"))
        baseline_as_of_date = _safe_str((incumbent_manifest or {}).get("as_of_date"))
        baseline_source = str(incumbent_source or "none")
    baseline_run_id, baseline_as_of_date = _resolve_baseline_identity_from_manifest(
        baseline_manifest_path=baseline_manifest_path,
        baseline_run_id=baseline_run_id,
        baseline_as_of_date=baseline_as_of_date,
    )
    summary_line = _build_optimization_summary_line(
        lane=str(lane),
        pack_id=str(pack_id),
        compare_baseline_run_id=(baseline_run_id or None),
        compare_baseline_artifact_id=(baseline_artifact_id or None),
    )
    selection_reuse_summary_line = _safe_str(meta.get("selection_reuse_summary_line")) or _build_selection_reuse_summary_line(
        selection_reuse_run_id=(selection_reuse_run_id or None),
        selection_reuse_required=bool(selection_reuse_required),
    )
    training_release_lane = _safe_str(meta.get("training_release_lane")).lower()
    out = {
        "facts_only": True,
        "optimization_lane": str(lane),
        "optimization_lane_label": str(_OPTIMIZATION_LANE_LABELS.get(str(lane), "基线续训")),
        "optimization_pack_id": str(pack_id),
        "compare_baseline_run_id": (str(baseline_run_id) if baseline_run_id else None),
        "compare_baseline_artifact_id": (str(baseline_artifact_id) if baseline_artifact_id else None),
        "compare_baseline_manifest_path": (str(baseline_manifest_path) if baseline_manifest_path else None),
        "compare_baseline_as_of_date": (str(baseline_as_of_date) if baseline_as_of_date else None),
        "compare_baseline_source": str(baseline_source or "none"),
        "optimization_summary_line": str(summary_line),
        "selection_reuse_run_id": (str(selection_reuse_run_id) if selection_reuse_run_id else None),
        "selection_reuse_required": bool(selection_reuse_required),
        "selection_reuse_summary_line": str(selection_reuse_summary_line),
    }
    if training_release_lane:
        out["training_release_lane"] = str(training_release_lane)
        out["scratch_challenger_cycle_id"] = _safe_str(meta.get("scratch_challenger_cycle_id"))
        out["scratch_challenger_schedule_mode"] = _safe_str(meta.get("scratch_challenger_schedule_mode"))
        out["scratch_challenger_expected_container"] = _safe_str(meta.get("scratch_challenger_expected_container"))
        out["scratch_challenger_replace_gate_version"] = (
            _safe_str(meta.get("scratch_challenger_replace_gate_version")) or "unified_champion_replace_gate_v1"
        )
        out["scratch_challenger_parent_incumbent_artifact_id"] = str(baseline_artifact_id or "")
        out["scratch_challenger_parent_incumbent_run_id"] = str(baseline_run_id or "")
    return out


def _remove_optimization_context_compare_baseline(
    optimization_context: Mapping[str, object],
    *,
    reason: str,
) -> JsonDict:
    out = dict(optimization_context)
    out["compare_baseline_run_id"] = None
    out["compare_baseline_artifact_id"] = None
    out["compare_baseline_manifest_path"] = None
    out["compare_baseline_as_of_date"] = None
    out["compare_baseline_source"] = "none"
    out["compare_baseline_excluded_reason"] = str(reason)
    out["optimization_summary_line"] = _build_optimization_summary_line(
        lane=str(out.get("optimization_lane") or "baseline"),
        pack_id=str(out.get("optimization_pack_id") or ""),
        compare_baseline_run_id=None,
        compare_baseline_artifact_id=None,
    )
    training_release_lane = _safe_str(out.get("training_release_lane")).lower()
    if training_release_lane:
        out["scratch_challenger_parent_incumbent_artifact_id"] = ""
        out["scratch_challenger_parent_incumbent_run_id"] = ""
    return out


def _apply_optimization_context_metadata(
    target: MutableMapping[str, object],
    optimization_context: Mapping[str, object],
) -> MutableMapping[str, object]:
    target["optimization_context"] = dict(optimization_context)
    target["optimization_lane"] = str(optimization_context.get("optimization_lane") or "baseline")
    target["optimization_pack_id"] = str(optimization_context.get("optimization_pack_id") or "")
    target["compare_baseline_run_id"] = str(optimization_context.get("compare_baseline_run_id") or "")
    target["compare_baseline_artifact_id"] = str(optimization_context.get("compare_baseline_artifact_id") or "")
    target["compare_baseline_manifest_path"] = str(optimization_context.get("compare_baseline_manifest_path") or "")
    target["compare_baseline_as_of_date"] = str(optimization_context.get("compare_baseline_as_of_date") or "")
    target["compare_baseline_source"] = str(optimization_context.get("compare_baseline_source") or "none")
    target["optimization_summary_line"] = str(optimization_context.get("optimization_summary_line") or "")
    target["selection_reuse_run_id"] = optimization_context.get("selection_reuse_run_id")
    target["selection_reuse_required"] = bool(optimization_context.get("selection_reuse_required"))
    target["selection_reuse_summary_line"] = str(optimization_context.get("selection_reuse_summary_line") or "")
    training_release_lane = _safe_str(optimization_context.get("training_release_lane")).lower()
    if training_release_lane:
        target["training_release_lane"] = str(training_release_lane)
        for field in _TRAINING_RELEASE_CONTEXT_FIELDS[1:]:
            target[field] = str(optimization_context.get(field) or "")
    return target


def _extract_evaluation_alignment_metadata(
    challenger_compare_summary: Mapping[str, object],
) -> EvaluationAlignmentMetadata:
    raw_policy_raw_compare = challenger_compare_summary.get("policy_raw_compare")
    raw_evaluation_alignment_review = challenger_compare_summary.get("evaluation_alignment_review")
    return {
        "evaluation_engine_family": str(challenger_compare_summary.get("evaluation_engine_family") or ""),
        "production_reference_engine_family": str(
            challenger_compare_summary.get("production_reference_engine_family") or ""
        ),
        "policy_raw_compare": (
            dict(raw_policy_raw_compare) if isinstance(raw_policy_raw_compare, dict) else {}
        ),
        "evaluation_alignment_review": (
            dict(raw_evaluation_alignment_review)
            if isinstance(raw_evaluation_alignment_review, dict)
            else {}
        ),
    }


def _apply_completed_manifest_metadata(
    *,
    manifest_metadata: MutableMapping[str, object],
    runtime_metadata: MutableMapping[str, object],
    learned_fields_artifact_path: Path,
    learning_fields_shadow_summary: Mapping[str, object],
    training_mode: str,
    parent_artifact_id: str | None,
    parent_trader_type: str | None,
    incumbent_artifact_id_before_run: str | None,
    optimization_context: Mapping[str, object],
    compatibility_signature: Mapping[str, object],
    challenger_compare_summary: Mapping[str, object],
    challenger_compare_score: float,
    promotion_decision: Mapping[str, object],
    bootstrap_incumbent_decision: Mapping[str, object],
    disable_incumbent_resolution: bool,
) -> tuple[MutableMapping[str, object], MutableMapping[str, object]]:
    """集中应用完成态 manifest metadata 镜像字段；不改变字段名或训练语义。"""
    manifest_metadata["learned_fields_artifact_path"] = str(learned_fields_artifact_path.as_posix())
    manifest_metadata["learning_fields_shadow"] = dict(learning_fields_shadow_summary or {})
    observation_runtime_consistency = manifest_metadata.get("observation_runtime_consistency")
    if isinstance(observation_runtime_consistency, MutableMapping):
        observation_runtime_consistency["status"] = "ok"
        observation_runtime_consistency["failure_reason"] = None
    manifest_metadata["training_mode"] = str(training_mode)
    manifest_metadata["parent_artifact_id"] = str(parent_artifact_id or "")
    manifest_metadata["parent_trader_type"] = str(parent_trader_type or "")
    manifest_metadata["incumbent_artifact_id_before_run"] = str(incumbent_artifact_id_before_run or "")
    _apply_optimization_context_metadata(manifest_metadata, optimization_context)
    manifest_metadata["model_compatibility_signature"] = dict(compatibility_signature)
    manifest_metadata["compare_summary"] = dict(challenger_compare_summary)
    manifest_metadata["compare_score"] = float(challenger_compare_score)
    evaluation_alignment = _extract_evaluation_alignment_metadata(challenger_compare_summary)
    manifest_metadata.update(evaluation_alignment)
    manifest_metadata["promotion_decision"] = dict(promotion_decision)
    manifest_metadata["bootstrap_incumbent_decision"] = dict(bootstrap_incumbent_decision)
    manifest_metadata["disable_incumbent_resolution"] = bool(disable_incumbent_resolution)

    _apply_optimization_context_metadata(runtime_metadata, optimization_context)
    runtime_metadata["compare_summary"] = dict(challenger_compare_summary)
    runtime_metadata["compare_score"] = float(challenger_compare_score)
    runtime_metadata.update(evaluation_alignment)
    runtime_metadata["promotion_decision"] = dict(promotion_decision)
    runtime_metadata["bootstrap_incumbent_decision"] = dict(bootstrap_incumbent_decision)
    runtime_metadata["disable_incumbent_resolution"] = bool(disable_incumbent_resolution)
    return manifest_metadata, runtime_metadata


def _apply_completed_vector_runtime_timing_metadata(
    *,
    runtime_timing: MutableMapping[str, object],
    runtime_metadata: MutableMapping[str, object],
    stage1_actual_steps: int,
    stage2_actual_steps: int,
) -> None:
    raw_vector_timing = runtime_timing.get("vector_env")
    vector_timing: MutableMapping[str, object]
    if isinstance(raw_vector_timing, MutableMapping):
        vector_timing = raw_vector_timing
    else:
        vector_timing = {}
        runtime_timing["vector_env"] = vector_timing
    total_learn_sec = _safe_float_with_default(vector_timing.get("learn_wall_time_sec"), 0.0)
    total_learn_steps = int(stage1_actual_steps) + int(stage2_actual_steps)
    vector_timing["baseline_compare_run_id"] = str(runtime_metadata.get("compare_baseline_run_id") or "")
    vector_timing["steps_per_sec"] = float(total_learn_steps) / float(total_learn_sec) if total_learn_sec > 0.0 else None
    runtime_metadata["runtime_timing"] = runtime_timing


def _build_completed_manifest_stages(
    *,
    stage1_steps: int,
    stage2_steps: int,
    stage1_budget_steps: int | None = None,
    stage2_budget_steps: int | None = None,
    broad_stats: Mapping[str, object],
    fine_stats: Mapping[str, object],
    model_key: str,
    artifact_id: str,
) -> JsonDict:
    return {
        "stage1": {
            "timesteps": int(stage1_steps),
            "timesteps_budget": int(stage1_budget_steps if stage1_budget_steps is not None else stage1_steps),
            "broad_stats": dict(broad_stats),
        },
        "stage2": {
            "timesteps": int(stage2_steps),
            "timesteps_budget": int(stage2_budget_steps if stage2_budget_steps is not None else stage2_steps),
            "fine_stats": dict(fine_stats),
        },
        "artifact": {"model_key": model_key, "artifact_id": str(artifact_id)},
    }


def _build_completed_manifest_metrics(
    *,
    eval_metrics: Mapping[str, object],
    quality_gate_payload: Mapping[str, object],
    evidence_gate: Mapping[str, object],
    challenger_compare_summary: Mapping[str, object],
    challenger_compare_score: float,
    incumbent_candidate: Mapping[str, object] | None,
    optimization_context: Mapping[str, object],
    promotion_decision: Mapping[str, object],
) -> JsonDict:
    return {
        "eval": dict(eval_metrics),
        "quality_gate": dict(quality_gate_payload),
        # Facts-only: used for promotion evidence / interpretation; does not affect training itself.
        "evidence_gate": dict(evidence_gate),
        "compare": {
            "challenger_summary": dict(challenger_compare_summary),
            "challenger_score": float(challenger_compare_score),
            "incumbent_candidate": dict(incumbent_candidate) if isinstance(incumbent_candidate, Mapping) else None,
            "optimization_context": dict(optimization_context),
            "promotion_decision": dict(promotion_decision),
        },
    }


def _build_completed_training_history_entry(
    *,
    finished_at_utc: str | None,
    trader_type: str,
    window_days: int,
    as_of_date: str,
    run_id: str,
    run_dir: Path,
    manifest_path: Path,
    artifact_id: str,
    eval_metrics: Mapping[str, object],
    promotion_decision: Mapping[str, object],
    selection_fact: Mapping[str, object],
    metadata: Mapping[str, object],
) -> JsonDict:
    return {
        "timestamp": finished_at_utc,
        "status": "completed",
        "trainer": "trader_rl_runtime",
        "trader_type": trader_type,
        "window_days": int(window_days),
        "as_of_date": as_of_date,
        "run_id": run_id,
        "run_dir": str(run_dir.as_posix()),
        "manifest_path": str(manifest_path.as_posix()),
        "artifact_id": str(artifact_id),
        "metrics": {"eval": dict(eval_metrics), "compare": {"promotion_decision": dict(promotion_decision)}},
        "selection": dict(selection_fact),
        "metadata": dict(metadata),
    }


def _build_completed_training_result_payload(
    *,
    run_id: str,
    trader_type: str,
    artifact_id: str,
    manifest_path: Path,
    history_path: Path,
    eval_metrics: Mapping[str, object],
    evidence_gate: Mapping[str, object],
    promotion_decision: Mapping[str, object],
    bootstrap_incumbent_decision: Mapping[str, object],
) -> JsonDict:
    return {
        "success": True,
        "run_id": run_id,
        "trader_type": trader_type,
        "artifact_id": str(artifact_id),
        "manifest_path": str(manifest_path.as_posix()),
        "history_path": str(history_path.as_posix()),
        "metrics": {"eval": dict(eval_metrics)},
        "evidence_gate": dict(evidence_gate),
        "promotion_decision": dict(promotion_decision),
        "bootstrap_incumbent_decision": dict(bootstrap_incumbent_decision),
    }


def _build_artifact_save_metadata_payload(
    *,
    trainer: str,
    trader_type: str,
    run_id: str,
    as_of_date: str,
    window_days: int,
    seed: int,
    stage: str,
    algo: str,
    algo_cfg: Mapping[str, object],
    broad_stats: Mapping[str, object],
    fine_stats: Mapping[str, object],
    manifest_path: Path,
    training_mode: str,
    parent_artifact_id: str | None,
    parent_trader_type: str | None,
    incumbent_artifact_id_before_run: str | None,
    optimization_context: Mapping[str, object],
    compatibility_signature: Mapping[str, object],
    shadow_reset_policy: Mapping[str, object],
    training_budget_effective: Mapping[str, object],
    curriculum_window_plan: Mapping[str, object],
    challenger_compare_summary: Mapping[str, object],
    challenger_compare_score: float,
    compare_score_formula: Mapping[str, object],
    promotion_decision: Mapping[str, object],
    quality_gate: Mapping[str, object],
    evidence_gate: Mapping[str, object],
    warm_start: Mapping[str, object],
    disable_incumbent_resolution: bool,
) -> JsonDict:
    evaluation_alignment = _extract_evaluation_alignment_metadata(challenger_compare_summary)
    payload = {
        "trainer": str(trainer),
        "trader_type": str(trader_type),
        "run_id": str(run_id),
        "as_of_date": str(as_of_date),
        "window_days": int(window_days),
        "seed": int(seed),
        "stage": str(stage),
        "algo": str(algo),
        "algo_cfg": dict(algo_cfg),
        "broad_stats": dict(broad_stats),
        "fine_stats": dict(fine_stats),
        "manifest_path": str(manifest_path.as_posix()),
        "training_mode": str(training_mode),
        "parent_artifact_id": str(parent_artifact_id or ""),
        "parent_trader_type": str(parent_trader_type or ""),
        "incumbent_artifact_id_before_run": str(incumbent_artifact_id_before_run or ""),
        "optimization_context": dict(optimization_context),
        "optimization_lane": str(optimization_context.get("optimization_lane") or "baseline"),
        "optimization_pack_id": str(optimization_context.get("optimization_pack_id") or ""),
        "compare_baseline_run_id": str(optimization_context.get("compare_baseline_run_id") or ""),
        "compare_baseline_artifact_id": str(optimization_context.get("compare_baseline_artifact_id") or ""),
        "compare_baseline_source": str(optimization_context.get("compare_baseline_source") or "none"),
        "optimization_summary_line": str(optimization_context.get("optimization_summary_line") or ""),
        "selection_reuse_run_id": optimization_context.get("selection_reuse_run_id"),
        "selection_reuse_required": bool(optimization_context.get("selection_reuse_required")),
        "selection_reuse_summary_line": str(optimization_context.get("selection_reuse_summary_line") or ""),
        "model_compatibility_signature": dict(compatibility_signature),
        "shadow_reset_policy": dict(shadow_reset_policy),
        "training_budget_effective": dict(training_budget_effective),
        "curriculum_window_plan": dict(curriculum_window_plan),
        "compare_summary": dict(challenger_compare_summary),
        "compare_score": float(challenger_compare_score),
        "evaluation_engine_family": evaluation_alignment["evaluation_engine_family"],
        "production_reference_engine_family": evaluation_alignment["production_reference_engine_family"],
        "policy_raw_compare": evaluation_alignment["policy_raw_compare"],
        "evaluation_alignment_review": evaluation_alignment["evaluation_alignment_review"],
        "compare_score_formula": dict(compare_score_formula),
        "promotion_decision": dict(promotion_decision),
        "quality_gate": dict(quality_gate),
        "evidence_gate": dict(evidence_gate),
        "warm_start": dict(warm_start),
        "disable_incumbent_resolution": bool(disable_incumbent_resolution),
    }
    training_release_lane = _safe_str(optimization_context.get("training_release_lane")).lower()
    if training_release_lane:
        payload["training_release_lane"] = str(training_release_lane)
        for field in _TRAINING_RELEASE_CONTEXT_FIELDS[1:]:
            payload[field] = str(optimization_context.get(field) or "")
    return payload


def _build_run_receipt_start_payload(
    *,
    run_id: str,
    trader_type: str,
    as_of_date: str,
    window_days: int,
    seed: int,
    device: str,
    metadata: Mapping[str, object],
    disable_dynamic_risk_scaling: bool,
    stage1_steps: int,
    stage2_steps: int,
    eval_episodes: int,
    enable_fundamental_requested: bool,
    enable_fundamental_effective: bool,
    enable_market_env_features_requested: bool,
    enable_market_env_features_effective: bool,
    enable_market_env_probe_features_requested: bool,
    enable_market_env_probe_features_effective: bool,
    vector_env_config: Mapping[str, object],
    progress_path: Path,
    manifest_path: Path,
    enable_market_env_raw_facts_requested: bool = False,
    enable_market_env_raw_facts_effective: bool = False,
    enable_market_env_raw_breadth_requested: bool = False,
    enable_market_env_raw_breadth_effective: bool = False,
) -> JsonDict:
    return {
        "run_id": str(run_id),
        "trader_type": str(trader_type),
        "as_of_date": str(as_of_date),
        "window_days": int(window_days),
        "seed": int(seed),
        "device": str(device),
        "observation_profile": str(metadata.get("observation_profile") or ""),
        "observation_profile_effective": str(metadata.get("observation_profile_effective") or ""),
        "observation_profile_status": str(metadata.get("observation_profile_status") or ""),
        "disable_dynamic_risk_scaling": bool(disable_dynamic_risk_scaling),
        "stage1_timesteps": int(stage1_steps),
        "stage2_timesteps": int(stage2_steps),
        "eval_episodes": int(eval_episodes),
        "enable_fundamental_requested": bool(enable_fundamental_requested),
        "enable_fundamental_effective": bool(enable_fundamental_effective),
        "enable_market_env_features_requested": bool(enable_market_env_features_requested),
        "enable_market_env_features_effective": bool(enable_market_env_features_effective),
        "enable_market_env_probe_features_requested": bool(enable_market_env_probe_features_requested),
        "enable_market_env_probe_features_effective": bool(enable_market_env_probe_features_effective),
        "enable_market_env_raw_facts_requested": bool(enable_market_env_raw_facts_requested),
        "enable_market_env_raw_facts_effective": bool(enable_market_env_raw_facts_effective),
        "enable_market_env_raw_breadth_requested": bool(enable_market_env_raw_breadth_requested),
        "enable_market_env_raw_breadth_effective": bool(enable_market_env_raw_breadth_effective),
        "vector_env": dict(vector_env_config),
        "progress_path": str(progress_path.as_posix()),
        "manifest_path": str(manifest_path.as_posix()),
    }


def _build_initial_progress_payload(
    *,
    started_at_utc: str,
    progress_path: Path,
    manifest_path: Path,
    stage1_steps: int,
    stage2_steps: int,
    eval_episodes: int,
) -> JsonDict:
    return {
        "status": "running",
        "stage": "init",
        "started_at_utc": str(started_at_utc),
        "progress_path": str(progress_path.as_posix()),
        "manifest_path": str(manifest_path.as_posix()),
        "stages": {
            "stage1": {"timesteps_total": int(stage1_steps), "timesteps_done": 0},
            "stage2": {"timesteps_total": int(stage2_steps), "timesteps_done": 0},
            "eval": {"episodes_total": int(eval_episodes), "episodes_done": 0},
        },
    }


def _build_training_progress_reset_payload(
    *,
    updated_at_utc: str,
    training_mode: str,
    stage1_steps: int,
    stage2_steps: int,
    eval_episodes: int,
) -> JsonDict:
    overall_total = int(stage1_steps) + int(stage2_steps)
    return {
        "status": "running",
        "stage": "init",
        "updated_at_utc": str(updated_at_utc),
        "training_mode": str(training_mode),
        "overall": {
            "timesteps_total": int(overall_total),
            "timesteps_done": 0,
            "percent": 0.0,
        },
        "stages": {
            "stage1": {"timesteps_total": int(stage1_steps), "timesteps_done": 0},
            "stage2": {"timesteps_total": int(stage2_steps), "timesteps_done": 0},
            "eval": {"episodes_total": int(eval_episodes), "episodes_done": 0},
        },
    }


def _build_run_receipt_finish_payload(
    *,
    run_id: str,
    trader_type: str,
    started_at_utc: str,
    finished_at_utc: str | None,
    duration_sec: int | None,
    manifest_path: Path,
    artifact_id: str,
    quality_gate_passed: bool,
    evidence_gate: Mapping[str, object],
    eval_metrics: Mapping[str, object],
    promotion_decision: Mapping[str, object],
    bootstrap_incumbent_decision: Mapping[str, object],
    progress_path: Path,
) -> JsonDict:
    return {
        "run_id": str(run_id),
        "trader_type": str(trader_type),
        "status": "completed",
        "started_at_utc": str(started_at_utc),
        "finished_at_utc": finished_at_utc,
        "duration_sec": duration_sec,
        "manifest_path": str(manifest_path.as_posix()),
        "artifact_id": str(artifact_id),
        "quality_gate_passed": bool(quality_gate_passed),
        "evidence_gate": dict(evidence_gate),
        "eval": dict(eval_metrics or {}),
        "promotion_decision": dict(promotion_decision),
        "bootstrap_incumbent_decision": dict(bootstrap_incumbent_decision),
        "progress_path": str(progress_path.as_posix()),
    }


def _build_training_progress_finish_payload(
    *,
    started_at_utc: str,
    finished_at_utc: str | None,
    duration_sec: int | None,
    stage1_steps: int,
    stage2_steps: int,
    eval_episodes: int,
    artifact_id: str,
    quality_gate_passed: bool,
    evidence_gate: Mapping[str, object],
    promotion_decision: Mapping[str, object],
    bootstrap_incumbent_decision: Mapping[str, object],
) -> JsonDict:
    overall_total = int(stage1_steps) + int(stage2_steps)
    return {
        "status": "finished",
        "stage": "completed",
        "started_at_utc": str(started_at_utc),
        "finished_at_utc": finished_at_utc,
        "duration_sec": duration_sec,
        "overall": {
            "timesteps_total": int(overall_total),
            "timesteps_done": int(overall_total),
            "percent": 100.0,
        },
        "stage_progress": {
            "timesteps_total": int(overall_total),
            "timesteps_done": int(overall_total),
            "percent": 100.0,
            "eta_sec": 0,
        },
        "stages": {
            "stage1": {"timesteps_total": int(stage1_steps), "timesteps_done": int(stage1_steps)},
            "stage2": {"timesteps_total": int(stage2_steps), "timesteps_done": int(stage2_steps)},
            "eval": {"episodes_total": int(eval_episodes), "episodes_done": int(eval_episodes)},
        },
        "artifact_id": str(artifact_id),
        "quality_gate_passed": bool(quality_gate_passed),
        "evidence_gate": dict(evidence_gate),
        "promotion_decision": dict(promotion_decision),
        "bootstrap_incumbent_decision": dict(bootstrap_incumbent_decision),
    }


def _build_run_receipt_exception_payload(
    *,
    run_id: str,
    trader_type: str,
    started_at_utc: str,
    finished_at_utc: str | None,
    duration_sec: int | None,
    error: str,
    manifest_path: Path,
    progress_path: Path,
) -> JsonDict:
    return {
        "run_id": str(run_id),
        "trader_type": str(trader_type),
        "status": "failed",
        "started_at_utc": str(started_at_utc),
        "finished_at_utc": finished_at_utc,
        "duration_sec": duration_sec,
        "error": str(error),
        "manifest_path": str(manifest_path.as_posix()),
        "progress_path": str(progress_path.as_posix()),
    }


def _build_training_progress_exception_payload(
    *,
    started_at_utc: str,
    finished_at_utc: str | None,
    duration_sec: int | None,
    stage1_steps: int,
    stage2_steps: int,
    error: str,
) -> JsonDict:
    overall_total = int(stage1_steps) + int(stage2_steps)
    return {
        "status": "failed",
        "stage": "exception",
        "started_at_utc": str(started_at_utc),
        "finished_at_utc": finished_at_utc,
        "duration_sec": duration_sec,
        "overall": {
            "timesteps_total": int(overall_total),
            "timesteps_done": None,
            "percent": None,
        },
        "stage_progress": {
            "timesteps_total": None,
            "timesteps_done": None,
            "percent": None,
            "eta_sec": None,
        },
        "error": str(error),
    }


def _build_serving_model_snapshots_metadata(
    *,
    status: str,
    reason: str,
    trader_type: str,
) -> ServingModelSnapshotsMetadata:
    """构建 serving 模型快照同步留痕；不触发同步动作或 registry 写入。"""
    return {
        "status": str(status),
        "reason": str(reason),
        "trader_type": str(trader_type),
    }


def _apply_serving_model_snapshots_metadata(
    *,
    manifest_metadata: MutableMapping[str, object],
    runtime_metadata: MutableMapping[str, object],
    snapshot_sync_result: ServingModelSnapshotsMetadata | Mapping[str, object] | None,
) -> tuple[MutableMapping[str, object], MutableMapping[str, object]]:
    if isinstance(snapshot_sync_result, dict) and snapshot_sync_result:
        manifest_metadata["serving_model_snapshots"] = dict(snapshot_sync_result)
        runtime_metadata["serving_model_snapshots"] = dict(snapshot_sync_result)
    return manifest_metadata, runtime_metadata


def _build_failed_training_history_entry(
    *,
    finished_at_utc: str | None,
    trader_type: str,
    window_days: int,
    as_of_date: str,
    run_id: str,
    run_dir: Path,
    manifest_path: Path,
    error: str,
    selection_fact: Mapping[str, object],
    metadata: Mapping[str, object],
) -> JsonDict:
    return {
        "timestamp": finished_at_utc,
        "status": "failed",
        "trainer": "trader_rl_runtime",
        "trader_type": trader_type,
        "window_days": int(window_days),
        "as_of_date": as_of_date,
        "run_id": run_id,
        "run_dir": str(run_dir.as_posix()),
        "manifest_path": str(manifest_path.as_posix()),
        "error": str(error),
        "selection": dict(selection_fact),
        "metadata": dict(metadata),
    }


def _build_failed_training_result_payload(
    *,
    error: str,
    run_id: str,
    trader_type: str,
    manifest_path: Path,
    history_path: Path,
) -> JsonDict:
    return {
        "success": False,
        "error": str(error),
        "run_id": run_id,
        "trader_type": trader_type,
        "manifest_path": str(manifest_path.as_posix()),
        "history_path": str(history_path.as_posix()),
    }


def _build_incumbent_registry_entry_payload(
    *,
    artifact_id: str,
    trader_type: str,
    as_of_date: str,
    manifest_path: Path,
    signature: Mapping[str, object],
    summary: Mapping[str, object],
    compare_score: float,
    promotion_decision: Mapping[str, object],
    updated_at_utc: str,
) -> JsonDict:
    return {
        "artifact_id": str(artifact_id),
        "trader_type": str(trader_type),
        "as_of_date": str(as_of_date),
        "manifest_path": str(manifest_path.as_posix()),
        "signature": dict(signature),
        "summary": dict(summary),
        "compare_score": float(compare_score),
        "promotion_decision": dict(promotion_decision),
        "updated_at_utc": str(updated_at_utc),
    }
