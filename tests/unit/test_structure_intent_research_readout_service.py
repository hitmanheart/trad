"""
文件路径：tests/unit/test_structure_intent_research_readout_service.py
文件名：test_structure_intent_research_readout_service.py
文件职责：验证结构意图 research-only 摘要不会被误读为正式交易或正式 LGBM 接线结论。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from zservices.preflight.structure_intent_research_readout_service import (
    generate_structure_intent_research_readout,
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_generate_structure_intent_research_readout_marks_deeper_candidate_when_scores_are_stable(
    tmp_path: Path,
) -> None:
    input_root = tmp_path / "runtime_data"
    _write_json(
        input_root / "tmp" / "structure_intent_report_last.json",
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
        input_root / "tmp" / "style_fit_shadow_report_last.json",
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
    assert out["formal_use_allowed"] is False
    assert out["current_candidate_readout"]["candidate_count"] == 3
    assert out["current_candidate_readout"]["readout_counts"]["pullback_confirmed"] == 1
    assert out["deeper_candidate_recommendation"]["status"] == "worth_lgbm_stock_selection_research_candidate"
    assert "formal_lgbm_feature_enabled" in out["deeper_candidate_recommendation"]["must_not_read_as"]
    assert (input_root / "tmp" / "structure_intent_research_readout_last.json").exists()
