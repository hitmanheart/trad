"""路径：tests/unit/test_fundamental_analyzer_local_data.py
文件：test_fundamental_analyzer_local_data.py
职责：回归测试：FundamentalAnalyzer 在未注入 tushare_loader 时，也应能从本地落盘 fundamental 文件读取 daily_basic 口径子集。
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pandas as pd


def test_fundamental_analyzer_reads_local_fundamental_without_tushare(tmp_path: Path) -> None:
    from strategies.fundamental_analyzer import FundamentalAnalyzer

    # 构造临时的本地落盘目录：{tmp}/trad_data/unified/raw/stock/fundamental
    root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "fundamental"
    root.mkdir(parents=True, exist_ok=True)

    symbol = "000001.SZ"
    p = root / f"{symbol}_fundamental.csv"
    pd.DataFrame(
        [
            {
                "ts_code": symbol,
                "trade_date": 20251230,
                "pe": 5.0,
                "pb": 0.5,
                "ps": 1.5,
                "total_share": 100.0,
                "float_share": 80.0,
                "total_mv": 10000.0,
                "circ_mv": 8000.0,
            }
        ]
    ).to_csv(p, index=False)

    def _fake_path(first: str) -> Path:
        # FundamentalAnalyzer 内部用 Path("trad_data") / ... 组装路径；这里将其重定向到 tmp_path。
        return tmp_path / first

    with patch("strategies.fundamental_analyzer.Path", side_effect=_fake_path):
        analyzer = FundamentalAnalyzer(tushare_loader=None)
        df = analyzer.get_fundamental_data([symbol], start_date="20251201", end_date="20251231")

    assert isinstance(df, pd.DataFrame)
    assert not df.empty
    assert set(df["symbol"].astype(str).tolist()) == {symbol}
    assert "pe_ratio" in df.columns
    assert "pb_ratio" in df.columns
    assert "ps_ratio" in df.columns
    assert "float_market_value" in df.columns
