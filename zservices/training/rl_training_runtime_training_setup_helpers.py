"""
文件路径：zservices/training/rl_training_runtime_training_setup_helpers.py
文件名：rl_training_runtime_training_setup_helpers.py
文件职责：承接 rl_training_runtime 中 selection 后的训练前置上下文拼装逻辑。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Protocol, SupportsFloat, SupportsIndex, SupportsInt, TypedDict

import pandas as pd

JsonDict = dict[str, object]

_PREPARED_FRAME_DIGEST_CONTRACT_VERSION = "pandas_hash_pandas_object_le_u64_v1"


class TrainingSetupContext(TypedDict):
    meta: JsonDict
    selection_fact: JsonDict
    curriculum_plan: JsonDict
    observation_contract: JsonDict
    action_space_identity: JsonDict
    broad_train_map_effective: dict[str, object]
    fine_map_effective: dict[str, object]
    holdout_map_effective: dict[str, object]


class _BuildCurriculumWindowPlanFn(Protocol):
    def __call__(
        self,
        *,
        meta: Mapping[str, object],
        window_days: int,
        min_rows_required: int,
    ) -> Mapping[str, object]: ...


class _ClipSymbolMapToRecentWindowFn(Protocol):
    def __call__(
        self,
        symbol_to_df: dict[str, pd.DataFrame],
        *,
        keep_days: int,
        min_rows_required: int,
    ) -> tuple[dict[str, pd.DataFrame], Mapping[str, object]]: ...


class _BuildRuntimeObservationContractFn(Protocol):
    def __call__(
        self,
        *,
        enable_fundamental: bool,
        enable_sector_features: bool,
        enable_sector_weak_moneyflow_features: bool,
        enable_sector_raw_facts: bool,
        enable_cyq_features: bool,
        enable_market_env_features: bool,
        enable_market_env_probe_features: bool,
        enable_market_env_raw_facts: bool,
        enable_market_env_raw_breadth: bool,
        enable_market_env_global_once: bool,
        enable_holding_age_context: bool,
        enable_stock_behavior_features: bool,
        enable_distribution_risk_candidate_features: bool,
        env_family: str | None,
        seat_symbol_count: int | None,
        seat_target_position_buckets: list[float] | tuple[float, ...] | None,
    ) -> Mapping[str, object]: ...


class _BuildActionSpaceIdentityFn(Protocol):
    def __call__(
        self,
        *,
        env_family: str | None,
        action_space_family: str | None,
        target_position_buckets: list[float] | tuple[float, ...] | None,
    ) -> Mapping[str, object]: ...


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, Iterable) and not isinstance(value, str | bytes | bytearray) else []


def _int_or_default(value: object, default: int) -> int:
    if isinstance(value, str | bytes | bytearray | SupportsInt | SupportsIndex):
        try:
            return int(value)
        except (TypeError, ValueError, OverflowError):
            return int(default)
    return int(default)


def _float_list_or_empty(value: object) -> list[float]:
    out: list[float] = []
    for item in _list_or_empty(value):
        if not isinstance(item, str | SupportsFloat | SupportsIndex):
            continue
        try:
            out.append(float(item))
        except (TypeError, ValueError, OverflowError):
            continue
    return out


def _build_symbol_frame_map_content_digest(
    symbol_map: Mapping[str, pd.DataFrame],
    *,
    stage: str,
) -> JsonDict:
    digest = hashlib.sha256()
    digest.update(f"{_PREPARED_FRAME_DIGEST_CONTRACT_VERSION}\n".encode("ascii"))
    digest.update(f"pandas={pd.__version__}\nstage={stage}\n".encode("ascii"))
    row_count = 0
    column_counts: list[int] = []
    for symbol in sorted(str(value) for value in symbol_map):
        frame = symbol_map[symbol]
        if not isinstance(frame, pd.DataFrame):
            raise TypeError(f"prepared_frame_digest_requires_dataframe:{stage}:{symbol}")
        header = {
            "symbol": symbol,
            "shape": [int(frame.shape[0]), int(frame.shape[1])],
            "index_type": type(frame.index).__name__,
            "index_name": repr(frame.index.name),
            "index_dtype": str(frame.index.dtype),
            "columns": [repr(value) for value in frame.columns.tolist()],
            "dtypes": [str(value) for value in frame.dtypes.tolist()],
        }
        digest.update(
            json.dumps(
                header,
                ensure_ascii=True,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        )
        digest.update(b"\n")
        value_hashes = pd.util.hash_pandas_object(
            frame,
            index=True,
            categorize=False,
        ).to_numpy(dtype="uint64", copy=False)
        digest.update(value_hashes.astype("<u8", copy=False).tobytes())
        digest.update(b"\n")
        row_count += int(frame.shape[0])
        column_counts.append(int(frame.shape[1]))
    return {
        "contract_version": _PREPARED_FRAME_DIGEST_CONTRACT_VERSION,
        "stage": str(stage),
        "sha256": digest.hexdigest(),
        "pandas_version": str(pd.__version__),
        "symbol_count": int(len(symbol_map)),
        "row_count": int(row_count),
        "column_count_min": min(column_counts) if column_counts else 0,
        "column_count_max": max(column_counts) if column_counts else 0,
        "covers": ["symbol", "index", "columns", "dtype", "values"],
    }


def build_training_setup_context(
    *,
    meta: Mapping[str, object],
    data_root: Path,
    runtime_dir: Path,
    tt: str,
    fine_map: dict[str, pd.DataFrame],
    enable_fundamental: bool,
    enable_sector_features: bool,
    enable_sector_weak_moneyflow_features: bool,
    enable_sector_raw_facts: bool,
    enable_cyq_features: bool,
    enable_market_env_features: bool,
    enable_market_env_probe_features: bool,
    enable_market_env_raw_facts: bool,
    enable_market_env_raw_breadth: bool,
    enable_market_env_global_once: bool,
    enable_holding_age_context: bool,
    enable_stock_behavior_features: bool,
    enable_distribution_risk_candidate_features: bool,
    universe_source: str,
    universe_symbols: list[str],
    candidate_symbols_full: list[str],
    broad_symbols: list[str],
    broad_train_map: dict[str, pd.DataFrame],
    holdout_map: dict[str, pd.DataFrame],
    fine_symbols: list[str],
    broad_stats: Mapping[str, object],
    fine_stats: Mapping[str, object],
    candidate_snapshot_facts: Mapping[str, object],
    selection_mode: str,
    selection_reuse_run_id: str,
    selection_artifact_path: Path,
    fine_selection_policy: Mapping[str, object],
    seed: int,
    max_broad: int,
    max_fine: int,
    window: int,
    min_rows_required: int,
    as_of_date: str,
    env_family: str,
    action_space_family: str,
    seat_symbol_count: int,
    seat_target_position_buckets_eff: list[float],
    observation_builder_fallback_id: str,
    started_at: str,
    git_commit: str,
    trigger: str,
    run_id: str,
    strategy_snapshot: Mapping[str, object],
    build_curriculum_window_plan_fn: _BuildCurriculumWindowPlanFn,
    clip_symbol_map_to_recent_window_fn: _ClipSymbolMapToRecentWindowFn,
    build_runtime_observation_contract_fn: _BuildRuntimeObservationContractFn,
    build_action_space_identity_fn: _BuildActionSpaceIdentityFn,
    hash_symbols_fn: Callable[[list[str]], str],
) -> TrainingSetupContext:
    meta = {
        **dict(meta),
        "data_root": str(data_root.as_posix()),
        "data_layout": "raw/stock/stock_daily/symbol/*_stock_daily.csv (trade_date)",
        "enable_fundamental": bool(enable_fundamental),
        "enable_sector_features": bool(enable_sector_features),
        "enable_sector_weak_moneyflow_features": bool(enable_sector_weak_moneyflow_features),
        "enable_sector_raw_facts": bool(enable_sector_raw_facts),
        "enable_cyq_features": bool(enable_cyq_features),
        "enable_market_env_features": bool(enable_market_env_features),
        "enable_market_env_probe_features": bool(enable_market_env_probe_features),
        "enable_market_env_raw_facts": bool(enable_market_env_raw_facts),
        "enable_market_env_raw_breadth": bool(enable_market_env_raw_breadth),
        "enable_stock_behavior_features": bool(enable_stock_behavior_features),
        "universe_source": universe_source,
        "universe_symbol_count": int(len(universe_symbols)),
        "candidate_symbol_count": int(len(candidate_symbols_full)),
        "broad_symbol_count": int(len(broad_symbols)),
        "broad_train_count": int(len(broad_train_map)),
        "holdout_count": int(len(holdout_map)),
        "holdout_ratio": 0.2,
        "holdout_strategy": "seeded_ratio_split_v1",
        "fine_symbol_count": int(len(fine_symbols)),
        "broad_symbols_hash": hash_symbols_fn(broad_symbols),
        "fine_symbols_hash": hash_symbols_fn(fine_symbols),
        "broad_data_stats": broad_stats,
        "fine_data_stats": fine_stats,
        "candidate_snapshot_path": str(candidate_snapshot_facts.get("candidate_snapshot_path") or ""),
        "candidate_snapshot_name": str(candidate_snapshot_facts.get("candidate_snapshot_name") or ""),
        "candidate_snapshot_kind": str(candidate_snapshot_facts.get("candidate_snapshot_kind") or ""),
        "candidate_snapshot_as_of_date": str(candidate_snapshot_facts.get("candidate_snapshot_as_of_date") or ""),
        "candidate_snapshot_requested_traders": _list_or_empty(
            candidate_snapshot_facts.get("candidate_snapshot_requested_traders")
        ),
        "candidate_snapshot_trader_counts": _dict_or_empty(
            candidate_snapshot_facts.get("candidate_snapshot_trader_counts")
        ),
        "candidate_snapshot_history_suffix": str(candidate_snapshot_facts.get("candidate_snapshot_history_suffix") or ""),
        "candidate_snapshot_is_partial": bool(candidate_snapshot_facts.get("candidate_snapshot_is_partial")),
        "candidate_generation_version_id": str(candidate_snapshot_facts.get("candidate_generation_version_id") or ""),
        "selector_replay_identity": _dict_or_empty(candidate_snapshot_facts.get("selector_replay_identity")),
        "candidate_stock_selector_version_id": str(candidate_snapshot_facts.get("candidate_stock_selector_version_id") or ""),
        "fine_pool_policy": "required_no_broad_fallback",
        "selection_mode": selection_mode,
        "selection_reuse_run_id": selection_reuse_run_id or None,
        "selection_artifact_path": str(selection_artifact_path.as_posix()),
        "fine_selection_policy": dict(fine_selection_policy),
        "sampling": {"seed": int(seed), "max_broad_symbols": int(max_broad), "max_fine_symbols": int(max_fine)},
    }
    try:
        from zservices.training.stock_selection_quality_service import load_latest_trader_quality_manifest_summary

        meta["upstream_candidate_quality_summary"] = load_latest_trader_quality_manifest_summary(
            runtime_dir=runtime_dir,
            trader_type=str(tt),
            as_of_date=str(as_of_date or ""),
        )
    except Exception as exc:  # noqa: BLE001
        meta["upstream_candidate_quality_summary"] = {
            "status": "error",
            "trader_type": str(tt),
            "source_path": str((Path(runtime_dir) / "stock_selection_quality_last.json").as_posix()),
            "error": str(exc),
        }

    curriculum_plan = _dict_or_empty(
        build_curriculum_window_plan_fn(
            meta=meta,
            window_days=int(window),
            min_rows_required=int(min_rows_required),
        )
    )
    broad_train_map_effective, broad_curriculum_stats = clip_symbol_map_to_recent_window_fn(
        broad_train_map,
        keep_days=_int_or_default(curriculum_plan.get("long_cycle_window_days"), int(window)),
        min_rows_required=int(min_rows_required),
    )
    fine_map_effective, fine_curriculum_stats = clip_symbol_map_to_recent_window_fn(
        fine_map,
        keep_days=_int_or_default(curriculum_plan.get("recent_adaptation_window_days"), int(window)),
        min_rows_required=int(min_rows_required),
    )
    # Keep the legacy current-eval slice for compatibility with existing manifests and
    # post-training diagnostics only; it must never be interpreted as a third training
    # stage or as promotion evidence (policy-RAW paired evidence owns promotion).
    holdout_map_effective, holdout_curriculum_stats = clip_symbol_map_to_recent_window_fn(
        holdout_map if holdout_map else {},
        keep_days=_int_or_default(curriculum_plan.get("current_market_window_days"), int(window)),
        min_rows_required=int(min_rows_required),
    )
    if not broad_train_map_effective:
        broad_train_map_effective = dict(broad_train_map)
    if not holdout_map_effective:
        holdout_map_effective = dict(holdout_map if holdout_map else {})
    meta["prepared_training_data_identity"] = {
        "contract_version": _PREPARED_FRAME_DIGEST_CONTRACT_VERSION,
        "stage1_broad": _build_symbol_frame_map_content_digest(
            broad_train_map_effective,
            stage="stage1_broad",
        ),
        "stage2_fine": _build_symbol_frame_map_content_digest(
            fine_map_effective,
            stage="stage2_fine",
        ),
        "promotion_authority": "facts_only",
    }
    curriculum_plan["effective_stats"] = {
        "broad": dict(broad_curriculum_stats),
        "fine": dict(fine_curriculum_stats),
        "eval": dict(holdout_curriculum_stats),
    }
    meta["curriculum_window_plan"] = dict(curriculum_plan)
    observation_contract = _dict_or_empty(
        build_runtime_observation_contract_fn(
            enable_fundamental=bool(enable_fundamental),
            enable_sector_features=bool(enable_sector_features),
            enable_sector_weak_moneyflow_features=bool(enable_sector_weak_moneyflow_features),
            enable_sector_raw_facts=bool(enable_sector_raw_facts),
            enable_cyq_features=bool(enable_cyq_features),
            enable_market_env_features=bool(enable_market_env_features),
            enable_market_env_probe_features=bool(enable_market_env_probe_features),
            enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
            enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
            enable_market_env_global_once=bool(enable_market_env_global_once),
            enable_holding_age_context=bool(enable_holding_age_context),
            enable_stock_behavior_features=bool(enable_stock_behavior_features),
            enable_distribution_risk_candidate_features=bool(enable_distribution_risk_candidate_features),
            env_family=str(env_family),
            seat_symbol_count=int(seat_symbol_count),
            seat_target_position_buckets=list(seat_target_position_buckets_eff),
        )
    )
    meta["observation_contract"] = dict(observation_contract)
    meta["observation_schema_version"] = str(observation_contract.get("schema_version") or "")
    meta["feature_set_id"] = str(observation_contract.get("feature_set_id") or "")
    meta["observation_builder_id"] = str(
        observation_contract.get("observation_builder_id") or observation_builder_fallback_id or ""
    )
    meta["env_family_effective"] = str(observation_contract.get("env_family") or env_family)
    meta["seat_symbol_count_effective"] = _int_or_default(
        observation_contract.get("seat_symbol_count"),
        int(seat_symbol_count),
    )
    meta["seat_target_position_buckets_effective"] = _list_or_empty(
        observation_contract.get("seat_target_position_buckets")
    )
    meta["seat_target_bucket_count_effective"] = _int_or_default(
        observation_contract.get("seat_target_bucket_count"),
        0,
    )
    meta["observation_runtime_consistency"] = {"status": "pending", "failure_reason": None, "entries": []}
    action_space_identity = _dict_or_empty(
        build_action_space_identity_fn(
            env_family=str(observation_contract.get("env_family") or env_family),
            action_space_family=str(action_space_family),
            target_position_buckets=_float_list_or_empty(observation_contract.get("seat_target_position_buckets")),
        )
    )
    meta["action_space_family"] = str(action_space_identity.get("family") or "")
    meta["action_space_version"] = str(action_space_identity.get("version") or "")
    meta["action_space_projection_mode"] = str(action_space_identity.get("projection_mode") or "")

    return {
        "meta": meta,
        "selection_fact": {
            "data_root": str(data_root.as_posix()),
            "data_layout": "raw/stock/stock_daily/symbol/*_stock_daily.csv (trade_date)",
            "enable_fundamental": bool(enable_fundamental),
            "enable_sector_features": bool(enable_sector_features),
            "enable_sector_weak_moneyflow_features": bool(enable_sector_weak_moneyflow_features),
            "enable_sector_raw_facts": bool(enable_sector_raw_facts),
            "enable_cyq_features": bool(enable_cyq_features),
            "enable_market_env_features": bool(enable_market_env_features),
            "enable_market_env_probe_features": bool(enable_market_env_probe_features),
            "enable_market_env_raw_facts": bool(enable_market_env_raw_facts),
            "enable_market_env_raw_breadth": bool(enable_market_env_raw_breadth),
            "enable_stock_behavior_features": bool(enable_stock_behavior_features),
            "universe_source": universe_source,
            "universe_symbol_count": int(len(universe_symbols)),
            "candidate_symbol_count": int(len(candidate_symbols_full)),
            "broad_symbol_count": int(len(broad_symbols)),
            "broad_train_count": int(len(broad_train_map)),
            "holdout_count": int(len(holdout_map)),
            "holdout_ratio": 0.2,
            "holdout_strategy": "seeded_ratio_split_v1",
            "training_symbol_holdout_scope": str(
                meta.get("training_symbol_holdout_scope") or "stage1_only_v1"
            ),
            "training_symbol_holdout": _dict_or_empty(
                meta.get("training_symbol_holdout")
            ),
            "fine_symbol_count": int(len(fine_symbols)),
            "broad_symbols_hash": hash_symbols_fn(broad_symbols),
            "fine_symbols_hash": hash_symbols_fn(fine_symbols),
            "broad_data_stats": broad_stats,
            "fine_data_stats": fine_stats,
            "candidate_snapshot_path": str(candidate_snapshot_facts.get("candidate_snapshot_path") or ""),
            "candidate_snapshot_name": str(candidate_snapshot_facts.get("candidate_snapshot_name") or ""),
            "candidate_snapshot_as_of_date": str(candidate_snapshot_facts.get("candidate_snapshot_as_of_date") or ""),
            "candidate_snapshot_requested_traders": _list_or_empty(
                candidate_snapshot_facts.get("candidate_snapshot_requested_traders")
            ),
            "candidate_snapshot_trader_counts": _dict_or_empty(
                candidate_snapshot_facts.get("candidate_snapshot_trader_counts")
            ),
            "candidate_snapshot_history_suffix": str(candidate_snapshot_facts.get("candidate_snapshot_history_suffix") or ""),
            "candidate_snapshot_is_partial": bool(candidate_snapshot_facts.get("candidate_snapshot_is_partial")),
            "candidate_generation_version_id": str(candidate_snapshot_facts.get("candidate_generation_version_id") or ""),
            "candidate_stock_selector_version_id": str(candidate_snapshot_facts.get("candidate_stock_selector_version_id") or ""),
            "selector_replay_identity": _dict_or_empty(candidate_snapshot_facts.get("selector_replay_identity")),
            "fine_pool_policy": "required_no_broad_fallback",
            "selection_mode": selection_mode,
            "selection_reuse_run_id": selection_reuse_run_id or None,
            "selection_artifact_path": str(selection_artifact_path.as_posix()),
            "fine_selection_policy": dict(fine_selection_policy),
            "sampling": {
                "seed": int(seed),
                "max_broad_symbols": int(max_broad),
                "max_fine_symbols": int(max_fine),
            },
        },
        "curriculum_plan": dict(curriculum_plan),
        "observation_contract": dict(observation_contract),
        "action_space_identity": dict(action_space_identity),
        "broad_train_map_effective": dict(broad_train_map_effective),
        "fine_map_effective": dict(fine_map_effective),
        "holdout_map_effective": dict(holdout_map_effective),
    }
