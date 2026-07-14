"""
文件路径：tests/unit/zui/test_trading_plan_page_evidence_renderers.py
文件名：test_trading_plan_page_evidence_renderers.py
文件职责：保护交易计划证据页的只读展示口径。
"""

from __future__ import annotations

import importlib
from contextlib import AbstractContextManager, nullcontext
from pathlib import Path

import pytest

import zui.pages.structure_intent_display as structure_display
import zui.pages.trading_plan_page as page
from tests.fixtures.common import write_json_test_file


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_object_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_object(item) for item in value]


def _require_text(value: object) -> str:
    assert isinstance(value, str)
    return value


def _require_text_values(value: object) -> list[str]:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return [item for item in value if isinstance(item, str)]


def test_build_h2_soft_gate_ui_readout_marks_profitability_advisory_as_soft_prompt() -> None:
    raw_out = page._build_h2_soft_gate_ui_readout(
        {
            "held_action_same_direction_assist_gate": {
                "soft_gate_readout": {
                    "scope": "h2_same_direction_assist_profitability_advisory_only",
                    "profitability_gate_decision_level": "advisory",
                    "profitability_gate_advisory_level": "watch",
                    "release_mode_guidance": "observe_or_shadow_until_exposure_is_attributable",
                    "blocks_h2_readonly_assist_evidence": False,
                    "blocks_layer_2_current_phase_readonly_completion": False,
                    "must_not_read_as": ["promotion_recommendation_blocked"],
                }
            },
            "held_action_same_direction_assist_apply_candidate_compare": {
                "soft_gate_readout": {
                    "scope": "h2_apply_candidate_profitability_advisory_only",
                    "promotion_pause_is_profitability_advisory": True,
                    "profitability_gate_decision_level": "advisory",
                    "profitability_gate_advisory_level": "watch",
                    "profitability_gate_release_mode_guidance": (
                        "observe_or_shadow_until_exposure_is_attributable"
                    ),
                    "blocks_h2_apply_candidate_by_itself": False,
                    "blocks_layer_2_current_phase_readonly_completion": False,
                    "must_not_read_as": ["h2_readonly_completion_failed"],
                }
            },
        }
    )

    assert raw_out is not None
    out = _require_object(raw_out)
    assert "软提醒" in _require_text(out["headline"])
    assert "不等于 H2 只读辅助失败" in _require_text(out["headline"])
    rows = _require_object_rows(out["rows"])
    assert rows[0]["阻断只读证据"] == "否"
    assert rows[0]["阻断当前阶段完成"] == "否"
    assert rows[1]["阻断自动接线"] == "否"
    assert rows[1]["阻断当前阶段完成"] == "否"
    must_not_read_as = _require_text_values(out["must_not_read_as"])
    assert "promotion_recommendation_blocked" in must_not_read_as
    assert "h2_readonly_completion_failed" in must_not_read_as


class _FakeStreamlit:
    def __init__(self) -> None:
        self.markdowns: list[str] = []
        self.captions: list[str] = []
        self.metric_calls: list[tuple[str, str]] = []
        self.tables: list[object] = []
        self.dataframes: list[object] = []
        self.writes: list[str] = []
        self.codes: list[str] = []
        self.infos: list[str] = []

    def expander(self, *_args: object, **_kwargs: object) -> AbstractContextManager[None]:
        return nullcontext()

    def markdown(self, message: object, *_args: object, **_kwargs: object) -> None:
        self.markdowns.append(str(message))

    def caption(self, message: object, *_args: object, **_kwargs: object) -> None:
        self.captions.append(str(message))

    def metric(self, label: object, value: object, *_args: object, **_kwargs: object) -> None:
        self.metric_calls.append((str(label), str(value)))

    def columns(self, count: int) -> list[AbstractContextManager[None]]:
        return [nullcontext() for _ in range(count)]

    def table(self, payload: object, *_args: object, **_kwargs: object) -> None:
        self.tables.append(payload)

    def dataframe(self, payload: object, *_args: object, **_kwargs: object) -> None:
        self.dataframes.append(payload)

    def write(self, message: object = "", *_args: object, **_kwargs: object) -> None:
        self.writes.append(str(message))

    def code(self, message: object = "", *_args: object, **_kwargs: object) -> None:
        self.codes.append(str(message))

    def json(self, message: object = "", *_args: object, **_kwargs: object) -> None:
        self.writes.append(str(message))

    def checkbox(self, *_args: object, **_kwargs: object) -> bool:
        return False

    def success(self, *_args: object, **_kwargs: object) -> None:
        return None

    def error(self, *_args: object, **_kwargs: object) -> None:
        return None

    def info(self, message: object = "", *_args: object, **_kwargs: object) -> None:
        self.infos.append(str(message))

    def warning(self, *_args: object, **_kwargs: object) -> None:
        return None


