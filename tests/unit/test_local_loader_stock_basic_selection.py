"""路径：tests/unit/test_local_loader_stock_basic_selection.py
文件：test_local_loader_stock_basic_selection.py
职责：回归测试：LocalLoader 读取 basic 目录时应正确识别两种 stock_basic 命名口径，并优先选择最新快照。
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd


def _write_csv(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)


def test_local_loader_prefers_latest_stock_basic_snapshot(tmp_path: Path) -> None:
    from trad_data.sources.local.local_loader import LocalLoader

    data_root = tmp_path / "raw"
    basic_dir = data_root / "stock" / "basic"

    older = basic_dir / "20251216_stock_basic.csv"
    newer = basic_dir / "stock_basic_20260104.csv"

    _write_csv(
        pd.DataFrame(
            [
                {
                    "symbol": "000001.SZ",
                    "name": "旧快照",
                    "area": "深圳",
                    "industry": "银行",
                    "list_date": "19910403",
                    "market": "主板",
                    "exchange": "SZSE",
                }
            ]
        ),
        older,
    )
    _write_csv(
        pd.DataFrame(
            [
                {
                    "symbol": "000002.SZ",
                    "name": "新快照",
                    "area": "深圳",
                    "industry": "地产",
                    "list_date": "19910129",
                    "market": "主板",
                    "exchange": "SZSE",
                }
            ]
        ),
        newer,
    )

    loader = LocalLoader(data_root=data_root)
    df = loader.load_stock_basic()

    assert isinstance(df, pd.DataFrame)
    assert set(df["symbol"].astype(str).tolist()) == {"000002.SZ"}
    assert df["name"].iloc[0] == "新快照"


def test_local_loader_legacy_date_prefix_pattern_still_works(tmp_path: Path) -> None:
    from trad_data.sources.local.local_loader import LocalLoader

    data_root = tmp_path / "raw"
    basic_dir = data_root / "stock" / "basic"

    legacy = basic_dir / "20251216_stock_basic.csv"
    _write_csv(
        pd.DataFrame(
            [
                {
                    "symbol": "000001.SZ",
                    "name": "旧快照",
                    "area": "深圳",
                    "industry": "银行",
                    "list_date": "19910403",
                    "market": "主板",
                    "exchange": "SZSE",
                }
            ]
        ),
        legacy,
    )

    loader = LocalLoader(data_root=data_root)
    df = loader.load_stock_basic()

    assert set(df["symbol"].astype(str).tolist()) == {"000001.SZ"}
