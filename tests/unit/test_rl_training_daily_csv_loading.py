"""
文件路径：tests/unit/test_rl_training_daily_csv_loading.py
文件名：test_rl_training_daily_csv_loading.py
文件职责：验证 RL training runtime 能读取本项目 canonical stock_daily/symbol 数据口径（含 trade_date 列），并兼容 legacy daily.csv。
"""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import pytest

from zservices.training.rl_training_runtime_data import (
    _RL_TRAINING_PREPARED_CACHE_LAST_PRUNE_AT,
    _load_ohlcv_df,
    _load_ohlcv_df_via_session_cache,
    _load_universe_symbols_from_local_daily_dir,
    _prune_rl_training_prepared_cache_dir,
    _resolve_symbol_daily_dir,
)


@pytest.fixture(autouse=True)
def _isolate_prepared_cache_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _RL_TRAINING_PREPARED_CACHE_LAST_PRUNE_AT.clear()
    monkeypatch.setenv("RL_TRAINING_PREPARED_CACHE_ROOT", str(tmp_path / "prepared_cache"))


def _write_csv(path: Path, rows: list[dict]) -> None:
    df = pd.DataFrame(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)


def _cache_dir_factory(base: Path):
    def _factory(kind: str) -> Path:
        out = base / "cache" / str(kind)
        out.mkdir(parents=True, exist_ok=True)
        return out

    return _factory


