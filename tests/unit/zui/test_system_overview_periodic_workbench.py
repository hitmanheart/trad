import ast
from pathlib import Path
from typing import SupportsFloat, SupportsIndex, TypeGuard

import pytest
from pymongo.errors import OperationFailure, ServerSelectionTimeoutError

import zui.pages.system_overview_page as page
from tests.fixtures.common import JsonFileWriter
from zui.pages.system_overview_page_sections import (
    _StreamlitContext,
    _StreamlitSessionState,
    render_background_service_status_section,
    render_cognitive_review_summary_section,
    render_evidence_progress_and_governance_section,
    render_governance_scan_cards_section,
    render_paper_trading_summary_section,
    render_promotion_and_paper_auto_section,
    render_promotion_evidence_summary_section,
    render_trade_gate_offline_compare_section,
    render_trading_plan_offline_eval_section,
)


def _format_metric_float(value: object) -> str:
    if isinstance(value, (str, bytes, SupportsFloat, SupportsIndex)):
        return f"{float(value):.2f}"
    raise TypeError(f"unsupported metric value: {value!r}")


def _is_json_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict) and all(isinstance(key, str) for key in value)


def _assert_summary_contains(row: dict[str, object], *expected_fragments: str) -> None:
    summary = row["last_result_summary"]
    assert isinstance(summary, str)
    for fragment in expected_fragments:
        assert fragment in summary


