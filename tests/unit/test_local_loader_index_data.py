"""Path: tests/unit/test_local_loader_index_data.py
File: test_local_loader_index_data.py
Role: regression tests for LocalLoader index daily SSOT loading.
Notes: keep this header ASCII-first to avoid Windows toolchain unicode truncation issues.

中文职责: 回归测试：LocalLoader 必须能从本地 SSOT 读取指数日线数据（index/daily/{symbol}_daily.csv），并支持日期过滤。
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd


def _write_csv(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)


def test_local_loader_load_index_data_filters_and_sorts(tmp_path: Path) -> None:
    from trad_data.sources.local.local_loader import LocalLoader

    data_root = tmp_path / "raw"
    index_dir = data_root / "index" / "daily"

    _write_csv(
        pd.DataFrame(
            [
                # deliberately out of order + includes time suffix to mimic real dataset
                {
                    "symbol": "000300.SH",
                    "date": "2025-01-03 00:00:00",
                    "open": 1.0,
                    "high": 1.1,
                    "low": 0.9,
                    "close": 1.05,
                    "pct_chg": 0.1,
                    "volume": 10.0,
                    "amount": 100.0,
                },
                {
                    "symbol": "000300.SH",
                    "date": "2025-01-01 00:00:00",
                    "open": 0.9,
                    "high": 1.0,
                    "low": 0.8,
                    "close": 0.95,
                    "pct_chg": 0.1,
                    "volume": 9.0,
                    "amount": 90.0,
                },
                {
                    "symbol": "000300.SH",
                    "date": "2025-01-02 00:00:00",
                    "open": 0.95,
                    "high": 1.05,
                    "low": 0.9,
                    "close": 1.0,
                    "pct_chg": 0.05,
                    "volume": 9.5,
                    "amount": 95.0,
                },
            ]
        ),
        index_dir / "000300.SH_daily.csv",
    )

    loader = LocalLoader(data_root=data_root)
    df = loader.load_index_data("000300.SH", start_date="2025-01-02", end_date="2025-01-03")

    assert isinstance(df, pd.DataFrame)
    assert not df.empty
    assert pd.api.types.is_datetime64_any_dtype(df["date"])
    assert df["date"].min() >= pd.to_datetime("2025-01-02")
    assert df["date"].max() <= pd.to_datetime("2025-01-03")
    assert df["date"].is_monotonic_increasing


def test_local_loader_get_index_data_accepts_datetime_inputs(tmp_path: Path) -> None:
    from trad_data.sources.local.local_loader import LocalLoader

    data_root = tmp_path / "raw"
    index_dir = data_root / "index" / "daily"

    _write_csv(
        pd.DataFrame(
            [
                {"symbol": "000001.SH", "date": "2025-01-01 00:00:00", "close": 1.0, "open": 1.0, "high": 1.0, "low": 1.0},
                {"symbol": "000001.SH", "date": "2025-01-02 00:00:00", "close": 2.0, "open": 2.0, "high": 2.0, "low": 2.0},
            ]
        ),
        index_dir / "000001.SH_daily.csv",
    )

    loader = LocalLoader(data_root=data_root)
    df = loader.get_index_data("000001.SH", start_date=datetime(2025, 1, 2), end_date=datetime(2025, 1, 2))

    assert isinstance(df, pd.DataFrame)
    assert df.shape[0] == 1
    assert df["close"].iloc[0] == 2.0


def test_local_loader_drops_invalid_index_placeholder_before_date_deduplication(tmp_path: Path) -> None:
    from trad_data.sources.local.local_loader import LocalLoader

    data_root = tmp_path / "raw"
    index_dir = data_root / "index" / "daily"
    _write_csv(
        pd.DataFrame(
            [
                {
                    "symbol": "000300.SH",
                    "date": "2025-01-01",
                    "open": 4000.0,
                    "high": 4010.0,
                    "low": 3990.0,
                    "close": 4005.0,
                    "pre_close": 4005.0,
                    "change": 0.0,
                    "volume": 100.0,
                },
                {
                    "symbol": "000300.SH",
                    "date": "2025-01-02",
                    "open": 3931.8155,
                    "high": 3934.2034,
                    "low": 3796.3389,
                    "close": 3820.3952,
                    "pre_close": 4005.0,
                    "change": 3820.3952 - 4005.0,
                    "volume": 217898724.0,
                },
                {
                    "symbol": "000300.SH",
                    "date": "2025-01-02",
                    "open": None,
                    "high": None,
                    "low": None,
                    "close": 10.5,
                    "volume": None,
                },
            ]
        ),
        index_dir / "000300.SH_daily.csv",
    )

    loader = LocalLoader(data_root=data_root)
    frame = loader.load_index_data("000300.SH")

    assert isinstance(frame, pd.DataFrame)
    assert len(frame) == 2
    assert frame.iloc[-1]["close"] == 3820.3952
    assert frame.iloc[-1]["pre_close"] == 4005.0
    assert frame.iloc[-1]["change"] == 3820.3952 - 4005.0
