"""
文件路径：tests/unit/zservices/providers/test_cyq_feature_provider.py
文件职责：
- 单测：CyqFeatureProvider 能从 UDM 的 cyq_perf 推导出股票日级筹码特征；
- 约束：只测"计算口径"，不依赖真实落盘文件。
"""

from __future__ import annotations

from typing import Any, cast

import pandas as pd

from zservices.providers.cyq_feature_provider import CyqFeatureProvider


class _FakeUdm:
    def load_cyq_perf(self, *, symbol: str, start_date: str | None = None, end_date: str | None = None) -> pd.DataFrame:
        _ = symbol, start_date, end_date
        return pd.DataFrame(
            [
                {
                    "ts_code": "000001.SZ",
                    "trade_date": "20260227",
                    "cost_15pct": 9.0,
                    "cost_50pct": 10.0,
                    "cost_85pct": 11.0,
                    "winner_rate": 0.55,
                },
                {
                    "ts_code": "000001.SZ",
                    "trade_date": "20260228",
                    "cost_15pct": 9.2,
                    "cost_50pct": 10.2,
                    "cost_85pct": 11.4,
                    "winner_rate": 0.60,
                },
            ]
        )


def test_cyq_feature_provider_attaches_features_to_stock_df() -> None:
    p = CyqFeatureProvider(_FakeUdm())  # type: ignore[arg-type]
    stock_df = pd.DataFrame(
        [{"close": 10.3, "volume": 10}, {"close": 10.8, "volume": 10}],
        index=pd.to_datetime(["2026-02-27", "2026-02-28"]),
    )
    out = p.attach_cyq_features_to_stock_df(stock_df=stock_df, symbol="000001.SZ")
    assert "cyq_winner_rate" in out.columns
    assert "cyq_cost_50pct" in out.columns
    assert "cyq_cost_band_width" in out.columns
    assert "cyq_price_to_cost50" in out.columns
    assert float(cast(Any, out.loc[pd.Timestamp("2026-02-27"), "cyq_winner_rate"])) == 0.55
    assert float(cast(Any, out.loc[pd.Timestamp("2026-02-28"), "cyq_cost_50pct"])) == 10.2
    assert float(cast(Any, out.loc[pd.Timestamp("2026-02-28"), "cyq_cost_band_width"])) == 2.2
    assert float(cast(Any, out.loc[pd.Timestamp("2026-02-27"), "cyq_price_to_cost50"])) == 0.03


def test_cyq_feature_provider_get_stock_cyq_features() -> None:
    p = CyqFeatureProvider(_FakeUdm())  # type: ignore[arg-type]
    out = p.get_stock_cyq_features(symbol="000001.SZ", trade_date="20260228", last_close=10.8)
    assert out.cyq_winner_rate == 0.6
    assert out.cyq_cost_50pct == 10.2
    assert out.cyq_cost_band_width == 2.2
    assert out.cyq_price_to_cost50 == (10.8 / 10.2 - 1.0)
