from __future__ import annotations

import json
from contextlib import nullcontext
from datetime import date
from pathlib import Path
from unittest.mock import patch

from zui.pages.trading_plan_page import TradingPlanPage, _build_opening_overview_readout


class _FakeSessionState(dict):
    """Streamlit SessionState-lite: supports both dict-style and attribute-style access."""

    def __getattr__(self, key: str):  # noqa: ANN204
        try:
            return self[key]
        except KeyError as e:  # pragma: no cover - parity with streamlit behavior isn't critical
            raise AttributeError(key) from e

    def __setattr__(self, key: str, value):  # noqa: ANN001, ANN204
        self[key] = value


def test_trading_plan_page_no_ui_signal_generation_methods() -> None:
    page = TradingPlanPage()
    assert not hasattr(page, "_generate_trading_signals")
    assert not hasattr(page, "_generate_trading_plan")


def test_trading_plan_page_stock_selection_summary_shows_top20_table() -> None:
    page = TradingPlanPage()
    symbols = [f"000{i:03d}.SZ" for i in range(1, 22)]
    snapshot = {
        "as_of_date": "2026-05-15",
        "generated_at": "2026-05-15T15:30:00+08:00",
        "trace_id": "trace_demo",
        "_snapshot_path": "runtime_data/stock_selection_history/2026-05-15_stock_selection_by_trader.json",
        "stock_selection_by_trader": {
            "stable": {
                "trader_type": "stable",
                "selection_count": 21,
                "selected_symbols": symbols,
                "scores": [0.9 - i * 0.01 for i in range(21)],
            },
            "trend": {"trader_type": "trend", "selection_count": 0, "selected_symbols": []},
            "opportunistic": {"trader_type": "opportunistic", "selection_count": 0, "selected_symbols": []},
            "explorer": {"trader_type": "explorer", "selection_count": 0, "selected_symbols": []},
        },
    }

    with (
        patch("zui.pages.trading_plan_page.st") as mock_st,
        patch("zui.pages.trading_plan_page._load_latest_stock_selection_snapshot", return_value=snapshot),
        patch("zui.pages.trading_plan_page._load_stock_name_map_for_ui", return_value={"000001.SZ": "平安银行"}),
    ):
        mock_st.columns.side_effect = lambda n: [nullcontext() for _ in range(n)]
        mock_st.expander.return_value = nullcontext()
        page._render_latest_stock_selection_summary()

    assert mock_st.dataframe.called
    top20_df = mock_st.dataframe.call_args.args[0]
    rows = top20_df.to_dict(orient="records")
    assert len(rows) == 20
    assert rows[0]["trader_type"] == "stable"
    assert rows[0]["rank"] == 1
    assert rows[0]["symbol"] == "000001.SZ"
    assert rows[0]["股票名称"] == "平安银行"
    assert rows[-1]["rank"] == 20


def test_trading_plan_page_availability_probe_does_not_import_generator() -> None:
    """UI availability probe must not touch the plan-generation function."""

    page = TradingPlanPage()

    with patch("zui.pages.trading_plan_page.importlib.util.find_spec", return_value=object()) as mock_find:
        assert page._check_services_availability() is True

    mock_find.assert_called_once_with("zservices.trading.trading_plan_generation_service")


def _make_price_frame(*, start: float, returns: list[float]) -> object:
    import pandas as pd

    close = [float(start)]
    for r in returns:
        close.append(close[-1] * (1.0 + float(r)))
    close = close[1:]
    high = [c * 1.01 for c in close]
    low = [c * 0.99 for c in close]
    vol = [1_000_000.0 for _ in close]
    dates = pd.date_range("2026-01-01", periods=len(close), freq="D")
    return pd.DataFrame({"date": dates, "close": close, "high": high, "low": low, "volume": vol})


def test_trading_plan_page_market_env_multi_uses_local_index_data() -> None:
    from zservices.market_env.market_env_judge_service import MarketEnvJudgeService

    bull_df = _make_price_frame(
        start=100.0,
        returns=[0.012, -0.004] * 20,
    )
    sideways_df = _make_price_frame(
        start=100.0,
        returns=[0.008, -0.008] * 20,
    )

    class _StubUDM:
        def load_index_data(self, *, symbol: str, start_date: str, end_date: str):  # noqa: ANN001
            _ = start_date
            _ = end_date
            if symbol == "000001.SH":
                return bull_df
            if symbol == "000300.SH":
                return sideways_df
            return None

    page = TradingPlanPage()
    page._market_env_judge = MarketEnvJudgeService()

    with patch("zinfra.persistence.unified_data_manager.get_local_unified_data_manager", return_value=_StubUDM()):
        envs = page._get_market_environment_multi()

    assert [t for (t, _) in envs] == ["上证综指（000001.SH）", "沪深300（000300.SH）"]

    e1 = envs[0][1]
    e2 = envs[1][1]
    assert e1.get("environment") in {
        "牛市",
        "熊市",
        "上升趋势",
        "下降趋势",
        "震荡市",
        "震荡（无明显趋势）",
        "高波动",
        "低波动",
        "中性",
    }
    assert e2.get("environment") in {
        "牛市",
        "熊市",
        "上升趋势",
        "下降趋势",
        "震荡市",
        "震荡（无明显趋势）",
        "高波动",
        "低波动",
        "中性",
    }
    assert e1.get("volatility") in {"高", "中等", "低"}
    assert e2.get("volatility") in {"高", "中等", "低"}
    assert "confidence" not in e1
    assert "confidence" not in e2
    assert "suggested_action" not in e1
    assert "suggested_action" not in e2
    assert isinstance(e1.get("features"), dict)
    assert isinstance(e2.get("features"), dict)


