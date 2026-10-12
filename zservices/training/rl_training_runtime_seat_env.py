"""
文件路径：zservices/training/rl_training_runtime_seat_env.py
文件名：rl_training_runtime_seat_env.py
文件职责：承接 Trader RL 席位级多资产训练环境 `_SeatPortfolioEnv`，隔离环境状态机、交易执行模拟、reward 与观测构造逻辑。
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from collections.abc import Callable, Mapping
from datetime import date, datetime
from typing import TypeVar, cast

import numpy as np
import pandas as pd

from share.contracts.model_version_contracts import (
    RL_REWARD_MODE_FORMAL,
    RL_REWARD_MODE_LOG_RETURN,
    RL_REWARD_MODE_NET_FEE,
)
from share.utils.runtime_parse_utils import safe_float
from share.utils.tradability_checks import check_tradability_from_snapshot as _default_check_tradability_from_snapshot
from share.utils.tradability_snapshot_loaders import (
    load_stk_limit_snapshot as _default_load_stk_limit_snapshot,
    load_suspend_snapshot as _default_load_suspend_snapshot,
)
from strategies.ai_traders.trader_stable_observation import (
    FUNDAMENTAL_FEATURE_NAMES,
    PORTFOLIO_FEATURE_NAMES,
    build_portfolio_observation_features,
    build_symbol_market_observation_view as _default_build_symbol_market_observation_view,
    build_symbol_market_state_matrix as _default_build_symbol_market_state_matrix,
    build_symbol_price_date_fast_view as _default_build_symbol_price_date_fast_view,
    build_trading_env_market_env_state as _default_build_trading_env_market_env_state,
    resolve_d1_market_env_feature_names,
)
from zinfra.logging import get_logger
from zservices.training.rl_training_runtime_diagnostics_helpers import (
    new_bucket_action_summary as _helper_new_bucket_action_summary,
    record_bucket_action_diagnostic as _helper_record_bucket_action_diagnostic,
    record_buy_execution_first_pass as _helper_record_buy_execution_first_pass,
    record_buy_execution_reallocation as _helper_record_buy_execution_reallocation,
    record_buy_execution_request as _helper_record_buy_execution_request,
    record_cash_reserve_diagnostic as _helper_record_cash_reserve_diagnostic,
    record_risk_response_diagnostic as _helper_record_risk_response_diagnostic,
    record_sell_execution_diagnostic as _helper_record_sell_execution_diagnostic,
)
from zservices.training.rl_training_runtime_env import (
    _normalize_action_ids,
    _normalize_target_position_ratios,
)
from zservices.training.rl_training_runtime_eval import (
    _estimate_executed_trade_fees_reward as _eval_estimate_executed_trade_fees_reward,
)
from zservices.training.rl_training_runtime_helpers import (
    _extract_runtime_risk_meta_from_env,
    _get_symbol_env_fundamental_values,
    _normalize_preferred_holding_count_band,
    _normalize_reward_mode,
    _resolve_optional_fundamental_analyzer,
)
from zservices.training.rl_training_runtime_metadata import (
    _build_runtime_risk_metadata_view as _metadata_build_runtime_risk_metadata_view,
)
from zservices.training.rl_training_runtime_observation import (
    _DEFAULT_SEAT_SYMBOL_COUNT,
    _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID,
    _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID,
    _SEAT_ENV_FAMILY_ID,
    _SEAT_SLOT_HOLDING_AGE_FEATURE_NAMES,
    _SEAT_SLOT_POSITION_CONTEXT_FEATURE_NAMES,
    _SEAT_SUMMARY_FEATURE_NAMES,
    _normalize_action_space_family_id,
    _normalize_seat_target_position_buckets,
)
from zservices.training.rl_training_runtime_observation_helpers import (
    build_slot_position_context_features as _helper_build_slot_position_context_features,
    build_slot_position_context_features_from_view as _helper_build_slot_position_context_features_from_view,
    build_symbol_block as _helper_build_symbol_block,
    order_held_symbols_by_open_lots as _helper_order_held_symbols_by_open_lots,
    project_held_first_active_symbols as _helper_project_held_first_active_symbols,
)
from zservices.training.rl_training_runtime_reset_helpers import (
    clear_runtime_observation_caches as _helper_clear_runtime_observation_caches,
    reset_runtime_episode_state as _helper_reset_runtime_episode_state,
)
from zservices.training.rl_training_runtime_risk_helpers import (
    refresh_symbol_env_runtime_state as _helper_refresh_symbol_env_runtime_state,
    resolve_runtime_risk_params as _helper_resolve_runtime_risk_params,
    resolve_symbol_risk_threshold as _helper_resolve_symbol_risk_threshold,
)
from zservices.training.rl_training_runtime_risk_pressure_helpers import (
    RISK_PRESSURE_SEMANTICS_FORMAL_TRADING_POLICY,
    build_risk_pressure_summary as _helper_build_risk_pressure_summary,
    normalize_risk_pressure_semantics as _helper_normalize_risk_pressure_semantics,
)
from zservices.training.rl_training_runtime_seat_env_support import (
    _build_bucket_action_summary_payload,
    _build_buy_execution_summary_payload,
    _build_cash_reserve_summary_payload,
    _build_empty_bucket_action_summary,
    _build_empty_buy_execution_summary,
    _build_empty_cash_reserve_summary,
    _build_empty_risk_response_summary,
    _build_empty_sell_execution_summary,
    _build_holding_style_summary_from_symbol_views_payload,
    _build_live_risk_pressure_summary_from_symbol_views_payload,
    _build_risk_response_summary_payload,
    _build_sell_execution_summary_payload,
)
from zservices.training.rl_training_runtime_state_helpers import (
    build_holding_style_summary_from_symbol_views as _helper_build_holding_style_summary_from_symbol_views,
    build_live_risk_pressure_summary as _helper_build_live_risk_pressure_summary,
    build_state_vector as _helper_build_state_vector,
    collect_state_symbol_views as _helper_collect_state_symbol_views,
)
from zservices.training.rl_training_runtime_step_helpers import (
    build_buy_side_risk_controls as _helper_build_buy_side_risk_controls,
    build_sell_priority_sort_key as _helper_build_sell_priority_sort_key,
    build_step_info_payload as _helper_build_step_info_payload,
    execute_buy_requests as _helper_execute_buy_requests,
    execute_sell_requests as _helper_execute_sell_requests,
    normalize_buy_execution_projection_mode as _helper_normalize_buy_execution_projection_mode,
)
from zservices.training.rl_training_runtime_symbol_view_helpers import _SeatSymbolRuntimeView
from zservices.training.rl_training_runtime_tradability_helpers import (
    build_tradability_market_facts as _helper_build_tradability_market_facts,
    check_symbol_tradability as _helper_check_symbol_tradability,
    get_tradability_snapshot_bundle as _helper_get_tradability_snapshot_bundle,
)

try:
    import gymnasium as gym
    from gymnasium import spaces
except Exception as exc:  # pragma: no cover
    raise RuntimeError("gymnasium is required for rl_training_runtime_seat_env") from exc

logger = get_logger(__name__)
_A_SHARE_BUY_LOT_SIZE = 100
ACTIVE_SYMBOL_PERMUTATION_EPISODE_STATIC = "episode_static_v1"
ACTIVE_SYMBOL_PERMUTATION_STEP_CYCLIC = "step_cyclic_v1"
ACTIVE_SYMBOL_PERMUTATION_SELECTOR_DAILY_HELD_FIRST = "selector_daily_held_first_v1"
EPISODE_START_FIXED_ZERO = "fixed_zero_v1"
EPISODE_START_SEEDED_RANDOM = "seeded_random_start_v1"
EPISODE_START_RANDOM_MIN_REMAINING_STEPS = 25


def _normalize_active_symbol_permutation_policy(value: object) -> str:
    policy = str(value or ACTIVE_SYMBOL_PERMUTATION_EPISODE_STATIC).strip().lower()
    if policy in {
        ACTIVE_SYMBOL_PERMUTATION_EPISODE_STATIC,
        ACTIVE_SYMBOL_PERMUTATION_STEP_CYCLIC,
        ACTIVE_SYMBOL_PERMUTATION_SELECTOR_DAILY_HELD_FIRST,
    }:
        return policy
    raise ValueError(f"unsupported_active_symbol_permutation_policy:{policy}")


def _normalize_episode_start_policy(value: object) -> str:
    policy = str(value or EPISODE_START_FIXED_ZERO).strip().lower()
    if policy in {EPISODE_START_FIXED_ZERO, EPISODE_START_SEEDED_RANDOM}:
        return policy
    raise ValueError(f"unsupported_episode_start_policy:{policy}")

RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS = (
    ImportError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    IndexError,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]
PurchaseLot = tuple[pd.Timestamp, float]
_LegacyAttrT = TypeVar("_LegacyAttrT")


def _evaluate_trading_policy_stop_loss_signal(
    *,
    symbol: str,
    cost_price: float,
    current_price: float,
    market_env: str | None = None,
    closes: list[float] | None = None,
    plan_context: str = "team",
    policy_config_override: Mapping[str, object] | None = None,
) -> JsonDict:
    from zservices.trading.trading_policy_service import evaluate_stop_loss_signal

    return dict(
        evaluate_stop_loss_signal(
            symbol=str(symbol),
            cost_price=float(cost_price),
            current_price=float(current_price),
            market_env=market_env,
            closes=closes,
            plan_context=str(plan_context or "team"),
            policy_config_override=policy_config_override,
        )
    )


def _safe_probability_value(value: object) -> float:
    out = _safe_float_default(value, 0.0)
    if not math.isfinite(out):
        return 0.0
    return float(max(0.0, min(1.0, out)))


def _safe_float_default(value: object, default: float = 0.0) -> float:
    parsed = safe_float(value, default)
    return float(default if parsed is None else parsed)


def _safe_int_default(value: object, default: int = 0) -> int:
    if value is None or (isinstance(value, (str, bytes, bytearray)) and not value):
        return 0
    return int(_safe_float_default(value, float(default)))


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _purchase_lots_or_empty(value: object) -> list[PurchaseLot]:
    if not isinstance(value, list | tuple):
        return []
    lots: list[PurchaseLot] = []
    for raw_lot in value:
        if not isinstance(raw_lot, list | tuple) or len(raw_lot) < 2:
            continue
        raw_lot_date = raw_lot[0]
        raw_lot_shares = raw_lot[1]
        try:
            lot_ts = pd.Timestamp(raw_lot_date)
        except (TypeError, ValueError):
            continue
        lot_shares = _safe_float_default(raw_lot_shares, 0.0)
        if lot_shares <= 0.0:
            continue
        lots.append((lot_ts, float(lot_shares)))
    return lots


def _legacy_runtime_public_attr(name: str, default: _LegacyAttrT) -> _LegacyAttrT:
    legacy_runtime = sys.modules.get("zservices.training.rl_training_runtime")
    if legacy_runtime is None:
        return default
    return cast(_LegacyAttrT, getattr(legacy_runtime, name, default))


class _SeatPortfolioEnv(gym.Env[np.ndarray, object]):
    """席位级多资产训练环境（D1-1 最小版）。"""

    metadata = {"render_modes": ["human"]}

    def __init__(
        self,
        *,
        symbol_to_df: dict[str, pd.DataFrame],
        window_size: int,
        initial_balance: float,
        trader_id: str,
        seed: int,
        seat_symbol_count: int = _DEFAULT_SEAT_SYMBOL_COUNT,
        action_space_family: str | None = None,
        risk_params_override: JsonDict | None = None,
        policy_config_override: Mapping[str, object] | None = None,
        disable_dynamic_risk_scaling: bool = False,
        risk_manager: object | None = None,
        enable_fundamental: bool = False,
        enable_sector_features: bool = False,
        enable_sector_weak_moneyflow_features: bool = False,
        enable_sector_raw_facts: bool = False,
        enable_cyq_features: bool = False,
        enable_market_env_features: bool = False,
        enable_market_env_probe_features: bool = False,
        enable_market_env_raw_facts: bool = False,
        enable_market_env_raw_breadth: bool = False,
        enable_market_env_global_once: bool = False,
        enable_holding_age_context: bool = False,
        enable_stock_behavior_features: bool = False,
        enable_distribution_risk_candidate_features: bool = False,
        fundamental_analyzer: object | None = None,
        fundamental_config: JsonDict | None = None,
        reward_mode: str = RL_REWARD_MODE_FORMAL,
        turnover_penalty_coef: float = 0.0,
        invalid_action_penalty: float = 0.0,
        risk_pressure_reward_scale: float = 0.0,
        risk_pressure_semantics: str = RISK_PRESSURE_SEMANTICS_FORMAL_TRADING_POLICY,
        preferred_holding_count_min: int | None = None,
        preferred_holding_count_max: int | None = None,
        holding_count_penalty_coef: float = 0.0,
        target_position_buckets: list[float] | tuple[float, ...] | None = None,
        state_standardization_mode: str = "window",
        buy_execution_projection_mode: str = "training_cash_only_v1",
        active_symbol_permutation_policy: str = ACTIVE_SYMBOL_PERMUTATION_EPISODE_STATIC,
        episode_start_policy: str = EPISODE_START_FIXED_ZERO,
        ranked_symbols_by_date: Mapping[str, list[str]] | None = None,
        emit_step_info: bool = True,
    ) -> None:
        super().__init__()
        if not symbol_to_df:
            raise ValueError("symbol_to_df is empty")

        from strategies.risk.risk_manager import RiskManager

        self._portfolio_feature_count = int(len(PORTFOLIO_FEATURE_NAMES))
        self._build_portfolio_observation_features = build_portfolio_observation_features
        self._symbols = sorted(symbol_to_df.keys())
        self._symbol_to_df = dict(symbol_to_df)
        self._window_size = int(window_size)
        self._initial_balance = float(initial_balance)
        self._trader_id = str(trader_id)
        self._seat_symbol_count = max(1, int(seat_symbol_count or _DEFAULT_SEAT_SYMBOL_COUNT))
        self._action_space_family = _normalize_action_space_family_id(
            action_space_family,
            env_family=_SEAT_ENV_FAMILY_ID,
        )
        self._rng = np.random.default_rng(int(seed))
        self._risk_params_override = dict(risk_params_override or {})
        self._policy_config_override = dict(policy_config_override or {})
        self._risk_manager = risk_manager or RiskManager()
        self._disable_dynamic_risk_scaling = bool(disable_dynamic_risk_scaling)
        self._reward_mode = _normalize_reward_mode(reward_mode)
        self._turnover_penalty_coef = float(turnover_penalty_coef or 0.0)
        self._invalid_action_penalty = float(invalid_action_penalty or 0.0)
        self._risk_pressure_reward_scale = float(max(0.0, float(risk_pressure_reward_scale or 0.0)))
        self._risk_pressure_semantics = _helper_normalize_risk_pressure_semantics(risk_pressure_semantics)
        (
            self._preferred_holding_count_min,
            self._preferred_holding_count_max,
        ) = _normalize_preferred_holding_count_band(
            seat_symbol_count=int(self._seat_symbol_count),
            preferred_min=preferred_holding_count_min,
            preferred_max=preferred_holding_count_max,
        )
        self._holding_count_penalty_coef = float(max(0.0, float(holding_count_penalty_coef or 0.0)))
        self._state_standardization_mode = str(state_standardization_mode or "window").strip() or "window"
        self._target_buckets = _normalize_seat_target_position_buckets(target_position_buckets)
        self._buy_execution_projection_mode = _helper_normalize_buy_execution_projection_mode(
            buy_execution_projection_mode
        )
        self._active_symbol_permutation_policy = _normalize_active_symbol_permutation_policy(
            active_symbol_permutation_policy
        )
        self._episode_start_policy = _normalize_episode_start_policy(episode_start_policy)
        self._episode_start_seed = int(seed)
        self._episode_start_rng = np.random.default_rng(
            np.random.SeedSequence([int(seed) % (2**32), 1])
        )
        self._episode_start_steps: list[int] = []
        self._active_symbol_schedule_digest = hashlib.sha256()
        self._active_symbol_schedule_count = 0
        self._ranked_symbols_by_date: dict[str, list[str]] = {}
        for raw_date, raw_symbols in dict(ranked_symbols_by_date or {}).items():
            parsed_date = pd.to_datetime(raw_date, errors="coerce")
            if pd.isna(parsed_date):
                raise ValueError(f"daily_selector_rank_date_invalid:{raw_date}")
            if not isinstance(raw_symbols, list):
                raise ValueError(f"daily_selector_rank_symbols_invalid:{raw_date}")
            date_key = pd.Timestamp(parsed_date).normalize().strftime("%Y-%m-%d")
            selected: list[str] = []
            for value in raw_symbols:
                symbol = str(value or "").strip()
                if symbol in self._symbol_to_df and symbol not in selected:
                    selected.append(symbol)
            if selected:
                self._ranked_symbols_by_date[date_key] = selected
        if (
            self._active_symbol_permutation_policy
            == ACTIVE_SYMBOL_PERMUTATION_SELECTOR_DAILY_HELD_FIRST
            and not self._ranked_symbols_by_date
        ):
            raise ValueError("daily_selector_rankings_required")
        self._emit_step_info = bool(emit_step_info)
        self._enable_fundamental = bool(enable_fundamental)
        self._enable_sector_features = bool(enable_sector_features)
        self._enable_sector_weak_moneyflow_features = bool(enable_sector_weak_moneyflow_features)
        self._enable_sector_raw_facts = bool(enable_sector_raw_facts)
        self._enable_cyq_features = bool(enable_cyq_features)
        self._enable_market_env_features = bool(enable_market_env_features)
        self._enable_market_env_probe_features = bool(enable_market_env_probe_features)
        self._enable_market_env_raw_facts = bool(enable_market_env_raw_facts)
        self._enable_market_env_raw_breadth = bool(enable_market_env_raw_breadth)
        self._enable_market_env_global_once = bool(
            enable_market_env_global_once and self._enable_market_env_features
        )
        self._enable_holding_age_context = bool(enable_holding_age_context)
        self._slot_position_context_feature_names = list(
            _SEAT_SLOT_POSITION_CONTEXT_FEATURE_NAMES
        )
        if self._enable_holding_age_context:
            self._slot_position_context_feature_names.extend(
                _SEAT_SLOT_HOLDING_AGE_FEATURE_NAMES
            )
        self._enable_stock_behavior_features = bool(enable_stock_behavior_features)
        self._enable_distribution_risk_candidate_features = bool(enable_distribution_risk_candidate_features)
        (
            self._enable_fundamental,
            self._fundamental_analyzer,
            _disabled_reason,
            _resolution_mode,
        ) = _resolve_optional_fundamental_analyzer(
            enable_requested=bool(self._enable_fundamental),
            fundamental_analyzer=fundamental_analyzer,
            fundamental_config=fundamental_config,
        )

        self._env_cache: dict[str, _SeatSymbolRuntimeView] = {}
        self._active_symbols: list[str] = []
        self._balance = float(self._initial_balance)
        self._positions: dict[str, float] = {}
        self._avg_costs: dict[str, float] = {}
        self._purchase_dates: dict[str, list[PurchaseLot]] = {}
        self._live_purchase_date_evidence: dict[str, bool] | None = None
        self._current_step = 0
        self._episode_count = 0
        self._episode_max_steps = 0
        self._performance_history: list[float] = []
        self._episode_holding_periods_days: list[float] = []
        self._episode_buy_diagnostics = self._new_buy_execution_summary()
        self._episode_bucket_diagnostics = self._new_bucket_action_summary()
        self._episode_sell_diagnostics = self._new_sell_execution_summary()
        self._episode_risk_response_diagnostics = self._new_risk_response_summary()
        self._episode_cash_reserve_diagnostics = self._new_cash_reserve_summary()
        self._last_holding_style_summary: JsonDict = {}
        self._last_risk_pressure_summary: JsonDict = {}
        self._last_risk_pressure_reward_adjustment_raw = 0.0
        self._last_risk_pressure_reward_adjustment = 0.0
        self._last_active_symbols_snapshot: list[str] = []
        self._market_state_cache: dict[tuple[str, int], np.ndarray] = {}
        self._step_price_cache: dict[tuple[int, int, str], float] = {}
        self._step_date_cache: dict[tuple[int, int, bool], pd.Timestamp | None] = {}
        self._tradability_snapshot_cache: dict[str, JsonDict] = {}
        self._tradability_result_cache: dict[tuple[str, int, str, bool, str], JsonDict] = {}
        self._step_symbol_views_cache: dict[tuple[int, bool], tuple[float, JsonRows]] = {}
        self._risk_signal_cache: dict[tuple[str, int, bool, float, float], JsonDict] = {}
        self._frozen_runtime_risk_state: JsonDict | None = None
        self._frozen_training_market_env_labels: dict[str, tuple[str, ...]] | None = None

        sample_symbol = str(self._symbols[0])
        sample_env = self._get_or_create_symbol_env(sample_symbol)
        sample_obs = self._build_symbol_block(
            symbol=sample_symbol,
            env=sample_env,
            current_step=0,
            cash=float(self._initial_balance),
            total_portfolio_value=float(self._initial_balance),
        )
        self._per_symbol_obs_dim = int(len(sample_obs))
        self._seat_global_market_env_feature_count = (
            len(
                resolve_d1_market_env_feature_names(
                    enable_market_env_raw_facts=bool(self._enable_market_env_raw_facts),
                    enable_market_env_raw_breadth=bool(self._enable_market_env_raw_breadth),
                )
            )
            if self._enable_market_env_global_once
            else 0
        )
        self.observation_space = spaces.Box(
            low=-np.inf,
            high=np.inf,
            shape=(
                int(
                    self._per_symbol_obs_dim * self._seat_symbol_count
                    + self._seat_global_market_env_feature_count
                    + len(_SEAT_SUMMARY_FEATURE_NAMES)
                ),
            ),
            dtype=np.float32,
        )
        if self._action_space_family == _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID:
            self.action_space = spaces.Box(
                low=0.0,
                high=1.0,
                shape=(int(self._seat_symbol_count),),
                dtype=np.float32,
            )
        else:
            self.action_space = spaces.MultiDiscrete(
                np.asarray([len(self._target_buckets)] * int(self._seat_symbol_count), dtype=np.int64)
            )

    def build_latest_observation_sample(
        self,
        *,
        target_symbol: str,
    ) -> tuple[np.ndarray, JsonDict, list[str]]:
        """Build the latest observation sample after reset fixed active symbols."""
        latest_start = min(
            max(0, int(len(self._get_or_create_symbol_env(sym).data)) - int(self._window_size))
            for sym in self._active_symbols
        )
        self._current_step = int(latest_start)
        obs = np.asarray(self._build_state(), dtype=np.float32)
        sample_env = self._get_or_create_symbol_env(str(target_symbol))
        return obs, dict(_extract_runtime_risk_meta_from_env(sample_env)), list(self._active_symbols)

    def apply_live_runtime_state(
        self,
        *,
        balance_cash: float,
        positions: dict[str, float],
        avg_costs: dict[str, float],
        purchase_dates: dict[str, list[object]],
        purchase_date_evidence: dict[str, bool] | None = None,
        current_step: int,
    ) -> None:
        """Inject a serving live-state snapshot into the seat environment."""
        self._frozen_runtime_risk_state = None
        self._clear_runtime_observation_caches()
        self._balance = float(max(0.0, _safe_float_default(balance_cash, 0.0)))
        self._positions = {
            str(sym): float(max(0.0, _safe_float_default(shares, 0.0)))
            for sym, shares in positions.items()
        }
        self._avg_costs = {
            str(sym): float(max(0.0, _safe_float_default(avg_cost, 0.0)))
            for sym, avg_cost in avg_costs.items()
        }
        self._purchase_dates = {
            str(sym): _purchase_lots_or_empty(lots)
            for sym, lots in purchase_dates.items()
        }
        self._live_purchase_date_evidence = {
            str(sym): bool(has_evidence)
            for sym, has_evidence in dict(purchase_date_evidence or {}).items()
        }
        self._current_step = int(max(0, int(current_step or 0)))

    def build_current_runtime_observation_sample(
        self,
        *,
        risk_symbols: list[str],
        risk_meta_resolver: Callable[[object], JsonDict] | None = None,
    ) -> tuple[np.ndarray, dict[str, JsonDict]]:
        """Build the current-step observation and per-symbol runtime risk metadata."""
        obs = np.asarray(self._build_state(), dtype=np.float32)
        resolve_risk_meta = risk_meta_resolver or _extract_runtime_risk_meta_from_env
        risk_meta_by_symbol = {
            str(sym): dict(resolve_risk_meta(self._get_or_create_symbol_env(str(sym))))
            for sym in risk_symbols
        }
        return obs, risk_meta_by_symbol

    def _get_sellable_shares(self, *, symbol: str, current_date: pd.Timestamp | None) -> float:
        shares = float(self._positions.get(str(symbol), 0.0) or 0.0)
        if shares <= 0.0:
            return 0.0
        lots = list(self._purchase_dates.get(str(symbol)) or [])
        if not lots:
            return 0.0
        if current_date is None:
            return 0.0
        current_ts = pd.Timestamp(current_date).normalize()
        sellable = 0.0
        for raw_lot_date, raw_lot_shares in lots:
            try:
                lot_ts = pd.Timestamp(raw_lot_date).normalize()
            except (TypeError, ValueError):
                continue
            lot_shares = float(raw_lot_shares or 0.0)
            if lot_shares <= 0.0:
                continue
            if lot_ts < current_ts:
                sellable += float(lot_shares)
        return float(max(0.0, min(float(shares), float(sellable))))

    def _get_holding_age_ratio(
        self,
        *,
        symbol: str,
        current_date: pd.Timestamp | None,
    ) -> float:
        sym = str(symbol)
        shares = float(self._positions.get(sym, 0.0) or 0.0)
        if shares <= 0.0 or current_date is None:
            return 0.0
        if (
            self._live_purchase_date_evidence is not None
            and not bool(self._live_purchase_date_evidence.get(sym, False))
        ):
            return 0.0
        lots = list(self._purchase_dates.get(sym) or [])
        if not lots:
            return 0.0
        env = self._get_or_create_symbol_env(sym)
        data = getattr(env, "data", None)
        if not isinstance(data, pd.DataFrame) or data.empty:
            return 0.0
        raw_dates = (
            data["date"].tolist()
            if "date" in data.columns
            else list(data.index)
        )
        normalized_dates: list[pd.Timestamp] = []
        for value in raw_dates:
            parsed = pd.to_datetime(value, errors="coerce")
            if pd.isna(parsed):
                continue
            normalized_dates.append(pd.Timestamp(parsed).normalize())
        trading_dates = pd.DatetimeIndex(normalized_dates)
        if trading_dates.empty:
            return 0.0
        current_ts = pd.Timestamp(current_date).normalize()
        weighted_age = 0.0
        weighted_shares = 0.0
        for raw_lot_date, raw_lot_shares in lots:
            lot_shares = float(raw_lot_shares or 0.0)
            if lot_shares <= 0.0:
                continue
            try:
                lot_ts = pd.Timestamp(raw_lot_date).normalize()
            except (TypeError, ValueError):
                continue
            if pd.isna(lot_ts) or lot_ts > current_ts:
                continue
            age_days = int(
                ((trading_dates > lot_ts) & (trading_dates <= current_ts)).sum()
            )
            weighted_age += float(max(0, age_days)) * lot_shares
            weighted_shares += lot_shares
        if weighted_shares <= 0.0:
            return 0.0
        average_age = float(weighted_age / weighted_shares)
        return float(max(0.0, min(1.0, average_age / 20.0)))

    def _consume_sellable_lots(
        self,
        *,
        symbol: str,
        shares_to_sell: float,
        current_date: pd.Timestamp | None,
    ) -> float:
        sell_qty = float(max(0.0, float(shares_to_sell or 0.0)))
        if sell_qty <= 0.0:
            return 0.0
        sym = str(symbol)
        lots = list(self._purchase_dates.get(sym) or [])
        if not lots:
            return 0.0
        if current_date is None:
            return 0.0
        current_ts = pd.Timestamp(current_date).normalize()
        remaining = float(sell_qty)
        consumed = 0.0
        updated_lots: list[tuple[pd.Timestamp, float]] = []
        for raw_lot_date, raw_lot_shares in lots:
            try:
                lot_ts = pd.Timestamp(raw_lot_date).normalize()
            except (TypeError, ValueError):
                continue
            lot_shares = float(raw_lot_shares or 0.0)
            if lot_shares <= 0.0:
                continue
            lot_sellable = bool(lot_ts < current_ts)
            if lot_sellable and remaining > 0.0:
                used = float(min(lot_shares, remaining))
                if used > 0.0:
                    holding_days = float(max(0.0, float((current_ts - lot_ts).days)))
                    self._episode_holding_periods_days.append(float(holding_days))
                lot_shares -= float(used)
                remaining -= float(used)
                consumed += float(used)
            if lot_shares > 1e-12:
                updated_lots.append((lot_ts, float(lot_shares)))
        self._purchase_dates[sym] = list(updated_lots)
        return float(consumed)

    def _get_current_step_date(self) -> pd.Timestamp | None:
        active_symbols = list(self._active_symbols)
        if not active_symbols:
            return None
        sym = str(active_symbols[0] or "")
        if not sym:
            return None
        env = self._get_or_create_symbol_env(sym)
        return self._get_step_date(env=env, current_step=int(self._current_step), for_trade=True)

    def _refresh_symbol_env_runtime_state(self, env: _SeatSymbolRuntimeView) -> _SeatSymbolRuntimeView:
        return _helper_refresh_symbol_env_runtime_state(
            env=env,
            risk_manager=self._risk_manager,
            trader_id=self._trader_id,
            risk_params_override=self._risk_params_override,
            diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
            build_runtime_risk_metadata_view_fn=_metadata_build_runtime_risk_metadata_view,
        )

    def _resolve_runtime_risk_params(self) -> tuple[JsonDict, JsonDict]:
        return _helper_resolve_runtime_risk_params(
            risk_manager=self._risk_manager,
            trader_id=self._trader_id,
            diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
        )

    def _get_symbol_asset_risk_params(self, symbol: str) -> JsonDict:
        raw_asset_specific_risk = getattr(self._risk_manager, "asset_specific_risk", {})
        if not isinstance(raw_asset_specific_risk, dict):
            return {}
        raw_entry = raw_asset_specific_risk.get(str(symbol), {})
        return dict(raw_entry) if isinstance(raw_entry, dict) else {}

    def _resolve_symbol_risk_threshold(
        self,
        *,
        symbol: str,
        env_risk_params: JsonDict,
        key: str,
        default: float,
    ) -> float:
        return _helper_resolve_symbol_risk_threshold(
            risk_manager=self._risk_manager,
            symbol=symbol,
            env_risk_params=env_risk_params,
            key=key,
            default=default,
        )

    def _new_sell_execution_summary(self) -> JsonDict:
        return _build_empty_sell_execution_summary()

    def _new_buy_execution_summary(self) -> JsonDict:
        return _build_empty_buy_execution_summary()

    def _uses_bucket_action_space(self) -> bool:
        return bool(self._action_space_family == _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID)

    def _new_bucket_action_summary(self) -> JsonDict:
        return _helper_new_bucket_action_summary(
            uses_bucket_action_space=self._uses_bucket_action_space(),
            target_bucket_count=int(len(self._target_buckets)),
            build_empty_fn=_build_empty_bucket_action_summary,
        )

    def _new_risk_response_summary(self) -> JsonDict:
        return _build_empty_risk_response_summary()

    def _new_cash_reserve_summary(self) -> JsonDict:
        return _build_empty_cash_reserve_summary()

    def _record_cash_reserve_diagnostic(self, controls: JsonDict | None) -> None:
        self._episode_cash_reserve_diagnostics = _helper_record_cash_reserve_diagnostic(
            current_stats=self._episode_cash_reserve_diagnostics,
            controls=controls,
            new_cash_reserve_summary_fn=self._new_cash_reserve_summary,
        )

    def _record_risk_response_diagnostic(
        self,
        *,
        signal: str,
        response_quality: str,
        de_risk_ratio: float,
    ) -> None:
        self._episode_risk_response_diagnostics = _helper_record_risk_response_diagnostic(
            current_stats=self._episode_risk_response_diagnostics,
            signal=signal,
            response_quality=response_quality,
            de_risk_ratio=de_risk_ratio,
            new_risk_response_summary_fn=self._new_risk_response_summary,
        )

    def _record_risk_response_from_pressure_summary(self, risk_pressure_summary: JsonDict) -> None:
        payload = risk_pressure_summary if isinstance(risk_pressure_summary, dict) else {}
        raw_per_symbol = payload.get("per_symbol")
        per_symbol = dict(raw_per_symbol) if isinstance(raw_per_symbol, dict) else {}
        for row in per_symbol.values():
            item = row if isinstance(row, dict) else {}
            self._record_risk_response_diagnostic(
                signal=str(item.get("signal") or ""),
                response_quality=str(item.get("response_quality") or ""),
                de_risk_ratio=float(item.get("de_risk_ratio") or 0.0),
            )

    def _build_risk_response_summary(self) -> JsonDict:
        return _build_risk_response_summary_payload(self._episode_risk_response_diagnostics)

    def _build_cash_reserve_summary(self) -> JsonDict:
        return _build_cash_reserve_summary_payload(self._episode_cash_reserve_diagnostics)

    def _build_buy_execution_summary(self) -> JsonDict:
        return _build_buy_execution_summary_payload(
            stats=self._episode_buy_diagnostics,
            buy_lot_size=int(_A_SHARE_BUY_LOT_SIZE),
        )

    def _build_bucket_action_summary(self) -> JsonDict:
        return _build_bucket_action_summary_payload(
            enabled=self._uses_bucket_action_space(),
            stats=self._episode_bucket_diagnostics,
            target_buckets=self._target_buckets,
        )

    def _record_buy_execution_request(self, *, requested_value: float) -> int:
        self._episode_buy_diagnostics, request_index = _helper_record_buy_execution_request(
            current_stats=self._episode_buy_diagnostics,
            requested_value=requested_value,
            new_buy_execution_summary_fn=self._new_buy_execution_summary,
        )
        return int(request_index)

    def _record_buy_execution_first_pass(
        self,
        *,
        request_index: int,
        requested_shares: float,
        executed_shares: float,
        executed_value: float,
    ) -> None:
        self._episode_buy_diagnostics = _helper_record_buy_execution_first_pass(
            current_stats=self._episode_buy_diagnostics,
            request_index=request_index,
            requested_shares=requested_shares,
            executed_shares=executed_shares,
            executed_value=executed_value,
            buy_lot_size=int(_A_SHARE_BUY_LOT_SIZE),
        )

    def _record_buy_execution_reallocation(
        self,
        *,
        request_index: int,
        executed_shares: float,
        executed_value: float,
    ) -> None:
        self._episode_buy_diagnostics = _helper_record_buy_execution_reallocation(
            current_stats=self._episode_buy_diagnostics,
            request_index=request_index,
            executed_shares=executed_shares,
            executed_value=executed_value,
        )

    def _record_bucket_action_diagnostic(
        self,
        *,
        bucket_id: int,
        target_position_ratio: float,
    ) -> None:
        self._episode_bucket_diagnostics = _helper_record_bucket_action_diagnostic(
            current_stats=self._episode_bucket_diagnostics,
            uses_bucket_action_space=self._uses_bucket_action_space(),
            bucket_id=bucket_id,
            target_position_ratio=target_position_ratio,
            target_buckets=self._target_buckets,
            new_bucket_action_summary_fn=self._new_bucket_action_summary,
        )

    def _round_down_buy_shares_to_lot_size(self, raw_shares: float) -> float:
        shares = float(max(0.0, float(raw_shares or 0.0)))
        lot = int(max(1, int(_A_SHARE_BUY_LOT_SIZE)))
        return float(int(shares // lot) * lot)

    def _build_tradability_market_facts(
        self,
        *,
        symbol: str,
        current_step: int,
        for_trade: bool,
    ) -> JsonDict:
        return _helper_build_tradability_market_facts(
            symbol=symbol,
            current_step=current_step,
            for_trade=for_trade,
            window_size=self._window_size,
            get_or_create_symbol_env_fn=self._get_or_create_symbol_env,
            get_step_date_fn=self._get_step_date,
            diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
        )

    def _check_symbol_tradability(
        self,
        *,
        symbol: str,
        side: str,
        current_step: int,
        current_date: pd.Timestamp | None,
        for_trade: bool,
    ) -> JsonDict:
        date_key = pd.Timestamp(current_date).strftime("%Y%m%d") if current_date is not None else ""
        cache_key = (str(symbol), int(current_step), str(side), bool(for_trade), str(date_key))
        cached = self._tradability_result_cache.get(cache_key)
        if cached is not None:
            return {
                "is_tradable": bool(cached.get("is_tradable", True)),
                "reasons": _list_or_empty(cached.get("reasons")),
                "details": _dict_or_empty(cached.get("details")),
            }
        result = _helper_check_symbol_tradability(
            symbol=symbol,
            side=side,
            current_step=current_step,
            current_date=current_date,
            for_trade=for_trade,
            build_tradability_market_snapshot_fn=self._build_tradability_market_facts,
            get_tradability_snapshot_bundle_fn=self._get_tradability_snapshot_bundle,
            check_tradability_from_snapshot_fn=_legacy_runtime_public_attr(
                "check_tradability_from_snapshot",
                _default_check_tradability_from_snapshot,
            ),
        )
        cached_result: JsonDict = {
            "is_tradable": bool(result.get("is_tradable", True)),
            "reasons": _list_or_empty(result.get("reasons")),
            "details": _dict_or_empty(result.get("details")),
        }
        self._tradability_result_cache[cache_key] = dict(cached_result)
        return {
            "is_tradable": bool(cached_result["is_tradable"]),
            "reasons": _list_or_empty(cached_result["reasons"]),
            "details": _dict_or_empty(cached_result["details"]),
        }

    def _build_sell_execution_summary(self) -> JsonDict:
        return _build_sell_execution_summary_payload(self._episode_sell_diagnostics)

    def _record_sell_execution_diagnostic(self, *, signal: str, pnl_ratio: float) -> None:
        self._episode_sell_diagnostics = _helper_record_sell_execution_diagnostic(
            current_stats=self._episode_sell_diagnostics,
            signal=signal,
            pnl_ratio=pnl_ratio,
            new_sell_execution_summary_fn=self._new_sell_execution_summary,
        )

    def _build_symbol_env(self, symbol: str) -> _SeatSymbolRuntimeView:
        env = _SeatSymbolRuntimeView(
            symbol=str(symbol),
            data=self._symbol_to_df[str(symbol)],
            window_size=self._window_size,
            enable_fundamental=bool(self._enable_fundamental),
            fundamental_analyzer=self._fundamental_analyzer if self._enable_fundamental else None,
            fundamental_feature_names=list(FUNDAMENTAL_FEATURE_NAMES),
            diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
            logger=logger,
        )
        env = self._apply_runtime_risk_state(env)
        return self._prepare_symbol_env_fast_views(env)

    def freeze_training_runtime_risk_snapshot(self) -> None:
        reference_env = self._get_or_create_symbol_env(str(self._symbols[0]))
        self._frozen_runtime_risk_state = {
            "risk_params": dict(reference_env.risk_params),
            "status": str(reference_env.risk_manager_runtime_state_status),
            "error": reference_env.risk_manager_runtime_state_error,
            "risk_meta": _dict_or_empty(reference_env._seat_runtime_risk_meta),
            "risk_meta_view": _extract_runtime_risk_meta_from_env(reference_env),
        }

    def freeze_training_market_env_label_snapshot(self) -> None:
        snapshots: dict[str, tuple[str, ...]] = {}
        for symbol, data in self._symbol_to_df.items():
            if not isinstance(data, pd.DataFrame) or data.empty:
                continue
            snapshots[str(symbol)] = tuple(
                self._resolve_market_env_label_from_row(data=data, row_index=int(row_index))
                for row_index in range(int(len(data.index)))
            )
        self._frozen_training_market_env_labels = snapshots

    def _apply_runtime_risk_state(self, env: _SeatSymbolRuntimeView) -> _SeatSymbolRuntimeView:
        frozen = self._frozen_runtime_risk_state
        if frozen is None:
            return self._refresh_symbol_env_runtime_state(env)
        if bool(env._seat_frozen_runtime_risk_snapshot_applied):
            return env
        env.risk_manager = self._risk_manager
        env.risk_params = _dict_or_empty(frozen.get("risk_params"))
        env.risk_manager_runtime_state_status = str(frozen.get("status") or "unknown")
        env.risk_manager_runtime_state_error = frozen.get("error")
        env._seat_runtime_risk_meta = _dict_or_empty(frozen.get("risk_meta"))
        env._seat_frozen_runtime_risk_meta_view = _dict_or_empty(frozen.get("risk_meta_view"))
        env._seat_frozen_runtime_risk_snapshot_applied = True
        return env

    def _get_or_create_symbol_env(self, symbol: str) -> _SeatSymbolRuntimeView:
        sym = str(symbol)
        env = self._env_cache.get(sym)
        if env is None:
            env = self._build_symbol_env(sym)
            self._env_cache[sym] = env
        env = self._apply_runtime_risk_state(env)
        return self._prepare_symbol_env_fast_views(env)

    def _prepare_symbol_env_fast_views(self, env: _SeatSymbolRuntimeView) -> _SeatSymbolRuntimeView:
        if bool(getattr(env, "_seat_fast_views_ready", False)):
            return env
        data = env.data
        fast_view = _dict_or_empty(
            _legacy_runtime_public_attr(
                "build_symbol_price_date_fast_view",
                _default_build_symbol_price_date_fast_view,
            )(data=data)
        )
        market_state_payload = _dict_or_empty(
            _legacy_runtime_public_attr(
                "build_symbol_market_state_matrix",
                _default_build_symbol_market_state_matrix,
            )(
                data=data,
                window_size=int(self._window_size),
                enable_sector_features=bool(self._enable_sector_features),
                enable_sector_weak_moneyflow_features=bool(self._enable_sector_weak_moneyflow_features),
                enable_sector_raw_facts=bool(self._enable_sector_raw_facts),
                enable_cyq_features=bool(self._enable_cyq_features),
                enable_market_env_features=bool(
                    self._enable_market_env_features and not self._enable_market_env_global_once
                ),
                enable_market_env_probe_features=bool(self._enable_market_env_probe_features),
                enable_market_env_raw_facts=bool(self._enable_market_env_raw_facts),
                enable_market_env_raw_breadth=bool(self._enable_market_env_raw_breadth),
                enable_stock_behavior_features=bool(self._enable_stock_behavior_features),
                enable_distribution_risk_candidate_features=bool(self._enable_distribution_risk_candidate_features),
                state_standardization_mode=str(self._state_standardization_mode),
            )
        )
        open_values = fast_view.get("open_values")
        high_values = fast_view.get("high_values")
        low_values = fast_view.get("low_values")
        close_values = fast_view.get("close_values")
        date_values = fast_view.get("date_values")
        volume_values = fast_view.get("volume_values")
        try:
            env._seat_cached_open_values = open_values
            env._seat_cached_high_values = high_values
            env._seat_cached_low_values = low_values
            env._seat_cached_close_values = close_values
            env._seat_cached_date_values = date_values
            env._seat_cached_volume_values = volume_values
            env._seat_cached_market_state_matrix = market_state_payload.get("market_state_matrix")
            env._seat_cached_market_feature_names = market_state_payload.get("feature_names")
            env._seat_fast_views_ready = True
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS:
            pass
        return env

    def _clear_runtime_observation_caches(self) -> None:
        _helper_clear_runtime_observation_caches(
            market_state_cache=self._market_state_cache,
            step_price_cache=self._step_price_cache,
            step_date_cache=self._step_date_cache,
            step_symbol_views_cache=self._step_symbol_views_cache,
        )
        self._risk_signal_cache.clear()
        self._tradability_result_cache.clear()

    def _clear_episode_dynamic_caches(self) -> None:
        """Discard state derived from positions while preserving immutable market facts."""
        self._step_symbol_views_cache.clear()
        self._risk_signal_cache.clear()

    def _get_tradability_snapshot_bundle(self, *, current_date: pd.Timestamp | None) -> JsonDict:
        return _helper_get_tradability_snapshot_bundle(
            current_date=current_date,
            tradability_snapshot_cache=self._tradability_snapshot_cache,
            load_suspend_snapshot_fn=_legacy_runtime_public_attr(
                "load_suspend_snapshot",
                _default_load_suspend_snapshot,
            ),
            load_stk_limit_snapshot_fn=_legacy_runtime_public_attr(
                "load_stk_limit_snapshot",
                _default_load_stk_limit_snapshot,
            ),
            diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
        )

    def _select_active_symbols(self, *, seed: int | None = None, options: JsonDict | None = None) -> list[str]:
        options = options if isinstance(options, dict) else {}
        fixed = options.get("fixed_active_symbols")
        if isinstance(fixed, (list, tuple)):
            normalized = [str(x).strip() for x in fixed if str(x).strip() in self._symbol_to_df]
            deduped = list(dict.fromkeys(normalized))
            if deduped:
                return deduped[: int(self._seat_symbol_count)]
        if len(self._symbols) <= int(self._seat_symbol_count):
            return list(self._symbols)
        rng = np.random.default_rng(int(seed)) if seed is not None else self._rng
        idx = rng.choice(len(self._symbols), size=int(self._seat_symbol_count), replace=False)
        return [self._symbols[int(i)] for i in np.asarray(idx).reshape(-1).tolist()]

    def _resolve_episode_start_step(self, *, episode_max_steps: int) -> int:
        if self._episode_start_policy != EPISODE_START_SEEDED_RANDOM:
            return 0
        max_start = max(
            0,
            int(episode_max_steps) - int(EPISODE_START_RANDOM_MIN_REMAINING_STEPS),
        )
        if max_start <= 0:
            return 0
        return int(self._episode_start_rng.integers(0, int(max_start) + 1))

    def get_episode_start_sampling_diagnostics(self) -> JsonDict:
        starts = [int(value) for value in self._episode_start_steps]
        episode_max_steps = int(self._episode_max_steps)
        max_start_step = max(
            0,
            int(episode_max_steps) - int(EPISODE_START_RANDOM_MIN_REMAINING_STEPS),
        )
        return {
            "schema_version": 1,
            "policy": str(self._episode_start_policy),
            "seed": int(self._episode_start_seed),
            "seed_derivation": "numpy_seed_sequence_run_seed_stream_1_v1",
            "min_remaining_steps": int(EPISODE_START_RANDOM_MIN_REMAINING_STEPS),
            "episode_max_steps": int(episode_max_steps),
            "max_start_step": int(max_start_step),
            "episode_count": int(len(starts)),
            "active_symbol_schedule_digest_sha256": (
                self._active_symbol_schedule_digest.hexdigest()
            ),
            "active_symbol_schedule_digest_contract_version": (
                "episode_index_ordered_symbols_jsonl_sha256_v1"
            ),
            "active_symbol_schedule_count": int(self._active_symbol_schedule_count),
            "start_steps": starts,
            "unique_start_steps": sorted(set(starts)),
            "facts_only": True,
        }

    def _project_daily_selector_active_symbols(self, *, current_step: int) -> list[str]:
        anchor_symbol = str(self._symbols[0])
        anchor_env = self._get_or_create_symbol_env(anchor_symbol)
        current_date = self._get_step_date(
            env=anchor_env,
            current_step=int(current_step),
            for_trade=False,
        )
        if current_date is None:
            raise RuntimeError(f"daily_selector_projection_date_missing:step={int(current_step)}")
        date_key = pd.Timestamp(current_date).normalize().strftime("%Y-%m-%d")
        ranked = self._ranked_symbols_by_date.get(date_key)
        if not ranked:
            raise RuntimeError(f"daily_selector_projection_rankings_missing:{date_key}")

        projected, projection = _helper_project_held_first_active_symbols(
            ranked_symbols=list(ranked),
            held_symbols=self._ordered_held_symbols(),
            available_symbols=set(self._symbol_to_df),
            seat_symbol_count=int(self._seat_symbol_count),
        )
        if str(projection.get("status") or "") != "ready":
            raise RuntimeError(
                "daily_selector_projection_failed:"
                f"date={date_key}:reason={str(projection.get('reason') or 'unknown')}"
            )
        if len(projected) < int(self._seat_symbol_count):
            raise RuntimeError(
                "daily_selector_projection_insufficient_symbols:"
                f"date={date_key}:projected={len(projected)}:required={int(self._seat_symbol_count)}"
            )
        projected = projected[: int(self._seat_symbol_count)]
        missing_held = [
            symbol
            for symbol, shares in self._positions.items()
            if float(shares or 0.0) > 1e-12 and symbol not in projected
        ]
        if missing_held:
            raise RuntimeError(
                "daily_selector_projection_dropped_held_symbols:"
                f"date={date_key}:symbols={','.join(sorted(missing_held))}"
            )
        for symbol in projected:
            self._positions.setdefault(symbol, 0.0)
            self._avg_costs.setdefault(symbol, 0.0)
            self._purchase_dates.setdefault(symbol, [])
        return projected

    def _ordered_held_symbols(self) -> list[str]:
        held = [
            str(symbol)
            for symbol, shares in self._positions.items()
            if str(symbol) in self._symbol_to_df and float(shares or 0.0) > 1e-12
        ]
        return _helper_order_held_symbols_by_open_lots(
            held_symbols=held,
            purchase_lots_by_symbol=self._purchase_dates,
        )

    def _get_step_price(
        self,
        *,
        env: _SeatSymbolRuntimeView,
        current_step: int,
        for_trade: bool,
        price_field: str | None = None,
    ) -> float:
        env = self._prepare_symbol_env_fast_views(env)
        offset = int(self._window_size) if bool(for_trade) else int(self._window_size) - 1
        raw_idx = int(current_step) + int(offset)
        if raw_idx < 0 or raw_idx >= int(len(env.data)):
            return 0.0
        idx = int(raw_idx)
        field = str(price_field or ("open" if bool(for_trade) else "close")).strip().lower()
        if field not in {"open", "close"}:
            raise ValueError(f"unsupported_step_price_field:{field}")
        cache_key = (id(env), int(idx), str(field))
        cached = self._step_price_cache.get(cache_key)
        if cached is not None:
            return float(cached)
        try:
            cached_values = getattr(env, f"_seat_cached_{field}_values", None)
            if isinstance(cached_values, np.ndarray) and int(idx) < int(len(cached_values)):
                out = float(cached_values[int(idx)] or 0.0)
            else:
                out = float(env.data.iloc[idx][field])
            if not math.isfinite(out) or out <= 0.0:
                return 0.0
            self._step_price_cache[cache_key] = float(out)
            return float(out)
        except (KeyError, TypeError, ValueError, IndexError, OverflowError):
            return 0.0

    def _get_valuation_price(
        self,
        *,
        env: _SeatSymbolRuntimeView,
        current_step: int,
        for_trade: bool,
        price_field: str,
    ) -> float:
        price = self._get_step_price(
            env=env,
            current_step=int(current_step),
            for_trade=bool(for_trade),
            price_field=str(price_field),
        )
        if price > 0.0:
            return float(price)
        return self._get_step_price(
            env=env,
            current_step=int(current_step),
            for_trade=False,
            price_field="close",
        )

    def _get_step_date(
        self,
        *,
        env: _SeatSymbolRuntimeView,
        current_step: int,
        for_trade: bool,
    ) -> pd.Timestamp | None:
        env = self._prepare_symbol_env_fast_views(env)
        offset = int(self._window_size) if bool(for_trade) else int(self._window_size) - 1
        data = getattr(env, "data", None)
        if data is None:
            return None
        raw_idx = int(current_step) + int(offset)
        if raw_idx < 0 or raw_idx >= int(len(data.index)):
            return None
        idx = int(raw_idx)
        cache_key = (id(env), int(idx), bool(for_trade))
        if cache_key in self._step_date_cache:
            return self._step_date_cache.get(cache_key)
        try:
            date_values = getattr(env, "_seat_cached_date_values", None)
            out_ts: pd.Timestamp | None = None
            if isinstance(date_values, list) and int(idx) < len(date_values):
                raw = date_values[int(idx)]
                out_ts = pd.Timestamp(raw) if raw is not None else None
            elif "date" in getattr(data, "columns", []):
                out = data.iloc[idx]["date"]
                out_ts = pd.Timestamp(out)
            else:
                out = data.index[idx]
                if isinstance(out, (pd.Timestamp, np.datetime64, datetime, date, str)):
                    out_ts = pd.Timestamp(out)
            self._step_date_cache[cache_key] = out_ts
            return out_ts
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS:
            return None

    def _get_close_series(
        self,
        *,
        env: _SeatSymbolRuntimeView,
        current_step: int,
        for_trade: bool,
        lookback_days: int,
    ) -> list[float]:
        env = self._prepare_symbol_env_fast_views(env)
        # At T+1 open, only closes through observation day T are causal.
        offset = int(self._window_size) - 1
        data = getattr(env, "data", None)
        if data is None:
            return []
        idx = max(0, min(int(current_step) + int(offset), int(len(data.index)) - 1))
        start = max(0, int(idx) - int(max(1, lookback_days)) + 1)
        try:
            close_values = getattr(env, "_seat_cached_close_values", None)
            if isinstance(close_values, np.ndarray):
                return [float(x or 0.0) for x in close_values[start : int(idx) + 1].tolist()]
            return [float(x or 0.0) for x in data.iloc[start : int(idx) + 1]["close"].tolist()]
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS:
            return []

    def _resolve_market_env_label_from_row(
        self,
        *,
        data: pd.DataFrame,
        row_index: int,
    ) -> str:
        if data.empty:
            return "unknown"
        idx = max(0, min(int(row_index), int(len(data.index)) - 1))
        try:
            row = data.iloc[int(idx)]
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS:
            return "unknown"
        probs = {
            "high_volatility": _safe_probability_value(row.get("market_env_prob_high_volatility")),
            "low_volatility": _safe_probability_value(row.get("market_env_prob_low_volatility")),
            "trend_up": _safe_probability_value(row.get("market_env_prob_trend_up")),
            "trend_down": _safe_probability_value(row.get("market_env_prob_trend_down")),
            "neutral": _safe_probability_value(row.get("market_env_prob_neutral")),
        }
        if sum(probs.values()) <= 0.0:
            return "unknown"
        label, probability = max(probs.items(), key=lambda item: (float(item[1]), str(item[0])))
        return str(label) if float(probability) > 0.0 else "unknown"

    def _resolve_market_env_label(
        self,
        *,
        env: _SeatSymbolRuntimeView,
        current_step: int,
        for_trade: bool,
    ) -> str:
        env = self._prepare_symbol_env_fast_views(env)
        data = getattr(env, "data", None)
        if data is None:
            return "unknown"
        # Market-state inputs remain frozen at observation day T for a T+1 open trade.
        offset = int(self._window_size) - 1
        idx = max(0, min(int(current_step) + int(offset), int(len(data.index)) - 1))
        frozen_labels = self._frozen_training_market_env_labels
        if frozen_labels is not None:
            labels = frozen_labels.get(str(getattr(env, "symbol", "")))
            if labels is not None and int(idx) < len(labels):
                return str(labels[int(idx)])
        return self._resolve_market_env_label_from_row(data=data, row_index=int(idx))

    def _resolve_risk_signal(
        self,
        *,
        symbol: str,
        env: _SeatSymbolRuntimeView,
        current_step: int,
        for_trade: bool,
        avg_cost: float,
        current_price: float,
    ) -> JsonDict:
        cache_key = (
            str(symbol),
            int(current_step),
            bool(for_trade),
            float(avg_cost),
            float(current_price),
        )
        cached = self._risk_signal_cache.get(cache_key)
        if cached is not None:
            return {
                "signal": str(cached.get("signal") or "hold"),
                "formal_stop_loss": _dict_or_empty(cached.get("formal_stop_loss")),
                "risk_pressure_semantics": str(cached.get("risk_pressure_semantics") or ""),
            }
        formal_stop_loss = _evaluate_trading_policy_stop_loss_signal(
            symbol=str(symbol),
            cost_price=float(avg_cost),
            current_price=float(current_price),
            market_env=self._resolve_market_env_label(
                env=env,
                current_step=int(current_step),
                for_trade=bool(for_trade),
            ),
            closes=self._get_close_series(
                env=env,
                current_step=int(current_step),
                for_trade=bool(for_trade),
                lookback_days=60,
            ),
            plan_context="team",
            policy_config_override=self._policy_config_override,
        )
        resolved: JsonDict = {
            "signal": "stop_loss" if str(formal_stop_loss.get("signal") or "") == "stop_loss" else "hold",
            "formal_stop_loss": dict(formal_stop_loss),
            "risk_pressure_semantics": str(self._risk_pressure_semantics),
        }
        self._risk_signal_cache[cache_key] = dict(resolved)
        return {
            "signal": str(resolved["signal"]),
            "formal_stop_loss": _dict_or_empty(resolved["formal_stop_loss"]),
            "risk_pressure_semantics": str(resolved["risk_pressure_semantics"]),
        }

    def _get_total_portfolio_value(
        self,
        *,
        current_step: int,
        for_trade: bool,
        price_field: str | None = None,
    ) -> float:
        total = float(self._balance)
        field = str(price_field or ("open" if bool(for_trade) else "close"))
        for sym in self._active_symbols:
            shares = float(self._positions.get(sym, 0.0) or 0.0)
            if shares <= 0.0:
                continue
            env = self._get_or_create_symbol_env(sym)
            total += float(
                shares
                * self._get_valuation_price(
                    env=env,
                    current_step=int(current_step),
                    for_trade=bool(for_trade),
                    price_field=str(field),
                )
            )
        return float(max(0.0, total))

    def _build_symbol_block(
        self,
        *,
        symbol: str,
        env: _SeatSymbolRuntimeView,
        current_step: int,
        cash: float,
        total_portfolio_value: float,
        symbol_view: JsonDict | None = None,
    ) -> np.ndarray:
        return _helper_build_symbol_block(
            symbol=str(symbol),
            env=env,
            current_step=int(current_step),
            cash=float(cash),
            total_portfolio_value=float(total_portfolio_value),
            symbol_view=symbol_view,
            market_state_cache=self._market_state_cache,
            window_size=int(self._window_size),
            symbol_to_df=self._symbol_to_df,
            get_symbol_env_fundamental_values_fn=_get_symbol_env_fundamental_values,
            build_symbol_market_observation_view_fn=_legacy_runtime_public_attr(
                "build_symbol_market_observation_view",
                _default_build_symbol_market_observation_view,
            ),
            diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
            enable_sector_features=bool(self._enable_sector_features),
            enable_sector_weak_moneyflow_features=bool(self._enable_sector_weak_moneyflow_features),
            enable_sector_raw_facts=bool(self._enable_sector_raw_facts),
            enable_cyq_features=bool(self._enable_cyq_features),
            enable_market_env_features=bool(
                self._enable_market_env_features and not self._enable_market_env_global_once
            ),
            enable_market_env_probe_features=bool(self._enable_market_env_probe_features),
            enable_market_env_raw_facts=bool(self._enable_market_env_raw_facts),
            enable_market_env_raw_breadth=bool(self._enable_market_env_raw_breadth),
            enable_stock_behavior_features=bool(self._enable_stock_behavior_features),
            enable_distribution_risk_candidate_features=bool(self._enable_distribution_risk_candidate_features),
            state_standardization_mode=str(self._state_standardization_mode),
            extract_runtime_risk_meta_from_env_fn=_extract_runtime_risk_meta_from_env,
            build_portfolio_observation_features_fn=self._build_portfolio_observation_features,
            build_slot_position_context_features_from_view_fn=self._build_slot_position_context_features_from_view,
            build_slot_position_context_features_fn=self._build_slot_position_context_features,
            positions=self._positions,
            get_step_price_fn=self._get_step_price,
        )

    def _build_slot_position_context_features_from_view(
        self,
        *,
        symbol_view: JsonDict,
        total_portfolio_value: float,
    ) -> np.ndarray:
        return _helper_build_slot_position_context_features_from_view(
            symbol_view=symbol_view,
            total_portfolio_value=float(total_portfolio_value),
            slot_position_context_feature_count=len(self._slot_position_context_feature_names),
            include_holding_age_context=bool(self._enable_holding_age_context),
        )

    def _build_slot_position_context_features(
        self,
        *,
        symbol: str,
        current_step: int,
        total_portfolio_value: float,
        for_trade: bool,
    ) -> np.ndarray:
        return _helper_build_slot_position_context_features(
            symbol=str(symbol),
            current_step=int(current_step),
            total_portfolio_value=float(total_portfolio_value),
            for_trade=bool(for_trade),
            positions=self._positions,
            avg_costs=self._avg_costs,
            get_or_create_symbol_env_fn=self._get_or_create_symbol_env,
            get_step_price_fn=self._get_step_price,
            get_step_date_fn=self._get_step_date,
            get_sellable_shares_fn=self._get_sellable_shares,
            risk_manager=self._risk_manager,
            resolve_symbol_risk_threshold_fn=self._resolve_symbol_risk_threshold,
            resolve_risk_signal_fn=self._resolve_risk_signal,
            slot_position_context_feature_count=len(self._slot_position_context_feature_names),
            include_holding_age_context=bool(self._enable_holding_age_context),
            get_holding_age_ratio_fn=self._get_holding_age_ratio,
        )

    def _build_live_risk_pressure_summary(
        self,
        *,
        current_step: int,
        for_trade: bool,
    ) -> JsonDict:
        return _helper_build_live_risk_pressure_summary(
            current_step=int(current_step),
            for_trade=bool(for_trade),
            collect_state_symbol_views_fn=self._collect_state_symbol_views,
            build_live_risk_pressure_summary_from_symbol_views_fn=self._build_live_risk_pressure_summary_from_symbol_views,
        )

    def _collect_state_symbol_views(
        self,
        *,
        current_step: int,
        for_trade: bool,
    ) -> JsonRows:
        return _helper_collect_state_symbol_views(
            current_step=int(current_step),
            for_trade=bool(for_trade),
            step_symbol_views_cache=self._step_symbol_views_cache,
            live_balance=float(self._balance),
            seat_symbol_count=int(self._seat_symbol_count),
            active_symbols=list(self._active_symbols),
            get_total_portfolio_value_fn=self._get_total_portfolio_value,
            get_or_create_symbol_env_fn=self._get_or_create_symbol_env,
            get_step_price_fn=self._get_step_price,
            get_step_date_fn=self._get_step_date,
            positions=self._positions,
            avg_costs=self._avg_costs,
            extract_runtime_risk_meta_from_env_fn=_extract_runtime_risk_meta_from_env,
            get_sellable_shares_fn=self._get_sellable_shares,
            risk_manager=self._risk_manager,
            resolve_symbol_risk_threshold_fn=self._resolve_symbol_risk_threshold,
            resolve_risk_signal_fn=self._resolve_risk_signal,
            get_holding_age_ratio_fn=self._get_holding_age_ratio,
        )

    def _build_live_risk_pressure_summary_from_symbol_views(
        self,
        symbol_views: JsonRows,
    ) -> JsonDict:
        return _build_live_risk_pressure_summary_from_symbol_views_payload(symbol_views)

    def _build_state(self) -> np.ndarray:
        symbol_views = self._collect_state_symbol_views(
            current_step=int(self._current_step),
            for_trade=False,
        )
        return _helper_build_state_vector(
            symbol_views=symbol_views,
            current_step=int(self._current_step),
            cash_balance=float(self._balance),
            per_symbol_obs_dim=int(self._per_symbol_obs_dim),
            seat_symbol_count=int(self._seat_symbol_count),
            build_symbol_block_fn=self._build_symbol_block,
            build_live_risk_pressure_summary_from_symbol_views_fn=self._build_live_risk_pressure_summary_from_symbol_views,
            build_buy_side_risk_controls_fn=self._build_buy_side_risk_controls,
            seat_global_observation=self._build_seat_global_market_env_observation(symbol_views=symbol_views),
        )

    def _build_seat_global_market_env_observation(self, *, symbol_views: JsonRows) -> np.ndarray:
        if not self._enable_market_env_global_once:
            return np.zeros(0, dtype=np.float32)
        for view in symbol_views:
            env = view.get("env")
            data = getattr(env, "data", None)
            if not isinstance(data, pd.DataFrame) or data.empty:
                continue
            return _default_build_trading_env_market_env_state(
                data=data,
                current_step=int(self._current_step),
                window_size=int(self._window_size),
                enable_market_env_raw_facts=bool(self._enable_market_env_raw_facts),
                enable_market_env_raw_breadth=bool(self._enable_market_env_raw_breadth),
            )
        return np.zeros(int(self._seat_global_market_env_feature_count), dtype=np.float32)

    def _build_holding_style_summary_from_symbol_views(
        self,
        symbol_views: JsonRows,
    ) -> JsonDict:
        return _helper_build_holding_style_summary_from_symbol_views(
            symbol_views=symbol_views,
            preferred_holding_count_min=self._preferred_holding_count_min,
            preferred_holding_count_max=self._preferred_holding_count_max,
            holding_count_penalty_coef=float(self._holding_count_penalty_coef),
            seat_symbol_count=int(self._seat_symbol_count),
            build_payload_fn=_build_holding_style_summary_from_symbol_views_payload,
        )

    def reset(self, seed: int | None = None, options: JsonDict | None = None) -> tuple[np.ndarray, JsonDict]:
        super().reset(seed=seed)
        self._episode_count += 1
        self._live_purchase_date_evidence = None
        self._clear_episode_dynamic_caches()
        options0 = options if isinstance(options, dict) else {}
        has_fixed_symbols = isinstance(options0.get("fixed_active_symbols"), (list, tuple))
        if (
            self._active_symbol_permutation_policy
            == ACTIVE_SYMBOL_PERMUTATION_SELECTOR_DAILY_HELD_FIRST
            and not has_fixed_symbols
        ):
            self._current_step = 0
            self._positions = {}
            self._avg_costs = {}
            self._purchase_dates = {}
            self._active_symbols = self._project_daily_selector_active_symbols(current_step=0)
        else:
            self._active_symbols = self._select_active_symbols(seed=seed, options=options0)
        self._last_active_symbols_snapshot = list(self._active_symbols)
        schedule_row = {
            "episode_index": int(self._episode_count),
            "active_symbols": list(self._active_symbols),
        }
        self._active_symbol_schedule_digest.update(
            (
                json.dumps(
                    schedule_row,
                    ensure_ascii=True,
                    sort_keys=True,
                    separators=(",", ":"),
                )
                + "\n"
            ).encode("utf-8")
        )
        self._active_symbol_schedule_count += 1
        _helper_reset_runtime_episode_state(
            env=self,
            active_symbols=self._active_symbols,
            initial_balance=float(self._initial_balance),
            new_buy_execution_summary_fn=self._new_buy_execution_summary,
            new_bucket_action_summary_fn=self._new_bucket_action_summary,
            new_sell_execution_summary_fn=self._new_sell_execution_summary,
            new_risk_response_summary_fn=self._new_risk_response_summary,
            new_cash_reserve_summary_fn=self._new_cash_reserve_summary,
        )
        self._episode_max_steps = max(
            1,
            min(
                int(max(1, len(self._get_or_create_symbol_env(sym).data) - int(self._window_size)))
                for sym in self._active_symbols
            ),
        )
        self._current_step = self._resolve_episode_start_step(
            episode_max_steps=int(self._episode_max_steps)
        )
        self._episode_start_steps.append(int(self._current_step))
        return self._build_state(), {
            "symbols": list(self._active_symbols),
            "episode": int(self._episode_count),
            "env_family": _SEAT_ENV_FAMILY_ID,
            "action_space_family": str(self._action_space_family),
            "active_symbol_permutation_policy": str(self._active_symbol_permutation_policy),
            "episode_start_policy": str(self._episode_start_policy),
            "episode_start_step": int(self._current_step),
            "episode_max_steps": int(self._episode_max_steps),
            "episode_min_remaining_steps": int(EPISODE_START_RANDOM_MIN_REMAINING_STEPS),
        }

    def _record_trade(self, *, trades: JsonRows, side: str, symbol: str, executed: bool, **kwargs: object) -> None:
        payload = {"action": str(side), "symbol": str(symbol), "attempted": True, "executed": bool(executed)}
        payload.update(kwargs)
        trades.append(payload)

    def _build_risk_pressure_summary(
        self,
        *,
        slot_action_plans: JsonRows,
    ) -> tuple[JsonDict, float]:
        return _helper_build_risk_pressure_summary(
            active_symbols=list(self._active_symbols),
            seat_symbol_count=int(self._seat_symbol_count),
            positions=self._positions,
            avg_costs=self._avg_costs,
            current_step=int(self._current_step),
            slot_action_plans=slot_action_plans,
            get_or_create_symbol_env_fn=self._get_or_create_symbol_env,
            get_step_price_fn=self._get_step_price,
            risk_pressure_semantics=str(self._risk_pressure_semantics),
            evaluate_stop_loss_signal_fn=_evaluate_trading_policy_stop_loss_signal,
            get_close_series_fn=self._get_close_series,
            get_market_env_label_fn=self._resolve_market_env_label,
            policy_config_override=self._policy_config_override,
            resolve_risk_signal_fn=self._resolve_risk_signal,
        )

    def _build_sell_priority_sort_key(
        self,
        *,
        signal: str,
        pnl_ratio: float,
        desired_sell_value: float,
    ) -> tuple[int, float, float]:
        return _helper_build_sell_priority_sort_key(
            signal=str(signal),
            pnl_ratio=float(pnl_ratio),
            desired_sell_value=float(desired_sell_value),
        )

    def _build_buy_side_risk_controls(
        self,
        *,
        risk_pressure_summary: JsonDict,
        buy_request_count: int,
    ) -> dict[str, float]:
        return _helper_build_buy_side_risk_controls(
            seat_symbol_count=int(self._seat_symbol_count),
            risk_pressure_summary=dict(risk_pressure_summary),
            buy_request_count=int(buy_request_count),
        )

    def step(self, action: object) -> tuple[np.ndarray, float, bool, bool, JsonDict]:
        bucket_actions: list[int] = []
        continuous_target_position_ratios_raw: list[float] = []
        if self._uses_bucket_action_space():
            bucket_actions = _normalize_action_ids(
                action,
                expected_len=int(self._seat_symbol_count),
                max_action_id=int(len(self._target_buckets) - 1),
            )
        else:
            continuous_target_position_ratios_raw = _normalize_target_position_ratios(
                action,
                expected_len=int(self._seat_symbol_count),
            )
        next_step = int(self._current_step) + 1
        done = bool(next_step >= int(self._episode_max_steps))
        trades: JsonRows = []
        invalid_count = 0
        turnover_value = 0.0
        slot_action_plans: JsonRows = [
            {
                "symbol": "",
                "slot_action_kind": "hold",
                "target_bucket_id": None,
                "current_position_ratio": 0.0,
                "target_position_ratio": 0.0,
                "target_position_ratio_raw": 0.0,
                "signal": "hold",
            }
            for _ in range(int(self._seat_symbol_count))
        ]
        buy_requests: JsonRows = []
        sell_requests: JsonRows = []

        def _current_trade_price(sym: str) -> tuple[_SeatSymbolRuntimeView, float, pd.Timestamp | None]:
            env0 = self._get_or_create_symbol_env(sym)
            px0 = self._get_step_price(env=env0, current_step=int(self._current_step), for_trade=True)
            dt0 = self._get_step_date(env=env0, current_step=int(self._current_step), for_trade=True)
            return env0, float(px0), dt0

        total_pv_for_trade = self._get_total_portfolio_value(current_step=int(self._current_step), for_trade=True)
        for slot_idx, sym in enumerate(self._active_symbols[: int(self._seat_symbol_count)]):
            env, current_price, current_date = _current_trade_price(sym)
            shares = float(self._positions.get(sym, 0.0) or 0.0)
            total_pv = float(total_pv_for_trade)
            valuation_price = self._get_valuation_price(
                env=env,
                current_step=int(self._current_step),
                for_trade=True,
                price_field="open",
            )
            current_position_value = float(shares * valuation_price) if valuation_price > 0.0 else 0.0
            current_position_ratio = float(current_position_value / total_pv) if total_pv > 0.0 else 0.0
            runtime_risk_meta = _extract_runtime_risk_meta_from_env(env)
            max_position_size = _safe_float_default(runtime_risk_meta.get("max_position_size"), 0.8)
            target_bucket_id: int | None = None
            if self._uses_bucket_action_space():
                action_bucket_id = int(bucket_actions[slot_idx]) if slot_idx < len(bucket_actions) else 0
                target_bucket_id = int(action_bucket_id)
                target_position_ratio_raw = float(
                    self._target_buckets[max(0, min(action_bucket_id, len(self._target_buckets) - 1))]
                )
            else:
                target_position_ratio_raw = float(
                    continuous_target_position_ratios_raw[slot_idx]
                    if slot_idx < len(continuous_target_position_ratios_raw)
                    else 0.0
                )
            desired_target_ratio = float(max_position_size) * float(target_position_ratio_raw)
            avg_cost = float(self._avg_costs.get(sym, 0.0) or 0.0)
            resolved_risk_signal: JsonDict = (
                self._resolve_risk_signal(
                    symbol=str(sym),
                    env=env,
                    current_step=int(self._current_step),
                    for_trade=True,
                    avg_cost=float(avg_cost),
                    current_price=float(current_price),
                )
                if shares > 0.0 and avg_cost > 0.0
                else {}
            )
            signal = str(resolved_risk_signal.get("signal") or "hold")
            ratio_delta = float(desired_target_ratio - current_position_ratio)
            if ratio_delta > 1e-6:
                slot_kind = "buy"
            elif ratio_delta < -1e-6:
                slot_kind = "sell"
            else:
                slot_kind = "hold"
            if slot_idx < len(slot_action_plans):
                slot_action_plans[slot_idx] = {
                    "symbol": str(sym),
                    "current_price": float(current_price),
                    "slot_action_kind": str(slot_kind),
                    "target_bucket_id": target_bucket_id,
                    "current_position_ratio": float(current_position_ratio),
                    "target_position_ratio": float(desired_target_ratio),
                    "target_position_ratio_raw": float(target_position_ratio_raw),
                    "signal": str(signal),
                }
            if target_bucket_id is not None:
                self._record_bucket_action_diagnostic(
                    bucket_id=int(target_bucket_id),
                    target_position_ratio=float(desired_target_ratio),
                )
            for pass_side in ("sell", "buy"):
                if pass_side == "sell" and slot_kind != "sell":
                    continue
                if pass_side == "buy" and slot_kind != "buy":
                    continue
                if current_price <= 0.0:
                    invalid_count += 1
                    self._record_trade(
                        trades=trades,
                        side=pass_side,
                        symbol=sym,
                        executed=False,
                        reason="invalid_price",
                        slot_index=int(slot_idx),
                        target_bucket_id=target_bucket_id,
                        target_position_ratio=float(desired_target_ratio),
                        **(
                            {
                                "current_price": None,
                                "trade_date": current_date.strftime("%Y-%m-%d") if current_date is not None else None,
                                "pre_buy_balance": float(self._balance),
                                "available_cash_before_request": None,
                                "buy_lot_value": None,
                                "requested_buy_value": None,
                                "requested_buy_shares": None,
                                "buy_lot_size": int(_A_SHARE_BUY_LOT_SIZE),
                            }
                            if pass_side == "buy"
                            else {}
                        ),
                    )
                    continue
                if pass_side == "sell":
                    if shares <= 0.0:
                        invalid_count += 1
                        self._record_trade(
                            trades=trades,
                            side="sell",
                            symbol=sym,
                            executed=False,
                            reason="no_position",
                            slot_index=int(slot_idx),
                            target_bucket_id=target_bucket_id,
                            target_position_ratio=float(desired_target_ratio),
                        )
                        continue
                    tradability = self._check_symbol_tradability(
                        symbol=str(sym),
                        side="sell",
                        current_step=int(self._current_step),
                        current_date=pd.Timestamp(current_date) if current_date is not None else None,
                        for_trade=True,
                    )
                    if not bool(tradability.get("is_tradable", True)):
                        invalid_count += 1
                        reasons = _list_or_empty(tradability.get("reasons"))
                        self._record_trade(
                            trades=trades,
                            side="sell",
                            symbol=sym,
                            executed=False,
                            reason=str(reasons[0] if reasons else "tradability_blocked"),
                            slot_index=int(slot_idx),
                            target_bucket_id=target_bucket_id,
                            target_position_ratio=float(desired_target_ratio),
                            tradability_reasons=list(reasons),
                            tradability_details=_dict_or_empty(tradability.get("details")),
                        )
                        continue
                    sellable_shares = self._get_sellable_shares(
                        symbol=str(sym),
                        current_date=pd.Timestamp(current_date) if current_date is not None else None,
                    )
                    if sellable_shares <= 0.0:
                        invalid_count += 1
                        self._record_trade(
                            trades=trades,
                            side="sell",
                            symbol=sym,
                            executed=False,
                            reason="t_plus_1_blocked",
                            slot_index=int(slot_idx),
                            target_bucket_id=target_bucket_id,
                            target_position_ratio=float(desired_target_ratio),
                        )
                        continue
                    desired_sell_value = float(max(0.0, current_position_value - total_pv * desired_target_ratio))
                    trade_value = float(min(current_position_value, desired_sell_value, sellable_shares * current_price))
                    if trade_value <= 0.0:
                        continue
                    pnl_ratio = float((float(current_price) - float(avg_cost)) / float(avg_cost)) if avg_cost > 0.0 else 0.0
                    sell_requests.append(
                        {
                            "symbol": str(sym),
                            "slot_index": int(slot_idx),
                            "target_bucket_id": target_bucket_id,
                            "target_position_ratio": float(desired_target_ratio),
                            "trade_value": float(trade_value),
                            "current_price": float(current_price),
                            "shares": float(shares),
                            "sellable_shares": float(sellable_shares),
                            "current_date": pd.Timestamp(current_date) if current_date is not None else None,
                            "signal": str(signal),
                            "risk_pressure_semantics": str(
                                resolved_risk_signal.get("risk_pressure_semantics")
                                if isinstance(resolved_risk_signal, dict)
                                else ""
                            ),
                            "formal_stop_loss": _dict_or_empty(
                                resolved_risk_signal.get("formal_stop_loss")
                                if isinstance(resolved_risk_signal, dict)
                                else {}
                            ),
                            "pnl_ratio": float(pnl_ratio),
                            "priority_key": self._build_sell_priority_sort_key(
                                signal=str(signal),
                                pnl_ratio=float(pnl_ratio),
                                desired_sell_value=float(trade_value),
                            ),
                        }
                    )
                    continue
                target_value_to_buy = float(max(0.0, total_pv * max(0.0, ratio_delta)))
                if ratio_delta <= 0.0:
                    invalid_count += 1
                    self._record_trade(
                        trades=trades,
                        side="buy",
                        symbol=sym,
                        executed=False,
                        reason="max_position_reached",
                        slot_index=int(slot_idx),
                        target_bucket_id=target_bucket_id,
                        target_position_ratio=float(desired_target_ratio),
                        current_price=float(current_price),
                        trade_date=current_date.strftime("%Y-%m-%d") if current_date is not None else None,
                        pre_buy_balance=float(self._balance),
                        available_cash_before_request=None,
                        buy_lot_value=float(current_price * _A_SHARE_BUY_LOT_SIZE),
                        requested_buy_value=0.0,
                        requested_buy_shares=0.0,
                        buy_lot_size=int(_A_SHARE_BUY_LOT_SIZE),
                    )
                    continue
                if target_value_to_buy <= 0.0:
                    invalid_count += 1
                    self._record_trade(
                        trades=trades,
                        side="buy",
                        symbol=sym,
                        executed=False,
                        reason="no_cash",
                        slot_index=int(slot_idx),
                        target_bucket_id=target_bucket_id,
                        target_position_ratio=float(desired_target_ratio),
                        current_price=float(current_price),
                        trade_date=current_date.strftime("%Y-%m-%d") if current_date is not None else None,
                        pre_buy_balance=float(self._balance),
                        available_cash_before_request=None,
                        buy_lot_value=float(current_price * _A_SHARE_BUY_LOT_SIZE),
                        requested_buy_value=float(target_value_to_buy),
                        requested_buy_shares=0.0,
                        buy_lot_size=int(_A_SHARE_BUY_LOT_SIZE),
                    )
                    continue
                tradability = self._check_symbol_tradability(
                    symbol=str(sym),
                    side="buy",
                    current_step=int(self._current_step),
                    current_date=pd.Timestamp(current_date) if current_date is not None else None,
                    for_trade=True,
                )
                if not bool(tradability.get("is_tradable", True)):
                    invalid_count += 1
                    reasons = _list_or_empty(tradability.get("reasons"))
                    self._record_trade(
                        trades=trades,
                        side="buy",
                        symbol=sym,
                        executed=False,
                        reason=str(reasons[0] if reasons else "tradability_blocked"),
                        slot_index=int(slot_idx),
                        target_bucket_id=target_bucket_id,
                        target_position_ratio=float(desired_target_ratio),
                        current_price=float(current_price),
                        trade_date=current_date.strftime("%Y-%m-%d") if current_date is not None else None,
                        pre_buy_balance=float(self._balance),
                        available_cash_before_request=None,
                        buy_lot_value=float(current_price * _A_SHARE_BUY_LOT_SIZE),
                        requested_buy_value=float(target_value_to_buy),
                        requested_buy_shares=float(target_value_to_buy / current_price),
                        buy_lot_size=int(_A_SHARE_BUY_LOT_SIZE),
                        tradability_reasons=list(reasons),
                        tradability_details=_dict_or_empty(tradability.get("details")),
                    )
                    continue
                buy_requests.append(
                    {
                        "symbol": str(sym),
                        "slot_index": int(slot_idx),
                        "target_bucket_id": target_bucket_id,
                        "target_position_ratio": float(desired_target_ratio),
                        "requested_value": float(target_value_to_buy),
                        "current_price": float(current_price),
                        "current_date": pd.Timestamp(current_date) if current_date is not None else None,
                    }
                )

        lot_size = int(max(1, int(_A_SHARE_BUY_LOT_SIZE)))
        for req in buy_requests:
            sym = str(req.get("symbol") or "")
            env = self._get_or_create_symbol_env(sym)
            close_price = self._get_step_price(
                env=env,
                current_step=int(self._current_step),
                for_trade=True,
                price_field="close",
            )
            if close_price <= 0.0:
                raise RuntimeError(f"new_position_valuation_close_missing:{sym}")
        for req in buy_requests:
            req["buy_diag_index"] = int(
                self._record_buy_execution_request(
                    requested_value=_safe_float_default(req.get("requested_value"), 0.0)
                )
            )

        pre_execution_risk_response_summary, pre_execution_risk_pressure_reward_adjustment_raw = self._build_risk_pressure_summary(
            slot_action_plans=list(slot_action_plans),
        )
        self._record_risk_response_from_pressure_summary(
            risk_pressure_summary=dict(pre_execution_risk_response_summary),
        )

        sell_requests_sorted = sorted(
            list(sell_requests),
            key=lambda item: tuple(_list_or_empty(item.get("priority_key")) or (9, 0.0, 0.0)),
        )
        turnover_value = _helper_execute_sell_requests(
            env=self,
            sell_requests_sorted=sell_requests_sorted,
            trades=trades,
            turnover_value=float(turnover_value),
            lot_size=int(lot_size),
        )

        buy_execution_result = _helper_execute_buy_requests(
            env=self,
            buy_requests=buy_requests,
            slot_action_plans=slot_action_plans,
            trades=trades,
            invalid_count=int(invalid_count),
            turnover_value=float(turnover_value),
            lot_size=int(lot_size),
        )
        invalid_count = int(buy_execution_result.get("invalid_count") or 0)
        turnover_value = _safe_float_default(buy_execution_result.get("turnover_value"), 0.0)
        allocation_scale = _safe_float_default(buy_execution_result.get("allocation_scale"), 0.0)
        base_allocation_scale = _safe_float_default(buy_execution_result.get("base_allocation_scale"), 0.0)
        risk_cash_reserve_ratio = _safe_float_default(buy_execution_result.get("risk_cash_reserve_ratio"), 0.0)
        risk_buy_scale_cap_hint = _safe_float_default(buy_execution_result.get("risk_buy_scale_cap_hint"), 1.0)
        reserved_cash_target = _safe_float_default(buy_execution_result.get("reserved_cash_target"), 0.0)
        pre_buy_balance = _safe_float_default(buy_execution_result.get("pre_buy_balance"), 0.0)
        buy_side_risk_controls = _dict_or_empty(buy_execution_result.get("buy_side_risk_controls"))

        portfolio_value = self._get_total_portfolio_value(
            current_step=int(self._current_step),
            for_trade=True,
            price_field="close",
        )
        self._performance_history.append(float(portfolio_value))
        pv_prev = (
            float(self._performance_history[-2])
            if len(self._performance_history) > 1
            else float(self._initial_balance)
        )
        pv_curr = float(portfolio_value)
        mode = _normalize_reward_mode(self._reward_mode)
        if mode in (RL_REWARD_MODE_FORMAL, RL_REWARD_MODE_NET_FEE, RL_REWARD_MODE_LOG_RETURN):
            eps = 1e-12
            reward = float(np.log(max(pv_curr, eps) / max(pv_prev, eps)))
        else:
            daily_return = (pv_curr / (pv_prev if pv_prev != 0.0 else 1.0)) - 1.0
            volatility = float(np.std(self._performance_history)) if len(self._performance_history) > 1 else 0.0
            reward = float(daily_return / (volatility + 1e-6))
        market_return_reward = float(reward)
        estimated_fee_value = 0.0
        estimated_fee_ratio = 0.0
        fee_reward_model = "disabled"
        fee_reward_penalty = 0.0
        if mode == RL_REWARD_MODE_NET_FEE and pv_prev > 0.0:
            estimated_fee_value = float(_eval_estimate_executed_trade_fees_reward(trades))
            estimated_fee_ratio = float(estimated_fee_value / pv_prev)
            fee_reward_model = "broker_min5_v1"
            fee_reward_penalty = 0.0
        turnover_reward_penalty = 0.0
        if float(self._turnover_penalty_coef) > 0.0 and pv_prev > 0.0:
            turnover_reward_penalty = float(self._turnover_penalty_coef) * float(turnover_value / pv_prev)
            reward -= float(turnover_reward_penalty)
        invalid_action_reward_penalty = 0.0
        if float(self._invalid_action_penalty) > 0.0 and int(invalid_count) > 0:
            invalid_action_reward_penalty = float(self._invalid_action_penalty) * float(invalid_count)
            reward -= float(invalid_action_reward_penalty)
        risk_pressure_summary = dict(pre_execution_risk_response_summary)
        risk_pressure_reward_adjustment_raw = float(pre_execution_risk_pressure_reward_adjustment_raw)
        risk_pressure_reward_adjustment = float(
            float(risk_pressure_reward_adjustment_raw) * float(self._risk_pressure_reward_scale)
        )
        self._last_risk_pressure_summary = dict(risk_pressure_summary)
        self._last_risk_pressure_reward_adjustment_raw = float(risk_pressure_reward_adjustment_raw)
        self._last_risk_pressure_reward_adjustment = float(risk_pressure_reward_adjustment)
        reward += float(risk_pressure_reward_adjustment)
        current_symbol_views = self._collect_state_symbol_views(current_step=int(self._current_step), for_trade=True)
        holding_style_summary = self._build_holding_style_summary_from_symbol_views(current_symbol_views)
        self._last_holding_style_summary = dict(holding_style_summary)
        holding_count_penalty = _safe_float_default(holding_style_summary.get("holding_count_penalty"), 0.0)
        if holding_count_penalty > 0.0:
            reward -= float(holding_count_penalty)

        episode_metrics_payload = dict(self.get_performance_metrics()) if done else {}

        if done:
            self._balance = float(portfolio_value)
            for sym in list(self._positions.keys()):
                self._positions[sym] = 0.0
                self._avg_costs[sym] = 0.0
                self._purchase_dates[sym] = []

        if self._emit_step_info:
            info = _helper_build_step_info_payload(
                env=self,
                env_family=_SEAT_ENV_FAMILY_ID,
                trades=trades,
                invalid_count=int(invalid_count),
                turnover_value=float(turnover_value),
                estimated_fee_value=float(estimated_fee_value),
                estimated_fee_ratio=float(estimated_fee_ratio),
                fee_reward_model=str(fee_reward_model),
                market_return_reward=float(market_return_reward),
                fee_reward_penalty=float(fee_reward_penalty),
                turnover_reward_penalty=float(turnover_reward_penalty),
                invalid_action_reward_penalty=float(invalid_action_reward_penalty),
                slot_action_plans=slot_action_plans,
                allocation_scale=float(allocation_scale),
                base_allocation_scale=float(base_allocation_scale),
                buy_requests=buy_requests,
                risk_cash_reserve_ratio=float(risk_cash_reserve_ratio),
                risk_buy_scale_cap_hint=float(risk_buy_scale_cap_hint),
                reserved_cash_target=float(reserved_cash_target),
                pre_buy_balance=float(pre_buy_balance),
                buy_side_risk_controls=buy_side_risk_controls,
                sell_requests_sorted=sell_requests_sorted,
                risk_pressure_summary=dict(risk_pressure_summary),
                risk_pressure_reward_adjustment_raw=float(risk_pressure_reward_adjustment_raw),
                risk_pressure_reward_adjustment=float(risk_pressure_reward_adjustment),
                holding_style_summary=dict(holding_style_summary),
                holding_count_penalty=float(holding_count_penalty),
                done=bool(done),
                episode_metrics_payload=episode_metrics_payload,
            )
        elif done:
            info = {"episode_metrics": dict(episode_metrics_payload)}
        else:
            info = {}
        self._current_step = int(next_step)
        if (
            not done
            and self._active_symbol_permutation_policy == ACTIVE_SYMBOL_PERMUTATION_STEP_CYCLIC
            and len(self._active_symbols) > 1
        ):
            self._active_symbols = self._active_symbols[1:] + self._active_symbols[:1]
            self._last_active_symbols_snapshot = list(self._active_symbols)
        elif (
            not done
            and self._active_symbol_permutation_policy
            == ACTIVE_SYMBOL_PERMUTATION_SELECTOR_DAILY_HELD_FIRST
        ):
            self._active_symbols = self._project_daily_selector_active_symbols(
                current_step=int(self._current_step)
            )
            self._last_active_symbols_snapshot = list(self._active_symbols)
            self._clear_episode_dynamic_caches()
        return self._build_state(), float(reward), bool(done), False, info

    def get_performance_metrics(self) -> JsonDict:
        if not self._performance_history:
            return {
                "max_drawdown": 0.0,
                "profitability": 0.0,
                "risk_adjusted_return": 0.0,
                "win_rate": 0.0,
            }
        performance_curve = [float(self._initial_balance), *[float(v) for v in self._performance_history]]
        returns = pd.Series(performance_curve, dtype=float).pct_change().dropna()
        profitability = (float(self._performance_history[-1]) / float(self._initial_balance)) - 1.0
        sharpe_ratio = (
            returns.mean() / (returns.std() + 1e-6) * np.sqrt(252) if returns.std() > 0 else 0.0
        )
        cumulative = pd.Series(performance_curve, dtype=float)
        peak = cumulative.cummax()
        drawdown = (cumulative - peak) / peak
        max_drawdown = float(drawdown.min()) if not drawdown.empty else 0.0
        win_rate = float((returns > 0).sum() / len(returns)) if len(returns) > 0 else 0.0
        buy_summary = self._build_buy_execution_summary()
        bucket_summary = self._build_bucket_action_summary()
        sell_summary = self._build_sell_execution_summary()
        risk_response_summary = self._build_risk_response_summary()
        cash_reserve_summary = self._build_cash_reserve_summary()
        holding_periods_days: list[float] = [float(v) for v in list(self._episode_holding_periods_days)]
        current_ts = self._get_current_step_date()
        for lots in list(self._purchase_dates.values()):
            if not isinstance(lots, list):
                continue
            for raw_lot_date, _raw_lot_shares in lots:
                try:
                    lot_ts = pd.Timestamp(raw_lot_date)
                except (TypeError, ValueError):
                    continue
                if pd.isna(lot_ts):
                    continue
                if current_ts is None:
                    continue
                holding_days = float(max(0.0, float((pd.Timestamp(current_ts) - lot_ts).days)))
                holding_periods_days.append(holding_days)
        position_holding_days_mean = (
            float(np.mean(np.asarray(holding_periods_days, dtype=float))) if holding_periods_days else 0.0
        )
        position_holding_days_p50 = (
            float(np.quantile(np.asarray(holding_periods_days, dtype=float), 0.50)) if holding_periods_days else 0.0
        )
        position_holding_days_p75 = (
            float(np.quantile(np.asarray(holding_periods_days, dtype=float), 0.75)) if holding_periods_days else 0.0
        )
        position_holding_days_p95 = (
            float(np.quantile(np.asarray(holding_periods_days, dtype=float), 0.95)) if holding_periods_days else 0.0
        )
        portfolio_value_history = [float(v) for v in self._performance_history]
        sell_by_signal = _dict_or_empty(sell_summary.get("by_signal"))
        out: JsonDict = {
            "profitability": float(profitability),
            "risk_adjusted_return": float(sharpe_ratio),
            "max_drawdown": float(max_drawdown),
            "win_rate": float(win_rate),
            "positive_day_rate": float(win_rate),
            "trade_win_rate": (
                _safe_float_default(sell_summary.get("trade_win_rate"), 0.0)
                if sell_summary.get("trade_win_rate") is not None
                else 0.0
            ),
            "buy_request_count": _safe_int_default(buy_summary.get("buy_request_count")),
            "buy_trade_count": _safe_int_default(buy_summary.get("buy_trade_count")),
            "buy_partial_fill_count": _safe_int_default(buy_summary.get("buy_partial_fill_count")),
            "buy_zero_fill_count": _safe_int_default(buy_summary.get("buy_zero_fill_count")),
            "buy_lot_size_adjusted_count": _safe_int_default(buy_summary.get("buy_lot_size_adjusted_count")),
            "buy_lot_size_blocked_count": _safe_int_default(buy_summary.get("buy_lot_size_blocked_count")),
            "buy_requested_value_total": buy_summary.get("requested_value_total"),
            "buy_executed_value_total": buy_summary.get("executed_value_total"),
            "buy_fill_ratio_total": buy_summary.get("fill_ratio_total"),
            "buy_execution_summary": dict(buy_summary),
            "cash_reserve_step_count": _safe_int_default(cash_reserve_summary.get("step_count")),
            "cash_reserve_pressured_step_count": _safe_int_default(cash_reserve_summary.get("pressured_step_count")),
            "cash_reserve_ratio_mean": cash_reserve_summary.get("cash_reserve_ratio_mean"),
            "reserved_cash_target_mean": cash_reserve_summary.get("reserved_cash_target_mean"),
            "deployable_cash_target_hint_mean": cash_reserve_summary.get("deployable_cash_target_hint_mean"),
            "cash_reserve_summary": dict(cash_reserve_summary),
            "sell_trade_count": _safe_int_default(sell_summary.get("sell_trade_count")),
            "sell_stop_loss_count": _safe_int_default(sell_by_signal.get("stop_loss")),
            "sell_take_profit_count": _safe_int_default(sell_by_signal.get("take_profit")),
            "sell_rebalance_count": _safe_int_default(sell_by_signal.get("rebalance")),
            "sell_realized_pnl_ratio_mean": sell_summary.get("realized_pnl_ratio_mean"),
            "sell_stop_loss_realized_pnl_ratio_mean": sell_summary.get("stop_loss_realized_pnl_ratio_mean"),
            "sell_take_profit_realized_pnl_ratio_mean": sell_summary.get("take_profit_realized_pnl_ratio_mean"),
            "sell_rebalance_realized_pnl_ratio_mean": sell_summary.get("rebalance_realized_pnl_ratio_mean"),
            "sell_execution_summary": dict(sell_summary),
            "avg_holding_period": float(position_holding_days_mean),
            "position_holding_days_mean": float(position_holding_days_mean),
            "position_holding_days_p50": float(position_holding_days_p50),
            "position_holding_days_p75": float(position_holding_days_p75),
            "position_holding_days_p95": float(position_holding_days_p95),
            "position_holding_days_sample_count": int(len(holding_periods_days)),
            "portfolio_value_history": list(portfolio_value_history),
            "risk_response_summary": dict(risk_response_summary),
            "risk_manager_runtime_state": dict(self._build_runtime_risk_manager_state_summary()),
            "preferred_holding_count_min": self._preferred_holding_count_min,
            "preferred_holding_count_max": self._preferred_holding_count_max,
            "holding_count_penalty_coef": float(self._holding_count_penalty_coef),
            "holding_style_last_band_status": str((self._last_holding_style_summary or {}).get("band_status") or "unconfigured"),
            "holding_style_last_distance": _safe_int_default(
                self._last_holding_style_summary.get("holding_count_distance")
            ),
            "holding_style_last_penalty": _safe_float_default(
                self._last_holding_style_summary.get("holding_count_penalty"),
                0.0,
            ),
            "holding_style_last_concentration_hhi": _safe_float_default(
                self._last_holding_style_summary.get("seat_position_concentration_hhi"),
                0.0,
            ),
            "risk_pressure_last_stop_loss_count": _safe_int_default(
                self._last_risk_pressure_summary.get("stop_loss_count")
            ),
            "risk_pressure_last_take_profit_count": _safe_int_default(
                self._last_risk_pressure_summary.get("take_profit_count")
            ),
            "risk_pressure_last_reward_adjustment_raw": float(self._last_risk_pressure_reward_adjustment_raw or 0.0),
            "risk_pressure_last_reward_adjustment": float(self._last_risk_pressure_reward_adjustment or 0.0),
        }
        if isinstance(bucket_summary, dict) and bucket_summary:
            out["bucket_action_summary"] = dict(bucket_summary)
        return out

    def _build_runtime_risk_manager_state_summary(self) -> JsonDict:
        per_symbol: dict[str, JsonDict] = {}
        has_error = False
        for sym in self._active_symbols[: int(self._seat_symbol_count)]:
            env = self._get_or_create_symbol_env(sym)
            row = _extract_runtime_risk_meta_from_env(env)
            payload: JsonDict = {
                "status": str(row.get("runtime_state_status") or "unknown"),
                "error": row.get("runtime_state_error"),
            }
            per_symbol[str(sym)] = payload
            if str(payload.get("status") or "") == "error":
                has_error = True
        return {
            "has_error": bool(has_error),
            "per_symbol": dict(per_symbol),
        }
