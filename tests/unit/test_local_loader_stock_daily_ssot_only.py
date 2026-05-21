"""
文件路径：tests/unit/test_local_loader_stock_daily_ssot_only.py
文件名：test_local_loader_stock_daily_ssot_only.py
文件职责：
- 回归测试：LocalLoader.load_stock_daily 只能读取 SSOT 命名 {SYMBOL}_stock_daily.csv；
- 若发现 legacy 命名（*_daily.csv 但非 *_stock_daily.csv）且 SSOT 缺失，必须 hard-error（强制数据目录收敛）。
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd


def _write_csv(path: Path, *, close_value: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(
        [
            {"trade_date": "2026-01-02", "open": 1.0, "high": 1.0, "low": 1.0, "close": float(close_value)},
            {"trade_date": "2026-01-03", "open": 1.0, "high": 1.0, "low": 1.0, "close": float(close_value)},
        ]
    )
    df.to_csv(path, index=False, encoding="utf-8")


def test_local_loader_stock_daily_hard_error_on_legacy_exact(tmp_path: Path) -> None:
    from trad_data.sources.local.local_loader import LocalLoader

    data_root = tmp_path / "raw"
    symbol_dir = data_root / "stock" / "stock_daily" / "symbol"
    _write_csv(symbol_dir / "000001.SZ_daily.csv", close_value=9.9)

    loader = LocalLoader(data_root=data_root)
    try:
        loader.load_stock_daily("000001.SZ")
        raise AssertionError("expected RuntimeError for legacy file when SSOT is missing")
    except RuntimeError as exc:
        msg = str(exc)
        assert "legacy" in msg.lower()
        assert "000001.SZ_daily.csv" in msg


def test_local_loader_stock_daily_hard_error_on_legacy_wildcard(tmp_path: Path) -> None:
    from trad_data.sources.local.local_loader import LocalLoader

    data_root = tmp_path / "raw"
    symbol_dir = data_root / "stock" / "stock_daily" / "symbol"
    _write_csv(symbol_dir / "000001.SZ_adj_daily.csv", close_value=8.8)

    loader = LocalLoader(data_root=data_root)
    try:
        loader.load_stock_daily("000001.SZ")
        raise AssertionError("expected RuntimeError for legacy wildcard file when SSOT is missing")
    except RuntimeError as exc:
        msg = str(exc)
        assert "legacy" in msg.lower()
        assert "000001.SZ_adj_daily.csv" in msg


def test_local_loader_stock_daily_prefers_ssot_even_if_legacy_exists(tmp_path: Path) -> None:
    from trad_data.sources.local.local_loader import LocalLoader

    data_root = tmp_path / "raw"
    symbol_dir = data_root / "stock" / "stock_daily" / "symbol"
    _write_csv(symbol_dir / "000001.SZ_stock_daily.csv", close_value=1.23)
    _write_csv(symbol_dir / "000001.SZ_daily.csv", close_value=9.99)

    loader = LocalLoader(data_root=data_root)
    df = loader.load_stock_daily("000001.SZ")
    assert not df.empty
    assert float(df["close"].iloc[0]) == 1.23


def test_local_loader_stock_daily_allows_symbol_without_exchange_suffix_when_unambiguous(tmp_path: Path) -> None:
    from trad_data.sources.local.local_loader import LocalLoader

    data_root = tmp_path / "raw"
    symbol_dir = data_root / "stock" / "stock_daily" / "symbol"
    _write_csv(symbol_dir / "000001.SZ_stock_daily.csv", close_value=2.34)

    loader = LocalLoader(data_root=data_root)
    df = loader.load_stock_daily("000001")
    assert not df.empty
    assert float(df["close"].iloc[0]) == 2.34
