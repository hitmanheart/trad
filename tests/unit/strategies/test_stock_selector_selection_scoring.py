"""
文件路径：tests/unit/strategies/test_stock_selector_selection_scoring.py
文件名：test_stock_selector_selection_scoring.py
主要功能/职责：验证 StockSelector 已退出 MoE 选股分支，正式选股固定只走传统 / 监督学习 / LGBMRanker 主链。
"""

from __future__ import annotations

import pandas as pd

from strategies.stock_selector import StockSelector


def test_stock_selector_removes_retired_use_moe_config_and_status_surface() -> None:
    selector = StockSelector({"use_moe": True, "moe_rollout_percentage": 100})

    assert "use_moe" not in selector.config
    assert "use_moe" not in selector.get_status()

    report = selector.get_performance_report()
    assert "moe_enabled" not in report
    assert "moe_coordinator_stats" not in report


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


def test_select_stocks_fail_fast_when_formal_lgbm_unavailable_by_default(
    monkeypatch,
) -> None:
    selector = StockSelector({"lgbm_ranker_enabled": True})
    selector.set_stock_pool(["000001.SZ"])

    monkeypatch.setattr(
        StockSelector,
        "_select_stocks_lgbm_ranker",
        lambda *args, **kwargs: None,
    )

    market_data = pd.DataFrame(
        [{"symbol": "000001.SZ", "open": 10.0, "close": 10.0, "volume": 1000.0}]
    ).set_index("symbol")

    import pytest

    with pytest.raises(RuntimeError, match="formal_lgbm_ranker_unavailable"):
        selector.select_stocks(market_data, trader_type="stable")

    assert selector.performance_stats["error_count"] == 1


def test_select_stocks_marks_legacy_degraded_runtime_path_only_when_explicitly_allowed(
    monkeypatch,
) -> None:
    selector = StockSelector(
        {"lgbm_ranker_enabled": True, "allow_legacy_traditional_fallback": True}
    )
    selector.set_stock_pool(["000001.SZ"])

    monkeypatch.setattr(
        StockSelector,
        "_select_stocks_lgbm_ranker",
        lambda *args, **kwargs: None,
    )

    def _fake_select(
        self: StockSelector,
        market_env: pd.DataFrame,
        trace_id: str | None = None,
    ) -> list[str]:
        _ = market_env
        _ = trace_id
        self._pending_scores = [1.0]
        self._pending_diagnostics = {"mode": "traditional", "selection_kind": "stable"}
        return ["000001.SZ"]

    monkeypatch.setattr(StockSelector, "_select_stable_stocks", _fake_select)

    market_data = pd.DataFrame(
        [{"symbol": "000001.SZ", "open": 10.0, "close": 10.0, "volume": 1000.0}]
    ).set_index("symbol")

    selected = selector.select_stocks(market_data, trader_type="stable")

    assert selected == ["000001.SZ"]
    last = selector.get_last_selection_payload() or {}
    diag = last.get("diagnostics") or {}
    assert diag.get("selector_runtime_path") == "legacy_traditional_fallback_lane"
    assert diag.get("legacy_fallback_active") is True
    assert diag.get("legacy_fallback_reason") == "lgbm_ranker_unavailable_or_failed"
    assert diag.get("legacy_runtime_path_status") == "legacy_lane_degraded_formal_primary_unavailable"
    assert diag.get("legacy_fallback_fundamental_contract_mode") == "daily_basic_only"


def test_select_stocks_marks_formal_runtime_path_when_lgbm_primary_succeeds(
    monkeypatch,
) -> None:
    selector = StockSelector({"lgbm_ranker_enabled": True})
    selector.set_stock_pool(["000001.SZ"])

    def _fake_lgbm(
        self: StockSelector,
        market_data: pd.DataFrame,
        trader_type: str,
        trace_id: str,
    ) -> list[str]:
        _ = market_data
        _ = trader_type
        _ = trace_id
        self._pending_scores = [0.9]
        self._pending_diagnostics = {"mode": "lgbm_ranker"}
        return ["000001.SZ"]

    monkeypatch.setattr(StockSelector, "_select_stocks_lgbm_ranker", _fake_lgbm)

    market_data = pd.DataFrame(
        [{"symbol": "000001.SZ", "open": 10.0, "close": 10.0, "volume": 1000.0}]
    ).set_index("symbol")

    selected = selector.select_stocks(market_data, trader_type="stable")

    assert selected == ["000001.SZ"]
    last = selector.get_last_selection_payload() or {}
    diag = last.get("diagnostics") or {}
    assert diag.get("selector_runtime_path") == "formal_lgbm_ranker_primary"
    assert diag.get("legacy_fallback_active") is False
    assert diag.get("legacy_runtime_path_status") == "formal_primary_path"
    assert "legacy_fallback_reason" not in diag

    report = selector.get_performance_report()
    status = selector.get_status()
    summary = report.get("selector_runtime_path_summary") or {}
    status_summary = status.get("selector_runtime_path_summary") or {}
    assert summary.get("last_runtime_path") == "formal_lgbm_ranker_primary"
    assert summary.get("formal_lgbm_primary_count") == 1
    assert summary.get("legacy_fallback_count") == 0
    assert summary.get("legacy_fallback_reason_counts") == {}
    assert status_summary == summary


def test_select_stocks_accumulates_legacy_fallback_runtime_stats(monkeypatch) -> None:
    selector = StockSelector(
        {"lgbm_ranker_enabled": True, "allow_legacy_traditional_fallback": True}
    )
    selector.set_stock_pool(["000001.SZ"])

    monkeypatch.setattr(
        StockSelector,
        "_select_stocks_lgbm_ranker",
        lambda *args, **kwargs: None,
    )

    def _fake_select(
        self: StockSelector,
        market_env: pd.DataFrame,
        trace_id: str | None = None,
    ) -> list[str]:
        _ = market_env
        _ = trace_id
        self._pending_scores = [1.0]
        self._pending_diagnostics = {"mode": "traditional", "selection_kind": "stable"}
        return ["000001.SZ"]

    monkeypatch.setattr(StockSelector, "_select_stable_stocks", _fake_select)

    market_data = pd.DataFrame(
        [{"symbol": "000001.SZ", "open": 10.0, "close": 10.0, "volume": 1000.0}]
    ).set_index("symbol")

    selected_first = selector.select_stocks(market_data, trader_type="stable")
    selected_second = selector.select_stocks(market_data, trader_type="stable")

    assert selected_first == ["000001.SZ"]
    assert selected_second == ["000001.SZ"]

    report = selector.get_performance_report()
    summary = report.get("selector_runtime_path_summary") or {}
    perf = report.get("performance_stats") or {}
    assert summary.get("last_runtime_path") == "legacy_traditional_fallback_lane"
    assert summary.get("formal_lgbm_primary_count") == 0
    assert summary.get("legacy_fallback_count") == 2
    assert summary.get("legacy_fallback_reason_counts") == {
        "lgbm_ranker_unavailable_or_failed": 2
    }
    assert perf.get("legacy_fallback_count") == 2