def test_render_plan_evidence_shows_structure_intent_research_summary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    brief_path = tmp_path / "runtime_data" / "trading_plan_brief_last.json"
    write_json_test_file(
        brief_path,
        {
            "as_of_date": "2026-05-12",
            "generated_at": "2026-05-12T16:00:00+08:00",
            "structure_intent_research_summary": {
                "status": "ready",
                "mode": "phase1b_scores",
                "research_only": True,
                "formal_use_allowed": False,
                "phase1c_allowed": True,
                "score_acceptance_status": "passed",
                "window_count_ready": 6,
                "producer_task_type": "structure_intent_report_refresh",
                "score_rows": {
                    "pullback_quality": {
                        "high_bucket_sample_count": 22,
                        "very_low_bucket_sample_count": 18,
                        "mean_return_spread_5d_pct": 3.2,
                    },
                    "startup_strength": {
                        "high_bucket_sample_count": 20,
                        "very_low_bucket_sample_count": 16,
                        "mean_return_spread_5d_pct": 2.1,
                    },
                    "distribution_risk_score": {
                        "high_bucket_sample_count": 19,
                        "very_low_bucket_sample_count": 21,
                        "mean_return_spread_5d_pct": -2.4,
                    },
                    "breakdown_risk_score": {
                        "high_bucket_sample_count": 17,
                        "very_low_bucket_sample_count": 20,
                        "mean_return_spread_5d_pct": -1.8,
                    },
                },
            },
        },
    )

    fake_st = _FakeStreamlit()
    evidence_page = importlib.import_module(
        "zui.pages.trading_plan_page_modules.trading_plan_page_evidence_renderers"
    )
    monkeypatch.setattr(page, "st", fake_st, raising=True)
    monkeypatch.setattr(evidence_page, "st", fake_st, raising=True)
    monkeypatch.setattr(structure_display, "st", fake_st, raising=True)

    page.render_plan_evidence(
        full_plan={
            "_source": {"plan_path": "reports/trader_plans/2026-05-12/trading_plan_final.json"},
            "diagnostics": {"contract_validation": {"ok": True, "issues": []}},
            "signals": [],
            "trading_plan": {"orders": []},
        },
        expected_trader_types=("stable", "trend", "opportunistic", "explorer"),
    )

    assert any("Structure Intent" in item for item in fake_st.markdowns)
    assert any("结构意图（Structure Intent）" in item and "状态 `ready`" in item for item in fake_st.writes)
    assert any("高质量回踩（pullback_quality）" in item for item in fake_st.writes)
    assert any("派发风险（distribution_risk_score）" in item for item in fake_st.writes)
    assert fake_st.tables == []
    assert fake_st.dataframes
    assert any("仅研究态(research_only)=是" in item for item in fake_st.captions)


def test_render_distribution_plan_adjustment_summary_hides_missing_same_day_readout() -> None:
    readonly_panels = importlib.import_module(
        "zui.pages.trading_plan_page_modules.trading_plan_page_readonly_panels"
    )
    fake_st = _FakeStreamlit()

    readonly_panels.render_distribution_plan_adjustment_summary(
        st=fake_st,
        readout={"available": False, "status_reason": "该日期暂无盘前修订留痕。"},
        payload=None,
        compare_readout={},
        humanize_distribution_usage_boundary=lambda value: str(value),
        lookup_stock_name_for_ui=lambda symbol, _name_map: str(symbol or ""),
        load_stock_name_map_for_ui=lambda: {},
        format_money_metric=lambda value: str(value or ""),
        format_ratio_metric=lambda value: str(value or ""),
    )

    assert not any("盘前修订差异" in item for item in fake_st.markdowns)
    assert fake_st.infos == []


