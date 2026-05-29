from __future__ import annotations

import logging
from pathlib import Path

import pytest


def test_local_loader_does_not_treat_ssot_file_as_legacy(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from trad_data.sources.local.local_loader import LocalLoader

    raw_root = tmp_path / "raw"
    sym_dir = raw_root / "stock" / "stock_daily" / "symbol"
    sym_dir.mkdir(parents=True, exist_ok=True)

    # SSOT canonical file only (should NOT trigger legacy warning).
    p = sym_dir / "000001.SZ_stock_daily.csv"
    p.write_text(
        "trade_date,open,high,low,close,pct_chg,volume,amount\n"
        "2022-11-16,10,10,10,10,0,100,1000\n",
        encoding="utf-8",
    )

    loader = LocalLoader(data_root=raw_root)
    caplog.set_level(logging.WARNING)
    df = loader.load_stock_daily("000001.SZ")
    assert df is not None
    assert not df.empty
    assert not any("Legacy local daily files detected" in str(r.message) for r in caplog.records)
