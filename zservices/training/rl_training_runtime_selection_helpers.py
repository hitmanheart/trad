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
    if selection_reuse_effective_path is not None:
        raw_selection_artifact = read_json_dict_fn(selection_reuse_effective_path)
        if not isinstance(raw_selection_artifact, Mapping):
            raise RuntimeError("selection_artifact_invalid")
        selection_artifact_obj = _json_dict(raw_selection_artifact)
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
        if stock_pool_symbols:
            broad_symbols_src, reuse_broad_diag = restrict_symbols_to_formal_universe_fn(
                symbols=broad_symbols_src,
                allowed_symbols=stock_pool_symbols,
                label="reused_broad_formal_stock_pool",
            )
            pool_filters["reused_broad_formal_stock_pool"] = _json_dict(reuse_broad_diag)
            selection_requested_holdout_symbols, reuse_holdout_diag = restrict_symbols_to_formal_universe_fn(
                symbols=selection_requested_holdout_symbols,
                allowed_symbols=stock_pool_symbols,
                label="reused_holdout_formal_stock_pool",
            )
            pool_filters["reused_holdout_formal_stock_pool"] = _json_dict(reuse_holdout_diag)
            selection_requested_broad_train_symbols, reuse_broad_train_diag = (
                restrict_symbols_to_formal_universe_fn(
                    symbols=selection_requested_broad_train_symbols,
                    allowed_symbols=stock_pool_symbols,
                    label="reused_broad_train_formal_stock_pool",
                )
            )
            pool_filters["reused_broad_train_formal_stock_pool"] = _json_dict(reuse_broad_train_diag)
            selection_requested_fine_symbols, reuse_fine_diag = restrict_symbols_to_formal_universe_fn(
                symbols=selection_requested_fine_symbols,
                allowed_symbols=stock_pool_symbols,
                label="reused_fine_formal_stock_pool",
            )
            pool_filters["reused_fine_formal_stock_pool"] = _json_dict(reuse_fine_diag)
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