def test_position_sizing_reason_sheet_includes_v32_continuation_summary() -> None:
    out = page._build_position_sizing_reason_sheet(
        {
            "trading_policy": {
                "market_regime_position": {"bucket_4_state": "strong"},
                "target_cash_ratio": 0.18,
                "continuation_summary_line": (
                    "v3.2续航摘要：held=5｜strong=2｜watch=1｜slowdown_applied=1｜symbols=AAA"
                ),
            },
            "diagnostics": {
                "generation_limits": {"derived": {"target_gross_exposure_effective": 0.82}},
                "position_budget": {"total_exposure_after": 0.76, "remaining_unallocated": 0.06},
                "rebalance_scheduler": {
                    "mode_effective": "shadow",
                    "status": "ready",
                    "reason": "diagnostic_only",
                },
            },
        }
    )

    downstream_rows = _require_object_rows(out.get("downstream_rows"))
    trading_policy_row = next((row for row in downstream_rows if row.get("层") == "交易政策"), {})
    assert "v3.2续航摘要" in str(trading_policy_row.get("说明") or "")
    assert "slowdown_applied=1" in str(trading_policy_row.get("说明") or "")


def test_position_sizing_reason_sheet_reads_light_formal_boundary() -> None:
    out = page._build_position_sizing_reason_sheet(
        {
            "diagnostics": {
                "position_sizing": {
                    "mode_requested": "bayes_kelly",
                    "mode_effective": "kelly_cap_only",
                    "apply_mode_requested": "enforce",
                    "apply_mode_effective": "enforce",
                    "status": "blocked",
                    "reason": "candidate_mode_blocked_formal_mainline_no_synthetic_result",
                    "formal_boundary": {
                        "target_owner_effective": "upstream_target_position",
                        "behavior_scope_effective": "cap_shrink_fail_closed_only",
                        "successor_target_candidate_used_for_behavior": False,
                        "candidate_behavior_allowed": False,
                        "candidate_behavior_scope": "formal_mainline_blocked",
                        "candidate_mode_blocked": True,
                        "candidate_mode_blocked_output_policy": "return_original_signals",
                        "candidate_mode_blocked_reason": "candidate_mode_blocked_formal_mainline_no_synthetic_result",
                    },
                }
            }
        }
    )

    rows = _require_object_rows(out.get("decision_rows"))
    row_map = {str(row.get("字段") or ""): str(row.get("值") or "") for row in rows}
    assert row_map["请求模式"] == "Bayes/Kelly 候选缩仓模式"
    assert row_map["实际模式"] == "基础仓位上限"
    assert row_map["正式目标拥有者"] == "上游安全目标仓位（不是 PositionSizing 自己改出来的目标）"
    assert row_map["正式允许动作"] == "只允许压上限、缩仓、证据不足时阻断或保守约束"
    assert row_map["候选目标是否接管正式仓位"] == "否"
    assert row_map["Bayes候选是否允许改仓位"] == "否"
    assert row_map["Bayes候选当前边界"] == "正式主链默认拦住，不允许候选模式直接改最终仓位"
    assert row_map["Bayes候选是否被主链拦住"] == "是"
    assert row_map["Bayes候选阻断输出"] == "return_original_signals"
    assert "返回原信号" in row_map["Bayes候选阻断原因"]
    assert str(out.get("headline") or "").startswith("今天最终仓位模式：基础仓位上限")


