"""
文件路径：tests/unit/zservices/training/test_rl_training_runtime_selection_helpers.py
文件名：test_rl_training_runtime_selection_helpers.py
文件职责：验证 RL runtime 对冻结 current-selector TopK 的训练池对齐。
"""

from pathlib import Path

import pytest

from zservices.training.rl_training_runtime_selection_helpers import resolve_selection_and_broad_load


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
