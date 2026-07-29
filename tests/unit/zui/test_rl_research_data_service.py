"""
文件路径：tests/unit/zui/test_rl_research_data_service.py
文件名：test_rl_research_data_service.py
文件职责：验证 RL 研究页只读取当前白名单来源，不恢复已退役的阶段审批链。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.fixtures.common import write_json_test_file as _write_json
from zui.services.rl_research_data_service import build_rl_research_view_model

JsonDict = dict[str, object]


def _required_dict(value: object) -> JsonDict:
    assert isinstance(value, dict)
    return {str(key): item for key, item in value.items()}


def _required_rows(value: object) -> list[JsonDict]:
    assert isinstance(value, list)
    return [_required_dict(item) for item in value]


def test_build_rl_research_view_model_reads_only_current_whitelist(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_json(
        tmp_path / "runtime_data" / "review" / "review_case_pack_last.json",
        {
            "generated_at": "2026-07-29T16:00:00+08:00",
            "case_meta": {
                "case_id": "2026-07-29__research",
                "as_of_date": "2026-07-29",
                "source_lane": "research",
                "facts_only": True,
            },
            "governance_summary": {
                "current_market_env_governance_summary": {
                    "stable_env_shadow_summary": {
                        "status": "ready",
                        "stable_env_shadow_hint": "neutral_or_transition",
                        "facts_only": True,
                        "no_behavior_change": True,
                        "formal_consumers_changed": False,
                        "usage_boundary": "shadow_only",
                    }
                }
            },
        },
    )
    _write_json(
        tmp_path
        / "runtime_data"
        / "research"
        / "distribution_phase5"
        / "distribution_phase5_gate_review_last.json",
        {
            "status": "ready",
            "summary": {
                "summary_line": "T track review",
                "caution_tracks": ["t_track"],
                "formal_promotion_allowed": False,
            },
            "track_reviews": {
                "t_track": {
                    "status": "ready",
                    "promotion_view": "observe",
                    "key_metrics": {"window_count": 20},
                }
            },
        },
    )
    _write_json(
        tmp_path
        / "runtime_data"
        / "research"
        / "distribution_t_track"
        / "distribution_t_track_formal_pre_review_last.json",
        {
            "status": "ready",
            "review_summary": {
                "review_status": "manual_review_only",
                "recommended_usage_boundary": "research_only",
                "manual_signoff_required": True,
            },
            "readiness_checks": {},
        },
    )

    # Even if an old stage artifact is present, it is not a current source.
    _write_json(
        tmp_path / "runtime_data" / "tmp" / "rl_step_c_effective_scores_system_review_last.json",
        {"status": "ready"},
    )

    out = build_rl_research_view_model()

    assert out["status"] == "ok"
    assert _required_dict(out["case_meta"])["as_of_date"] == "2026-07-29"
    assert _required_dict(out["stable_env_shadow"])["hint"] == "neutral_or_transition"
    assert len(_required_rows(out["whitelist_rows"])) == 3
    assert len(_required_rows(out["distribution_phase5_cards"])) == 1
    assert len(_required_rows(out["distribution_t_track_pre_review_cards"])) == 1

    retired_keys = {
        "step_c_next_apply_candidate",
        "step_c_review_rows",
        "offline_compare_cards",
        "rl_input_boundary",
    }
    assert retired_keys.isdisjoint(out)
