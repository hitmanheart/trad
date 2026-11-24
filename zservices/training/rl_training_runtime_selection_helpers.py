"""
文件路径：zservices/training/rl_training_runtime_selection_helpers.py
文件名：rl_training_runtime_selection_helpers.py
文件职责：承接 rl_training_runtime 中训练 run 的 selection artifact 复用、formal universe 限制与 broad load 逻辑。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import TypedDict

import pandas as pd

from share.utils.json_mapping import as_json_dict as _json_dict

JsonDict = dict[str, object]
SymbolWindowLoader = Callable[[str], pd.DataFrame | None]
FineSelectionPolicyResolver = Callable[..., Mapping[str, object]]
SessionWindowLoaderBuilder = Callable[..., SymbolWindowLoader]
SelectionArtifactPathResolver = Callable[..., Path | None]
JsonDictReader = Callable[[Path], object]
FormalUniverseRestrictor = Callable[..., tuple[list[str], Mapping[str, object]]]
SymbolDataLoader = Callable[..., tuple[list[str], dict[str, pd.DataFrame], Mapping[str, object]]]


class TrainingCyqHistoryUnavailable(RuntimeError):
    """The selected input pool has no symbols with local CYQ history."""

    def __init__(self, pool: str) -> None:
        super().__init__(f"data_readiness:training_cyq_history_missing:{pool}")


class FrozenSelectionOutsideFormalStockPool(RuntimeError):
    """The current stock pool cannot accept the complete frozen selection."""


def _require_cyq_history_for_nonempty_pool(pool_filters: Mapping[str, object], pool: str) -> None:
    stats = _json_dict(pool_filters.get(pool))
    input_count = stats.get("input_count")
    if isinstance(input_count, int) and input_count > 0 and stats.get("removed_missing_cyq_count") == input_count:
        raise TrainingCyqHistoryUnavailable(pool)


class SelectionAndBroadLoadResult(TypedDict):
    selection_reuse_run_id: str
    selection_mode: str
    selection_reuse_effective_path: Path | None
    selection_requested_holdout_symbols: list[str]
    selection_requested_broad_train_symbols: list[str]
    selection_requested_fine_symbols: list[str]
    fine_selection_policy: JsonDict
    load_symbol_window_with_session_cache: SymbolWindowLoader
    broad_symbols: list[str]
    broad_map: dict[str, pd.DataFrame]
    broad_stats: JsonDict
    pool_filters: JsonDict


class TrainingSymbolHoldoutResult(TypedDict):
    fine_symbols: list[str]
    fine_map: dict[str, pd.DataFrame]
    diagnostics: JsonDict


TRAINING_SYMBOL_HOLDOUT_SCOPE_STAGE1_ONLY = "stage1_only_v1"
TRAINING_SYMBOL_HOLDOUT_SCOPE_ALL_STAGES = "all_training_stages_v1"


def resolve_training_symbol_holdout_scope(
    *,
    meta: Mapping[str, object],
    active_symbol_permutation_policy: str,
) -> str:
    scope = str(
        meta.get("training_symbol_holdout_scope")
        or TRAINING_SYMBOL_HOLDOUT_SCOPE_STAGE1_ONLY
    ).strip().lower()
    if scope not in {
        TRAINING_SYMBOL_HOLDOUT_SCOPE_STAGE1_ONLY,
        TRAINING_SYMBOL_HOLDOUT_SCOPE_ALL_STAGES,
    }:
        raise ValueError(f"unsupported_training_symbol_holdout_scope:{scope}")
    if scope == TRAINING_SYMBOL_HOLDOUT_SCOPE_ALL_STAGES:
        if str(active_symbol_permutation_policy) != "episode_static_v1":
            raise ValueError(
                "all_training_stages_holdout_requires_episode_static_symbols"
            )
        if not bool(meta.get("disable_incumbent_continue", False)):
            raise ValueError(
                "all_training_stages_holdout_requires_scratch_training"
            )
    return scope


def apply_training_symbol_holdout_scope(
    *,
    scope: str,
    holdout_symbols: Sequence[str],
    fine_symbols: Sequence[str],
    fine_map: Mapping[str, pd.DataFrame],
    minimum_fine_symbol_count: int,
) -> TrainingSymbolHoldoutResult:
    normalized_holdout = [
        str(symbol).strip()
        for symbol in holdout_symbols
        if str(symbol).strip()
    ]
    normalized_fine = [
        str(symbol).strip()
        for symbol in fine_symbols
        if str(symbol).strip()
    ]
    holdout_set = set(normalized_holdout)
    overlap_before = [symbol for symbol in normalized_fine if symbol in holdout_set]
    if str(scope) == TRAINING_SYMBOL_HOLDOUT_SCOPE_ALL_STAGES:
        effective_fine = [symbol for symbol in normalized_fine if symbol not in holdout_set]
    else:
        effective_fine = list(normalized_fine)
    effective_map = {
        symbol: fine_map[symbol]
        for symbol in effective_fine
        if symbol in fine_map
    }
    overlap_after = [symbol for symbol in effective_fine if symbol in holdout_set]
    minimum_count = max(1, int(minimum_fine_symbol_count))
    if (
        str(scope) == TRAINING_SYMBOL_HOLDOUT_SCOPE_ALL_STAGES
        and len(effective_map) < minimum_count
    ):
        raise RuntimeError(
            "all_training_stages_holdout_fine_symbols_insufficient:"
            f"effective={len(effective_map)}:required={minimum_count}"
        )
    if (
        str(scope) == TRAINING_SYMBOL_HOLDOUT_SCOPE_ALL_STAGES
        and overlap_after
    ):
        raise RuntimeError("all_training_stages_holdout_overlap_remaining")
    return {
        "fine_symbols": list(effective_fine),
        "fine_map": dict(effective_map),
        "diagnostics": {
            "scope": str(scope),
            "holdout_symbol_count": int(len(normalized_holdout)),
            "fine_symbol_count_before": int(len(normalized_fine)),
            "fine_symbol_count_after": int(len(effective_fine)),
            "holdout_fine_overlap_before": int(len(overlap_before)),
            "holdout_fine_overlap_after": int(len(overlap_after)),
            "excluded_from_fine_count": int(len(normalized_fine) - len(effective_fine)),
            "minimum_fine_symbol_count": int(minimum_count),
            "facts_only": True,
        },
    }




def _list_value(value: object) -> list[object]:
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return list(value)
    return []


def resolve_selection_and_broad_load(
    *,
    trader_type: str,
    meta: JsonDict,
    runtime_dir: Path,
    stock_pool_symbols: list[str],
    universe_symbols: list[str],
    candidate_symbols_full: list[str],
    candidate_snapshot_kind: str,
    max_broad: int,
    max_fine: int,
    seed: int,
    min_rows_required: int,
    data_root: Path,
    window_days: int,
    as_of_date: str,
    pool_filters: JsonDict,
    resolve_fine_selection_policy_fn: FineSelectionPolicyResolver,
    build_session_ohlcv_window_loader_fn: SessionWindowLoaderBuilder,
    resolve_selection_artifact_path_fn: SelectionArtifactPathResolver,
    read_json_dict_fn: JsonDictReader,
    restrict_symbols_to_formal_universe_fn: FormalUniverseRestrictor,
    load_fixed_symbols_with_data_fn: SymbolDataLoader,
    pick_symbols_with_data_fn: SymbolDataLoader,
) -> SelectionAndBroadLoadResult:
    selection_reuse_run_id = str(meta.get("selection_reuse_run_id") or "").strip()
    selection_artifact_hint = str(meta.get("selection_artifact_path") or "").strip()
    selection_mode = "sampled"
    selection_reuse_effective_path: Path | None = None
    selection_requested_holdout_symbols: list[str] = []
    selection_requested_broad_train_symbols: list[str] = []
    selection_requested_fine_symbols: list[str] = []
    candidate_snapshot_kind_value = str(candidate_snapshot_kind).strip()
    fine_selection_policy = _json_dict(
        resolve_fine_selection_policy_fn(
            trader_type=trader_type,
            meta=meta,
            max_loaded=int(max_fine),
        )
    )
    meta["fine_selection_policy"] = dict(fine_selection_policy)
    load_symbol_window_with_session_cache = build_session_ohlcv_window_loader_fn(
        meta=meta,
        data_root=data_root,
        window_days=int(window_days),
        as_of_date=as_of_date,
        min_rows_required=int(min_rows_required),
    )

    selection_artifact_obj: JsonDict | None = None
    selection_reuse_effective_path = resolve_selection_artifact_path_fn(
        selection_artifact_hint=selection_artifact_hint,
        selection_reuse_run_id=selection_reuse_run_id,
        runtime_dir=runtime_dir,
    )
    if selection_reuse_run_id and selection_reuse_effective_path is None:
        raise RuntimeError("selection_reuse_artifact_missing")
    if selection_reuse_effective_path is None:
        _require_cyq_history_for_nonempty_pool(pool_filters, "candidate")
    if selection_reuse_effective_path is not None:
        raw_selection_artifact = read_json_dict_fn(selection_reuse_effective_path)
        if not isinstance(raw_selection_artifact, Mapping):
            raise RuntimeError("selection_artifact_invalid")
        selection_artifact_obj = _json_dict(raw_selection_artifact)
        requested_holdout_scope = str(
            meta.get("training_symbol_holdout_scope")
            or TRAINING_SYMBOL_HOLDOUT_SCOPE_STAGE1_ONLY
        ).strip().lower()
        artifact_holdout_scope = str(
            selection_artifact_obj.get("training_symbol_holdout_scope")
            or TRAINING_SYMBOL_HOLDOUT_SCOPE_STAGE1_ONLY
        ).strip().lower()
        if artifact_holdout_scope != requested_holdout_scope:
            raise RuntimeError(
                "selection_artifact_training_symbol_holdout_scope_mismatch:"
                f"requested={requested_holdout_scope}:artifact={artifact_holdout_scope}"
            )
        art_tt = str(selection_artifact_obj.get("trader_type") or "").strip().lower()
        if art_tt and art_tt != str(trader_type):
            raise RuntimeError("selection_artifact_trader_type_mismatch")
        selection_mode = "reused_artifact"
        selection_requested_holdout_symbols = [
            str(s).strip() for s in _list_value(selection_artifact_obj.get("holdout_symbols")) if str(s).strip()
        ]
        selection_requested_broad_train_symbols = [
            str(s).strip() for s in _list_value(selection_artifact_obj.get("broad_train_symbols")) if str(s).strip()
        ]
        selection_requested_fine_symbols = [
            str(s).strip() for s in _list_value(selection_artifact_obj.get("fine_symbols")) if str(s).strip()
        ]
        broad_symbols_src = [
            str(s).strip() for s in _list_value(selection_artifact_obj.get("broad_symbols")) if str(s).strip()
        ]
        if not stock_pool_symbols:
            raise FrozenSelectionOutsideFormalStockPool("selection_artifact_formal_stock_pool_unavailable")
        frozen_symbols = list(dict.fromkeys(
            broad_symbols_src
            + selection_requested_holdout_symbols
            + selection_requested_broad_train_symbols
            + selection_requested_fine_symbols
        ))
        allowed_frozen_symbols, reuse_diag = restrict_symbols_to_formal_universe_fn(
            symbols=frozen_symbols,
            allowed_symbols=stock_pool_symbols,
            label="reused_selection_formal_stock_pool",
        )
        if len(allowed_frozen_symbols) != len(frozen_symbols):
            raise FrozenSelectionOutsideFormalStockPool(
                "selection_artifact_outside_formal_stock_pool:"
                f"removed_count={len(frozen_symbols) - len(allowed_frozen_symbols)}"
            )
        pool_filters["reused_selection_formal_stock_pool"] = _json_dict(reuse_diag)
        if not broad_symbols_src:
            raise RuntimeError("selection_artifact_missing_broad_symbols")
        broad_symbols, broad_map, broad_stats = load_fixed_symbols_with_data_fn(
            symbols=broad_symbols_src,
            label="broad",
            min_rows_required=int(min_rows_required),
            load_symbol_window=load_symbol_window_with_session_cache,
        )
    elif candidate_snapshot_kind_value == "formal_selector_snapshot_selected_symbols_v1":
        if not candidate_symbols_full:
            raise RuntimeError("selector_snapshot_selected_symbols_missing")
        selection_mode = "selector_snapshot_selected_symbols"
        broad_symbols_src = list(candidate_symbols_full[: int(max_broad)])
        broad_symbols, broad_map, broad_stats = load_fixed_symbols_with_data_fn(
            symbols=broad_symbols_src,
            label="broad",
            min_rows_required=int(min_rows_required),
            load_symbol_window=load_symbol_window_with_session_cache,
        )
    elif candidate_snapshot_kind_value == "candidate_symbols_snapshot_v1" and candidate_symbols_full:
        # Keep stage1 inside the trader-specific candidate order. Data-invalid
        # names may be skipped only within this non-frozen candidate sequence.
        selection_mode = "candidate_snapshot_symbols"
        broad_symbols_src = list(candidate_symbols_full)
        if not broad_symbols_src:
            raise RuntimeError("candidate_snapshot_broad_symbols_missing")
        broad_symbols, broad_map, broad_stats = pick_symbols_with_data_fn(
            pool=broad_symbols_src,
            max_loaded=int(max_broad),
            seed0=int(seed),
            min_rows_required=int(min_rows_required),
            load_symbol_window=load_symbol_window_with_session_cache,
            preserve_candidate_order=True,
            ordered_prefix_target=int(max_broad),
            backfill_shuffle=False,
        )
    else:
        _require_cyq_history_for_nonempty_pool(pool_filters, "universe")
        broad_symbols, broad_map, broad_stats = pick_symbols_with_data_fn(
            pool=universe_symbols,
            max_loaded=max_broad,
            seed0=seed,
            min_rows_required=int(min_rows_required),
            load_symbol_window=load_symbol_window_with_session_cache,
        )

    return {
        "selection_reuse_run_id": str(selection_reuse_run_id),
        "selection_mode": str(selection_mode),
        "selection_reuse_effective_path": selection_reuse_effective_path,
        "selection_requested_holdout_symbols": list(selection_requested_holdout_symbols),
        "selection_requested_broad_train_symbols": list(selection_requested_broad_train_symbols),
        "selection_requested_fine_symbols": list(selection_requested_fine_symbols),
        "fine_selection_policy": dict(fine_selection_policy),
        "load_symbol_window_with_session_cache": load_symbol_window_with_session_cache,
        "broad_symbols": list(broad_symbols),
        "broad_map": dict(broad_map),
        "broad_stats": dict(broad_stats),
        "pool_filters": dict(pool_filters),
    }
