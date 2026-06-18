"""
文件路径：tests/unit/zservices/preflight/test_distribution_r_track_isolated_training_result_readout_service.py
文件名：test_distribution_r_track_isolated_training_result_readout_service.py
文件职责：验证 `P2-R1` isolated training result readout 会只读汇总首轮隔离训练结果，并继续守住 formal boundary。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from zservices.preflight.distribution_r_track_isolated_training_result_readout_service import (
    DEFAULT_ISOLATED_OUTPUT_ROOT,
    PRODUCER_VERSION,
    SCHEMA_VERSION,
    generate_distribution_r_track_isolated_training_result_readout,
)
from zservices.preflight.distribution_r_track_isolated_training_spec_review_service import (
    DEFAULT_OUTPUT_ROOT as DEFAULT_RESEARCH_OUTPUT_ROOT,
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _research_root_under(runtime_root: Path) -> Path:
    return runtime_root / DEFAULT_RESEARCH_OUTPUT_ROOT.relative_to("runtime_data")


def _completed_manifest(*, trader: str, isolated_root: Path, quality_gate_passed: bool) -> dict[str, Any]:
    return {
        "status": "completed",
        "feature_set_id": (
            "d1_observation_v10_3_raw_env_sector_facts__tech23__fund0__sector13__cyq4__market16__"
            "behavior5__drisk6__portfolio5__envseat_portfolio_v1__slots8__slotctx7__summary13__tb5"
        ),
        "metadata": {
            "training_mode": "scratch",
            "distribution_risk_candidate_features": {
                "enabled_requested": True,
                "enabled_effective": True,
            },
            "compare_score": 0.12,
            "compare_summary": {
                "quality_gate_passed": quality_gate_passed,
                "status": "ready",
                "win_rate_mean": 0.58 if quality_gate_passed else 0.41,
                "recent_horizon_window_days": 120,
            },
            "promotion_decision": {
                "decision": "keep_incumbent",
                "reason": "" if quality_gate_passed else "challenger_quality_gate_failed",
                "promoted": False,
            },
            "registry_write_skipped": True,
            "registry_write_skip_reason": "registry_write_disabled",
            "registry_write_gate": {"allowed": False, "reason": "registry_write_disabled"},
            "serving_model_snapshots": {
                "status": "skipped",
                "reason": "registry_write_disabled",
                "trader_type": trader,
            },
            "bootstrap_incumbent_registry_path": (
                isolated_root / "trader_rl_bootstrap_incumbent_registry.json"
            ).as_posix(),
        },
        "metrics": {
            "eval": {
                "profitability_after_fee": 0.018 if quality_gate_passed else 0.001,
                "risk_adjusted_return_mean": 0.72 if quality_gate_passed else 0.45,
                "max_drawdown_mean": -0.10 if quality_gate_passed else -0.18,
                "turnover_cost_ratio": 0.0042 if quality_gate_passed else 0.0061,
            },
            "quality_gate": {
                "passed": quality_gate_passed,
                "reasons": [] if quality_gate_passed else ["profitability_after_fee_below_gate"],
            },
            "compare": {
                "challenger_summary": {
                    "quality_gate_passed": quality_gate_passed,
                },
                "promotion_decision": {
                    "decision": "keep_incumbent",
                    "reason": "" if quality_gate_passed else "challenger_quality_gate_failed",
                    "promoted": False,
                },
            },
        },
    }


def test_generate_distribution_r_track_isolated_training_result_readout_waits_for_run(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    _write_json(
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_training_spec_review_last.json",
        {
            "status": "isolated_training_spec_ready",
            "shadow_run_preflight_readiness": {
                "status": "manual_isolated_run_approval_prereqs_ready",
            },
        },
    )

    out = generate_distribution_r_track_isolated_training_result_readout(
        runtime_root=runtime_root,
        output_root=_research_root_under(runtime_root),
        isolated_output_root=runtime_root / DEFAULT_ISOLATED_OUTPUT_ROOT.relative_to("runtime_data"),
        as_of_date="2026-05-30",
        write=False,
    )

    assert out["schema_version"] == SCHEMA_VERSION
    assert out["producer_version"] == PRODUCER_VERSION
    assert out["status"] == "waiting_isolated_training_run"
    assert out["review_summary"]["ready_for_manual_result_review"] is False
    assert "isolated_training_run_missing" in out["review_summary"]["blocking_reasons"]
    assert out["first_pass_result_summary"]["requested_traders"] == ["stable", "trend"]


def test_generate_distribution_r_track_isolated_training_result_readout_reads_completed_isolated_run(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    isolated_root = runtime_root / DEFAULT_ISOLATED_OUTPUT_ROOT.relative_to("runtime_data")
    _write_json(
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_training_spec_review_last.json",
        {
            "status": "isolated_training_spec_ready",
            "shadow_run_preflight_readiness": {
                "status": "manual_isolated_run_approval_prereqs_ready",
            },
        },
    )

    results_by_trader: dict[str, Any] = {}
    for trader in ("stable", "trend"):
        manifest_path = isolated_root / "training_runs" / f"rl_{trader}_demo" / "manifest.json"
        history_path = isolated_root / "training_history.json"
        _write_json(
            manifest_path,
            _completed_manifest(trader=trader, isolated_root=isolated_root, quality_gate_passed=True),
        )
        results_by_trader[trader] = {
            "success": True,
            "run_id": f"rl_{trader}_demo",
            "manifest_path": manifest_path.as_posix(),
            "history_path": history_path.as_posix(),
        }

    _write_json(
        isolated_root / "distribution_r_track_isolated_training_run_last.json",
        {
            "status": "completed",
            "as_of_date": "2026-05-30",
            "requested_traders": ["stable", "trend"],
            "isolated_output_root": isolated_root.as_posix(),
            "model_artifact_root": (isolated_root / "model_artifacts").as_posix(),
            "run_receipt_root": (isolated_root / "tmp" / "run_receipts").as_posix(),
            "formal_boundary": {
                "registry_write_enabled": False,
                "disable_incumbent_resolution": True,
                "formal_training_history_written": False,
                "formal_training_batch_written": False,
                "formal_incumbent_registry_written": False,
                "formal_serving_snapshot_written": False,
            },
            "results_by_trader": results_by_trader,
        },
    )

    out = generate_distribution_r_track_isolated_training_result_readout(
        runtime_root=runtime_root,
        output_root=_research_root_under(runtime_root),
        isolated_output_root=isolated_root,
        as_of_date="2026-05-30",
        write=True,
    )

    assert out["status"] == "ready_for_manual_expansion_discussion"
    review = out["review_summary"]
    assert review["ready_for_manual_result_review"] is True
    assert review["ready_for_expansion_discussion"] is True
    summary = out["first_pass_result_summary"]
    assert summary["completed_traders"] == ["stable", "trend"]
    assert summary["failed_trader_count"] == 0
    stable = out["by_trader"]["stable"]
    assert stable["isolation_boundary_preserved"] is True
    assert stable["quality_gate_passed"] is True
    assert stable["compare_quality_gate_passed"] is True
    assert stable["metrics"]["profitability_after_fee"] == 0.018
    assert stable["metrics"]["win_rate_mean"] == 0.58
    assert stable["metrics"]["recent_horizon_window_days"] == 120
    assert stable["candidate_application"]["candidate_applied_as_expected"] is True
    assert stable["registry_write_skip_reason"] == "registry_write_disabled"
    assert stable["serving_model_snapshots"]["status"] == "skipped"
    assert (
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_training_result_readout_last.json"
    ).exists()


def test_generate_distribution_r_track_isolated_training_result_readout_summarizes_expansion_and_repeat_runs(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    isolated_root = runtime_root / DEFAULT_ISOLATED_OUTPUT_ROOT.relative_to("runtime_data")
    _write_json(
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_training_spec_review_last.json",
        {
            "status": "isolated_training_spec_ready",
            "isolated_training_spec": {
                "compare_scope": {
                    "first_pass_traders": ["stable", "trend"],
                    "expand_only_if_first_pass_not_clearly_negative": ["opportunistic", "explorer"],
                }
            },
            "shadow_run_preflight_readiness": {
                "status": "manual_isolated_run_approval_prereqs_ready",
            },
        },
    )

    results_by_trader: dict[str, Any] = {}
    for trader in ("stable", "trend", "opportunistic", "explorer"):
        run_rows: list[dict[str, Any]] = []
        for seed in (42, 1042):
            manifest_path = isolated_root / "training_runs" / f"rl_{trader}_{seed}" / "manifest.json"
            history_path = isolated_root / "training_history.json"
            _write_json(
                manifest_path,
                _completed_manifest(trader=trader, isolated_root=isolated_root, quality_gate_passed=True),
            )
            run_rows.append(
                {
                    "success": True,
                    "seed": seed,
                    "run_id": f"rl_{trader}_{seed}",
                    "manifest_path": manifest_path.as_posix(),
                    "history_path": history_path.as_posix(),
                }
            )
        results_by_trader[trader] = {
            **dict(run_rows[-1]),
            "repeat_runs_planned": 2,
            "seed_list": [42, 1042],
            "runs": run_rows,
        }

    _write_json(
        isolated_root / "distribution_r_track_isolated_training_run_last.json",
        {
            "status": "completed",
            "as_of_date": "2026-05-30",
            "requested_traders": ["stable", "trend", "opportunistic", "explorer"],
            "isolated_output_root": isolated_root.as_posix(),
            "model_artifact_root": (isolated_root / "model_artifact_root").as_posix(),
            "run_receipt_root": (isolated_root / "tmp" / "run_receipts").as_posix(),
            "formal_boundary": {
                "registry_write_enabled": False,
                "disable_incumbent_resolution": True,
            },
            "results_by_trader": results_by_trader,
        },
    )

    out = generate_distribution_r_track_isolated_training_result_readout(
        runtime_root=runtime_root,
        output_root=_research_root_under(runtime_root),
        isolated_output_root=isolated_root,
        as_of_date="2026-05-30",
        write=False,
    )

    assert out["status"] == "ready_for_manual_multi_trader_review"
    stable = out["by_trader"]["stable"]
    assert stable["successful_run_count"] == 2
    assert stable["seed_list"] == [42, 1042]
    assert stable["cross_seed_summary"]["all_runs_success"] is True
    assert stable["minimum_pass_conditions_met"] is True


def test_generate_distribution_r_track_isolated_training_result_readout_merges_completed_history_runs(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    isolated_root = runtime_root / DEFAULT_ISOLATED_OUTPUT_ROOT.relative_to("runtime_data")
    history_dir = isolated_root / "distribution_r_track_isolated_training_run_history"
    shard_root = isolated_root / "shards" / "seed1042_bundle"
    shard_history_dir = shard_root / "distribution_r_track_isolated_training_run_history"
    _write_json(
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_training_spec_review_last.json",
        {
            "status": "isolated_training_spec_ready",
            "isolated_training_spec": {
                "compare_scope": {
                    "first_pass_traders": ["stable", "trend"],
                    "expand_only_if_first_pass_not_clearly_negative": ["opportunistic", "explorer"],
                }
            },
            "shadow_run_preflight_readiness": {
                "status": "manual_isolated_run_approval_prereqs_ready",
            },
        },
    )

    first_results: dict[str, Any] = {}
    second_results: dict[str, Any] = {}
    for trader in ("stable", "trend", "opportunistic", "explorer"):
        manifest_42 = isolated_root / "training_runs" / f"rl_{trader}_42" / "manifest.json"
        _write_json(
            manifest_42,
            _completed_manifest(trader=trader, isolated_root=isolated_root, quality_gate_passed=True),
        )
        first_results[trader] = {
            "success": True,
            "seed": 42,
            "run_id": f"rl_{trader}_42",
            "manifest_path": manifest_42.as_posix(),
            "history_path": (isolated_root / "training_history.json").as_posix(),
        }
        manifest_1042 = isolated_root / "training_runs" / f"rl_{trader}_1042" / "manifest.json"
        _write_json(
            manifest_1042,
            _completed_manifest(trader=trader, isolated_root=isolated_root, quality_gate_passed=True),
        )
        second_results[trader] = {
            "success": True,
            "seed": 1042,
            "run_id": f"rl_{trader}_1042",
            "manifest_path": manifest_1042.as_posix(),
            "history_path": (isolated_root / "training_history.json").as_posix(),
        }

    _write_json(
        history_dir / "20260601T010000Z__distribution_r_track_isolated_training_run.json",
        {
            "status": "completed",
            "run_id": "distribution_r_track_isolated_seed42",
            "as_of_date": "2026-05-30",
            "requested_traders": ["stable", "trend", "opportunistic", "explorer"],
            "isolated_output_root": isolated_root.as_posix(),
            "model_artifact_root": (isolated_root / "model_artifacts").as_posix(),
            "run_receipt_root": (isolated_root / "tmp" / "run_receipts").as_posix(),
            "formal_boundary": {
                "registry_write_enabled": False,
                "disable_incumbent_resolution": True,
            },
            "results_by_trader": first_results,
        },
    )
    _write_json(
        shard_history_dir / "20260601T020000Z__distribution_r_track_isolated_training_run.json",
        {
            "status": "completed",
            "run_id": "distribution_r_track_isolated_seed1042",
            "as_of_date": "2026-05-30",
            "requested_traders": ["stable", "trend", "opportunistic", "explorer"],
            "isolated_output_root": shard_root.as_posix(),
            "model_artifact_root": (shard_root / "model_artifacts").as_posix(),
            "run_receipt_root": (shard_root / "tmp" / "run_receipts").as_posix(),
            "formal_boundary": {
                "registry_write_enabled": False,
                "disable_incumbent_resolution": True,
            },
            "results_by_trader": second_results,
        },
    )
    _write_json(
        isolated_root / "distribution_r_track_isolated_training_run_last.json",
        {
            "status": "running",
            "run_id": "distribution_r_track_isolated_running",
            "as_of_date": "2026-05-30",
            "requested_traders": ["stable", "trend", "opportunistic", "explorer"],
            "results_by_trader": {},
        },
    )

    out = generate_distribution_r_track_isolated_training_result_readout(
        runtime_root=runtime_root,
        output_root=_research_root_under(runtime_root),
        isolated_output_root=isolated_root,
        as_of_date="2026-05-30",
        write=False,
    )

    assert out["status"] == "ready_for_manual_multi_trader_review"
    assert "distribution_r_track_isolated_training_run_history" in out["input_sources"][
        "distribution_r_track_isolated_training_run"
    ]
    stable = out["by_trader"]["stable"]
    assert stable["successful_run_count"] == 2
    assert stable["seed_list"] == [42, 1042]
    assert stable["cross_seed_summary"]["completed_run_count"] == 2
    assert out["first_pass_result_summary"]["completed_traders"] == [
        "stable",
        "trend",
        "opportunistic",
        "explorer",
    ]


def test_generate_distribution_r_track_isolated_training_result_readout_blocks_when_candidate_not_applied(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    isolated_root = runtime_root / DEFAULT_ISOLATED_OUTPUT_ROOT.relative_to("runtime_data")
    _write_json(
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_training_spec_review_last.json",
        {
            "status": "isolated_training_spec_ready",
            "shadow_run_preflight_readiness": {
                "status": "manual_isolated_run_approval_prereqs_ready",
            },
        },
    )

    manifest_path = isolated_root / "training_runs" / "rl_stable_demo" / "manifest.json"
    manifest_payload = _completed_manifest(
        trader="stable",
        isolated_root=isolated_root,
        quality_gate_passed=True,
    )
    manifest_payload["feature_set_id"] = "d1_observation_v10_3_raw_env_sector_facts__tech23__fund0"
    manifest_payload["metadata"]["distribution_risk_candidate_features"] = {
        "enabled_requested": False,
        "enabled_effective": False,
    }
    _write_json(manifest_path, manifest_payload)
    _write_json(
        isolated_root / "distribution_r_track_isolated_training_run_last.json",
        {
            "status": "completed",
            "as_of_date": "2026-05-30",
            "requested_traders": ["stable"],
            "isolated_output_root": isolated_root.as_posix(),
            "model_artifact_root": (isolated_root / "model_artifacts").as_posix(),
            "run_receipt_root": (isolated_root / "tmp" / "run_receipts").as_posix(),
            "formal_boundary": {
                "registry_write_enabled": False,
                "disable_incumbent_resolution": True,
            },
            "results_by_trader": {
                "stable": {
                    "success": True,
                    "run_id": "rl_stable_demo",
                    "manifest_path": manifest_path.as_posix(),
                    "history_path": (isolated_root / "training_history.json").as_posix(),
                }
            },
        },
    )

    out = generate_distribution_r_track_isolated_training_result_readout(
        runtime_root=runtime_root,
        output_root=_research_root_under(runtime_root),
        isolated_output_root=isolated_root,
        as_of_date="2026-05-30",
        write=False,
    )

    assert out["status"] == "isolated_training_run_blocked_or_incomplete"
    assert "isolated_training_candidate_not_applied_as_expected" in out["review_summary"]["blocking_reasons"]
    assert out["first_pass_result_summary"]["candidate_not_applied_traders"] == ["stable"]
    assert out["by_trader"]["stable"]["candidate_application"]["candidate_applied_as_expected"] is False
