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
        "pick_symbols_with_data_fn": lambda **_kwargs: pytest.fail("selector snapshot must not sample universe"),
    }


def test_selector_snapshot_uses_selected_symbols_for_broad_stage() -> None:
    result = resolve_selection_and_broad_load(**_selector_snapshot_kwargs())

    assert result["selection_mode"] == "selector_snapshot_selected_symbols"
    assert result["broad_symbols"] == ["000001.SZ", "000002.SZ"]


def test_selector_snapshot_without_selected_symbols_fails_closed() -> None:
    kwargs = _selector_snapshot_kwargs()
    kwargs["candidate_symbols_full"] = []

    with pytest.raises(RuntimeError, match="selector_snapshot_selected_symbols_missing"):
        resolve_selection_and_broad_load(**kwargs)
