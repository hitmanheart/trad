"""
文件路径：tests/unit/test_held_action_formal_candidate_evidence_service.py
文件名：test_held_action_formal_candidate_evidence_service.py
文件职责：保护 held_action_score formal_candidate 历史证据汇总的只读契约。
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from zservices.preflight.held_action_formal_candidate_evidence_service import (
    discover_formal_candidate_reports_roots,
    generate_held_action_formal_candidate_evidence,
)

JsonObject = dict[str, object]


def _require_object(value: object) -> JsonObject:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_object_rows(value: object) -> list[JsonObject]:
    assert isinstance(value, list)
    return [_require_object(item) for item in value]


def _require_text(value: object) -> str:
    assert isinstance(value, str)
    return value


def _require_texts(value: object) -> list[str]:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return [item for item in value if isinstance(item, str)]


def _score_report_loader(payload: dict[str, object]) -> Callable[..., dict[str, object]]:
    def _loader(**_kwargs: object) -> dict[str, object]:
        return payload

    return _loader


def test_generate_held_action_formal_candidate_evidence_summarises_existing_reports(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reports_root = tmp_path / "reports" / "trader_plans"
    output_root = tmp_path / "runtime_data"
    (reports_root / "2026-03-06").mkdir(parents=True)
    (reports_root / "2026-03-16").mkdir(parents=True)
    calls: list[dict[str, object]] = []

    def _fake_report(**kwargs: object) -> dict[str, object]:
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
                                "score_source_semantics": "supervised_shadow_model",
                                "score_source_human_read": "监督 shadow 模型已命中，当前分数来自 shadow 模型读板。",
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
                            "score_source_semantics": "supervised_shadow_model",
                            "score_source_human_read": "监督 shadow 模型已命中，当前分数来自 shadow 模型读板。",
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
    totals = _require_object(out["totals"])
    by_trader = _require_object(out["by_trader"])
    h2_candidate_by_trader = _require_object(out["h2_candidate_by_trader"])
    formal_disabled_with_reason_by_trader = _require_object(out["formal_disabled_with_reason_by_trader"])
    same_direction_assist_readiness_by_trader = _require_object(out["same_direction_assist_readiness_by_trader"])
    examples = _require_object_rows(out["examples"])
    assert totals["dates_scanned"] == 2
    assert totals["held_action_count"] == 2
    assert totals["supervised_action_count"] == 2
    assert totals["same_direction_count"] == 1
    assert totals["formal_candidate_allowed_count"] == 1
    assert _require_object(by_trader["explorer"])["formal_candidate_allowed_count"] == 1
    assert out["same_direction_assist_stage"] == "h1_formal_candidate"
    assert h2_candidate_by_trader["explorer"] is True
    assert h2_candidate_by_trader["trend"] is False
    assert formal_disabled_with_reason_by_trader["explorer"] == "system_level_apply_not_requested"
    assert formal_disabled_with_reason_by_trader["trend"] == "same_direction_evidence_missing"
    assert _require_object(same_direction_assist_readiness_by_trader["explorer"])["same_direction_assist_stage"] == "h2_candidate"
    assert _require_object(same_direction_assist_readiness_by_trader["trend"])["same_direction_assist_stage"] == "h1_formal_candidate"
    assert examples[0]["score_source_semantics"] == "supervised_shadow_model"
    assert "shadow 模型读板" in str(examples[0]["score_source_human_read"] or "")
    assert calls and all(call["evidence_mode"] == "formal_candidate" and call["write"] is False for call in calls)
    saved = _require_object(
        json.loads((output_root / "tmp" / "held_action_formal_candidate_evidence_last.json").read_text(encoding="utf-8"))
    )
    assert _require_texts(_require_object(saved["consumer_boundaries"])["forbidden"])[0] == "formal holding decision"
    assert _require_object(saved["h2_readiness_summary"])["uniform_contract_required"] is True


def test_generate_held_action_formal_candidate_evidence_handles_no_actions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reports_root = tmp_path / "reports" / "trader_plans"
    (reports_root / "2026-03-06").mkdir(parents=True)
    monkeypatch.setattr(
        "zservices.preflight.held_action_formal_candidate_evidence_service.generate_held_action_score_report",
        _score_report_loader({"formal_use_allowed": False, "per_trader": {"explorer": {"actions": []}}}),
    )

    out = generate_held_action_formal_candidate_evidence(
        output_root=tmp_path / "runtime_data",
        reports_roots=[reports_root],
        write=False,
    )

    assert out["status"] == "no_held_actions_found"
    assert out["formal_use_allowed"] is False
    assert _require_object(out["summary"])["formal_candidate_allowed_rate"] is None
    assert _require_object(out["h2_candidate_by_trader"])["explorer"] is False
    assert _require_object(out["formal_disabled_with_reason_by_trader"])["explorer"] == "no_held_actions_in_window"


def test_generate_held_action_formal_candidate_evidence_supports_contexts_and_custom_output_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reports_root = tmp_path / "runtime_data" / "production_aligned_replay_generated_plans" / "demo_fp"
    output_root = tmp_path / "runtime_data" / "held_action_replay_sandboxes" / "demo_trace" / "round2" / "evidence"
    (reports_root / "2026-03-06").mkdir(parents=True)
    monkeypatch.setattr(
        "zservices.preflight.held_action_formal_candidate_evidence_service.generate_held_action_score_report",
        _score_report_loader({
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
                            "score_source_semantics": "supervised_shadow_model",
                            "score_source_human_read": "监督 shadow 模型已命中，当前分数来自 shadow 模型读板。",
                            "model_readiness": "trained",
                            "fallback_reason": "",
                        }
                    ]
                }
            },
        }),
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

    by_root = _require_object_rows(out["by_root"])
    examples = _require_object_rows(out["examples"])
    assert by_root[0]["source_lane"] == "replay"
    assert by_root[0]["trace_id"] == "demo_trace"
    assert examples[0]["source_lane"] == "replay"
    assert examples[0]["trace_id"] == "demo_trace"
    assert _require_texts(_require_object(out["h2_readiness_summary"])["eligible_traders"]) == ["explorer"]
    assert _require_text(_require_object(out["artifacts"])["last_path"]).endswith(
        "runtime_data/held_action_replay_sandboxes/demo_trace/round2/evidence/tmp/held_action_formal_candidate_evidence_last.json"
    )


def test_discover_formal_candidate_reports_roots_prefers_official_reset_and_vetted_replay(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    runtime_dir = repo_root / "runtime_data"
    official = repo_root / "reports" / "trader_plans"
    reset_root = runtime_dir / "reset_archives" / "trading_reset_demo" / "reports__trader_plans"
    replay_root = runtime_dir / "production_aligned_replay_generated_plans" / "demo_run"
    replay_history_extra_root = runtime_dir / "production_aligned_replay_generated_plans" / "research_run"
    replay_bad_root = runtime_dir / "production_aligned_replay_generated_plans" / "bad_run"
    sandbox_root = runtime_dir / "held_action_replay_sandboxes" / "demo_trace" / "round2" / "generated_plans" / "demo_fp"
    official.mkdir(parents=True, exist_ok=True)
    reset_root.mkdir(parents=True, exist_ok=True)
    replay_root.mkdir(parents=True, exist_ok=True)
    replay_history_extra_root.mkdir(parents=True, exist_ok=True)
    replay_bad_root.mkdir(parents=True, exist_ok=True)
    sandbox_root.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "production_aligned_replay_history").mkdir(parents=True, exist_ok=True)
    (runtime_dir / "production_aligned_replay_history__research_demo").mkdir(parents=True, exist_ok=True)
    (runtime_dir / "production_aligned_replay_last.json").write_text(
        json.dumps(
            {
                "request": {"account_snapshot_root": "runtime_data/held_action_replay_sandboxes/demo/accounting/account_snapshot_history"},
                "results": {
                    "effective_plan_root": "runtime_data/production_aligned_replay_generated_plans/demo_run",
                    "lane_comparability_evidence": {
                        "actual_execution_alignment": {
                            "status": "ok",
                            "execution_identity_scopes": ["named_seat_execution_input_sha256_v2"],
                        }
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    (runtime_dir / "production_aligned_replay_history__research_demo" / "good.json").write_text(
        json.dumps(
            {
                "request": {"account_snapshot_root": "runtime_data/held_action_replay_sandboxes/research/accounting/account_snapshot_history"},
                "results": {
                    "effective_plan_root": "runtime_data/production_aligned_replay_generated_plans/research_run",
                    "lane_comparability_evidence": {
                        "actual_execution_alignment": {
                            "status": "ok",
                            "execution_identity_scopes": ["named_seat_execution_input_sha256_v2"],
                        }
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    (runtime_dir / "production_aligned_replay_history" / "bad.json").write_text(
        json.dumps(
            {
                "request": {"account_snapshot_root": ""},
                "results": {"effective_plan_root": "runtime_data/production_aligned_replay_generated_plans/bad_run"},
            }
        ),
        encoding="utf-8",
    )
    (
        runtime_dir / "held_action_replay_sandboxes" / "demo_trace" / "held_action_replay_sandbox_last.json"
    ).write_text(
        json.dumps(
            {
                "artifacts": {
                    "account_snapshot_root": "runtime_data/held_action_replay_sandboxes/demo_trace/accounting/account_snapshot_history",
                    "round2_plan_root": "runtime_data/held_action_replay_sandboxes/demo_trace/round2/generated_plans/demo_fp",
                }
            }
        ),
        encoding="utf-8",
    )

    roots_without_replay = discover_formal_candidate_reports_roots(
        repo_root=repo_root,
        runtime_dir=runtime_dir,
        include_replay=False,
    )
    roots_with_replay = discover_formal_candidate_reports_roots(
        repo_root=repo_root,
        runtime_dir=runtime_dir,
        include_replay=True,
    )

    assert official in roots_without_replay
    assert reset_root in roots_without_replay
    assert replay_root not in roots_without_replay
    assert replay_root in roots_with_replay
    assert replay_history_extra_root in roots_with_replay
    assert sandbox_root in roots_with_replay
    assert replay_bad_root not in roots_with_replay
