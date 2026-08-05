"""
文件路径：tests/unit/strategies/test_stock_selector_selection_scoring.py
文件名：test_stock_selector_selection_scoring.py
主要功能/职责：验证 StockSelector 已退出 MoE 选股分支，正式选股固定只走传统 / 监督学习 / LGBMRanker 主链。
"""

from __future__ import annotations

import pandas as pd
import pytest

from strategies.stock_selector import StockSelector


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return value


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


def test_select_stocks_records_used_moe_false_even_if_requested(monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch: pytest.MonkeyPatch,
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

    with pytest.raises(RuntimeError, match="formal_lgbm_ranker_unavailable"):
        selector.select_stocks(market_data, trader_type="stable")

    assert selector.performance_stats["error_count"] == 1


def test_select_stocks_fail_fast_when_lgbm_scoring_reports_data_contract_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import strategies.stock_selector_lgbm_ranker as ranker

    class _DataManager:
        def get_stock_data(self, symbol: str) -> pd.DataFrame:
            _ = symbol
            return pd.DataFrame()

    selector = StockSelector({"lgbm_ranker_enabled": True})
    selector.data_manager = _DataManager()
    selector.set_stock_pool(["000001.SZ"])
    selector.set_as_of_date("2026-07-31")
    monkeypatch.setattr(
        selector,
        "_load_lgbm_ranker_model",
        lambda trader_type: {"model": object()},
    )
    monkeypatch.setattr(
        selector,
        "_get_candidate_stocks",
        lambda market_data, trace_id: ["000001.SZ"],
    )
    monkeypatch.setattr(
        ranker,
        "score_candidates_with_lgbm_ranker",
        lambda **kwargs: (
            [],
            {
                "status": "error",
                "reason": "selector_bound_market_env_daily_facts_not_ready",
            },
        ),
    )
    market_data = pd.DataFrame(
        [{"symbol": "000001.SZ", "open": 10.0, "close": 10.0, "volume": 1000.0}]
    ).set_index("symbol")

    with pytest.raises(RuntimeError, match="formal_lgbm_ranker_unavailable"):
        selector.select_stocks(market_data, trader_type="stable")

    diag = selector._pending_diagnostics or {}
    assert diag["reason"] == "selector_bound_market_env_daily_facts_not_ready"
    assert diag["formal_lgbm_unavailable_blocked"] is True


def test_select_stocks_fail_fast_when_formal_stock_pool_missing() -> None:
    selector = StockSelector({"lgbm_ranker_enabled": True})
    market_data = pd.DataFrame(
        [{"symbol": "000001.SZ", "open": 10.0, "close": 10.0, "volume": 1000.0}]
    ).set_index("symbol")

    with pytest.raises(RuntimeError, match="formal_lgbm_ranker_unavailable:stock_pool_missing"):
        selector.select_stocks(market_data, trader_type="stable")

    diag = selector._pending_diagnostics or {}
    assert diag.get("formal_lgbm_unavailable_reason") == "stock_pool_missing"
    assert selector.performance_stats["error_count"] == 1


def test_select_stocks_rejects_legacy_degraded_runtime_path_even_when_old_flag_is_present(
    monkeypatch: pytest.MonkeyPatch,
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

    market_data = pd.DataFrame(
        [{"symbol": "000001.SZ", "open": 10.0, "close": 10.0, "volume": 1000.0}]
    ).set_index("symbol")

    with pytest.raises(RuntimeError, match="formal_lgbm_ranker_unavailable"):
        selector.select_stocks(market_data, trader_type="stable")

    diag = selector._pending_diagnostics or {}
    assert diag.get("selector_runtime_path") == "formal_lgbm_ranker_primary_unavailable"
    assert diag.get("formal_lgbm_unavailable_blocked") is True
    assert diag.get("selector_runtime_path_status") == "formal_primary_unavailable_fail_fast"
    assert selector.get_last_selection_payload() is None


def test_select_stocks_marks_formal_runtime_path_when_lgbm_primary_succeeds(
    monkeypatch: pytest.MonkeyPatch,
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
    last = _require_mapping(selector.get_last_selection_payload())
    diag = _require_mapping(last["diagnostics"])
    assert diag.get("selector_runtime_path") == "formal_lgbm_ranker_primary"
    assert diag.get("selector_runtime_path_status") == "formal_primary_path"
    assert "legacy_fallback_reason" not in diag
    assert "legacy_fallback_active" not in diag

    report = selector.get_performance_report()
    status = selector.get_status()
    summary = _require_mapping(report["selector_runtime_path_summary"])
    status_summary = _require_mapping(status["selector_runtime_path_summary"])
    assert summary.get("last_runtime_path") == "formal_lgbm_ranker_primary"
    assert summary.get("formal_lgbm_primary_count") == 1
    assert "legacy_fallback_count" not in summary
    assert "legacy_fallback_reason_counts" not in summary
    assert status_summary == summary


def test_select_stocks_does_not_accumulate_legacy_fallback_runtime_stats(
    monkeypatch: pytest.MonkeyPatch,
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

    market_data = pd.DataFrame(
        [{"symbol": "000001.SZ", "open": 10.0, "close": 10.0, "volume": 1000.0}]
    ).set_index("symbol")

    with pytest.raises(RuntimeError, match="formal_lgbm_ranker_unavailable"):
        selector.select_stocks(market_data, trader_type="stable")
    with pytest.raises(RuntimeError, match="formal_lgbm_ranker_unavailable"):
        selector.select_stocks(market_data, trader_type="stable")

    report = selector.get_performance_report()
    summary = _require_mapping(report["selector_runtime_path_summary"])
    perf = _require_mapping(report["performance_stats"])
    assert summary.get("last_runtime_path") == ""
    assert summary.get("formal_lgbm_primary_count") == 0
    assert "legacy_fallback_count" not in summary
    assert "legacy_fallback_reason_counts" not in summary
    assert "legacy_fallback_count" not in perf
    assert perf.get("error_count") == 2
