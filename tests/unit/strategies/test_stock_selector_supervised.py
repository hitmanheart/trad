"""
文件路径：tests/unit/strategies/test_stock_selector_supervised.py
文件名：test_stock_selector_supervised.py
主要功能/职责：验证监督学习模型能在 Layer-2 选股中真实生效（无假数据兜底）。
"""

from __future__ import annotations

import pickle
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from strategies.stock_selector_moe import StockSelector
from zservices.trading.stock_selection_service import build_stock_selection_request, run_stock_selection


@dataclass(frozen=True)
class _DummyPredictModel:
    """可 pickle 的最小 predict 模型：得分=第一列特征（avg_amount_60d）。"""

    def predict(self, X: list[list[float]]) -> list[float]:
        return [float(row[0]) for row in X]


class _DummyDataManager:
    def __init__(self, by_symbol: dict[str, pd.DataFrame]) -> None:
        self._by_symbol = by_symbol

    def get_stock_data(self, symbol: str, *, start_date: str, end_date: str, **kwargs: Any) -> pd.DataFrame:
        # 测试中忽略 start/end，只返回准备好的数据（禁止随机/模拟收益兜底）。
        return self._by_symbol.get(str(symbol), pd.DataFrame()).copy()


def _make_ohlcv(symbol: str, *, start: date, days: int, volume: float) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    price = 10.0
    for i in range(days):
        d = start + timedelta(days=i)
        # 仅用确定性数据，避免任何随机性
        price = price * 1.001
        rows.append({"symbol": symbol, "date": d.isoformat(), "close": price, "volume": volume})
    return pd.DataFrame(rows)


def test_supervised_scores_are_returned_and_ranked(tmp_path: Path) -> None:
    as_of_date = "2025-01-10"

    # 两只股票：A 成交量更大 -> avg_amount 更大 -> 得分更高
    start = date(2024, 10, 1)
    df_a = _make_ohlcv("000001.SZ", start=start, days=120, volume=1000.0)
    df_b = _make_ohlcv("000002.SZ", start=start, days=120, volume=10.0)
    mgr = _DummyDataManager({"000001.SZ": df_a, "000002.SZ": df_b})

    model_path = tmp_path / "stable__job.pkl"
    payload = {
        "pipeline": _DummyPredictModel(),
        "feature_cols": ["avg_amount_60d", "avg_volume_60d", "volatility_20d", "return_20d"],
        "trained_at": "2025-01-11T00:00:00",
        "trader_type": "stable",
    }
    model_path.write_bytes(pickle.dumps(payload))

    selector = StockSelector(
        {
            "use_moe": False,
            "supervised_enabled": True,
            "supervised_model_path": str(model_path),
        },
        data_manager=mgr,
    )

    req = build_stock_selection_request(
        trader_type="stable",
        as_of_date=as_of_date,
        universe=["000001.SZ", "000002.SZ"],
        trace_id="t",
    )

    # market_data 形态：dict[symbol]->单日 DF，符合调度器注入形态
    md = {
        "000001.SZ": df_a[df_a["date"] == as_of_date].copy(),
        "000002.SZ": df_b[df_b["date"] == as_of_date].copy(),
    }
    res = run_stock_selection(selector, req, md)

    assert res.selected_symbols[:2] == ["000001.SZ", "000002.SZ"]
    assert len(res.scores) == len(res.selected_symbols)
    assert res.scores[0] >= res.scores[1]
    assert (res.diagnostics or {}).get("mode") == "supervised"
