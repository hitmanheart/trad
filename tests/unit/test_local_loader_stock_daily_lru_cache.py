"""
文件路径：tests/unit/test_local_loader_stock_daily_lru_cache.py
文件名：test_local_loader_stock_daily_lru_cache.py
文件职责：回归测试：LocalLoader 的 stock_daily 文件级 LRU 缓存不改变语义，且能减少重复 read_csv。
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pandas as pd
import pytest


def _write_stock_daily_csv(path: Path) -> None:
    rows = [
        {"symbol": "000001.SZ", "trade_date": "2026-01-02", "open": 10, "high": 11, "low": 9, "close": 10.5, "volume": 100, "amount": 1000},
        {"symbol": "000001.SZ", "trade_date": "2026-01-03", "open": 10.5, "high": 11.2, "low": 10.0, "close": 11.0, "volume": 110, "amount": 1100},
        {"symbol": "000001.SZ", "trade_date": "2026-01-06", "open": 11.0, "high": 11.5, "low": 10.8, "close": 11.2, "volume": 120, "amount": 1200},
    ]
    df = pd.DataFrame(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)


def test_local_loader_stock_daily_lru_cache_reduces_read_csv(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Enable a small cache explicitly for this test.
    os.environ["LOCAL_LOADER_STOCK_DAILY_LRU_MAX"] = "8"

    from trad_data.sources.local import local_loader as local_loader_mod
    from trad_data.sources.local.local_loader import LocalLoader
    local_loader_any = cast(Any, local_loader_mod)

    csv_file = tmp_path / "stock" / "stock_daily" / "symbol" / "000001.SZ_stock_daily.csv"
    _write_stock_daily_csv(csv_file)

    # Count read_csv calls inside the module.
    calls: dict[str, int] = {"n": 0}
    orig = local_loader_any.pd.read_csv

    def _wrapped_read_csv(*args: Any, **kwargs: Any) -> Any:
        calls["n"] += 1
        read_csv: Callable[..., Any] = orig
        return read_csv(*args, **kwargs)

    monkeypatch.setattr(local_loader_any.pd, "read_csv", _wrapped_read_csv)

    loader = LocalLoader(data_root=tmp_path)

    df1 = loader.get_stock_data(symbol="000001.SZ", start_date="2026-01-01", end_date="2026-01-10")
    assert df1 is not None
    assert len(df1) == 3

    # Second call should hit the file-level cache, not read_csv again.
    df2 = loader.get_stock_data(symbol="000001.SZ", start_date="2026-01-03", end_date="2026-01-06")
    assert df2 is not None
    assert len(df2) == 2

    assert calls["n"] == 1