def test_load_ohlcv_df_supports_stock_daily_trade_date(tmp_path: Path) -> None:
    # Canonical path in this repo: raw/stock/stock_daily/symbol/{SYMBOL}_stock_daily.csv
    sym = "000001.SZ"
    _write_csv(
        tmp_path / f"{sym}_stock_daily.csv",
        [
            {"trade_date": "2026-02-01", "open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 10},
            {"trade_date": "2026-02-02", "open": 1, "high": 2, "low": 0.5, "close": 1.6, "volume": 11},
            {"trade_date": "2026-02-03", "open": 1, "high": 2, "low": 0.5, "close": 1.7, "volume": 12},
        ],
    )
    df = _load_ohlcv_df(
        data_root=tmp_path,
        symbol=sym,
        window_days=10,
        as_of_date="2026-02-03",
        min_rows_required=2,
    )
    assert df is not None
    assert len(df) >= 2
    assert str(df.index.name) == "date"
    for col in ("open", "high", "low", "close", "volume"):
        assert col in df.columns


def test_load_ohlcv_df_supports_legacy_daily_date(tmp_path: Path) -> None:
    sym = "000002.SZ"
    _write_csv(
        tmp_path / f"{sym}_daily.csv",
        [
            {"date": "2026-02-01", "open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 10},
            {"date": "2026-02-02", "open": 1, "high": 2, "low": 0.5, "close": 1.6, "volume": 11},
        ],
    )
    df = _load_ohlcv_df(
        data_root=tmp_path,
        symbol=sym,
        window_days=10,
        as_of_date="2026-02-02",
        min_rows_required=2,
    )
    assert df is not None
    assert len(df) == 2
    assert str(df.index.name) == "date"


def test_universe_symbol_discovery_supports_both_suffixes(tmp_path: Path) -> None:
    _write_csv(
        tmp_path / "000001.SZ_stock_daily.csv",
        [{"trade_date": "2026-02-01", "open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 10}],
    )
    _write_csv(
        tmp_path / "000002.SZ_daily.csv",
        [{"date": "2026-02-01", "open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 10}],
    )
    syms = _load_universe_symbols_from_local_daily_dir(data_root=tmp_path)
    assert "000001.SZ" in syms
    assert "000002.SZ" in syms


def test_resolve_symbol_daily_dir_from_raw_root(tmp_path: Path) -> None:
    raw_root = tmp_path / "raw"
    symbol_dir = raw_root / "stock" / "stock_daily" / "symbol"
    _write_csv(
        symbol_dir / "000001.SZ_stock_daily.csv",
        [{"trade_date": "2026-02-01", "open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 10}],
    )
    resolved = _resolve_symbol_daily_dir(raw_or_symbol_dir=raw_root)
    assert resolved == symbol_dir


def test_resolve_symbol_daily_dir_accepts_positional_argument(tmp_path: Path) -> None:
    raw_root = tmp_path / "raw"
    symbol_dir = raw_root / "stock" / "stock_daily" / "symbol"
    _write_csv(
        symbol_dir / "000001.SZ_stock_daily.csv",
        [{"trade_date": "2026-02-01", "open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 10}],
    )

    resolved = _resolve_symbol_daily_dir(raw_root)

    assert resolved == symbol_dir


def test_load_ohlcv_df_reuses_parsed_cache_without_rereading_csv(
    tmp_path: Path,
    monkeypatch,
) -> None:
    sym = "000003.SZ"
    _write_csv(
        tmp_path / f"{sym}_stock_daily.csv",
        [
            {"trade_date": "2026-02-01", "open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 10},
            {"trade_date": "2026-02-02", "open": 1, "high": 2, "low": 0.5, "close": 1.6, "volume": 11},
            {"trade_date": "2026-02-03", "open": 1, "high": 2, "low": 0.5, "close": 1.7, "volume": 12},
        ],
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_data._get_rl_training_prepared_cache_dir",
        _cache_dir_factory(tmp_path),
    )

    df1 = _load_ohlcv_df(
        data_root=tmp_path,
        symbol=sym,
        window_days=10,
        as_of_date="2026-02-03",
        min_rows_required=2,
    )
    assert df1 is not None

    def _boom(*args, **kwargs):
        raise AssertionError("expected parsed ohlcv cache hit")

    monkeypatch.setattr(pd, "read_csv", _boom)
    df2 = _load_ohlcv_df(
        data_root=tmp_path,
        symbol=sym,
        window_days=10,
        as_of_date="2026-02-03",
        min_rows_required=2,
    )
    assert df2 is not None
    assert list(df2["close"]) == [1.5, 1.6, 1.7]


def test_load_ohlcv_df_invalidates_parsed_cache_when_source_changes(
    tmp_path: Path,
    monkeypatch,
) -> None:
    sym = "000004.SZ"
    source = tmp_path / f"{sym}_stock_daily.csv"
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_data._get_rl_training_prepared_cache_dir",
        _cache_dir_factory(tmp_path),
    )

    _write_csv(
        source,
        [
            {"trade_date": "2026-02-01", "open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 10},
            {"trade_date": "2026-02-02", "open": 1, "high": 2, "low": 0.5, "close": 1.6, "volume": 11},
        ],
    )
    df1 = _load_ohlcv_df(
        data_root=tmp_path,
        symbol=sym,
        window_days=10,
        as_of_date="2026-02-02",
        min_rows_required=2,
    )
    assert df1 is not None
    assert list(df1["close"]) == [1.5, 1.6]

    _write_csv(
        source,
        [
            {"trade_date": "2026-02-01", "open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 10},
            {"trade_date": "2026-02-02", "open": 1, "high": 2, "low": 0.5, "close": 1.6, "volume": 11},
            {"trade_date": "2026-02-03", "open": 1, "high": 2, "low": 0.5, "close": 2.1, "volume": 12},
        ],
    )
    df2 = _load_ohlcv_df(
        data_root=tmp_path,
        symbol=sym,
        window_days=10,
        as_of_date="2026-02-03",
        min_rows_required=2,
    )
    assert df2 is not None
    assert list(df2["close"]) == [1.5, 1.6, 2.1]


def test_load_ohlcv_df_reuses_window_cache_without_rebuilding_slice(
    tmp_path: Path,
    monkeypatch,
) -> None:
    sym = "000005.SZ"
    source = tmp_path / f"{sym}_stock_daily.csv"
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_data._get_rl_training_prepared_cache_dir",
        _cache_dir_factory(tmp_path),
    )
    _write_csv(
        source,
        [
            {"trade_date": "2026-02-01", "open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 10},
            {"trade_date": "2026-02-02", "open": 1, "high": 2, "low": 0.5, "close": 1.6, "volume": 11},
            {"trade_date": "2026-02-03", "open": 1, "high": 2, "low": 0.5, "close": 1.7, "volume": 12},
        ],
    )

    df1 = _load_ohlcv_df(
        data_root=tmp_path,
        symbol=sym,
        window_days=10,
        as_of_date="2026-02-03",
        min_rows_required=2,
    )
    assert df1 is not None

    def _boom(*args, **kwargs):
        raise AssertionError("expected ohlcv window cache hit")

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_data._load_or_parse_symbol_daily_df",
        _boom,
    )
    df2 = _load_ohlcv_df(
        data_root=tmp_path,
        symbol=sym,
        window_days=10,
        as_of_date="2026-02-03",
        min_rows_required=2,
    )
    assert df2 is not None
    assert list(df2["close"]) == [1.5, 1.6, 1.7]


def test_load_ohlcv_df_window_cache_respects_window_params(
    tmp_path: Path,
    monkeypatch,
) -> None:
    sym = "000006.SZ"
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_data._get_rl_training_prepared_cache_dir",
        _cache_dir_factory(tmp_path),
    )
    _write_csv(
        tmp_path / f"{sym}_stock_daily.csv",
        [
            {"trade_date": "2026-02-01", "open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 10},
            {"trade_date": "2026-02-02", "open": 1, "high": 2, "low": 0.5, "close": 1.6, "volume": 11},
            {"trade_date": "2026-02-03", "open": 1, "high": 2, "low": 0.5, "close": 1.7, "volume": 12},
        ],
    )
    df1 = _load_ohlcv_df(
        data_root=tmp_path,
        symbol=sym,
        window_days=10,
        as_of_date="2026-02-02",
        min_rows_required=2,
    )
    df2 = _load_ohlcv_df(
        data_root=tmp_path,
        symbol=sym,
        window_days=10,
        as_of_date="2026-02-03",
        min_rows_required=2,
    )
    assert df1 is not None and df2 is not None
    assert list(df1["close"]) == [1.5, 1.6]
    assert list(df2["close"]) == [1.5, 1.6, 1.7]


def test_prune_rl_training_prepared_cache_dir_removes_oldest_files_when_oversized(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_data._get_rl_training_prepared_cache_dir",
        _cache_dir_factory(tmp_path),
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_data._get_rl_training_prepared_cache_max_size_mb",
        lambda kind: 1,
    )

    cache_dir = _cache_dir_factory(tmp_path)("ohlcv_parsed")
    old_a = cache_dir / "old_a.pkl"
    old_b = cache_dir / "old_b.pkl"
    new_c = cache_dir / "new_c.pkl"
    old_a.write_bytes(b"a" * 400_000)
    old_b.write_bytes(b"b" * 400_000)
    new_c.write_bytes(b"c" * 400_000)
    os.utime(old_a, (1, 1))
    os.utime(old_b, (2, 2))
    os.utime(new_c, (3, 3))

    summary = _prune_rl_training_prepared_cache_dir("ohlcv_parsed")

    assert summary["removed_files"] == 1
    assert old_a.exists() is False
    assert old_b.exists() is True
    assert new_c.exists() is True


def test_load_ohlcv_df_write_path_prunes_old_parsed_cache_and_keeps_new_cache(
    tmp_path: Path,
    monkeypatch,
) -> None:
    _RL_TRAINING_PREPARED_CACHE_LAST_PRUNE_AT.clear()
    sym = "000007.SZ"
    source = tmp_path / f"{sym}_stock_daily.csv"
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_data._get_rl_training_prepared_cache_dir",
        _cache_dir_factory(tmp_path),
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_data._get_rl_training_prepared_cache_max_size_mb",
        lambda kind: 1,
    )

    parsed_cache_dir = _cache_dir_factory(tmp_path)("ohlcv_parsed")
    stale_a = parsed_cache_dir / "stale_a.pkl"
    stale_b = parsed_cache_dir / "stale_b.pkl"
    stale_a.write_bytes(b"a" * 700_000)
    stale_b.write_bytes(b"b" * 700_000)
    os.utime(stale_a, (1, 1))
    os.utime(stale_b, (2, 2))

    _write_csv(
        source,
        [
            {"trade_date": "2026-02-01", "open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 10},
            {"trade_date": "2026-02-02", "open": 1, "high": 2, "low": 0.5, "close": 1.6, "volume": 11},
            {"trade_date": "2026-02-03", "open": 1, "high": 2, "low": 0.5, "close": 1.7, "volume": 12},
        ],
    )

    df = _load_ohlcv_df(
        data_root=tmp_path,
        symbol=sym,
        window_days=10,
        as_of_date="2026-02-03",
        min_rows_required=2,
    )
    assert df is not None

    parsed_cache_files = set(parsed_cache_dir.glob("*.pkl"))
    assert stale_a not in parsed_cache_files
    assert stale_b in parsed_cache_files
    assert any(path not in {stale_a, stale_b} for path in parsed_cache_files)
    assert stale_a.exists() is False
    assert stale_b.exists() is True


def test_load_ohlcv_df_via_session_cache_reuses_loaded_window_without_rereading(
    tmp_path: Path,
    monkeypatch,
) -> None:
    sym = "000008.SZ"
    _write_csv(
        tmp_path / f"{sym}_stock_daily.csv",
        [
            {"trade_date": "2026-02-01", "open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 10},
            {"trade_date": "2026-02-02", "open": 1, "high": 2, "low": 0.5, "close": 1.6, "volume": 11},
            {"trade_date": "2026-02-03", "open": 1, "high": 2, "low": 0.5, "close": 1.7, "volume": 12},
        ],
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_data._get_rl_training_prepared_cache_dir",
        _cache_dir_factory(tmp_path),
    )
    session_cache: dict[tuple[str, str, int, str, int], pd.DataFrame | None] = {}

    df1 = _load_ohlcv_df_via_session_cache(
        session_cache=session_cache,
        data_root=tmp_path,
        symbol=sym,
        window_days=10,
        as_of_date="2026-02-03",
        min_rows_required=2,
    )
    assert df1 is not None

    def _boom(*args, **kwargs):
        raise AssertionError("expected session ohlcv cache hit")

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_data._load_ohlcv_df",
        _boom,
    )
    df2 = _load_ohlcv_df_via_session_cache(
        session_cache=session_cache,
        data_root=tmp_path,
        symbol=sym,
        window_days=10,
        as_of_date="2026-02-03",
        min_rows_required=2,
    )
    assert df2 is not None
    assert list(df2["close"]) == [1.5, 1.6, 1.7]
