from __future__ import annotations

import json
import os
from collections.abc import Mapping
from contextlib import nullcontext
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Protocol, TypeGuard, cast
from unittest.mock import patch

import pytest

from tests.ui.pages.trading_plan_page_test_helpers import (
    FakeSessionState,
    configure_generate_page_streamlit,
    prepare_generation_case,
    write_json,
    write_text,
)
from zui.pages.trading_plan_page import (
    TradingPlanPage,
    _build_distribution_plan_adjustment_readout,
    _build_distribution_t_track_formal_pre_review_readout,
    _build_executable_order_summary_rows,
    _build_final_plan_summary_rows,
    _build_formal_execution_empty_message,
    _build_formal_plan_status_for_as_of_date,
    _build_opening_overview_readout,
    _build_same_day_plan_file_row,
    _build_same_day_workflow_plan_compare_readout,
    _build_team_gate_weight_strategy_readout,
    _build_today_workflow_plan_status,
    _build_trader_weight_rows,
    _humanize_breadth_signal,
    _humanize_distribution_usage_boundary,
    _humanize_market_environment_label,
    _humanize_raw_layer_account_mode,
    _humanize_sector_resonance,
    _humanize_sector_state_code,
    _load_account_snapshot_summary_readout,
    _load_current_holdings_readout,
    _load_current_rl_champion_promotion_times,
    _load_current_team_gate_snapshot,
    _load_fair25d_performance_from_report,
    _resolve_account_reset_epoch,
    _resolve_next_trading_day_for_display,
    _sort_rows_by_trader_type,
    _style_action_order_rows,
    export_trading_plan_as_csv,
)
from zui.pages.trading_plan_page_modules import trading_plan_page_workflow_readouts as workflow_readouts


@pytest.mark.parametrize(
    ("trading_plan", "expected"),
    [
        (
            {
                "source": "ai_trading_decision_target_converter_v1",
                "total_value": 80671.0,
                "orders": [{"value": 18720.0}, {"value": 11358.0}],
            },
            30078.0,
        ),
        (
            {"source": "signal_converter", "total_value": 80671.0, "orders": [{"value": 1.0}]},
            80671.0,
        ),
        (
            {"source": "ai_trading_decision_target_converter_v1", "total_value": 0.0, "orders": []},
            0.0,
        ),
    ],
)
def test_plan_order_total_uses_a_order_rows_and_preserves_formal_semantics(
    trading_plan: dict[str, object], expected: float
) -> None:
    assert workflow_readouts.resolve_plan_total_order_value(trading_plan) == pytest.approx(expected)


@pytest.mark.parametrize(
    ("epoch", "expected"),
    [
        ({}, (False, None)),
        ({"epoch_id": "epoch-a", "reset_at": "2026-08-13", "initial_capital": 0.0}, (False, None)),
        (
            {"epoch_id": "epoch-a", "reset_at": "2026-08-13", "initial_capital": 200000.0},
            (True, 200000.0),
        ),
    ],
)
def test_resolve_account_reset_epoch_fails_closed(epoch: dict[str, object], expected: tuple[bool, float | None]) -> None:
    assert _resolve_account_reset_epoch(epoch) == expected


def test_formal_execution_empty_message_distinguishes_pending_plan_from_no_fill() -> None:
    assert (
        _build_formal_execution_empty_message(
            execution_day="2026-08-13",
            snapshot_day="2026-08-12",
            order_count=2,
        )
        == "当前账本读取到2026年08月12日，预计执行日的成交结果待账本确认。"
    )
    assert (
        _build_formal_execution_empty_message(
            execution_day="2026-08-12",
            snapshot_day="2026-08-12",
            order_count=2,
        )
        == "2026-08-12没有正式成交。"
    )


class _TradingPlanPageMarketEnvCache(Protocol):
    _market_env_judge: object


def _is_json_object(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict) and all(isinstance(key, str) for key in value)


def _json_object(parent: Mapping[str, object], key: str) -> dict[str, object]:
    value = parent[key]
    assert _is_json_object(value)
    return value


def _json_rows(parent: Mapping[str, object], key: str) -> list[dict[str, object]]:
    value = parent[key]
    assert isinstance(value, list) and all(_is_json_object(item) for item in value)
    return value


def _json_string(parent: Mapping[str, object], key: str) -> str:
    value = parent[key]
    assert isinstance(value, str)
    return value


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
    assert rows[0]["Trader"] == "stable"
    assert rows[0]["rank"] == 1
    assert rows[0]["symbol"] == "000001.SZ"
    assert rows[0]["股票名称"] == "平安银行"
    assert rows[-1]["rank"] == 20


def test_trading_plan_page_trader_top3_candidates_summary_reads_same_day_snapshot() -> None:
    page = TradingPlanPage()
    snapshot = {
        "as_of_date": "2026-06-26",
        "stock_selection_by_trader": {
            "stable": {
                "selected_symbols": ["000001.SZ", "000002.SZ", "000003.SZ"],
                "scores": [0.91, 0.82, 0.73],
            },
            "trend": {
                "selected_symbols": ["300001.SZ", "300002.SZ", "300003.SZ"],
                "scores": [0.88, 0.77, 0.66],
            },
            "opportunistic": {
                "selected_symbols": ["600001.SH", "600002.SH", "600003.SH"],
                "scores": [0.95, 0.75, 0.55],
            },
            "explorer": {
                "selected_symbols": ["688001.SH", "688002.SH", "688003.SH"],
                "scores": [0.93, 0.72, 0.51],
            },
        },
    }

    with (
        patch("zui.pages.trading_plan_page.st") as mock_st,
        patch("zui.pages.trading_plan_page._load_stock_selection_snapshot_for_date", return_value=snapshot),
        patch("zui.pages.trading_plan_page._load_stock_name_map_for_ui", return_value={"000001.SZ": "平安银行"}),
    ):
        mock_st.columns.side_effect = lambda n: [nullcontext() for _ in range(n)]
        page._render_trader_top3_candidates_summary(as_of_date="2026-06-26")

    assert mock_st.dataframe.call_count == 4


def test_trading_plan_page_availability_probe_does_not_import_generator() -> None:
    """UI availability probe must not touch the plan-generation function."""

    page = TradingPlanPage()

    with patch("zui.pages.trading_plan_page.importlib.util.find_spec", return_value=object()) as mock_find:
        assert page._check_services_availability() is True

    mock_find.assert_called_once_with("zservices.trading.trading_plan_generation_service")


def test_trading_plan_page_user_facing_boundary_copy_is_human_readable() -> None:
    assert _humanize_distribution_usage_boundary("research_only") == "只做研究对照（research_only）"
    assert _humanize_distribution_usage_boundary("formal_candidate") == "手动候选入口（formal_candidate，仍需复核）"
    assert _humanize_distribution_usage_boundary("formal_active") == "正式入口（formal_active，仍需签出与执行端检查）"


def test_trading_plan_page_raw_layer_account_mode_is_explained() -> None:
    assert _humanize_raw_layer_account_mode("shared_virtual_account_same_total_asset") == "共享100000对照视角"
    assert _humanize_raw_layer_account_mode("") == "N/A"


def test_trading_plan_page_market_summary_copy_is_human_readable() -> None:
    assert _humanize_market_environment_label("未知", status="success") == "已生成（标签缺失）"
    assert _humanize_breadth_signal("YELLOW") == "YELLOW（2个来源偏强，1个来源分歧）"
    assert _humanize_sector_resonance(0.3) == "0.30（偏弱）"
    assert _humanize_sector_state_code("retired") == "retired（旧状态码已退役，不再作为主读法）"


def test_trading_plan_page_workflow_history_does_not_repeat_current_summaries() -> None:
    page = TradingPlanPage()

    with (
        patch("zui.pages.trading_plan_page.st"),
        patch.object(page, "_load_workflow_plans_index", return_value=[]),
        patch.object(page, "_render_trade_gate_pre_execution_summary") as mock_gate,
        patch.object(page, "_render_latest_stock_selection_summary") as mock_selection,
    ):
        page._render_workflow_history_section()

    assert not mock_gate.called
    assert not mock_selection.called


def test_trading_plan_page_workflow_history_loads_full_detail_with_basic_info(
    tmp_path: Path,
    monkeypatch,
) -> None:
    plan_dir = tmp_path / "reports" / "trader_plans" / "2026-07-06"
    plan_dir.mkdir(parents=True)
    write_json(
        plan_dir / "trading_plan_final.json",
        {
            "date": "2026-07-06",
            "generated_at": "2026-07-06T17:30:00+08:00",
            "trading_plan": {"orders": []},
        },
    )

    page = TradingPlanPage()
    monkeypatch.setattr(page, "_workflow_plan_root", lambda: tmp_path / "reports" / "trader_plans")
    monkeypatch.setattr(page, "_workflow_history_cutoff_date", lambda: date(2026, 1, 1))

    with (
        patch("zui.pages.trading_plan_page.st") as mock_st,
        patch.object(page, "_load_workflow_plan", wraps=page._load_workflow_plan) as mock_load,
    ):
        mock_st.columns.side_effect = lambda spec: [nullcontext() for _ in range(spec if isinstance(spec, int) else len(spec))]
        mock_st.session_state = FakeSessionState()
        mock_st.selectbox.side_effect = ["2026-07-06", "trading_plan_final.json"]
        mock_st.checkbox.return_value = False
        page._render_workflow_history_section()

    metric_calls = [tuple(call.args) for call in mock_st.metric.call_args_list]
    assert ("计划日期", "2026-07-06") in metric_calls
    assert ("计划文件", "trading_plan_final.json｜final｜当前正式计划") in metric_calls
    mock_load.assert_called_once()
    assert not any("加载完整计划详情" in str(call.args[0]) for call in mock_st.checkbox.call_args_list)


def test_trading_plan_page_workflow_plan_loader_uses_file_stat_cache(tmp_path: Path) -> None:
    plan_path = tmp_path / "reports" / "trader_plans" / "2026-07-06" / "trading_plan_final.json"
    plan_path.parent.mkdir(parents=True)
    write_json(plan_path, {"date": "2026-07-06", "trading_plan": {"orders": []}})

    page = TradingPlanPage()
    first = page._load_workflow_plan({"path": str(plan_path)})
    with patch("zui.pages.trading_plan_page.json.loads", wraps=json.loads) as mock_json_loads:
        second = page._load_workflow_plan({"path": str(plan_path)})

    assert first == second
    mock_json_loads.assert_not_called()


def test_sort_rows_by_trader_type_uses_formal_trader_order() -> None:
    rows: list[dict[str, object]] = [
        {"symbol": "000001.SZ", "owner_trader": "explorer"},
        {"symbol": "000002.SZ", "owner_trader": "trend"},
        {"symbol": "000003.SZ", "owner_trader": "stable"},
        {"symbol": "000004.SZ", "owner_trader": "opportunistic"},
        {"symbol": "000005.SZ", "owner_trader": "unknown"},
    ]

    sorted_rows = _sort_rows_by_trader_type(rows)

    assert [row["owner_trader"] for row in sorted_rows] == [
        "stable",
        "trend",
        "opportunistic",
        "explorer",
        "unknown",
    ]


def test_style_action_order_rows_keeps_buy_sell_rows_for_colored_display() -> None:
    styled = _style_action_order_rows(
        [
            {"动作": "买入", "股票": "000001.SZ"},
            {"动作": "卖出", "股票": "000002.SZ"},
        ]
    )

    rendered_data = getattr(styled, "data", None)
    assert rendered_data is not None
    assert list(rendered_data["动作"]) == ["买入", "卖出"]


