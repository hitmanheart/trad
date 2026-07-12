"""
文件路径：tests/unit/test_evaluation_asset_manifest_service.py
文件名：test_evaluation_asset_manifest_service.py
文件职责：保护统一评价入口地图服务的最小契约，避免后续再造平行评估入口。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import get_type_hints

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


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_object_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_object(item) for item in value]


def _require_texts(value: object) -> list[str]:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return [item for item in value if isinstance(item, str)]


def _write_json(path: Path, payload: dict[str, object]) -> None:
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
    assert _require_texts(manifest["recommended_read_order"])[:2] == ["trading_plan_offline_eval", "promotion_evidence"]
    assert manifest["missing_required_assets"] == []
    question_guides = _require_object_rows(manifest["question_guides"])
    formal_guide = question_guides[0]
    assert _require_texts(formal_guide["read_first"]) == ["trading_plan_offline_eval", "promotion_evidence"]
    assert _require_texts(formal_guide["rootcause_layers"]) == ["formal_evaluation", "cognitive_review"]
    assert formal_guide["why_this_order"]
    formal_explain_order = _require_object_rows(formal_guide["explain_order"])
    assert _require_texts(formal_explain_order[0]["asset_keys"]) == [
        "trading_plan_offline_eval",
        "promotion_evidence",
    ]
    training_guide = question_guides[1]
    assert _require_texts(training_guide["then_read"]) == ["review_case_pack", "paper_trading_feedback"]
    training_explain_order = _require_object_rows(training_guide["explain_order"])
    assert training_explain_order[0]["label"] == "先看训练侧直接信号"
    assert _require_texts(training_guide["read_first"])[:4] == ["rl_attribution", "stock_selection_quality", "style_fit_shadow_report", "held_action_score_report"]
    training_assets = _require_object_rows(training_guide["resolved_assets"])
    assert training_assets[0]["key"] == "rl_attribution"
    assert _require_texts(training_explain_order[0]["asset_keys"])[:4] == [
        "rl_attribution",
        "stock_selection_quality",
        "style_fit_shadow_report",
        "held_action_score_report",
    ]
    assert _require_texts(training_explain_order[2]["asset_keys"])[:6] == [
        "rl_attribution",
        "stock_selection_quality",
        "style_fit_shadow_report",
        "held_action_score_report",
        "stock_selection_quality_weekly_rollup",
        "stock_selection_quality_regime_slice",
    ]
    assert _require_texts(training_explain_order[0]["asset_keys"])[0] == "rl_attribution"
    appendix_references = _require_object_rows(training_guide["case_pack_appendix_references"])
    assert appendix_references[0]["key"] == "rl_training_homogeneity"
    profit_guide = question_guides[2]
    assert _require_texts(profit_guide["read_first"]) == ["trading_plan_offline_eval", "promotion_evidence", "profit_path_diagnostics"]
    assert _require_texts(profit_guide["rootcause_layers"]) == [
        "formal_evaluation",
        "upstream_selection",
        "posterior_sizing",
        "team_gate",
        "execution_constraints",
        "cognitive_review",
    ]
    profit_explain_order = _require_object_rows(profit_guide["explain_order"])
    assert _require_texts(profit_explain_order[1]["asset_keys"]) == ["profit_path_diagnostics"]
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
    question_guides = _require_object_rows(manifest["question_guides"])
    training_guide = question_guides[1]
    assert _require_texts(training_guide["read_first"])[:4] == ["rl_attribution", "stock_selection_quality", "style_fit_shadow_report", "held_action_score_report"]
    assert training_guide["case_pack_appendix_references"] == []
    assert training_guide["explain_order"] == []
    assert (output_root / "evaluation" / "evaluation_asset_manifest_last.json").exists()
