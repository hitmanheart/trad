"""
文件路径：tests/unit/test_structure_intent_research_readout_service.py
文件名：test_structure_intent_research_readout_service.py
文件职责：验证结构意图 research-only 摘要不会被误读为正式交易或正式 LGBM 接线结论。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import get_type_hints

from share.utils.structure_intent_runtime_resolver import FULLSCOPE_RELATIVE_PATH
from zservices.preflight.structure_intent_research_readout_service import (
    OUT_LAST_RELATIVE_PATH,
    _current_candidate_readout,
    _score_recommendation,
    generate_structure_intent_research_readout,
)
from zservices.preflight.style_fit_shadow_report_service import OUT_LAST_RELATIVE_PATH as STYLE_FIT_OUT_LAST_RELATIVE_PATH


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _required_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return value


def _required_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return value


def _required_bool(value: object) -> bool:
    assert isinstance(value, bool)
    return value


def test_structure_intent_research_readout_helpers_are_typed() -> None:
    readout_hints = get_type_hints(_current_candidate_readout)
    recommendation_hints = get_type_hints(_score_recommendation)

    readout = _current_candidate_readout(
        {
            "per_trader": {
                "stable": {
                    "top_candidate_count": 1,
                    "structure_candidate_readout_counts": {
                        "pullback_confirmed": 1,
                        "distribution_risk_warning": 0,
                        "mixed_structure": 0,
                        "insufficient_structure_evidence": 0,
                    },
                }
            }
        }
    )
    recommendation = _score_recommendation(
        {
            "pullback_quality": {
                "high_minus_low_return_diff": 0.04,
                "path_stat_confidence": 0.9,
            },
            "distribution_risk_score": {
                "high_minus_low_return_diff": -0.03,
                "path_stat_confidence": 0.8,
            },
        }
    )

    assert readout_hints["return"].__name__ == "StructureIntentCurrentCandidateReadout"
    assert recommendation_hints["return"].__name__ == "StructureIntentDeeperCandidateRecommendation"
    assert readout["candidate_count"] == 1
    assert readout["by_trader"][0]["trader_type"] == "stable"
    assert recommendation["status"] == "worth_lgbm_stock_selection_research_candidate"
    assert "formal_lgbm_feature_enabled" in recommendation["must_not_read_as"]
    assert "trading_signal" in recommendation["must_not_read_as"]


def test_generate_structure_intent_research_readout_marks_deeper_candidate_when_scores_are_stable(
    tmp_path: Path,
) -> None:
    input_root = tmp_path / "runtime_data"
    _write_json(
        input_root / FULLSCOPE_RELATIVE_PATH,
        {
            "results": {
                "score_acceptance_read": {
                    "score_rows": {
                        "pullback_quality": {
                            "high_minus_low_return_diff": 0.04,
                            "path_stat_confidence": 0.9,
                        },
                        "distribution_risk_score": {
                            "high_minus_low_return_diff": -0.03,
                            "path_stat_confidence": 0.8,
                        },
                    }
                }
            }
        },
    )
    _write_json(
        input_root / STYLE_FIT_OUT_LAST_RELATIVE_PATH,
        {
            "per_trader": {
                "stable": {
                    "top_candidate_count": 2,
                    "structure_candidate_readout_counts": {
                        "pullback_confirmed": 1,
                        "distribution_risk_warning": 0,
                        "mixed_structure": 1,
                        "insufficient_structure_evidence": 0,
                    },
                },
                "trend": {
                    "top_candidate_count": 1,
                    "structure_candidate_readout_counts": {
                        "pullback_confirmed": 0,
                        "distribution_risk_warning": 1,
                        "mixed_structure": 0,
                        "insufficient_structure_evidence": 0,
                    },
                },
            }
        },
    )

    out = generate_structure_intent_research_readout(input_root=input_root, output_root=input_root, write=True)

    assert out["status"] == "ready"
    assert _required_bool(out["formal_use_allowed"]) is False
    current_candidate_readout = _required_dict(out["current_candidate_readout"])
    readout_counts = _required_dict(current_candidate_readout["readout_counts"])
    deeper_candidate_recommendation = _required_dict(out["deeper_candidate_recommendation"])
    must_not_read_as = _required_list(deeper_candidate_recommendation["must_not_read_as"])
    assert current_candidate_readout["candidate_count"] == 3
    assert readout_counts["pullback_confirmed"] == 1
    assert deeper_candidate_recommendation["status"] == "worth_lgbm_stock_selection_research_candidate"
    assert "formal_lgbm_feature_enabled" in must_not_read_as
    assert (input_root / OUT_LAST_RELATIVE_PATH).exists()


def test_generate_structure_intent_research_readout_default_no_write(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    _write_json(
        input_root / FULLSCOPE_RELATIVE_PATH,
        {
            "results": {
                "score_acceptance_read": {
                    "score_rows": {
                        "pullback_quality": {
                            "high_minus_low_return_diff": 0.01,
                            "path_stat_confidence": 0.7,
                        }
                    }
                }
            }
        },
    )

    out = generate_structure_intent_research_readout(input_root=input_root, output_root=input_root)

    assert out["status"] == "ready"
    assert "artifacts" not in out
    assert not (input_root / OUT_LAST_RELATIVE_PATH).exists()