def test_style_action_order_rows_accepts_planned_action_column() -> None:
    styled = _style_action_order_rows(
        [
            {"计划动作": "买入", "股票": "000001.SZ"},
            {"计划动作": "卖出", "股票": "000002.SZ"},
        ]
    )

    rendered_data = getattr(styled, "data", None)
    assert rendered_data is not None
    assert list(rendered_data["计划动作"]) == ["买入", "卖出"]


def test_current_holdings_vs_plan_labels_orders_as_formal_simulation_instructions() -> None:
    page = TradingPlanPage()
    holdings = {
        "status": "ok",
        "row_count": 1,
        "rows": [
            {
                "symbol": "300124.SZ",
                "name": "汇川技术",
                "shares": 400,
                "sellable_shares": 400,
                "owner_trader": "stable",
                "avg_cost": 66.8,
            }
        ],
        "source_path": "runtime_data/accounting/account_snapshot_last.json",
    }
    order_rows = [
        {
            "action": "卖出",
            "symbol": "300124.SZ",
            "name": "汇川技术",
            "quantity": 400,
            "value": 25280.0,
            "owner_trader": "stable",
            "confidence_level_short": "低",
            "confidence_level_label": "低置信度",
            "confidence_text": "0.438",
            "confidence_raw": 0.4381613956,
            "confidence_raw_status": "present",
            "confidence_source": "confidence",
            "signal_strength": 0.4381613956,
            "policy_entry_score": 1.0,
            "team_score": 0.25,
            "source_traders": ["opportunistic"],
            "supporting_traders": [],
            "target_position": 0.1406258933,
            "override_reason": "trading_policy_target_gross_exposure_cap",
            "market_regime_position_bucket_4_state": "extreme_risk",
            "risk_prompts": [
                "低置信度且无交叉席位支持：属于探索型信号，不宜直接理解为高确定性机会。",
                "当前市场风险较高，仓位上限收紧；该仓位不代表信号具有高确定性。",
            ],
        }
    ]

    with (
        patch("zui.pages.trading_plan_page.st") as mock_st,
        patch("zui.pages.trading_plan_page._load_current_holdings_readout", return_value=holdings),
        patch(
            "zui.pages.trading_plan_page._load_current_epoch_formal_fills_readout",
            return_value={"status": "ok", "execution_date": "2026-07-08", "rows": []},
        ),
        patch("zui.pages.trading_plan_page._build_executable_order_summary_rows", return_value=order_rows),
        patch.object(page, "_render_team_gate_weight_strategy") as mock_weights,
    ):
        mock_st.columns.side_effect = lambda spec: [nullcontext() for _ in range(spec if isinstance(spec, int) else len(spec))]
        page._render_current_holdings_vs_plan_section({"date": "2026-07-08", "display_date": "2026-07-09"})

    assert any("计划订单（预计执行日） 2026年07月09日" in str(call.args[0]) for call in mock_st.markdown.call_args_list)
    captions = [str(call.args[0]) for call in mock_st.caption.call_args_list]
    order_caption = next(caption for caption in captions if "正式模拟交易指令" in caption)
    assert "实际成交以对应执行日的正式账户账本为准" in order_caption
    assert "盘后补生成的计划用于账务恢复" in order_caption
    assert "将" not in order_caption
    assert any("当前账本读取到2026年07月08日，预计执行日的成交结果待账本确认" in caption for caption in captions)
    rendered = next(call.args[0] for call in mock_st.dataframe.call_args_list if "计划动作" in list(getattr(getattr(call.args[0], "data", call.args[0]), "columns", [])))
    rendered_data = getattr(rendered, "data", rendered)
    assert "计划动作" in list(rendered_data.columns)
    assert "信号置信度" in list(rendered_data.columns)
    assert "置信度数值" in list(rendered_data.columns)
    assert any("不代表收益概率" in str(call.args[0]) for call in mock_st.caption.call_args_list)
    warnings = [str(call.args[0]) for call in mock_st.warning.call_args_list]
    assert any("低置信度且无交叉席位支持" in text for text in warnings)
    assert any("当前市场风险较高" in text for text in warnings)
    detail_rows = next(call.args[0] for call in mock_st.dataframe.call_args_list if isinstance(call.args[0], list) and call.args[0] and "原始 confidence" in call.args[0][0])
    assert detail_rows[0]["信号置信度"] == "低置信度"
    assert detail_rows[0]["策略入口分数"] == "1.000"
    assert detail_rows[0]["团队分数"] == "0.250"
    assert detail_rows[0]["目标仓位"] == "14.06%"
    assert detail_rows[0]["市场风险桶"] == "极端风险（extreme_risk）"
    assert detail_rows[0]["仓位调整原因"] == "账户总仓位超过正式上限后，系统按总暴露硬上限裁剪了目标仓位"
    mock_weights.assert_not_called()