def test_render_plan_evidence_keeps_exposure_cash_utilization_readout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_st = _FakeStreamlit()
    evidence_page = importlib.import_module(
        "zui.pages.trading_plan_page_modules.trading_plan_page_evidence_renderers"
    )
    monkeypatch.setattr(evidence_page, "st", fake_st, raising=True)

    evidence_page.render_plan_evidence(
        full_plan={
            "_source": {"plan_path": "reports/trader_plans/2026-06-22/trading_plan_final.json"},
            "diagnostics": {
                "contract_validation": {"ok": True, "issues": []},
                "generation_limits": {
                    "status": "success",
                    "derived": {
                        "target_gross_exposure_effective": 0.82,
                        "target_cash_ratio": 0.18,
                        "max_orders_per_trader_effective": 7,
                        "policy_version": "policy_v1",
                        "market_regime_position": {"bucket_4_state": "strong"},
                    },
                },
                "position_budget": {
                    "status": "success",
                    "target_exposure": 0.82,
                    "total_exposure_after": 0.76,
                    "remaining_unallocated": 0.06,
                },
            },
            "signals": [],
            "trading_plan": {"orders": []},
        },
        expected_trader_types=("stable", "trend", "opportunistic", "explorer"),
    )

    metric_map = {label: value for label, value in fake_st.metric_calls}
    assert metric_map["有效目标总仓位上限"] == "82.0%"
    assert metric_map["目标现金比例"] == "18.0%"
    assert metric_map["单 Trader 最大订单数（有效）"] == "7"
    assert metric_map["目标总仓位(预算)"] == "82.0%"
    assert metric_map["预算分配后总仓位"] == "76.0%"
    assert metric_map["未分配预算"] == "6.0%"
    assert any("资金利用率与仓位上限" in item for item in fake_st.markdowns)


def test_render_position_sizing_reason_sheet_moves_rl_research_blocks_out_of_trading_plan_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_st = _FakeStreamlit()
    evidence_page = importlib.import_module(
        "zui.pages.trading_plan_page_modules.trading_plan_page_evidence_renderers"
    )
    monkeypatch.setattr(evidence_page, "st", fake_st, raising=True)
    monkeypatch.setattr(
        evidence_page,
        "_build_position_sizing_reason_sheet",
        lambda _full_plan: {
            "headline": "test",
            "portfolio_context_guard": {"summary_line": "should stay off trading plan page"},
            "step_c_shadow_readout": {"summary_line": "should stay off trading plan page"},
        },
        raising=True,
    )

    evidence_page.render_position_sizing_reason_sheet(full_plan={})

    assert not any("RL 输入边界护栏" in item for item in fake_st.markdowns)
    assert not any("Step C 局部 shadow 验收" in item for item in fake_st.markdowns)
    assert any("RL研究专项" in item for item in fake_st.captions)


def test_team_and_diagnostics_panel_keeps_readonly_team_and_summary_sections() -> None:
    panel = importlib.import_module(
        "zui.pages.trading_plan_page_modules.trading_plan_page_evidence_team_panel"
    )
    fake_st = _FakeStreamlit()

    panel.render_team_and_diagnostics_panel(
        st=fake_st,
        full_plan={"date": "2026-07-14", "plan_metadata": {"trader_type": "stable"}},
        src={},
        diagnostics={
            "team_contributions": {"by_trader": [{"trader": "stable", "weight_used": 0.6, "contribution_pct": 0.5, "symbol_count": 2}]},
            "evolution_monitor": {"status": "ok", "count": 1},
        },
        signals=[],
        trader_evidence={},
        plan_path="reports/trader_plans/2026-07-14/trading_plan_final.json",
        expected_trader_types=("stable", "trend", "opportunistic", "explorer"),
        build_team_seat_risk_readout=lambda _diagnostics: {"same_symbol_count": 0, "crowded_industry_count": 0, "crowded_theme_count": 0, "limited_count": 0, "frozen_count": 0},
        build_trader_team_seat_feedback_rows=lambda _diagnostics: [],
        build_single_trader_seat_state_action_readout=lambda _trader, _summary: None,
        build_seat_state_snapshot_readout=lambda _evidence: None,
        humanize_executable_orders_reason=lambda reason: reason or "",
    )

    assert any("团队协作与仓位风险" in item for item in fake_st.markdowns)
    assert any("各 Trader 观点贡献" in item for item in fake_st.markdowns)
    assert any("诊断摘要" in item for item in fake_st.markdowns)
    assert ("同票拥挤", "0") in fake_st.metric_calls
    assert any(isinstance(table, list) and any(row.get("模块") == "进化监控（monitoring-only）" for row in table if isinstance(row, dict)) for table in fake_st.tables)
