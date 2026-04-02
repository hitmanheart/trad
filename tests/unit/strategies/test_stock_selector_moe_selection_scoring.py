"""
文件路径：tests/unit/strategies/test_stock_selector_moe_selection_scoring.py
文件名：test_stock_selector_moe_selection_scoring.py
主要功能/职责：验证 StockSelector 已退出 MoE 选股分支，正式选股固定只走传统 / 监督学习 / LGBMRanker 主链。
"""

from __future__ import annotations

import pandas as pd

from strategies.stock_selector_moe import StockSelector


def test_stock_selector_forces_use_moe_false_even_if_config_requests_true() -> None:
    selector = StockSelector({"use_moe": True, "moe_rollout_percentage": 100})

    assert selector.use_moe is False
    assert selector.moe_coordinator is None
    assert selector.get_status()["use_moe"] is False

    report = selector.get_performance_report()
    assert report["moe_enabled"] is False
    assert report["moe_coordinator_stats"] is None


def test_stock_selector_no_longer_exposes_moe_selection_methods() -> None:
    removed = {
        "_should_use_moe_for_selection",
        "_select_stocks_with_moe",
        "_get_moe_selection_score_strategy",
        "_score_moe_decision_for_selection",
        "_build_moe_stock_features",
        "_should_select_stock",
    }

    for name in removed:
        assert not hasattr(StockSelector, name)


def test_select_stocks_records_used_moe_false_even_if_requested(monkeypatch) -> None:
    selector = StockSelector({"use_moe": True})
    selector.set_stock_pool(["000001.SZ"])

    def _fake_select(
        self: StockSelector,
        market_data: pd.DataFrame,
        trader_type: str,
        trace_id: str,
    ) -> list[str]:
        _ = market_data
        _ = trader_type
        _ = trace_id
        self._pending_scores = [1.0]
        self._pending_diagnostics = {"mode": "stable"}
        return ["000001.SZ"]

    monkeypatch.setattr(StockSelector, "_select_stocks_traditional", _fake_select)

    market_data = pd.DataFrame(
        [{"symbol": "000001.SZ", "open": 10.0, "close": 10.0, "volume": 1000.0}]
    ).set_index("symbol")

    selected = selector.select_stocks(market_data, trader_type="stable")

    assert selected == ["000001.SZ"]
    last = selector.get_last_selection_payload() or {}
    assert last.get("used_moe") is False