def test_load_current_holdings_readout_reads_snapshot_rows_and_mtime(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    snap = tmp_path / "runtime_data" / "accounting" / "account_snapshot_last.json"
    snap.parent.mkdir(parents=True, exist_ok=True)
    write_json(
        snap,
        {
            "as_of_date": "2026-05-28",
            "status": "ok",
            "cash": 59214.26,
            "current_portfolio_value": 100050.26,
            "positions": {
                "601991.SH": {
                    "shares": 3400.0,
                    "seat_holdings": [
                        {
                            "owner_trader": "stable",
                            "shares_total": 3400.0,
                            "sellable_shares": 3400.0,
                            "avg_cost": 7.0014,
                        }
                    ],
                }
            },
        },
    )
    monkeypatch.setattr(
        "zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts._load_validated_formal_snapshot",
        lambda: (json.loads(snap.read_text(encoding="utf-8")), ""),
    )

    out = _load_current_holdings_readout()

    assert out["status"] == "ok"
    assert out["as_of_date"] == "2026-05-28"
    assert out["row_count"] == 1
    assert out["updated_at"] != "更新时间缺失"
    rows = _json_rows(out, "rows")
    assert rows[0]["symbol"] == "601991.SH"
    assert rows[0]["owner_traders"] == ["stable"]
    assert rows[0]["owner_traders_text"] == "stable"


def test_load_account_snapshot_summary_readout_ignores_paper_evidence(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    snap = tmp_path / "runtime_data" / "accounting" / "account_snapshot_last.json"
    snap.parent.mkdir(parents=True, exist_ok=True)
    write_json(
        snap,
        {
            "as_of_date": "2026-06-04",
            "status": "ok",
            "cash": 0.0,
            "current_portfolio_value": 0.0,
            "positions": {},
            "evidence": {
                "paper_trading_status": "partial_data",
                "paper_window_end": "2026-06-03",
                "seat_holdings_symbols": ["000938.SZ", "600089.SH"],
            },
        },
    )
    monkeypatch.setattr(
        "zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts._load_validated_formal_snapshot",
        lambda: (json.loads(snap.read_text(encoding="utf-8")), ""),
    )

    out = _load_account_snapshot_summary_readout()

    assert out["status"] == "ok"
    assert out["position_count"] == 0
    assert out["holding_value"] == 0.0
    assert "paper_trading_status" not in out
    assert "paper_window_end" not in out
    assert "has_zero_asset_anomaly" not in out
    assert "anomaly_message" not in out


def test_build_final_plan_summary_rows_prefers_orders_and_signal_targets() -> None:
    rows = _build_final_plan_summary_rows(
        {
            "signals": [
                {"symbol": "601991.SH", "target_position": 0.25, "owner_trader": "stable"},
                {"symbol": "688981.SH", "target_position": 0.0, "owner_trader": "explorer"},
                {
                    "symbol": "300750.SZ",
                    "current_position": 0.0,
                    "target_position": 0.3,
                    "owner_trader": "stable",
                },
            ],
            "trading_plan": {
                "orders": [
                    {"symbol": "601991.SH", "action": "REDUCE", "value": 12000.0, "owner_trader": "stable"},
                    {"symbol": "600000.SH", "action": "NEW", "value": 8000.0, "owner_trader": "trend"},
                ]
            },
        }
    )

    keyed = {str(row["symbol"]): row for row in rows}
    assert keyed["601991.SH"]["action"] == "减仓"
    assert keyed["601991.SH"]["target_position"] == 0.25
    assert keyed["600000.SH"]["action"] == "新建仓"
    assert keyed["688981.SH"]["action"] == "观察"
    assert keyed["300750.SZ"]["action"] == "候选买入（未进最终订单）"


def test_build_final_plan_summary_rows_keeps_stock_name_column() -> None:
    rows = _build_final_plan_summary_rows(
        {
            "signals": [{"symbol": "601991.SH", "target_position": 0.25, "owner_trader": "stable"}],
            "trading_plan": {"orders": []},
        }
    )

    assert "name" in rows[0]
    assert "quantity" in rows[0]


def test_build_executable_order_summary_rows_excludes_signal_only_candidates() -> None:
    full_plan = {
        "signals": [
            {
                "symbol": "300274.SZ",
                "target_position": 0.3,
                "owner_trader": "stable",
                "confidence": 0.70,
            },
            {
                "symbol": "300750.SZ",
                "current_position": 0.0,
                "target_position": 0.3,
                "owner_trader": "stable",
            },
            {"symbol": "600031.SH", "target_position": 0.3, "owner_trader": "stable"},
        ],
        "trading_plan": {
            "orders": [
                {"symbol": "300274.SZ", "action": "buy", "quantity": 100, "value": 16346.0},
                {"symbol": "600031.SH", "action": "buy", "quantity": 1500, "value": 28425.0},
            ],
        },
    }
    before = json.loads(json.dumps(full_plan))
    rows = _build_executable_order_summary_rows(full_plan)

    keyed = {str(row["symbol"]): row for row in rows}
    assert full_plan == before
    assert set(keyed) == {"300274.SZ", "600031.SH"}
    assert keyed["300274.SZ"]["action"] == "买入"
    assert keyed["600031.SH"]["quantity"] == 1500
    assert keyed["300274.SZ"]["target_position"] == 0.3
    assert keyed["300274.SZ"]["confidence_level"] == "high"
    assert keyed["600031.SH"]["confidence_level"] == "unknown"


def test_executable_order_summary_matches_signal_by_symbol_and_seat() -> None:
    full_plan = {
        "signals": [
            {"symbol": "600111.SH", "owner_trader": "stable", "confidence": 0.9, "target_position": 0.0},
            {"symbol": "600111.SH", "owner_trader": "trend", "confidence": 0.4, "target_position": 0.1},
        ],
        "trading_plan": {
            "orders": [
                {"symbol": "600111.SH", "action": "sell", "owner_trader": seat, "quantity": 100}
                for seat in ("stable", "trend", "explorer")
            ]
        },
    }

    rows = {row["owner_trader"]: row for row in _build_executable_order_summary_rows(full_plan)}

    assert rows["stable"]["confidence_text"] == "0.900"
    assert rows["stable"]["target_position"] == 0.0
    assert rows["trend"]["confidence_text"] == "0.400"
    assert rows["trend"]["target_position"] == 0.1
    assert rows["explorer"]["confidence_level"] == "unknown"
    assert rows["explorer"]["target_position"] is None


def test_executable_order_summary_uses_signal_confidence_not_policy_entry_score() -> None:
    full_plan = {
        "signals": [
            {
                "symbol": "000009.SZ",
                "confidence": 0.4381613956,
                "signal_strength": 0.4381613956,
                "policy_entry_score": 1.0,
                "team_score": 0.25,
                "owner_trader": "opportunistic",
                "source_traders": ["opportunistic"],
                "supporting_traders": [],
                "target_position": 0.1406258933,
                "override_reason": "trading_policy_target_gross_exposure_cap",
                "market_regime_position_bucket_4_state": "extreme_risk",
            }
        ],
        "trading_plan": {
            "orders": [
                {
                    "symbol": "000009.SZ",
                    "action": "buy",
                    "quantity": 1700,
                    "value": 14042.0,
                    "owner_trader": "opportunistic",
                }
            ]
        },
    }
    before = json.loads(json.dumps(full_plan))

    row = _build_executable_order_summary_rows(full_plan)[0]

    assert full_plan == before
    assert row["confidence_level"] == "low"
    assert row["confidence_level_label"] == "低置信度"
    assert row["confidence_text"] == "0.438"
    assert row["policy_entry_score"] == 1.0
    assert row["team_score"] == 0.25
    assert row["supporting_traders"] == []
    assert len(row["risk_prompts"]) == 2


def test_build_team_gate_weight_strategy_readout_exposes_fixed_equal_seat() -> None:
    with patch("zui.pages.trading_plan_page._load_current_team_gate_snapshot", return_value={}):
        out = _build_team_gate_weight_strategy_readout(
            {
                "diagnostics": {
                    "team_gate": {
                        "weights_by_trader": {
                            "stable": 0.25,
                            "trend": 0.25,
                            "opportunistic": 0.25,
                            "explorer": 0.25,
                        },
                        "weights_source_mode": "production_equal_seat",
                    },
                    "arbitration_weights": {"reason": "fixed_equal_seat_budget"},
                }
            }
        )

    assert out["available"] is True
    assert out["mode_label"] == "正式四席等权"
    assert out["regularized"] is False
    assert out["original_top"] == ""
    rows = {str(row["Trader"]): row for row in _json_rows(out, "rows")}
    assert rows["稳健席位"]["权重"] == "25.0%"
    assert rows["趋势席位"]["权重"] == "25.0%"
    assert rows["机会席位"]["权重"] == "25.0%"
    assert rows["探索席位"]["权重"] == "25.0%"


def test_build_team_gate_weight_strategy_readout_flags_retired_plan_weight_semantics() -> None:
    latest_snapshot = {
        "weights": {
            "stable": 0.2472307356,
            "trend": 0.1803574031,
            "opportunistic": 0.2603515077,
            "explorer": 0.3120603536,
        },
        "rows": [
            {"Trader": "稳健席位", "权重": "24.7%", "原始值": 0.247231},
            {"Trader": "趋势席位", "权重": "18.0%", "原始值": 0.180357},
            {"Trader": "机会席位", "权重": "26.0%", "原始值": 0.260352},
            {"Trader": "探索席位", "权重": "31.2%", "原始值": 0.31206},
        ],
        "generated_at": "2026-07-07T07:35:56Z",
        "window_end": "2026-07-03",
        "evidence_source": "research_current_incumbents_fair25d",
    }

    with patch("zui.pages.trading_plan_page._load_current_team_gate_snapshot", return_value=latest_snapshot):
        out = _build_team_gate_weight_strategy_readout(
            {
                "plan_metadata": {"generated_at": "2026-07-07T06:36:21+00:00"},
                "diagnostics": {
                    "team_gate": {
                        "weights_by_trader": {
                            "stable": 0.8600450037,
                            "trend": 0.0280287933,
                            "opportunistic": 0.0559631015,
                            "explorer": 0.0559631015,
                        },
                        "weights_source_mode": "offline_eval_applied",
                    },
                    "arbitration_weights": {"reason": "offline_eval_quality_insufficient"},
                },
            }
        )

    assert out["available"] is True
    assert out["uses_retired_weight_semantics"] is True
    assert out["plan_generated_at"] == "2026-07-07T06:36:21+00:00"
    plan_rows = {str(row["Trader"]): row for row in _json_rows(out, "plan_rows")}
    latest_rows = {str(row["Trader"]): row for row in _json_rows(out, "research_rows")}
    assert plan_rows["稳健席位"]["权重"] == "86.0%"
    assert latest_rows["稳健席位"]["权重"] == "24.7%"
    latest = _json_object(out, "latest")
    assert latest["evidence_source"] == "research_current_incumbents_fair25d"


def test_build_team_gate_weight_strategy_readout_uses_top_level_generated_at() -> None:
    with patch("zui.pages.trading_plan_page._load_current_team_gate_snapshot", return_value={}):
        out = _build_team_gate_weight_strategy_readout(
            {
                "generated_at": "2026-07-07T06:36:21+00:00",
                "diagnostics": {
                    "team_gate": {
                        "weights_by_trader": {
                            "stable": 0.25,
                            "trend": 0.25,
                            "opportunistic": 0.25,
                            "explorer": 0.25,
                        },
                        "weights_source_mode": "equal_weight_fallback",
                    },
                    "arbitration_weights": {"reason": "offline_eval_quality_insufficient"},
                },
            }
        )

    assert out["plan_generated_at"] == "2026-07-07T06:36:21+00:00"


def test_load_current_team_gate_snapshot_adds_fair25d_performance(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    report_path = tmp_path / "runtime_data" / "trading_plan_offline_eval_history" / "fair25d.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    write_json(
        report_path,
        {
            "generated_at": "2026-07-06T08:03:21+00:00",
            "window_end": "2026-07-03",
            "results": {
                "stable__25": {
                    "window_start": "2026-05-29",
                    "window_end": "2026-07-03",
                    "candidate": {
                        "metrics": {
                            "total_return": 0.084861648,
                            "max_drawdown": -0.071412605,
                            "win_rate": 0.541666667,
                            "trade_count": 117,
                        }
                    },
                },
                "trend__25": {
                    "window_start": "2026-05-29",
                    "window_end": "2026-07-03",
                    "candidate": {
                        "metrics": {
                            "total_return": 0.0517884085,
                            "max_drawdown": -0.082125756,
                            "win_rate": 0.5,
                            "trade_count": 82,
                        }
                    },
                },
                "opportunistic__25": {
                    "window_start": "2026-05-29",
                    "window_end": "2026-07-03",
                    "candidate": {
                        "metrics": {
                            "total_return": 0.30836062,
                            "max_drawdown": -0.057481255,
                            "win_rate": 0.583333333,
                            "trade_count": 114,
                        }
                    },
                },
                "explorer__25": {
                    "window_start": "2026-05-29",
                    "window_end": "2026-07-03",
                    "candidate": {
                        "metrics": {
                            "total_return": 0.235640896,
                            "max_drawdown": -0.052830928,
                            "win_rate": 0.583333333,
                            "trade_count": 103,
                        }
                    },
                },
            },
        },
    )
    current_champion_fair25d = {
        "status": "ok",
        "window_start": "2026-06-22",
        "window_end": "2026-07-24",
        "generated_at": "2026-07-27T07:26:37Z",
        "evidence_source": "research_current_incumbents_fair25d",
        "by_trader": {
            "stable": {
                "total_return": 0.0107059072,
                "max_drawdown": -0.00475,
                "trade_count": 67,
                "days_with_valid_decision": 25,
            },
            "trend": {
                "total_return": 0.0353662656,
                "max_drawdown": -0.00524,
                "trade_count": 29,
                "days_with_valid_decision": 25,
            },
            "opportunistic": {
                "total_return": -0.0022244432,
                "max_drawdown": -0.01837,
                "trade_count": 97,
                "days_with_valid_decision": 25,
            },
            "explorer": {
                "effective_25d_evidence_status": "insufficient",
                "days_with_any_signal": 18,
                "days_with_valid_decision": 18,
            },
        },
    }
    with patch(
        "zui.pages.trading_plan_page._load_current_champion_fair25d_performance",
        return_value=current_champion_fair25d,
    ) as fair25d_loader:
        out = _load_current_team_gate_snapshot()

    fair25d_loader.assert_called_once_with(as_of_date="")

    fair25d = _json_object(out, "fair25d")
    assert fair25d["window_start"] == "2026-06-22"
    assert fair25d["window_end"] == "2026-07-24"
    assert fair25d["generated_at"] == "2026-07-27T07:26:37Z"
    rows = {str(row["Trader"]): row for row in _json_rows(out, "rows")}
    assert rows["稳健席位"]["RAW 25d收益"] == "1.1%"
    assert rows["趋势席位"]["RAW 25d收益"] == "3.5%"
    assert rows["机会席位"]["RAW 25d回撤"] == "-1.8%"
    assert rows["探索席位"]["RAW 25d收益"] == "证据不足（18/25有效决策日）"
    assert out["mode"] == "production_equal_seat"
    assert set(_json_object(out, "weights").values()) == {0.25}


def test_load_current_team_gate_snapshot_keeps_full_columns_when_current_fair25d_is_rejected(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    rejected = {
        "status": "rejected",
        "reason": "research_fair25d_current_incumbents_fingerprint_mismatch",
        "by_trader": {},
    }

    with patch(
        "zui.pages.trading_plan_page._load_current_champion_fair25d_performance",
        return_value=rejected,
    ):
        out = _load_current_team_gate_snapshot()

    rows = _json_rows(out, "rows")
    assert len(rows) == 4
    assert all(row["RAW 25d收益"] == "-" for row in rows)
    assert all(row["评估状态"] == "当前冠军已变化，等待fair25d重建" for row in rows)
    assert all(row["训练提醒"] == "证据不可用：暂不判断" for row in rows)


@pytest.mark.parametrize(
    ("schema_version", "accepted"),
    [
        ("current_fair25d_opportunity_boundary_bundle_v8", True),
        ("current_fair25d_opportunity_boundary_bundle_v7", False),
        ("", False),
    ],
)
def test_load_fair25d_performance_requires_current_buy_quantity_bundle(
    tmp_path: Path,
    monkeypatch,
    schema_version: str,
    accepted: bool,
) -> None:
    from zservices.preflight.candidate_opportunity_boundary_service import (
        current_fair25d_opportunity_boundary_bundle_path,
    )

    report_path = tmp_path / "offline_eval_reports" / "fair25d.json"
    write_json(
        report_path,
        {
            "window_end": "2026-07-31",
            "results": {
                "trend__25": {
                    "window_start": "2026-06-29",
                    "window_end": "2026-07-31",
                    "candidate": {
                        "metrics": {
                            "total_return": 0.01,
                            "max_drawdown": -0.01,
                            "trade_count": 10,
                        },
                        "execution_diagnostics": {"cash_utilization": {"avg_invested_ratio": 0.55}},
                    },
                    "effective_25d_evidence": {
                        "status": "ok",
                        "days_with_valid_decision": 25,
                        "avg_sum_target_position": 0.20,
                    },
                }
            },
        },
    )
    write_json(
        current_fair25d_opportunity_boundary_bundle_path(report_path),
        {
            "schema_version": schema_version,
            "status": "ready",
            "source": {"offline_eval_report_path": report_path.as_posix()},
            "window": {"execution_window_end": "2026-07-31"},
            "by_trader": {
                "trend": {
                    "status": "ready",
                    "mature_signal_days": 19,
                    "required_mature_signal_days": 15,
                    "holding_days": 10,
                    "selector_opportunity_boundary_total_return": 0.12,
                    "rl_reachable_opportunity_boundary_total_return": 0.06,
                    "projection_capture_rate": 0.5,
                }
            },
        },
    )

    monkeypatch.chdir(tmp_path)
    loaded = _load_fair25d_performance_from_report(report_path.relative_to(tmp_path).as_posix())

    trend = _json_object(_json_object(loaded, "by_trader"), "trend")
    assert trend["average_invested_ratio"] == 0.55
    if not accepted:
        assert trend["opportunity_boundary_status"] is None
        assert trend["selector_opportunity_boundary_total_return"] is None
        return
    assert trend["opportunity_boundary_status"] == "ready"
    assert trend["opportunity_boundary_mature_signal_days"] == 19
    assert trend["opportunity_boundary_required_mature_signal_days"] == 15
    assert trend["opportunity_boundary_holding_days"] == 10
    assert trend["selector_opportunity_boundary_total_return"] == 0.12


def test_trading_plan_page_renders_team_gate_weight_strategy_under_orders() -> None:
    page = TradingPlanPage()
    full_plan: dict[str, object] = {
        "diagnostics": {
            "team_gate": {
                "weights_by_trader": {
                    "stable": 0.25,
                    "trend": 0.25,
                    "opportunistic": 0.25,
                    "explorer": 0.25,
                },
                "weights_source_mode": "equal_weight_fallback",
            },
            "arbitration_weights": {"reason": "offline_eval_quality_insufficient"},
        }
    }

    with (
        patch("zui.pages.trading_plan_page.st") as mock_st,
        patch("zui.pages.trading_plan_page._load_current_team_gate_snapshot_cached", return_value={}),
    ):
        page._render_team_gate_weight_strategy(full_plan)

    assert any("四席当前冠军与 fair25d 研究表现" in str(call.args[0]) for call in mock_st.markdown.call_args_list)
    mock_st.dataframe.assert_called_once()
    rows = mock_st.dataframe.call_args.args[0]
    assert [row["Trader"] for row in rows] == ["稳健席位", "趋势席位", "机会席位", "探索席位"]
    assert {row["权重"] for row in rows} == {"25.0%"}


def test_fair25d_performance_uses_resolver_payload_without_reopening_report(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = {
        "window_end": "2026-07-31",
        "results": {
            "trend__25": {
                "window_start": "2026-06-29",
                "window_end": "2026-07-31",
                "candidate": {"metrics": {"total_return": 0.01}},
                "effective_25d_evidence": {"status": "ok", "days_with_valid_decision": 25},
            }
        },
    }
    report_reads: list[str] = []

    def _read_json(path: Path) -> dict[str, object] | None:
        normalized = path.as_posix()
        report_reads.append(normalized)
        if normalized.endswith("missing/current_fair25d.json"):
            raise AssertionError("resolver payload should be reused")
        return None

    monkeypatch.setattr("zui.pages.trading_plan_page._try_read_json_dict", _read_json)

    loaded = _load_fair25d_performance_from_report(
        "missing/current_fair25d.json",
        report_payload=payload,
    )

    assert loaded["status"] == "ok"
    assert loaded["by_trader"]["trend"]["total_return"] == 0.01
    assert all(not path.endswith("missing/current_fair25d.json") for path in report_reads)


def test_trading_plan_page_renders_latest_fair25d_evidence_status_without_fixed_return_alert() -> None:
    page = TradingPlanPage()
    full_plan: dict[str, object] = {
        "diagnostics": {
            "team_gate": {
                "weights_by_trader": {
                    "stable": 0.86,
                    "trend": 0.03,
                    "opportunistic": 0.03,
                    "explorer": 0.08,
                },
                "weights_source_mode": "offline_eval_applied",
            },
            "arbitration_weights": {"reason": "offline_eval_quality_insufficient"},
        }
    }
    latest_snapshot = {
        "weights": {
            "stable": 0.2472307356,
            "trend": 0.1803574031,
            "opportunistic": 0.2603515077,
            "explorer": 0.3120603536,
        },
        "rows": [
            {
                "Trader": "稳健席位",
                "权重": "24.7%",
                "原始值": 0.247231,
                "当前冠军晋级时间": "2026-06-30 12:00",
                "RAW 25d收益": "8.5%",
                "RAW 25d回撤": "-7.1%",
                "RAW 25d胜率": "56.0%",
                "RAW 25d交易数": 25,
                "评估状态": "证据有效",
            }
        ],
        "generated_at": "2026-07-07T07:35:56Z",
        "window_end": "2026-07-03",
        "evidence_source": "research_current_incumbents_fair25d",
        "fair25d": {
            "window_start": "2026-05-29",
            "window_end": "2026-07-03",
            "generated_at": "2026-07-06T08:03:21+00:00",
        },
    }

    with (
        patch("zui.pages.trading_plan_page.st") as mock_st,
        patch("zui.pages.trading_plan_page._load_current_team_gate_snapshot_cached", return_value=latest_snapshot),
    ):
        page._render_team_gate_weight_strategy(full_plan)

    assert any("最新公平窗口25d" in str(call.args[0]) for call in mock_st.caption.call_args_list)
    assert any("来源：研究链" in str(call.args[0]) for call in mock_st.caption.call_args_list)
    assert any("已退役的非等权字段" in str(call.args[0]) for call in mock_st.warning.call_args_list)
    assert not any("本计划内嵌权重与最新 SSOT 不一致" in str(call.args[0]) for call in mock_st.info.call_args_list)
    assert not any("训练提醒" in str(call.args[0]) for call in mock_st.markdown.call_args_list)
    assert mock_st.dataframe.call_count == 1
    rendered = mock_st.dataframe.call_args.args[0]
    rendered_data = getattr(rendered, "data", None)
    assert rendered_data is not None
    assert "评估状态" in list(rendered_data.columns)
    assert {
        "当前冠军晋级时间",
        "RAW 25d收益",
        "RAW 25d回撤",
        "RAW 25d胜率",
        "RAW 25d交易数",
    }.issubset(set(rendered_data.columns))
    assert "训练提醒" not in list(rendered_data.columns)


def test_trading_plan_page_does_not_guess_valid_decision_days_from_non_hold_activity() -> None:
    rows = _build_trader_weight_rows(
        {"explorer": 0.25},
        performance_by_trader={
            "explorer": {
                "effective_25d_evidence_status": "ok",
                "days_with_any_signal": 18,
                "total_return": 0.12,
            }
        },
    )

    explorer = next(row for row in rows if row["Trader"] == "探索席位")
    assert explorer["RAW 25d收益"] == "需重建（旧报告缺有效决策字段）"
    assert explorer["评估状态"] == "需重建（旧报告缺有效决策字段）"


def test_trader_weight_rows_do_not_use_hindsight_boundary_to_blame_selector() -> None:
    rows = _build_trader_weight_rows(
        {"trend": 0.25},
        performance_by_trader={
            "trend": {
                "effective_25d_evidence_status": "ok",
                "days_with_valid_decision": 25,
                "total_return": 0.01,
                "max_drawdown": -0.01,
                "benchmark_total_return": 0.10,
                "average_invested_ratio": 0.05,
                "opportunity_boundary_status": "ready",
                "opportunity_boundary_mature_signal_days": 20,
                "opportunity_boundary_required_mature_signal_days": 14,
                "opportunity_boundary_holding_days": 10,
                "selector_opportunity_boundary_total_return": 0.015,
                "selector_opportunity_boundary_average_invested_ratio": 0.20,
                "rl_reachable_opportunity_boundary_total_return": 0.012,
                "projection_capture_rate": 0.80,
                "rl_selected_fixed_hold_total_return": 0.01,
                "rl_selection_capture_rate": 0.83,
            }
        },
    )

    trend = next(row for row in rows if row["Trader"] == "趋势席位")
    assert trend["机会边界持有期"] == "H10"
    assert trend["选股可执行机会边界(风格期·5万)"] == "1.5%"
    assert trend["RL槽位可执行机会边界(风格期·5万)"] == "1.2%"
    assert trend["RL入选固定持有收益"] == "1.0%"
    assert trend["训练提醒"] == "继续观察：RAW不弱于敞口调整市场"


def test_trader_weight_rows_do_not_use_negative_fixed_hold_to_blame_rl() -> None:
    rows = _build_trader_weight_rows(
        {"opportunistic": 0.25},
        performance_by_trader={
            "opportunistic": {
                "effective_25d_evidence_status": "ok",
                "days_with_valid_decision": 25,
                "total_return": 0.008,
                "max_drawdown": -0.014,
                "benchmark_total_return": 0.01,
                "average_invested_ratio": 0.20,
                "opportunity_boundary_status": "ready",
                "opportunity_boundary_mature_signal_days": 19,
                "opportunity_boundary_required_mature_signal_days": 19,
                "opportunity_boundary_holding_days": 5,
                "selector_opportunity_boundary_total_return": 0.42,
                "selector_opportunity_boundary_average_invested_ratio": 0.57,
                "rl_reachable_opportunity_boundary_total_return": 0.20,
                "projection_capture_rate": 0.49,
                "rl_selected_fixed_hold_total_return": -0.07,
                "rl_selection_capture_rate": -0.35,
            }
        },
    )

    opportunistic = next(row for row in rows if row["Trader"] == "机会席位")
    assert opportunistic["RL入选固定持有收益"] == "-7.0%"
    assert opportunistic["训练提醒"] == "继续观察：RAW不弱于敞口调整市场"


def test_trader_weight_rows_request_layered_attribution_when_raw_lags_exposure_adjusted_market() -> None:
    rows = _build_trader_weight_rows(
        {"trend": 0.25},
        performance_by_trader={
            "trend": {
                "effective_25d_evidence_status": "ok",
                "days_with_valid_decision": 25,
                "total_return": -0.03,
                "max_drawdown": -0.05,
                "benchmark_total_return": -0.04,
                "average_invested_ratio": 0.50,
                "opportunity_boundary_status": "ready",
                "opportunity_boundary_mature_signal_days": 14,
                "opportunity_boundary_required_mature_signal_days": 14,
                "opportunity_boundary_holding_days": 10,
                "selector_opportunity_boundary_total_return": 0.20,
                "rl_reachable_opportunity_boundary_total_return": 0.10,
                "projection_capture_rate": 0.50,
                "rl_selected_fixed_hold_total_return": 0.05,
            }
        },
    )

    trend = next(row for row in rows if row["Trader"] == "趋势席位")
    assert trend["训练提醒"] == "需要分层归因：RAW弱于敞口调整市场"


def test_current_rl_champion_promotion_times_use_source_manifest_before_migration_time(tmp_path: Path) -> None:
    source_manifest = tmp_path / "source_manifest.json"
    current_manifest = tmp_path / "current_manifest.json"
    registry_path = tmp_path / "registry.json"
    write_json(source_manifest, {"finished_at_utc": "2026-07-23T09:25:27Z"})
    write_json(current_manifest, {"finished_at_utc": "2026-07-30T06:55:19Z"})
    write_json(
        registry_path,
        {
            "incumbents": {
                "stable": {
                    "manifest_path": str(current_manifest),
                    "updated_at_utc": "2026-07-30T06:55:19Z",
                    "deterministic_observation_migration": {
                        "source_manifest_path": str(source_manifest),
                        "applied_at_utc": "2026-07-30T06:55:19Z",
                    },
                },
                "opportunistic": {
                    "manifest_path": str(current_manifest),
                    "updated_at_utc": "2026-07-30T06:55:19Z",
                },
            }
        },
    )

    promotion_times = _load_current_rl_champion_promotion_times(registry_path=registry_path)

    assert promotion_times["stable"] == "2026-07-23 17:25"
    assert promotion_times["opportunistic"] == "2026-07-30 14:55"
    assert promotion_times["trend"] == "-"


def test_trading_plan_page_group_orders_maps_buy_to_new() -> None:
    page = TradingPlanPage()
    grouped = page._group_orders_by_action([{"symbol": "000725.SZ", "action": "buy"}])
    assert len(grouped["NEW"]) == 1
    assert grouped["HOLD"] == []
    assert "SWAP" not in grouped


def test_export_trading_plan_as_csv_keeps_actionable_order_fields_only() -> None:
    csv_text = export_trading_plan_as_csv(
        {
            "trading_plan": {
                "orders": [
                    {
                        "symbol": "300274.SZ",
                        "action": "buy",
                        "quantity": 100,
                        "target_position": 0.3,
                        "position_change": 0.3,
                        "value": 16346.0,
                    }
                ]
            }
        }
    )

    assert "订单股数" in csv_text
    assert "订单目标仓位" not in csv_text
    assert "订单仓位变化" not in csv_text
    assert "300274.SZ,buy,100,16346.00" in csv_text


def test_resolve_next_trading_day_for_display_uses_calendar() -> None:
    class _StubCalendar:
        def get_trading_dates(self, start_date: str, end_date: str) -> list[str]:  # noqa: ANN001
            assert start_date == "2026-05-29"
            assert end_date == "2026-06-11"
            return ["2026-05-29", "2026-06-01"]

    with patch("zservices.trading.calendar_service.get_calendar_service", return_value=_StubCalendar()):
        assert _resolve_next_trading_day_for_display("2026-05-28") == "2026-05-29"


def test_build_view_plan_from_raw_plan_sets_display_date_from_next_trading_day() -> None:
    raw_plan: dict[str, object] = {
        "plan_metadata": {"as_of_date": "2026-05-28"},
        "generated_at": "2026-05-30T19:41:14+00:00",
        "trading_plan": {"orders": []},
        "signals": [],
        "diagnostics": {},
    }

    with (
        patch("zui.pages.trading_plan_page._load_review_memory_snapshot", return_value={}),
        patch("zui.pages.trading_plan_page._load_strategy_quality_snapshot", return_value={}),
        patch("zui.pages.trading_plan_page._resolve_next_trading_day_for_display", return_value="2026-05-29"),
    ):
        from zui.pages.trading_plan_page import _build_view_plan_from_raw_plan

        view = _build_view_plan_from_raw_plan(
            as_of_date="2026-05-28",
            raw_plan=raw_plan,
            plan_path="reports/trader_plans/2026-05-28/trading_plan_final.json",
        )

    assert view["date"] == "2026-05-28"
    assert view["display_date"] == "2026-05-29"
    assert view["source_as_of_date"] == "2026-05-28"
    assert view["generated_at"] == "2026-05-30T19:41:14+00:00"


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
    cast(_TradingPlanPageMarketEnvCache, page)._market_env_judge = MarketEnvJudgeService()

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


def test_trading_plan_page_generate_submits_request_and_reads_plan(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Plan B: UI only writes inbox request; scheduler is the only executor."""

    plan_root, snapshot_path = prepare_generation_case(tmp_path)

    with patch("zui.pages.trading_plan_page.st") as mock_st:
        configure_generate_page_streamlit(mock_st)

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
                    monkeypatch.setattr(page, "_workflow_plan_root", lambda: plan_root)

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
                        assert "distribution_t_track_adjustment_enabled" not in payload

                        mock_render_plan.assert_called_once()


def test_trading_plan_page_generate_waits_for_current_formal_plan_instead_of_baseline_only(
    tmp_path: Path,
    monkeypatch,
) -> None:
    plan_root, snapshot_path = prepare_generation_case(tmp_path)
    day_dir = plan_root / "2026-01-07"
    final_path = day_dir / "trading_plan_final.json"
    if final_path.exists():
        final_path.unlink()
    (day_dir / "trading_plan_baseline.json").write_text(
        json.dumps({"trading_plan": {"status": "ok"}}, ensure_ascii=False),
        encoding="utf-8",
    )

    with patch("zui.pages.trading_plan_page.st") as mock_st:
        configure_generate_page_streamlit(mock_st)

        with patch(
            "zui.pages.trading_plan_page._load_latest_stock_selection_snapshot",
            return_value={"_snapshot_path": str(snapshot_path.as_posix())},
        ):
            with patch(
                "zservices.jobs.data_update_scheduler.task_request_inbox.submit_task_request",
                return_value={"request_id": "rid_test"},
            ):
                with patch(
                    "zservices.jobs.data_update_scheduler.task_request_inbox.try_read_task_request_receipt",
                    return_value={
                        "status": "accepted",
                        "resolved": {"plan_generation": {"mode": "generate_if_missing"}},
                    },
                ):
                    page = TradingPlanPage()
                    monkeypatch.setattr(page, "_workflow_plan_root", lambda: plan_root)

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

                        mock_render_plan.assert_not_called()
                        assert mock_st.info.called
                        info_msgs = [str(call.args[0]) for call in mock_st.info.call_args_list if call.args]
                        assert any("尚未发现落盘计划文件" in msg for msg in info_msgs)


def test_trading_plan_page_generate_can_submit_distribution_t_track_controls(
    tmp_path: Path,
    monkeypatch,
) -> None:
    plan_root, snapshot_path = prepare_generation_case(tmp_path)

    with patch("zui.pages.trading_plan_page.st") as mock_st:
        configure_generate_page_streamlit(
            mock_st,
            session_state=FakeSessionState(
                distribution_t_track_adjustment_enabled_ui=True,
                distribution_t_track_usage_boundary_ui="formal_candidate",
                distribution_t_track_refresh_trading_plan_brief_ui=True,
                distribution_t_track_refresh_daily_signals_ui=False,
            ),
        )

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
                    monkeypatch.setattr(page, "_workflow_plan_root", lambda: plan_root)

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

                        payload = mock_submit.call_args.kwargs.get("payload") or {}
                        assert payload.get("distribution_t_track_adjustment_enabled") is True
                        assert payload.get("distribution_t_track_usage_boundary") == "formal_candidate"
                        assert payload.get("distribution_t_track_refresh_trading_plan_brief") is True
                        assert payload.get("distribution_t_track_refresh_daily_signals") is False
                        mock_render_plan.assert_called_once()


def test_trading_plan_page_generate_can_submit_distribution_t_track_formal_active_signoff(
    tmp_path: Path,
    monkeypatch,
) -> None:
    plan_root, snapshot_path = prepare_generation_case(tmp_path)

    with patch("zui.pages.trading_plan_page.st") as mock_st:
        configure_generate_page_streamlit(
            mock_st,
            session_state=FakeSessionState(
                distribution_t_track_adjustment_enabled_ui=True,
                distribution_t_track_usage_boundary_ui="formal_active",
                distribution_t_track_formal_active_manual_signoff_approved_ui=True,
                distribution_t_track_refresh_trading_plan_brief_ui=False,
                distribution_t_track_refresh_daily_signals_ui=False,
            ),
        )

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
                    monkeypatch.setattr(page, "_workflow_plan_root", lambda: plan_root)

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

                        payload = mock_submit.call_args.kwargs.get("payload") or {}
                        assert payload.get("distribution_t_track_adjustment_enabled") is True
                        assert payload.get("distribution_t_track_usage_boundary") == "formal_active"
                        assert payload.get("distribution_t_track_formal_active_manual_signoff_approved") is True
                        mock_render_plan.assert_called_once()


def test_trading_plan_page_workflow_history_index_prioritizes_final_baseline_and_retired_sample_after_it(
    tmp_path: Path,
    monkeypatch,
) -> None:
    plan_root = tmp_path / "reports" / "trader_plans" / "2026-05-30"
    plan_root.mkdir(parents=True, exist_ok=True)
    for file_name in [
        "trading_plan_stable.json",
        "trading_plan_baseline_stable.json",
        "trading_plan_governed_final.json",
        "trading_plan_final.json",
        "trading_plan_default.json",
        "trading_plan_baseline.json",
    ]:
        write_text(plan_root / file_name, "{}")

    page = TradingPlanPage()
    monkeypatch.setattr(page, "_workflow_plan_root", lambda: tmp_path / "reports" / "trader_plans")

    out = page._load_workflow_plans_index()
    rows = [row for row in out if row.get("date") == "2026-05-30"]

    assert [row.get("file_name") for row in rows[:6]] == [
        "trading_plan_final.json",
        "trading_plan_baseline.json",
        "trading_plan_default.json",
        "trading_plan_governed_final.json",
        "trading_plan_baseline_stable.json",
        "trading_plan_stable.json",
    ]
    assert "当前正式计划" in str(rows[0].get("display_label") or "")
    assert "前夜基础计划" in str(rows[1].get("display_label") or "")
    assert "已退役" in str(rows[2].get("display_label") or "")


def test_build_same_day_plan_file_row_includes_order_count_in_history_label(tmp_path: Path) -> None:
    plan_path = tmp_path / "reports" / "trader_plans" / "2026-05-30" / "trading_plan_final.json"
    plan_path.parent.mkdir(parents=True, exist_ok=True)
    raw_plan: dict[str, object] = {
        "plan_metadata": {},
        "generated_at": "2026-05-30T09:00:00+08:00",
        "signals": [
            {"symbol": "600001.SH", "target_position": 0.3},
            {"symbol": "600002.SH", "target_position": 0.2},
        ],
        "trading_plan": {
            "orders": [{"symbol": "600001.SH"}, {"symbol": "600002.SH"}],
            "total_value": 50000.0,
        },
    }

    row = _build_same_day_plan_file_row(
        plan_date="2026-05-30",
        file_name="trading_plan_final.json",
        path=plan_path,
        raw_plan=raw_plan,
    )

    assert row["order_count"] == 2
    assert row["signal_count"] == 2
    assert row["generated_at"] == "2026-05-30T09:00:00+08:00"
    assert "正式订单2" in str(row.get("display_label_with_counts") or "")
    assert "信号2" in str(row.get("display_label_with_counts") or "")


def test_trading_plan_page_pending_research_sections_use_readonly_label_and_redirect_rl() -> None:
    page = TradingPlanPage()

    with patch("zui.pages.trading_plan_page.st") as mock_st:
        mock_st.columns.side_effect = lambda n: [nullcontext() for _ in range(n)]
        mock_st.expander.return_value = nullcontext()
        mock_st.caption.return_value = None
        mock_st.markdown.return_value = None
        mock_st.metric.return_value = None
        mock_st.write.return_value = None
        page._render_pending_research_sections(
            full_plan={"active_experience_warnings": [{"summary": "提醒", "scope": "team", "source_lane": "real", "hit_count": 1}]},
            stable_env_shadow={},
        )

    mock_st.expander.assert_called_once()
    assert mock_st.expander.call_args.args[0] == "复盘与影子提示（只读）"
    assert any("RL研究专项" in str(call.args[0]) for call in mock_st.caption.call_args_list)


def test_build_today_workflow_plan_status_does_not_fallback_to_previous_day(tmp_path: Path) -> None:
    yesterday_dir = tmp_path / "reports" / "trader_plans" / "2026-05-29"
    yesterday_dir.mkdir(parents=True, exist_ok=True)
    write_json(
        yesterday_dir / "trading_plan_default.json",
        {
            "plan_metadata": {"generated_at": "2026-05-29T17:30:00+08:00"},
        },
    )

    status = _build_today_workflow_plan_status(
        plan_root=tmp_path / "reports" / "trader_plans",
        today=date(2026, 5, 30),
    )

    assert status["date"] == "2026-05-30"
    assert status["today_dir_exists"] is False
    assert status["baseline_exists"] is False
    assert status["final_exists"] is False
    assert status["current_formal_plan_role"] == "missing"
    assert status["baseline_status_text"] == "今日基础计划未生成"
    assert status["final_status_text"] == "今日最终计划未生成"


def test_build_today_workflow_plan_status_does_not_treat_previous_default_only_as_t1_today_plan(tmp_path: Path) -> None:
    source_dir = tmp_path / "reports" / "trader_plans" / "2026-06-01"
    source_dir.mkdir(parents=True, exist_ok=True)
    write_json(
        source_dir / "trading_plan_default.json",
        {
            "plan_metadata": {"generated_at": "2026-05-30T17:30:00+08:00"},
        },
    )

    with patch(
        "zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts.resolve_next_trading_day_for_display",
        return_value="2026-06-02",
    ):
        status = _build_today_workflow_plan_status(
            plan_root=tmp_path / "reports" / "trader_plans",
            today=date(2026, 6, 2),
        )

    assert status["today_dir_exists"] is False
    assert status["baseline_exists"] is False
    assert status["current_formal_exists"] is False
    assert status["current_formal_plan_role"] == "missing"
    assert status["resolved_source_as_of_date"] == ""
    assert status["resolved_plan_dir_path"] == ""
    assert "今日正式计划缺失" in _json_string(status, "today_formal_plan_banner_text")


def test_build_today_workflow_plan_status_treats_previous_final_only_as_t1_today_plan(tmp_path: Path) -> None:
    source_dir = tmp_path / "reports" / "trader_plans" / "2026-06-01"
    source_dir.mkdir(parents=True, exist_ok=True)
    write_json(
        source_dir / "trading_plan_final.json",
        {
            "plan_metadata": {"generated_at": "2026-05-30T17:30:00+08:00"},
        },
    )

    with patch(
        "zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts.resolve_next_trading_day_for_display",
        return_value="2026-06-02",
    ):
        status = _build_today_workflow_plan_status(
            plan_root=tmp_path / "reports" / "trader_plans",
            today=date(2026, 6, 2),
        )

    assert status["today_dir_exists"] is False
    assert status["baseline_exists"] is True
    assert status["baseline_source_role"] == "final"
    assert status["final_exists"] is True
    assert status["current_formal_exists"] is True
    assert status["current_formal_plan_file"] == "trading_plan_final.json"
    assert status["current_formal_plan_role"] == "final"
    assert status["resolved_source_as_of_date"] == "2026-06-01"
    assert _json_string(status, "resolved_plan_dir_path").endswith("reports/trader_plans/2026-06-01")
    assert "T+1 正式计划" in _json_string(status, "today_formal_plan_banner_text")


def test_build_today_workflow_plan_status_does_not_treat_stale_previous_as_of_date_as_today_plan(tmp_path: Path) -> None:
    source_dir = tmp_path / "reports" / "trader_plans" / "2026-06-01"
    source_dir.mkdir(parents=True, exist_ok=True)
    write_json(
        source_dir / "trading_plan_default.json",
        {
            "plan_metadata": {"generated_at": "2026-05-30T17:30:00+08:00"},
        },
    )

    with patch(
        "zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts.resolve_next_trading_day_for_display",
        return_value="2026-06-02",
    ):
        status = _build_today_workflow_plan_status(
            plan_root=tmp_path / "reports" / "trader_plans",
            today=date(2026, 6, 3),
        )

    assert status["today_dir_exists"] is False
    assert status["baseline_exists"] is False
    assert status["final_exists"] is False
    assert status["current_formal_exists"] is False
    assert status["current_formal_plan_role"] == "missing"
    assert status["resolved_source_as_of_date"] == ""
    assert status["resolved_plan_dir_path"] == ""


def test_build_today_workflow_plan_status_detects_baseline_and_final_side_by_side(tmp_path: Path) -> None:
    source_dir = tmp_path / "reports" / "trader_plans" / "2026-06-02"
    source_dir.mkdir(parents=True, exist_ok=True)
    baseline_payload = {
        "plan_metadata": {"generated_at": "2026-05-30T17:30:00+08:00"},
        "signals": [{"symbol": "600000.SH", "target_position": 0.2}],
    }
    final_payload = {
        "plan_metadata": {"generated_at": "2026-05-30T09:00:00+08:00"},
        "signals": [],
    }
    raw_baseline = json.dumps(baseline_payload, ensure_ascii=False)
    write_text(source_dir / "trading_plan_baseline.json", raw_baseline)
    write_json(source_dir / "trading_plan_final.json", final_payload)

    status = _build_today_workflow_plan_status(
        plan_root=tmp_path / "reports" / "trader_plans",
        today=date(2026, 6, 2),
    )

    assert status["baseline_exists"] is True
    assert status["baseline_source_role"] == "baseline"
    assert status["final_exists"] is True
    assert status["current_formal_plan_role"] == "final"


def test_build_today_workflow_plan_status_marks_recovered_after_failed_daily_workflow(
    tmp_path: Path,
) -> None:
    plan_dir = tmp_path / "reports" / "trader_plans" / "2026-06-16"
    plan_dir.mkdir(parents=True, exist_ok=True)
    plan_path = plan_dir / "trading_plan_final.json"
    write_json(plan_path, {"plan_metadata": {"generated_at": "2026-06-16T21:10:00+08:00"}})
    recovered_mtime = datetime(2026, 6, 16, 13, 10, tzinfo=timezone.utc).timestamp()
    os.utime(plan_path, (recovered_mtime, recovered_mtime))
    history_dir = tmp_path / "data_cache" / "data_update_history"
    history_dir.mkdir(parents=True, exist_ok=True)
    write_json(
        history_dir / "daily_workflow_20260617_173000_trader_plan_export.json",
        {
            "task_id": "daily_workflow_20260617_173000_trader_plan_export",
            "task_type": "trader_plan_export",
            "status": "failed",
            "completed_at": "2026-06-16T20:35:00",
            "error_message": "account_config_missing",
            "metadata": {
                "as_of_date": "2026-06-16",
                "workflow_id": "daily_workflow_20260617_173000",
            },
        },
    )

    with patch("zservices.jobs.data_update_scheduler.defaults.resolve_history_dir", return_value=str(history_dir)):
        status = _build_today_workflow_plan_status(
            plan_root=tmp_path / "reports" / "trader_plans",
            today=date(2026, 6, 16),
        )

    assert status["current_formal_exists"] is True
    assert status["today_formal_plan_status_kind"] == "recovered_after_failed_daily_workflow"
    assert status["today_formal_plan_banner_level"] == "warning"
    assert status["latest_daily_workflow_trader_plan_export_status"] == "failed"
    assert "latest_trader_plan_export_status" not in status


def test_build_today_workflow_plan_status_marks_missing_when_no_formal_plan_even_if_history_exists(
    tmp_path: Path,
) -> None:
    history_dir = tmp_path / "data_cache" / "data_update_history"
    history_dir.mkdir(parents=True, exist_ok=True)
    write_json(
        history_dir / "daily_workflow_20260617_173000_trader_plan_export.json",
        {
            "task_id": "daily_workflow_20260617_173000_trader_plan_export",
            "task_type": "trader_plan_export",
            "status": "failed",
            "completed_at": "2026-06-17T17:35:00+08:00",
            "error_message": "account_config_missing",
            "metadata": {
                "as_of_date": "2026-06-17",
                "workflow_id": "daily_workflow_20260617_173000",
            },
        },
    )

    with patch("zservices.jobs.data_update_scheduler.defaults.resolve_history_dir", return_value=str(history_dir)):
        status = _build_today_workflow_plan_status(
            plan_root=tmp_path / "reports" / "trader_plans",
            today=date(2026, 6, 17),
        )

    assert status["current_formal_exists"] is False
    assert status["today_formal_plan_status_kind"] == "missing"
    assert status["today_formal_plan_banner_level"] == "error"


def test_formal_plan_history_status_skips_unrelated_task_json(tmp_path: Path) -> None:
    history_dir = tmp_path / "data_cache" / "data_update_history"
    history_dir.mkdir(parents=True)
    matching_path = history_dir / "daily_workflow_20260618_173000_trader_plan_export.json"
    write_json(
        matching_path,
        {
            "task_id": matching_path.stem,
            "task_type": "trader_plan_export",
            "status": "completed",
            "completed_at": "2026-06-18T18:00:00+08:00",
            "metadata": {
                "as_of_date": "2026-06-18",
                "workflow_id": "daily_workflow_20260618_173000",
            },
        },
    )
    for index in range(50):
        write_json(history_dir / f"unrelated_task_{index:03d}.json", {"task_type": "other"})

    original_reader = workflow_readouts._try_read_json_dict
    with (
        patch("zservices.jobs.data_update_scheduler.defaults.resolve_history_dir", return_value=str(history_dir)),
        patch.object(workflow_readouts, "_try_read_json_dict", wraps=original_reader) as mock_read,
    ):
        status = workflow_readouts._build_today_formal_plan_history_status(
            as_of_date="2026-06-18",
            formal_plan_path=None,
        )

    assert status["latest_daily_workflow_trader_plan_export_status"] == "completed"
    assert [call.args[0] for call in mock_read.call_args_list] == [matching_path]


def test_build_formal_plan_status_warns_when_account_inputs_are_stale(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    plan_dir = tmp_path / "reports" / "trader_plans" / "2026-07-06"
    plan_dir.mkdir(parents=True)
    write_json(
        plan_dir / "trading_plan_final.json",
        {
            "diagnostics": {
                "team_seat_budget": {
                    "inputs": {
                        "account_source": "ssot(runtime_data/accounting)",
                        "available_cash": 100763.2272,
                        "total_value": 189097.2272,
                    }
                }
            },
            "trading_plan": {"orders": []},
        },
    )
    account_dir = tmp_path / "runtime_data" / "accounting"
    account_dir.mkdir(parents=True)
    write_json(
        account_dir / "account_snapshot_last.json",
        {
            "cash": 53916.60192,
            "current_portfolio_value": 192369.60192,
        },
    )

    status = _build_formal_plan_status_for_as_of_date(
        plan_root=tmp_path / "reports" / "trader_plans",
        as_of_date="2026-07-06",
    )

    assert status["today_formal_plan_status_kind"] == "formal_exists_but_account_input_stale"
    assert status["today_formal_plan_banner_level"] == "warning"
    assert "账户输入已落后" in _json_string(status, "today_formal_plan_banner_text")
    freshness = _json_object(status, "formal_plan_account_input_freshness")
    assert freshness["status"] == "stale"
    assert freshness["mismatch_count"] == 1
    mismatches = _json_rows(freshness, "mismatches")
    cash_comparison = _json_object(freshness, "cash_comparison")
    assert mismatches[0]["field"] == "total_value"
    assert cash_comparison["status"] == "skipped_not_comparable"


def test_build_formal_plan_status_treats_post_snapshot_plan_as_fresh(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    plan_dir = tmp_path / "reports" / "trader_plans" / "2026-07-08"
    plan_dir.mkdir(parents=True)
    account_dir = tmp_path / "runtime_data" / "accounting"
    account_dir.mkdir(parents=True)
    account_path = account_dir / "account_snapshot_last.json"
    write_json(
        account_path,
        {
            "cash": 91777.18176,
            "current_portfolio_value": 188492.18176,
        },
    )
    generated_at = datetime.fromtimestamp(account_path.stat().st_mtime + 10, tz=timezone.utc).isoformat()
    write_json(
        plan_dir / "trading_plan_final.json",
        {
            "plan_metadata": {"generated_at": generated_at},
            "diagnostics": {
                "team_seat_budget": {
                    "inputs": {
                        "account_source": "ssot(runtime_data/accounting)",
                        "available_cash": 50778.46496,
                        "total_value": 188796.46496,
                    }
                }
            },
            "trading_plan": {"orders": []},
        },
    )

    status = _build_formal_plan_status_for_as_of_date(
        plan_root=tmp_path / "reports" / "trader_plans",
        as_of_date="2026-07-08",
    )

    assert status["today_formal_plan_status_kind"] == "ready"
    freshness = _json_object(status, "formal_plan_account_input_freshness")
    assert freshness["status"] == "fresh"
    assert freshness["comparison_basis"] == "plan_generated_after_account_snapshot_mtime"


def test_trading_plan_page_workflow_history_section_uses_warning_banner_for_recovered_today_plan() -> None:
    page = TradingPlanPage()

    with (
        patch("zui.pages.trading_plan_page.st") as mock_st,
        patch(
            "zui.pages.trading_plan_page._build_today_workflow_plan_status",
            return_value={
                "today_formal_plan_banner_text": "今日正式计划已存在，但当日日工作流的 Trader 计划导出步骤曾失败；当前文件由后补恢复生成，使用前应核对失败原因、恢复时间和任务历史。",
                "today_formal_plan_banner_level": "warning",
            },
        ),
        patch.object(page, "_load_workflow_plans_index", return_value=[]),
    ):
        page._render_workflow_history_section()

    mock_st.warning.assert_called_once()
    mock_st.error.assert_not_called()


def test_build_distribution_plan_adjustment_readout_handles_missing_payload() -> None:
    out = _build_distribution_plan_adjustment_readout(plan_date="2026-05-30", payload=None)

    assert out["available"] is False
    assert out["status_label"] == "未生成"


def test_build_distribution_plan_adjustment_readout_extracts_diff_summary() -> None:
    payload: dict[str, object] = {
        "as_of_date": "2026-05-30",
        "generated_at": "2026-05-30T09:01:00+08:00",
        "research_only": True,
        "formal_use_allowed": False,
        "_snapshot_path": "runtime_data/distribution_plan_adjustment_history/2026-05-30__demo.json",
        "plan_paths": {
            "baseline_plan_path": "reports/trader_plans/2026-05-30/trading_plan_baseline.json",
            "final_plan_path": "reports/trader_plans/2026-05-30/trading_plan_final.json",
            "adopted_formal_plan_path": "reports/trader_plans/2026-05-30/trading_plan_baseline.json",
        },
        "distribution_plan_adjustment": {
            "adjustment_status": "final_generated_research_only",
            "generated_at": "2026-05-30T09:01:00+08:00",
            "adjusted_symbols": ["688347.SH", "002407.SZ"],
            "blocked_symbols": ["002407.SZ"],
            "reason_summary": ["dragon_tiger_ready", "blocked_new_buy:1", "reduced_held:1"],
            "diff_summary": {
                "blocked_buy_rows": [{"symbol": "002407.SZ", "before_target_position": 0.3, "after_target_position": 0.0}],
                "reduced_held_rows": [{"symbol": "688347.SH", "before_target_position": 0.5, "after_target_position": 0.425}],
                "removed_order_symbols": ["002407.SZ"],
            },
        },
    }

    out = _build_distribution_plan_adjustment_readout(plan_date="2026-05-30", payload=payload)

    assert out["available"] is True
    assert out["status"] == "final_generated_research_only"
    assert out["status_label"] == "已生成 research-only 最终计划"
    assert out["adjusted_count"] == 2
    assert out["blocked_count"] == 1
    assert out["reduced_held_count"] == 1
    assert out["removed_order_count"] == 1
    assert _json_string(out, "final_plan_path").endswith("trading_plan_final.json")
    assert _json_string(out, "snapshot_path").endswith("2026-05-30__demo.json")


def test_build_distribution_plan_adjustment_readout_exposes_formal_candidate_boundary() -> None:
    payload: dict[str, object] = {
        "as_of_date": "2026-05-30",
        "generated_at": "2026-05-30T09:01:00+08:00",
        "research_only": False,
        "formal_use_allowed": False,
        "usage_boundary": "formal_candidate",
        "distribution_plan_adjustment": {
            "adjustment_status": "final_generated_research_only",
            "usage_boundary": "formal_candidate",
            "generated_at": "2026-05-30T09:01:00+08:00",
            "adjusted_symbols": ["688347.SH"],
            "blocked_symbols": [],
            "reason_summary": ["dragon_tiger_data_ready"],
            "diff_summary": {},
        },
    }

    out = _build_distribution_plan_adjustment_readout(plan_date="2026-05-30", payload=payload)

    assert out["available"] is True
    assert out["usage_boundary"] == "formal_candidate"
    assert out["formal_use_allowed"] is False
    assert out["status_label"] == "已生成 formal-candidate 最终计划"


def test_build_distribution_t_track_formal_pre_review_readout_extracts_summary() -> None:
    payload: dict[str, object] = {
        "as_of_date": "2026-05-30",
        "generated_at": "2026-05-30T08:55:00+08:00",
        "_snapshot_path": ("runtime_data/research/distribution_t_track/distribution_t_track_formal_pre_review_history/2026-05-30__demo.json"),
        "review_summary": {
            "review_status": "ready_for_manual_formal_candidate_review",
            "recommended_usage_boundary": "formal_candidate",
            "formal_candidate_ready": True,
            "formal_active_ready": False,
            "manual_signoff_required": True,
            "summary_line": "T轨已具备进入 formal_candidate 的人工复核条件。",
            "blocking_reasons": [],
        },
        "readiness_checks": {
            "formal_candidate_preview": {
                "status": "ready",
                "adjustment_status": "final_generated_research_only",
            },
            "formal_active_preview": {
                "status": "blocked",
                "adjustment_status": "baseline_only",
            },
        },
    }

    out = _build_distribution_t_track_formal_pre_review_readout(plan_date="2026-05-30", payload=payload)

    assert out["available"] is True
    assert out["review_status"] == "ready_for_manual_formal_candidate_review"
    assert out["recommended_usage_boundary"] == "formal_candidate"
    assert out["formal_candidate_ready"] is True
    assert out["formal_active_ready"] is False
    assert out["manual_signoff_required"] is True
    assert out["candidate_preview_status"] == "ready"
    assert out["active_preview_adjustment_status"] == "baseline_only"
    assert _json_string(out, "snapshot_path").endswith("2026-05-30__demo.json")


def test_build_same_day_workflow_plan_compare_readout_builds_plan_rows_and_symbol_diffs(
    tmp_path: Path,
) -> None:
    date_dir = tmp_path / "reports" / "trader_plans" / "2026-05-30"
    date_dir.mkdir(parents=True, exist_ok=True)
    baseline_payload = {
        "plan_metadata": {"generated_at": "2026-05-29T17:30:00+08:00"},
        "signals": [
            {"symbol": "002407.SZ", "target_position": 0.3},
            {"symbol": "688347.SH", "target_position": 0.5},
        ],
        "trading_plan": {
            "orders": [{"symbol": "002407.SZ"}, {"symbol": "688347.SH"}],
            "total_value": 80000.0,
        },
    }
    final_payload = {
        "plan_metadata": {"generated_at": "2026-05-30T09:00:00+08:00"},
        "signals": [
            {"symbol": "002407.SZ", "target_position": 0.0},
            {"symbol": "688347.SH", "target_position": 0.425},
            {"symbol": "300308.SZ", "target_position": 0.2},
        ],
        "trading_plan": {
            "orders": [{"symbol": "688347.SH"}, {"symbol": "300308.SZ"}],
            "total_value": 62500.0,
        },
    }
    default_payload = {
        "plan_metadata": {"generated_at": "2026-05-29T17:30:00+08:00"},
        "signals": baseline_payload["signals"],
        "trading_plan": baseline_payload["trading_plan"],
    }
    write_json(date_dir / "trading_plan_baseline.json", baseline_payload)
    write_json(date_dir / "trading_plan_final.json", final_payload)
    write_json(date_dir / "trading_plan_default.json", default_payload)

    adjustment_payload: dict[str, object] = {
        "distribution_plan_adjustment": {
            "diff_summary": {
                "blocked_buy_rows": [{"symbol": "002407.SZ", "before_target_position": 0.3, "after_target_position": 0.0}],
                "reduced_held_rows": [{"symbol": "688347.SH", "before_target_position": 0.5, "after_target_position": 0.425}],
                "removed_order_symbols": ["002407.SZ"],
            }
        }
    }

    out = _build_same_day_workflow_plan_compare_readout(
        plan_root=tmp_path / "reports" / "trader_plans",
        plan_date="2026-05-30",
        adjustment_payload=adjustment_payload,
    )

    assert out["available"] is True
    plan_rows = _json_rows(out, "plan_rows")
    assert [row["role"] for row in plan_rows[:2]] == ["final", "baseline"]
    assert plan_rows[0]["signal_count"] == 3
    assert plan_rows[1]["signal_count"] == 2

    diff_rows = _json_rows(out, "diff_rows")
    keyed = {(str(row["变化类型"]), str(row["symbol"])) for row in diff_rows}
    assert ("阻断新买", "002407.SZ") in keyed
    assert ("下调目标仓位", "688347.SH") in keyed
    assert ("移除订单", "002407.SZ") in keyed
    assert ("新增候选", "300308.SZ") in keyed


def test_build_same_day_workflow_plan_compare_readout_requires_baseline_or_final_visible_files(
    tmp_path: Path,
) -> None:
    date_dir = tmp_path / "reports" / "trader_plans" / "2026-05-30"
    date_dir.mkdir(parents=True, exist_ok=True)
    write_json(
        date_dir / "trading_plan_default.json",
        {
            "plan_metadata": {"generated_at": "2026-05-29T17:30:00+08:00"},
            "signals": [{"symbol": "002407.SZ", "target_position": 0.3}],
            "trading_plan": {"orders": [{"symbol": "002407.SZ"}], "total_value": 30000.0},
        },
    )

    out = _build_same_day_workflow_plan_compare_readout(
        plan_root=tmp_path / "reports" / "trader_plans",
        plan_date="2026-05-30",
        adjustment_payload=None,
    )

    assert out["available"] is False
    assert out["baseline_exists"] is False
    assert out["final_exists"] is False
    assert out["plan_rows"] == []
    assert out["diff_rows"] == []
    assert out["compare_target_label"] == "final"
    assert "final/baseline" in str(out["status_reason"] or "")


def test_build_same_day_workflow_plan_compare_readout_ignores_retired_default_when_final_missing(
    tmp_path: Path,
) -> None:
    date_dir = tmp_path / "reports" / "trader_plans" / "2026-05-30"
    date_dir.mkdir(parents=True, exist_ok=True)
    baseline_payload = {
        "plan_metadata": {"generated_at": "2026-05-29T17:30:00+08:00"},
        "signals": [{"symbol": "002407.SZ", "target_position": 0.3}],
        "trading_plan": {"orders": [{"symbol": "002407.SZ"}], "total_value": 30000.0},
    }
    default_payload = {
        "plan_metadata": {"generated_at": "2026-05-30T09:00:00+08:00"},
        "signals": [{"symbol": "002407.SZ", "target_position": 0.0}],
        "trading_plan": {"orders": [], "total_value": 0.0},
    }
    write_json(date_dir / "trading_plan_baseline.json", baseline_payload)
    write_json(date_dir / "trading_plan_default.json", default_payload)

    out = _build_same_day_workflow_plan_compare_readout(
        plan_root=tmp_path / "reports" / "trader_plans",
        plan_date="2026-05-30",
        adjustment_payload=None,
    )

    assert out["available"] is True
    assert out["baseline_exists"] is True
    assert out["baseline_source_role"] == "baseline"
    assert out["compare_target_label"] == "final"
    assert [row["role"] for row in _json_rows(out, "plan_rows")] == ["baseline"]
    assert out["diff_rows"] == []


def test_trading_plan_page_new_plan_tab_renders_today_workflow_status() -> None:
    page = TradingPlanPage()

    with (
        patch("zui.pages.trading_plan_page.st") as mock_st,
        patch("zui.pages.trading_plan_page._load_latest_stock_selection_snapshot", return_value={}),
        patch.object(page, "_render_today_workflow_plan_status") as mock_status,
        patch.object(page, "_render_latest_stock_selection_summary"),
        patch.object(page, "_render_trade_gate_pre_execution_summary"),
        patch.object(page, "_render_market_overview_panel"),
        patch.object(page, "_render_portfolio_input", return_value={}),
    ):
        mock_st.expander.return_value = nullcontext()
        mock_st.columns.side_effect = lambda spec: [nullcontext() for _ in range(spec if isinstance(spec, int) else len(spec))]
        mock_st.date_input.return_value = date(2026, 5, 30)
        mock_st.button.return_value = False
        mock_st.session_state = FakeSessionState()
        page._render_new_plan_tab()

    mock_status.assert_called_once()


def test_trading_plan_page_new_plan_tab_reads_t_track_formal_pre_review_for_formal_boundary() -> None:
    page = TradingPlanPage()
    pre_review_payload = {
        "as_of_date": "2026-05-30",
        "review_summary": {
            "review_status": "ready_for_manual_formal_candidate_review",
            "recommended_usage_boundary": "formal_candidate",
            "formal_candidate_ready": True,
            "formal_active_ready": False,
            "manual_signoff_required": True,
            "summary_line": "T轨已具备进入 formal_candidate 的人工复核条件。",
            "blocking_reasons": [],
        },
        "readiness_checks": {
            "formal_candidate_preview": {"status": "ready", "adjustment_status": "final_generated_research_only"},
            "formal_active_preview": {"status": "blocked", "adjustment_status": "baseline_only"},
        },
        "_snapshot_path": "runtime_data/research/distribution_t_track/distribution_t_track_formal_pre_review_last.json",
    }

    with (
        patch("zui.pages.trading_plan_page.st") as mock_st,
        patch("zui.pages.trading_plan_page._load_latest_stock_selection_snapshot", return_value={}),
        patch("zui.pages.trading_plan_page._load_distribution_t_track_formal_pre_review_snapshot", return_value=pre_review_payload) as mock_pre_review,
        patch.object(page, "_render_today_workflow_plan_status"),
        patch.object(page, "_render_latest_stock_selection_summary"),
        patch.object(page, "_render_trade_gate_pre_execution_summary"),
        patch.object(page, "_render_market_overview_panel"),
        patch.object(page, "_render_portfolio_input", return_value={}),
    ):
        mock_st.expander.return_value = nullcontext()
        mock_st.columns.side_effect = lambda spec: [nullcontext() for _ in range(spec if isinstance(spec, int) else len(spec))]
        mock_st.date_input.return_value = date(2026, 5, 30)
        mock_st.button.return_value = False
        mock_st.checkbox.side_effect = [True, False, False]
        mock_st.selectbox.return_value = "formal_candidate"
        mock_st.session_state = FakeSessionState(
            distribution_t_track_adjustment_enabled_ui=True,
            distribution_t_track_usage_boundary_ui="formal_candidate",
            distribution_t_track_refresh_trading_plan_brief_ui=False,
            distribution_t_track_refresh_daily_signals_ui=False,
        )
        page._render_new_plan_tab()

    mock_pre_review.assert_called_once_with(as_of_date="2026-05-30")
    metric_calls = [tuple(call.args) for call in mock_st.metric.call_args_list]
    assert ("推荐边界", "手动候选入口（formal_candidate，仍需复核）") in metric_calls
    assert ("正式候选可用", "是") in metric_calls


def test_trading_plan_page_workflow_history_index_keeps_near_one_year_only(
    tmp_path: Path,
    monkeypatch,
) -> None:
    old_dir = tmp_path / "reports" / "trader_plans" / "2024-05-01"
    recent_dir = tmp_path / "reports" / "trader_plans" / "2026-05-30"
    old_dir.mkdir(parents=True, exist_ok=True)
    recent_dir.mkdir(parents=True, exist_ok=True)
    write_text(old_dir / "trading_plan_final.json", "{}")
    write_text(recent_dir / "trading_plan_final.json", "{}")

    page = TradingPlanPage()
    monkeypatch.setattr(page, "_workflow_plan_root", lambda: tmp_path / "reports" / "trader_plans")
    monkeypatch.setattr(page, "_workflow_history_cutoff_date", lambda: date(2025, 5, 30))

    out = page._load_workflow_plans_index()
    dates = {str(row.get("date") or "") for row in out}

    assert "2026-05-30" in dates
    assert "2024-05-01" not in dates


def test_trading_plan_page_opening_overview_uses_existing_plan_facts() -> None:
    full_plan: dict[str, object] = {
        "market_env": {
            "status": "success",
            "environment": "震荡（无明显趋势）",
            "volatility": "中等",
            "trend": "横盘/无明显趋势",
        },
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
                    "assigned_signal_count": 3,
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

    market = _json_object(out, "market")
    budget = _json_object(out, "budget")
    trader_rows = _json_rows(out, "trader_rows")
    sector_env = _json_object(out, "sector_env")
    assert market["environment"] == "震荡（无明显趋势）"
    assert market["volatility"] == "中等"
    assert market["trend"] == "横盘/无明显趋势"
    assert market["breadth_signal"] == "YELLOW"
    assert market["breadth"] == "52.0%"
    assert market["directions"] == "up/flat/up"
    # research-only 板块验证不能冒充计划日的当日板块共振事实。
    assert market["sector_resonance"] == "N/A"
    assert budget["target_gross_exposure"] == "80.0%"
    assert budget["total_exposure_after"] == "65.0%"
    assert budget["remaining_unallocated"] == "15.0%"
    assert trader_rows[0]["trader"] == "稳健席位"
    assert trader_rows[0]["今日归属信号"] == "3"
    assert trader_rows[0]["当前持仓数"] == "2"
    assert trader_rows[0]["今日可批新增"] == "6,000.00"
    assert sector_env["status"] == "research_only"
    assert sector_env["ready_for_governed_reference"] is False
    assert sector_env["claim_boundary"] == "research_only_member_snapshot_proxy"
    assert sector_env["sector_heat_resonance_score"] == "0.65"
    assert sector_env["sector_resonance_read_as"] == "continuous_fact_only"
    assert sector_env["legacy_state_fields_display"] == "retired"
    assert "sector_heat_resonance_level_code" not in sector_env
    assert "sector_heat_trend_phase_code" not in sector_env


def test_trading_plan_page_render_plan_defers_low_priority_sections_by_default() -> None:
    page = TradingPlanPage()
    full_plan: dict[str, object] = {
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
        patch.object(page, "_render_current_holdings_vs_plan_section") as mock_holdings_plan,
        patch.object(page, "_render_opening_overview") as mock_overview,
        patch.object(page, "_render_distribution_plan_adjustment_summary") as mock_adjustment,
        patch.object(page, "_render_pending_research_sections") as mock_pending_research,
        patch.object(page, "_render_team_gate_weight_strategy") as mock_weights,
        patch.object(page, "_render_ai_trading_decision_comparison") as mock_ai_plan,
        patch.object(page, "_render_plan_detail_sections") as mock_detail,
    ):
        mock_st.columns.side_effect = lambda n: [nullcontext() for _ in range(n)]
        mock_st.checkbox.return_value = False
        page._render_plan(full_plan)

    mock_holdings_plan.assert_called_once_with(full_plan)
    mock_overview.assert_not_called()
    mock_adjustment.assert_not_called()
    mock_pending_research.assert_not_called()
    mock_weights.assert_called_once_with(full_plan)
    mock_ai_plan.assert_called_once_with(full_plan)
    mock_detail.assert_not_called()
    assert any("trading-plan-detail-font-tuning" in str(call.args[0]) for call in mock_st.markdown.call_args_list)
    assert any("font-size: 18px" in str(call.args[0]) for call in mock_st.markdown.call_args_list)


def test_trading_plan_page_render_plan_shows_low_priority_sections_on_demand() -> None:
    page = TradingPlanPage()
    full_plan: dict[str, object] = {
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
        patch.object(page, "_render_current_holdings_vs_plan_section") as mock_holdings_plan,
        patch.object(page, "_render_opening_overview") as mock_overview,
        patch.object(page, "_render_distribution_plan_adjustment_summary") as mock_adjustment,
        patch.object(page, "_render_pending_research_sections") as mock_pending_research,
        patch.object(page, "_render_team_gate_weight_strategy") as mock_weights,
        patch.object(page, "_render_ai_trading_decision_comparison") as mock_ai_plan,
        patch.object(page, "_render_plan_detail_sections") as mock_detail,
    ):
        mock_st.columns.side_effect = lambda n: [nullcontext() for _ in range(n)]
        mock_st.checkbox.return_value = True
        page._render_plan(full_plan)

    mock_holdings_plan.assert_called_once_with(full_plan)
    mock_overview.assert_called_once()
    mock_adjustment.assert_called_once_with(plan_date="2026-05-05")
    mock_pending_research.assert_called_once()
    mock_weights.assert_called_once_with(full_plan)
    mock_ai_plan.assert_called_once_with(full_plan)
    mock_detail.assert_called_once_with(full_plan)


def test_trading_plan_page_render_content_only_renders_selected_root_section() -> None:
    page = TradingPlanPage()

    with (
        patch("zui.pages.trading_plan_page.st.markdown"),
        patch("zui.pages.trading_plan_page.st.radio", return_value="history_plan"),
        patch.object(page, "_init_services") as mock_init_services,
        patch.object(page, "_render_new_plan_tab") as mock_new,
        patch.object(page, "_render_history_tab") as mock_history,
    ):
        page.render_content()

    mock_history.assert_called_once()
    mock_new.assert_not_called()
    mock_init_services.assert_not_called()


def test_trading_plan_page_market_overview_initializes_market_env_lazily() -> None:
    page = TradingPlanPage()

    with (
        patch.object(page, "_init_services") as mock_init_services,
        patch.object(page, "_get_market_environment_multi", return_value=[]) as mock_get_env,
        patch(
            "zui.pages.trading_plan_page_modules.trading_plan_page_readonly_panels.render_market_overview_panel"
        ) as mock_render,
    ):
        page._render_market_overview_panel()

    mock_init_services.assert_called_once_with()
    mock_get_env.assert_called_once_with()
    mock_render.assert_called_once()


def test_trading_plan_page_detail_sections_renders_position_and_hides_evidence_in_expander() -> None:
    page = TradingPlanPage()
    plan: dict[str, object] = {"date": "2026-04-08", "generated_at": "2026-04-08T10:00:00Z"}

    with (
        patch("zui.pages.trading_plan_page.st.expander", return_value=nullcontext()) as mock_expander,
        patch.object(page, "_render_plan_evidence") as mock_evidence,
        patch.object(page, "_render_position_sizing_reason_sheet") as mock_position,
    ):
        page._render_plan_detail_sections(plan)

    mock_position.assert_called_once_with(plan)
    mock_evidence.assert_called_once_with(plan)
    mock_expander.assert_called_once()


def test_trading_plan_page_detail_sections_marks_evidence_as_pending_research() -> None:
    page = TradingPlanPage()
    plan: dict[str, object] = {"date": "2026-04-08", "generated_at": "2026-04-08T10:00:00Z"}

    with (
        patch("zui.pages.trading_plan_page.st.expander", return_value=nullcontext()),
        patch("zui.pages.trading_plan_page.st.caption") as mock_caption,
        patch.object(page, "_render_plan_evidence") as mock_evidence,
        patch.object(page, "_render_position_sizing_reason_sheet") as mock_position,
    ):
        page._render_plan_detail_sections(plan)

    assert mock_caption.called
    mock_evidence.assert_called_once_with(plan)
    mock_position.assert_called_once_with(plan)


def test_trading_plan_page_history_tab_only_renders_workflow_section() -> None:
    page = TradingPlanPage()

    with (
        patch("zui.pages.trading_plan_page.st.markdown"),
        patch("zui.pages.trading_plan_page.st.caption"),
        patch.object(page, "_render_workflow_history_section") as mock_workflow,
    ):
        page._render_history_tab()

    mock_workflow.assert_called_once()
