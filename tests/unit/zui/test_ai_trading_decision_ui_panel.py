"""
文件路径：tests/unit/zui/test_ai_trading_decision_ui_panel.py
文件名：test_ai_trading_decision_ui_panel.py
文件职责：验证交易计划页 AI 业务双栏的展示边界和不可用降级。
"""

from __future__ import annotations

import json
import os
from contextlib import nullcontext
from unittest.mock import MagicMock, patch

import pytest

from zui.pages.trading_plan_page import (
    TradingPlanPage,
    _load_ai_account_readout,
    _resolve_ai_trading_decision_research_view,
)
from zui.pages.trading_plan_page_modules.trading_plan_page_readonly_panels import (
    as_streamlit_like,
    render_ai_account_snapshot_panel,
    render_ai_trading_decision_comparison_panel,
)


def _research_view() -> dict[str, object]:
    return {
        "status": "ready",
        "enabled": True,
        "research_only": True,
        "as_of_date": "2026-08-26",
        "execution_date": "2026-08-27",
        "execution_allowed": True,
        "execution_boundary_status": "allowed",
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
            "account_portfolio_status": "ready",
            "account_portfolio_rows": [
                {
                    "symbol": "000001.SZ",
                    "compiled_target_position_account": 0.2,
                    "source_traders": ["stable"],
                    "seat_proposals": [
                        {
                            "trader": "stable",
                            "target_position_seat_local": 0.2,
                            "adoption_status": "adopted",
                        },
                        {
                            "trader": "trend",
                            "target_position_seat_local": 0.1,
                            "adoption_status": "not_adopted",
                        },
                    ],
                    "ai_portfolio_adopted": True,
                    "cash_comparison_status": "beats_cash",
                    "cash_comparison": "机会收益优于持有现金。",
                    "invalidation_condition": "相对强度跌破阈值。",
                }
            ],
            "rows": [
                {
                    "trader": "stable",
                    "symbol": "000001.SZ",
                    "candidate_source": "ai_discovery",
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
    mock_st.columns.side_effect = lambda n: [nullcontext() for _ in range(n)]
    mock_st.expander.return_value = nullcontext()
    return mock_st


def _account_readout() -> dict[str, object]:
    return {
        "status": "ok",
        "as_of_date": "2026-08-26",
        "cash": 90000,
        "current_portfolio_value": 100000,
        "position_count": 1,
        "rows": [
            {
                "symbol": "000001.SZ",
                "shares": 100,
                "sellable_shares": 100,
                "avg_cost": 10.0,
                "owner_traders": ["stable"],
            }
        ],
    }


def _order_rows() -> list[dict[str, object]]:
    return [
        {
            "action": "买入",
            "symbol": "000001.SZ",
            "name": "平安银行",
            "quantity": 100,
            "value": 1100.0,
            "owner_trader": "stable",
            "owner_trader_label": "稳健型",
            "source_traders": ["stable", "trend"],
            "comfortable_buy_price": 10.80,
        }
    ]


def test_no_plan_shows_late_reference_without_plan_orders() -> None:
    mock_st = _streamlit_mock()
    view = {
        "status": "no_ai_plan", "as_of_date": "2026-10-09", "execution_date": "2026-10-12",
        "late_reference": {
            "finished_at_beijing": "2026-10-12 13:12:24",
            "report_markdown": "参考目标：18 个标的均为零，未执行清仓。",
            "source_path": "ai_trading/test/late-decision-test/今日A轨补跑参考结果.md",
        },
    }
    render_ai_trading_decision_comparison_panel(
        st=as_streamlit_like(mock_st), research_view=view,
        account_readout=_account_readout(), order_rows=_order_rows(), humanize_trader=str,
    )
    markdowns = [str(call.args[0]) for call in mock_st.markdown.call_args_list]
    infos = [str(call.args[0]) for call in mock_st.info.call_args_list]
    assert any("本日盘前未生成有效 AI 计划" in text for text in markdowns)
    assert any("迟到补跑已完成" in text and "2026-10-12 13:12:24" in text for text in infos)
    assert any("不执行交易，不补记开盘成交" in text for text in infos)
    mock_st.expander.assert_called_once_with("查看迟到补跑参考结果", expanded=False)
    mock_st.markdown.assert_any_call(view["late_reference"]["report_markdown"], unsafe_allow_html=False)
    assert not any("A轨计划订单" in text for text in markdowns)
    assert mock_st.dataframe.call_count == 1  # Holdings only, never the supplied orders.


def test_ready_view_renders_ai_account_orders_and_technical_details() -> None:
    mock_st = _streamlit_mock()

    render_ai_trading_decision_comparison_panel(
        st=as_streamlit_like(mock_st),
        research_view=_research_view(),
        account_readout=_account_readout(),
        order_rows=_order_rows(),
        humanize_trader=lambda value: f"席位:{value}",
        load_stock_name_map_for_ui=lambda: {"000001.SZ": "平安银行"},
    )

    markdowns = [str(call.args[0]) for call in mock_st.markdown.call_args_list]
    assert "### AI 业务线（A轨，隔离模拟）" in markdowns
    assert any("获准执行的计划订单：卖出计划 0 笔、买入计划 1 笔" in str(call.args[0]) for call in mock_st.info.call_args_list)
    assert "#### A轨当前持仓-1只" in markdowns
    assert "#### A轨计划订单（预计执行日） 2026年8月27日" in markdowns
    assert mock_st.columns.call_count == 2
    assert mock_st.dataframe.call_count == 4
    holding_rows = mock_st.dataframe.call_args_list[0].args[0]
    assert holding_rows[0]["股票"] == "平安银行 000001.SZ"
    assert holding_rows[0]["席位"] == "席位:stable"
    order_rows = mock_st.dataframe.call_args_list[1].args[0]
    assert order_rows[0]["股票"] == "平安银行 000001.SZ"
    assert order_rows[0]["来源TRADER"] == "A-stable/trend"
    assert order_rows[0]["推荐舒适价"] == "10.80"
    portfolio_rows = mock_st.dataframe.call_args_list[2].args[0]
    assert portfolio_rows[0]["账户最终目标"] == "20.0%"
    assert portfolio_rows[0]["来源席位"] == "席位:stable"
    assert "席位:stable 20.0% 已采纳" in portfolio_rows[0]["席位提议与采纳"]
    assert "席位:trend 10.0% 未采纳" in portfolio_rows[0]["席位提议与采纳"]
    technical_rows = mock_st.dataframe.call_args_list[3].args[0]
    assert technical_rows[0]["股票"] == "平安银行 000001.SZ"
    assert technical_rows[0]["候选来源"] == "AI有界发现"
    mock_st.expander.assert_called_once_with(
        "查看 formal / RAW / AI 技术差异（研究详情）",
        expanded=False,
    )


def test_due_event_scan_without_tool_call_is_explicit_in_ai_panel() -> None:
    mock_st = _streamlit_mock()
    view = _research_view()
    view["research_activity"] = {
        "external_evidence_count": 0,
        "tool_call_count": 0,
        "event_scan_due": True,
        "event_scan_status": "not_observed",
    }

    render_ai_trading_decision_comparison_panel(
        st=as_streamlit_like(mock_st),
        research_view=view,
        account_readout=_account_readout(),
        order_rows=_order_rows(),
        humanize_trader=str,
    )

    captions = [str(call.args[0]) for call in mock_st.caption.call_args_list]
    warnings = [str(call.args[0]) for call in mock_st.warning.call_args_list]
    assert any("本次采用外部事实：0 条" in text for text in captions)
    assert any("事件风险扫描到期" in text and "扫描未完成" in text for text in warnings)


def test_due_event_scan_with_tool_call_does_not_claim_risk_cleared() -> None:
    mock_st = _streamlit_mock()
    view = _research_view()
    view["research_activity"] = {
        "external_evidence_count": 0,
        "tool_call_count": 1,
        "event_scan_due": True,
        "event_scan_status": "attempted",
    }

    render_ai_trading_decision_comparison_panel(
        st=as_streamlit_like(mock_st),
        research_view=view,
        account_readout=_account_readout(),
        order_rows=_order_rows(),
        humanize_trader=str,
    )

    captions = [str(call.args[0]) for call in mock_st.caption.call_args_list]
    assert any("不证明覆盖完整或已排除风险" in text for text in captions)


def test_external_evidence_panel_shows_capture_boundary_and_exact_time_gap() -> None:
    mock_st = _streamlit_mock()
    view = _research_view()
    view["research_activity"] = {
        "external_evidence_count": 1,
        "capture_time": "2026-10-08T23:15:10+00:00",
        "capture_time_scope": "response_received",
        "exact_tool_capture_time": "unavailable",
        "tool_call_count": 5,
        "event_scan_due": False,
        "event_scan_status": None,
    }

    render_ai_trading_decision_comparison_panel(
        st=as_streamlit_like(mock_st),
        research_view=view,
        account_readout=_account_readout(),
        order_rows=_order_rows(),
        humanize_trader=str,
    )

    captions = [str(call.args[0]) for call in mock_st.caption.call_args_list]
    assert any("响应捕获时间上界" in text for text in captions)
    assert any("逐工具抓取时间：unavailable" in text for text in captions)


def test_due_event_scan_market_only_call_is_not_completion() -> None:
    mock_st = _streamlit_mock()
    view = _research_view()
    view["research_activity"] = {
        "external_evidence_count": 0,
        "tool_call_count": 1,
        "event_scan_due": True,
        "event_scan_status": "not_observed",
    }
    render_ai_trading_decision_comparison_panel(
        st=as_streamlit_like(mock_st),
        research_view=view,
        account_readout=_account_readout(),
        order_rows=_order_rows(),
        humanize_trader=str,
    )
    assert any(
        "未观察到事件类工具调用" in str(call.args[0])
        for call in mock_st.warning.call_args_list
    )


def test_old_request_without_event_scan_field_shows_unknown() -> None:
    mock_st = _streamlit_mock()
    view = _research_view()
    view["research_activity"] = {
        "external_evidence_count": None,
        "tool_call_count": None,
        "event_scan_due": None,
        "event_scan_status": None,
    }
    render_ai_trading_decision_comparison_panel(
        st=as_streamlit_like(mock_st),
        research_view=view,
        account_readout=_account_readout(),
        order_rows=_order_rows(),
        humanize_trader=str,
    )
    captions = [str(call.args[0]) for call in mock_st.caption.call_args_list]
    assert any("事件风险扫描状态：未知" in text for text in captions)


def test_current_ui_labels_raw_only_candidate_and_valid_all_cash() -> None:
    mock_st = _streamlit_mock()
    view = _research_view()
    technical = view["technical_difference"]
    assert isinstance(technical, dict)
    technical["account_portfolio_rows"] = []
    rows = technical["rows"]
    assert isinstance(rows, list)
    assert isinstance(rows[0], dict)
    rows[0]["candidate_source"] = "policy_raw"

    render_ai_trading_decision_comparison_panel(
        st=as_streamlit_like(mock_st),
        research_view=view,
        account_readout=_account_readout(),
        order_rows=_order_rows(),
        humanize_trader=str,
    )

    technical_rows = mock_st.dataframe.call_args_list[-1].args[0]
    assert technical_rows[0]["候选来源"] == "RAW信号"
    assert any(
        "合法的全现金账户目标" in str(call.args[0])
        for call in mock_st.info.call_args_list
    )


def test_unavailable_view_exposes_blockers_without_formal_layout() -> None:
    mock_st = _streamlit_mock()

    render_ai_trading_decision_comparison_panel(
        st=as_streamlit_like(mock_st),
        research_view={"status": "unavailable", "enabled": False},
        account_readout={"status": "missing", "rows": []},
        order_rows=[],
        humanize_trader=str,
    )

    markdowns = [str(call.args[0]) for call in mock_st.markdown.call_args_list]
    assert markdowns == [
        "---",
        "### AI 业务线（A轨，隔离模拟）",
        "#### A轨当前持仓（快照未就绪）",
        "#### A轨计划状态 -",
    ]
    assert mock_st.columns.call_args_list[0].args == (4,)
    assert mock_st.columns.call_args_list[1].args == (2,)
    mock_st.dataframe.assert_not_called()
    mock_st.expander.assert_not_called()


def test_no_ai_plan_view_labels_dates_without_fake_plan_orders() -> None:
    mock_st = _streamlit_mock()

    render_ai_trading_decision_comparison_panel(
        st=as_streamlit_like(mock_st),
        research_view={
            "status": "no_ai_plan",
            "enabled": False,
            "fallback_used": False,
            "as_of_date": "2026-09-03",
            "execution_date": "2026-09-04",
            "source_paths": {"execution_selection": "selection.json"},
        },
        account_readout=_account_readout(),
        order_rows=_order_rows(),
        humanize_trader=str,
    )

    warning = str(mock_st.warning.call_args.args[0])
    assert "计划日=2026-09-03" in warning
    assert "执行日=2026-09-04" in warning
    assert "没有可执行的 AI 订单" in warning
    assert "不能解释为 AI 主动选择持有" in warning
    markdowns = [str(call.args[0]) for call in mock_st.markdown.call_args_list]
    assert "#### A轨计划状态 2026年9月4日" in markdowns
    assert all("计划订单" not in item for item in markdowns)
    assert all("RAW连续性记录" not in item for item in markdowns)
    assert mock_st.dataframe.call_count == 1
    fallback_rows = mock_st.dataframe.call_args.args[0]
    assert all("计划动作" not in row for row in fallback_rows)


def test_prepared_unsealed_view_does_not_infer_clock_or_ai_run_status() -> None:
    mock_st = _streamlit_mock()

    render_ai_trading_decision_comparison_panel(
        st=as_streamlit_like(mock_st),
        research_view={
            "status": "prepared_unsealed",
            "enabled": False,
            "as_of_date": "2026-09-10",
            "execution_date": "2026-09-11",
        },
        account_readout={"status": "missing", "rows": []},
        order_rows=[],
        humanize_trader=str,
    )

    infos = [str(call.args[0]) for call in mock_st.info.call_args_list]
    assert any("请求已准备，结果待封存" in info for info in infos)
    assert any("selection 尚未封存" in info for info in infos)
    assert any("需核查后台 AI 运行、校验与封存结果" in info for info in infos)
    assert all("尚未到执行日盘前窗口" not in info for info in infos)
    assert all("AI 仍未运行" not in info for info in infos)
    mock_st.dataframe.assert_not_called()


def test_no_plan_reference_snapshot_is_dated_and_hides_sellable() -> None:
    mock_st = _streamlit_mock()
    reference = _account_readout()
    reference["as_of_date"] = "2026-08-26"
    render_ai_trading_decision_comparison_panel(
        st=as_streamlit_like(mock_st),
        research_view={"status": "no_ai_plan", "as_of_date": "2026-08-26", "execution_date": "2026-08-27"},
        account_readout={"status": "history_missing", "rows": []},
        continuity_readout=reference,
        order_rows=_order_rows(),
        humanize_trader=str,
    )
    warnings = [str(call.args[0]) for call in mock_st.warning.call_args_list]
    infos = [str(call.args[0]) for call in mock_st.info.call_args_list]
    assert any("快照日 2026-08-26" in item and "估值尚未就绪" in item for item in warnings)
    assert all("按当日有效行情更新" not in item for item in warnings)
    assert all("账户无订单结转" not in item for item in infos)
    assert mock_st.dataframe.call_count == 1
    assert all(row["可卖(股)"] == "-" for row in mock_st.dataframe.call_args.args[0])
    assert any("快照持仓" in str(call.args[0]) for call in mock_st.markdown.call_args_list)


def test_page_no_plan_loads_only_selection_bound_reference_date() -> None:
    view = {"status": "no_ai_plan", "as_of_date": "2026-08-26", "execution_date": "2026-08-27"}
    with (
        patch("zui.pages.trading_plan_page._resolve_ai_trading_decision_research_view", return_value=view),
        patch("zui.pages.trading_plan_page._load_ai_account_readout", side_effect=[{"status": "history_missing"}, _account_readout()]) as loader,
        patch("zui.pages.trading_plan_page_modules.trading_plan_page_readonly_panels.render_ai_trading_decision_comparison_panel") as renderer,
    ):
        TradingPlanPage()._render_ai_trading_decision_comparison({"date": "2026-08-26"})
    assert [call.kwargs["requested_as_of_date"] for call in loader.call_args_list] == ["2026-08-27", "2026-08-26"]
    assert renderer.call_args.kwargs["order_rows"] == []
    assert renderer.call_args.kwargs["account_readout"]["status"] == "history_missing"
    assert renderer.call_args.kwargs["continuity_readout"] == _account_readout()


def test_page_ready_plan_loads_plan_date_reference_when_execution_snapshot_missing() -> None:
    view = _research_view()
    view.update({"status": "ready", "as_of_date": "2026-08-26", "execution_date": "2026-08-27"})
    with (
        patch("zui.pages.trading_plan_page._resolve_ai_trading_decision_research_view", return_value=view),
        patch(
            "zui.pages.trading_plan_page._load_ai_account_readout",
            side_effect=[
                {"status": "history_missing", "rows": []},
                _account_readout(),
            ],
        ) as loader,
        patch(
            "zui.pages.trading_plan_page_modules.trading_plan_page_readonly_panels.render_ai_trading_decision_comparison_panel"
        ) as renderer,
    ):
        TradingPlanPage()._render_ai_trading_decision_comparison({"date": "2026-08-26"})

    assert [call.kwargs["requested_as_of_date"] for call in loader.call_args_list] == [
        "2026-08-27",
        "2026-08-26",
    ]
    assert renderer.call_args.kwargs["account_readout"]["status"] == "history_missing"
    assert renderer.call_args.kwargs["continuity_readout"] == _account_readout()


def test_ready_empty_orders_are_ai_hold_decision_not_missing_plan() -> None:
    mock_st = _streamlit_mock()
    render_ai_trading_decision_comparison_panel(
        st=as_streamlit_like(mock_st), research_view=_research_view(),
        account_readout={"status": "ok", "rows": []}, order_rows=[], humanize_trader=str,
    )
    infos = [str(call.args[0]) for call in mock_st.info.call_args_list]
    assert any("已通过校验" in item and "不买、不卖、不调仓" in item for item in infos)
    assert all("未生成" not in item for item in infos)


def test_ready_plan_uses_plan_date_continuity_holdings_when_execution_snapshot_missing() -> None:
    mock_st = _streamlit_mock()
    reference = _account_readout()
    reference.update({"position_count": 0, "rows": []})
    render_ai_trading_decision_comparison_panel(
        st=as_streamlit_like(mock_st),
        research_view={
            "status": "ready",
            "as_of_date": "2026-08-26",
            "execution_date": "2026-08-27",
            "execution_allowed": True,
        },
        account_readout={"status": "history_missing", "rows": []},
        continuity_readout=reference,
        order_rows=[],
        humanize_trader=str,
    )
    infos = [str(call.args[0]) for call in mock_st.info.call_args_list]
    assert any("计划日 2026-08-26 的连续账户快照" in item for item in infos)
    assert any("A 轨当前没有持仓" in item for item in infos)
    assert any("#### A轨快照持仓-0只" in str(call.args[0]) for call in mock_st.markdown.call_args_list)
    assert all(
        "账户当前不可用" not in str(call.args[0])
        for call in mock_st.warning.call_args_list
    )


def test_no_plan_does_not_use_unrelated_reference_snapshot() -> None:
    mock_st = _streamlit_mock()
    reference = _account_readout()
    reference["as_of_date"] = "2026-08-25"
    render_ai_trading_decision_comparison_panel(
        st=as_streamlit_like(mock_st),
        research_view={"status": "no_ai_plan", "as_of_date": "2026-08-26", "execution_date": "2026-08-27"},
        account_readout={"status": "history_missing", "rows": []},
        continuity_readout=reference, order_rows=[], humanize_trader=str,
    )
    mock_st.dataframe.assert_not_called()
    assert all("连续账户参考" not in str(call.args[0]) for call in mock_st.warning.call_args_list)


def test_authorized_rerun_is_presented_as_today_ai_plan() -> None:
    mock_st = _streamlit_mock()
    view = _research_view()
    view.update(
        {
            "status": "ready",
            "decision_timing": "authorized_rerun",
            "alpha_eligible": False,
            "as_of_date": "2026-09-09",
            "execution_date": "2026-09-10",
        }
    )

    render_ai_trading_decision_comparison_panel(
        st=as_streamlit_like(mock_st),
        research_view=view,
        account_readout=_account_readout(),
        order_rows=_order_rows(),
        humanize_trader=str,
    )

    markdowns = [str(call.args[0]) for call in mock_st.markdown.call_args_list]
    assert "#### A轨计划订单（预计执行日） 2026年9月10日" in markdowns
    assert not mock_st.warning.called
    assert mock_st.expander.called


def test_historical_validated_plan_without_execution_boundary_is_read_only() -> None:
    mock_st = _streamlit_mock()
    view = _research_view()
    view.update(
        {
            "execution_allowed": False,
            "execution_boundary_status": "missing",
        }
    )

    render_ai_trading_decision_comparison_panel(
        st=as_streamlit_like(mock_st),
        research_view=view,
        account_readout=_account_readout(),
        order_rows=_order_rows(),
        humanize_trader=str,
    )

    markdowns = [str(call.args[0]) for call in mock_st.markdown.call_args_list]
    assert any("A轨历史AI计划（仅供只读）" in item for item in markdowns)
    assert any("缺少 execution_allowed" in item for item in markdowns)
    assert not any("A轨今日计划订单" in item for item in markdowns)
    assert any("只读计划记录（无执行权限）：卖出计划 0 笔、买入计划 1 笔" in str(call.args[0]) for call in mock_st.info.call_args_list)


def test_late_authorized_plan_warns_without_claiming_open_execution() -> None:
    mock_st = _streamlit_mock()
    view = _research_view()
    view.update(
        {
            "execution_allowed": False,
            "execution_boundary_status": "a_execution_selection_not_ready_before_open",
            "decision_timing": "authorized_rerun",
            "alpha_eligible": False,
        }
    )
    render_ai_trading_decision_comparison_panel(
        st=as_streamlit_like(mock_st),
        research_view=view,
        account_readout=_account_readout(),
        order_rows=_order_rows(),
        humanize_trader=str,
    )
    markdowns = [str(call.args[0]) for call in mock_st.markdown.call_args_list]
    assert any("不能按更早的开盘价追溯成交" in item for item in markdowns)
    assert any("无订单结转" in item for item in markdowns)
    assert any("color:#b00020;font-weight:700" in item for item in markdowns)
    assert not any("A轨今日计划订单" in item for item in markdowns)


def test_ready_ai_plan_remains_visible_when_technical_diagnostic_is_unavailable() -> None:
    mock_st = _streamlit_mock()
    view = _research_view()
    view["technical_difference"] = {
        "status": "unavailable",
        "research_only": True,
        "write_performed": False,
        "performance_evidence": False,
        "blockers": ["policy_raw_holding_incomplete:stable:000001.SZ"],
        "rows": [],
    }

    render_ai_trading_decision_comparison_panel(
        st=as_streamlit_like(mock_st),
        research_view=view,
        account_readout=_account_readout(),
        order_rows=_order_rows(),
        humanize_trader=lambda value: f"席位:{value}",
        load_stock_name_map_for_ui=lambda: {"000001.SZ": "平安银行"},
    )

    assert mock_st.dataframe.call_count == 2
    warnings = [str(call.args[0]) for call in mock_st.warning.call_args_list]
    assert any("AI 主计划已通过验证并正常展示" in warning for warning in warnings)
    assert any("policy_raw_holding_incomplete:stable:000001.SZ" in warning for warning in warnings)
    assert not any("没有可展示的已封存计划订单" in str(call.args[0]) for call in mock_st.info.call_args_list)


def test_unavailable_view_humanizes_blocker_and_keeps_machine_code() -> None:
    mock_st = _streamlit_mock()

    render_ai_trading_decision_comparison_panel(
        st=as_streamlit_like(mock_st),
        research_view={
            "status": "unavailable",
            "enabled": False,
            "blockers": ["ai_exact_date_history_missing"],
        },
        account_readout={"status": "missing", "rows": []},
        order_rows=[],
        humanize_trader=str,
    )

    warnings = [str(call.args[0]) for call in mock_st.warning.call_args_list]
    captions = [str(call.args[0]) for call in mock_st.caption.call_args_list]
    assert any("未找到与本计划日严格对应的 A 轨历史记录" in warning for warning in warnings)
    assert any("ai_exact_date_history_missing" in caption for caption in captions)


def test_ai_account_snapshot_panel_shows_stock_name_with_symbol() -> None:
    mock_st = _streamlit_mock()
    mock_st.columns.side_effect = lambda n: [nullcontext() for _ in range(n)]

    render_ai_account_snapshot_panel(
        st=as_streamlit_like(mock_st),
        readout={
            "status": "ok",
            "as_of_date": "2026-08-26",
            "cash": 100000,
            "current_portfolio_value": 100000,
            "position_count": 1,
            "rows": [
                {
                    "symbol": "000001.SZ",
                    "shares": 100,
                    "sellable_shares": 100,
                    "market_value": 1200,
                    "avg_cost": 11.5,
                }
            ],
        },
        load_stock_name_map_for_ui=lambda: {"000001.SZ": "平安银行"},
    )

    rows = mock_st.dataframe.call_args.args[0]
    assert rows[0]["股票"] == "平安银行 000001.SZ"
    metric_labels = [str(call.args[0]) for call in mock_st.metric.call_args_list]
    assert metric_labels == ["总资产", "现金", "持仓市值", "持仓股票数"]
    assert "近5次快照回撤" not in metric_labels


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
    selected_plan = {
        "trading_plan": {
            "orders": [
                {"symbol": "000001.SZ", "action": "buy", "quantity": 100},
                {"symbol": "000002.SZ", "action": "sell", "quantity": 200},
            ]
        }
    }
    research_view["selected_plan"] = selected_plan
    with (
        patch(
            "zui.pages.trading_plan_page._resolve_ai_trading_decision_research_view",
            return_value=research_view,
        ),
        patch(
            "zui.pages.trading_plan_page_modules.trading_plan_page_readonly_panels.render_ai_trading_decision_comparison_panel"
        ) as renderer,
        patch(
            "zui.pages.trading_plan_page._load_ai_account_readout",
            return_value=_account_readout(),
        ) as account_loader,
        patch(
            "zui.pages.trading_plan_page._build_executable_order_summary_rows",
            return_value=[{"symbol": "000001.SZ"}, {"symbol": "000002.SZ"}],
        ) as order_builder,
    ):
        page._render_ai_trading_decision_comparison(full_plan)

    renderer.assert_called_once()
    assert renderer.call_args.kwargs["research_view"] == research_view
    account_loader.assert_called_once_with(requested_as_of_date="2026-08-27")
    order_builder.assert_called_once_with(selected_plan)
    assert len(renderer.call_args.kwargs["order_rows"]) == 2


@pytest.mark.parametrize(
    ("actions", "expected_summary"),
    [
            (["sell", "sell"], "卖出计划 2 笔、买入计划 0 笔"),
            (["buy", "new", "add", "sell", "reduce", "clear", "hold", "", "unknown"], "卖出计划 3 笔、买入计划 3 笔"),
            ([], "卖出计划 0 笔、买入计划 0 笔"),
    ],
)
def test_page_summary_counts_real_converted_order_actions(
    actions: list[str], expected_summary: str
) -> None:
    mock_st = _streamlit_mock()
    view = _research_view()
    selected_plan = {
        "trading_plan": {
            "orders": [
                {"symbol": f"{index:06d}.SZ", "action_type": action, "quantity": 100}
                for index, action in enumerate(actions, start=1)
            ]
        }
    }
    original_plan = json.dumps(selected_plan, sort_keys=True)
    view["selected_plan"] = selected_plan
    with (
        patch("zui.pages.trading_plan_page.st", mock_st),
        patch("zui.pages.trading_plan_page._resolve_ai_trading_decision_research_view", return_value=view),
        patch("zui.pages.trading_plan_page._load_ai_account_readout", return_value={"status": "history_missing", "rows": []}),
        patch("zui.pages.trading_plan_page._style_action_order_rows", side_effect=lambda rows: rows),
    ):
        TradingPlanPage()._render_ai_trading_decision_comparison({"date": "2026-08-26"})

    summaries = [str(call.args[0]) for call in mock_st.info.call_args_list]
    assert any(expected_summary in summary for summary in summaries)
    order_tables = [
        call.args[0]
        for call in mock_st.dataframe.call_args_list
        if isinstance(call.args[0], list) and call.args[0] and "计划动作" in call.args[0][0]
    ]
    assert sum(len(rows) for rows in order_tables) == len(actions)
    assert json.dumps(selected_plan, sort_keys=True) == original_plan


def test_page_renders_unavailable_reason_when_policy_or_exact_date_view_is_unavailable() -> None:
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

    renderer.assert_called_once()


def test_ai_account_readout_uses_exact_date_without_history_aggregation(tmp_path, monkeypatch) -> None:
    root = tmp_path / "ai_trading" / "runtime" / "accounts" / "A"
    history = root / "account_snapshot_history"
    history.mkdir(parents=True)
    for day, value in (("2026-08-26", 101.0), ("2026-08-27", 202.0)):
        (history / f"{day}_account_snapshot.json").write_text(
            f'{{"status":"ok","as_of_date":"{day}","current_portfolio_value":{value},"cash":100,"positions":{{}}}}',
            encoding="utf-8",
        )
    (root / "account_snapshot_last.json").write_text(
        '{"status":"ok","as_of_date":"2026-08-27","current_portfolio_value":202,"cash":100,"positions":{}}',
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    result = _load_ai_account_readout(requested_as_of_date="2026-08-26")
    assert result["status"] == "ok"
    assert result["as_of_date"] == "2026-08-26"
    assert result["source_path"].endswith("2026-08-26_account_snapshot.json")
    assert "history_count" not in result
    assert "history_path" not in result
    assert "history_end" not in result
    assert "drawdown_from_recent_peak" not in result


@pytest.mark.parametrize("stored_date", ["2026-08-26", "2026-08-28", "", None, 20260827, "missing"])
def test_page_rejects_wrong_snapshot_date_and_recovers_after_valid_retry(
    tmp_path, monkeypatch, stored_date: object
) -> None:
    history = tmp_path / "ai_trading/runtime/accounts/A/account_snapshot_history"
    history.mkdir(parents=True)
    snapshot_path = history / "2026-08-27_account_snapshot.json"
    payload = {
        "status": "ok", "as_of_date": stored_date, "cash": 90000,
        "current_portfolio_value": 100000, "positions": {},
    }
    if stored_date == "missing":
        payload.pop("as_of_date")
    snapshot_path.write_text(json.dumps(payload), encoding="utf-8")
    original = snapshot_path.read_bytes()
    monkeypatch.chdir(tmp_path)
    mock_st = _streamlit_mock()
    view = _research_view()
    view["selected_plan"] = {
        "trading_plan": {"orders": [{"symbol": "000001.SZ", "action_type": "sell", "quantity": 100}]}
    }
    with (
        patch("zui.pages.trading_plan_page.st", mock_st),
        patch("zui.pages.trading_plan_page._resolve_ai_trading_decision_research_view", return_value=view),
        patch("zui.pages.trading_plan_page._load_stock_name_map_for_ui", return_value={}),
        patch("zui.pages.trading_plan_page._style_action_order_rows", side_effect=lambda rows: rows),
    ):
        readout = _load_ai_account_readout(requested_as_of_date="2026-08-27")
        assert readout["status"] == "invalid"
        assert readout["rows"] == []
        assert "cash" not in readout
        TradingPlanPage()._render_ai_trading_decision_comparison({"date": "2026-08-26"})
        assert all(call.args[1] == "-" for call in mock_st.metric.call_args_list)
        assert any("账户快照格式无效" in str(call.args[0]) for call in mock_st.warning.call_args_list)
        assert any("预计执行日" in str(call.args[0]) for call in mock_st.markdown.call_args_list)
        assert snapshot_path.read_bytes() == original

        previous_stat = snapshot_path.stat()
        payload["as_of_date"] = "2026-08-27"
        replacement = snapshot_path.with_suffix(".json.tmp")
        replacement.write_text(json.dumps(payload), encoding="utf-8")
        replacement.replace(snapshot_path)
        os.utime(snapshot_path, ns=(previous_stat.st_atime_ns, previous_stat.st_mtime_ns + 1_000_000_000))
        repaired = snapshot_path.read_bytes()
        mock_st.reset_mock()
        TradingPlanPage()._render_ai_trading_decision_comparison({"date": "2026-08-26"})
        assert _load_ai_account_readout(requested_as_of_date="2026-08-27")["status"] == "ok"
        assert any(call.args[1] != "-" for call in mock_st.metric.call_args_list)
        assert snapshot_path.read_bytes() == repaired


def test_ai_account_readout_preserves_position_seat_owners(tmp_path, monkeypatch) -> None:
    root = tmp_path / "ai_trading" / "runtime" / "accounts" / "A"
    history = root / "account_snapshot_history"
    history.mkdir(parents=True)
    snapshot = {
        "status": "ok",
        "as_of_date": "2026-08-26",
        "current_portfolio_value": 100000,
        "cash": 90000,
        "positions": {
            "000001.SZ": {
                "shares": 200,
                "sellable_shares": 100,
                "cost_price": 10.0,
                "market_value": 2000,
                "seat_holdings": [
                    {"owner_trader": "stable"},
                    {"seat_id": "trend"},
                    {"owner_trader": "stable"},
                ],
            }
        },
    }
    (history / "2026-08-26_account_snapshot.json").write_text(
        json.dumps(snapshot),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    result = _load_ai_account_readout(requested_as_of_date="2026-08-26")

    assert result["status"] == "ok"
    rows = result["rows"]
    assert isinstance(rows, list)
    assert isinstance(rows[0], dict)
    assert rows[0]["owner_traders"] == ["stable", "trend"]
