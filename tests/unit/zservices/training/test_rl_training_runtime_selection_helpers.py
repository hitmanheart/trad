"""
文件路径：tests/unit/zservices/training/test_rl_training_runtime_selection_helpers.py
文件名：test_rl_training_runtime_selection_helpers.py
文件职责：验证 RL runtime 对冻结 current-selector TopK 的训练池对齐。
"""

from pathlib import Path

import pytest

from zservices.training.rl_training_runtime_data import _resolve_selection_artifact_path, _restrict_symbols_to_formal_universe
from zservices.training.rl_training_runtime_selection_helpers import (
    TRAINING_SYMBOL_HOLDOUT_SCOPE_ALL_STAGES,
    TRAINING_SYMBOL_HOLDOUT_SCOPE_STAGE1_ONLY,
    FrozenSelectionOutsideFormalStockPool,
    apply_training_symbol_holdout_scope,
    resolve_selection_and_broad_load,
    resolve_training_symbol_holdout_scope,
)


def _fixed_loader(*, symbols: list[str], **_kwargs: object):
    return list(symbols), {symbol: object() for symbol in symbols}, {"pool_size": len(symbols)}


def _candidate_loader(*, pool: list[str], max_loaded: int, **kwargs: object):
    assert kwargs["preserve_candidate_order"] is True
    assert kwargs["ordered_prefix_target"] == max_loaded
    assert kwargs["backfill_shuffle"] is False
    picked = list(pool[:max_loaded])
    return picked, {symbol: object() for symbol in picked}, {"pool_size": len(pool)}


def _selector_snapshot_kwargs() -> dict[str, object]:
    return {
        "trader_type": "opportunistic",
        "meta": {},
        "runtime_dir": Path("runtime_data"),
        "stock_pool_symbols": [],
        "universe_symbols": ["random_a", "random_b"],
        "candidate_symbols_full": ["000001.SZ", "000002.SZ"],
        "candidate_snapshot_kind": "formal_selector_snapshot_selected_symbols_v1",
        "max_broad": 240,
        "max_fine": 360,
        "seed": 7,
        "min_rows_required": 30,
        "data_root": Path("trad_data"),
        "window_days": 80,
        "as_of_date": "2026-07-24",
        "pool_filters": {},
        "resolve_fine_selection_policy_fn": lambda **_kwargs: {},
        "build_session_ohlcv_window_loader_fn": lambda **_kwargs: lambda _symbol: None,
        "resolve_selection_artifact_path_fn": lambda **_kwargs: None,
        "read_json_dict_fn": lambda _path: {},
        "restrict_symbols_to_formal_universe_fn": lambda **kwargs: (list(kwargs["symbols"]), {}),
        "load_fixed_symbols_with_data_fn": _fixed_loader,
        "pick_symbols_with_data_fn": _candidate_loader,
    }


def test_selector_snapshot_uses_selected_symbols_for_broad_stage() -> None:
    kwargs = _selector_snapshot_kwargs()
    kwargs["pick_symbols_with_data_fn"] = lambda **_kwargs: pytest.fail(
        "formal selector snapshot must remain fixed"
    )

    result = resolve_selection_and_broad_load(**kwargs)

    assert result["selection_mode"] == "selector_snapshot_selected_symbols"
    assert result["broad_symbols"] == ["000001.SZ", "000002.SZ"]


@pytest.mark.parametrize(
    ("pool", "reason"),
    [
        (["000001.SZ"], "selection_artifact_outside_formal_stock_pool:removed_count=1"),
        ([], "selection_artifact_formal_stock_pool_unavailable"),
    ],
)
def test_frozen_selection_rejects_pool_conflict_before_loading(pool: list[str], reason: str) -> None:
    kwargs = _selector_snapshot_kwargs()
    kwargs.update(
        stock_pool_symbols=pool,
        resolve_selection_artifact_path_fn=lambda **_: Path("selection_symbols.json"),
        read_json_dict_fn=lambda _: {"broad_symbols": ["000001.SZ"], "fine_symbols": ["000002.SZ"]},
        restrict_symbols_to_formal_universe_fn=_restrict_symbols_to_formal_universe,
        load_fixed_symbols_with_data_fn=lambda **_: pytest.fail("conflicting frozen selection reached data loading"),
    )

    with pytest.raises(FrozenSelectionOutsideFormalStockPool, match=reason):
        resolve_selection_and_broad_load(**kwargs)


def test_training_symbol_holdout_scope_keeps_default_fine_pool_unchanged() -> None:
    fine_map = {symbol: object() for symbol in ["A", "B"]}

    result = apply_training_symbol_holdout_scope(
        scope=TRAINING_SYMBOL_HOLDOUT_SCOPE_STAGE1_ONLY,
        holdout_symbols=["B"],
        fine_symbols=["A", "B"],
        fine_map=fine_map,
        minimum_fine_symbol_count=2,
    )

    assert result["fine_symbols"] == ["A", "B"]
    assert result["diagnostics"]["holdout_fine_overlap_before"] == 1
    assert result["diagnostics"]["holdout_fine_overlap_after"] == 1


