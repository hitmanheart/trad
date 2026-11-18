"""
文件路径：tests/unit/test_tushare_loader_prefer_local_stock_daily_ssot_only.py
文件名：test_tushare_loader_prefer_local_stock_daily_ssot_only.py
文件职责：
- 回归测试：TushareLoader.load_stock_daily(prefer_local=True) 只允许读取 SSOT per-symbol 文件：
  unified/raw/stock/stock_daily/symbol/{SYMBOL}_stock_daily.csv
- 禁止读取 legacy 文件 unified/raw/stock/daily/{SYMBOL}_daily.csv（以及 wildcard 变体）；
  若发现 legacy 且 SSOT 缺失，必须 hard-error（强制数据目录收敛）。

注意：
- 路径由 PathManager 按 TRAD_DATA_DIR 和运行环境解析；测试只写入 tmp_path。
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest


def _write_ssot_symbol_daily(path: Path, *, close_value: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(
        [
            {
                "trade_date": "2026-01-02",
                "symbol": "000001.SZ",
                "open": 1.0,
                "high": 1.0,
                "low": 1.0,
                "close": float(close_value),
                "volume": 1000.0,
                "amount": 10000.0,
            },
            {
                "trade_date": "2026-01-03",
                "symbol": "000001.SZ",
                "open": 1.0,
                "high": 1.0,
                "low": 1.0,
                "close": float(close_value),
                "volume": 1000.0,
                "amount": 10000.0,
            },
        ]
    )
    df.to_csv(path, index=False, encoding="utf-8")


def _write_legacy_symbol_daily(path: Path, *, close_value: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(
        [
            {"date": "2026-01-02", "symbol": "000001.SZ", "close": float(close_value)},
            {"date": "2026-01-03", "symbol": "000001.SZ", "close": float(close_value)},
        ]
    )
    df.to_csv(path, index=False, encoding="utf-8")


def test_tushare_loader_prefer_local_hard_error_on_legacy_exact(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from trad_data.sources.tushare.tushare_config import TushareConfig
    from trad_data.sources.tushare.tushare_loader import TushareLoader

    root = tmp_path / "unified" / "raw" / "stock"
    legacy = root / "daily" / "000001.SZ_daily.csv"
    _write_legacy_symbol_daily(legacy, close_value=9.99)

    loader = TushareLoader(TushareConfig())
    monkeypatch.setattr(loader, "_unified_raw_stock_dir", lambda: root)

    try:
        loader.load_stock_daily("000001.SZ", "20260101", "20260131", prefer_local=True)
        raise AssertionError("expected RuntimeError when legacy exists but SSOT is missing")
    except RuntimeError as exc:
        msg = str(exc)
        assert "ssot-only" in msg.lower()
        assert "legacy" in msg.lower()
        assert "000001.SZ_daily.csv" in msg


def test_tushare_loader_prefer_local_reads_ssot_when_present_even_if_legacy_exists(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from trad_data.sources.tushare.tushare_config import TushareConfig
    from trad_data.sources.tushare.tushare_loader import TushareLoader

    root = tmp_path / "unified" / "raw" / "stock"
    ssot = root / "stock_daily" / "symbol" / "000001.SZ_stock_daily.csv"
    legacy = root / "daily" / "000001.SZ_daily.csv"
    _write_ssot_symbol_daily(ssot, close_value=1.23)
    _write_legacy_symbol_daily(legacy, close_value=9.99)

    loader = TushareLoader(TushareConfig())
    monkeypatch.setattr(loader, "_unified_raw_stock_dir", lambda: root)

    df = loader.load_stock_daily("000001.SZ", "20260101", "20260131", prefer_local=True)
    assert df is not None
    assert not df.empty
    assert "date" in df.columns
    assert float(df["close"].iloc[0]) == 1.23


def test_tushare_loader_prefer_local_reads_ssot(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from trad_data.sources.tushare.tushare_config import TushareConfig
    from trad_data.sources.tushare.tushare_loader import TushareLoader

    root = tmp_path / "unified" / "raw" / "stock"
    ssot = root / "stock_daily" / "symbol" / "000001.SZ_stock_daily.csv"
    _write_ssot_symbol_daily(ssot, close_value=2.34)

    loader = TushareLoader(TushareConfig())
    monkeypatch.setattr(loader, "_unified_raw_stock_dir", lambda: root)

    df = loader.load_stock_daily("000001.SZ", "20260101", "20260131", prefer_local=True)
    assert df is not None
    assert not df.empty
    assert float(df["close"].iloc[0]) == 2.34


def test_tushare_loader_uses_path_manager_data_root(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from config.path_manager import reset_path_manager
    from trad_data.sources.tushare.tushare_config import TushareConfig
    from trad_data.sources.tushare.tushare_loader import TushareLoader

    data_root = tmp_path / "trad_data"
    monkeypatch.setenv("TRAD_DATA_DIR", str(data_root))
    monkeypatch.delenv("TEST_DATA_DIR", raising=False)
    reset_path_manager()
    try:
        stock_root = data_root / "test_unified" / "raw" / "stock"
        ssot = stock_root / "stock_daily" / "symbol" / "000001.SZ_stock_daily.csv"
        _write_ssot_symbol_daily(ssot, close_value=3.45)

        loader = TushareLoader(TushareConfig())
        assert loader._unified_raw_stock_dir() == stock_root
        df = loader.load_stock_daily("000001.SZ", "20260101", "20260131", prefer_local=True)

        assert df is not None
        assert not df.empty
        assert float(df["close"].iloc[0]) == 3.45
    finally:
        reset_path_manager()
