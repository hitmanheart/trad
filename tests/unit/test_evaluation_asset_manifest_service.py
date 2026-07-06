"""
文件路径：tests/unit/test_evaluation_asset_manifest_service.py
文件名：test_evaluation_asset_manifest_service.py
文件职责：保护统一评价入口地图服务的最小契约，避免后续再造平行评估入口。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, get_type_hints

from zservices.preflight.evaluation_asset_manifest_service import (
    _ASSET_SPECS,
    _build_question_guides,
    _extract_as_of_date,
    generate_evaluation_asset_manifest,
)
from zservices.preflight.held_action_score_report_service import (
    OUT_LAST_RELATIVE_PATH as HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
)
from zservices.preflight.style_fit_shadow_report_service import OUT_LAST_RELATIVE_PATH as STYLE_FIT_OUT_LAST_RELATIVE_PATH


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_evaluation_asset_manifest_specs_and_question_guides_are_typed() -> None:
    as_of_hints = get_type_hints(_extract_as_of_date)
    guide_hints = get_type_hints(_build_question_guides)

    assert _ASSET_SPECS[0]["key"] == "trading_plan_offline_eval"
    assert isinstance(_ASSET_SPECS[0]["snapshot_path"], Path)
    assert _ASSET_SPECS[0]["required"] is True
    assert as_of_hints["return"] is str
    assert guide_hints["assets"].__args__[0].__name__ == "EvaluationAssetRow"


def test_generate_evaluation_asset_manifest_reads_formal_assets_and_writes_test_root(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = input_root / "test"

    _write_json(
        input_root / "trading_plan_offline_eval_last.json",
        {"as_of_date": "2026-03-29", "offline_eval": {"candidate": {"metrics": {"total_return": 0.1}}}},
    )
    _write_json(
        input_root / "promotion_evidence_last.json",
        {"as_of_date": "2026-03-29", "promotion_decision": {"reason": "observe_more"}},
    )
    _write_json(
        input_root / "review" / "review_case_pack_last.json",
        {
            "case_meta": {"as_of_date": "2026-03-29", "source_lane": "real"},
            "governance_summary": {
                "analysis_appendix_references": [
                    {
                        "key": "rl_training_homogeneity",
                        "category": "training_explainer",
                        "snapshot_path": "runtime_data/tmp/rl_training_homogeneity_last.json",
                        "as_of_date": "2026-03-29",
                        "summary": "训练同质化摘要",
                        "usage_boundary": "只读研究解释",
                    }
                ]
            },
        },
    )
    _write_json(
        input_root / "review" / "review_memory_last.json",
        {"as_of_date": "2026-03-29", "active_experience_warnings": [{"code": "x"}]},
    )
    _write_json(
        input_root / "review" / "strategy_quality_last.json",
        {"as_of_date": "2026-03-29", "summary": {"primary_focus_code": "x"}},
    )
    _write_json(
        input_root / "stock_selection_quality_last.json",
        {
            "as_of_date": "2026-03-29",
            "source": "candidate_history_live_scores",
            "by_trader": {"stable": {"status": "ready"}},
        },
    )
    _write_json(
        input_root / STYLE_FIT_OUT_LAST_RELATIVE_PATH,
        {"as_of_date": "2026-03-29", "status": "ok", "evidence_mode": "shadow"},
    )
    _write_json(
        input_root / HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
        {"as_of_date": "2026-03-29", "status": "ok", "evidence_mode": "shadow"},
    )
    _write_json(
        input_root / "rl_attribution_last.json",
        {"as_of_date": "2026-03-29", "status": "ok"},
    )
    _write_json(
        input_root / "profit_path_diagnostics_last.json",
        {"as_of_date": "2026-03-29", "status": "ok"},
    )
    _write_json(
        input_root / "stock_selection_quality_weekly_rollup_last.json",
        {"as_of_date": "2026-03-29", "status": "ok"},
    )
    _write_json(
        input_root / "stock_selection_quality_regime_slice_last.json",
        {"as_of_date": "2026-03-29", "status": "ok"},
    )
    _write_json(
        input_root / "stock_selection_factor_governance_last.json",
        {"as_of_date": "2026-03-29", "status": "ok"},
    )

    manifest = generate_evaluation_asset_manifest(
        input_root=input_root,
        output_root=output_root,
        write=True,
    )

    assert manifest["status"] == "ok"
    assert manifest["read_only"] is True
    assert manifest["as_of_date"] == "2026-03-29"
    assert manifest["recommended_read_order"][:2] == ["trading_plan_offline_eval", "promotion_evidence"]
    assert manifest["missing_required_assets"] == []
    assert manifest["question_guides"][0]["read_first"] == ["trading_plan_offline_eval", "promotion_evidence"]
    assert manifest["question_guides"][0]["rootcause_layers"] == ["formal_evaluation", "cognitive_review"]
    assert manifest["question_guides"][0]["why_this_order"]
    assert manifest["question_guides"][0]["explain_order"][0]["asset_keys"] == [
        "trading_plan_offline_eval",
        "promotion_evidence",
    ]
    training_guide = manifest["question_guides"][1]
    assert training_guide["then_read"] == ["review_case_pack", "paper_trading_feedback"]
    assert training_guide["explain_order"][0]["label"] == "先看训练侧直接信号"
    assert training_guide["read_first"][:4] == ["rl_attribution", "stock_selection_quality", "style_fit_shadow_report", "held_action_score_report"]
    assert training_guide["resolved_assets"][0]["key"] == "rl_attribution"
    assert training_guide["explain_order"][0]["asset_keys"][:4] == [
        "rl_attribution",
        "stock_selection_quality",
        "style_fit_shadow_report",
        "held_action_score_report",
    ]
    assert training_guide["explain_order"][2]["asset_keys"][:6] == [
        "rl_attribution",
        "stock_selection_quality",
        "style_fit_shadow_report",
        "held_action_score_report",
        "stock_selection_quality_weekly_rollup",
        "stock_selection_quality_regime_slice",
    ]
    assert training_guide["explain_order"][0]["asset_keys"][0] == "rl_attribution"
    assert training_guide["case_pack_appendix_references"][0]["key"] == "rl_training_homogeneity"
    profit_guide = manifest["question_guides"][2]
    assert profit_guide["read_first"] == ["trading_plan_offline_eval", "promotion_evidence", "profit_path_diagnostics"]
    assert profit_guide["rootcause_layers"] == [
        "formal_evaluation",
        "upstream_selection",
        "posterior_sizing",
        "team_gate",
        "execution_constraints",
        "cognitive_review",
    ]
    assert profit_guide["explain_order"][1]["asset_keys"] == ["profit_path_diagnostics"]
    assert (output_root / "evaluation" / "evaluation_asset_manifest_last.json").exists()
    assert not (input_root / "evaluation" / "evaluation_asset_manifest_last.json").exists()


def test_generate_evaluation_asset_manifest_marks_missing_required_assets(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = input_root / "test"

    _write_json(
        input_root / "trading_plan_offline_eval_last.json",
        {"as_of_date": "2026-03-29"},
    )

    manifest = generate_evaluation_asset_manifest(
        input_root=input_root,
        output_root=output_root,
        write=True,
    )

    assert manifest["status"] == "missing_required_assets"
    assert manifest["missing_required_assets"] == [
        "promotion_evidence",
        "review_case_pack",
        "review_memory",
        "strategy_quality",
    ]
    assert manifest["question_guides"][1]["read_first"][:4] == ["rl_attribution", "stock_selection_quality", "style_fit_shadow_report", "held_action_score_report"]
    assert manifest["question_guides"][1]["case_pack_appendix_references"] == []
    assert manifest["question_guides"][1]["explain_order"] == []
    assert (output_root / "evaluation" / "evaluation_asset_manifest_last.json").exists()
