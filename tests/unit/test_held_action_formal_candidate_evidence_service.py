"""
文件路径：tests/unit/test_held_action_formal_candidate_evidence_service.py
文件名：test_held_action_formal_candidate_evidence_service.py
文件职责：保护 held_action_score formal_candidate 历史证据汇总的只读契约。
"""

from __future__ import annotations

import json
from pathlib import Path

from zservices.preflight.held_action_formal_candidate_evidence_service import (
    generate_held_action_formal_candidate_evidence,
)


def test_generate_held_action_formal_candidate_evidence_summarises_existing_reports(tmp_path, monkeypatch) -> None:
    reports_root = tmp_path / "reports" / "trader_plans"
    output_root = tmp_path / "runtime_data"
    (reports_root / "2026-03-06").mkdir(parents=True)
    (reports_root / "2026-03-16").mkdir(parents=True)
    calls: list[dict] = []

    def _fake_report(**kwargs):
        calls.append(kwargs)
        if str(kwargs["as_of_date"]) == "2026-03-06":
            return {
                "formal_use_allowed": False,
                "per_trader": {
                    "explorer": {
                        "actions": [
                            {
                                "symbol": "300164.SZ",
                                "formal_plan_action_hint": "exit",
                                "action_hint": "exit",
                                "same_direction_with_formal_plan": True,
                                "formal_candidate_allowed": True,
                                "score_source": "supervised_shadow_model",
                                "model_readiness": "trained",
                                "fallback_reason": "",
                            }
                        ]
                    }
                },
            }
        return {
            "formal_use_allowed": False,
            "per_trader": {
                "trend": {
                    "actions": [
                        {
                            "symbol": "600000.SH",
                            "formal_plan_action_hint": "reduce",
                            "action_hint": "keep",
                            "same_direction_with_formal_plan": False,
                            "formal_candidate_allowed": False,
                            "score_source": "supervised_shadow_model",
                            "model_readiness": "trained",
                            "fallback_reason": "",
                        }
                    ]
                }
            },
        }

    monkeypatch.setattr(
        "zservices.preflight.held_action_formal_candidate_evidence_service.generate_held_action_score_report",
        _fake_report,
    )

    out = generate_held_action_formal_candidate_evidence(
        input_root=output_root,
        output_root=output_root,
        reports_roots=[reports_root],
        max_dates_per_root=10,
        write=True,
    )

    assert out["status"] == "ok"
    assert out["formal_use_allowed"] is False
    assert out["totals"]["dates_scanned"] == 2
    assert out["totals"]["held_action_count"] == 2
    assert out["totals"]["supervised_action_count"] == 2
    assert out["totals"]["same_direction_count"] == 1
    assert out["totals"]["formal_candidate_allowed_count"] == 1
    assert out["by_trader"]["explorer"]["formal_candidate_allowed_count"] == 1
    assert calls and all(call["evidence_mode"] == "formal_candidate" and call["write"] is False for call in calls)
    saved = json.loads((output_root / "tmp" / "held_action_formal_candidate_evidence_last.json").read_text(encoding="utf-8"))
    assert saved["consumer_boundaries"]["forbidden"][0] == "formal holding decision"


def test_generate_held_action_formal_candidate_evidence_handles_no_actions(tmp_path, monkeypatch) -> None:
    reports_root = tmp_path / "reports" / "trader_plans"
    (reports_root / "2026-03-06").mkdir(parents=True)
    monkeypatch.setattr(
        "zservices.preflight.held_action_formal_candidate_evidence_service.generate_held_action_score_report",
        lambda **kwargs: {"formal_use_allowed": False, "per_trader": {"explorer": {"actions": []}}},
    )

    out = generate_held_action_formal_candidate_evidence(
        output_root=tmp_path / "runtime_data",
        reports_roots=[reports_root],
        write=False,
    )

    assert out["status"] == "no_held_actions_found"
    assert out["formal_use_allowed"] is False
    assert out["summary"]["formal_candidate_allowed_rate"] is None


def test_generate_held_action_formal_candidate_evidence_supports_contexts_and_custom_output_root(
    tmp_path,
    monkeypatch,
) -> None:
    reports_root = tmp_path / "runtime_data" / "production_aligned_replay_generated_plans" / "demo_fp"
    output_root = tmp_path / "runtime_data" / "held_action_replay_sandboxes" / "demo_trace" / "round2" / "evidence"
    (reports_root / "2026-03-06").mkdir(parents=True)
    monkeypatch.setattr(
        "zservices.preflight.held_action_formal_candidate_evidence_service.generate_held_action_score_report",
        lambda **kwargs: {
            "formal_use_allowed": False,
            "per_trader": {
                "explorer": {
                    "actions": [
                        {
                            "symbol": "300164.SZ",
                            "formal_plan_action_hint": "exit",
                            "action_hint": "exit",
                            "same_direction_with_formal_plan": True,
                            "formal_candidate_allowed": True,
                            "score_source": "supervised_shadow_model",
                            "model_readiness": "trained",
                            "fallback_reason": "",
                        }
                    ]
                }
            },
        },
    )

    out = generate_held_action_formal_candidate_evidence(
        output_root=output_root,
        reports_roots=[reports_root],
        reports_root_contexts={
            reports_root.as_posix(): {
                "source_lane": "replay",
                "trace_id": "demo_trace",
                "effective_plan_root": reports_root.as_posix(),
            }
        },
        write=True,
    )

    assert out["by_root"][0]["source_lane"] == "replay"
    assert out["by_root"][0]["trace_id"] == "demo_trace"
    assert out["examples"][0]["source_lane"] == "replay"
    assert out["examples"][0]["trace_id"] == "demo_trace"
    assert out["artifacts"]["last_path"].endswith(
        "runtime_data/held_action_replay_sandboxes/demo_trace/round2/evidence/tmp/held_action_formal_candidate_evidence_last.json"
    )
