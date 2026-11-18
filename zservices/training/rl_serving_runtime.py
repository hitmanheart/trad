"""
文件路径：zservices/training/rl_serving_runtime.py
文件名：rl_serving_runtime.py
文件职责：
- 复用正式 RL runtime 的 env / observation / action contract，为 trader incumbent 提供 live serving；
- 只读取本地 registry / manifest / 模型工件；
- 输出"按席位当前状态推理后的目标仓位候选行"，不直接改 team fusion。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from copy import deepcopy
from pathlib import Path
from typing import Protocol, SupportsFloat, SupportsIndex, SupportsInt, runtime_checkable

import pandas as pd

from share.contracts.market_env_contracts import (
    D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES,
    D1_MARKET_ENV_RAW_FACTS_WITH_BREADTH_FEATURE_NAMES,
)
from share.contracts.model_version_contracts import (
    RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE,
    RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE,
    RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE,
    RL_OBSERVATION_SCHEMA_VERSION_HOLDING_AGE_CANDIDATE,
    get_rl_observation_schema_lifecycle_for_trader,
)
from share.contracts.trading_signal_contracts import BUY_QUANTITY_CONTRACT_VERSION
from zinfra.persistence.filesystem_model_persistence import FileSystemModelPersistence
from zinfra.persistence.model_persistence_factory import resolve_model_persistence_factory
from zservices.training.rl_serving_runtime_observation import (
    TraderRlServingRuntimeError as TraderRlServingRuntimeError,
    align_serving_symbol_frames,
    apply_live_state_to_seat_env,
    bind_serving_sector_calibration,
    build_live_seat_runtime_state,
    clone_symbol_to_df_frames as _clone_symbol_to_df_frames,
    frame_trade_dates_for_market_env as _frame_trade_dates_for_market_env,
    get_bound_serving_policy_snapshot,
    get_bound_serving_risk_snapshot,
    prepare_serving_symbol_frames,
    required_market_env_feature_names_for_serving as _required_market_env_feature_names_for_serving,
)
from zservices.training.rl_training_runtime_env import _normalize_action_ids, _normalize_target_position_ratios
from zservices.training.rl_training_runtime_helpers import _extract_runtime_risk_meta_from_env
from zservices.training.rl_training_runtime_market_env import (
    _attach_market_env_feature_frame_to_symbol_map,
    _build_market_env_feature_frame_for_symbol_map,
    resolve_market_env_feature_range_start,
)
from zservices.training.rl_training_runtime_observation import (
    _DEFAULT_SEAT_SYMBOL_COUNT,
    _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID,
    _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID,
    _SEAT_ENV_FAMILY_ID,
    _assert_observation_vector_matches_contract,
    _build_runtime_observation_contract,
    _normalize_seat_target_position_buckets,
    _resolve_action_space_family,
    _resolve_env_family,
    _resolve_observation_profile,
)
from zservices.training.rl_training_runtime_seat_env import _SeatPortfolioEnv

_STRICT_SIGNATURE_KEYS = (
    "observation_schema_version",
    "feature_set_id",
    "buy_quantity_contract_version",
    "env_family",
    "action_space_family",
    "seat_symbol_count",
)

_INPUT_ABLATION_ROW_COMPARE_FIELDS = (
    "symbol",
    "slot_index",
    "target_position",
    "target_position_ratio_raw",
    "target_bucket_id",
    "current_position",
    "delta_target_position",
    "action_hint",
    "seat_action_mode",
    "seat_state_applied",
    "seat_budget_ok",
    "budget_block_reason",
    "approved_buying_power",
    "deployable_cash",
    "cash_reserve_ratio_hint",
    "confidence",
    "local_urgency_before_rebalance_scheduler",
    "local_urgency_source",
    "raw_strength",
    "effective_selection_score",
    "has_position",
    "sellable_shares",
    "locked_shares_today",
    "avg_cost",
    "reasoning",
)

_INPUT_ABLATION_ALLOWED_ROW_DIFF_FIELDS: dict[str, set[str]] = {
    "selection_scores_raw": set(),
    "effective_scores": {
        "confidence",
        "raw_strength",
        "effective_selection_score",
    },
    "ranked_symbols": set(),
}
_EFFECTIVE_SCORES_RANK_BASED_POLICY = "rank_based_effective_score_v1"
_SERVING_BUNDLE_CACHE: dict[tuple[object, ...], JsonDict] = {}
_SERVING_BUNDLE_CACHE_MAX_SIZE = 16
_RESEARCH_ONLY_OBSERVATION_SCHEMA_FLAG = "research_only_observation_schema_version"
_RESEARCH_ONLY_OVERRIDE_REGISTRY_FILENAME = "trader_rl_serving_registry_override.json"
_RESEARCH_CANDIDATE_BUDGET_FILTER_FLAG = "research_candidate_budget_prelimit_v1"
_SAFE_FLOAT_EXCEPTIONS = (TypeError, ValueError)
_READ_JSON_DICT_EXCEPTIONS = (
    OSError,
    UnicodeDecodeError,
    json.JSONDecodeError,
    TypeError,
    ValueError,
)
_SIGNATURE_VALUE_PARSE_EXCEPTIONS = (TypeError, ValueError)
_RESEARCH_CANDIDATE_PURCHASE_LOTS_EXCEPTIONS = (TypeError, AttributeError)
_RESEARCH_CANDIDATE_DATE_PARSE_EXCEPTIONS = (TypeError, ValueError, AttributeError)
_RESEARCH_CANDIDATE_BEHAVIOR_EXCEPTIONS = (
    ImportError,
    AttributeError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)
JsonDict = dict[str, object]
JsonRows = list[JsonDict]
SymbolDataFrames = dict[str, pd.DataFrame]


@runtime_checkable
class _PredictModel(Protocol):
    def predict(self, observation: object, *, deterministic: bool) -> tuple[object, object]: ...


def _safe_float(value: object, default: float = 0.0) -> float:
    if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
        return float(default)
    try:
        if value in {None, ""}:
            return float(default)
        return float(value)
    except _SAFE_FLOAT_EXCEPTIONS:
        return float(default)


def _as_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _safe_int_or_none(value: object) -> int | None:
    if not isinstance(value, (str, bytes, bytearray, SupportsInt, SupportsIndex)):
        return None
    try:
        return int(value)
    except _SIGNATURE_VALUE_PARSE_EXCEPTIONS:
        return None


def _safe_int_or_default(value: object, default: int = 0) -> int:
    parsed = _safe_int_or_none(value)
    return int(parsed) if parsed is not None else int(default)


def _nested_mapping_dict(value: Mapping[str, Mapping[str, object]] | None) -> dict[str, JsonDict]:
    return {str(key): dict(row) for key, row in dict(value or {}).items() if isinstance(row, Mapping)}


def _clamp01(value: object) -> float:
    return float(max(0.0, min(1.0, _safe_float(value, 0.0))))


def _round_shadow_value(value: object) -> object:
    if isinstance(value, float):
        return round(float(value), 8)
    return value


def _attach_manifest_bound_market_env_features_for_serving(
    *,
    bundle: Mapping[str, object],
    data_manager: object | None,
    symbol_to_df: Mapping[str, pd.DataFrame],
    observation_switches: Mapping[str, object],
    as_of_date: str | None = None,
) -> tuple[SymbolDataFrames, JsonDict]:
    safe_frames = _clone_symbol_to_df_frames(symbol_to_df)
    meta = _as_dict(bundle.get("meta"))
    raw_observation_contract = _as_dict(meta.get("observation_contract"))
    feature_group_counts = _as_dict(raw_observation_contract.get("feature_group_counts"))
    market_env_declared = bool(
        meta.get("enable_market_env_features") is True
        or _safe_int_or_default(feature_group_counts.get("market_env"), 0) > 0
    )
    if not bool(observation_switches.get("enable_market_env_features")) or not market_env_declared:
        return safe_frames, {"status": "disabled"}
    if not safe_frames:
        raise TraderRlServingRuntimeError("market_env_symbol_frames_empty")

    feature_meta = _as_dict(meta.get("market_env_features"))
    model_version_id = str(meta.get("market_env_model_version_id") or "").strip()
    index_symbol = str(feature_meta.get("index_symbol") or "").strip()
    lookback_days = _safe_int_or_default(feature_meta.get("lookback_days"), 0)
    if not model_version_id:
        raise TraderRlServingRuntimeError("market_env_model_version_id_missing")
    if not index_symbol:
        raise TraderRlServingRuntimeError("market_env_index_symbol_missing")
    if lookback_days <= 0:
        raise TraderRlServingRuntimeError("market_env_lookback_days_invalid")
    if feature_meta.get("enabled_effective") is not True:
        raise TraderRlServingRuntimeError("market_env_manifest_effective_state_not_ready")

    dates_by_symbol = {
        str(symbol): _frame_trade_dates_for_market_env(symbol=str(symbol), frame=frame)
        for symbol, frame in safe_frames.items()
    }
    if str(as_of_date or "").strip():
        serving_as_of = pd.Timestamp(str(as_of_date)).normalize()
        required_start_date = resolve_market_env_feature_range_start(
            serving_as_of, lookback_days
        ).date().isoformat()
        required_end_date = serving_as_of.date().isoformat()
    else:
        required_start_date = min(dates.min() for dates in dates_by_symbol.values()).date().isoformat()
        required_end_date = max(dates.max() for dates in dates_by_symbol.values()).date().isoformat()
    if data_manager is None:
        raise TraderRlServingRuntimeError("market_env_data_manager_missing")
    market_env_frame, load_diag = _build_market_env_feature_frame_for_symbol_map(
        symbol_map=dict(safe_frames),
        data_manager=data_manager,
        market_env_service=None,
        index_symbol=str(index_symbol),
        lookback_days=int(lookback_days),
        market_env_model_version_id=str(model_version_id),
        enable_market_env_raw_facts=bool(observation_switches.get("enable_market_env_raw_facts")),
        enable_market_env_raw_breadth=bool(observation_switches.get("enable_market_env_raw_breadth")),
        required_start_date=str(required_start_date),
        required_end_date=str(required_end_date),
    )
    if market_env_frame.empty or str(load_diag.get("model_version_id") or "") != model_version_id:
        reason = str(load_diag.get("status") or "bound_market_env_daily_facts_not_ready")
        raise TraderRlServingRuntimeError(f"market_env_bound_facts_not_ready:{reason}")

    required_feature_names = _required_market_env_feature_names_for_serving(
        meta=dict(meta),
        observation_switches=dict(observation_switches),
    )
    probe_feature_names = [
        str(value).strip()
        for value in _list_or_empty(_as_dict(meta.get("market_env_probe_features")).get("feature_names"))
        if str(value).strip()
    ]
    source_required_names = tuple(
        name
        for name in required_feature_names
        if name not in D1_MARKET_ENV_RAW_FACTS_WITH_BREADTH_FEATURE_NAMES
        or name in D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES
    )
    missing_source_features = [name for name in source_required_names if name not in market_env_frame.columns]
    if missing_source_features:
        raise TraderRlServingRuntimeError(
            "market_env_bound_facts_features_missing:" + ",".join(missing_source_features)
        )
    available_dates = pd.DatetimeIndex(market_env_frame.index).normalize().unique()
    for symbol, dates in dates_by_symbol.items():
        requested_dates = pd.DatetimeIndex(dates).normalize().unique()
        missing_dates = requested_dates.difference(available_dates)
        if len(missing_dates):
            missing_text = ",".join(str(value.date()) for value in missing_dates[:5])
            raise TraderRlServingRuntimeError(
                f"market_env_bound_facts_dates_missing:{symbol}:{missing_text}"
            )
        aligned = market_env_frame.reindex(requested_dates)
        if bool(aligned[list(source_required_names)].isna().any(axis=None)):
            raise TraderRlServingRuntimeError(f"market_env_bound_facts_coverage_incomplete:{symbol}")

    attached, attach_diag = _attach_market_env_feature_frame_to_symbol_map(
        symbol_map=dict(safe_frames),
        market_env_frame=market_env_frame,
        probe_feature_names=(probe_feature_names if bool(observation_switches.get("enable_market_env_probe_features")) else None),
        enable_market_env_raw_facts=bool(observation_switches.get("enable_market_env_raw_facts")),
        enable_market_env_raw_breadth=bool(observation_switches.get("enable_market_env_raw_breadth")),
    )
    if bool(observation_switches.get("enable_market_env_raw_breadth")) and str(
        load_diag.get("raw_breadth_history_status") or ""
    ) != "ready":
        raise TraderRlServingRuntimeError("market_env_raw_breadth_not_ready")
    for symbol, frame in attached.items():
        missing_attached_features = [name for name in required_feature_names if name not in frame.columns]
        if missing_attached_features:
            raise TraderRlServingRuntimeError(
                f"market_env_attached_features_missing:{symbol}:" + ",".join(missing_attached_features)
            )
        if bool(frame[list(required_feature_names)].isna().any(axis=None)):
            raise TraderRlServingRuntimeError(f"market_env_attached_features_invalid:{symbol}")
    return attached, {
        "status": "ready",
        "binding_semantics": "immutable_training_model_version_read",
        "model_version_id": str(model_version_id),
        "index_symbol": str(index_symbol),
        "lookback_days": int(lookback_days),
        "required_start_date": str(required_start_date),
        "required_end_date": str(required_end_date),
        "injected_feature_count": int(len(required_feature_names)),
        "source_path": str(load_diag.get("path") or ""),
    }


def _attach_distribution_risk_candidate_features_for_serving(
    *,
    symbol_to_df: Mapping[str, pd.DataFrame],
    runtime_root: str | Path,
) -> SymbolDataFrames:
    try:
        from zservices.providers.distribution_risk_feature_provider import (
            DistributionRiskFeatureProvider,
        )

        provider = DistributionRiskFeatureProvider(runtime_root=runtime_root)
    except _READ_JSON_DICT_EXCEPTIONS:
        return dict(symbol_to_df or {})
    except (ImportError, AttributeError, RuntimeError):
        return dict(symbol_to_df or {})
    out = dict(symbol_to_df or {})
    for sym, value in list(out.items()):
        if not isinstance(value, pd.DataFrame):
            continue
        try:
            out[str(sym)] = provider.attach_distribution_risk_features_to_stock_df(
                stock_df=value,
                symbol=str(sym),
            )
        except (OSError, RuntimeError, TypeError, ValueError, AttributeError, KeyError):
            out[str(sym)] = value
    return out


def sanitize_portfolio_context_for_rl(portfolio_context: Mapping[str, object] | None) -> JsonDict:
    payload = portfolio_context if isinstance(portfolio_context, Mapping) else {}
    out: JsonDict = {}
    seat_state_snapshot = payload.get("seat_state_snapshot")
    if isinstance(seat_state_snapshot, dict):
        out["seat_state_snapshot"] = deepcopy(seat_state_snapshot)
    return out


def build_portfolio_context_guard_summary(
    portfolio_context: Mapping[str, object] | None,
    sanitized_portfolio_context: Mapping[str, object] | None = None,
) -> JsonDict:
    raw = portfolio_context if isinstance(portfolio_context, Mapping) else {}
    safe = (
        sanitized_portfolio_context
        if isinstance(sanitized_portfolio_context, Mapping)
        else sanitize_portfolio_context_for_rl(dict(raw))
    )
    input_keys = sorted(str(key) for key in raw.keys())
    kept_keys = sorted(str(key) for key in safe.keys())
    dropped_keys = sorted(str(key) for key in raw.keys() if str(key) not in set(kept_keys))
    return {
        "status": "ready",
        "policy": "seat_state_snapshot_only_v1",
        "input_keys": list(input_keys),
        "kept_keys": list(kept_keys),
        "dropped_keys": list(dropped_keys),
        "dropped_terminal_like_keys": [
            str(key)
            for key in dropped_keys
            if any(
                token in str(key).lower()
                for token in (
                    "team",
                    "promotion",
                    "capital",
                    "gate",
                    "market_env",
                    "posterior",
                    "sizing",
                    "order",
                    "position",
                    "target",
                    "desired_delta",
                    "final",
                    "policy_entry",
                    "schedule",
                    "execution",
                    "reward",
                    "observation",
                    "action_space",
                    "training_label",
                    "serving_default",
                )
            )
        ],
    }


def _normalize_input_ablation_row(row: Mapping[str, object] | None) -> JsonDict:
    payload = dict(row or {}) if isinstance(row, Mapping) else {}
    return {
        str(key): _round_shadow_value(payload.get(key))
        for key in _INPUT_ABLATION_ROW_COMPARE_FIELDS
    }


def _normalize_input_ablation_projection(projection: Mapping[str, object] | None) -> JsonDict:
    payload = dict(projection or {}) if isinstance(projection, Mapping) else {}
    keys = (
        "status",
        "reason",
        "held_symbol_count",
        "projected_symbol_count",
        "seat_symbol_count",
        "held_symbols",
        "ranked_symbol_count",
        "new_candidate_slots_available",
        "selected_ranked_symbol_count",
        "dropped_ranked_symbol_count",
        "dropped_ranked_symbols_sample",
        "projection_loss_status",
    )
    return {
        str(key): payload.get(key)
        for key in keys
    }


def _derive_ranked_symbols_shadow_order(
    *,
    effective_scores: dict[str, float] | None,
    selection_scores_raw: dict[str, float] | None,
    symbol_to_df: Mapping[str, object] | None,
) -> list[str]:
    effective = {str(sym): float(value or 0.0) for sym, value in dict(effective_scores or {}).items() if str(sym).strip()}
    raw_scores = {
        str(sym): float(value or 0.0)
        for sym, value in dict(selection_scores_raw or {}).items()
        if str(sym).strip()
    }
    available_symbols = sorted({str(sym) for sym in dict(symbol_to_df or {}).keys() if str(sym).strip()})
    decorated: list[tuple[int, float, float, str]] = []
    for sym in available_symbols:
        has_any_score = sym in effective or sym in raw_scores
        decorated.append(
            (
                0 if has_any_score else 1,
                -float(effective.get(sym, 0.0)),
                -float(raw_scores.get(sym, 0.0)),
                str(sym),
            )
        )
    decorated.sort()
    return [str(sym) for *_prefix, sym in decorated]


def derive_ranked_symbols_candidate_order(
    *,
    effective_scores: dict[str, float] | None,
    selection_scores_raw: dict[str, float] | None,
    symbol_to_df: Mapping[str, object] | None,
) -> list[str]:
    return _derive_ranked_symbols_shadow_order(
        effective_scores=dict(effective_scores or {}),
        selection_scores_raw=dict(selection_scores_raw or {}),
        symbol_to_df=dict(symbol_to_df or {}),
    )


def _derive_rank_based_effective_scores(*, ranked_symbols: list[str] | None) -> dict[str, float]:
    unique_symbols: list[str] = []
    seen: set[str] = set()
    for raw_symbol in list(ranked_symbols or []):
        symbol = str(raw_symbol or "").strip()
        if not symbol or symbol in seen:
            continue
        seen.add(symbol)
        unique_symbols.append(symbol)
    symbol_count = len(unique_symbols)
    if symbol_count <= 0:
        return {}
    return {
        symbol: float(round((symbol_count - index) / symbol_count, 6))
        for index, symbol in enumerate(unique_symbols)
    }


def derive_effective_scores_rank_based_candidate_scores(
    *,
    ranked_symbols: list[str] | None,
) -> dict[str, float]:
    return _derive_rank_based_effective_scores(ranked_symbols=list(ranked_symbols or []))


def _diff_input_ablation_row_fields(
    left: Mapping[str, object] | None,
    right: Mapping[str, object] | None,
) -> list[str]:
    left_row = _normalize_input_ablation_row(left)
    right_row = _normalize_input_ablation_row(right)
    return [
        str(key)
        for key in _INPUT_ABLATION_ROW_COMPARE_FIELDS
        if left_row.get(str(key)) != right_row.get(str(key))
    ]


def _derive_budget_block_reason(*, delta_target: float, approved_buying_power: float, deployable_cash: float) -> str | None:
    if float(delta_target) <= 0.0025:
        return None
    reasons: list[str] = []
    if float(approved_buying_power) <= 0.0:
        reasons.append("approved_buying_power_exhausted")
    if float(deployable_cash) <= 0.0:
        reasons.append("deployable_cash_exhausted")
    if not reasons:
        return None
    return "+".join(reasons)


def _resolve_seat_to_account_position_scale(
    *,
    portfolio_context: Mapping[str, object] | None,
    trader_type: str,
    seat_total_capital_estimate: float,
) -> tuple[float, float, str]:
    """Convert seat-local RL ratios only when the full named-seat snapshot is available."""
    payload = _as_dict(portfolio_context)
    snapshot = _as_dict(payload.get("seat_state_snapshot"))
    seats = _as_dict(snapshot.get("seats"))
    named_seat = _as_dict(seats.get(str(trader_type)))
    named_feature_snapshot = _as_dict(named_seat.get("feature_snapshot"))
    named_capital = float(
        max(
            0.0,
            _safe_float(named_feature_snapshot.get("total_capital_estimate"), seat_total_capital_estimate),
        )
    )
    if named_capital <= 0.0:
        named_capital = float(max(0.0, seat_total_capital_estimate))
    explicit_scale = _safe_float(
        named_seat.get("seat_to_account_position_scale"),
        -1.0,
    )
    if 0.0 < explicit_scale <= 1.0 and named_capital > 0.0:
        return (
            float(explicit_scale),
            float(named_capital / explicit_scale),
            "seat_snapshot_explicit_position_scale",
        )

    seat_capitals = [
        float(max(0.0, _safe_float(_as_dict(value.get("feature_snapshot")).get("total_capital_estimate"), 0.0)))
        for value in seats.values()
        if isinstance(value, Mapping)
    ]
    account_total = float(sum(value for value in seat_capitals if value > 0.0))
    if len(seat_capitals) < 2 or named_capital <= 0.0 or account_total <= 0.0:
        return 1.0, float(max(named_capital, seat_total_capital_estimate, 0.0)), "seat_snapshot_incomplete_legacy_ratio"
    return (
        float(_clamp01(named_capital / account_total)),
        float(account_total),
        "seat_snapshot_all_named_seats_total_capital_estimate",
    )


def _derive_seat_buy_delta_scale(
    *,
    slot_rows: list[Mapping[str, object]],
    position_rows: Mapping[str, object],
    approved_buying_power: float,
    deployable_cash: float,
    seat_total_capital_estimate: float,
) -> float:
    """Derive one shared scale so a seat cannot allocate its cash once per symbol."""
    seat_capital = float(max(0.0, seat_total_capital_estimate))
    desired_buy_ratio = 0.0
    for slot_row in slot_rows:
        row = _as_dict(slot_row)
        symbol = str(row.get("symbol") or "")
        current_position = float(
            _clamp01(_as_dict(position_rows.get(symbol)).get("current_position_ratio"))
        )
        target_position = float(_clamp01(row.get("target_position")))
        desired_buy_ratio += float(max(0.0, target_position - current_position))
    desired_buy_value = float(desired_buy_ratio * seat_capital)
    approved_buy_value = float(max(0.0, min(approved_buying_power, deployable_cash)))
    if desired_buy_value <= 0.0:
        return 1.0
    return float(_clamp01(approved_buy_value / desired_buy_value))


def _limit_seat_local_buy_target(
    *,
    target_position: float,
    current_position: float,
    seat_buy_delta_scale: float,
) -> tuple[float, float]:
    """Scale only a positive seat-local buy delta without turning an existing hold into a sell."""
    target = float(_clamp01(target_position))
    current = float(_clamp01(current_position))
    delta = float(target - current)
    if delta <= 0.0025:
        return target, 1.0
    buy_delta_scale = float(_clamp01(seat_buy_delta_scale))
    return float(current + delta * buy_delta_scale), float(buy_delta_scale)


def _derive_seat_action_mode(
    *,
    action_hint: str,
    has_position: bool,
    seat_budget_ok: bool,
    budget_block_reason: str | None,
    buy_delta_scale: float,
    seat_status: str,
    delta_target: float,
    target_position: float,
) -> str:
    action = str(action_hint or "hold").strip().lower()
    if action == "buy":
        if not seat_budget_ok or str(budget_block_reason or "").strip():
            return "blocked"
        normalized_status = str(seat_status or "").strip().lower()
        if float(buy_delta_scale) < 0.999999 or normalized_status not in {"", "unknown", "active"}:
            return "limited_buy"
        return "active_buy"
    if action == "reduce":
        return "held_reduce"
    if action == "sell":
        return "held_exit"
    if bool(has_position) or float(delta_target) < -0.0025:
        return "held_keep"
    return "blocked"


def _derive_urgency(
    *,
    action_hint: str,
    delta_target: float,
    runtime_max_position_size: float,
    target_position: float,
    current_position: float,
    seat_budget_ok: bool,
) -> float:
    action = str(action_hint or "hold").strip().lower()
    runtime_cap = float(max(1e-6, float(runtime_max_position_size or 0.0)))
    gap_ratio = float(min(1.0, abs(float(delta_target)) / runtime_cap))
    target_ratio = float(min(1.0, max(float(target_position), float(current_position)) / runtime_cap))
    base = 0.0
    if action == "buy":
        base = 0.40 + 0.45 * gap_ratio + 0.15 * target_ratio
        if not bool(seat_budget_ok):
            base = min(base, 0.15)
    elif action in {"reduce", "sell"}:
        base = 0.35 + 0.55 * gap_ratio + 0.10 * target_ratio
    return float(_clamp01(base))


def _read_json_dict(path: Path) -> JsonDict:
    try:
        if not path.exists():
            return {}
        payload = json.loads(path.read_text(encoding="utf-8"))
        return dict(payload) if isinstance(payload, dict) else {}
    except _READ_JSON_DICT_EXCEPTIONS:
        return {}


def _resolve_host_path(path: Path) -> Path:
    if path.exists():
        return path
    raw = str(path.as_posix())
    if raw.startswith("/app/"):
        alt = Path(raw.replace("/app/", "", 1))
        if alt.exists():
            return alt
    return path


def _path_fingerprint(path: Path) -> tuple[str, int, int, str] | tuple[str, str]:
    resolved = _resolve_host_path(path)
    try:
        stat = resolved.stat()
        digest = hashlib.sha256()
        with resolved.open("rb") as source:
            while chunk := source.read(1024 * 1024):
                digest.update(chunk)
        return (str(resolved.as_posix()), int(stat.st_mtime_ns), int(stat.st_size), digest.hexdigest())
    except OSError:
        return (str(resolved.as_posix()), "missing")


def _resolve_filesystem_persistence_for_entry(*, entry: Mapping[str, object]) -> FileSystemModelPersistence:
    base_dir = str(entry.get("model_artifact_store_base_dir") or "").strip()
    if not base_dir:
        return resolve_model_persistence_factory().get_filesystem_persistence()
    instance_suffix = hashlib.sha256(base_dir.encode("utf-8")).hexdigest()[:16]
    return resolve_model_persistence_factory().get_filesystem_persistence(
        base_dir=base_dir,
        instance_name=f"rl_serving:{instance_suffix}",
    )


def _resolve_filesystem_model_path(*, artifact_id: str, entry: Mapping[str, object]) -> Path:
    persistence = _resolve_filesystem_persistence_for_entry(entry=entry)
    if hasattr(persistence, "_get_model_path"):
        return persistence._get_model_path(str(artifact_id))  # noqa: SLF001
    return Path("models") / f"{str(artifact_id)}.zip"


def _clone_serving_bundle_for_use(bundle: Mapping[str, object], *, cache_hit: bool) -> JsonDict:
    cloned = dict(bundle)
    cloned["entry"] = _as_dict(bundle.get("entry"))
    cloned["manifest"] = _as_dict(bundle.get("manifest"))
    cloned["meta"] = _as_dict(bundle.get("meta"))
    cloned["signature"] = _as_dict(bundle.get("signature"))
    cloned["signature_summary"] = _as_dict(bundle.get("signature_summary"))
    cloned["observation_contract"] = _as_dict(bundle.get("observation_contract"))
    cloned["seat_target_position_buckets"] = _list_or_empty(bundle.get("seat_target_position_buckets"))
    cloned["serving_bundle_cache_hit"] = bool(cache_hit)
    return cloned


def _load_incumbent_entry(*, trader_type: str, registry_path: Path) -> JsonDict:
    payload = _read_json_dict(registry_path)
    incumbents = payload.get("incumbents") if isinstance(payload.get("incumbents"), dict) else {}
    row = incumbents.get(str(trader_type)) if isinstance(incumbents, dict) else None
    if not isinstance(row, dict):
        raise TraderRlServingRuntimeError(f"missing_incumbent:{trader_type}")
    return dict(row)


def _resolve_observation_contract(*, meta: Mapping[str, object], signature: Mapping[str, object]) -> JsonDict:
    raw_contract = meta.get("observation_contract")
    if isinstance(raw_contract, dict) and int(raw_contract.get("feature_count") or 0) > 0:
        return dict(raw_contract)
    profile = _resolve_observation_profile(meta)
    env_meta = _resolve_env_family(meta)
    seat_symbol_count = _safe_int_or_default(
        signature.get("seat_symbol_count") or env_meta.get("seat_symbol_count"),
        _DEFAULT_SEAT_SYMBOL_COUNT,
    )
    target_buckets = _normalize_seat_target_position_buckets(meta.get("seat_target_position_buckets"))
    return _build_runtime_observation_contract(
        enable_fundamental=bool(profile.get("enable_fundamental")),
        enable_sector_features=bool(profile.get("enable_sector_features")),
        enable_sector_weak_moneyflow_features=bool(profile.get("enable_sector_weak_moneyflow_features")),
        enable_sector_raw_facts=bool(profile.get("enable_sector_raw_facts")),
        enable_cyq_features=bool(profile.get("enable_cyq_features")),
        enable_market_env_features=bool(profile.get("enable_market_env_features")),
        enable_market_env_probe_features=bool(profile.get("enable_market_env_probe_features")),
        enable_market_env_raw_facts=bool(profile.get("enable_market_env_raw_facts")),
        enable_market_env_raw_breadth=bool(profile.get("enable_market_env_raw_breadth")),
        enable_market_env_global_once=bool(profile.get("enable_market_env_global_once")),
        enable_holding_age_context=bool(profile.get("enable_holding_age_context")),
        enable_execution_lot_context=bool(profile.get("enable_execution_lot_context")),
        enable_execution_quantity_context=bool(profile.get("enable_execution_quantity_context")),
        enable_stock_behavior_features=bool(profile.get("enable_stock_behavior_features")),
        enable_distribution_risk_candidate_features=bool(
            profile.get("enable_distribution_risk_candidate_features")
        ),
        env_family=str(env_meta.get("env_family") or _SEAT_ENV_FAMILY_ID),
        seat_symbol_count=int(seat_symbol_count),
        seat_target_position_buckets=list(target_buckets),
    )


def _resolve_serving_observation_switches(
    *,
    meta: Mapping[str, object],
    observation_contract: Mapping[str, object],
) -> dict[str, bool]:
    profile = _resolve_observation_profile(meta)
    contract = dict(observation_contract or {})
    group_counts = _as_dict(contract.get("feature_group_counts"))

    def _contract_or_profile_bool(key: str, *, group_count_key: str | None = None) -> bool:
        if key in contract:
            return bool(contract.get(key))
        if group_count_key and _safe_int_or_default(group_counts.get(group_count_key), 0) > 0:
            return True
        return bool(profile.get(key))

    switch_groups = {
        "enable_fundamental": "fundamental",
        "enable_sector_features": "sector",
        "enable_sector_weak_moneyflow_features": None,
        "enable_sector_raw_facts": None,
        "enable_cyq_features": "cyq",
        "enable_market_env_features": "market_env",
        "enable_market_env_probe_features": "market_env_probe",
        "enable_market_env_raw_facts": None,
        "enable_market_env_raw_breadth": None,
        "enable_market_env_global_once": None,
        "enable_holding_age_context": "seat_holding_age_context",
        "enable_execution_lot_context": "seat_execution_lot_context",
        "enable_execution_quantity_context": None,
        "enable_stock_behavior_features": "stock_behavior",
        "enable_distribution_risk_candidate_features": "distribution_risk_candidate",
    }
    switches = {
        key: _contract_or_profile_bool(key, group_count_key=group)
        for key, group in switch_groups.items()
    }
    if switches["enable_execution_lot_context"] != bool(profile.get("enable_execution_lot_context")):
        raise TraderRlServingRuntimeError("execution_lot_context_requires_candidate_profile")
    if switches["enable_execution_quantity_context"] != bool(profile.get("enable_execution_quantity_context")):
        raise TraderRlServingRuntimeError("execution_quantity_context_requires_candidate_profile")
    if switches["enable_execution_quantity_context"]:
        contract_quantity_version = str(contract.get("buy_quantity_contract_version") or "").strip()
        if contract_quantity_version != BUY_QUANTITY_CONTRACT_VERSION:
            raise TraderRlServingRuntimeError(
                "signature_mismatch:buy_quantity_contract_version:"
                f"contract={contract_quantity_version or 'missing'}:runtime={BUY_QUANTITY_CONTRACT_VERSION}"
            )
    contract_schema = str(contract.get("schema_version") or "").strip()
    expected_quantity_schema = (
        RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE
        if switches["enable_execution_quantity_context"]
        else RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE
    )
    if (
        switches["enable_execution_lot_context"] and contract_schema
        and contract_schema != expected_quantity_schema
    ):
        raise TraderRlServingRuntimeError(
            f"signature_mismatch:observation_schema_version:contract={contract_schema}:"
            f"profile={expected_quantity_schema}"
        )
    return switches


def _normalize_signature_value(key: str, value: object) -> int | str | None:
    if key == "seat_symbol_count":
        return _safe_int_or_none(value)
    text = str(value or "").strip()
    return text or None


def _validate_serving_signature(
    *,
    registry_signature: Mapping[str, object],
    meta: Mapping[str, object],
    manifest_signature: Mapping[str, object],
) -> JsonDict:
    registry_sig = dict(registry_signature or {})
    manifest_sig = dict(manifest_signature or {})
    summary: JsonDict = {}
    for key in _STRICT_SIGNATURE_KEYS:
        registry_value = _normalize_signature_value(key, registry_sig.get(key))
        manifest_value = _normalize_signature_value(
            key,
            manifest_sig.get(key) if manifest_sig.get(key) is not None else meta.get(key),
        )
        summary[str(key)] = manifest_value
        if registry_value is None:
            continue
        if manifest_value is None:
            raise TraderRlServingRuntimeError(f"signature_missing:{key}")
        if manifest_value != registry_value:
            raise TraderRlServingRuntimeError(
                f"signature_mismatch:{key}:registry={registry_value}:manifest={manifest_value}"
            )
    if (
        summary.get("observation_schema_version") == RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE
        and summary.get("buy_quantity_contract_version") != BUY_QUANTITY_CONTRACT_VERSION
    ):
        raise TraderRlServingRuntimeError(
            "signature_mismatch:buy_quantity_contract_version:"
            f"signature={summary.get('buy_quantity_contract_version') or 'missing'}:runtime={BUY_QUANTITY_CONTRACT_VERSION}"
        )
    for extra_key in ("action_space_version", "action_space_projection_mode", "algo", "policy_arch"):
        summary[str(extra_key)] = _normalize_signature_value(
            extra_key,
            manifest_sig.get(extra_key) if manifest_sig.get(extra_key) is not None else registry_sig.get(extra_key),
        )
    return summary


def _validate_formal_serving_observation_schema(
    *,
    signature_summary: JsonDict,
    meta: Mapping[str, object] | None = None,
    entry: Mapping[str, object] | None = None,
    registry_path: Path | None = None,
    research_experiment_flags: Mapping[str, object] | None = None,
    trader_type: str | None = None,
) -> None:
    effective_schema = str(signature_summary.get("observation_schema_version") or "").strip()
    safe_meta = _as_dict(meta)
    metadata_schema = str(safe_meta.get("observation_schema_version") or "").strip()
    if (
        metadata_schema in {
            RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE,
            RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE,
        }
        and effective_schema != metadata_schema
    ):
        raise TraderRlServingRuntimeError(
            f"signature_mismatch:observation_schema_version:signature={effective_schema}:metadata={metadata_schema}"
        )
    trader_lifecycle = get_rl_observation_schema_lifecycle_for_trader(
        effective_schema,
        trader_type=trader_type,
        allow_formal_rollback=True,
    )
    if bool(trader_lifecycle.get("is_formal")):
        return
    safe_flags = _as_dict(research_experiment_flags)
    authorized_schema = str(safe_flags.get(_RESEARCH_ONLY_OBSERVATION_SCHEMA_FLAG) or "").strip()
    is_research_candidate = (
        effective_schema
        in {
            str(RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE),
            str(RL_OBSERVATION_SCHEMA_VERSION_HOLDING_AGE_CANDIDATE),
            str(RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE),
            str(RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE),
        }
        and authorized_schema == effective_schema
        and str(safe_meta.get("training_release_lane") or "").strip().lower() == "research_only"
        and safe_meta.get("registry_write_enabled") is False
        and str(safe_meta.get("observation_schema_lifecycle") or "").strip().lower() == "candidate"
        and isinstance(registry_path, Path)
        and registry_path.name == _RESEARCH_ONLY_OVERRIDE_REGISTRY_FILENAME
    )
    if is_research_candidate:
        return
    raise TraderRlServingRuntimeError(
        "unsupported_formal_observation_schema_version:"
        f"{effective_schema or 'missing'}:"
        f"expected={str(trader_lifecycle.get('formal_schema_version') or RL_OBSERVATION_SCHEMA_VERSION_FORMAL)}"
    )


def _load_serving_bundle(
    *,
    trader_type: str,
    registry_path: Path,
    research_experiment_flags: Mapping[str, object] | None = None,
) -> JsonDict:
    entry = _load_incumbent_entry(trader_type=str(trader_type), registry_path=registry_path)
    manifest_raw = str(entry.get("manifest_path") or "").strip()
    if not manifest_raw:
        raise TraderRlServingRuntimeError(f"missing_manifest_path:{trader_type}")
    manifest_path = _resolve_host_path(Path(manifest_raw))
    manifest = _read_json_dict(manifest_path)
    if not manifest:
        raise TraderRlServingRuntimeError(f"manifest_not_found:{manifest_path.as_posix()}")
    manifest_status = str(manifest.get("status") or "").strip().lower()
    if manifest_status and manifest_status != "completed":
        raise TraderRlServingRuntimeError(
            f"manifest_not_completed:{trader_type}:{manifest_status or 'missing'}"
        )
    meta = _as_dict(manifest.get("metadata"))
    signature = _as_dict(meta.get("model_compatibility_signature"))
    registry_signature = _as_dict(entry.get("signature"))
    if not signature and registry_signature:
        signature = dict(registry_signature)
    signature_summary = _validate_serving_signature(
        registry_signature=dict(registry_signature),
        meta=dict(meta),
        manifest_signature=dict(signature),
    )
    _validate_formal_serving_observation_schema(
        signature_summary=dict(signature_summary),
        meta=dict(meta),
        entry=dict(entry),
        registry_path=registry_path,
        research_experiment_flags=research_experiment_flags,
        trader_type=str(trader_type),
    )
    env_family = str(signature.get("env_family") or meta.get("env_family") or "")
    if env_family != _SEAT_ENV_FAMILY_ID:
        raise TraderRlServingRuntimeError(f"unsupported_env_family:{env_family or 'missing'}")
    action_space_family = str(
        signature.get("action_space_family")
        or meta.get("action_space_family")
        or _resolve_action_space_family(meta, env_family=env_family).get("action_space_family")
        or ""
    )
    if action_space_family not in {
        _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID,
        _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID,
    }:
        raise TraderRlServingRuntimeError(f"unsupported_action_space_family:{action_space_family or 'missing'}")
    artifact_id = str(entry.get("artifact_id") or "").strip()
    if not artifact_id:
        raise TraderRlServingRuntimeError(f"missing_artifact_id:{trader_type}")
    persistence = _resolve_filesystem_persistence_for_entry(entry=entry)
    model_path = _resolve_filesystem_model_path(artifact_id=artifact_id, entry=entry)
    try:
        artifact_metadata = persistence.get_metadata(artifact_id)
    except AttributeError:
        artifact_metadata = {}
    metadata_state = str(artifact_metadata.get("metadata_state") or "").strip().lower()
    if metadata_state and metadata_state != "final":
        raise TraderRlServingRuntimeError(
            f"artifact_metadata_not_final:{trader_type}:{metadata_state}"
        )
    cache_key = (
        str(trader_type),
        _path_fingerprint(Path(registry_path)),
        _path_fingerprint(manifest_path),
        str(artifact_id),
        _path_fingerprint(model_path),
        hashlib.sha256(json.dumps(artifact_metadata, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest(),
    )
    cached = _SERVING_BUNDLE_CACHE.get(cache_key)
    if isinstance(cached, dict):
        return _clone_serving_bundle_for_use(cached, cache_hit=True)
    model = persistence.load_model(artifact_id)
    observation_contract = _resolve_observation_contract(meta=dict(meta), signature=dict(signature))
    if signature.get("seat_symbol_count") is not None:
        seat_symbol_count = _safe_int_or_default(signature.get("seat_symbol_count"), _DEFAULT_SEAT_SYMBOL_COUNT)
        seat_symbol_count_source = "incumbent_signature"
        seat_symbol_count_source_semantics = "formal_signature"
    elif meta.get("seat_symbol_count") is not None:
        seat_symbol_count = _safe_int_or_default(meta.get("seat_symbol_count"), _DEFAULT_SEAT_SYMBOL_COUNT)
        seat_symbol_count_source = "manifest_metadata_degraded_read"
        seat_symbol_count_source_semantics = "manifest_readback_only"
    else:
        seat_symbol_count = int(_DEFAULT_SEAT_SYMBOL_COUNT)
        seat_symbol_count_source = "runtime_default_degraded_read"
        seat_symbol_count_source_semantics = "runtime_default_readback_only"
    target_buckets = _normalize_seat_target_position_buckets(meta.get("seat_target_position_buckets"))
    bundle = {
        "entry": dict(entry),
        "manifest_path": str(manifest_path.as_posix()),
        "manifest": dict(manifest),
        "meta": dict(meta),
        "signature": dict(signature),
        "signature_summary": dict(signature_summary),
        "observation_contract": dict(observation_contract),
        "runtime_root": str(registry_path.parent.as_posix()),
        "env_family": str(env_family),
        "action_space_family": str(action_space_family),
        "seat_symbol_count": int(max(1, seat_symbol_count)),
        "seat_symbol_count_source": str(seat_symbol_count_source),
        "seat_symbol_count_source_semantics": str(seat_symbol_count_source_semantics),
        "seat_target_position_buckets": list(target_buckets),
        "model": model,
        "serving_bundle_cache_hit": False,
    }
    if len(_SERVING_BUNDLE_CACHE) >= _SERVING_BUNDLE_CACHE_MAX_SIZE:
        _SERVING_BUNDLE_CACHE.pop(next(iter(_SERVING_BUNDLE_CACHE)))
    _SERVING_BUNDLE_CACHE[cache_key] = dict(bundle)
    return _clone_serving_bundle_for_use(bundle, cache_hit=False)


def _build_runtime_env(
    *,
    bundle: Mapping[str, object],
    active_symbols: list[str],
    symbol_to_df: dict[str, pd.DataFrame],
    initial_balance: float,
) -> _SeatPortfolioEnv:
    meta = _as_dict(bundle.get("meta"))
    entry = _as_dict(bundle.get("entry"))
    observation_contract = _as_dict(bundle.get("observation_contract"))
    seat_target_position_buckets = _list_or_empty(bundle.get("seat_target_position_buckets"))
    risk_snapshot = get_bound_serving_risk_snapshot()
    policy_snapshot = get_bound_serving_policy_snapshot()
    observation_switches = _resolve_serving_observation_switches(
        meta=dict(meta),
        observation_contract=dict(observation_contract),
    )
    env = _SeatPortfolioEnv(
        symbol_to_df={str(sym): symbol_to_df[str(sym)] for sym in active_symbols},
        window_size=max(1, _safe_int_or_default(meta.get("window_size"), 20)),
        initial_balance=float(max(1.0, float(initial_balance or 1.0))),
        trader_id=f"{str(entry.get('trader_type') or 'unknown')}_rl_serving",
        seed=_safe_int_or_default(meta.get("seed"), 42),
        seat_symbol_count=_safe_int_or_default(bundle.get("seat_symbol_count"), _DEFAULT_SEAT_SYMBOL_COUNT),
        action_space_family=str(bundle.get("action_space_family") or ""),
        disable_dynamic_risk_scaling=bool(meta.get("disable_dynamic_risk_scaling", False)),
        enable_fundamental=bool(observation_switches.get("enable_fundamental")),
        enable_sector_features=bool(observation_switches.get("enable_sector_features")),
        enable_sector_weak_moneyflow_features=bool(observation_switches.get("enable_sector_weak_moneyflow_features")),
        enable_sector_raw_facts=bool(observation_switches.get("enable_sector_raw_facts")),
        enable_cyq_features=bool(observation_switches.get("enable_cyq_features")),
        enable_market_env_features=bool(observation_switches.get("enable_market_env_features")),
        enable_market_env_probe_features=bool(observation_switches.get("enable_market_env_probe_features")),
        enable_market_env_raw_facts=bool(observation_switches.get("enable_market_env_raw_facts")),
        enable_market_env_raw_breadth=bool(observation_switches.get("enable_market_env_raw_breadth")),
        enable_market_env_global_once=bool(observation_switches.get("enable_market_env_global_once")),
        enable_holding_age_context=bool(observation_switches.get("enable_holding_age_context")),
        enable_execution_lot_context=bool(observation_switches.get("enable_execution_lot_context")),
        enable_execution_quantity_context=bool(observation_switches.get("enable_execution_quantity_context")),
        enable_stock_behavior_features=bool(observation_switches.get("enable_stock_behavior_features")),
        enable_distribution_risk_candidate_features=bool(
            observation_switches.get("enable_distribution_risk_candidate_features")
        ),
        reward_mode=str(meta.get("reward_mode") or "net_fee"),
        turnover_penalty_coef=_safe_float(meta.get("turnover_penalty_coef"), 0.0),
        invalid_action_penalty=_safe_float(meta.get("invalid_action_penalty"), 0.0),
        risk_pressure_reward_scale=_safe_float(meta.get("risk_pressure_reward_scale"), 0.0),
        target_position_buckets=[_safe_float(value, 0.0) for value in seat_target_position_buckets],
        state_standardization_mode=str(meta.get("state_standardization_mode") or "window"),
        risk_config_override=_as_dict(risk_snapshot.get("config")) if risk_snapshot is not None else None,
        policy_config_override=_as_dict(policy_snapshot.get("config")) if policy_snapshot is not None else None,
    )
    env.reset(seed=0, options={"fixed_active_symbols": list(active_symbols), "observation_only": True})
    return env


def _predict_live_target_position_ratios(
    *,
    bundle: Mapping[str, object],
    active_symbols: list[str],
    live_state: Mapping[str, object],
    symbol_to_df: dict[str, pd.DataFrame],
) -> JsonDict:
    seat_symbol_count = _safe_int_or_default(bundle.get("seat_symbol_count"), _DEFAULT_SEAT_SYMBOL_COUNT)
    entry = _as_dict(bundle.get("entry"))
    migration = _as_dict(_as_dict(bundle.get("meta")).get("deterministic_observation_migration"))
    if (
        bool(migration.get("requires_full_active_slots"))
        and len(active_symbols) != int(seat_symbol_count)
    ):
        raise TraderRlServingRuntimeError(
            "deterministic_observation_migration_requires_full_active_slots:"
            f"actual={len(active_symbols)}:expected={int(seat_symbol_count)}"
        )
    observation_contract = _as_dict(bundle.get("observation_contract"))
    env = _build_runtime_env(
        bundle=dict(bundle),
        active_symbols=list(active_symbols),
        symbol_to_df=dict(symbol_to_df),
        initial_balance=_safe_float(live_state.get("total_capital_estimate"), 1.0),
    )
    apply_live_state_to_seat_env(
        env=env, live_state=live_state,
        current_step=len(symbol_to_df[active_symbols[0]]) - env._window_size,
    )
    risk_symbols = list(active_symbols)[: int(seat_symbol_count)]
    obs, risk_meta_by_symbol = env.build_current_runtime_observation_sample(
        risk_symbols=list(risk_symbols),
        risk_meta_resolver=_extract_runtime_risk_meta_from_env,
    )
    _assert_observation_vector_matches_contract(
        stage=f"rl_serving:{str(entry.get('trader_type') or 'unknown')}",
        observation_contract=dict(observation_contract),
        observation=obs,
        source="seat_portfolio_env_live_state",
    )
    model = bundle.get("model")
    if not isinstance(model, _PredictModel):
        raise TraderRlServingRuntimeError("serving_model_missing_predict")
    action, _ = model.predict(obs, deterministic=True)
    action_space_family = str(bundle.get("action_space_family") or "")
    target_buckets = [_safe_float(value, 0.0) for value in _list_or_empty(bundle.get("seat_target_position_buckets"))]
    if action_space_family == _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID:
        ratios_raw = _normalize_target_position_ratios(action, expected_len=int(seat_symbol_count))
        bucket_ids: list[int] = []
    else:
        bucket_ids = _normalize_action_ids(
            action,
            expected_len=int(seat_symbol_count),
            max_action_id=max(0, len(target_buckets) - 1),
        )
        ratios_raw = [
            float(target_buckets[max(0, min(int(bucket_id), len(target_buckets) - 1))]) if target_buckets else 0.0
            for bucket_id in bucket_ids
        ]
    slot_rows: JsonRows = []
    for slot_idx, sym in enumerate(risk_symbols):
        risk_meta = dict(risk_meta_by_symbol.get(str(sym)) or {})
        runtime_max_position_size = float(max(0.0, _safe_float(risk_meta.get("max_position_size"), 0.0)))
        target_position_ratio_raw = float(ratios_raw[slot_idx] if slot_idx < len(ratios_raw) else 0.0)
        target_position = float(max(0.0, min(1.0, runtime_max_position_size * target_position_ratio_raw)))
        slot_rows.append(
            {
                "symbol": str(sym),
                "slot_index": int(slot_idx),
                "target_position_ratio_raw": float(_clamp01(target_position_ratio_raw)),
                "target_position": float(target_position),
                "runtime_max_position_size": float(runtime_max_position_size),
                "target_bucket_id": (
                    int(bucket_ids[slot_idx]) if slot_idx < len(bucket_ids) else None
                ),
            }
        )
    return {
        "status": "ready",
        "slot_rows": list(slot_rows),
        "env": env,
        "observation_feature_count": int(len(obs)),
    }


def predict_trader_rl_target_rows(
    *,
    trader_type: str,
    as_of_date: str,
    ranked_symbols: list[str],
    effective_scores: dict[str, float],
    selection_scores_raw: dict[str, float],
    symbol_to_df: dict[str, pd.DataFrame],
    portfolio_context: Mapping[str, object] | None,
    owned_symbol_positions: Mapping[str, Mapping[str, object]] | None,
    data_manager: object | None = None,
    research_experiment_flags: Mapping[str, object] | None = None,
    registry_path: str | Path,
) -> JsonDict:
    try:
        safe_symbol_to_df = prepare_serving_symbol_frames(symbol_to_df=symbol_to_df, as_of_date=as_of_date)
    except ValueError as exc:
        raise TraderRlServingRuntimeError(str(exc)) from exc
    safe_portfolio_context = sanitize_portfolio_context_for_rl(portfolio_context)
    safe_research_experiment_flags = (
        dict(research_experiment_flags)
        if isinstance(research_experiment_flags, Mapping)
        else {}
    )
    portfolio_context_guard = build_portfolio_context_guard_summary(
        portfolio_context=portfolio_context,
        sanitized_portfolio_context=safe_portfolio_context,
    )
    bundle = _load_serving_bundle(
        trader_type=str(trader_type),
        registry_path=Path(registry_path),
        research_experiment_flags=safe_research_experiment_flags,
    )
    bundle_meta = _as_dict(bundle.get("meta"))
    bundle_observation_contract = _as_dict(bundle.get("observation_contract"))
    observation_switches = _resolve_serving_observation_switches(
        meta=dict(bundle_meta),
        observation_contract=dict(bundle_observation_contract),
    )
    safe_symbol_to_df, sector_calibration_binding = bind_serving_sector_calibration(
        symbol_to_df=safe_symbol_to_df, meta=bundle_meta, observation_switches=observation_switches,
    )
    if bool(observation_switches.get("enable_distribution_risk_candidate_features")):
        safe_symbol_to_df = _attach_distribution_risk_candidate_features_for_serving(
            symbol_to_df=dict(safe_symbol_to_df),
            runtime_root=str(bundle.get("runtime_root") or "runtime_data"),
        )
    research_candidate_budget_filter: JsonDict | None = None
    if safe_research_experiment_flags.get(_RESEARCH_CANDIDATE_BUDGET_FILTER_FLAG) is True:
        research_candidate_budget_filter = {
            "enabled": True,
            "training_release_lane": str(bundle_meta.get("training_release_lane") or ""),
            "registry_write_enabled": bundle_meta.get("registry_write_enabled"),
            "registry_path_name": Path(registry_path).name,
        }
    live_state = build_live_seat_runtime_state(
        trader_type=str(trader_type),
        as_of_date=str(as_of_date),
        symbol_to_df=dict(safe_symbol_to_df),
        ranked_symbols=list(ranked_symbols or []),
        owned_symbol_positions=_nested_mapping_dict(owned_symbol_positions),
        portfolio_context=dict(safe_portfolio_context),
        seat_symbol_count=_safe_int_or_default(bundle.get("seat_symbol_count"), _DEFAULT_SEAT_SYMBOL_COUNT),
        research_candidate_budget_filter=research_candidate_budget_filter,
    )
    if str(live_state.get("status") or "") != "ready":
        raise TraderRlServingRuntimeError(str(live_state.get("reason") or "live_state_not_ready"))
    active_symbols = [str(sym) for sym in _list_or_empty(live_state.get("active_symbols")) if str(sym).strip()]
    missing_frames = [str(sym) for sym in active_symbols if str(sym) not in safe_symbol_to_df]
    if missing_frames:
        raise TraderRlServingRuntimeError(f"missing_symbol_frames:{','.join(missing_frames)}")
    try:
        active_symbol_to_df = align_serving_symbol_frames(
            symbol_to_df={sym: safe_symbol_to_df[sym] for sym in active_symbols},
            as_of_date=as_of_date, window_size=max(1, _safe_int_or_default(bundle_meta.get("window_size"), 20)),
            observation_switches=observation_switches,
            cyq_features_contract_explicit=bool(
                "enable_cyq_features" in bundle_observation_contract
                or _safe_int_or_default(
                    _as_dict(bundle_observation_contract.get("feature_group_counts")).get("cyq"),
                    0,
                ) > 0
            ),
        )
    except ValueError as exc:
        raise TraderRlServingRuntimeError(str(exc)) from exc
    active_symbol_to_df, market_env_binding = _attach_manifest_bound_market_env_features_for_serving(
        bundle=dict(bundle),
        data_manager=data_manager,
        symbol_to_df=active_symbol_to_df,
        observation_switches=dict(observation_switches),
        as_of_date=str(as_of_date),
    )
    prediction = _predict_live_target_position_ratios(
        bundle=dict(bundle),
        active_symbols=list(active_symbols),
        live_state=dict(live_state),
        symbol_to_df=dict(active_symbol_to_df),
    )
    projection = _as_dict(live_state.get("projection"))
    research_candidate_budget_filter_diag = _as_dict(
        live_state.get("research_candidate_budget_filter")
    )
    dropped_ranked_symbols = [
        str(sym) for sym in _list_or_empty(projection.get("dropped_ranked_symbols")) if str(sym).strip()
    ]
    projection["dropped_ranked_score_sum"] = float(
        round(sum(float(effective_scores.get(str(sym), 0.0) or 0.0) for sym in dropped_ranked_symbols), 6)
    )
    projection["dropped_ranked_score_max"] = float(
        max((float(effective_scores.get(str(sym), 0.0) or 0.0) for sym in dropped_ranked_symbols), default=0.0)
    )
    projection["dropped_ranked_symbols_examples"] = [
        {
            "symbol": str(sym),
            "effective_selection_score": float(effective_scores.get(str(sym), 0.0) or 0.0),
            "selection_score_raw": float(selection_scores_raw.get(str(sym), 0.0) or 0.0),
        }
        for sym in dropped_ranked_symbols[:5]
    ]
    rows: JsonRows = []
    manifest_path = str(bundle.get("manifest_path") or "")
    training_run_id = str(Path(manifest_path).parent.name) if manifest_path else ""
    bundle_entry = _as_dict(bundle.get("entry"))
    bundle_signature = _as_dict(bundle.get("signature"))
    bundle_signature_summary = _as_dict(bundle.get("signature_summary"))
    position_rows = _as_dict(live_state.get("position_rows"))
    seat_state = _as_dict(live_state.get("seat_state"))
    seat_feature_snapshot = _as_dict(seat_state.get("feature_snapshot"))
    reserved_cash = _safe_float(live_state.get("reserved_cash"), 0.0)
    total_capital_estimate = max(1.0, _safe_float(live_state.get("total_capital_estimate"), 1.0))
    approved_buying_power = _safe_float(live_state.get("approved_buying_power"), 0.0)
    deployable_cash = _safe_float(live_state.get("deployable_cash"), 0.0)
    seat_to_account_position_scale, account_total_capital_estimate, position_scale_source = (
        _resolve_seat_to_account_position_scale(
            portfolio_context=safe_portfolio_context,
            trader_type=str(trader_type),
            seat_total_capital_estimate=float(total_capital_estimate),
        )
    )
    seat_status = str(seat_state.get("status") or "unknown").strip().lower()
    cash_reserve_ratio_hint = float(
        _clamp01(
            seat_feature_snapshot.get(
                "reserved_cash_ratio",
                reserved_cash / total_capital_estimate,
            )
        )
    )
    prediction_slot_rows = [_as_dict(row) for row in _list_or_empty(prediction.get("slot_rows"))]
    seat_buy_delta_scale = _derive_seat_buy_delta_scale(
        slot_rows=list(prediction_slot_rows),
        position_rows=dict(position_rows),
        approved_buying_power=float(approved_buying_power),
        deployable_cash=float(deployable_cash),
        seat_total_capital_estimate=float(total_capital_estimate),
    )
    for slot_row in prediction_slot_rows:
        sym = str(slot_row.get("symbol") or "")
        position_row = _as_dict(position_rows.get(sym))
        current_position_seat_local = float(_clamp01(position_row.get("current_position_ratio")))
        target_position_seat_local_raw = float(_clamp01(slot_row.get("target_position")))
        sellable_shares = _safe_float(position_row.get("sellable_shares"), 0.0)
        has_position = bool(position_row.get("has_position"))
        target_position_seat_local, buy_delta_scale = _limit_seat_local_buy_target(
            target_position=float(target_position_seat_local_raw),
            current_position=float(current_position_seat_local),
            seat_buy_delta_scale=float(seat_buy_delta_scale),
        )
        requested_delta_seat_local = float(target_position_seat_local_raw - current_position_seat_local)
        delta_target_seat_local = float(target_position_seat_local - current_position_seat_local)
        target_position = float(target_position_seat_local * seat_to_account_position_scale)
        current_position = float(current_position_seat_local * seat_to_account_position_scale)
        delta_target = float(target_position - current_position)
        seat_budget_ok = bool(
            approved_buying_power > 0.0
            and deployable_cash > 0.0
        )
        if requested_delta_seat_local > 0.0025:
            action_hint = "buy" if seat_budget_ok else "hold"
        elif requested_delta_seat_local < -0.0025:
            action_hint = "reduce" if target_position > 0.0 and sellable_shares > 0.0 else ("sell" if sellable_shares > 0.0 else "hold")
        else:
            action_hint = "hold"
        runtime_cap = float(max(1e-6, _safe_float(slot_row.get("runtime_max_position_size"), 0.0)))
        target_raw = float(min(1.0, max(0.0, target_position_seat_local / runtime_cap)))
        current_raw = float(min(1.0, max(0.0, current_position_seat_local / runtime_cap)))
        delta_raw = float(min(1.0, abs(delta_target_seat_local) / runtime_cap))
        effective_sel = float(_clamp01(effective_scores.get(sym, 0.0)))
        amplitude = float(max(target_raw, current_raw, delta_raw))
        confidence = float(_clamp01(max(0.25 + 0.75 * amplitude, 0.35 + 0.5 * effective_sel if action_hint == "buy" else 0.0)))
        raw_strength = float(max(delta_raw, 0.2 * target_raw) * max(0.35, effective_sel if action_hint == "buy" else confidence))
        budget_block_reason = _derive_budget_block_reason(
            delta_target=float(requested_delta_seat_local),
            approved_buying_power=float(approved_buying_power),
            deployable_cash=float(deployable_cash),
        )
        seat_action_mode = _derive_seat_action_mode(
            action_hint=str(action_hint),
            has_position=bool(has_position),
            seat_budget_ok=bool(seat_budget_ok),
            budget_block_reason=budget_block_reason,
            buy_delta_scale=float(buy_delta_scale),
            seat_status=str(seat_status),
            delta_target=float(delta_target),
            target_position=float(target_position),
        )
        research_candidate_a_enabled = bool(
            str(trader_type).strip().lower() == "opportunistic"
            and bool(safe_research_experiment_flags.get("opportunistic_research_candidate_a"))
            and has_position
            and action_hint == "hold"
            and sellable_shares > 0.0
        )
        held_days_estimate = 0
        candidate_a_hit = False
        candidate_b_hit = False
        if research_candidate_a_enabled:
            try:
                purchase_lots = _list_or_empty(position_row.get("purchase_lots"))
            except _RESEARCH_CANDIDATE_PURCHASE_LOTS_EXCEPTIONS:
                purchase_lots = []
            held_days_estimate = 10**9
            from datetime import date as _date

            try:
                as_of_dt = _date.fromisoformat(str(as_of_date))
            except _RESEARCH_CANDIDATE_DATE_PARSE_EXCEPTIONS:
                as_of_dt = None
            for lot in purchase_lots:
                try:
                    lot_row = _as_dict(lot)
                    buy_date = _date.fromisoformat(str(lot_row.get("buy_date") or ""))
                except _RESEARCH_CANDIDATE_DATE_PARSE_EXCEPTIONS:
                    continue
                if as_of_dt is None:
                    continue
                held_days_estimate = min(held_days_estimate, max(0, int((as_of_dt - buy_date).days)))
            if held_days_estimate == 10**9:
                held_days_estimate = 0
            behavior_provider = None
            try:
                from zservices.providers.stock_behavior_provider import StockBehaviorProvider

                behavior_provider = StockBehaviorProvider()
                behavior = behavior_provider.get_stock_behavior_features(symbol=sym, trade_date=as_of_date)
                amount_ratio_10v10 = float(behavior.amount_ratio_10v10 or 0.0)
                return_skew_20d = float(behavior.return_skew_20d or 0.0)
                turnover_spike_freq_20d = float(behavior.turnover_spike_freq_20d or 0.0)
            except _RESEARCH_CANDIDATE_BEHAVIOR_EXCEPTIONS:
                amount_ratio_10v10 = 0.0
                return_skew_20d = 1.0
                turnover_spike_freq_20d = 0.0
            candidate_a_hit = bool(
                held_days_estimate >= 5
                and amount_ratio_10v10 >= 8.0
                and return_skew_20d < 0.5
            )
            candidate_b_hit = bool(candidate_a_hit and turnover_spike_freq_20d >= 0.35)
            if candidate_b_hit or candidate_a_hit:
                action_hint = "reduce" if target_position > 0.0 and sellable_shares > 0.0 else "sell"
                seat_action_mode = "held_reduce" if target_position > 0.0 and sellable_shares > 0.0 else "held_exit"
                delta_target = float(min(delta_target, -abs(delta_target) if delta_target != 0.0 else -0.01))
                confidence = float(max(confidence, 0.7 if candidate_b_hit else 0.6))
                raw_strength = float(max(raw_strength, confidence * max(0.2, abs(delta_target))))
        urgency = _derive_urgency(
            action_hint=str(action_hint),
            delta_target=float(delta_target_seat_local),
            runtime_max_position_size=float(runtime_cap),
            target_position=float(target_position_seat_local),
            current_position=float(current_position_seat_local),
            seat_budget_ok=bool(seat_budget_ok),
        )
        rows.append(
            {
                "symbol": str(sym),
                "slot_index": _safe_int_or_default(slot_row.get("slot_index"), 0),
                "target_position": float(target_position),
                "target_position_ratio_raw": _safe_float(slot_row.get("target_position_ratio_raw"), 0.0),
                "rl_target_position_seat_local": float(target_position_seat_local_raw),
                "rl_target_position_seat_local_after_budget": float(target_position_seat_local),
                "rl_current_position_seat_local": float(current_position_seat_local),
                "seat_to_account_position_scale": float(seat_to_account_position_scale),
                "seat_to_account_position_scale_source": str(position_scale_source),
                "seat_account_total_capital_estimate": float(account_total_capital_estimate),
                "seat_buy_delta_scale": float(buy_delta_scale),
                "seat_status": str(seat_status),
                "target_bucket_id": slot_row.get("target_bucket_id"),
                "current_position": float(current_position),
                "delta_target_position": float(delta_target),
                "action_hint": str(action_hint),
                "seat_action_mode": str(seat_action_mode),
                "seat_state_applied": True,
                "seat_budget_ok": bool(seat_budget_ok),
                "budget_block_reason": str(budget_block_reason) if budget_block_reason else None,
                "approved_buying_power": float(approved_buying_power),
                "deployable_cash": float(deployable_cash),
                "cash_reserve_ratio_hint": float(cash_reserve_ratio_hint),
                "confidence": float(confidence),
                "local_urgency_before_rebalance_scheduler": float(urgency),
                "local_urgency_source": "rl_target_gap_v1",
                "raw_strength": float(raw_strength if action_hint != "hold" else 0.0),
                "selection_score_raw": float(selection_scores_raw.get(sym, 0.0) or 0.0),
                "effective_selection_score": float(effective_scores.get(sym, 0.0) or 0.0),
                "has_position": bool(has_position),
                "sellable_shares": _safe_float(position_row.get("sellable_shares"), 0.0),
                "locked_shares_today": _safe_float(position_row.get("locked_shares_today"), 0.0),
                "avg_cost": _safe_float(position_row.get("avg_cost"), 0.0),
                "reasoning": (
                    f"rl_incumbent_target(slot={_safe_int_or_default(slot_row.get('slot_index'), 0)},"
                    f"seat_local_delta={float(delta_target_seat_local):.4f},"
                    f"account_delta={float(delta_target):.4f},"
                    f"scale={float(seat_to_account_position_scale):.4f})"
                ),
                "training_run_id": str(training_run_id or ""),
                "training_manifest_path": str(manifest_path or ""),
                "decision_source": "trader_rl_incumbent_serving",
                "research_experiment_candidate_a_applied": bool(research_candidate_a_enabled and (candidate_a_hit or candidate_b_hit)),
                "research_experiment_candidate_a_hit": bool(research_candidate_a_enabled and candidate_a_hit),
                "research_experiment_candidate_b_hit": bool(research_candidate_a_enabled and candidate_b_hit),
                "research_experiment_candidate_a_held_days_estimate": int(held_days_estimate if research_candidate_a_enabled else 0),
            }
        )
    diagnostics: JsonDict = {
            "status": "ready",
            "decision_source": "trader_rl_incumbent_serving",
            "registry_path": str(Path(registry_path).as_posix()),
            "manifest_path": str(bundle.get("manifest_path") or ""),
            "rl_manifest_path": str(bundle.get("manifest_path") or ""),
            "artifact_id": str(bundle_entry.get("artifact_id") or ""),
            "rl_artifact_id": str(bundle_entry.get("artifact_id") or ""),
            "training_run_id": str(training_run_id or ""),
            "observation_schema_version": str(bundle_signature.get("observation_schema_version") or ""),
            "feature_set_id": str(bundle_signature.get("feature_set_id") or ""),
            "env_family": str(bundle.get("env_family") or ""),
            "action_space_family": str(bundle.get("action_space_family") or ""),
            "seat_symbol_count": _safe_int_or_default(bundle.get("seat_symbol_count"), 0),
            "seat_symbol_count_source": str(bundle.get("seat_symbol_count_source") or ""),
            "seat_symbol_count_source_semantics": str(bundle.get("seat_symbol_count_source_semantics") or ""),
            "serving_bundle_cache_hit": bool(bundle.get("serving_bundle_cache_hit")),
            "signature_summary": dict(bundle_signature_summary),
            "rl_signature_summary": dict(bundle_signature_summary),
            "projection": dict(projection),
            "portfolio_context_guard": dict(portfolio_context_guard),
            "market_env_binding": dict(market_env_binding),
            "sector_calibration_binding": dict(sector_calibration_binding),
            "research_experiment_flags": dict(safe_research_experiment_flags),
            "active_symbols": list(active_symbols),
            "live_total_capital_estimate": _safe_float(live_state.get("total_capital_estimate"), 0.0),
            "account_total_capital_estimate": float(account_total_capital_estimate),
            "seat_to_account_position_scale": float(seat_to_account_position_scale),
            "seat_to_account_position_scale_source": str(position_scale_source),
            "seat_buy_delta_scale": float(seat_buy_delta_scale),
            "live_balance_cash": _safe_float(live_state.get("balance_cash"), 0.0),
            "deployable_cash": _safe_float(live_state.get("deployable_cash"), 0.0),
            "approved_buying_power": _safe_float(live_state.get("approved_buying_power"), 0.0),
            "observation_feature_count": _safe_int_or_default(prediction.get("observation_feature_count"), 0),
            "action_counts": {
                action: int(sum(1 for row in rows if str(row.get("action_hint")) == action))
                for action in ("buy", "reduce", "sell", "hold")
            },
            "seat_action_mode_counts": {
                mode: int(sum(1 for row in rows if str(row.get("seat_action_mode")) == mode))
                for mode in ("active_buy", "limited_buy", "blocked", "held_keep", "held_reduce", "held_exit")
            },
            "research_experiment_candidate_a_counts": {
                "enabled": int(sum(1 for row in rows if bool(row.get("research_experiment_candidate_a_applied")))),
                "hit": int(sum(1 for row in rows if bool(row.get("research_experiment_candidate_a_hit")))),
                "candidate_b_hit": int(sum(1 for row in rows if bool(row.get("research_experiment_candidate_b_hit")))),
            },
        }
    if research_candidate_budget_filter_diag:
        diagnostics["research_candidate_budget_filter"] = dict(research_candidate_budget_filter_diag)
    return {
        "status": "ready",
        "rows": list(rows),
        "diagnostics": diagnostics,
    }


def build_readonly_candidate_shadow_summary(
    *,
    field_under_test: str,
    trader_type: str,
    as_of_date: str,
    ranked_symbols: list[str],
    effective_scores: dict[str, float],
    selection_scores_raw: dict[str, float],
    symbol_to_df: dict[str, pd.DataFrame],
    portfolio_context: Mapping[str, object] | None,
    owned_symbol_positions: Mapping[str, Mapping[str, object]] | None,
    registry_path: str | Path,
    baseline_result: Mapping[str, object] | None = None,
    effective_scores_replacement_policy: str | None = None,
) -> JsonDict:
    field_name = str(field_under_test or "").strip().lower()
    if field_name not in _INPUT_ABLATION_ALLOWED_ROW_DIFF_FIELDS:
        raise TraderRlServingRuntimeError(f"unsupported_step_c_shadow_field:{field_name or 'missing'}")
    safe_portfolio_context = sanitize_portfolio_context_for_rl(portfolio_context)

    baseline = dict(baseline_result or {})
    if str(baseline.get("status") or "") != "ready":
        baseline = predict_trader_rl_target_rows(
            trader_type=str(trader_type),
            as_of_date=str(as_of_date),
            ranked_symbols=list(ranked_symbols or []),
            effective_scores=dict(effective_scores or {}),
            selection_scores_raw=dict(selection_scores_raw or {}),
            symbol_to_df=dict(symbol_to_df or {}),
            portfolio_context=dict(safe_portfolio_context),
            owned_symbol_positions=_nested_mapping_dict(owned_symbol_positions),
            registry_path=registry_path,
        )

    shadow_ranked_symbols = list(ranked_symbols or [])
    shadow_effective_scores = dict(effective_scores or {})
    shadow_selection_scores_raw = dict(selection_scores_raw or {})
    if field_name == "selection_scores_raw":
        shadow_selection_scores_raw = {}
    elif field_name == "effective_scores":
        replacement_policy = str(effective_scores_replacement_policy or "").strip().lower()
        if replacement_policy == _EFFECTIVE_SCORES_RANK_BASED_POLICY:
            shadow_effective_scores = _derive_rank_based_effective_scores(
                ranked_symbols=list(ranked_symbols or [])
            )
        else:
            shadow_effective_scores = {}
    elif field_name == "ranked_symbols":
        shadow_ranked_symbols = _derive_ranked_symbols_shadow_order(
            effective_scores=dict(effective_scores or {}),
            selection_scores_raw=dict(selection_scores_raw or {}),
            symbol_to_df=dict(symbol_to_df or {}),
        )

    shadow = predict_trader_rl_target_rows(
        trader_type=str(trader_type),
        as_of_date=str(as_of_date),
        ranked_symbols=list(shadow_ranked_symbols),
        effective_scores=dict(shadow_effective_scores),
        selection_scores_raw=dict(shadow_selection_scores_raw),
        symbol_to_df=dict(symbol_to_df or {}),
        portfolio_context=dict(safe_portfolio_context),
        owned_symbol_positions=_nested_mapping_dict(owned_symbol_positions),
        registry_path=registry_path,
    )

    baseline_rows = {
        str(row.get("symbol") or ""): _normalize_input_ablation_row(row)
        for row in (_as_dict(item) for item in _list_or_empty(baseline.get("rows")))
        if str(row.get("symbol") or "").strip()
    }
    shadow_rows = {
        str(row.get("symbol") or ""): _normalize_input_ablation_row(row)
        for row in (_as_dict(item) for item in _list_or_empty(shadow.get("rows")))
        if str(row.get("symbol") or "").strip()
    }
    all_symbols = sorted(set(baseline_rows.keys()) | set(shadow_rows.keys()))
    allowed_diff_fields = set(_INPUT_ABLATION_ALLOWED_ROW_DIFF_FIELDS.get(field_name) or set())
    differing_symbols: list[str] = []
    allowed_difference_symbols: list[str] = []
    unexpected_difference_symbols: list[str] = []
    differing_examples: list[JsonDict] = []
    for sym in all_symbols:
        left = baseline_rows.get(sym)
        right = shadow_rows.get(sym)
        diff_fields = _diff_input_ablation_row_fields(left, right)
        if not diff_fields:
            continue
        differing_symbols.append(str(sym))
        unexpected_diff_fields = [str(field) for field in diff_fields if str(field) not in allowed_diff_fields]
        if unexpected_diff_fields:
            unexpected_difference_symbols.append(str(sym))
        else:
            allowed_difference_symbols.append(str(sym))
        if len(differing_examples) < 3:
            differing_examples.append(
                {
                    "symbol": str(sym),
                    "baseline": dict(left or {}),
                    "shadow": dict(right or {}),
                    "diff_fields": list(diff_fields),
                    "unexpected_diff_fields": list(unexpected_diff_fields),
                }
            )

    baseline_diag = _as_dict(baseline.get("diagnostics"))
    shadow_diag = _as_dict(shadow.get("diagnostics"))
    projection_stable = _normalize_input_ablation_projection(
        _as_dict(baseline_diag.get("projection"))
    ) == _normalize_input_ablation_projection(_as_dict(shadow_diag.get("projection")))
    action_counts_stable = _as_dict(baseline_diag.get("action_counts")) == _as_dict(shadow_diag.get("action_counts"))
    seat_action_mode_counts_stable = _as_dict(baseline_diag.get("seat_action_mode_counts")) == _as_dict(
        shadow_diag.get("seat_action_mode_counts")
    )
    row_contract_stable = not unexpected_difference_symbols
    local_shadow_passed = bool(
        str(baseline.get("status") or "") == "ready"
        and str(shadow.get("status") or "") == "ready"
        and row_contract_stable
        and projection_stable
        and action_counts_stable
        and seat_action_mode_counts_stable
    )
    if field_name == "selection_scores_raw":
        attribution_hint = (
            "selection_scores_raw_only_affects_diagnostics"
            if local_shadow_passed
            else "selection_scores_raw_shadow_difference_requires_rootcause"
        )
    elif field_name == "effective_scores":
        replacement_policy = str(effective_scores_replacement_policy or "").strip().lower()
        if replacement_policy == _EFFECTIVE_SCORES_RANK_BASED_POLICY:
            attribution_hint = (
                "effective_scores_replaced_by_rank_based_effective_score_v1"
                if local_shadow_passed
                else "rank_based_effective_score_v1_shadow_difference_requires_rootcause"
            )
        else:
            attribution_hint = (
                "effective_scores_affects_post_processing_only"
                if local_shadow_passed
                else "effective_scores_shadow_difference_requires_rootcause"
            )
    else:
        attribution_hint = (
            "ranked_symbols_replaced_by_deterministic_shadow_order"
            if local_shadow_passed
            else "ranked_symbols_shadow_difference_requires_projection_review"
        )
    summary: JsonDict = {
        "status": "ready" if local_shadow_passed else "attention",
        "field_under_test": str(field_name),
        "shadow_mode": "drop_input_visibility_only",
        "baseline_status": str(baseline.get("status") or ""),
        "shadow_status": str(shadow.get("status") or ""),
        "row_contract_stable": bool(row_contract_stable),
        "projection_stable": bool(projection_stable),
        "action_counts_stable": bool(action_counts_stable),
        "seat_action_mode_counts_stable": bool(seat_action_mode_counts_stable),
        "local_shadow_passed": bool(local_shadow_passed),
        "baseline_row_count": int(len(baseline_rows)),
        "shadow_row_count": int(len(shadow_rows)),
        "difference_symbol_count": int(len(differing_symbols)),
        "allowed_difference_symbol_count": int(len(allowed_difference_symbols)),
        "unexpected_difference_symbol_count": int(len(unexpected_difference_symbols)),
        "difference_symbols_sample": list(differing_symbols[:5]),
        "difference_examples": list(differing_examples),
        "attribution_hint": str(attribution_hint),
    }
    if field_name == "ranked_symbols":
        summary["shadow_ranked_symbols_source"] = "effective_scores_then_selection_scores_raw_then_symbol"
        summary["shadow_ranked_symbol_count"] = int(len(shadow_ranked_symbols))
        summary["shadow_ranked_symbols_sample"] = list(shadow_ranked_symbols[:5])
    if (
        field_name == "effective_scores"
        and str(effective_scores_replacement_policy or "").strip().lower() == _EFFECTIVE_SCORES_RANK_BASED_POLICY
    ):
        summary["effective_scores_replacement_policy"] = _EFFECTIVE_SCORES_RANK_BASED_POLICY
        summary["shadow_effective_scores_source"] = _EFFECTIVE_SCORES_RANK_BASED_POLICY
        summary["shadow_effective_score_count"] = int(len(shadow_effective_scores))
        summary["shadow_effective_score_sample"] = dict(list(shadow_effective_scores.items())[:5])
    return summary


def build_selection_scores_raw_shadow_summary(
    *,
    trader_type: str,
    as_of_date: str,
    ranked_symbols: list[str],
    effective_scores: dict[str, float],
    selection_scores_raw: dict[str, float],
    symbol_to_df: dict[str, pd.DataFrame],
    portfolio_context: Mapping[str, object] | None,
    owned_symbol_positions: Mapping[str, Mapping[str, object]] | None,
    registry_path: str | Path,
    baseline_result: Mapping[str, object] | None = None,
) -> JsonDict:
    return build_readonly_candidate_shadow_summary(
        field_under_test="selection_scores_raw",
        trader_type=str(trader_type),
        as_of_date=str(as_of_date),
        ranked_symbols=list(ranked_symbols or []),
        effective_scores=dict(effective_scores or {}),
        selection_scores_raw=dict(selection_scores_raw or {}),
        symbol_to_df=dict(symbol_to_df or {}),
        portfolio_context=(dict(portfolio_context) if isinstance(portfolio_context, Mapping) else None),
        owned_symbol_positions=dict(owned_symbol_positions or {}),
        registry_path=registry_path,
        baseline_result=(dict(baseline_result) if isinstance(baseline_result, Mapping) else baseline_result),
    )


def build_effective_scores_shadow_summary(
    *,
    trader_type: str,
    as_of_date: str,
    ranked_symbols: list[str],
    effective_scores: dict[str, float],
    selection_scores_raw: dict[str, float],
    symbol_to_df: dict[str, pd.DataFrame],
    portfolio_context: Mapping[str, object] | None,
    owned_symbol_positions: Mapping[str, Mapping[str, object]] | None,
    registry_path: str | Path,
    baseline_result: Mapping[str, object] | None = None,
) -> JsonDict:
    return build_readonly_candidate_shadow_summary(
        field_under_test="effective_scores",
        trader_type=str(trader_type),
        as_of_date=str(as_of_date),
        ranked_symbols=list(ranked_symbols or []),
        effective_scores=dict(effective_scores or {}),
        selection_scores_raw=dict(selection_scores_raw or {}),
        symbol_to_df=dict(symbol_to_df or {}),
        portfolio_context=(dict(portfolio_context) if isinstance(portfolio_context, Mapping) else None),
        owned_symbol_positions=dict(owned_symbol_positions or {}),
        registry_path=registry_path,
        baseline_result=(dict(baseline_result) if isinstance(baseline_result, Mapping) else baseline_result),
    )


def build_effective_scores_rank_based_shadow_summary(
    *,
    trader_type: str,
    as_of_date: str,
    ranked_symbols: list[str],
    effective_scores: dict[str, float],
    selection_scores_raw: dict[str, float],
    symbol_to_df: dict[str, pd.DataFrame],
    portfolio_context: Mapping[str, object] | None,
    owned_symbol_positions: Mapping[str, Mapping[str, object]] | None,
    registry_path: str | Path,
    baseline_result: Mapping[str, object] | None = None,
) -> JsonDict:
    return build_readonly_candidate_shadow_summary(
        field_under_test="effective_scores",
        trader_type=str(trader_type),
        as_of_date=str(as_of_date),
        ranked_symbols=list(ranked_symbols or []),
        effective_scores=dict(effective_scores or {}),
        selection_scores_raw=dict(selection_scores_raw or {}),
        symbol_to_df=dict(symbol_to_df or {}),
        portfolio_context=(dict(portfolio_context) if isinstance(portfolio_context, Mapping) else None),
        owned_symbol_positions=dict(owned_symbol_positions or {}),
        registry_path=registry_path,
        baseline_result=(dict(baseline_result) if isinstance(baseline_result, Mapping) else baseline_result),
        effective_scores_replacement_policy=_EFFECTIVE_SCORES_RANK_BASED_POLICY,
    )


def build_ranked_symbols_shadow_summary(
    *,
    trader_type: str,
    as_of_date: str,
    ranked_symbols: list[str],
    effective_scores: dict[str, float],
    selection_scores_raw: dict[str, float],
    symbol_to_df: dict[str, pd.DataFrame],
    portfolio_context: Mapping[str, object] | None,
    owned_symbol_positions: Mapping[str, Mapping[str, object]] | None,
    registry_path: str | Path,
    baseline_result: Mapping[str, object] | None = None,
) -> JsonDict:
    return build_readonly_candidate_shadow_summary(
        field_under_test="ranked_symbols",
        trader_type=str(trader_type),
        as_of_date=str(as_of_date),
        ranked_symbols=list(ranked_symbols or []),
        effective_scores=dict(effective_scores or {}),
        selection_scores_raw=dict(selection_scores_raw or {}),
        symbol_to_df=dict(symbol_to_df or {}),
        portfolio_context=(dict(portfolio_context) if isinstance(portfolio_context, Mapping) else None),
        owned_symbol_positions=dict(owned_symbol_positions or {}),
        registry_path=registry_path,
        baseline_result=(dict(baseline_result) if isinstance(baseline_result, Mapping) else baseline_result),
    )