def test_all_training_stages_holdout_removes_holdout_from_fine_pool() -> None:
    fine_map = {symbol: object() for symbol in ["A", "B", "C"]}

    result = apply_training_symbol_holdout_scope(
        scope=TRAINING_SYMBOL_HOLDOUT_SCOPE_ALL_STAGES,
        holdout_symbols=["B"],
        fine_symbols=["A", "B", "C"],
        fine_map=fine_map,
        minimum_fine_symbol_count=2,
    )

    assert result["fine_symbols"] == ["A", "C"]
    assert set(result["fine_map"]) == {"A", "C"}
    assert result["diagnostics"]["holdout_fine_overlap_before"] == 1
    assert result["diagnostics"]["holdout_fine_overlap_after"] == 0
    assert result["diagnostics"]["excluded_from_fine_count"] == 1


def test_all_training_stages_holdout_requires_static_scratch_training() -> None:
    assert (
        resolve_training_symbol_holdout_scope(
            meta={"disable_incumbent_continue": True},
            active_symbol_permutation_policy="episode_static_v1",
        )
        == TRAINING_SYMBOL_HOLDOUT_SCOPE_STAGE1_ONLY
    )
    assert (
        resolve_training_symbol_holdout_scope(
            meta={
                "training_symbol_holdout_scope": TRAINING_SYMBOL_HOLDOUT_SCOPE_ALL_STAGES,
                "disable_incumbent_continue": True,
            },
            active_symbol_permutation_policy="episode_static_v1",
        )
        == TRAINING_SYMBOL_HOLDOUT_SCOPE_ALL_STAGES
    )
    with pytest.raises(ValueError, match="requires_episode_static"):
        resolve_training_symbol_holdout_scope(
            meta={
                "training_symbol_holdout_scope": TRAINING_SYMBOL_HOLDOUT_SCOPE_ALL_STAGES,
                "disable_incumbent_continue": True,
            },
            active_symbol_permutation_policy="selector_daily_held_first_v1",
        )
    with pytest.raises(ValueError, match="requires_scratch"):
        resolve_training_symbol_holdout_scope(
            meta={"training_symbol_holdout_scope": TRAINING_SYMBOL_HOLDOUT_SCOPE_ALL_STAGES},
            active_symbol_permutation_policy="episode_static_v1",
        )


def test_selection_reuse_run_id_resolves_across_research_batch_roots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    run_id = "rl_explorer_reuse_001"
    source = (
        tmp_path
        / "runtime_data"
        / "research"
        / "rl_training_batches"
        / "batch_source"
        / "explorer"
        / "training_runs"
        / run_id
        / "selection_symbols.json"
    )
    source.parent.mkdir(parents=True)
    source.write_text("{}\n", encoding="utf-8")

    resolved = _resolve_selection_artifact_path(
        selection_artifact_hint="",
        selection_reuse_run_id=run_id,
        runtime_dir=tmp_path / "runtime_data" / "research" / "rl_training_batches" / "batch_current" / "explorer",
    )

    assert resolved == source.resolve()


def test_selection_reuse_run_id_missing_returns_none_for_fail_closed_caller(
    tmp_path: Path,
) -> None:
    resolved = _resolve_selection_artifact_path(
        selection_artifact_hint="",
        selection_reuse_run_id="missing_run",
        runtime_dir=tmp_path / "runtime_data" / "research" / "rl_training_batches" / "batch_current" / "explorer",
    )

    assert resolved is None


def test_candidate_snapshot_uses_trader_candidate_pool_for_broad_stage() -> None:
    kwargs = _selector_snapshot_kwargs()
    kwargs["candidate_snapshot_kind"] = "candidate_symbols_snapshot_v1"
    kwargs["candidate_symbols_full"] = ["000101.SZ", "000102.SZ", "000103.SZ"]
    kwargs["max_broad"] = 2

    result = resolve_selection_and_broad_load(**kwargs)

    assert result["selection_mode"] == "candidate_snapshot_symbols"
    assert result["broad_symbols"] == ["000101.SZ", "000102.SZ"]


def test_candidate_snapshot_skips_untrainable_symbol_and_backfills_in_candidate_order() -> None:
    kwargs = _selector_snapshot_kwargs()
    kwargs["candidate_snapshot_kind"] = "candidate_symbols_snapshot_v1"
    kwargs["candidate_symbols_full"] = ["000101.SZ", "688825.SH", "000103.SZ"]
    kwargs["max_broad"] = 2

    def _loader(*, pool: list[str], max_loaded: int, **loader_kwargs: object):
        assert pool == ["000101.SZ", "688825.SH", "000103.SZ"]
        assert loader_kwargs["preserve_candidate_order"] is True
        assert loader_kwargs["backfill_shuffle"] is False
        picked = [symbol for symbol in pool if symbol != "688825.SH"][:max_loaded]
        return picked, {symbol: object() for symbol in picked}, {
            "pool_size": len(pool),
            "too_short": 1,
        }

    kwargs["pick_symbols_with_data_fn"] = _loader

    result = resolve_selection_and_broad_load(**kwargs)

    assert result["broad_symbols"] == ["000101.SZ", "000103.SZ"]
    assert result["broad_stats"]["too_short"] == 1


def test_selector_snapshot_without_selected_symbols_fails_closed() -> None:
    kwargs = _selector_snapshot_kwargs()
    kwargs["candidate_symbols_full"] = []

    with pytest.raises(RuntimeError, match="selector_snapshot_selected_symbols_missing"):
        resolve_selection_and_broad_load(**kwargs)