def test_system_overview_redis_readout_cache_import_stays_top_level() -> None:
    path = Path("zui/pages/system_overview_page.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    parents: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node

    violations: list[int] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module != "zservices.preflight":
            continue
        imported = {alias.name for alias in node.names}
        if "redis_readout_cache_service" not in imported:
            continue

        parent = parents.get(node)
        while parent is not None:
            if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
                violations.append(node.lineno)
                break
            parent = parents.get(parent)

    assert violations == []


def test_system_overview_retired_zero_consumer_helpers_stay_removed() -> None:
    path = Path("zui/pages/system_overview_page.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    retired_names = {
        "_estimate_started_at_from_finish",
        "_extract_turnover_cost_ratio_from_report",
        "_find_active_training_task",
        "_format_uptime",
    }

    found = {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in retired_names
    }

    assert found == set()


class _DummyBlock:
    def __enter__(self) -> object:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> object:
        return False


class _DummySessionState(_StreamlitSessionState):
    def __init__(self) -> None:
        self.current_page: object = None

    def get(self, key: str, default: object = None) -> object:
        return default


class _DummyStreamlit:
    def subheader(self, *args: object, **kwargs: object) -> object:
        return None

    def caption(self, *args: object, **kwargs: object) -> object:
        return None

    def info(self, *args: object, **kwargs: object) -> object:
        return None

    def markdown(self, *args: object, **kwargs: object) -> object:
        return None

    def dataframe(self, *args: object, **kwargs: object) -> object:
        return None

    def divider(self, *args: object, **kwargs: object) -> object:
        return None

    def metric(self, *args: object, **kwargs: object) -> object:
        return None

    def columns(self, *args: object, **kwargs: object) -> list[_StreamlitContext]:
        count = 1
        if args:
            requested = args[0]
            if isinstance(requested, int):
                count = requested
            elif isinstance(requested, (list, tuple)):
                count = len(requested)
        contexts: list[_StreamlitContext] = [_DummyBlock() for _ in range(count)]
        return contexts


class _RecordingStreamlit(_DummyStreamlit):
    def __init__(self) -> None:
        self.captions: list[str] = []
        self.errors: list[str] = []
        self.info_messages: list[str] = []
        self.metrics: list[tuple[str, str]] = []
        self.codes: list[str] = []
        self.json_values: list[object] = []
        self.session_state: _StreamlitSessionState = _DummySessionState()
        self.subheaders: list[str] = []
        self.tables: list[object] = []
        self.warnings: list[str] = []
        self.writes: list[str] = []

    def button(self, *args, **kwargs) -> bool:  # noqa: ANN002, ANN003
        return False

    def info(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
        self.info_messages.append(str(args[0]) if args else "")

    def subheader(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
        self.subheaders.append(str(args[0]) if args else "")

    def caption(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
        self.captions.append(str(args[0]) if args else "")

    def code(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
        self.codes.append(str(args[0]) if args else "")

    def metric(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
        label = str(args[0]) if args else ""
        value = str(args[1]) if len(args) > 1 else ""
        self.metrics.append((label, value))

    def write(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
        self.writes.append(str(args[0]) if args else "")

    def warning(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
        self.warnings.append(str(args[0]) if args else "")

    def error(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
        self.errors.append(str(args[0]) if args else "")

    def expander(self, *args, **kwargs):  # noqa: ANN002, ANN003, ANN201
        return _DummyBlock()

    def json(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
        self.json_values.append(args[0] if args else None)

    def table(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
        self.tables.append(args[0] if args else None)

    def rerun(self, *args: object, **kwargs: object) -> object:
        return None


def test_trading_plan_offline_eval_section_empty_report_shows_empty_state() -> None:
    fake_st = _RecordingStreamlit()
    called = False

    def _extract(_payload):  # noqa: ANN001, ANN202
        nonlocal called
        called = True
        return None

    render_trading_plan_offline_eval_section(
        st=fake_st,
        tp_eval={},
        text_or_dash=lambda value: str(value or "-"),
        status_text=lambda value: str(value or "-"),
        extract_team_seat_readout_from_offline_eval=_extract,
    )

    assert "📈 当前冠军公平窗口 25d（只读事实）" in fake_st.subheaders
    assert fake_st.info_messages == ["暂无通过 current-incumbents 契约校验的 fair25d 报告。"]
    assert called is False


def test_cognitive_review_summary_section_empty_report_shows_empty_state() -> None:
    fake_st = _RecordingStreamlit()
    called = False

    def _build_display(_cognitive):  # noqa: ANN001, ANN202
        nonlocal called
        called = True
        return {}

    render_cognitive_review_summary_section(
        st=fake_st,
        review_memory=None,
        strategy_quality=None,
        rl_attribution=None,
        cognitive={},
        build_cognitive_readout_display_blocks=_build_display,
        text_or_dash=lambda value: str(value or "-"),
        status_text=lambda value: str(value or "-"),
    )

    assert "🧠 经验与复盘摘要（只读事实）" in fake_st.subheaders
    assert fake_st.info_messages[-1] == (
        "暂无长期记忆/质量摘要：runtime_data/review/review_memory_last.json / "
        "strategy_quality_last.json / runtime_data/rl_attribution_last.json"
    )
    assert called is False


def test_cognitive_review_summary_section_renders_metrics_and_display_blocks() -> None:
    fake_st = _RecordingStreamlit()
    seen_cognitive: dict[str, object] = {}
    cognitive = {
        "warning_count": 2,
        "case_count": 5,
        "primary_focus_code": "trade_gate_blocked",
        "rl_attribution_status": "ok",
    }

    def _build_display(payload):  # noqa: ANN001, ANN202
        seen_cognitive.update(payload)
        return {
            "lane_priority_line": "- 经验优先级：正式真实(real)",
            "source_caption": "来源：rl=`runtime_data/rl_attribution_last.json`",
        }

    render_cognitive_review_summary_section(
        st=fake_st,
        review_memory={"summary": {}},
        strategy_quality=None,
        rl_attribution=None,
        cognitive=cognitive,
        build_cognitive_readout_display_blocks=_build_display,
        text_or_dash=lambda value: str(value or "-"),
        status_text=lambda value: str(value or "-"),
    )

    assert seen_cognitive == cognitive
    assert ("快照经验提醒", "2") in fake_st.metrics
    assert ("快照首要修复点", "trade_gate_blocked") in fake_st.metrics
    assert ("案卷样本数", "5") in fake_st.metrics
    assert "- 经验优先级：正式真实(real)" in fake_st.writes
    assert "来源：rl=`runtime_data/rl_attribution_last.json`" in fake_st.captions


def test_promotion_and_paper_auto_section_empty_promotion_keeps_paper_status() -> None:
    fake_st = _RecordingStreamlit()

    render_promotion_and_paper_auto_section(
        st=fake_st,
        promotion_evidence={},
        paper_auto_evolution={"status": "ok"},
        paper_risk_promotion={"status": "missing"},
        text_or_dash=lambda value: str(value or "-"),
        status_text=lambda value: {"ok": "正常", "missing": "暂缺"}.get(str(value), str(value or "-")),
    )

    assert "🧩 晋升证据 / Paper 自动演进（只读事实）" in fake_st.subheaders
    assert fake_st.info_messages == ["暂无晋升证据：runtime_data/promotion_evidence_last.json"]
    assert ("Paper自动进化状态", "正常") in fake_st.metrics
    assert ("Paper风险晋级状态", "暂缺") in fake_st.metrics


def test_promotion_and_paper_auto_section_surfaces_blockers_and_risk_limit() -> None:
    fake_st = _RecordingStreamlit()

    render_promotion_and_paper_auto_section(
        st=fake_st,
        promotion_evidence={
            "recommendation": {
                "decision": "hold",
                "status": "blocked",
                "blockers": ["cash_guard", "drawdown_guard"],
                "reason": "等待更多证据",
            }
        },
        paper_auto_evolution={"status": "ok"},
        paper_risk_promotion={"status": "ok", "decision": {"effective_max_position_size": 0.08}},
        text_or_dash=lambda value: str(value or "-"),
        status_text=lambda value: str(value or "-"),
    )

    assert ("晋升建议(主线)", "hold") in fake_st.metrics
    assert ("晋升状态", "blocked") in fake_st.metrics
    assert fake_st.errors == ["存在阻塞项（建议先排查，再谈晋升/自动化）： cash_guard、drawdown_guard"]
    assert "原因: 等待更多证据" in fake_st.writes
    assert "最大仓位上限（max_position_size）： 0.08" in fake_st.writes


def test_promotion_and_paper_auto_section_marks_window_mismatch_as_historical() -> None:
    fake_st = _RecordingStreamlit()

    render_promotion_and_paper_auto_section(
        st=fake_st,
        promotion_evidence={
            "window_end": "2026-08-14",
            "recommendation": {"decision": "hold", "status": "warn"},
        },
        paper_auto_evolution={"status": "ok"},
        paper_risk_promotion={"status": "ok"},
        text_or_dash=lambda value: str(value or "-"),
        status_text=lambda value: str(value or "-"),
        current_fair25d_window_end="2026-09-29",
    )

    assert any("属于历史窗口" in item for item in fake_st.warnings)
    assert any("2026-08-14" in item and "2026-09-29" in item for item in fake_st.warnings)


def test_promotion_and_paper_auto_section_marks_missing_window_as_not_current() -> None:
    fake_st = _RecordingStreamlit()

    render_promotion_and_paper_auto_section(
        st=fake_st,
        promotion_evidence={
            "generated_at": "2026-08-15T18:40:26Z",
            "recommendation": {"decision": "hold", "status": "warn"},
        },
        paper_auto_evolution={"status": "ok"},
        paper_risk_promotion={"status": "ok"},
        text_or_dash=lambda value: str(value or "-"),
        status_text=lambda value: str(value or "-"),
        current_fair25d_window_end="2026-09-29",
    )

    assert any("未提供可核对的窗口终点" in item for item in fake_st.warnings)
    assert any("2026-08-15T18:40:26Z" in item for item in fake_st.captions)


def test_promotion_and_paper_auto_section_does_not_claim_alignment_without_current_window() -> None:
    fake_st = _RecordingStreamlit()

    render_promotion_and_paper_auto_section(
        st=fake_st,
        promotion_evidence={"window_end": "2026-09-29", "recommendation": {"decision": "hold"}},
        paper_auto_evolution={},
        paper_risk_promotion={},
        text_or_dash=lambda value: str(value or "-"),
        status_text=lambda value: str(value or "-"),
        current_fair25d_window_end=None,
    )

    assert any("尚未确认对齐" in item for item in fake_st.captions)
    assert not any("与当前 F25D 终点一致" in item for item in fake_st.captions)


def test_paper_trading_summary_section_empty_report_shows_empty_state() -> None:
    fake_st = _RecordingStreamlit()

    render_paper_trading_summary_section(
        st=fake_st,
        paper_last={},
        try_read_json_dict=lambda _path: {},
    )

    assert "🧾 PaperTrading 虚拟组合摘要（只读事实）" in fake_st.subheaders
    assert fake_st.info_messages == ["暂无 paper_trading 报告：runtime_data/paper_trading_last.json（由调度器监控产物生成）"]


def test_paper_trading_summary_section_surfaces_execution_diagnostics_and_audit() -> None:
    fake_st = _RecordingStreamlit()
    seen_paths: list[str] = []

    def _read_json(path):  # noqa: ANN001, ANN202
        seen_paths.append(str(path).replace("\\", "/"))
        return {
            "counts": {
                "days_scanned": 3,
                "days_policy_embedded_success": 1,
                "days_policy_derived": 1,
                "days_policy_unavailable": 1,
            },
            "policy_unavailable_days_sample": ["2026-06-24"],
        }

    render_paper_trading_summary_section(
        st=fake_st,
        paper_last={
            "status": "partial",
            "universe_dropped_count": 2,
            "generated_at": "2026-06-25T16:00:00Z",
            "window_start": "2026-06-01",
            "window_end": "2026-06-25",
            "result": {
                "metrics_basic": {"total_return": 0.03, "max_drawdown": -0.02},
                "metrics_periodic": {
                    "weekly": {"latest_period_return": 0.01, "wow_return_delta": 0.02},
                    "monthly": {"latest_period_return": 0.03, "mom_return_delta": 0.01, "yoy_return_delta": 0.05},
                },
                "execution_diagnostics": {
                    "cash_utilization": {"avg_cash_ratio": 0.2, "avg_invested_ratio": 0.35},
                    "signals_window": {"avg_sum_target_position": 0.7},
                    "orders": {"rejected": 2},
                    "portfolio_days": 10,
                    "hints": ["现金利用率偏低"],
                    "plan_coverage": {
                        "plan_days_present": 2,
                        "plan_days_expected": 10,
                        "plan_coverage_ratio": 0.2,
                        "missing_days_sample": ["2026-06-20"],
                    },
                    "plan_context_last_day": {
                        "market_env": {"environment": "trend_down"},
                        "trading_policy": {
                            "target_cash_ratio": 0.4,
                            "market_regime_position": {"bucket_4_state": "risk_off"},
                        },
                    },
                },
            },
        },
        try_read_json_dict=_read_json,
    )

    assert ("总收益(total_return)", "0.03") in fake_st.metrics
    assert ("订单拒绝数", "2") in fake_st.metrics
    assert any("PaperTrading 状态=partial" in item for item in fake_st.warnings)
    assert any("计划-执行偏差偏大" in item for item in fake_st.warnings)
    assert any("计划覆盖偏低" in item for item in fake_st.warnings)
    assert any("TradingPolicy 覆盖" in item for item in fake_st.captions)
    assert any("target_cash_ratio=40%" in item for item in fake_st.captions)
    assert "- 现金利用率偏低" in fake_st.info_messages[-1]
    assert seen_paths == ["runtime_data/audits/trading_plan_exposure_audit_last.json"]


def test_paper_trading_summary_section_marks_stale_trading_policy_audit_unavailable() -> None:
    fake_st = _RecordingStreamlit()

    def _read_json(path):  # noqa: ANN001, ANN202
        return {
            "generated_at": "2026-01-30T05:41:23Z",
            "counts": {
                "days_scanned": 20,
                "days_policy_embedded_success": 3,
                "days_policy_derived": 10,
                "days_policy_unavailable": 7,
            },
        }

    render_paper_trading_summary_section(
        st=fake_st,
        paper_last={
            "status": "partial",
            "generated_at": "2026-10-16T20:00:32+08:00",
            "window_end": "2026-10-16",
            "result": {"execution_diagnostics": {"orders": {}}},
        },
        try_read_json_dict=_read_json,
    )

    assert any("TradingPolicy 覆盖审计已过期" in item for item in fake_st.warnings)
    assert not any("TradingPolicy 覆盖(审计/facts-only)" in item for item in fake_st.captions)


def test_trade_gate_offline_compare_section_empty_report_shows_empty_state() -> None:
    fake_st = _RecordingStreamlit()

    render_trade_gate_offline_compare_section(
        st=fake_st,
        trade_gate_compare={},
        source_path_text="runtime_data/trade_gate_offline_compare_last.json",
        acked=False,
        item_id="trade_gate_offline_compare:last",
        text_or_dash=lambda value: str(value or "-"),
        status_text=lambda value: str(value or "-"),
    )

    assert "🚦 TradeGate 离线对照摘要（只读事实）" in fake_st.subheaders
    assert fake_st.info_messages == ["暂无离线对照报告：runtime_data/trade_gate_offline_compare_last.json"]


def test_trade_gate_offline_compare_section_renders_ack_and_recommendation() -> None:
    fake_st = _RecordingStreamlit()

    render_trade_gate_offline_compare_section(
        st=fake_st,
        trade_gate_compare={
            "review_status": "pending",
            "generated_at": "2026-06-25T16:00:00Z",
            "window_start": "2026-06-01",
            "window_end": "2026-06-25",
            "evaluation_window": {
                "start_date": "2026-06-02",
                "end_date": "2026-06-24",
                "meta": {"adjusted": True},
            },
            "recommendation": {
                "status": "hold",
                "recommended_candidate": "candidate_a",
                "recommended_action": "wait",
            },
            "summary": "样本不足，继续观察。",
        },
        source_path_text="runtime_data/trade_gate_offline_compare_last.json",
        acked=True,
        item_id="trade_gate_offline_compare:demo",
        text_or_dash=lambda value: str(value or "-"),
        status_text=lambda value: str(value or "-"),
    )

    assert ("对照状态", "pending") in fake_st.metrics
    assert ("评估窗口", "2026-06-02 -> 2026-06-24（已自动校正）") in fake_st.metrics
    assert "已读确认：`是`；记录ID：`trade_gate_offline_compare:demo`" in fake_st.captions
    assert "建议状态：`hold`；候选对象：`candidate_a`；建议动作：`wait`" in fake_st.writes
    assert "摘要：样本不足，继续观察。" in fake_st.writes
    assert "来源文件(SSOT): `runtime_data/trade_gate_offline_compare_last.json`" in fake_st.captions


def test_promotion_evidence_summary_section_empty_report_shows_empty_state() -> None:
    fake_st = _RecordingStreamlit()

    render_promotion_evidence_summary_section(
        st=fake_st,
        promotion_evidence={},
        source_path_text="runtime_data/promotion_evidence_last.json",
        acked=False,
        item_id="promotion_evidence:last",
        text_or_dash=lambda value: str(value or "-"),
        status_text=lambda value: str(value or "-"),
        humanize_rejection_reason_category=lambda value: value,
        describe_execution_sanity_scope_caption=lambda: "执行口径说明",
    )

    assert "🧾 晋升/切换证据摘要（只读事实）" in fake_st.subheaders
    assert fake_st.info_messages == ["暂无晋升证据：runtime_data/promotion_evidence_last.json"]


def test_promotion_evidence_summary_section_renders_gate_execution_and_ack() -> None:
    fake_st = _RecordingStreamlit()

    render_promotion_evidence_summary_section(
        st=fake_st,
        promotion_evidence={
            "recommendation": {"decision": "hold", "status": "warn"},
            "summary": {"avg_gov_minus_cand_ret": 0.02, "traders_with_governed": 3},
            "inputs": {
                "profitability_gate": {"min_weeks": 4, "horizons": [20, 60], "epsilon_ret": 0.0},
                "trader_evidence_complete": False,
                "trader_evidence_missing_traders": ["explorer"],
            },
            "profitability_gate": {
                "status": "insufficient_data",
                "reason": "missing_required_weeks",
                "inputs": {"history_reports_total": 2, "history_reports_unique_window_ends": 2},
            },
            "execution_sanity": {
                "status": "warn",
                "summary": {
                    "orders_rejected": 1,
                    "cash_constrained_partial_fill": 2,
                    "top_rejection_reason_categories": [{"key": "cash"}],
                },
                "by_trader": {
                    "stable": {
                        "backtest_validity": {
                            "manual_review_required": True,
                            "reasons": ["delisting_or_inactive_symbol_present"],
                            "delisting_affected_symbols_sample": ["000003.SZ"],
                        }
                    }
                },
            },
        },
        source_path_text="runtime_data/promotion_evidence_last.json",
        acked=True,
        item_id="promotion_evidence:demo",
        text_or_dash=lambda value: str(value or "-"),
        status_text=lambda value: str(value or "-"),
        humanize_rejection_reason_category=lambda value: {"cash": "资金不足/现金受限"}.get(value, value),
        describe_execution_sanity_scope_caption=lambda: "执行口径说明",
    )

    assert ("建议结论", "hold") in fake_st.metrics
    assert ("建议状态", "warn") in fake_st.metrics
    assert ("平均收益差（governed-candidate）", "0.02") in fake_st.metrics
    assert "已读确认：`是`；记录ID：`promotion_evidence:demo`" in fake_st.captions
    assert any("赚钱门槛(profitability_gate，只读阈值快照)" in item for item in fake_st.captions)
    assert any("状态=insufficient_data" in item for item in fake_st.captions)
    assert any("Trader 证据（只读完整性）" in item for item in fake_st.captions)
    assert any("主要拒单原因=资金不足/现金受限" in item for item in fake_st.captions)
    assert any("000003.SZ" in item and "回测有效性" in item for item in fake_st.captions)
    assert "执行口径说明" in fake_st.captions
    assert "来源文件(SSOT): `runtime_data/promotion_evidence_last.json`" in fake_st.captions


def test_promotion_evidence_summary_marks_window_mismatch_as_historical() -> None:
    fake_st = _RecordingStreamlit()

    render_promotion_evidence_summary_section(
        st=fake_st,
        promotion_evidence={
            "window_end": "2026-08-14",
            "recommendation": {"decision": "hold", "status": "warn"},
        },
        source_path_text="runtime_data/promotion_evidence_last.json",
        acked=False,
        item_id="promotion_evidence:historical",
        text_or_dash=lambda value: str(value or "-"),
        status_text=lambda value: str(value or "-"),
        humanize_rejection_reason_category=lambda value: value,
        describe_execution_sanity_scope_caption=lambda: "执行口径说明",
        current_fair25d_window_end="2026-09-29",
    )

    assert any("属于历史窗口" in item for item in fake_st.warnings)
    assert any("2026-08-14" in item and "2026-09-29" in item for item in fake_st.warnings)


def test_promotion_evidence_summary_marks_missing_window_as_not_current() -> None:
    fake_st = _RecordingStreamlit()

    render_promotion_evidence_summary_section(
        st=fake_st,
        promotion_evidence={
            "generated_at": "2026-08-15T18:40:26Z",
            "recommendation": {"decision": "hold", "status": "warn"},
        },
        source_path_text="runtime_data/promotion_evidence_last.json",
        acked=False,
        item_id="promotion_evidence:missing-window",
        text_or_dash=lambda value: str(value or "-"),
        status_text=lambda value: str(value or "-"),
        humanize_rejection_reason_category=lambda value: value,
        describe_execution_sanity_scope_caption=lambda: "执行口径说明",
        current_fair25d_window_end="2026-09-29",
    )

    assert any("未提供可核对的窗口终点" in item for item in fake_st.warnings)
    assert any("2026-08-15T18:40:26Z" in item for item in fake_st.captions)


def test_evidence_progress_and_governance_section_empty_reports_show_empty_states() -> None:
    fake_st = _RecordingStreamlit()

    render_evidence_progress_and_governance_section(
        st=fake_st,
        local_data_coverage={},
        local_data_coverage_path_text="runtime_data/local_data_coverage_last.json",
        weekly_governance_review={},
        weekly_governance_review_path_text="runtime_data/weekly_governance_review_last.json",
        text_or_dash=lambda value: str(value or "-"),
        status_text=lambda value: str(value or "-"),
        format_metric_float=lambda value: str(value or "-"),
    )

    assert "🧪 本地数据覆盖率预检摘要（只读事实）" in fake_st.subheaders
    assert "🗓️ 周评审一键治理产物（只读事实）" in fake_st.subheaders
    assert fake_st.info_messages == [
        "暂无覆盖率预检：runtime_data/local_data_coverage_last.json",
        "暂无周评审治理回执：runtime_data/weekly_governance_review_last.json",
    ]


def test_evidence_progress_and_governance_section_renders_key_facts() -> None:
    fake_st = _RecordingStreamlit()

    render_evidence_progress_and_governance_section(
        st=fake_st,
        local_data_coverage={
            "generated_at": "2026-06-26T00:00:00",
            "inputs": {"end_date": "2026-06-25"},
            "stock_daily": {"ok": True, "stats": {"checked": 10, "ok": 9, "missing_files": 1}},
        },
        local_data_coverage_path_text="runtime_data/local_data_coverage_last.json",
        weekly_governance_review={
            "status": "ok",
            "window_end": "2026-06-25",
            "generated_at": "2026-06-26T00:00:00Z",
            "results": {
                "market_breadth_crosscheck": {
                    "crosscheck_signal": "aligned",
                    "breadth": 0.61,
                    "index_direction": "up",
                    "sector_direction": "flat",
                    "stock_direction": "up",
                    "risk_note": "广度改善",
                    "source_trade_date": "2026-06-25",
                    "no_behavior_change": True,
                },
                "stable_env_shadow_summary": {
                    "stable_env_shadow_hint": "watch",
                    "sector_resonance": {"sector_heat_resonance_score": 0.7},
                    "no_behavior_change": True,
                    "as_of_date": "2026-06-25",
                },
            },
            "artifacts": {"market_env_policy": "runtime_data/demo.json"},
        },
        weekly_governance_review_path_text="runtime_data/weekly_governance_review_last.json",
        text_or_dash=lambda value: str(value or "-"),
        status_text=lambda value: str(value or "-"),
        format_metric_float=_format_metric_float,
    )

    assert ("是否通过", "是") in fake_st.metrics
    assert ("缺失文件数", "1") in fake_st.metrics
    assert any("覆盖窗口终点：2026-06-25" in item for item in fake_st.captions)
    assert any("不代表当前下载任务已完成" in item for item in fake_st.captions)
    assert ("回执状态", "ok") in fake_st.metrics
    assert ("个股上涨占比", "0.61") in fake_st.metrics
    assert ("S3环境影子", "watch") in fake_st.metrics
    assert any("市场广度提醒：广度改善" in item for item in fake_st.captions)
    assert fake_st.codes and "market_env_policy" in fake_st.codes[0]


def test_governance_scan_cards_section_empty_reports_show_empty_states() -> None:
    fake_st = _RecordingStreamlit()

    render_governance_scan_cards_section(
        st=fake_st,
        invisible_mainline_scan={},
        invisible_mainline_scan_path_text="runtime_data/invisible_mainline_scan_last.json",
        import_surface_audit={},
        import_surface_audit_path_text="runtime_data/import_surface_audit_last.json",
        status_text=lambda value: str(value or "-"),
    )

    assert "🕵️ 隐形主线扫描摘要（只读事实）" in fake_st.subheaders
    assert "🧹 Import surface / scripts 依赖审计（只读事实）" in fake_st.subheaders
    assert fake_st.info_messages == [
        "暂无隐形主线扫描：runtime_data/invisible_mainline_scan_last.json",
        "暂无审计报告：runtime_data/import_surface_audit_last.json",
    ]


def test_governance_scan_cards_section_renders_scan_and_audit_metrics() -> None:
    fake_st = _RecordingStreamlit()

    render_governance_scan_cards_section(
        st=fake_st,
        invisible_mainline_scan={
            "status": "ok",
            "summary": {"suspicious_findings": 1, "total_findings": 4},
        },
        invisible_mainline_scan_path_text="runtime_data/invisible_mainline_scan_last.json",
        import_surface_audit={
            "status": "warn",
            "summary": {"scripts_import_findings": 2, "shim_import_findings": 3},
        },
        import_surface_audit_path_text="runtime_data/import_surface_audit_last.json",
        status_text=lambda value: str(value or "-"),
    )

    assert ("扫描状态", "ok") in fake_st.metrics
    assert ("可疑发现数", "1") in fake_st.metrics
    assert ("发现总数", "4") in fake_st.metrics
    assert ("状态", "warn") in fake_st.metrics
    assert ("脚本导入依赖数", "2") in fake_st.metrics
    assert ("shim 导入依赖数", "3") in fake_st.metrics
    assert "来源文件(SSOT): `runtime_data/invisible_mainline_scan_last.json`" in fake_st.captions
    assert "来源文件(SSOT): `runtime_data/import_surface_audit_last.json`" in fake_st.captions


def test_background_service_status_section_renders_errors_and_module_states() -> None:
    fake_st = _RecordingStreamlit()

    render_background_service_status_section(
        st=fake_st,
        services=[
            {"service_id": "svc_ok", "display_name": "OK", "status": "running", "auto_start": True},
            {"service_id": "svc_bad", "display_name": "BAD", "status": "error", "error_message": "boom"},
        ],
        service_states={"svc_ok": "running", "svc_bad": "error"},
        all_status={"orchestrator_running": True, "service_states": {"svc_ok": "running", "svc_bad": "error"}},
        humanize_service_dataframe=page._humanize_service_dataframe,
        service_state_to_cn=lambda state: {"running": "运行中", "error": "错误"}.get(state, state),
        service_overview_column_labels={"service_id": "服务编号", "status": "运行状态"},
    )

    assert "🔧 后台服务汇总" in fake_st.subheaders
    assert "📋 模块详细状态" in fake_st.subheaders
    assert fake_st.writes[0] == "运行中：1｜已停止：0｜异常：1｜总数：2"
    assert fake_st.errors == ["检测到后台服务异常（请优先处理下面这些）："]
    assert fake_st.tables
    assert any("编排器内存在未运行服务：1/2" in item for item in fake_st.warnings)
    assert "未运行服务（预览）：svc_bad" in fake_st.writes


def test_background_service_status_section_shows_raw_orchestration_when_no_service_states() -> None:
    fake_st = _RecordingStreamlit()
    raw_status = {"orchestrator_running": True}

    render_background_service_status_section(
        st=fake_st,
        services=[],
        service_states={},
        all_status=raw_status,
        humanize_service_dataframe=page._humanize_service_dataframe,
        service_state_to_cn=lambda state: state,
        service_overview_column_labels={},
    )

    assert "暂无后台服务状态（可能尚未读取到正式 background_services 配置，或服务管理器不可用）。" in fake_st.info_messages
    assert any("ServiceOrchestrator 编排状态已接入" in item for item in fake_st.info_messages)
    assert fake_st.json_values == [raw_status]


def test_trading_plan_offline_eval_section_uses_injected_team_readout_extractor() -> None:
    fake_st = _RecordingStreamlit()
    payload: dict[str, object] = {
        "generated_at": "2026-06-25T16:00:00Z",
        "window_end": "2026-06-25",
        "results": {},
    }
    seen_payload: dict[str, object] = {}

    def _extract(tp_eval):  # noqa: ANN001, ANN202
        seen_payload.update(tp_eval)
        return None

    render_trading_plan_offline_eval_section(
        st=fake_st,
        tp_eval=payload,
        text_or_dash=lambda value: str(value or "-"),
        status_text=lambda value: str(value or "-"),
        extract_team_seat_readout_from_offline_eval=_extract,
    )

    assert seen_payload == payload


def test_load_latest_rl_manual_compat_training_report_prefers_non_dry_run(tmp_path, monkeypatch) -> None:
    runtime_root = tmp_path / "runtime_data" / "tmp"
    history_dir = runtime_root / "rl_manual_compat_training"
    history_dir.mkdir(parents=True)
    (history_dir / "formal.json").write_text(
        '{"status":"success","dry_run":false,"batch_id":"formal_1","finished_at_utc":"2026-03-20T08:00:00Z"}\n',
        encoding="utf-8",
    )
    (history_dir / "dry.json").write_text(
        '{"status":"success","dry_run":true,"batch_id":"dry_1","finished_at_utc":"2026-03-20T09:00:00Z"}\n',
        encoding="utf-8",
    )
    (runtime_root / "rl_manual_compat_training_last.json").write_text(
        '{"status":"success","dry_run":true,"batch_id":"last_pointer","finished_at_utc":"2026-03-20T10:00:00Z"}\n',
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    out = page._load_latest_rl_manual_compat_training_report()

    assert out is not None
    assert out["batch_id"] == "formal_1"
    report_path = out["_report_path"]
    assert isinstance(report_path, str)
    assert report_path.endswith("runtime_data/tmp/rl_manual_compat_training/formal.json")


def test_load_latest_trader_rl_training_entries_marks_history_only_schema(
    tmp_path,
    monkeypatch,
    json_file_writer: JsonFileWriter,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    json_file_writer(
        runtime_root / "training_history.json",
        [
            {
                "trainer": "trader_rl_runtime",
                "trader_type": "stable",
                "timestamp": "2026-04-06T10:00:00Z",
                "status": "success",
                "run_id": "run_v5",
                "metadata": {"observation_schema_version": "d1_observation_v5"},
            },
            {
                "trainer": "trader_rl_runtime",
                "trader_type": "trend",
                "timestamp": "2026-11-18T11:00:00Z",
                "status": "success",
                "run_id": "run_v14",
                "metadata": {"observation_schema_version": "d1_observation_v14_execution_quantity_candidate"},
            },
        ],
    )
    monkeypatch.chdir(tmp_path)

    out = page._load_latest_trader_rl_training_entries()

    stable_entry = out["stable"]
    assert _is_json_dict(stable_entry)
    metadata = stable_entry["metadata"]
    assert _is_json_dict(metadata)
    assert metadata["observation_schema_version"] == "d1_observation_v5"
    assert metadata["observation_schema_lifecycle"] == "history_only"
    assert metadata["observation_schema_history_only"] is True

    trend_entry = out["trend"]
    trend_metadata = trend_entry["metadata"]
    assert _is_json_dict(trend_metadata)
    assert trend_metadata["observation_schema_lifecycle"] == "formal"
    assert trend_metadata["observation_schema_history_only"] is False


def test_load_latest_rl_manual_compat_training_report_prefers_newer_failed_formal_over_old_success(
    tmp_path,
    monkeypatch,
) -> None:
    runtime_root = tmp_path / "runtime_data" / "tmp"
    history_dir = runtime_root / "rl_manual_compat_training"
    history_dir.mkdir(parents=True)
    (history_dir / "formal_success.json").write_text(
        '{"status":"success","dry_run":false,"batch_id":"formal_success","finished_at_utc":"2026-03-20T08:00:00Z"}\n',
        encoding="utf-8",
    )
    (history_dir / "formal_failed.json").write_text(
        '{"status":"failed","dry_run":false,"batch_id":"formal_failed","finished_at_utc":"2026-03-20T09:00:00Z"}\n',
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    out = page._load_latest_rl_manual_compat_training_report()

    assert out is not None
    assert out["batch_id"] == "formal_failed"


def test_load_latest_rl_manual_compat_training_report_prefers_newer_failed_last_pointer(
    tmp_path,
    monkeypatch,
) -> None:
    runtime_root = tmp_path / "runtime_data" / "tmp"
    history_dir = runtime_root / "rl_manual_compat_training"
    history_dir.mkdir(parents=True)
    (history_dir / "formal_success.json").write_text(
        '{"status":"success","dry_run":false,"batch_id":"formal_success","finished_at_utc":"2026-03-20T08:00:00Z"}\n',
        encoding="utf-8",
    )
    (runtime_root / "rl_manual_compat_training_last.json").write_text(
        '{"status":"failed","dry_run":false,"batch_id":"formal_failed_last","finished_at_utc":"2026-03-20T10:00:00Z"}\n',
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    out = page._load_latest_rl_manual_compat_training_report()

    assert out is not None
    assert out["batch_id"] == "formal_failed_last"


def test_load_latest_rl_manual_compat_training_report_prefers_mainline_batch_over_evidence_latest(
    tmp_path,
    monkeypatch,
    json_file_writer: JsonFileWriter,
) -> None:
    runtime_root = tmp_path / "runtime_data" / "tmp"
    batch_dir = runtime_root / "rl_training_batch"
    json_file_writer(
        runtime_root / "rl_training_batch_last.json",
        {
            "status": "finished",
            "batch_id": "evidence_batch",
            "mode": "formal",
            "results_by_trader_type": {
                "explorer": {
                    "planned": {"meta": {"request_purpose": "explorer_same_day_current_formal_baseline_evidence"}}
                }
            },
        },
    )
    json_file_writer(
        batch_dir / "mainline.json",
        {
            "status": "finished",
            "batch_id": "mainline_batch",
            "mode": "formal",
            "results_by_trader_type": {
                "stable": {
                    "planned": {"meta": {"request_purpose": "periodic_scratch_challenger"}}
                }
            },
        },
    )
    monkeypatch.chdir(tmp_path)

    out = page._load_latest_rl_manual_compat_training_report()

    assert out is not None
    assert out["batch_id"] == "mainline_batch"
    assert str(out.get("_report_path") or "").endswith("runtime_data/tmp/rl_training_batch/mainline.json")


def test_load_latest_rl_manual_compat_training_report_ignores_explicit_smoke_latest(
    tmp_path,
    monkeypatch,
    json_file_writer: JsonFileWriter,
) -> None:
    runtime_root = tmp_path / "runtime_data" / "tmp"
    batch_dir = runtime_root / "rl_training_batch"
    json_file_writer(
        runtime_root / "rl_training_batch_last.json",
        {"status": "finished", "batch_id": "smoke_latest", "mode": "smoke"},
    )
    json_file_writer(
        batch_dir / "formal.json",
        {
            "status": "finished",
            "batch_id": "formal_batch",
            "mode": "formal",
            "results_by_trader_type": {
                "stable": {"planned": {"meta": {"request_purpose": "periodic_scratch_challenger"}}}
            },
        },
    )
    monkeypatch.chdir(tmp_path)

    out = page._load_latest_rl_manual_compat_training_report()

    assert out is not None
    assert out["batch_id"] == "formal_batch"
    assert str(out.get("_report_path") or "").endswith("runtime_data/tmp/rl_training_batch/formal.json")


def test_build_periodic_workbench_rows_includes_manual_compat_progress(monkeypatch) -> None:
    monkeypatch.setattr(page, "_load_latest_trader_rl_training_entries", lambda: {})
    monkeypatch.setattr(
        page,
        "_load_latest_rl_manual_compat_training_report",
        lambda: {
            "status": "success",
            "_report_path": "runtime_data/tmp/rl_manual_compat_training_last.json",
            "acceptance_summary": {
                "completed_traders": ["stable", "trend"],
                "quality_gate_passed_traders": ["stable", "trend"],
                "promoted_traders": ["stable"],
                "turnover_cost_ratio_mean": 0.00091,
            },
            "results_by_trader_type": {
                "stable": {"status": "done", "result": {"registry_write_applied": True}},
                "trend": {"status": "done", "result": {"registry_write_applied": False}},
            },
        },
    )
    monkeypatch.setattr(
        page,
        "_load_latest_rl_manual_compat_training_progress",
        lambda: {
            "status": "running",
            "progress_pct": 75.0,
            "eta_seconds": 5400,
            "started_at_utc": "2026-03-20T00:00:00Z",
            "_progress_path": "runtime_data/tmp/rl_manual_compat_training_progress_last.json",
        },
    )
    monkeypatch.setattr(page, "_load_active_training_tasks", lambda: [])
    monkeypatch.setattr(page, "_load_latest_market_env_training_history_entry", lambda: {})
    monkeypatch.setattr(page, "_load_latest_sector_env_training_history_entry", lambda: {})
    monkeypatch.setattr(page, "_load_market_env_daily_facts_pointer", lambda: {})
    monkeypatch.setattr(page, "_load_sector_env_calibration_snapshot", lambda: {})
    monkeypatch.setattr(page, "_try_read_json_dict", lambda _path: {})

    rows = page._build_periodic_workbench_rows(
        schedule={
            "market_env_training": "40 3 * * sun",
            "sector_env_training": "55 3 * * sun",
            "training_schedule_runner": "0 4 * * *",
            "trading_plan_offline_eval": "10 4 * * sun",
            "weekly_governance_review": "40 5 * * sun",
        },
        history_entries=[],
    )

    manual_compat = next(row for row in rows if row["job_key"] == "rl_manual_compat_training")
    assert manual_compat["last_status"] == "running"
    assert manual_compat["progress_pct"] == "75.0%"
    assert manual_compat["eta"] == "1h 30m"
    _assert_summary_contains(manual_compat, "stable", "0.000910")
    weekly_review = next(row for row in rows if row["job_key"] == "weekly_governance_review")
    assert weekly_review["frequency"] == "每周（自定义定时已启用）"


def test_build_periodic_workbench_rows_overlays_active_formal_training(monkeypatch) -> None:
    monkeypatch.setattr(page, "_load_latest_trader_rl_training_entries", lambda: {})
    monkeypatch.setattr(page, "_load_latest_rl_manual_compat_training_report", lambda: {})
    monkeypatch.setattr(page, "_load_latest_rl_manual_compat_training_progress", lambda: {})
    monkeypatch.setattr(
        page,
        "_load_active_training_tasks",
        lambda: [
            {
                "job_key": "rl_formal_training",
                "status": "running",
                "targets": ["stable", "trend"],
                "active_traders": ["trend"],
                "started_at_utc": "2026-03-22T01:00:00Z",
                "progress_pct": 50.0,
                "eta_seconds": 3600,
                "last_event": "trader_started",
                "requested_max_parallel_traders": 2,
                "profile_by_trader": {
                    "stable": {"stage1_timesteps": 50000, "stage2_timesteps": 20000},
                },
                "result_path": "runtime_data/tmp/active_training_tasks.json",
            }
        ],
    )
    monkeypatch.setattr(page, "_load_latest_market_env_training_history_entry", lambda: {})
    monkeypatch.setattr(page, "_load_latest_sector_env_training_history_entry", lambda: {})
    monkeypatch.setattr(page, "_load_market_env_daily_facts_pointer", lambda: {})
    monkeypatch.setattr(page, "_load_sector_env_calibration_snapshot", lambda: {})
    monkeypatch.setattr(page, "_try_read_json_dict", lambda _path: {})

    rows = page._build_periodic_workbench_rows(
        schedule={"training_schedule_runner": "0 4 * * *"},
        history_entries=[],
    )

    formal = next(row for row in rows if row["job_key"] == "rl_formal_training")
    assert formal["last_status"] == "running"
    weekly_review = next(row for row in rows if row["job_key"] == "weekly_governance_review")
    assert weekly_review["frequency"] == "按需（默认定时已停用）"
    assert formal["last_started_at"] == "2026-03-22T01:00:00Z"
    assert formal["progress_pct"] == "50.0%"
    assert formal["eta"] == "1h 0m"
    _assert_summary_contains(formal, "对象=stable,trend")
    assert formal["artifact_path"] == "runtime_data/tmp/active_training_tasks.json"


def test_build_periodic_workbench_rows_surfaces_market_and_sector_env_status(monkeypatch) -> None:
    monkeypatch.setattr(page, "_load_latest_trader_rl_training_entries", lambda: {})
    monkeypatch.setattr(page, "_load_latest_rl_manual_compat_training_report", lambda: {})
    monkeypatch.setattr(page, "_load_latest_rl_manual_compat_training_progress", lambda: {})
    monkeypatch.setattr(page, "_load_active_training_tasks", lambda: [])
    monkeypatch.setattr(
        page,
        "_load_latest_market_env_training_history_entry",
        lambda: {"status": "completed", "window_days": 180, "model_version_id": "market_env_train_v1"},
    )
    monkeypatch.setattr(
        page,
        "_load_latest_sector_env_training_history_entry",
        lambda: {"status": "completed", "window_days": 120, "model_version_id": "sector_env_train_v1"},
    )
    monkeypatch.setattr(
        page,
        "_load_market_env_daily_facts_pointer",
        lambda: {
            "model_version_id": "market_env_active_v2",
            "model_feature_profile": "index_core_v2",
            "model_feature_count": 12,
            "files_by_index_symbol": {
                "000001.SH": {"trade_date_max": "2026-03-22"},
            },
            "_pointer_path": "runtime_data/market_env_daily_facts_last.json",
        },
    )
    monkeypatch.setattr(
        page,
        "_load_sector_env_calibration_snapshot",
        lambda: {
            "ready": True,
            "status": "ready",
            "model_version_id": "sector_env_active_v3",
            "_snapshot_path": "runtime_data/sector_env_model_last.json",
        },
    )
    monkeypatch.setattr(page, "_try_read_json_dict", lambda _path: {})

    rows = page._build_periodic_workbench_rows(
        schedule={
            "market_env_training": "40 3 * * sun",
            "sector_env_training": "55 3 * * sun",
            "training_schedule_runner": "0 4 * * *",
        },
        history_entries=[],
    )

    market_env = next(row for row in rows if row["job_key"] == "market_env_training")
    sector_env = next(row for row in rows if row["job_key"] == "sector_env_training")
    _assert_summary_contains(
        market_env,
        "active_model=market_env_active_v2",
        "facts_latest=2026-03-22",
        "profile=index_core_v2/12维",
    )
    assert market_env["artifact_path"] == "runtime_data/market_env_daily_facts_last.json"
    _assert_summary_contains(sector_env, "calibration_ready=True", "model=sector_env_active_v3")
    assert sector_env["artifact_path"] == "runtime_data/sector_env_model_last.json"


def test_load_active_training_tasks_prunes_finished_batch(tmp_path, monkeypatch) -> None:
    runtime_root = tmp_path / "runtime_data" / "tmp"
    runtime_root.mkdir(parents=True)
    batch_dir = runtime_root / "rl_training_batch"
    batch_dir.mkdir(parents=True)
    (batch_dir / "batch_done.json").write_text(
        '{"status":"finished","finished_at_utc":"2026-03-23T10:00:00Z"}\n',
        encoding="utf-8",
    )
    (runtime_root / "active_training_tasks.json").write_text(
        (
            '{"schema_version":1,"updated_at_utc":"2026-03-23T10:00:00Z","tasks":{'
            '"rl_formal_training:batch_done":{"job_key":"rl_formal_training","task_id":"batch_done",'
            '"status":"running","targets":["stable"],"started_at_utc":"2026-03-23T09:00:00Z",'
            '"result_path":"runtime_data/tmp/rl_training_batch/batch_done.json"}}}\n'
        ),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    rows = page._load_active_training_tasks()

    assert rows == []


def test_build_periodic_non_training_workbench_rows_uses_history_facts() -> None:
    rows = page._build_periodic_non_training_workbench_rows(
        schedule={
            "daily_workflow": "30 17 * * mon-fri",
            "stock_basic_refresh": "0 10 * * sat",
            "weekly_trading_calendar_update": "50 3 * * sun",
            "weekly_sector_snapshot_update": "20 3 * * sun",
            "candidate_generation_governance": "0 6 * * sat",
            "trading_plan_offline_eval": "10 4 * * sun",
            "trade_gate_offline_compare": "30 4 1 * *",
            "weekly_governance_review": "40 5 * * sun",
        },
        history_entries=[
            {
                "task_type": "stock_price",
                "status": "completed",
                "started_at": "2026-03-19T17:30:03",
                "completed_at": "2026-03-19T18:24:56",
                "task_id": "daily_workflow_20260319_173000_data_collection",
                "_file": "daily_workflow_20260319_173000_data_collection.json",
                "metadata": {
                    "workflow_id": "daily_workflow_20260319_173000",
                    "step_name": "数据采集",
                    "download_mode": "daily",
                    "required_open_day_snapshot_gap_repair": {
                        "missing_required_total_after": 0,
                    },
                },
            },
            {
                "task_type": "trading_plan_offline_eval",
                "status": "completed",
                "started_at": "2026-03-15T04:10:05",
                "completed_at": "2026-03-15T04:54:59",
                "task_id": "offline_eval_1",
                "_file": "offline_eval_1.json",
                "metadata": {
                    "schedule_job_id": "trading_plan_offline_eval",
                },
            },
        ],
    )

    daily = next(row for row in rows if row["job_key"] == "daily_data_collection")
    assert daily["last_status"] == "completed"
    assert daily["cron"] == "30 17 * * mon-fri"
    _assert_summary_contains(daily, "缺口修复后剩余=0")

    offline_eval = next(row for row in rows if row["job_key"] == "trading_plan_offline_eval")
    assert offline_eval["last_status"] == "completed"
    _assert_summary_contains(offline_eval, "schedule_job_id=trading_plan_offline_eval")
    assert all(row["job_key"] != "moe_canary_governance" for row in rows)
    assert all(row["job_key"] != "daily_fundamental_analysis" for row in rows)


def test_format_context_hub_index_readout_file_fallback_summary() -> None:
    out = page._format_context_hub_index_readout(
        {
            "source": "file",
            "status": "missing_required_assets",
            "asset_count": 51,
            "topic_count": 10,
            "missing_required_count": 2,
        }
    )

    assert out == "file/missing_required_assets/assets=51/topics=10/missing_required=2"


def test_load_context_hub_index_readout_uses_redis_cache(monkeypatch) -> None:
    from zservices.preflight import (
        redis_readout_cache_service,
    )
    from zservices.preflight.context_hub_mongo import index_service as context_hub_mongo_index_service

    monkeypatch.setattr(
        redis_readout_cache_service,
        "readout_cache_get_json",
        lambda key: {
            "source": "mongo",
            "status": "ok",
            "asset_count": 3,
            "topic_count": 2,
            "missing_required_count": 0,
        },
    )
    monkeypatch.setattr(
        context_hub_mongo_index_service,
        "get_context_hub_mongo_collection",
        lambda: (_ for _ in ()).throw(AssertionError("should not query mongo on redis hit")),
    )

    assert page._load_context_hub_index_readout()["asset_count"] == 3


def test_load_context_hub_index_readout_sets_redis_cache_after_file_fallback(monkeypatch) -> None:
    from zservices.preflight import redis_readout_cache_service
    from zservices.preflight.asset_manifest import index_service as asset_manifest_index_service
    from zservices.preflight.context_hub_mongo import index_service as context_hub_mongo_index_service

    writes: list[tuple[str, dict[str, object]]] = []

    def _fake_cache_set_json(key: str, payload: dict[str, object]) -> bool:
        writes.append((key, payload))
        return True

    monkeypatch.setattr(redis_readout_cache_service, "readout_cache_get_json", lambda key: None)
    monkeypatch.setattr(
        redis_readout_cache_service,
        "readout_cache_set_json",
        _fake_cache_set_json,
    )
    monkeypatch.setattr(
        context_hub_mongo_index_service,
        "get_context_hub_mongo_collection",
        lambda: (_ for _ in ()).throw(RuntimeError("mongo unavailable")),
    )
    monkeypatch.setattr(
        asset_manifest_index_service,
        "generate_context_hub_manifest",
        lambda write=False: {
            "status": "ok",
            "topic_order": ["review"],
            "missing_required_assets": [],
            "assets": [{"name": "review"}],
        },
    )

    out = page._load_context_hub_index_readout()

    assert out["source"] == "file"
    assert writes[0][1]["asset_count"] == 1


def test_format_trad_data_asset_index_readout_summary() -> None:
    out = page._format_trad_data_asset_index_readout(
        {
            "source": "mongo",
            "status": "ok",
            "asset_count": 1694,
            "dataset_count": 2,
            "latest_trade_date": "20260519",
        }
    )

    assert out == "mongo/ok/assets=1694/datasets=2/latest=20260519"


def test_load_trad_data_asset_index_readout_uses_redis_cache(monkeypatch) -> None:
    from zservices.data.trad_data_asset_index import index_service as trad_data_asset_index_service
    from zservices.preflight import redis_readout_cache_service

    monkeypatch.setattr(
        redis_readout_cache_service,
        "readout_cache_get_json",
        lambda key: {
            "source": "mongo",
            "status": "ok",
            "asset_count": 5,
            "dataset_count": 2,
            "latest_trade_date": "20260520",
        },
    )
    monkeypatch.setattr(
        trad_data_asset_index_service,
        "get_trad_data_asset_index_collection",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("should not query mongo on redis hit")),
    )

    assert page._load_trad_data_asset_index_readout()["asset_count"] == 5


@pytest.mark.parametrize("failure_phase", ["connect", "query"])
@pytest.mark.parametrize("mongo_error", [ServerSelectionTimeoutError, OperationFailure])
def test_trad_data_asset_index_mongo_failure_falls_back_to_files(
    monkeypatch, failure_phase: str, mongo_error: type[Exception],
) -> None:
    from zui.services import system_overview_operations as operations

    monkeypatch.setattr(page, "_redis_readout_cache_service", None)
    closed: list[bool] = []

    class Client:
        def close(self) -> None:
            closed.append(True)

    def connect(**kwargs: object) -> tuple[Client, object]:
        if failure_phase == "connect":
            raise mongo_error("isolated_mongo_failure")
        return Client(), object()

    def query(**kwargs: object) -> dict[str, object]:
        raise mongo_error("isolated_mongo_failure")

    monkeypatch.setattr(operations, "get_trad_data_asset_index_collection", connect)
    monkeypatch.setattr(operations, "summarize_trad_data_asset_index", query)
    monkeypatch.setattr(operations, "build_trad_data_asset_documents", lambda **kwargs: [
        {"trade_date": "20261016", "dataset": "stock_behavior"},
    ])
    for _ in range(2):
        readout = page._load_trad_data_asset_index_readout()
        assert readout == {
            "source": "file", "status": "ok", "asset_count": 1,
            "dataset_count": 1, "latest_trade_date": "20261016",
        }
    assert len(closed) == (2 if failure_phase == "query" else 0)


def test_system_overview_trad_data_asset_index_readout_consumes_canonical_entry() -> None:
    tree = ast.parse(Path("zui/services/system_overview_operations.py").read_text(encoding="utf-8"))
    imported_modules = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    }

    assert "zservices.data.trad_data_asset_index.index_service" in imported_modules
    assert "zservices.data.trad_data_asset_index_service" not in imported_modules


def test_build_periodic_non_training_workbench_rows_surfaces_daily_trad_data_index(monkeypatch) -> None:
    monkeypatch.setattr(
        page,
        "_load_trad_data_asset_index_readout",
        lambda: {
            "source": "mongo",
            "status": "ok",
            "asset_count": 1694,
            "dataset_count": 2,
            "latest_trade_date": "20260519",
        },
    )
    rows = page._build_periodic_non_training_workbench_rows(
        schedule={"daily_workflow": "30 17 * * mon-fri"},
        history_entries=[
            {
                "task_type": "stock_price",
                "status": "completed",
                "started_at": "2026-05-19T17:30:00",
                "completed_at": "2026-05-19T17:40:00",
                "task_id": "daily_stock_price_1",
                "_file": "daily_stock_price_1.json",
                "metadata": {
                    "workflow_id": "daily_workflow_20260519",
                    "step_name": "data_collection",
                    "download_mode": "daily",
                    "data_collection": {"date": "2026-05-19", "success": True},
                },
            },
        ],
    )

    daily = next(row for row in rows if row["job_key"] == "daily_data_collection")
    _assert_summary_contains(
        daily,
        "date=2026-05-19",
        "trad_data_index=mongo/ok/assets=1694/datasets=2/latest=20260519",
    )


def test_build_periodic_non_training_workbench_rows_surfaces_candidate_governance_and_trade_gate_summary() -> None:
    rows = page._build_periodic_non_training_workbench_rows(
        schedule={
            "candidate_generation_governance": "0 6 * * sat",
            "trade_gate_offline_compare": "30 4 1 * *",
        },
        history_entries=[
            {
                "task_type": "candidate_generation_governance",
                "status": "completed",
                "started_at": "2026-04-18T06:00:00Z",
                "completed_at": "2026-04-18T06:02:00Z",
                "task_id": "candidate_governance_1",
                "_file": "candidate_governance_1.json",
                "metadata": {
                    "candidate_generation_governance": {
                        "env_tag": "global",
                        "dry_run": True,
                        "decision": {
                            "action": "keep_current",
                            "reason": "challenger_not_better",
                        },
                    }
                },
            },
            {
                "task_type": "trade_gate_offline_compare",
                "status": "completed",
                "started_at": "2026-04-18T04:30:00Z",
                "completed_at": "2026-04-18T04:35:00Z",
                "task_id": "trade_gate_compare_1",
                "_file": "trade_gate_compare_1.json",
                "metadata": {
                    "trade_gate_offline_compare": {
                        "window_mode": "calendar_month_last_full",
                        "window_days": 45,
                        "recommendation": "keep_shadow_only",
                        "summary": "governed slightly better but evidence insufficient",
                    }
                },
            },
        ],
    )

    candidate_row = next(row for row in rows if row["job_key"] == "candidate_generation_governance")
    _assert_summary_contains(candidate_row, "action=keep_current", "reason=challenger_not_better")

    trade_gate_row = next(row for row in rows if row["job_key"] == "trade_gate_offline_compare")
    _assert_summary_contains(trade_gate_row, "window=calendar_month_last_full/45d", "recommendation=keep_shadow_only")


def test_build_periodic_non_training_workbench_rows_marks_recovered_trader_plan_export(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        page,
        "_build_formal_plan_status_for_as_of_date",
        lambda **kwargs: {
            "today_formal_plan_status_kind": "recovered_after_failed_daily_workflow",
            "current_formal_exists": True,
        },
    )
    rows = page._build_periodic_non_training_workbench_rows(
        schedule={"daily_workflow": "30 17 * * mon-fri"},
        history_entries=[
            {
                "task_type": "trader_plan_export",
                "status": "failed",
                "started_at": "2026-06-16T17:30:00",
                "completed_at": "2026-06-16T17:35:00",
                "task_id": "daily_workflow_20260616_173000_trader_plan_export",
                "_file": "daily_workflow_20260616_173000_trader_plan_export.json",
                "metadata": {
                    "workflow_id": "daily_workflow_20260616_173000",
                    "step_name": "trader_plan_export",
                    "as_of_date": "2026-06-16",
                },
            },
        ],
    )

    daily = next(row for row in rows if row["job_key"] == "daily_trader_plan_export")
    _assert_summary_contains(
        daily,
        "as_of_date=2026-06-16",
        "formal_plan=recovered_after_failed_daily_workflow",
        "formal_exists=yes",
    )


def test_build_periodic_workbench_rows_hides_legacy_moe_entries(monkeypatch) -> None:
    monkeypatch.setattr(page, "_load_latest_trader_rl_training_entries", lambda: {})
    monkeypatch.setattr(page, "_load_latest_rl_manual_compat_training_report", lambda: {})
    monkeypatch.setattr(page, "_load_latest_rl_manual_compat_training_progress", lambda: {})
    monkeypatch.setattr(page, "_load_active_training_tasks", lambda: [])
    monkeypatch.setattr(page, "_load_latest_market_env_training_history_entry", lambda: {})
    monkeypatch.setattr(page, "_load_latest_sector_env_training_history_entry", lambda: {})
    monkeypatch.setattr(page, "_load_market_env_daily_facts_pointer", lambda: {})
    monkeypatch.setattr(page, "_load_sector_env_calibration_snapshot", lambda: {})
    monkeypatch.setattr(page, "_try_read_json_dict", lambda _path: {})

    rows = page._build_periodic_workbench_rows(
        schedule={"training_schedule_runner": "0 4 * * *"},
        history_entries=[],
    )

    assert all(row["job_key"] != "moe_training" for row in rows)


def test_render_periodic_workbench_reads_history_before_build(monkeypatch) -> None:
    recorded: dict[str, object] = {}

    monkeypatch.setattr(page, "st", _DummyStreamlit())
    monkeypatch.setattr(page, "get_data_update_schedule_config", lambda: {"training_schedule_runner": "0 4 * * *"})
    monkeypatch.setattr(
        page,
        "get_data_update_history_entries",
        lambda limit=300: [{"task_type": "stock_price", "status": "completed"}],
    )
    monkeypatch.setattr(page, "_load_active_training_tasks", lambda: [])

    def _fake_build_training(*, schedule, history_entries):  # noqa: ANN001, ANN202
        recorded["training_history_entries"] = history_entries
        return []

    def _fake_build_automation(*, schedule, history_entries):  # noqa: ANN001, ANN202
        recorded["automation_history_entries"] = history_entries
        return []

    monkeypatch.setattr(page, "_build_periodic_workbench_rows", _fake_build_training)
    monkeypatch.setattr(page, "_build_periodic_non_training_workbench_rows", _fake_build_automation)

    view = page.SystemOverviewPage.__new__(page.SystemOverviewPage)
    view._render_periodic_workbench()

    assert recorded["training_history_entries"] == [{"task_type": "stock_price", "status": "completed"}]
    assert recorded["automation_history_entries"] == [{"task_type": "stock_price", "status": "completed"}]
