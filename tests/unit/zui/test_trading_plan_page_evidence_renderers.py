"""
文件路径：tests/unit/zui/test_trading_plan_page_evidence_renderers.py
文件名：test_trading_plan_page_evidence_renderers.py
文件职责：保护交易计划证据页的只读展示口径。
"""

from __future__ import annotations

from zui.pages.trading_plan_page_modules.trading_plan_page_evidence_renderers import (
    _build_h2_soft_gate_ui_readout,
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
