"""
文件路径：tests/unit/zservices/market_env/test_sector_heat_analyzer.py
文件职责：
- 回归测试：SectorHeatAnalyzer 对 ths_daily 口径的字段兼容与输出稳定性。
"""

from __future__ import annotations

import pandas as pd

from zservices.market_env.data_adapters import SectorHeatAnalyzer


def test_sector_heat_analyzer_accepts_ths_daily_schema() -> None:
    df = pd.DataFrame(
        [
            {"ts_code": "885001.TI", "pct_change": 2.0, "vol": 1000.0},
            {"ts_code": "885002.TI", "pct_change": -1.0, "vol": 2000.0},
        ]
    )
    ana = SectorHeatAnalyzer()
    out = ana.analyze_sector_heat(df, ts_code_to_name={"885001.TI": "概念A"})
    assert isinstance(out, list)
    assert len(out) == 2
    assert out[0].ts_code in {"885001.TI", "885002.TI"}
