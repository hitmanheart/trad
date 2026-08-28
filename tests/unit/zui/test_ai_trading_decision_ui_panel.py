"""
文件路径：tests/unit/zui/test_ai_trading_decision_ui_panel.py
文件名：test_ai_trading_decision_ui_panel.py
文件职责：验证交易计划页 AI 研究双栏的展示边界和不可用降级。
"""

from __future__ import annotations

from contextlib import nullcontext
from unittest.mock import MagicMock, patch

from zui.pages.trading_plan_page import (
    TradingPlanPage,
    _resolve_ai_trading_decision_research_view,
)
from zui.pages.trading_plan_page_modules.trading_plan_page_readonly_panels import (
    as_streamlit_like,
    render_ai_trading_decision_comparison_panel,
)


def _research_view() -> dict[str, object]:
    return {
        "status": "ready",
        "enabled": True,
        "research_only": True,
        "as_of_date": "2026-08-26",
        "policy_version": "policy-v1",
        "target_rows": [
            {
                "trader": "stable",
                "symbol": "000001.SZ",
                "target_position_seat_local": 0.2,
                "compiler_status": "accepted",
                "decision_source": "ai_trading_decision",
                "not_adopted_reasons": [],
            }
        ],
        "technical_difference": {
            "status": "ready",
            "research_only": True,
            "performance_evidence": False,
            "rows": [
                {
                    "trader": "stable",
                    "symbol": "000001.SZ",
                    "formal_target_position_seat_local": 0.1,
                    "raw_target_position_seat_local": 0.15,
                    "raw_current_position_seat_local": 0.1,
                    "ai_target_position_seat_local": 0.2,
                    "compiled_target_position_seat_local": 0.2,
                    "research_position_intent": "increase",
                    "ai_adopted": True,
                    "not_adopted_reasons": [],
                }
            ],
        },
    }


def _streamlit_mock() -> MagicMock:
    mock_st = MagicMock()
    mock_st.columns.return_value = [nullcontext(), nullcontext()]
    mock_st.expander.return_value = nullcontext()
    return mock_st


def test_ready_view_renders_only_formal_and_ai_advice_columns() -> None:
    mock_st = _streamlit_mock()

    render_ai_trading_decision_comparison_panel(
        st=as_streamlit_like(mock_st),
        formal_rows=[
            {
                "owner_trader": "stable",
                "symbol": "000001.SZ",
                "name": "平安银行",
                "action": "增仓",
                "target_position": 0.05,
            }
        ],
        research_view=_research_view(),
        humanize_trader=lambda value: f"席位:{value}",
    )

    markdowns = [str(call.args[0]) for call in mock_st.markdown.call_args_list]
    advice_titles = [text for text in markdowns if text.startswith("#### ")]
    assert advice_titles == ["#### 现行正式操作建议", "#### AI 研究目标（未下单）"]
    assert mock_st.columns.call_args.args[0] == 2
    assert mock_st.dataframe.call_count == 3
    ai_rows = mock_st.dataframe.call_args_list[1].args[0]
    assert isinstance(ai_rows, list)
    assert set(ai_rows[0]) == {
        "席位",
        "股票",
        "当前席位仓位",
        "席位内目标仓位",
        "研究仓位意图",
        "编译来源",
        "未采纳原因",
    }
    assert ai_rows[0]["研究仓位意图"] == "加仓"
    assert not any(
        banned in key
        for key in ai_rows[0]
        for banned in ("confidence", "置信度", "订单", "成交", "股数")
    )
    mock_st.expander.assert_called_once_with(
        "查看 formal / RAW / AI 技术差异（研究详情）",
        expanded=False,
    )


def test_unavailable_view_does_not_change_formal_layout() -> None:
    mock_st = _streamlit_mock()

    render_ai_trading_decision_comparison_panel(
        st=as_streamlit_like(mock_st),
        formal_rows=[],
        research_view={"status": "unavailable", "enabled": False},
        humanize_trader=str,
    )

    mock_st.markdown.assert_not_called()
    mock_st.columns.assert_not_called()
    mock_st.dataframe.assert_not_called()
    mock_st.expander.assert_not_called()


def test_page_resolver_passes_exact_formal_date_and_signals_to_zui_facade() -> None:
    full_plan: dict[str, object] = {
        "source_as_of_date": "2026-08-26",
        "signals": [{"symbol": "000001.SZ", "target_position": 0.05}],
        "_source": {
            "plan_metadata": {
                "as_of_date": "2026-08-26",
                "plan_type": "official",
            }
        },
    }
    with patch(
        "zui.services.ai_trading_decision_data_service.resolve_ai_trading_decision_research_view_for_date",
        return_value={"status": "unavailable", "enabled": False},
    ) as resolver:
        result = _resolve_ai_trading_decision_research_view(full_plan)

    assert result == {"status": "unavailable", "enabled": False}
    resolver.assert_called_once_with(
        as_of_date="2026-08-26",
        formal_plan={
            "plan_metadata": {
                "as_of_date": "2026-08-26",
                "plan_type": "official",
            },
            "signals": [{"symbol": "000001.SZ", "target_position": 0.05}],
        },
    )


def test_page_renders_ready_research_view_through_existing_panel() -> None:
    page = TradingPlanPage()
    full_plan: dict[str, object] = {"date": "2026-08-26"}
    research_view = _research_view()
    with (
        patch(
            "zui.pages.trading_plan_page._resolve_ai_trading_decision_research_view",
            return_value=research_view,
        ),
        patch(
            "zui.pages.trading_plan_page._build_final_plan_summary_rows",
            return_value=[{"symbol": "000001.SZ"}],
        ),
        patch(
            "zui.pages.trading_plan_page_modules.trading_plan_page_readonly_panels.render_ai_trading_decision_comparison_panel"
        ) as renderer,
    ):
        page._render_ai_trading_decision_comparison(full_plan)

    renderer.assert_called_once()
    assert renderer.call_args.kwargs["formal_rows"] == [{"symbol": "000001.SZ"}]
    assert renderer.call_args.kwargs["research_view"] == research_view


def test_page_skips_panel_when_policy_or_exact_date_view_is_unavailable() -> None:
    page = TradingPlanPage()
    with (
        patch(
            "zui.pages.trading_plan_page._resolve_ai_trading_decision_research_view",
            return_value={"status": "unavailable", "enabled": False},
        ),
        patch(
            "zui.pages.trading_plan_page_modules.trading_plan_page_readonly_panels.render_ai_trading_decision_comparison_panel"
        ) as renderer,
    ):
        page._render_ai_trading_decision_comparison({"date": "2026-08-26"})

    renderer.assert_not_called()