def test_trading_plan_page_generate_submits_request_and_reads_plan(tmp_path: Path) -> None:
    """Plan B: UI only writes inbox request; scheduler is the only executor."""

    plan_root = tmp_path / "reports" / "trader_plans"
    snapshot_path = (
        tmp_path
        / "runtime_data"
        / "stock_selection_history"
        / "2026-01-07_stock_selection_by_trader.json"
    )
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_path.write_text("{}", encoding="utf-8")

    # Pre-create a plan file to simulate "scheduler already generated output".
    out = plan_root / "2026-01-07"
    out.mkdir(parents=True, exist_ok=True)
    (out / "trading_plan_default.json").write_text(
        json.dumps(
            {
                "plan_metadata": {"as_of_date": "2026-01-07", "trader_type": "default"},
                "trading_plan": {"orders": [], "status": "no_signals", "reason": "test"},
                "signals": [],
                "diagnostics": {"test": True},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    with patch("zui.pages.trading_plan_page.st") as mock_st:
        mock_st.session_state = _FakeSessionState()
        mock_st.spinner.return_value = nullcontext()
        mock_st.error.return_value = None
        mock_st.success.return_value = None
        mock_st.caption.return_value = None
        mock_st.markdown.return_value = None
        mock_st.subheader.return_value = None
        mock_st.info.return_value = None
        mock_st.write.return_value = None

        with patch(
            "zui.pages.trading_plan_page._load_latest_stock_selection_snapshot",
            return_value={"_snapshot_path": str(snapshot_path.as_posix())},
        ):
            with patch(
                "zservices.jobs.data_update_scheduler.task_request_inbox.submit_task_request",
                return_value={"request_id": "rid_test"},
            ) as mock_submit:
                with patch(
                    "zservices.jobs.data_update_scheduler.task_request_inbox.try_read_task_request_receipt",
                    return_value={
                        "status": "accepted",
                        "resolved": {"plan_generation": {"mode": "generate_if_missing"}},
                    },
                ):
                    page = TradingPlanPage()
                    page._workflow_plan_root = lambda: plan_root  # type: ignore[method-assign]

                    with patch.object(page, "_render_plan") as mock_render_plan:
                        page._generate_and_display_plan(
                            plan_date=date(2026, 1, 7),
                            portfolio={
                                "total_value": 100000.0,
                                "available_cash": 100000.0,
                                "position_value": 0.0,
                                "current_position_ratio": 0.0,
                                "positions": {},
                            },
                        )

                        assert mock_submit.called
                        _args, kwargs = mock_submit.call_args
                        assert kwargs.get("request_type") == "trader_plan_export"
                        payload = kwargs.get("payload") or {}
                        assert (payload.get("plan_generation") or {}).get("mode") == "generate_if_missing"
                        assert payload.get("as_of_date_mode") == "latest_snapshot"

                        mock_render_plan.assert_called_once()


def test_trading_plan_page_opening_overview_uses_existing_plan_facts() -> None:
    full_plan = {
        "market_env": {"environment": "震荡市", "volatility": "中等", "trend": "震荡"},
        "diagnostics": {
            "generation_limits": {"derived": {"target_gross_exposure_effective": 0.8}},
            "position_budget": {"total_exposure_after": 0.65, "remaining_unallocated": 0.15},
        },
        "trader_evidence": {
            "seat_state_snapshot_summary": {
                "as_of_date": "2026-05-05",
                "seat_count": 4,
                "source_versions": {"budget_version": "team_seat_budget_v1"},
            },
            "seat_state_snapshot_summary_by_trader": {
                "stable": {
                    "status": "active",
                    "approved_buying_power": 6000.0,
                    "deployable_cash": 12000.0,
                    "committed_capital": 30000.0,
                    "positions_summary": {"symbol_count": 2, "sellable_symbol_count": 2, "locked_symbol_count": 0},
                    "constraints_applied": [],
                }
            },
        },
    }

    out = _build_opening_overview_readout(
        full_plan=full_plan,
        market_breadth_crosscheck={
            "crosscheck_signal": "YELLOW",
            "breadth": 0.52,
            "index_direction": "up",
            "sector_direction": "flat",
            "stock_direction": "up",
        },
        stable_env_shadow={
            "sector_resonance": {"sector_heat_resonance_score": 0.45},
        },
        sector_env_validation={
            "status": "research_only",
            "summary": {
                "ready_for_governed_reference": False,
                "claim_boundary": "research_only_member_snapshot_proxy",
                "member_snapshot_effective_date": "20260503",
                "member_snapshot_proxy_window_used": True,
            },
            "resonance_shadow_summary": {
                "latest": {
                    "sector_heat_resonance_score": 0.65,
                },
                "no_behavior_change": True,
            },
        },
    )

    assert out["market"]["environment"] == "震荡市"
    assert out["market"]["breadth_signal"] == "YELLOW"
    assert out["market"]["breadth"] == "52.0%"
    assert out["market"]["directions"] == "up/flat/up"
    assert out["market"]["sector_resonance"] == "0.45"
    assert out["budget"]["target_gross_exposure"] == "80.0%"
    assert out["budget"]["total_exposure_after"] == "65.0%"
    assert out["budget"]["remaining_unallocated"] == "15.0%"
    assert out["trader_rows"][0]["trader"] == "稳健席位"
    assert out["trader_rows"][0]["今日可批新增"] == "6,000.00"
    assert out["sector_env"]["status"] == "research_only"
    assert out["sector_env"]["ready_for_governed_reference"] is False
    assert out["sector_env"]["claim_boundary"] == "research_only_member_snapshot_proxy"
    assert out["sector_env"]["sector_heat_resonance_score"] == "0.65"
    assert out["sector_env"]["sector_resonance_read_as"] == "continuous_fact_only"
    assert out["sector_env"]["legacy_state_fields_display"] == "diagnostic_only"
    assert "sector_heat_resonance_level_code" not in (out["sector_env"] or {})
    assert "sector_heat_trend_phase_code" not in (out["sector_env"] or {})


def test_trading_plan_page_render_plan_shows_opening_overview() -> None:
    page = TradingPlanPage()
    full_plan = {
        "date": "2026-05-05",
        "generated_at": "2026-05-05T09:00:00",
        "market_env": {},
        "portfolio": {},
        "trading_plan": {"orders": [], "status": "no_signals"},
        "diagnostics": {},
    }

    with (
        patch("zui.pages.trading_plan_page.st") as mock_st,
        patch("zui.pages.trading_plan_page._load_market_breadth_crosscheck_for_display", return_value={}),
        patch("zui.pages.trading_plan_page._load_stable_env_shadow_summary_for_display", return_value={}),
        patch("zui.pages.trading_plan_page._load_sector_env_validation_for_display", return_value={}),
        patch.object(page, "_render_opening_overview") as mock_overview,
        patch.object(page, "_render_plan_detail_sections") as mock_detail,
    ):
        mock_st.columns.side_effect = lambda n: [nullcontext() for _ in range(n)]
        page._render_plan(full_plan)

    mock_overview.assert_called_once()
    mock_detail.assert_called_once_with(full_plan)


def test_trading_plan_page_render_content_only_renders_selected_root_section() -> None:
    page = TradingPlanPage()

    with (
        patch("zui.pages.trading_plan_page.st.markdown"),
        patch("zui.pages.trading_plan_page.st.radio", return_value="history_plan"),
        patch.object(page, "_init_services"),
        patch.object(page, "_render_new_plan_tab") as mock_new,
        patch.object(page, "_render_history_tab") as mock_history,
    ):
        page.render_content()

    mock_history.assert_called_once()
    mock_new.assert_not_called()


def test_trading_plan_page_detail_sections_only_render_selected_panel() -> None:
    page = TradingPlanPage()
    plan = {"date": "2026-04-08", "generated_at": "2026-04-08T10:00:00Z"}

    with (
        patch("zui.pages.trading_plan_page.st.radio", return_value="position_sizing"),
        patch.object(page, "_render_plan_evidence") as mock_evidence,
        patch.object(page, "_render_position_sizing_reason_sheet") as mock_position,
    ):
        page._render_plan_detail_sections(plan)

    mock_position.assert_called_once_with(plan)
    mock_evidence.assert_not_called()


def test_trading_plan_page_history_tab_only_renders_selected_section() -> None:
    page = TradingPlanPage()

    with (
        patch("zui.pages.trading_plan_page.st.markdown"),
        patch("zui.pages.trading_plan_page.st.radio", return_value="workflow_history"),
        patch.object(page, "_render_manual_history_section") as mock_manual,
        patch.object(page, "_render_workflow_history_section") as mock_workflow,
    ):
        page._render_history_tab()

    mock_workflow.assert_called_once()
    mock_manual.assert_not_called()
