"""
文件路径：tests/unit/zui/test_trading_plan_page_evidence_renderers.py
文件名：test_trading_plan_page_evidence_renderers.py
文件职责：保护交易计划证据页的只读展示口径。
"""

from __future__ import annotations

import json
from contextlib import nullcontext
from pathlib import Path

import zui.pages.structure_intent_display as structure_display
import zui.pages.trading_plan_page_modules.trading_plan_page_evidence_renderers as page
from zui.pages.trading_plan_page_modules.trading_plan_page_evidence_renderers import (
    _build_h2_soft_gate_ui_readout,
    _build_position_sizing_reason_sheet,
    render_plan_evidence,
)


def test_build_h2_soft_gate_ui_readout_marks_profitability_advisory_as_soft_prompt() -> None:
    out = _build_h2_soft_gate_ui_readout(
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

    assert out is not None
    assert "软提醒" in out["headline"]
    assert "不等于 H2 只读辅助失败" in out["headline"]
    assert out["rows"][0]["阻断只读证据"] == "否"
    assert out["rows"][0]["阻断当前阶段完成"] == "否"
    assert out["rows"][1]["阻断自动接线"] == "否"
    assert out["rows"][1]["阻断当前阶段完成"] == "否"
    assert "promotion_recommendation_blocked" in out["must_not_read_as"]
    assert "h2_readonly_completion_failed" in out["must_not_read_as"]


class _FakeStreamlit:
    def __init__(self) -> None:
        self.markdowns: list[str] = []
        self.captions: list[str] = []
        self.metric_calls: list[tuple[str, str]] = []
        self.tables: list[object] = []
        self.dataframes: list[object] = []
        self.writes: list[str] = []
        self.codes: list[str] = []

    def expander(self, *_args, **_kwargs):
        return nullcontext()

    def markdown(self, message, *_args, **_kwargs) -> None:  # noqa: ANN001
        self.markdowns.append(str(message))

    def caption(self, message, *_args, **_kwargs) -> None:  # noqa: ANN001
        self.captions.append(str(message))

    def metric(self, label, value, *_args, **_kwargs) -> None:  # noqa: ANN001
        self.metric_calls.append((str(label), str(value)))

    def columns(self, count: int):  # noqa: ANN001
        return [nullcontext() for _ in range(count)]

    def table(self, payload, *_args, **_kwargs) -> None:  # noqa: ANN001
        self.tables.append(payload)

    def dataframe(self, payload, *_args, **_kwargs) -> None:  # noqa: ANN001
        self.dataframes.append(payload)

    def write(self, message="", *_args, **_kwargs) -> None:  # noqa: ANN001
        self.writes.append(str(message))

    def code(self, message="", *_args, **_kwargs) -> None:  # noqa: ANN001
        self.codes.append(str(message))

    def checkbox(self, *_args, **_kwargs) -> bool:
        return False

    def success(self, *_args, **_kwargs) -> None:
        return None

    def error(self, *_args, **_kwargs) -> None:
        return None

    def info(self, *_args, **_kwargs) -> None:
        return None


def test_render_plan_evidence_shows_structure_intent_research_summary(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    brief_path = tmp_path / "runtime_data" / "trading_plan_brief_last.json"
    brief_path.parent.mkdir(parents=True, exist_ok=True)
    brief_path.write_text(
        json.dumps(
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
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    fake_st = _FakeStreamlit()
    monkeypatch.setattr(page, "st", fake_st, raising=True)
    monkeypatch.setattr(structure_display, "st", fake_st, raising=True)

    render_plan_evidence(
        full_plan={
            "_source": {"plan_path": "reports/trader_plans/2026-05-12/trading_plan_default.json"},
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
    assert any("research_only=True" in item for item in fake_st.captions)


def test_position_sizing_reason_sheet_includes_v32_continuation_summary() -> None:
    out = _build_position_sizing_reason_sheet(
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

    downstream_rows = out.get("downstream_rows") if isinstance(out.get("downstream_rows"), list) else []
    trading_policy_row = next((row for row in downstream_rows if row.get("层") == "交易政策"), {})
    assert "v3.2续航摘要" in str(trading_policy_row.get("说明") or "")
    assert "slowdown_applied=1" in str(trading_policy_row.get("说明") or "")
