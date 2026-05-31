"""
文件路径：tests/unit/test_held_action_same_direction_assist_apply_candidate_compare_service.py
文件名：test_held_action_same_direction_assist_apply_candidate_compare_service.py
文件职责：保护 held_action_score H2 apply_candidate compare 审批卡的固定状态机契约。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from zservices.preflight.held_action_same_direction_assist_apply_candidate_compare_service import (
    build_minimal_same_direction_assist_apply_candidate_compare_evidence,
    generate_held_action_same_direction_assist_apply_candidate_compare,
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_gate_inputs(runtime_root: Path, *, promotion_decision: str = "continue_observe") -> None:
    _write_json(
        runtime_root / "tmp" / "held_action_formal_candidate_evidence_last.json",
        {
            "status": "ok",
            "evidence_mode": "formal_candidate",
            "formal_use_allowed": False,
            "same_direction_assist_stage": "h1_formal_candidate",
            "summary": {"headline": "stable 已具备 H2 候选"},
            "h2_readiness_summary": {
                "current_stage": "h1_formal_candidate",
                "next_stage": "h2_same_direction_assist",
                "uniform_contract_required": True,
                "apply_mode": "auto_when_compare_passed",
                "eligible_trader_count": 1,
                "eligible_traders": ["stable"],
                "blocked_traders": ["trend", "opportunistic", "explorer"],
            },
            "same_direction_assist_readiness_by_trader": {
                "stable": {
                    "same_direction_assist_stage": "h2_candidate",
                    "h2_candidate": True,
                    "formal_disabled_with_reason": "system_level_apply_not_requested",
                    "model_readiness": "trained",
                    "held_action_count": 8,
                    "same_direction_count": 5,
                    "formal_candidate_allowed_count": 4,
                    "same_direction_rate": 0.625,
                    "formal_candidate_allowed_rate": 0.5,
                }
            },
        },
    )
    _write_json(
        runtime_root / "trading_plan_offline_eval_last.json",
        {
            "window_end": "2026-03-28",
            "results": {
                "stable__20": {
                    "trader_type": "stable",
                    "horizon": 20,
                    "candidate": {"metrics": {"success": True, "total_return": 0.08}},
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.05}}},
                }
            },
        },
    )
    _write_json(
        runtime_root / "promotion_evidence_last.json",
        {
            "recommendation": {"decision": promotion_decision, "reason": "baseline_watch", "blockers": []},
            "profitability_gate": {"status": "pass"},
            "execution_sanity": {"status": "pass"},
        },
    )
    _write_json(
        runtime_root / "profit_path_diagnostics_last.json",
        {
            "scene_type": "official_offline_eval_latest",
            "window_end": "2026-03-28",
            "results": {"loss_layer_summary": {"dominant_loss_layers": []}},
        },
    )


def test_generate_compare_defaults_to_pending_when_compare_not_run(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    _write_gate_inputs(runtime_root)

    out = generate_held_action_same_direction_assist_apply_candidate_compare(
        input_root=runtime_root,
        output_root=runtime_root,
        write=True,
    )

    assert out["system_review_status"] == "pending"
    assert out["formal_apply_candidate_allowed"] is False
    assert out["blocking_reason"] == "same_direction_assist_apply_candidate_compare_not_run"
    assert out["artifacts"]["last_path"].endswith(
        "runtime_data/tmp/held_action_same_direction_assist_apply_candidate_compare_last.json"
    )
    saved = json.loads(
        (runtime_root / "tmp" / "held_action_same_direction_assist_apply_candidate_compare_last.json").read_text(
            encoding="utf-8"
        )
    )
    assert saved["artifacts"]["history_dir"].endswith(
        "runtime_data/tmp/held_action_same_direction_assist_apply_candidate_compare_history"
    )


def test_generate_compare_marks_passed_when_compare_and_system_gate_are_clean(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    compare_path = tmp_path / "compare_ok.json"
    _write_gate_inputs(runtime_root)
    _write_json(
        compare_path,
        {
            "status": "ok",
            "compare_scope": "same_direction_assist_apply_candidate",
            "structural_contract_ok": True,
            "mainline_semantics_ok": True,
            "attribution_explained": True,
            "new_execution_failures": False,
            "new_drawdown_regression": False,
            "new_turnover_cost_regression": False,
            "new_dominant_loss_layers": [],
            "warning_flags": [],
            "evidence_refs": {"compare_trace": "runtime_data/tmp/demo_compare.json"},
        },
    )

    out = generate_held_action_same_direction_assist_apply_candidate_compare(
        input_root=runtime_root,
        output_root=runtime_root,
        compare_evidence_path=compare_path,
        write=False,
    )

    assert out["system_review_status"] == "passed"
    assert out["formal_apply_candidate_allowed"] is True
    assert out["blocking_reason"] == ""


def test_generate_compare_treats_promotion_pause_as_h2_advisory_when_compare_is_safe(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    compare_path = tmp_path / "compare_ok.json"
    _write_gate_inputs(runtime_root, promotion_decision="propose_pause_and_investigate")
    _write_json(
        compare_path,
        {
            "status": "ok",
            "compare_scope": "same_direction_assist_apply_candidate",
            "structural_contract_ok": True,
            "mainline_semantics_ok": True,
            "attribution_explained": True,
        },
    )

    out = generate_held_action_same_direction_assist_apply_candidate_compare(
        input_root=runtime_root,
        output_root=runtime_root,
        compare_evidence_path=compare_path,
        write=False,
    )

    assert out["system_review_status"] == "passed"
    assert out["formal_apply_candidate_allowed"] is True
    assert out["blocking_reason"] == ""
    assert "promotion_recommendation_advisory" in out["soft_warnings"]


def test_generate_compare_softens_legacy_profitability_pause_when_gate_is_advisory(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    compare_path = tmp_path / "compare_ok.json"
    _write_gate_inputs(runtime_root, promotion_decision="propose_pause_and_investigate")
    promotion_path = runtime_root / "promotion_evidence_last.json"
    promotion_payload = json.loads(promotion_path.read_text(encoding="utf-8"))
    promotion_payload["recommendation"]["reason"] = "profitability_gate_failed"
    promotion_payload["profitability_gate"] = {
        "status": "fail",
        "reason": "candidate_worse_than_equal_weight: horizons=[20]",
        "decision_level": "advisory",
        "attribution_status": "ready",
        "advisory_level": "critical",
        "release_mode_guidance": "manual_review_or_canary_only",
        "blocks_formal_capital_action": False,
        "blocks_readonly_diagnostics": False,
    }
    _write_json(promotion_path, promotion_payload)
    _write_json(
        compare_path,
        {
            "status": "ok",
            "compare_scope": "same_direction_assist_apply_candidate",
            "structural_contract_ok": True,
            "mainline_semantics_ok": True,
            "attribution_explained": True,
            "new_execution_failures": False,
            "new_drawdown_regression": False,
            "new_turnover_cost_regression": False,
            "new_dominant_loss_layers": [],
        },
    )

    out = generate_held_action_same_direction_assist_apply_candidate_compare(
        input_root=runtime_root,
        output_root=runtime_root,
        compare_evidence_path=compare_path,
        write=False,
    )

    assert out["system_review_status"] == "passed"
    assert out["formal_apply_candidate_allowed"] is True
    assert out["blocking_reason"] == ""
    assert "promotion_recommendation_blocked" not in out["hard_blockers"]
    assert "legacy_profitability_gate_failed_softened" in out["soft_warnings"]
    soft_gate = out["soft_gate_readout"]
    assert soft_gate["scope"] == "h2_apply_candidate_profitability_advisory_only"
    assert soft_gate["promotion_pause_is_profitability_advisory"] is True
    assert soft_gate["profitability_gate_decision_level"] == "advisory"
    assert soft_gate["profitability_gate_advisory_level"] == "critical"
    assert soft_gate["profitability_gate_release_mode_guidance"] == "manual_review_or_canary_only"
    assert soft_gate["blocks_h2_apply_candidate_by_itself"] is False
    assert soft_gate["blocks_layer_2_current_phase_readonly_completion"] is False
    assert "promotion_recommendation_blocked" in soft_gate["must_not_read_as"]


def test_generate_compare_treats_profit_path_dominant_losses_as_h2_advisory(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    compare_path = tmp_path / "compare_ok.json"
    _write_gate_inputs(runtime_root)
    _write_json(
        runtime_root / "profit_path_diagnostics_last.json",
        {
            "scene_type": "official_offline_eval_latest",
            "window_end": "2026-03-28",
            "results": {
                "loss_layer_summary": {
                    "dominant_loss_layers": ["upstream_selection_loss", "team_gate_loss"],
                }
            },
        },
    )
    _write_json(
        compare_path,
        {
            "status": "ok",
            "compare_scope": "same_direction_assist_apply_candidate",
            "structural_contract_ok": True,
            "mainline_semantics_ok": True,
            "attribution_explained": True,
            "new_execution_failures": False,
            "new_drawdown_regression": False,
            "new_turnover_cost_regression": False,
            "new_dominant_loss_layers": ["upstream_selection_loss"],
        },
    )

    out = generate_held_action_same_direction_assist_apply_candidate_compare(
        input_root=runtime_root,
        output_root=runtime_root,
        compare_evidence_path=compare_path,
        write=False,
    )

    assert out["system_review_status"] == "passed"
    assert out["formal_apply_candidate_allowed"] is True
    assert out["blocking_reason"] == ""
    assert "profit_path_has_dominant_loss_layers" not in out["hard_blockers"]
    assert "compare_new_dominant_loss_layers" not in out["compare_failures"]
    assert "profit_path_has_dominant_loss_layers" in out["soft_warnings"]
    assert "compare_new_dominant_loss_layers" in out["soft_warnings"]


def test_generate_compare_marks_failed_when_compare_adds_new_drawdown_regression(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    compare_path = tmp_path / "compare_failed.json"
    _write_gate_inputs(runtime_root)
    _write_json(
        compare_path,
        {
            "status": "ok",
            "compare_scope": "same_direction_assist_apply_candidate",
            "structural_contract_ok": True,
            "mainline_semantics_ok": True,
            "attribution_explained": True,
            "new_drawdown_regression": True,
        },
    )

    out = generate_held_action_same_direction_assist_apply_candidate_compare(
        input_root=runtime_root,
        output_root=runtime_root,
        compare_evidence_path=compare_path,
        write=False,
    )

    assert out["system_review_status"] == "failed"
    assert out["formal_apply_candidate_allowed"] is False
    assert out["blocking_reason"] == "compare_new_drawdown_regression"


def test_build_minimal_compare_evidence_uses_existing_gate_without_enabling_formal_action(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    _write_gate_inputs(runtime_root)

    evidence = build_minimal_same_direction_assist_apply_candidate_compare_evidence(
        input_root=runtime_root,
        output_root=runtime_root,
        write=True,
    )

    assert evidence["status"] == "ok"
    assert evidence["compare_scope"] == "same_direction_assist_apply_candidate"
    assert evidence["structural_contract_ok"] is True
    assert evidence["mainline_semantics_ok"] is True
    assert evidence["attribution_explained"] is True
    assert evidence["new_execution_failures"] is False
    assert evidence["new_drawdown_regression"] is False
    assert evidence["new_turnover_cost_regression"] is False
    assert evidence["new_dominant_loss_layers"] == []
    assert evidence["readout"]["formal_use_allowed"] is False
    assert "auto_enable_apply_candidate" in evidence["consumer_boundaries"]["forbidden"]
    assert (runtime_root / "tmp" / "held_action_same_direction_assist_apply_candidate_compare_evidence_last.json").exists()


def test_generate_compare_reuses_official_system_evidence_when_research_root_missing_system_snapshots(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    runtime_root = tmp_path / "runtime_data"
    research_root = runtime_root / "test" / "stable_research"
    compare_path = tmp_path / "compare_ok.json"
    _write_gate_inputs(runtime_root)
    held_payload = json.loads(
        (runtime_root / "tmp" / "held_action_formal_candidate_evidence_last.json").read_text(encoding="utf-8")
    )
    _write_json(research_root / "tmp" / "held_action_formal_candidate_evidence_last.json", held_payload)
    _write_json(
        compare_path,
        {
            "status": "ok",
            "compare_scope": "same_direction_assist_apply_candidate",
            "structural_contract_ok": True,
            "mainline_semantics_ok": True,
            "attribution_explained": True,
        },
    )

    out = generate_held_action_same_direction_assist_apply_candidate_compare(
        input_root=research_root,
        output_root=research_root,
        compare_evidence_path=compare_path,
        write=False,
    )

    assert out["system_review_status"] == "passed"
    assert out["formal_apply_candidate_allowed"] is True
    assert out["evidence_refs"]["held_action_formal_candidate_evidence"].endswith(
        "runtime_data/test/stable_research/tmp/held_action_formal_candidate_evidence_last.json"
    )
    assert out["evidence_refs"]["trading_plan_offline_eval"].endswith("runtime_data/trading_plan_offline_eval_last.json")
    assert out["evidence_refs"]["promotion_evidence"].endswith("runtime_data/promotion_evidence_last.json")
    assert out["evidence_refs"]["profit_path_diagnostics"].endswith("runtime_data/profit_path_diagnostics_last.json")
