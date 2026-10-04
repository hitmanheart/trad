"""
文件路径：tests/unit/zservices/training/test_rl_training_eval_alignment_bridge.py
文件名：test_rl_training_eval_alignment_bridge.py
文件职责：验证 RL 训练后 compare summary / manifest metadata 已显式留痕评估尺桥接状态，避免把 SB3 rollout 结果误读成正式真钱等价证据。
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from pathlib import Path
from typing import cast, get_type_hints

import pytest

import zservices.training.rl_training_runtime_eval_flow_helpers as eval_flow_helpers
from share.contracts.model_version_contracts import (
    POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
)
from tools.show_rl_training_batch_summary import _load_formal_current_compare_summary
from zservices.trading.named_seat_order_execution import NAMED_SEAT_EXECUTION_SEMANTICS
from zservices.trading.production_aligned_replay_account_timeline import (
    ROLLING_RESEARCH_SEED_SOURCE,
)
from zservices.training.rl_training_runtime_eval_diagnostics import (
    _build_post_eval_gate_and_compare_payloads,
)
from zservices.training.rl_training_runtime_eval_flow_helpers import (
    _apply_temporal_oos_qualification,
    _build_formal_reference_compare_candidate,
    _build_formal_reference_compare_summary,
    _build_formal_reference_eval_sidecar_contract,
    _build_policy_raw_compare_sidecar_contract,
    _evaluate_policy_raw_promotion_decision,
    _execute_formal_reference_eval_sidecar,
    _execute_policy_raw_compare_sidecar,
    _resolve_formal_reference_trading_days,
    _validate_formal_reference_paired_input_digests,
    _validate_policy_raw_candidate_manifest_ready,
    build_policy_raw_oos_recheck_request,
)
from zservices.training.rl_training_runtime_metadata import (
    _apply_completed_manifest_metadata,
    _build_artifact_save_metadata_payload,
    _extract_evaluation_alignment_metadata,
)
from zservices.training.rl_training_runtime_promotion import (
    _build_eval_compare_summary,
    _evaluate_promotion_decision,
    _evaluate_registry_write_gate,
)


def _fair25_days(window_end: str) -> list[str]:
    end_day = date.fromisoformat(str(window_end))
    return [(end_day - timedelta(days=offset)).isoformat() for offset in range(24, -1, -1)]


def _fair_replay_days(window_end: str) -> list[str]:
    evaluation_days = _fair25_days(window_end)
    preroll_day = (date.fromisoformat(evaluation_days[0]) - timedelta(days=1)).isoformat()
    return [preroll_day, *evaluation_days]


def _formal_reference_window_fields(window_end: str) -> dict[str, object]:
    evaluation_days = _fair25_days(window_end)
    replay_days = _fair_replay_days(window_end)
    return {
        "start_date": replay_days[0],
        "end_date": evaluation_days[-1],
        "selected_trading_days": evaluation_days,
        "evaluation_trading_days": evaluation_days,
        "replay_trading_days": replay_days,
        "replay_preroll_date": replay_days[0],
        "evaluation_window_start": evaluation_days[0],
        "evaluation_window_end": evaluation_days[-1],
    }


def _continuous_account_evidence() -> dict[str, object]:
    return {
        "status": "ok",
        "semantics_version": "account_epoch_events_continuous_t1_v1",
        "effective_execution_day_count": 25,
        "continuity_contract_digest": "continuous-account-contract",
        "facts_only": True,
    }


def _patch_formal_reference_preroll(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        eval_flow_helpers,
        "_resolve_formal_reference_replay_trading_days",
        lambda *, evaluation_trading_days: [
            (
                date.fromisoformat(str(evaluation_trading_days[0]))
                - timedelta(days=1)
            ).isoformat(),
            *[str(item) for item in evaluation_trading_days],
        ],
    )


def test_rolling_account_evidence_requires_25_original_execution_days(
    tmp_path: Path,
) -> None:
    replay_days = _fair_replay_days("2026-06-22")
    evaluation_days = replay_days[-25:]
    account_root = tmp_path / "research_accounting"
    history_root = account_root / "account_snapshot_history"
    history_root.mkdir(parents=True)
    epoch_id = "research_formal_current_20260518"
    (account_root / "account_epoch.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "epoch_id": epoch_id,
                "reset_at": f"{replay_days[0]}T00:00:00+08:00",
                "initial_capital": 200000.0,
                "source": ROLLING_RESEARCH_SEED_SOURCE,
                "research_only": True,
            }
        ),
        encoding="utf-8",
    )
    (account_root / "account_events.jsonl").write_text("", encoding="utf-8")
    for trading_day in replay_days:
        (history_root / f"{trading_day}_account_snapshot.json").write_text(
            json.dumps(
                {
                    "status": "ok",
                    "as_of_date": trading_day,
                    "epoch_id": epoch_id,
                }
            ),
            encoding="utf-8",
        )
    execution_days = [
        {
            "execution_date": trading_day,
            "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS,
        }
        for trading_day in evaluation_days
    ]
    report = {
        "results": {
            "backfill": {
                "rolling_research_account": {
                    "status": "ok",
                    "account_snapshot_root": str(account_root),
                    "execution_day_count": 25,
                    "execution_days": execution_days,
                }
            }
        }
    }

    valid = eval_flow_helpers._build_rolling_research_account_evidence(
        replay_report=report,
        replay_trading_days=replay_days,
        evaluation_trading_days=evaluation_days,
    )
    assert valid["status"] == "ok"
    assert valid["observed_execution_day_count"] == 25

    report["results"]["backfill"]["rolling_research_account"][
        "execution_day_count"
    ] = 0
    stale_resume = eval_flow_helpers._build_rolling_research_account_evidence(
        replay_report=report,
        replay_trading_days=replay_days,
        evaluation_trading_days=evaluation_days,
    )
    assert stale_resume["status"] == "error"
    assert stale_resume["effective_execution_day_count"] == 0


def test_sidecar_replay_bootstraps_calendar_facade_only_when_unconfigured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import calendar_service

    bootstrap_calls: list[str] = []
    calendar_calls = 0

    def _get_calendar_service() -> object:
        nonlocal calendar_calls
        calendar_calls += 1
        if calendar_calls == 1:
            raise RuntimeError("TradingCalendarService 尚未由组合根配置")
        return object()

    monkeypatch.setattr(calendar_service, "get_calendar_service", _get_calendar_service)
    monkeypatch.setattr(
        eval_flow_helpers,
        "_bootstrap_replay_services_for_sidecar",
        lambda: bootstrap_calls.append("bootstrapped"),
    )

    eval_flow_helpers._ensure_replay_services_configured_for_sidecar()
    assert bootstrap_calls == ["bootstrapped"]

    monkeypatch.setattr(calendar_service, "get_calendar_service", lambda: object())
    eval_flow_helpers._ensure_replay_services_configured_for_sidecar()
    assert bootstrap_calls == ["bootstrapped"]


def test_sidecar_replay_does_not_swallow_unrelated_calendar_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import calendar_service

    monkeypatch.setattr(
        calendar_service,
        "get_calendar_service",
        lambda: (_ for _ in ()).throw(RuntimeError("calendar_provider_broken")),
    )
    monkeypatch.setattr(
        eval_flow_helpers,
        "_bootstrap_replay_services_for_sidecar",
        lambda: pytest.fail("unexpected bootstrap"),
    )

    with pytest.raises(RuntimeError, match="calendar_provider_broken"):
        eval_flow_helpers._ensure_replay_services_configured_for_sidecar()


def test_sidecar_replay_reconfigures_composition_root_after_bootstrap_short_circuit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import calendar_service

    calendar_calls = 0
    composition_root_calls: list[str] = []

    def _get_calendar_service() -> object:
        nonlocal calendar_calls
        calendar_calls += 1
        if calendar_calls < 3:
            raise RuntimeError("TradingCalendarService 尚未由组合根配置")
        return object()

    monkeypatch.setattr(calendar_service, "get_calendar_service", _get_calendar_service)
    monkeypatch.setattr(
        eval_flow_helpers,
        "_bootstrap_replay_services_for_sidecar",
        lambda: None,
    )
    monkeypatch.setattr(
        "bootstrap_app_services.register_di_lifecycle_services",
        lambda _container: composition_root_calls.append("registered"),
    )

    eval_flow_helpers._ensure_replay_services_configured_for_sidecar()
    assert composition_root_calls == ["registered"]


def test_execute_policy_raw_compare_sidecar_uses_raw_return_and_policy_named_result(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    request_path = tmp_path / "policy_raw_compare_request.json"
    request_path.write_text(
        json.dumps(
            {
                "evaluation_target_source": "policy_raw_seat_local",
                "promotion_minimum_profitability_delta": 0.02,
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        eval_flow_helpers,
        "_execute_formal_reference_eval_sidecar_impl",
        lambda **_kwargs: {
            "status": "executed",
            "reason": "formal_reference_replay_completed",
            "compare_window_start": "2026-07-01",
            "compare_window_end": "2026-07-31",
            "paired_input_digest_validation": {
                "status": "ok",
                "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
            },
            "paired_rolling_account_validation": _continuous_account_evidence(),
            "compare_summary": {
                "status": "degraded",
                "effective_25d_evidence_status": "ok",
                "promotion_metric_scope": "post_training_oos",
                "evaluation_target_source": "policy_raw_seat_local",
                "execution_semantics_ok": True,
                "profitability_after_fee": 0.04,
                "formal_reference_eval": {"status": "executed"},
            },
            "incumbent_formal_reference_eval": {
                "status": "executed",
                "evaluation_target_source": "policy_raw_seat_local",
            },
            "incumbent_compare_candidate": {
                "artifact_id": "incumbent-artifact",
                "summary": {
                    "status": "degraded",
                    "effective_25d_evidence_status": "ok",
                    "promotion_metric_scope": "post_training_oos",
                    "evaluation_target_source": "policy_raw_seat_local",
                    "execution_semantics_ok": True,
                    "profitability_after_fee": 0.01,
                    "formal_reference_eval": {"status": "executed"},
                },
            },
        },
    )

    out = _execute_policy_raw_compare_sidecar(
        runtime_dir=tmp_path,
        request_path=request_path,
        trader_type="trend",
        artifact_id="challenger-artifact",
    )

    assert out["status"] == "ready"
    assert out["winner"] == "challenger"
    assert out["promotion_minimum_profitability_delta"] == pytest.approx(0.02)
    assert (
        out["account_seed_contract_version"]
        == POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION
    )
    assert out["deltas"]["profitability_after_fee"] == pytest.approx(0.03)
    assert out["evidence_source"] == "research_paired_policy_raw_post_training_oos"
    assert "incumbent_formal_reference_eval" not in out
    result_path = tmp_path / "policy_raw_compare_result.json"
    persisted = json.loads(result_path.read_text(encoding="utf-8"))
    assert persisted["record_type"] == "research_only_policy_raw_compare_result"
    assert not (tmp_path / "formal_reference_eval_result.json").exists()


def test_policy_raw_sidecar_rechecks_candidate_manifest_lifecycle_identity(tmp_path: Path) -> None:
    run_dir = tmp_path / "training_runs" / "candidate"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    manifest_path.write_text(json.dumps({"status": "running"}), encoding="utf-8")
    registry_path = tmp_path / "trader_rl_serving_registry_override.json"
    registry_path.write_text(
        json.dumps(
            {
                "incumbents": {
                    "trend": {
                        "artifact_id": "candidate-artifact",
                        "manifest_path": str(manifest_path),
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    request = {"trader_rl_serving_registry_override_path": str(registry_path)}

    blocked = _validate_policy_raw_candidate_manifest_ready(
        request_payload=request,
        trader_type="trend",
        artifact_id="candidate-artifact",
    )
    assert blocked["status"] == "blocked"
    assert blocked["reason"] == "policy_raw_candidate_manifest_not_completed:trend:running"

    manifest_path.write_text(json.dumps({"status": "completed"}), encoding="utf-8")
    missing_identity = _validate_policy_raw_candidate_manifest_ready(
        request_payload=request,
        trader_type="trend",
        artifact_id="candidate-artifact",
    )
    assert missing_identity["status"] == "blocked"
    assert missing_identity["reason"] == "policy_raw_candidate_manifest_artifact_identity_missing"

    manifest_path.write_text(
        json.dumps(
            {
                "status": "completed",
                "stages": {"artifact": {"artifact_id": "candidate-artifact"}},
            }
        ),
        encoding="utf-8",
    )
    ready = _validate_policy_raw_candidate_manifest_ready(
        request_payload=request,
        trader_type="trend",
        artifact_id="candidate-artifact",
    )
    assert ready["status"] == "ready"
    assert ready["reason"] == "candidate_manifest_completed_and_identity_matched"


def test_policy_raw_sidecar_accepts_only_verified_migration_identity(tmp_path: Path) -> None:
    run_dir = tmp_path / "training_runs" / "stable_migration"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    source_artifact_id = "trader_rl_stable_source"
    published_artifact_id = "trader_rl_stable_source__v11dm_fullslot_v1"
    target_signature = {
        "trader_type": "stable",
        "observation_schema_version": "d1_observation_v11_global_market_env_candidate",
        "observation_feature_count": 485,
    }
    registry_path = tmp_path / "trader_rl_serving_registry_override.json"
    registry_path.write_text(
        json.dumps(
            {
                "incumbents": {
                    "stable": {
                        "artifact_id": published_artifact_id,
                        "manifest_path": str(manifest_path),
                        "signature": target_signature,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    manifest = {
        "status": "completed",
        "stages": {"artifact": {"artifact_id": source_artifact_id}},
        "metadata": {
            "model_compatibility_signature": target_signature,
            "deterministic_observation_migration": {
                "status": "applied",
                "migration_id": "v10_3_to_v11_full_slot_first_layer_fold_v1",
                "source_artifact_id": source_artifact_id,
                "retired_source_audit_artifact_id": source_artifact_id,
                "target_signature": target_signature,
                "requires_full_active_slots": True,
                "automatic_fallback_allowed": False,
                "equivalence": {"status": "equivalent"},
                "reload_equivalence": {"status": "equivalent"},
            },
        },
    }
    migration = manifest["metadata"]["deterministic_observation_migration"]
    migration["applied_at_utc"] = "2026-07-30T06:55:19Z"
    registry_payload = json.loads(registry_path.read_text(encoding="utf-8"))
    registry_entry = registry_payload["incumbents"]["stable"]
    registry_entry["summary"] = {"artifact_id": published_artifact_id}
    registry_entry["updated_at_utc"] = migration["applied_at_utc"]
    registry_entry["deterministic_observation_migration"] = dict(migration)
    registry_path.write_text(json.dumps(registry_payload), encoding="utf-8")
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    request = {"trader_rl_serving_registry_override_path": str(registry_path)}

    ready = _validate_policy_raw_candidate_manifest_ready(
        request_payload=request,
        trader_type="stable",
        artifact_id=published_artifact_id,
    )
    assert ready["status"] == "ready"
    assert ready["reason"] == "candidate_manifest_completed_and_migration_identity_matched"

    registry_payload["incumbents"]["stable"]["summary"]["artifact_id"] = "different-published-artifact"
    registry_path.write_text(json.dumps(registry_payload), encoding="utf-8")
    mismatched_target = _validate_policy_raw_candidate_manifest_ready(
        request_payload=request,
        trader_type="stable",
        artifact_id=published_artifact_id,
    )
    assert mismatched_target["status"] == "blocked"
    assert mismatched_target["reason"] == "policy_raw_candidate_manifest_artifact_identity_mismatch"

    registry_payload["incumbents"]["stable"]["summary"]["artifact_id"] = published_artifact_id
    registry_path.write_text(json.dumps(registry_payload), encoding="utf-8")
    manifest["metadata"]["deterministic_observation_migration"]["automatic_fallback_allowed"] = True
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    blocked = _validate_policy_raw_candidate_manifest_ready(
        request_payload=request,
        trader_type="stable",
        artifact_id=published_artifact_id,
    )
    assert blocked["status"] == "blocked"
    assert blocked["reason"] == "policy_raw_candidate_manifest_artifact_identity_mismatch"


def test_policy_raw_compare_preserves_underlying_replay_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    request_path = tmp_path / "policy_raw_compare_request.json"
    request_path.write_text(
        json.dumps({"evaluation_target_source": "policy_raw_seat_local"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        eval_flow_helpers,
        "_execute_formal_reference_eval_sidecar_impl",
        lambda **_kwargs: {
            "status": "error",
            "reason": "policy_raw_rolling_account_evidence_incomplete",
            "paired_rolling_account_validation": {"status": "error"},
            "facts_only": True,
        },
    )

    out = _execute_policy_raw_compare_sidecar(
        runtime_dir=tmp_path,
        request_path=request_path,
        trader_type="opportunistic",
        artifact_id="challenger-artifact",
    )

    assert out["status"] == "error"
    assert out["reason"] == "policy_raw_rolling_account_evidence_incomplete"
    assert out["paired_rolling_account_validation"] == {"status": "error"}


@pytest.mark.parametrize(
    ("challenger_source", "incumbent_source", "challenger_execution_ok", "incumbent_execution_ok", "reason"),
    [
        (
            "policy_raw_seat_local",
            "formal_current",
            True,
            False,
            "policy_raw_compare_target_source_mismatch",
        ),
        (
            "policy_raw_seat_local",
            "policy_raw_seat_local",
            True,
            False,
            "policy_raw_compare_execution_semantics_mismatch",
        ),
    ],
)
def test_policy_raw_compare_fails_closed_on_asymmetric_semantics(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    challenger_source: str,
    incumbent_source: str,
    challenger_execution_ok: bool,
    incumbent_execution_ok: bool,
    reason: str,
) -> None:
    request_path = tmp_path / "policy_raw_compare_request.json"
    request_path.write_text(
        json.dumps({"evaluation_target_source": "policy_raw_seat_local"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        eval_flow_helpers,
        "_execute_formal_reference_eval_sidecar_impl",
        lambda **_kwargs: {
            "status": "executed",
            "paired_input_digest_validation": {
                "status": "ok",
                "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
            },
            "compare_summary": {
                "effective_25d_evidence_status": "ok",
                "evaluation_target_source": challenger_source,
                "execution_semantics_ok": challenger_execution_ok,
                "profitability_after_fee": 0.04,
                "formal_reference_eval": {"status": "executed"},
            },
            "incumbent_formal_reference_eval": {"status": "executed"},
            "incumbent_compare_candidate": {
                "artifact_id": "incumbent-artifact",
                "summary": {
                    "effective_25d_evidence_status": "ok",
                    "evaluation_target_source": incumbent_source,
                    "execution_semantics_ok": incumbent_execution_ok,
                    "profitability_after_fee": 0.01,
                    "formal_reference_eval": {"status": "executed"},
                },
            },
        },
    )

    out = _execute_policy_raw_compare_sidecar(
        runtime_dir=tmp_path,
        request_path=request_path,
        trader_type="trend",
        artifact_id="challenger-artifact",
    )

    assert out["status"] == "error"
    assert out["reason"] == reason
    assert "winner" not in out


def test_policy_raw_promotion_requires_matching_independent_second_seed() -> None:
    compare = {
        "status": "ready",
        "winner": "challenger",
        "incumbent_artifact_id": "incumbent-artifact",
        "compare_window_start": "2026-07-01",
        "compare_window_end": "2026-07-31",
        "selector_snapshot_content_digest": "selector-digest",
        "account_seed_content_digest": "account-digest",
        "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
        "promotion_metric_scope": "post_training_oos",
        "rolling_research_account_evidence": _continuous_account_evidence(),
    }
    prior_identity = {
        "trader_type": "trend",
        "as_of_date": "2026-07-16",
        "seed": 101,
        "repeat_group_id": "batch:trend:formal",
        "candidate_snapshot_path": "candidate.json",
        "candidate_snapshot_as_of_date": "2026-07-16",
        "selection_identity": {
            "candidate_snapshot_kind": "formal_selector_snapshot_selected_symbols_v1",
            "candidate_snapshot_as_of_date": "2026-07-16",
            "broad_symbols_hash": "broad-v1",
            "fine_symbols_hash": "fine-v1",
            "broad_symbol_count": 8,
            "fine_symbol_count": 8,
            "fine_selection_policy": {"mode": "candidate_order_prefix_then_seeded_backfill"},
            "active_symbol_permutation_policy": "episode_static_v1",
            "observation_schema_version": "obs-v1",
            "observation_feature_set_id": "features-v1",
        },
        "incumbent_artifact_id": "incumbent-artifact",
    }
    # A same-pool repeat may materialize the same immutable candidate content
    # under a different run-local path.  The path is provenance, not selection
    # semantics, and must not block an otherwise identical repeat.
    current_identity = {
        **prior_identity,
        "seed": 102,
        "candidate_snapshot_path": "repeat-2/candidate.json",
        "selection_identity": dict(prior_identity["selection_identity"]),
    }
    first = _evaluate_policy_raw_promotion_decision(
        challenger_artifact_id="candidate-seed-1",
        policy_raw_compare=compare,
        relative_cross_seed_context={
            "confirmation_required": True,
            "promotion_final": False,
            "current": {**current_identity, "seed": 101},
        },
    )
    assert first["promoted"] is False
    assert first["reason"] == "policy_raw_repeat_not_final"
    assert first["decision_reasons"] == ["policy_raw_repeat_not_final"]

    second = _evaluate_policy_raw_promotion_decision(
        challenger_artifact_id="candidate-seed-2",
        policy_raw_compare=compare,
        relative_cross_seed_context={
            "confirmation_required": True,
            "promotion_final": True,
            "current": current_identity,
            "prior": {
                "provenance": "batch_policy_raw_repeat_result_v2",
                "identity": prior_identity,
                "policy_raw_compare": dict(compare),
            },
        },
    )
    assert second["promoted"] is True
    assert second["promotion_authority"] == "paired_policy_raw"

    overlap_compare = {
        **compare,
        "promotion_metric_scope": "overlap_diagnostic",
    }
    overlap_second = _evaluate_policy_raw_promotion_decision(
        challenger_artifact_id="candidate-seed-2",
        policy_raw_compare=overlap_compare,
        relative_cross_seed_context={
            "confirmation_required": True,
            "promotion_final": True,
            "current": current_identity,
            "prior": {
                "provenance": "batch_policy_raw_repeat_result_v2",
                "identity": prior_identity,
                "policy_raw_compare": dict(overlap_compare),
            },
        },
    )
    assert overlap_second["promoted"] is False
    assert overlap_second["reason"] == "policy_raw_compare_requires_post_training_oos"

    fallback_compare = {
        **compare,
        "evidence_source": "research_paired_fair25d_fallback",
    }
    fallback_decision = _evaluate_policy_raw_promotion_decision(
        challenger_artifact_id="candidate-seed-2",
        policy_raw_compare=fallback_compare,
        relative_cross_seed_context={
            "confirmation_required": True,
            "promotion_final": True,
            "current": current_identity,
            "prior": {
                "provenance": "batch_policy_raw_repeat_result_v2",
                "identity": prior_identity,
                "policy_raw_compare": dict(fallback_compare),
            },
        },
    )
    assert fallback_decision["promoted"] is False
    assert fallback_decision["reason"] == "policy_raw_compare_fallback_evidence_not_promotable"

    mismatched = dict(compare)
    mismatched["account_seed_content_digest"] = "other-account"
    blocked = _evaluate_policy_raw_promotion_decision(
        challenger_artifact_id="candidate-seed-2",
        policy_raw_compare=mismatched,
        relative_cross_seed_context={
            "confirmation_required": True,
            "promotion_final": True,
            "current": current_identity,
            "prior": {
                "provenance": "batch_policy_raw_repeat_result_v2",
                "identity": prior_identity,
                "policy_raw_compare": dict(compare),
            },
        },
    )
    assert blocked["promoted"] is False
    assert "policy_raw_cross_seed_account_seed_content_digest_mismatch" in blocked["decision_reasons"]

    selection_mismatch = dict(current_identity)
    selection_mismatch["selection_identity"] = {
        **current_identity["selection_identity"],
        "fine_symbols_hash": "fine-v2",
    }
    blocked_selection_mismatch = _evaluate_policy_raw_promotion_decision(
        challenger_artifact_id="candidate-seed-2",
        policy_raw_compare=compare,
        relative_cross_seed_context={
            "confirmation_required": True,
            "promotion_final": True,
            "current": selection_mismatch,
            "prior": {
                "provenance": "batch_policy_raw_repeat_result_v2",
                "identity": prior_identity,
                "policy_raw_compare": dict(compare),
            },
        },
    )
    assert blocked_selection_mismatch["promoted"] is False
    assert "policy_raw_cross_seed_selection_identity_mismatch" in blocked_selection_mismatch[
        "decision_reasons"
    ]

    legacy_static_account = dict(compare)
    legacy_static_account.pop("rolling_research_account_evidence")
    static_blocked = _evaluate_policy_raw_promotion_decision(
        challenger_artifact_id="candidate-seed-2",
        policy_raw_compare=legacy_static_account,
        relative_cross_seed_context={
            "confirmation_required": True,
            "promotion_final": True,
            "current": current_identity,
            "prior": {
                "provenance": "batch_policy_raw_repeat_result_v2",
                "identity": prior_identity,
                "policy_raw_compare": dict(legacy_static_account),
            },
        },
    )
    assert static_blocked["promoted"] is False
    assert "prior_policy_raw_rolling_account_not_ready" in static_blocked[
        "decision_reasons"
    ]


def test_policy_raw_promotion_rejects_single_seed_even_when_raw_winner() -> None:
    decision = _evaluate_policy_raw_promotion_decision(
        challenger_artifact_id="candidate-seed-1",
        policy_raw_compare={
            "status": "ready",
            "winner": "challenger",
            "incumbent_artifact_id": "incumbent-artifact",
            "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
        },
        relative_cross_seed_context=None,
    )

    assert decision["promoted"] is False
    assert "policy_raw_cross_seed_confirmation_required" in decision["decision_reasons"]


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_float(value: object) -> float:
    assert isinstance(value, int | float)
    return float(value)


def test_formal_reference_trading_days_falls_back_to_local_calendar_ssot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    calendar_path = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    calendar_path.parent.mkdir(parents=True)
    rows = ["cal_date,is_open"]
    for day in range(1, 32):
        rows.append(f"202607{day:02d},{0 if day in {4, 5, 11, 12, 18, 19, 25, 26} else 1}")
    calendar_path.write_text("\n".join(rows) + "\n", encoding="utf-8")

    out = _resolve_formal_reference_trading_days(as_of_date="2026-07-31", horizon_days=20)

    assert len(out) == 20
    assert out[-1] == "2026-07-31"
    assert "2026-07-25" not in out


def test_formal_reference_trading_days_resolves_repository_calendar_outside_repo_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repository_root = tmp_path / "repository"
    fake_module_path = repository_root / "zservices" / "training" / "runtime.py"
    fake_module_path.parent.mkdir(parents=True)
    calendar_path = repository_root / "trad_data" / "unified" / "trading_calendar.csv"
    calendar_path.parent.mkdir(parents=True)
    rows = ["cal_date,is_open"]
    for day in range(1, 32):
        rows.append(f"202607{day:02d},{0 if day in {4, 5, 11, 12, 18, 19, 25, 26} else 1}")
    calendar_path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    outside_cwd = tmp_path / "outside"
    outside_cwd.mkdir()
    monkeypatch.chdir(outside_cwd)
    monkeypatch.setattr(eval_flow_helpers, "__file__", str(fake_module_path))

    out = _resolve_formal_reference_trading_days(as_of_date="2026-07-31", horizon_days=20)

    assert len(out) == 20
    assert out[-1] == "2026-07-31"


@pytest.mark.parametrize(
    ("challenger_selector", "incumbent_selector", "challenger_account", "incumbent_account", "status", "reason"),
    [
        ("selector", "selector", "account", "account", "ok", ""),
        ("", "selector", "account", "account", "error", "formal_reference_paired_input_digest_missing"),
        (
            "selector_a",
            "selector_b",
            "account",
            "account",
            "error",
            "formal_reference_paired_input_digest_mismatch",
        ),
    ],
)
def test_formal_reference_paired_input_digests_fail_closed(
    challenger_selector: str,
    incumbent_selector: str,
    challenger_account: str,
    incumbent_account: str,
    status: str,
    reason: str,
) -> None:
    result = _validate_formal_reference_paired_input_digests(
        challenger_frozen_inputs={
            "selector_snapshot": {"content_digest": challenger_selector},
            "account_seed": {"content_digest": challenger_account},
        },
        incumbent_frozen_inputs={
            "selector_snapshot": {"content_digest": incumbent_selector},
            "account_seed": {"content_digest": incumbent_account},
        },
        challenger_account_contract={
            "status": "ok",
            "contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
        },
        incumbent_account_contract={
            "status": "ok",
            "contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
        },
    )

    assert result["status"] == status
    assert str(result.get("reason") or "") == reason


def test_batch_summary_prefers_matching_sidecar_result(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    run_dir = tmp_path / "runtime_data" / "training_runs" / "demo_run"
    sidecar_dir = run_dir / "formal_reference_eval"
    sidecar_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    manifest_path.write_text("{}\n", encoding="utf-8")
    request_payload = {"trader_type": "trend", "as_of_date": "2026-06-26", "runtime_channel": "demo"}
    request_path = sidecar_dir / "formal_reference_eval_request.json"
    request_path.write_text(json.dumps(request_payload), encoding="utf-8")
    request_sha256 = hashlib.sha256(
        json.dumps(request_payload, ensure_ascii=True, sort_keys=True).encode("utf-8")
    ).hexdigest()
    (sidecar_dir / "formal_reference_eval_result.json").write_text(
        json.dumps(
            {
                "request_sha256": request_sha256,
                "status": "executed",
                "compare_summary": {
                    "recent_profitability_after_fee": 0.12,
                    "diagnostics_state": {
                        "window_start": "2026-05-22",
                        "window_end": "2026-06-26",
                        "plan_coverage_ratio": 1.0,
                        "trade_count": 7,
                    },
                },
                "incumbent_compare_candidate": {
                    "summary": {
                        "recent_profitability_after_fee": 0.05,
                        "diagnostics_state": {
                            "window_start": "2026-05-22",
                            "window_end": "2026-06-26",
                            "plan_coverage_ratio": 1.0,
                            "trade_count": 8,
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.chdir(tmp_path)
    out = _load_formal_current_compare_summary(
        result_node={
            "manifest_path": str(manifest_path),
            "promotion_decision": {"decision": "keep_incumbent", "reason": "research_only"},
        }
    )

    assert out["source"] == "formal_reference_sidecar_result"
    assert _require_float(_require_mapping(out["challenger"])["total_return"]) == 0.12
    assert _require_float(_require_mapping(out["incumbent"])["total_return"]) == 0.05


def test_post_eval_compare_summary_marks_engine_family_and_policy_raw_pending() -> None:
    eval_metrics = {
        "profitability_mean": 0.12,
        "profitability_after_fee": 0.08,
        "risk_adjusted_return_mean": 0.2,
        "max_drawdown_mean": -0.04,
        "win_rate_mean": 0.55,
        "trade_win_rate_mean": 0.58,
        "cost_diagnostics": {
            "status": "ready",
            "estimated_fees_ratio_of_notional": {
                "realistic_with_min_commission": 0.01,
            },
        },
        "action_diagnostics": {
            "diagnostics_state": {
                "status": "ready",
            }
        },
    }
    recent_eval_metrics = dict(eval_metrics)

    result = _build_post_eval_gate_and_compare_payloads(
        eval_metrics=eval_metrics,
        recent_eval_metrics=recent_eval_metrics,
        trader_window_eval_metrics={},
        trader_window_band_eval_metrics={},
        trader_type="explorer",
        meta={},
        compare_cfg={"weights": {}},
        min_profitability=0.001,
        min_win_rate=0.01,
        build_eval_compare_summary_fn=_build_eval_compare_summary,
        compute_compare_score_fn=lambda summary, cfg: 1.23,
        build_eval_summary_payload_fn=lambda **kwargs: dict(kwargs["eval_metrics"]),
        curriculum_plan={},
    )

    challenger_compare_summary = _require_mapping(result[6])
    policy_raw_compare = _require_mapping(challenger_compare_summary["policy_raw_compare"])
    evaluation_alignment_review = _require_mapping(challenger_compare_summary["evaluation_alignment_review"])
    assert challenger_compare_summary["evaluation_engine_family"] == "sb3_rollout_env"
    assert (
        challenger_compare_summary["production_reference_engine_family"]
        == "unified_training_evaluator_real_daily_backtest"
    )
    assert policy_raw_compare["status"] == "pending_contract_generation"
    assert (
        policy_raw_compare["reason"]
        == "research_only_policy_raw_compare_sidecar_contract_pending"
    )
    assert evaluation_alignment_review["status"] == "production_reference_pending"
    assert (
        evaluation_alignment_review["sorting_guidance"]
        == "do_not_read_sb3_rollout_compare_score_as_policy_raw_money_equivalent"
    )


def test_apply_completed_manifest_metadata_mirrors_eval_alignment_fields() -> None:
    manifest_metadata: dict[str, object] = {}
    runtime_metadata: dict[str, object] = {}
    challenger_compare_summary = {
        "evaluation_engine_family": "sb3_rollout_env",
        "production_reference_engine_family": "unified_training_evaluator_real_daily_backtest",
        "policy_raw_compare": {
            "status": "pending_contract_generation",
            "reason": "research_only_policy_raw_compare_sidecar_contract_pending",
        },
        "evaluation_alignment_review": {
            "status": "production_reference_pending",
            "facts_only": True,
        },
    }

    _apply_completed_manifest_metadata(
        manifest_metadata=manifest_metadata,
        runtime_metadata=runtime_metadata,
        learned_fields_artifact_path=Path("runtime_data/tmp/demo.json"),
        learning_fields_shadow_summary={},
        training_mode="baseline",
        parent_artifact_id=None,
        parent_trader_type=None,
        incumbent_artifact_id_before_run=None,
        optimization_context={},
        compatibility_signature={},
        challenger_compare_summary=challenger_compare_summary,
        challenger_compare_score=0.5,
        promotion_decision={},
        bootstrap_incumbent_decision={},
        disable_incumbent_resolution=False,
    )

    assert manifest_metadata["evaluation_engine_family"] == "sb3_rollout_env"
    assert runtime_metadata["evaluation_engine_family"] == "sb3_rollout_env"
    assert (
        manifest_metadata["production_reference_engine_family"]
        == "unified_training_evaluator_real_daily_backtest"
    )
    assert manifest_metadata["policy_raw_compare"] == challenger_compare_summary["policy_raw_compare"]
    assert runtime_metadata["evaluation_alignment_review"] == challenger_compare_summary["evaluation_alignment_review"]


def test_extract_evaluation_alignment_metadata_contract_is_typed() -> None:
    hints = get_type_hints(_extract_evaluation_alignment_metadata)
    out = _extract_evaluation_alignment_metadata(
        {
            "evaluation_engine_family": "sb3_rollout_env",
            "production_reference_engine_family": "unified_training_evaluator_real_daily_backtest",
            "policy_raw_compare": {"status": "pending_contract_generation"},
            "evaluation_alignment_review": {"status": "production_reference_pending"},
        }
    )

    assert hints["return"].__name__ == "EvaluationAlignmentMetadata"
    assert out == {
        "evaluation_engine_family": "sb3_rollout_env",
        "production_reference_engine_family": "unified_training_evaluator_real_daily_backtest",
        "policy_raw_compare": {"status": "pending_contract_generation"},
        "evaluation_alignment_review": {"status": "production_reference_pending"},
    }


def test_artifact_save_metadata_payload_includes_eval_alignment_fields() -> None:
    challenger_compare_summary = {
        "evaluation_engine_family": "sb3_rollout_env",
        "production_reference_engine_family": "unified_training_evaluator_real_daily_backtest",
        "policy_raw_compare": {
            "status": "pending_contract_generation",
            "reason": "research_only_policy_raw_compare_sidecar_contract_pending",
        },
        "evaluation_alignment_review": {
            "status": "production_reference_pending",
            "facts_only": True,
        },
    }

    payload = _build_artifact_save_metadata_payload(
        trainer="trader_rl_runtime",
        trader_type="explorer",
        run_id="demo_run",
        as_of_date="2026-06-22",
        window_days=20,
        seed=1,
        stage="broad_then_fine",
        algo="PPO",
        algo_cfg={},
        broad_stats={},
        fine_stats={},
        manifest_path=Path("runtime_data/training_runs/demo_run/manifest.json"),
        training_mode="baseline",
        parent_artifact_id=None,
        parent_trader_type=None,
        incumbent_artifact_id_before_run=None,
        optimization_context={},
        compatibility_signature={},
        shadow_reset_policy={},
        training_budget_effective={},
        curriculum_window_plan={},
        challenger_compare_summary=challenger_compare_summary,
        challenger_compare_score=0.5,
        compare_score_formula={},
        promotion_decision={},
        quality_gate={},
        evidence_gate={},
        warm_start={},
        disable_incumbent_resolution=False,
    )

    assert payload["evaluation_engine_family"] == "sb3_rollout_env"
    assert payload["production_reference_engine_family"] == "unified_training_evaluator_real_daily_backtest"
    assert payload["policy_raw_compare"] == challenger_compare_summary["policy_raw_compare"]
    assert payload["evaluation_alignment_review"] == challenger_compare_summary["evaluation_alignment_review"]


def test_formal_reference_sidecar_contract_generates_registry_override_and_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_formal_reference_preroll(monkeypatch)
    runtime_dir = tmp_path / "runtime_data"
    run_dir = runtime_dir / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True, exist_ok=True)
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_at_utc": "2026-06-22T00:00:00+00:00",
                "incumbents": {
                    "stable": {"artifact_id": "stable_old"},
                    "trend": {"artifact_id": "trend_old"},
                    "opportunistic": {"artifact_id": "opp_old"},
                    "explorer": {"artifact_id": "explorer_old"},
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    result = _build_formal_reference_eval_sidecar_contract(
        run_dir=run_dir,
        run_id="demo_run",
        trader_type="explorer",
        as_of_date="2026-06-22",
        artifact_id="explorer_candidate_artifact",
        challenger_compare_summary={"profitability_after_fee": 0.1},
        challenger_compare_score=0.9,
        promotion_decision={"decision": "keep_incumbent"},
        compatibility_signature={
            "observation_schema_version": "d1_observation_v11_global_market_env_candidate"
        },
        fair25d_trading_days=_fair25_days("2026-06-22"),
        model_artifact_store_base_dir="runtime_data/research/optuna/s_demo/t000/model_artifacts",
    )

    assert result["status"] == "planned"
    request_path = Path(str(result["request_path"]))
    registry_override_path = Path(str(result["registry_override_path"]))
    assert request_path.exists()
    assert registry_override_path.exists()

    request_payload = json.loads(request_path.read_text(encoding="utf-8"))
    registry_override_payload = json.loads(registry_override_path.read_text(encoding="utf-8"))
    assert request_payload["replay_mode"] == "rebuild_all_with_current_incumbents"
    assert request_payload["alignment_mode"] == "formal-current"
    assert "research_experiment_flags" not in request_payload
    assert request_payload["horizons"] == [25]
    assert request_payload["start_date"] == _fair_replay_days("2026-06-22")[0]
    assert request_payload["selected_trading_days"] == _fair25_days("2026-06-22")
    assert request_payload["evaluation_trading_days"] == _fair25_days("2026-06-22")
    assert request_payload["replay_trading_days"] == _fair_replay_days("2026-06-22")
    assert request_payload["replay_preroll_date"] == _fair_replay_days("2026-06-22")[0]
    assert request_payload["evaluation_window_start"] == _fair25_days("2026-06-22")[0]
    assert request_payload["evaluation_window_end"] == "2026-06-22"
    assert request_payload["research_initial_cash"] == 200000.0
    assert request_payload["account_snapshot_source"] == "run_isolated_research_200k_generated"
    assert request_payload["trajectory_output_dir"] == str(
        (request_path.parent / "trajectories" / "challenger").as_posix()
    )
    assert request_payload["incumbent_trajectory_output_dir"] == str(
        (request_path.parent / "trajectories" / "incumbent").as_posix()
    )
    assert result["requested_horizons"] == [25]
    assert request_payload["trader_rl_serving_registry_override_path"] == str(
        registry_override_path.as_posix()
    )
    assert registry_override_payload["incumbents"]["explorer"]["artifact_id"] == "explorer_candidate_artifact"
    assert registry_override_payload["incumbents"]["explorer"]["model_artifact_store_base_dir"] == (
        "runtime_data/research/optuna/s_demo/t000/model_artifacts"
    )
    incumbent_registry_payload = json.loads(
        Path(str(result["incumbent_registry_override_path"])).read_text(encoding="utf-8")
    )
    assert incumbent_registry_payload["incumbents"]["explorer"]["artifact_id"] == "explorer_old"
    challenger_snapshot = json.loads(
        Path(str(result["challenger_current_incumbents_snapshot_path"])).read_text(encoding="utf-8")
    )
    incumbent_snapshot = json.loads(
        Path(str(result["incumbent_current_incumbents_snapshot_path"])).read_text(encoding="utf-8")
    )
    assert challenger_snapshot["paired_lane"] == "challenger"
    assert incumbent_snapshot["paired_lane"] == "incumbent"
    assert challenger_snapshot["rl_incumbents"]["by_trader"]["explorer"]["artifact_id"] == (
        "explorer_candidate_artifact"
    )
    assert incumbent_snapshot["rl_incumbents"]["by_trader"]["explorer"]["artifact_id"] == "explorer_old"


def test_formal_reference_sidecar_freezes_selector_and_incumbents_for_both_lanes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_formal_reference_preroll(monkeypatch)
    runtime_dir = tmp_path / "runtime_data"
    run_dir = runtime_dir / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "manifest.json").write_text("{}", encoding="utf-8")
    (runtime_dir / "trader_rl_incumbent_registry.json").write_text(
        json.dumps(
            {
                "updated_at_utc": "2026-07-20T00:00:00+00:00",
                "incumbents": {
                    trader: {
                        "artifact_id": f"{trader}_frozen",
                        "run_id": f"{trader}_frozen_run",
                        "manifest_path": str(run_dir / "manifest.json"),
                        "signature": {"schema": "v10", "trader": trader},
                    }
                    for trader in ("stable", "trend", "opportunistic", "explorer")
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        eval_flow_helpers,
        "_resolve_formal_reference_current_selector_snapshot_root",
        lambda **_: {
            "status": "ok",
            "snapshot_root": "runtime_data/research/frozen_selector",
            "stock_selector_version_id": "selector_frozen_20260720",
            "stock_selector_model_path_by_trader": {
                trader: f"/app/models/stock_selection_lgbm_ranker/{trader}.pkl"
                for trader in ("stable", "trend", "opportunistic", "explorer")
            },
        },
    )
    monkeypatch.setattr(
        eval_flow_helpers,
        "_resolve_formal_reference_account_snapshot_root",
        lambda **_: "",
    )
    monkeypatch.setattr(
        eval_flow_helpers,
        "_build_run_isolated_formal_reference_account",
        lambda **_: {
            "account_snapshot_root": "runtime_data/research_accounts/demo",
        },
    )
    monkeypatch.setattr(eval_flow_helpers, "_account_snapshot_root_has_days", lambda **_: True)

    recovery_dir = run_dir / "formal_reference_eval" / "recovery_attempts" / "recovery_001"
    result = _build_formal_reference_eval_sidecar_contract(
        run_dir=run_dir,
        run_id="demo_run",
        trader_type="opportunistic",
        as_of_date="2026-06-22",
        artifact_id="opportunistic_candidate",
        challenger_compare_summary={},
        challenger_compare_score=0.0,
        promotion_decision={},
        compatibility_signature={"observation": "v11"},
        fair25d_trading_days=_fair25_days("2026-06-22"),
        sidecar_dir_override=recovery_dir,
    )

    assert Path(str(result["request_path"])).parent == recovery_dir
    assert not (run_dir / "formal_reference_eval" / "formal_reference_eval_request.json").exists()
    challenger_registry = json.loads(
        Path(str(result["registry_override_path"])).read_text(encoding="utf-8")
    )
    assert challenger_registry["incumbents"]["opportunistic"]["manifest_path"] == str(
        (run_dir / "manifest.json").as_posix()
    )
    incumbent = json.loads(
        Path(str(result["incumbent_current_incumbents_snapshot_path"])).read_text(encoding="utf-8")
    )
    challenger = json.loads(
        Path(str(result["challenger_current_incumbents_snapshot_path"])).read_text(encoding="utf-8")
    )
    for snapshot in (incumbent, challenger):
        assert snapshot["stock_selector"]["version_id"] == "selector_frozen_20260720"
        assert snapshot["stock_selector"]["model_path_by_trader"]["opportunistic"] == (
            "/app/models/stock_selection_lgbm_ranker/opportunistic.pkl"
        )
        assert snapshot["rl_incumbents"]["by_trader"]["stable"]["artifact_id"] == "stable_frozen"
        assert snapshot["rl_incumbents"]["by_trader"]["trend"]["artifact_id"] == "trend_frozen"
        assert snapshot["rl_incumbents"]["by_trader"]["explorer"]["artifact_id"] == "explorer_frozen"
    assert incumbent["rl_incumbents"]["by_trader"]["opportunistic"]["artifact_id"] == (
        "opportunistic_frozen"
    )
    assert challenger["rl_incumbents"]["by_trader"]["opportunistic"]["artifact_id"] == (
        "opportunistic_candidate"
    )
    assert challenger["rl_incumbents"]["by_trader"]["opportunistic"]["status"] == "missing"
    assert challenger["rl_incumbents"]["status"] == "error"
    assert "opportunistic" in challenger["rl_incumbents"]["missing_traders"]


def test_rebuilt_formal_reference_selector_root_keeps_per_trader_model_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    candidate_path = tmp_path / "candidate.json"
    model_paths = {
        trader: f"/app/models/stock_selection_lgbm_ranker/{trader}.pkl"
        for trader in ("stable", "trend", "opportunistic", "explorer")
    }
    candidate_path.write_text(
        json.dumps(
            {
                "stock_selection_by_trader": {
                    trader: {"diagnostics": {"model_path": model_path}}
                    for trader, model_path in model_paths.items()
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        eval_flow_helpers,
        "_build_isolated_formal_reference_selector_snapshots",
        lambda **_: {
            "status": "ok",
            "snapshot_root": str((tmp_path / "rebuilt").as_posix()),
            "stock_selector_version_id": "selector-v1",
            "selector_identity_scope": "trader_model_path",
            "stock_selector_model_path": model_paths["explorer"],
            "stock_selector_model_path_by_trader": model_paths,
        },
    )

    result = eval_flow_helpers._resolve_formal_reference_current_selector_snapshot_root(
        runtime_dir=tmp_path,
        formal_candidate_snapshot_binding={
            "status": "required",
            "candidate_snapshot_path": str(candidate_path.as_posix()),
            "expected_stock_selector_version_id": "selector-v1",
            "source_snapshot_root": str((tmp_path / "missing").as_posix()),
        },
        trading_days=["2026-07-31"],
        isolated_snapshot_root=tmp_path / "rebuilt",
        trader_type="explorer",
    )

    assert result["status"] == "ok"
    assert result["stock_selector_model_path_by_trader"] == model_paths


def test_explicit_isolated_root_cannot_be_bypassed_by_valid_canonical_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source_root = tmp_path / "canonical"
    source_root.mkdir()
    source_snapshot = source_root / "2026-07-31_stock_selection_by_trader.json"
    source_snapshot.write_text("{}\n", encoding="utf-8")
    candidate_path = tmp_path / "candidate.json"
    candidate_path.write_text(
        json.dumps(
            {
                "stock_selection_by_trader": {
                    "explorer": {
                        "diagnostics": {"model_path": "/app/models/explorer.pkl"}
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    isolated_root = tmp_path / "isolated"
    rebuild_calls: list[dict[str, object]] = []
    frozen_selector = {"status": "ready", "selector_version_id": "selector-v1", "model_path_by_trader": {"explorer": "/app/models/explorer.pkl"}}
    monkeypatch.setattr(
        eval_flow_helpers,
        "_validate_formal_reference_selector_snapshot_root",
        lambda **_kwargs: {
            "status": "ok",
            "stock_selector_model_path_by_trader": {
                "explorer": "/app/models/explorer.pkl"
            },
        },
    )

    def _rebuild(**kwargs: object) -> dict[str, object]:
        rebuild_calls.append(dict(kwargs))
        return {
            "status": "ok",
            "snapshot_root": str(isolated_root / "fingerprint"),
            "stock_selector_model_path_by_trader": {
                "explorer": "/app/models/explorer.pkl"
            },
        }

    monkeypatch.setattr(
        eval_flow_helpers,
        "_build_isolated_formal_reference_selector_snapshots",
        _rebuild,
    )

    result = eval_flow_helpers._resolve_formal_reference_current_selector_snapshot_root(
        runtime_dir=tmp_path,
        formal_candidate_snapshot_binding={
            "status": "required",
            "candidate_snapshot_path": str(candidate_path),
            "expected_stock_selector_version_id": "selector-v1",
            "source_snapshot_root": str(source_root),
        },
        trading_days=["2026-07-31"],
        isolated_snapshot_root=isolated_root,
        trader_type="explorer",
        selector_replay_identity=frozen_selector,
    )

    assert len(rebuild_calls) == 1
    assert rebuild_calls[0]["snapshot_root"] == isolated_root
    assert rebuild_calls[0]["selector_replay_identity"] == frozen_selector
    assert result["snapshot_root"] == str(isolated_root / "fingerprint")


def test_formal_reference_rebuild_uses_request_fingerprint_subdirectory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import config.path_manager as path_manager_module
    import zservices.trading.replay.index_service as replay_service

    base_root = tmp_path / "selector_snapshots"
    base_root.mkdir()
    (base_root / "legacy_snapshot.json").write_text("{}\n", encoding="utf-8")
    identity = {
        "alignment_mode": "formal-current",
        "trading_days": ["2026-08-25"],
        "trader_types": ["stable", "trend", "opportunistic", "explorer"],
        "request": "fixture",
    }
    fingerprint = replay_service.calculate_stock_selection_replay_fingerprint(
        cast(dict[str, object], identity)
    )
    captured: dict[str, object] = {}

    class _PathManager:
        def get_data_dir(self) -> str:
            return str(tmp_path / "unified")

    monkeypatch.setattr(path_manager_module, "get_path_manager", lambda: _PathManager())
    monkeypatch.setattr("zinfra.di.bootstrap.get_container", lambda: object())
    monkeypatch.setattr(
        "zinfra.di.service_bootstrap.bootstrap_services",
        lambda _container: None,
    )
    monkeypatch.setattr(
        "zservices.data.unified_symbol_service.get_unified_symbol_service",
        lambda: object(),
    )
    monkeypatch.setattr(
        replay_service,
        "build_formal_current_replay_request_identity",
        lambda **_kwargs: dict(identity),
    )

    def _fake_replay(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        return {"success": True, "failed_days": 0, "written": {"sl": 1}}

    monkeypatch.setattr(replay_service, "replay_stock_selection_history_for_days", _fake_replay)
    monkeypatch.setattr(
        eval_flow_helpers,
        "_validate_formal_reference_selector_snapshot_root",
        lambda **kwargs: {
            "status": "ok",
            "snapshot_root": str(kwargs["snapshot_root"]),
            "stock_selector_version_id": "selector-v1",
        },
    )

    result = eval_flow_helpers._build_isolated_formal_reference_selector_snapshots(
        snapshot_root=base_root,
        trading_days=["2026-08-25"],
        expected_selector_version="selector-v1",
    )

    expected_root = base_root / fingerprint
    assert captured["snapshot_out_dir"] == expected_root
    assert captured["progress_path"] == expected_root / "progress.json"
    assert captured["replay_request_identity"] == identity
    assert result["snapshot_root"] == str(expected_root)
    assert (base_root / "legacy_snapshot.json").is_file()


def test_rebuilt_formal_reference_selector_root_blocks_non_target_model_path_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected_model_paths = {
        trader: f"/app/models/stock_selection_lgbm_ranker/{trader}.pkl"
        for trader in ("stable", "trend", "opportunistic", "explorer")
    }
    candidate_path = tmp_path / "candidate.json"
    candidate_path.write_text(
        json.dumps(
            {
                "stock_selection_by_trader": {
                    trader: {"diagnostics": {"model_path": model_path}}
                    for trader, model_path in expected_model_paths.items()
                }
            }
        ),
        encoding="utf-8",
    )
    actual_model_paths = {
        **expected_model_paths,
        "trend": "/app/models/stock_selection_lgbm_ranker/trend_stale.pkl",
    }
    monkeypatch.setattr(
        eval_flow_helpers,
        "_build_isolated_formal_reference_selector_snapshots",
        lambda **_: {
            "status": "ok",
            "snapshot_root": str((tmp_path / "rebuilt").as_posix()),
            "stock_selector_version_id": "selector-v1",
            "selector_identity_scope": "trader_model_path",
            "stock_selector_model_path": actual_model_paths["explorer"],
            "stock_selector_model_path_by_trader": actual_model_paths,
        },
    )

    result = eval_flow_helpers._resolve_formal_reference_current_selector_snapshot_root(
        runtime_dir=tmp_path,
        formal_candidate_snapshot_binding={
            "status": "required",
            "candidate_snapshot_path": str(candidate_path.as_posix()),
            "expected_stock_selector_version_id": "selector-v1",
            "source_snapshot_root": str((tmp_path / "missing").as_posix()),
        },
        trading_days=["2026-07-31"],
        isolated_snapshot_root=tmp_path / "rebuilt",
        trader_type="explorer",
    )

    assert result["status"] == "blocked"
    assert result["reason"] == "formal_reference_selector_model_path_mismatch_by_trader"
    assert result["mismatches_by_trader"] == {
        "trend": {
            "expected_stock_selector_model_path": expected_model_paths["trend"],
            "actual_stock_selector_model_path": actual_model_paths["trend"],
        }
    }


def test_formal_reference_sidecar_retry_reuses_its_frozen_incumbent_registry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_formal_reference_preroll(monkeypatch)
    runtime_dir = tmp_path / "runtime_data"
    run_dir = runtime_dir / "training_runs" / "demo_run"
    sidecar_dir = run_dir / "formal_reference_eval"
    sidecar_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    manifest_path.write_text("{}", encoding="utf-8")
    current_registry = {
        "incumbents": {
            trader: {
                "artifact_id": f"{trader}_newer",
                "run_id": f"{trader}_newer_run",
                "manifest_path": str(manifest_path),
                "signature": {"version": "newer"},
            }
            for trader in ("stable", "trend", "opportunistic", "explorer")
        }
    }
    frozen_registry = {
        "incumbents": {
            trader: {
                "artifact_id": f"{trader}_frozen",
                "run_id": f"{trader}_frozen_run",
                "manifest_path": str(manifest_path),
                "signature": {"version": "frozen"},
            }
            for trader in ("stable", "trend", "opportunistic", "explorer")
        }
    }
    (runtime_dir / "trader_rl_incumbent_registry.json").write_text(
        json.dumps(current_registry, ensure_ascii=False), encoding="utf-8"
    )
    (sidecar_dir / "incumbent_trader_rl_serving_registry_override.json").write_text(
        json.dumps(frozen_registry, ensure_ascii=False), encoding="utf-8"
    )
    monkeypatch.setattr(
        eval_flow_helpers,
        "_resolve_formal_reference_current_selector_snapshot_root",
        lambda **_: {
            "status": "ok",
            "snapshot_root": "runtime_data/research/frozen_selector",
            "stock_selector_version_id": "selector_frozen_20260720",
        },
    )
    monkeypatch.setattr(eval_flow_helpers, "_resolve_formal_reference_account_snapshot_root", lambda **_: "")
    monkeypatch.setattr(
        eval_flow_helpers,
        "_build_run_isolated_formal_reference_account",
        lambda **_: {"account_snapshot_root": "runtime_data/research_accounts/demo"},
    )
    monkeypatch.setattr(eval_flow_helpers, "_account_snapshot_root_has_days", lambda **_: True)

    result = _build_formal_reference_eval_sidecar_contract(
        run_dir=run_dir,
        run_id="demo_run",
        trader_type="opportunistic",
        as_of_date="2026-06-22",
        artifact_id="opportunistic_candidate",
        challenger_compare_summary={},
        challenger_compare_score=0.0,
        promotion_decision={},
        compatibility_signature={"observation": "v11"},
        fair25d_trading_days=_fair25_days("2026-06-22"),
    )

    incumbent = json.loads(
        Path(str(result["incumbent_current_incumbents_snapshot_path"])).read_text(encoding="utf-8")
    )
    assert incumbent["rl_incumbents"]["by_trader"]["opportunistic"]["artifact_id"] == (
        "opportunistic_frozen"
    )


def test_formal_reference_sidecar_preserves_artifact_date_on_newer_eval_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_formal_reference_preroll(monkeypatch)
    runtime_dir = tmp_path / "runtime_data"
    run_dir = runtime_dir / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True)
    manifest_path = run_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps({"as_of_date": "2026-07-31"}),
        encoding="utf-8",
    )
    registry = {
        "incumbents": {
            trader: {
                "artifact_id": f"{trader}_incumbent",
                "run_id": f"{trader}_run",
                "manifest_path": str(manifest_path),
                "signature": {"version": "v11"},
            }
            for trader in ("stable", "trend", "opportunistic", "explorer")
        }
    }
    (runtime_dir / "trader_rl_incumbent_registry.json").write_text(
        json.dumps(registry), encoding="utf-8"
    )
    frozen_registry = json.loads(json.dumps(registry))
    frozen_registry["incumbents"]["trend"]["artifact_id"] = "trend_frozen_for_batch"
    frozen_registry_path = runtime_dir / "frozen_batch_registry.json"
    frozen_registry_path.write_text(json.dumps(frozen_registry), encoding="utf-8")
    monkeypatch.setattr(
        eval_flow_helpers,
        "_resolve_formal_reference_current_selector_snapshot_root",
        lambda **_: {
            "status": "ok",
            "snapshot_root": "runtime_data/research/frozen_selector",
            "stock_selector_version_id": "selector_20260803",
        },
    )
    monkeypatch.setattr(eval_flow_helpers, "_resolve_formal_reference_account_snapshot_root", lambda **_: "")
    monkeypatch.setattr(
        eval_flow_helpers,
        "_build_run_isolated_formal_reference_account",
        lambda **_: {"account_snapshot_root": "runtime_data/research_accounts/demo"},
    )
    monkeypatch.setattr(eval_flow_helpers, "_account_snapshot_root_has_days", lambda **_: True)

    sidecar_dir = run_dir / "policy_raw_compare" / "recheck_20260803"
    result = _build_policy_raw_compare_sidecar_contract(
        run_dir=run_dir,
        run_id="demo_run",
        trader_type="trend",
        as_of_date="2026-08-03",
        artifact_id="trend_candidate",
        challenger_compare_summary={},
        challenger_compare_score=0.0,
        promotion_decision={},
        compatibility_signature={"observation": "v11"},
        selection_as_of_date="2026-08-03",
        fair25d_trading_days=_fair25_days("2026-08-03"),
        selection_identity={
            "candidate_snapshot_kind": "selector_snapshot",
            "candidate_snapshot_as_of_date": "2026-08-03",
            "fine_symbols_hash": "fine-demo",
            "observation_schema_version": "obs-v11",
        },
        frozen_incumbent_registry_path=str(frozen_registry_path),
        sidecar_dir_override=sidecar_dir,
    )

    request = json.loads(Path(str(result["request_path"])).read_text(encoding="utf-8"))
    assert Path(str(result["request_path"])).parent == sidecar_dir
    assert request["request_kind"] == "paired_policy_raw"
    assert request["trader_types"] == ["stable", "trend", "opportunistic", "explorer"]
    assert request["runtime_channel"].startswith("research_recheck_trend_")
    assert request["incumbent_runtime_channel"] == f"{request['runtime_channel']}_incumbent"
    assert request["selection_identity"] == {
        "candidate_snapshot_kind": "selector_snapshot",
        "candidate_snapshot_as_of_date": "2026-08-03",
        "fine_symbols_hash": "fine-demo",
        "observation_schema_version": "obs-v11",
    }
    override = json.loads(
        Path(str(request["trader_rl_serving_registry_override_path"])).read_text(
            encoding="utf-8"
        )
    )
    snapshot = json.loads(
        Path(str(request["current_incumbents_snapshot_override_path"])).read_text(
            encoding="utf-8"
        )
    )
    assert request["as_of_date"] == "2026-08-03"
    assert request["artifact_as_of_date"] == "2026-07-31"
    assert override["incumbents"]["trend"]["as_of_date"] == "2026-07-31"
    assert snapshot["rl_incumbents"]["by_trader"]["trend"]["as_of_date"] == "2026-07-31"
    incumbent_override = json.loads(
        Path(str(request["incumbent_trader_rl_serving_registry_override_path"])).read_text(
            encoding="utf-8"
        )
    )
    assert incumbent_override["incumbents"]["trend"]["artifact_id"] == "trend_frozen_for_batch"


@pytest.mark.parametrize("dry_run", [True, False])
@pytest.mark.parametrize("tamper", ["", "generated_plan_root_base", "incumbent_trajectory_output_dir", "selection_identity", "refresh_derived", "runtime_channel", "frozen_incumbent"])
def test_policy_raw_oos_recheck_adapter_separates_training_cutoff_and_forces_research_account(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dry_run: bool, tamper: str,
) -> None:
    run_dir = tmp_path / "runtime_data" / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True)
    frozen_path = run_dir / "frozen_incumbents.json"
    frozen_registry = {"incumbents": {seat: {"artifact_id": f"{seat}_old"}
                                    for seat in ("stable", "trend", "opportunistic", "explorer")}}
    frozen_path.write_text(json.dumps(frozen_registry), encoding="utf-8")
    (run_dir / "manifest.json").write_text(
        json.dumps(
            {
                "status": "completed",
                "run_id": "demo_run",
                "trader_type": "trend",
                "as_of_date": "2026-08-12",
                "stages": {"artifact": {"artifact_id": "trend_candidate"}},
                "metadata": {
                    "frozen_incumbent_registry_path": str(frozen_path),
                    "trader_type": "trend",
                    "as_of_date": "2026-08-12",
                    "model_compatibility_signature": {"observation_schema_version": "v11"},
                    "formal_candidate_snapshot_binding": {
                        "status": "required",
                        "candidate_snapshot_path": "runtime_data/research/candidate.json",
                        "expected_stock_selector_version_id": "selector_v1",
                        "source_snapshot_root": "runtime_data/research/selector_history",
                    },
                    "selector_replay_identity": {
                        "status": "ready",
                        "selector_version_id": "selector_v1",
                        "selector_config": {"version_id": "selector_v1"},
                        "selector_config_digest": "selector-config-digest",
                        "candidate_generation_version_id": "candidate_v1",
                        "candidate_generation_config": {"config_version_id": "candidate_v1"},
                        "candidate_generation_config_digest": "candidate-config-digest",
                        "model_content_identities_by_trader": {
                            "stable": {"sha256": "stable"},
                            "trend": {"sha256": "trend"},
                            "opportunistic": {"sha256": "opportunistic"},
                            "explorer": {"sha256": "explorer"},
                        },
                        "selector_manifest_content_identity": {"sha256": "manifest"},
                    },
                    "compare_summary": {},
                    "promotion_decision": {},
                    "compare_config_effective": {"min_improvement_threshold": 0.004},
                },
            }
        ),
        encoding="utf-8",
    )
    captured: dict[str, object] = {}
    monkeypatch.setattr(
        eval_flow_helpers,
        "_resolve_formal_reference_trading_days",
        lambda *, as_of_date, horizon_days: _fair25_days(str(as_of_date)),
    )

    def _fake_builder(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        sidecar = Path(str(kwargs["sidecar_dir_override"]))
        sidecar.mkdir(parents=True, exist_ok=True)
        request_path = sidecar / "policy_raw_compare_request.json"
        request_path.write_text(
            json.dumps(
                {
                    "run_id": kwargs["run_id"],
                    "trader_type": kwargs["trader_type"],
                    "artifact_id": kwargs["artifact_id"],
                    "artifact_as_of_date": "2026-08-12",
                    "evaluation_window_start": _fair25_days("2026-09-16")[0],
                    "evaluation_window_end": kwargs["as_of_date"],
                    "account_snapshot_root": str(sidecar / "research_accounts" / "cash_200000_test"),
                    "trader_rl_serving_registry_override_path": str(sidecar / "trader_registry.json"),
                    "incumbent_trader_rl_serving_registry_override_path": str(sidecar / "incumbent_registry.json"),
                    "current_incumbents_snapshot_override_path": str(sidecar / "challenger_snapshot.json"),
                    "incumbent_current_incumbents_snapshot_override_path": str(sidecar / "incumbent_snapshot.json"),
                    "generated_plan_root_base": str(sidecar / "generated_plans" / "challenger"),
                    "incumbent_generated_plan_root_base": str(sidecar / "generated_plans" / "incumbent"),
                    "trajectory_output_dir": str(sidecar / "trajectories" / "challenger"),
                    "incumbent_trajectory_output_dir": str(sidecar / "trajectories" / "incumbent"),
                    "evaluation_trading_days": kwargs["fair25d_trading_days"],
                    "replay_trading_days": _fair_replay_days("2026-09-16"),
                    "selection_identity": kwargs["selection_identity"],
                    "evaluation_target_source": "policy_raw_seat_local",
                    "evaluation_seat_allocation_mode": "equal_seat",
                    "alignment_mode": "formal-current",
                    "replay_mode": "rebuild_all_with_current_incumbents",
                    "horizons": [25],
                    "trader_types": ["stable", "trend", "opportunistic", "explorer"],
                    "refresh_derived": False, "dry_run": False, "prepare_only": False, "write_reports": True,
                    "runtime_channel": "research_recheck_test", "incumbent_runtime_channel": "research_recheck_test_incumbent",
                    "notes": [],
                }
            ),
            encoding="utf-8",
        )
        (sidecar / "incumbent_registry.json").write_text(json.dumps(frozen_registry), encoding="utf-8")
        return {"status": "planned", "request_path": str(request_path)}

    monkeypatch.setattr(eval_flow_helpers, "_build_policy_raw_compare_sidecar_contract", _fake_builder)
    monkeypatch.setattr(eval_flow_helpers, "_resolve_formal_reference_replay_trading_days",
                        lambda **kwargs: _fair_replay_days("2026-09-16"))
    result = build_policy_raw_oos_recheck_request(
        run_dir=run_dir,
        evaluation_end_date="2026-09-16",
        fair25d_trading_days=_fair25_days("2026-09-16"),
        dry_run=dry_run,
    )

    if dry_run:
        assert result["status"] == "preflight_ready"
        assert not captured
        assert not (run_dir / "policy_raw_compare").exists()
        return
    assert result["status"] == "planned"
    assert result["promotion_metric_scope"] == "post_training_oos"
    assert captured["as_of_date"] == "2026-09-16"
    assert captured["force_isolated_research_account"] is True
    request = json.loads(Path(str(result["request_path"])).read_text(encoding="utf-8"))
    assert request["training_as_of_date"] == "2026-08-12"
    assert request["evaluation_end_date"] == "2026-09-16"
    assert request["promotion_metric_scope"] == "post_training_oos"
    assert "strict_post_training_oos_only" in request["notes"]
    request_path = Path(str(result["request_path"]))
    if tamper == "frozen_incumbent":
        (request_path.parent / "incumbent_registry.json").write_text("{}", encoding="utf-8")
    elif tamper:
        request[tamper] = True if tamper == "refresh_derived" else {} if tamper == "selection_identity" else str(tmp_path / "formal")
        request_path.write_text(json.dumps(request), encoding="utf-8")
    before = {p: p.read_bytes() for p in run_dir.rglob("*") if p.is_file()}
    again = build_policy_raw_oos_recheck_request(run_dir=run_dir, evaluation_end_date="2026-09-16", dry_run=True)
    assert again["status"] == ("blocked" if tamper else "existing")
    assert {p: p.read_bytes() for p in run_dir.rglob("*") if p.is_file()} == before


def test_policy_raw_oos_recheck_adapter_rejects_overlap_before_writing(tmp_path: Path) -> None:
    run_dir = tmp_path / "runtime_data" / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True)
    (run_dir / "manifest.json").write_text(
        json.dumps(
            {
                "status": "completed",
                "run_id": "demo_run",
                "trader_type": "trend",
                "as_of_date": "2026-08-12",
                "stages": {"artifact": {"artifact_id": "trend_candidate"}},
                "metadata": {},
            }
        ),
        encoding="utf-8",
    )
    result = build_policy_raw_oos_recheck_request(
        run_dir=run_dir,
        evaluation_end_date="2026-08-12",
        fair25d_trading_days=_fair25_days("2026-08-12"),
    )
    assert result["status"] == "blocked"
    assert result["reason"] == "policy_raw_oos_window_not_after_training_cutoff"
    assert not (run_dir / "policy_raw_compare").exists()


def test_policy_raw_oos_recheck_adapter_rejects_missing_selector_identity_before_writing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        eval_flow_helpers,
        "_resolve_formal_reference_trading_days",
        lambda *, as_of_date, horizon_days: _fair25_days(str(as_of_date)),
    )
    run_dir = tmp_path / "runtime_data" / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True)
    (run_dir / "manifest.json").write_text(
        json.dumps(
            {
                "status": "completed",
                "run_id": "demo_run",
                "trader_type": "trend",
                "as_of_date": "2026-08-12",
                "stages": {"artifact": {"artifact_id": "trend_candidate"}},
                "metadata": {
                    "formal_candidate_snapshot_binding": {
                        "status": "required",
                        "candidate_snapshot_path": "runtime_data/research/candidate.json",
                        "expected_stock_selector_version_id": "selector_v1",
                        "source_snapshot_root": "runtime_data/research/selector_history",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    result = build_policy_raw_oos_recheck_request(
        run_dir=run_dir,
        evaluation_end_date="2026-09-16",
        fair25d_trading_days=_fair25_days("2026-09-16"),
    )
    assert result["status"] == "blocked"
    assert result["reason"] == "policy_raw_oos_selector_replay_identity_missing"
    assert not (run_dir / "policy_raw_compare").exists()


def test_formal_reference_sidecar_contract_reuses_current_fair_account_snapshot_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_formal_reference_preroll(monkeypatch)
    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    run_dir = runtime_dir / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True, exist_ok=True)
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "incumbents": {
                    "stable": {"artifact_id": "stable_old"},
                    "trend": {"artifact_id": "trend_old"},
                    "opportunistic": {"artifact_id": "opp_old"},
                    "explorer": {"artifact_id": "explorer_old"},
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    (runtime_dir / "production_aligned_replay_runtime__research_current_incumbents_fair25d_20260622.json").write_text(
        json.dumps(
            {
                "request": {
                    "account_snapshot_root": "runtime_data/research_accounts/cash_200000_demo",
                }
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    snapshot_dir = runtime_dir / "research_accounts" / "cash_200000_demo" / "account_snapshot_history"
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    for day in _fair_replay_days("2026-06-22"):
        (snapshot_dir / f"{day}_account_snapshot.json").write_text("{}", encoding="utf-8")

    result = _build_formal_reference_eval_sidecar_contract(
        run_dir=run_dir,
        run_id="demo_run",
        trader_type="explorer",
        as_of_date="2026-06-22",
        artifact_id="explorer_candidate_artifact",
        challenger_compare_summary={"profitability_after_fee": 0.1},
        challenger_compare_score=0.9,
        promotion_decision={"decision": "keep_incumbent"},
        compatibility_signature={"observation": "v1"},
        fair25d_trading_days=_fair25_days("2026-06-22"),
    )

    request_payload = json.loads(Path(str(result["request_path"])).read_text(encoding="utf-8"))
    assert request_payload["account_snapshot_root"] == "runtime_data/research_accounts/cash_200000_demo"
    assert request_payload["account_snapshot_source"] == "research_current_incumbents_fair25d_reuse"


def test_formal_reference_sidecar_contract_blocks_selection_date_mismatch(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    run_dir = runtime_dir / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "trader_rl_incumbent_registry.json").write_text(
        json.dumps(
            {
                "incumbents": {
                    "stable": {"artifact_id": "stable_old"},
                    "trend": {"artifact_id": "trend_old"},
                    "opportunistic": {"artifact_id": "opp_old"},
                    "explorer": {"artifact_id": "explorer_old"},
                }
            }
        ),
        encoding="utf-8",
    )

    result = _build_formal_reference_eval_sidecar_contract(
        run_dir=run_dir,
        run_id="demo_run",
        trader_type="trend",
        as_of_date="2026-07-03",
        artifact_id="trend_candidate_artifact",
        challenger_compare_summary={"profitability_after_fee": 0.1},
        challenger_compare_score=0.9,
        promotion_decision={"decision": "keep_incumbent"},
        compatibility_signature={"observation": "v1"},
        selection_as_of_date="2026-07-02",
        fair25d_trading_days=_fair25_days("2026-07-03"),
    )

    assert result["status"] == "blocked"
    assert result["reason"] == "selection_as_of_date_mismatch"
    assert result["request_path"] == ""


def test_formal_reference_sidecar_contract_skips_stale_account_snapshot_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_formal_reference_preroll(monkeypatch)
    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    run_dir = runtime_dir / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True, exist_ok=True)
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "incumbents": {
                    "stable": {"artifact_id": "stable_old"},
                    "trend": {"artifact_id": "trend_old"},
                    "opportunistic": {"artifact_id": "opp_old"},
                    "explorer": {"artifact_id": "explorer_old"},
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (runtime_dir / "production_aligned_replay_runtime__research_current_incumbents_fair25d_20260703.json").write_text(
        json.dumps(
            {
                "request": {
                    "account_snapshot_root": "runtime_data/research_accounts/cash_200000_stale_demo",
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    snapshot_dir = runtime_dir / "research_accounts" / "cash_200000_stale_demo" / "account_snapshot_history"
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    (snapshot_dir / "2026-06-26_account_snapshot.json").write_text("{}", encoding="utf-8")

    result = _build_formal_reference_eval_sidecar_contract(
        run_dir=run_dir,
        run_id="demo_run",
        trader_type="trend",
        as_of_date="2026-07-03",
        artifact_id="trend_candidate_artifact",
        challenger_compare_summary={"profitability_after_fee": 0.1},
        challenger_compare_score=0.9,
        promotion_decision={"decision": "keep_incumbent"},
        compatibility_signature={"observation": "v1"},
        fair25d_trading_days=_fair25_days("2026-07-03"),
    )

    request_payload = json.loads(Path(str(result["request_path"])).read_text(encoding="utf-8"))
    assert request_payload["account_snapshot_root"] != "runtime_data/research_accounts/cash_200000_stale_demo"
    assert request_payload["account_snapshot_source"] == "run_isolated_research_200k_generated"


def test_formal_reference_sidecar_contract_reuses_global_fair_account_snapshot_root_for_isolated_trial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_formal_reference_preroll(monkeypatch)
    monkeypatch.chdir(tmp_path)
    global_runtime_dir = tmp_path / "runtime_data"
    trial_runtime_dir = (
        global_runtime_dir
        / "experiments"
        / "optuna"
        / "study_demo"
        / "trial_runtime"
        / "trial_000"
    )
    run_dir = trial_runtime_dir / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True, exist_ok=True)
    registry_path = trial_runtime_dir / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "incumbents": {
                    "stable": {"artifact_id": "stable_old"},
                    "trend": {"artifact_id": "trend_old"},
                    "opportunistic": {"artifact_id": "opp_old"},
                    "explorer": {"artifact_id": "explorer_old"},
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (
        global_runtime_dir
        / "production_aligned_replay_runtime__research_current_incumbents_fair25d_20260626.json"
    ).write_text(
        json.dumps(
            {
                "request": {
                    "account_snapshot_root": "runtime_data/research_accounts/cash_200000_global_demo",
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    snapshot_dir = (
        global_runtime_dir / "research_accounts" / "cash_200000_global_demo" / "account_snapshot_history"
    )
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    for day in _fair_replay_days("2026-06-26"):
        (snapshot_dir / f"{day}_account_snapshot.json").write_text("{}", encoding="utf-8")

    result = _build_formal_reference_eval_sidecar_contract(
        run_dir=run_dir,
        run_id="demo_run",
        trader_type="trend",
        as_of_date="2026-06-26",
        artifact_id="trend_candidate_artifact",
        challenger_compare_summary={"profitability_after_fee": 0.1},
        challenger_compare_score=0.9,
        promotion_decision={"decision": "keep_incumbent"},
        compatibility_signature={"observation": "v1"},
        fair25d_trading_days=_fair25_days("2026-06-26"),
    )

    request_payload = json.loads(Path(str(result["request_path"])).read_text(encoding="utf-8"))
    assert request_payload["account_snapshot_root"] == "runtime_data/research_accounts/cash_200000_global_demo"


def test_formal_reference_sidecar_contract_runtime_channel_is_unique_per_run_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_formal_reference_preroll(monkeypatch)
    runtime_dir = tmp_path / "runtime_data"
    run_dir_a = runtime_dir / "training_runs" / "rl_trend_20260701_093615_44727"
    run_dir_b = runtime_dir / "training_runs" / "rl_trend_20260701_123425_44727"
    run_dir_a.mkdir(parents=True, exist_ok=True)
    run_dir_b.mkdir(parents=True, exist_ok=True)
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "incumbents": {
                    "stable": {"artifact_id": "stable_old"},
                    "trend": {"artifact_id": "trend_old"},
                    "opportunistic": {"artifact_id": "opp_old"},
                    "explorer": {"artifact_id": "explorer_old"},
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    result_a = _build_formal_reference_eval_sidecar_contract(
        run_dir=run_dir_a,
        run_id="rl_trend_20260701_093615_44727",
        trader_type="trend",
        as_of_date="2026-06-26",
        artifact_id="trend_candidate_a",
        challenger_compare_summary={"profitability_after_fee": 0.1},
        challenger_compare_score=0.9,
        promotion_decision={"decision": "keep_incumbent"},
        compatibility_signature={"observation": "v1"},
        fair25d_trading_days=_fair25_days("2026-06-26"),
    )
    result_b = _build_formal_reference_eval_sidecar_contract(
        run_dir=run_dir_b,
        run_id="rl_trend_20260701_123425_44727",
        trader_type="trend",
        as_of_date="2026-06-26",
        artifact_id="trend_candidate_b",
        challenger_compare_summary={"profitability_after_fee": 0.11},
        challenger_compare_score=0.91,
        promotion_decision={"decision": "keep_incumbent"},
        compatibility_signature={"observation": "v1"},
        fair25d_trading_days=_fair25_days("2026-06-26"),
    )

    assert result_a["runtime_channel"] != result_b["runtime_channel"]
    request_payload = json.loads(
        (run_dir_a / "formal_reference_eval" / "formal_reference_eval_request.json").read_text(
            encoding="utf-8"
        )
    )
    assert request_payload["evaluation_seat_allocation_mode"] == "equal_seat"
    assert len(str(request_payload["runtime_channel"])) <= 64
    assert len(str(request_payload["incumbent_runtime_channel"])) <= 64
    assert (
        str(request_payload["runtime_channel"])[:64]
        != str(request_payload["incumbent_runtime_channel"])[:64]
    )


def test_execute_formal_reference_eval_sidecar_returns_compare_summary(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    run_dir = runtime_dir / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True, exist_ok=True)
    request_path = run_dir / "formal_reference_eval" / "formal_reference_eval_request.json"
    request_path.parent.mkdir(parents=True, exist_ok=True)
    offline_eval_history = runtime_dir / "trading_plan_offline_eval_history" / "demo.json"
    offline_eval_history.parent.mkdir(parents=True, exist_ok=True)
    offline_eval_history.write_text(
        json.dumps(
            {
                "window_end": "2026-06-22",
                "explorer__25": {
                    "window_start": _fair25_days("2026-06-22")[0],
                    "window_end": "2026-06-22",
                    "horizon": 25,
                    "plan_coverage_ratio": 1.0,
                    "effective_25d_evidence": {"status": "ok"},
                    "candidate": {
                        "replay_mode": "formal_current_order_based_v1",
                        "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS,
                        "metrics": {
                            "total_return": 0.12,
                            "max_drawdown": -0.05,
                            "win_rate": 0.58,
                            "profit_factor": 1.8,
                            "sharpe_ratio": 1.2,
                            "final_value": 112000.0,
                            "fees_total": 120.0,
                            "trade_count": 7,
                        },
                    },
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    request_path.write_text(
        json.dumps(
            {
                **_formal_reference_window_fields("2026-06-22"),
                "as_of_date": "2026-05-18",
                # The fair-window end is not the model training cutoff.  The
                # temporal gate must use this artifact date for PIT qualification.
                "artifact_as_of_date": "2026-05-30",
                "trader_types": ["stable", "trend", "opportunistic", "explorer"],
                "horizons": [25],
                "replay_mode": "rebuild_all_with_current_incumbents",
                "window_sampling": "latest_only",
                "plan_root": "reports/trader_plans",
                "snapshot_root": "runtime_data/stock_selection_history",
                "generated_plan_root_base": "runtime_data/generated/demo",
                "account_snapshot_root": "runtime_data/research_accounts/demo",
                "write_reports": True,
                "retention_days": 365,
                "refresh_derived": False,
                "dry_run": False,
                "prepare_only": False,
                "use_resume": True,
                "request_source": "test",
                "runtime_channel": "research_demo",
                "alignment_mode": "formal-current",
                "selection_identity": {
                    "candidate_snapshot_kind": "selector_snapshot",
                    "broad_symbols_hash": "broad-fixture",
                    "fine_symbols_hash": "fine-fixture",
                },
                "trader_rl_serving_registry_override_path": "runtime_data/override.json",
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    replay_calls: list[dict[str, object]] = []

    def _fake_replay(**kwargs: object) -> dict[str, object]:
        replay_calls.append(dict(kwargs))
        return {
            "results": {
                "effective_plan_root": "runtime_data/generated/demo/abc",
                "fairness_window_qualification": {
                    "status": "ok",
                    "can_be_used_for_replace_decision": True,
                    "required_for_replace_decision": True,
                },
                "offline_eval_replay": {
                    "items": [
                        {
                            "artifacts": {
                                "research_snapshot": str(offline_eval_history.as_posix()),
                            }
                        }
                    ]
                },
            }
        }

    monkeypatch.setattr(
        eval_flow_helpers,
        "_build_rolling_research_account_evidence",
        lambda **_kwargs: _continuous_account_evidence(),
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_eval_flow_helpers.generate_production_aligned_replay_report",
        _fake_replay,
    )

    result = _execute_formal_reference_eval_sidecar(
        runtime_dir=runtime_dir,
        request_path=request_path,
        trader_type="explorer",
        artifact_id="candidate_artifact",
    )

    assert result["status"] == "executed"
    compare_summary = _require_mapping(result["compare_summary"])
    assert compare_summary["status"] == "degraded"
    fairness = _require_mapping(result["fairness_window_qualification"])
    assert fairness["temporal_oos_status"] == "research_current_overlap"
    assert fairness["temporal_oos_qualification"]["challenger_training_as_of_date"] == "2026-05-30"
    assert compare_summary["profitability_after_fee"] == 0.12
    assert "rolling_20d_profitability_after_fee_p50" not in compare_summary
    assert compare_summary["quality_gate_passed"] is False
    assert replay_calls[0]["trajectory_output_dir"] == str(
        (request_path.parent / "trajectories" / "challenger").as_posix()
    )
    assert replay_calls[0]["use_resume"] is True
    assert replay_calls[0]["selection_identity"] == {
        "candidate_snapshot_kind": "selector_snapshot",
        "broad_symbols_hash": "broad-fixture",
        "fine_symbols_hash": "fine-fixture",
    }
    result_path = request_path.parent / "formal_reference_eval_result.json"
    result_payload = json.loads(result_path.read_text(encoding="utf-8"))
    assert result_payload["status"] == "executed"
    assert result_payload["request_sha256"]
    assert result_payload["compare_summary"]["profitability_after_fee"] == 0.12


def test_execute_formal_reference_eval_sidecar_returns_paired_incumbent_candidate(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    run_dir = runtime_dir / "training_runs" / "demo_run"
    sidecar_dir = run_dir / "formal_reference_eval"
    sidecar_dir.mkdir(parents=True, exist_ok=True)
    request_path = sidecar_dir / "formal_reference_eval_request.json"
    incumbent_registry_path = sidecar_dir / "incumbent_registry.json"
    challenger_registry_path = sidecar_dir / "challenger_registry.json"
    incumbent_registry_path.write_text(
        json.dumps(
            {
                "incumbents": {
                    "trend": {
                        "artifact_id": "incumbent_artifact",
                        "manifest_path": "runtime_data/training_runs/incumbent/manifest.json",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    challenger_manifest_path = run_dir / "manifest.json"
    challenger_manifest_path.write_text(
        json.dumps(
            {
                "status": "completed",
                "stages": {"artifact": {"artifact_id": "challenger_artifact"}},
            }
        ),
        encoding="utf-8",
    )
    challenger_registry_path.write_text(
        json.dumps(
            {
                "incumbents": {
                    "trend": {
                        "artifact_id": "challenger_artifact",
                        "manifest_path": str(challenger_manifest_path.as_posix()),
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    def _write_eval(path: Path, *, total_return: float) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                {
                    "window_end": "2026-06-22",
                    "trend__25": {
                        "window_start": _fair25_days("2026-06-22")[0],
                        "window_end": "2026-06-22",
                        "horizon": 25,
                        "plan_coverage_ratio": 1.0,
                        "candidate": {
                            "metrics": {
                                "total_return": total_return,
                                "max_drawdown": -0.05,
                                "win_rate": 0.58,
                                "profit_factor": 1.8,
                                "sharpe_ratio": 1.2,
                                "final_value": 200000.0 * (1.0 + total_return),
                                "fees_total": 120.0,
                                "trade_count": 7,
                            },
                        },
                    },
                }
            ),
            encoding="utf-8",
        )

    incumbent_eval_path = runtime_dir / "trading_plan_offline_eval_history" / "incumbent.json"
    challenger_eval_path = runtime_dir / "trading_plan_offline_eval_history" / "challenger.json"
    _write_eval(incumbent_eval_path, total_return=0.05)
    _write_eval(challenger_eval_path, total_return=0.12)
    request_path.write_text(
        json.dumps(
            {
                **_formal_reference_window_fields("2026-06-22"),
                "trader_types": ["stable", "trend", "opportunistic", "explorer"],
                "horizons": [25],
                "replay_mode": "rebuild_all_with_current_incumbents",
                "window_sampling": "latest_only",
                "generated_plan_root_base": "runtime_data/generated/challenger",
                "incumbent_generated_plan_root_base": "runtime_data/generated/incumbent",
                "account_snapshot_root": "runtime_data/research_accounts/cash_200000_demo",
                "write_reports": True,
                "runtime_channel": "research_challenger",
                "incumbent_runtime_channel": "research_incumbent",
                "alignment_mode": "formal-current",
                "evaluation_target_source": "policy_raw_seat_local",
                "trader_rl_serving_registry_override_path": str(challenger_registry_path.as_posix()),
                "incumbent_trader_rl_serving_registry_override_path": str(
                    incumbent_registry_path.as_posix()
                ),
            }
        ),
        encoding="utf-8",
    )

    replay_calls: list[dict[str, object]] = []

    def _fake_replay(**kwargs: object) -> dict[str, object]:
        replay_calls.append(dict(kwargs))
        registry_path = str(kwargs.get("trader_rl_serving_registry_override_path") or "")
        eval_path = incumbent_eval_path if registry_path == str(incumbent_registry_path.as_posix()) else challenger_eval_path
        return {
            "status": "ok",
            "results": {
                "effective_plan_root": str(kwargs.get("generated_plan_root_base") or ""),
                "fairness_window_qualification": {
                    "status": "ok",
                    "can_be_used_for_replace_decision": True,
                    "required_for_replace_decision": True,
                },
                "frozen_replay_input_digests": {
                    "selector_snapshot": {
                        "status": "ok",
                        "content_digest": "selector_same",
                    },
                    "account_seed": {
                        "status": "ok",
                        "content_digest": "account_same",
                    },
                },
                "policy_raw_equal_seat_account_contract": {
                    "status": "ok",
                    "contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
                },
                "offline_eval_replay": {
                    "items": [{"artifacts": {"history": str(eval_path.as_posix())}}]
                },
            },
        }

    monkeypatch.setattr(
        eval_flow_helpers,
        "_build_rolling_research_account_evidence",
        lambda **_kwargs: _continuous_account_evidence(),
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_eval_flow_helpers.generate_production_aligned_replay_report",
        _fake_replay,
    )

    result = _execute_formal_reference_eval_sidecar(
        runtime_dir=runtime_dir,
        request_path=request_path,
        trader_type="trend",
        artifact_id="challenger_artifact",
    )

    assert result["status"] == "executed"
    assert result["evidence_source"] == "research_paired_fair25d_fallback"
    compare_summary = _require_mapping(result["compare_summary"])
    incumbent_candidate = _require_mapping(result["incumbent_compare_candidate"])
    incumbent_summary = _require_mapping(incumbent_candidate["summary"])
    incumbent_execution = _require_mapping(result["incumbent_formal_reference_eval"])
    assert compare_summary["profitability_after_fee"] == 0.12
    assert incumbent_candidate["artifact_id"] == "incumbent_artifact"
    assert incumbent_summary["profitability_after_fee"] == 0.05
    assert incumbent_execution["evaluation_target_source"] == "policy_raw_seat_local"
    assert {str(call["trajectory_output_dir"]) for call in replay_calls} == {
        str((sidecar_dir / "trajectories" / "challenger").as_posix()),
        str((sidecar_dir / "trajectories" / "incumbent").as_posix()),
    }


def test_execute_formal_reference_eval_sidecar_rejects_window_mismatch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    run_dir = runtime_dir / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True, exist_ok=True)
    request_path = run_dir / "formal_reference_eval" / "formal_reference_eval_request.json"
    request_path.parent.mkdir(parents=True, exist_ok=True)
    offline_eval_history = runtime_dir / "trading_plan_offline_eval_history" / "demo.json"
    offline_eval_history.parent.mkdir(parents=True, exist_ok=True)
    offline_eval_history.write_text(
        json.dumps(
            {
                "window_end": "2026-06-26",
                "trend__25": {
                    "window_start": "2026-05-25",
                    "window_end": "2026-06-26",
                    "horizon": 25,
                    "plan_coverage_ratio": 1.0,
                    "candidate": {
                        "metrics": {
                            "total_return": 0.08,
                            "max_drawdown": -0.05,
                            "win_rate": 0.58,
                            "profit_factor": 1.8,
                            "sharpe_ratio": 1.2,
                            "final_value": 108000.0,
                            "fees_total": 120.0,
                            "trade_count": 7,
                        },
                    },
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    request_path.write_text(
        json.dumps(
            {
                **_formal_reference_window_fields("2026-07-03"),
                "trader_types": ["stable", "trend", "opportunistic", "explorer"],
                "horizons": [25],
                "replay_mode": "rebuild_all_with_current_incumbents",
                "window_sampling": "latest_only",
                "plan_root": "reports/trader_plans",
                "snapshot_root": "runtime_data/stock_selection_history",
                "generated_plan_root_base": "runtime_data/generated/demo",
                "account_snapshot_root": "runtime_data/research_accounts/demo",
                "write_reports": True,
                "retention_days": 365,
                "refresh_derived": False,
                "dry_run": False,
                "prepare_only": False,
                "use_resume": True,
                "request_source": "test",
                "runtime_channel": "research_demo",
                "alignment_mode": "formal-current",
                "trader_rl_serving_registry_override_path": "runtime_data/override.json",
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    def _fake_replay(**_: object) -> dict[str, object]:
        return {
            "status": "ok",
            "results": {
                "effective_plan_root": "runtime_data/generated/demo/abc",
                "fairness_window_qualification": {
                    "status": "ok",
                    "can_be_used_for_replace_decision": True,
                    "required_for_replace_decision": True,
                },
                "offline_eval_replay": {
                    "items": [
                        {
                            "artifacts": {
                                "history": str(offline_eval_history.as_posix()),
                            }
                        }
                    ]
                },
            },
        }

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_eval_flow_helpers.generate_production_aligned_replay_report",
        _fake_replay,
    )

    result = _execute_formal_reference_eval_sidecar(
        runtime_dir=runtime_dir,
        request_path=request_path,
        trader_type="trend",
        artifact_id="trend_candidate_artifact",
    )

    assert result["status"] == "error"
    assert result["reason"] == "formal_reference_offline_eval_window_mismatch"
    assert result["requested_window_end"] == "2026-07-03"
    assert result["compare_window_end"] == "2026-06-26"


def test_execute_formal_reference_eval_sidecar_surfaces_replay_failure_reason(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    run_dir = runtime_dir / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True, exist_ok=True)
    request_path = run_dir / "formal_reference_eval" / "formal_reference_eval_request.json"
    request_path.parent.mkdir(parents=True, exist_ok=True)
    request_path.write_text(
        json.dumps(
            {
                **_formal_reference_window_fields("2026-06-22"),
                "trader_types": ["stable", "trend", "opportunistic", "explorer"],
                "horizons": [25],
                "replay_mode": "rebuild_all_with_current_incumbents",
                "window_sampling": "latest_only",
                "plan_root": "reports/trader_plans",
                "snapshot_root": "runtime_data/stock_selection_history",
                "generated_plan_root_base": "runtime_data/generated/demo",
                "account_snapshot_root": "runtime_data/research_accounts/demo",
                "write_reports": True,
                "retention_days": 365,
                "refresh_derived": False,
                "dry_run": False,
                "prepare_only": False,
                "use_resume": True,
                "request_source": "test",
                "runtime_channel": "research_demo",
                "alignment_mode": "formal-current",
                "trader_rl_serving_registry_override_path": "runtime_data/override.json",
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_eval_flow_helpers.generate_production_aligned_replay_report",
        lambda **_: {
            "status": "error",
            "reason": "no_complete_plan_days_in_range",
            "results": {},
        },
    )

    result = _execute_formal_reference_eval_sidecar(
        runtime_dir=runtime_dir,
        request_path=request_path,
        trader_type="explorer",
        artifact_id="explorer_candidate_artifact",
    )

    assert result["status"] == "error"
    assert result["reason"] == "formal_reference_replay_not_ready"
    assert result["replay_report_status"] == "error"
    assert result["replay_report_reason"] == "no_complete_plan_days_in_range"


def test_build_formal_reference_compare_candidate_loads_current_fair_incumbent(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "trader_rl_incumbent_registry.json").write_text(
        json.dumps(
            {
                "incumbents": {
                    "explorer": {
                        "artifact_id": "explorer_incumbent_artifact",
                        "manifest_path": "/app/runtime_data/training_runs/explorer_incumbent/manifest.json",
                    }
                }
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    report_last_path = runtime_dir / "production_aligned_replay_last__research_current_incumbents_fair25d_20260622.json"
    offline_eval_history = runtime_dir / "trading_plan_offline_eval_history" / "current_incumbent.json"
    offline_eval_history.parent.mkdir(parents=True, exist_ok=True)
    offline_eval_history.write_text(
        json.dumps(
            {
                "window_end": "2026-06-22",
                "explorer__25": {
                    "window_start": "2026-05-19",
                    "window_end": "2026-06-22",
                    "horizon": 25,
                    "plan_coverage_ratio": 1.0,
                    "candidate": {
                        "metrics": {
                            "total_return": 0.09,
                            "max_drawdown": -0.04,
                            "win_rate": 0.55,
                            "profit_factor": 1.6,
                            "sharpe_ratio": 1.1,
                            "final_value": 109000.0,
                            "fees_total": 100.0,
                            "trade_count": 5,
                        },
                    },
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    report_last_path.write_text(
        json.dumps(
            {
                "results": {
                    "fairness_window_qualification": {
                        "status": "ok",
                        "can_be_used_for_replace_decision": True,
                        "required_for_replace_decision": True,
                    },
                    "offline_eval_replay": {
                        "items": [
                            {
                                "artifacts": {
                                    "research_snapshot": str(offline_eval_history.as_posix()),
                                }
                            }
                        ]
                    },
                }
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    (runtime_dir / "production_aligned_replay_runtime__research_current_incumbents_fair25d_20260622.json").write_text(
        json.dumps(
            {
                "report_last_path": str(report_last_path.as_posix()),
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    candidate = _build_formal_reference_compare_candidate(
        runtime_dir=runtime_dir,
        trader_type="explorer",
        as_of_date="2026-06-22",
    )

    assert candidate is not None
    candidate_summary = _require_mapping(candidate["summary"])
    assert candidate["artifact_id"] == "explorer_incumbent_artifact"
    assert candidate_summary["profitability_after_fee"] == 0.09
    assert "rolling_20d_profitability_after_fee_p50" not in candidate_summary


def test_build_formal_reference_compare_candidate_prefers_weights_ssot_200kacct(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "trader_rl_incumbent_registry.json").write_text(
        json.dumps(
            {
                "incumbents": {
                    "trend": {
                        "artifact_id": "trend_incumbent_artifact",
                        "manifest_path": "/app/runtime_data/training_runs/trend_incumbent/manifest.json",
                    }
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    stale_report_last_path = runtime_dir / "production_aligned_replay_last__research_current_incumbents_fair25d_20260703.json"
    stale_offline_eval = runtime_dir / "trading_plan_offline_eval_history" / "stale.json"
    fresh_report_last_path = (
        runtime_dir / "production_aligned_replay_last__research_current_incumbents_fair25d_20260703_200kacct.json"
    )
    fresh_runtime_path = (
        runtime_dir / "production_aligned_replay_runtime__research_current_incumbents_fair25d_20260703_200kacct.json"
    )
    fresh_offline_eval = runtime_dir / "trading_plan_offline_eval_history" / "fresh_200k.json"
    stale_offline_eval.parent.mkdir(parents=True, exist_ok=True)

    def write_offline_eval(path: Path, *, total_return: float, coverage: float) -> None:
        path.write_text(
            json.dumps(
                {
                    "window_end": "2026-07-03",
                    "results": {
                        "trend__25": {
                            "window_start": "2026-05-29",
                            "window_end": "2026-07-03",
                            "horizon": 25,
                            "plan_coverage_ratio": coverage,
                            "candidate": {
                                "metrics": {
                                    "total_return": total_return,
                                    "max_drawdown": -0.04,
                                    "win_rate": 0.55,
                                    "profit_factor": 1.6,
                                    "sharpe_ratio": 1.1,
                                    "final_value": 109000.0,
                                    "fees_total": 100.0,
                                    "trade_count": 5,
                                },
                            },
                        },
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    def write_replay(path: Path, offline_eval_path: Path, *, can_replace: bool) -> None:
        path.write_text(
            json.dumps(
                {
                    "alignment_mode": "formal-current",
                    "results": {
                        "fairness_window_qualification": {
                            "status": "ok" if can_replace else "insufficient_coverage",
                            "can_be_used_for_replace_decision": can_replace,
                            "required_for_replace_decision": True,
                        },
                        "offline_eval_replay": {
                            "items": [
                                {
                                    "window_end": "2026-07-03",
                                    "status": "ok",
                                    "artifacts": {
                                        "history": str(offline_eval_path.as_posix()),
                                    },
                                }
                            ]
                        },
                        "effective_plan_root": "runtime_data/generated/fresh",
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    write_offline_eval(stale_offline_eval, total_return=-0.03, coverage=0.36)
    write_replay(stale_report_last_path, stale_offline_eval, can_replace=False)
    (runtime_dir / "production_aligned_replay_runtime__research_current_incumbents_fair25d_20260703.json").write_text(
        json.dumps({"report_last_path": str(stale_report_last_path.as_posix())}) + "\n",
        encoding="utf-8",
    )

    write_offline_eval(fresh_offline_eval, total_return=0.0518, coverage=1.0)
    write_replay(fresh_report_last_path, fresh_offline_eval, can_replace=True)
    fresh_runtime_path.write_text(
        json.dumps({"report_last_path": str(fresh_report_last_path.as_posix())}) + "\n",
        encoding="utf-8",
    )
    candidate = _build_formal_reference_compare_candidate(
        runtime_dir=runtime_dir,
        trader_type="trend",
        as_of_date="2026-07-03",
    )

    assert candidate is not None
    candidate_summary = _require_mapping(candidate["summary"])
    assert candidate["artifact_id"] == "trend_incumbent_artifact"
    assert candidate_summary["profitability_after_fee"] == 0.0518
    assert "rolling_20d_profitability_after_fee_p50" not in candidate_summary


def test_build_formal_reference_compare_summary_reads_results_wrapped_payload() -> None:
    offline_eval_payload = {
        "window_end": "2026-06-22",
        "results": {
            "explorer__25": {
                "window_start": "2026-05-19",
                "window_end": "2026-06-22",
                "horizon": 25,
                "plan_coverage_ratio": 1.0,
                "effective_25d_evidence": {"status": "ok"},
                "candidate": {
                    "replay_mode": "formal_current_order_based_v1",
                    "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS,
                    "metrics": {
                        "total_return": 0.12,
                        "max_drawdown": -0.05,
                        "win_rate": 0.58,
                        "profit_factor": 1.8,
                        "sharpe_ratio": 1.2,
                        "final_value": 112000.0,
                        "trade_count": 7,
                    },
                    "execution_diagnostics": {"cost": {"fees_total": 120.0}},
                },
            }
        },
    }

    summary = _build_formal_reference_compare_summary(
        offline_eval_payload=offline_eval_payload,
        trader_type="explorer",
        artifact_id="demo_artifact",
        fairness_window_qualification={
            "status": "ok",
            "can_be_used_for_replace_decision": True,
            "required_for_replace_decision": True,
        },
        replay_report={"results": {"effective_plan_root": "runtime_data/generated/demo/abc"}},
        formal_reference_eval={
            "status": "executed",
            "reason": "test",
            "engine_family": "unified_training_evaluator_real_daily_backtest",
        },
    )

    assert summary["status"] == "ready"
    assert summary["profitability_after_fee"] == 0.12
    assert "rolling_20d_profitability_after_fee_p50" not in summary
    assert summary["turnover_cost_ratio"] == pytest.approx(120.0 / 112000.0)
    assert (
        summary["turnover_cost_ratio_source"]
        == "offline_eval.candidate.execution_diagnostics.cost.fees_total/final_value"
    )


def test_temporal_oos_qualification_keeps_overlap_diagnostic_only() -> None:
    qualification = _apply_temporal_oos_qualification(
        fairness_window_qualification={
            "status": "ok",
            "can_be_used_for_replace_decision": True,
            "required_for_replace_decision": True,
        },
        challenger_training_as_of_date="2026-07-30",
        compare_window_start="2026-06-26",
        compare_window_end="2026-07-30",
    )

    assert qualification["status"] == "research_current_overlap"
    assert qualification["can_be_used_for_replace_decision"] is False
    assert qualification["temporal_oos_status"] == "research_current_overlap"


def test_temporal_oos_qualification_accepts_strict_post_training_window() -> None:
    qualification = _apply_temporal_oos_qualification(
        fairness_window_qualification={
            "status": "ok",
            "can_be_used_for_replace_decision": True,
            "required_for_replace_decision": True,
        },
        challenger_training_as_of_date="2026-07-24",
        compare_window_start="2026-07-27",
        compare_window_end="2026-07-31",
    )

    assert qualification["status"] == "ok"
    assert qualification["can_be_used_for_replace_decision"] is True
    assert qualification["temporal_oos_status"] == "ok"


def test_formal_reference_compare_summary_keeps_missing_win_metrics_unknown() -> None:
    summary = _build_formal_reference_compare_summary(
        offline_eval_payload={
            "results": {
                "explorer__25": {
                    "horizon": 25,
                    "plan_coverage_ratio": 1.0,
                    "effective_25d_evidence": {"status": "ok"},
                    "candidate": {
                        "metrics": {
                            "total_return": 0.12,
                            "max_drawdown": -0.05,
                            "sharpe_ratio": 1.2,
                            "final_value": 112000.0,
                        },
                        "execution_diagnostics": {"cost": {"fees_total": 120.0}},
                    },
                }
            }
        },
        trader_type="explorer",
        artifact_id="demo_artifact",
        fairness_window_qualification={"can_be_used_for_replace_decision": True},
        replay_report={"results": {}},
        formal_reference_eval={"status": "executed"},
    )

    assert summary["profit_factor_mean"] is None
    assert summary["win_rate_mean"] is None
    assert summary["positive_day_rate_mean"] is None
    assert summary["trade_win_rate_mean"] is None


def test_formal_reference_compare_summary_fails_closed_when_effective_evidence_is_insufficient() -> None:
    summary = _build_formal_reference_compare_summary(
        offline_eval_payload={
            "results": {
                "trend__25": {
                    "horizon": 25,
                    "plan_coverage_ratio": 1.0,
                    "effective_25d_evidence": {
                        "status": "insufficient",
                        "reason": "insufficient_effective_25d_evidence",
                    },
                    "candidate": {
                        "metrics": {
                            "success": False,
                            "reason": "insufficient_effective_25d_evidence",
                        },
                    },
                }
            }
        },
        trader_type="trend",
        artifact_id="candidate_artifact",
        fairness_window_qualification={
            "status": "ok",
            "can_be_used_for_replace_decision": True,
            "required_for_replace_decision": True,
        },
        replay_report={"results": {"effective_plan_root": "runtime_data/generated/demo/abc"}},
        formal_reference_eval={"status": "executed"},
    )

    assert summary["status"] == "degraded"
    assert summary["quality_gate_passed"] is False
    assert summary["evidence_gate_passed"] is False
    assert summary["effective_25d_evidence_status"] == "insufficient"


def test_formal_current_compare_summary_can_drive_promote_decision() -> None:
    challenger_summary = {
        "trader_type": "explorer",
        "artifact_id": "challenger_artifact",
        "status": "ready",
        "quality_gate_passed": True,
        "evidence_gate_passed": True,
        "profitability_mean": 0.12134106300000025,
        "profitability_after_fee": 0.12134106300000025,
        "profitability_after_fee_source": "offline_eval.candidate.metrics.total_return",
        "profit_factor_mean": 1.8152329923215575,
        "risk_adjusted_return_mean": 3.778311870335785,
        "max_drawdown_mean": -0.05376432336220123,
        "win_rate_mean": 0.5833333333333334,
        "positive_day_rate_mean": 0.5833333333333334,
        "trade_win_rate_mean": 0.5833333333333334,
        "turnover_cost_ratio": 0.0,
        "turnover_cost_ratio_source": "offline_eval.candidate.execution_diagnostics.cost.fees_total/final_value",
        "recent_horizon_window_days": 25,
        "recent_profitability_mean": 0.12134106300000025,
        "recent_profitability_after_fee": 0.12134106300000025,
        "recent_profitability_after_fee_source": "offline_eval.candidate.metrics.total_return",
        "recent_compare_status": "ready",
        "trader_window_band_eval_summaries": {
            "band_20d": {
                "status": "ready",
                "window_days": 20,
                "min_window_days": 18,
                "max_window_days": 22,
                "member_window_days": [18, 19, 20, 21, 22],
                "profitability_after_fee": 0.1036183367233956,
                "profitability_after_fee_source": "offline_eval.candidate.current_fair_window",
                "risk_adjusted_return_mean": 3.778311870335785,
                "max_drawdown_mean": -0.05376432336220123,
                "win_rate_mean": 0.5833333333333334,
                "trade_win_rate_mean": 0.5833333333333334,
                "turnover_cost_ratio": 0.0,
            },
            "band_10d": {
                "status": "ready",
                "window_days": 10,
                "min_window_days": 8,
                "max_window_days": 12,
                "member_window_days": [8, 9, 10, 11, 12],
                "profitability_after_fee": 0.12134106300000025,
                "profitability_after_fee_source": "offline_eval.candidate.current_fair_window",
                "risk_adjusted_return_mean": 3.778311870335785,
                "max_drawdown_mean": -0.05376432336220123,
                "win_rate_mean": 0.5833333333333334,
                "trade_win_rate_mean": 0.5833333333333334,
                "turnover_cost_ratio": 0.0,
            },
            "band_60d": {
                "status": "ready",
                "window_days": 60,
                "min_window_days": 55,
                "max_window_days": 65,
                "member_window_days": [55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65],
                "profitability_after_fee": 0.12134106300000025,
                "profitability_after_fee_source": "offline_eval.candidate.current_fair_window",
                "risk_adjusted_return_mean": 3.778311870335785,
                "max_drawdown_mean": -0.05376432336220123,
                "win_rate_mean": 0.5833333333333334,
                "trade_win_rate_mean": 0.5833333333333334,
                "turnover_cost_ratio": 0.0,
            },
        },
    }
    incumbent_candidate = {
        "artifact_id": "incumbent_artifact",
        "manifest_path": "/app/runtime_data/training_runs/incumbent/manifest.json",
        "summary": {
            "trader_type": "explorer",
            "artifact_id": "incumbent_artifact",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_mean": 0.09925318200000044,
            "profitability_after_fee": 0.09925318200000044,
            "profitability_after_fee_source": "offline_eval.candidate.metrics.total_return",
            "profit_factor_mean": 1.6400201370531429,
            "risk_adjusted_return_mean": 3.0974160563868285,
            "max_drawdown_mean": -0.06077674614910477,
            "win_rate_mean": 0.5,
            "positive_day_rate_mean": 0.5,
            "trade_win_rate_mean": 0.5,
            "turnover_cost_ratio": 0.0,
            "turnover_cost_ratio_source": "offline_eval.candidate.execution_diagnostics.cost.fees_total/final_value",
            "recent_horizon_window_days": 25,
            "recent_profitability_mean": 0.09925318200000044,
            "recent_profitability_after_fee": 0.09925318200000044,
            "recent_profitability_after_fee_source": "offline_eval.candidate.metrics.total_return",
            "recent_compare_status": "ready",
            "trader_window_band_eval_summaries": {
                "band_20d": {
                    "status": "ready",
                    "window_days": 20,
                    "min_window_days": 18,
                    "max_window_days": 22,
                    "member_window_days": [18, 19, 20, 21, 22],
                    "profitability_after_fee": 0.07732089552153454,
                    "profitability_after_fee_source": "offline_eval.candidate.current_fair_window",
                    "risk_adjusted_return_mean": 3.0974160563868285,
                    "max_drawdown_mean": -0.06077674614910477,
                    "win_rate_mean": 0.5,
                    "trade_win_rate_mean": 0.5,
                    "turnover_cost_ratio": 0.0,
                },
                "band_10d": {
                    "status": "ready",
                    "window_days": 10,
                    "min_window_days": 8,
                    "max_window_days": 12,
                    "member_window_days": [8, 9, 10, 11, 12],
                    "profitability_after_fee": 0.09925318200000044,
                    "profitability_after_fee_source": "offline_eval.candidate.current_fair_window",
                    "risk_adjusted_return_mean": 3.0974160563868285,
                    "max_drawdown_mean": -0.06077674614910477,
                    "win_rate_mean": 0.5,
                    "trade_win_rate_mean": 0.5,
                    "turnover_cost_ratio": 0.0,
                },
                "band_60d": {
                    "status": "ready",
                    "window_days": 60,
                    "min_window_days": 55,
                    "max_window_days": 65,
                    "member_window_days": [55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65],
                    "profitability_after_fee": 0.09925318200000044,
                    "profitability_after_fee_source": "offline_eval.candidate.current_fair_window",
                    "risk_adjusted_return_mean": 3.0974160563868285,
                    "max_drawdown_mean": -0.06077674614910477,
                    "win_rate_mean": 0.5,
                    "trade_win_rate_mean": 0.5,
                    "turnover_cost_ratio": 0.0,
                },
            },
        },
        "compare_score": None,
    }
    compare_cfg = {
        "weights": {
            "profitability": 0.55,
            "risk_adjusted_return": 0.15,
            "max_drawdown": 0.1,
            "win_rate": 0.05,
            "trade_win_rate": 0.1,
            "turnover_cost": 0.05,
        },
        "min_improvement_threshold": 0.004,
        "max_drawdown_degrade_tolerance": 0.05,
        "turnover_cost_degrade_tolerance": 0.004,
    }

    decision = _evaluate_promotion_decision(
        challenger_artifact_id="challenger_artifact",
        challenger_summary=challenger_summary,
        incumbent_candidate=incumbent_candidate,
        compare_cfg=compare_cfg,
        training_release_lane="formal_challenger",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    assert str(decision.get("decision") or "") == "promote"
    assert bool(decision.get("promoted")) is True
    assert str(decision.get("reason") or "") == "model_gate_passed"
    assert str(decision.get("training_release_lane") or "") == "formal_challenger"
    assert _require_float(decision.get("model_gate_score")) > _require_float(
        decision.get("model_gate_incumbent_score")
    )


def test_registry_write_gate_allows_formal_post_training_oos_winner() -> None:
    challenger_summary = {
        "status": "ready",
        "promotion_metric_scope": "post_training_oos",
        "trader_type": "explorer",
        "artifact_id": "challenger_artifact",
        "recent_profitability_after_fee": 0.1213,
        "policy_raw_compare": {
            "status": "ready",
            "winner": "challenger",
            "promotion_metric_scope": "post_training_oos",
            "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
            "rolling_research_account_evidence": _continuous_account_evidence(),
        },
        "effective_25d_evidence_status": "ok",
            "formal_reference_eval": {
                "status": "executed",
                "evidence_source": "research_paired_fair25d_fallback",
                "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS,
                "temporal_oos_qualification": {
                    "status": "ok",
                    "challenger_training_as_of_date": "2026-06-20",
                    "compare_window_start": "2026-06-22",
                    "compare_window_end": "2026-07-24",
                    "can_be_used_for_replace_decision": True,
                },
                "incumbent_compare_candidate": {
                    "artifact_id": "incumbent_artifact",
                    "summary": {"effective_25d_evidence_status": "ok"},
                },
            },
            "policy_raw_execution_evidence": {"status": "executed"},
        }
    promotion_decision = {
        "decision": "promote",
        "promoted": True,
        "reason": "model_gate_passed",
        "cross_seed_confirmation_required": True,
        "cross_seed_promotion_final": True,
        "cross_seed_prior_run_id": "seed1-run",
    }
    runtime_metadata = {
        "training_release_lane": "formal_challenger",
        "request_purpose": "formal_challenger",
        "as_of_date": "2026-06-26",
        "compare_baseline_run_id": "rl_explorer_20260629_150337_40609",
        "compare_baseline_artifact_id": "trader_rl_explorer_2026-06-26_rl_explorer_20260629_150337_40609",
        "compare_baseline_manifest_path": "/app/runtime_data/training_runs/rl_explorer_20260629_150337_40609/manifest.json",
        "compare_baseline_as_of_date": "2026-06-26",
        "compare_baseline_source": "formal_current_fairness_replay",
    }

    gate = _evaluate_registry_write_gate(
        promotion_decision=promotion_decision,
        challenger_summary=challenger_summary,
        runtime_metadata=runtime_metadata,
    )

    assert bool(gate.get("allowed")) is True
    assert str(gate.get("status") or "") == "allowed"
    assert str(gate.get("reason") or "") == "promotion_and_compare_summary_ready"
    assert str(gate.get("training_release_lane") or "") == "formal_challenger"
    assert bool(gate.get("diagnostic_only")) is False


def test_registry_write_gate_rejects_formal_training_overlap_even_when_raw_winner() -> None:
    gate = _evaluate_registry_write_gate(
        promotion_decision={
            "promoted": True,
            "reason": "model_gate_passed",
            "cross_seed_confirmation_required": True,
            "cross_seed_promotion_final": True,
            "cross_seed_prior_run_id": "seed1-run",
        },
        challenger_summary={
            "status": "ready",
        "policy_raw_compare": {
            "status": "ready",
            "winner": "challenger",
            "promotion_metric_scope": "overlap_diagnostic",
            "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
                "rolling_research_account_evidence": _continuous_account_evidence(),
            },
            "effective_25d_evidence_status": "ok",
            "formal_reference_eval": {
                "status": "executed",
                "evidence_source": "research_paired_fair25d_fallback",
                "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS,
                "temporal_oos_qualification": {"status": "research_current_overlap"},
                "incumbent_compare_candidate": {
                    "artifact_id": "incumbent_artifact",
                    "summary": {"effective_25d_evidence_status": "ok"},
                },
            },
        },
        runtime_metadata={
            "training_release_lane": "formal_challenger",
            "request_purpose": "formal_challenger",
        },
    )

    assert gate["allowed"] is False
    assert gate["reason"] == "formal_challenger_requires_post_training_oos"
    assert gate["temporal_oos_status"] == "research_current_overlap"


def test_registry_write_gate_rejects_known_fallback_policy_raw_source() -> None:
    gate = _evaluate_registry_write_gate(
        promotion_decision={
            "promoted": True,
            "reason": "model_gate_passed",
            "cross_seed_confirmation_required": True,
            "cross_seed_promotion_final": True,
            "cross_seed_prior_run_id": "seed1-run",
        },
        challenger_summary={
            "status": "ready",
            "policy_raw_compare": {
                "status": "ready",
                "winner": "challenger",
                "promotion_metric_scope": "post_training_oos",
                "evidence_source": "research_paired_fair25d_fallback",
                "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
                "rolling_research_account_evidence": _continuous_account_evidence(),
            },
            "formal_reference_eval": {
                "temporal_oos_qualification": {
                    "status": "ok",
                    "challenger_training_as_of_date": "2026-06-05",
                    "compare_window_start": "2026-06-08",
                    "compare_window_end": "2026-07-10",
                    "can_be_used_for_replace_decision": True,
                }
            },
        },
        runtime_metadata={"training_release_lane": "formal_challenger"},
    )

    assert gate["allowed"] is False
    assert gate["reason"] == "formal_challenger_fallback_policy_raw_evidence_not_allowed"


def test_registry_write_gate_rejects_legacy_45k_policy_raw_evidence() -> None:
    gate = _evaluate_registry_write_gate(
        promotion_decision={"promoted": True, "reason": "model_gate_passed"},
        challenger_summary={
            "status": "ready",
            "promotion_metric_scope": "post_training_oos",
            "policy_raw_compare": {
                "status": "ready",
                "winner": "challenger",
                "account_seed_content_digest": "legacy-45k-seed-digest",
            },
        },
        runtime_metadata={
            "training_release_lane": "formal_challenger",
            "request_purpose": "formal_challenger",
        },
    )

    assert gate["allowed"] is False
    assert (
        gate["reason"]
        == "formal_challenger_policy_raw_equal_seat_account_contract_invalid"
    )


def test_registry_write_gate_rejects_static_account_policy_raw_evidence() -> None:
    gate = _evaluate_registry_write_gate(
        promotion_decision={
            "promoted": True,
            "reason": "policy_raw_challenger_wins",
            "cross_seed_confirmation_required": True,
            "cross_seed_promotion_final": True,
            "cross_seed_prior_run_id": "seed1-run",
        },
        challenger_summary={
            "status": "ready",
        "policy_raw_compare": {
            "status": "ready",
            "winner": "challenger",
            "promotion_metric_scope": "post_training_oos",
            "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
            },
        },
        runtime_metadata={
            "training_release_lane": "formal_challenger",
            "request_purpose": "formal_challenger",
        },
    )

    assert gate["allowed"] is False
    assert (
        gate["reason"]
        == "formal_challenger_policy_raw_continuous_account_evidence_invalid"
    )

def test_registry_write_gate_rejects_policy_raw_single_seed_winner() -> None:
    gate = _evaluate_registry_write_gate(
        promotion_decision={"promoted": True, "reason": "policy_raw_challenger_wins"},
        challenger_summary={
            "status": "ready",
            "promotion_metric_scope": "post_training_oos",
            "policy_raw_compare": {
                "status": "ready",
                "winner": "challenger",
                "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
                "rolling_research_account_evidence": _continuous_account_evidence(),
            },
        },
        runtime_metadata={
            "training_release_lane": "formal_challenger",
            "request_purpose": "formal_challenger",
        },
    )

    assert gate["allowed"] is False
    assert gate["reason"] == "formal_challenger_requires_completed_cross_seed_confirmation"


def test_registry_write_gate_ignores_formal_profitability_evidence_for_non_formal_lane() -> None:
    gate = _evaluate_registry_write_gate(
        promotion_decision={"promoted": True, "reason": "promote"},
        challenger_summary={
            "status": "ready",
            "effective_25d_evidence_status": "ok",
            "formal_reference_eval": {
                "status": "executed",
                "evidence_source": "research_paired_fair25d_fallback",
                "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS,
                "incumbent_compare_candidate": {
                    "artifact_id": "incumbent_artifact",
                    "summary": {"effective_25d_evidence_status": "insufficient"},
                },
            },
        },
        runtime_metadata={},
    )

    assert bool(gate.get("allowed")) is True
    assert str(gate.get("reason") or "") == "promotion_and_compare_summary_ready"


def test_registry_write_gate_ignores_stale_formal_semantics_but_still_requires_policy_raw() -> None:
    gate = _evaluate_registry_write_gate(
        promotion_decision={"promoted": True, "reason": "model_gate_passed"},
        challenger_summary={
            "status": "ready",
            "effective_25d_evidence_status": "ok",
            "formal_reference_eval": {
                "status": "executed",
                "evidence_source": "research_paired_fair25d_fallback",
                "temporal_oos_qualification": {"status": "ok"},
                "incumbent_compare_candidate": {
                    "artifact_id": "incumbent_artifact",
                    "summary": {"effective_25d_evidence_status": "ok"},
                },
            },
        },
        runtime_metadata={
            "training_release_lane": "formal_challenger",
            "request_purpose": "formal_challenger",
        },
    )

    assert gate["allowed"] is False
    assert gate["reason"] == "formal_challenger_requires_paired_policy_raw_winner"


def test_registry_write_gate_does_not_let_formal_or_legacy_baseline_veto_raw_consensus() -> None:
    gate = _evaluate_registry_write_gate(
        promotion_decision={
            "promoted": True,
            "reason": "policy_raw_challenger_wins",
            "cross_seed_confirmation_required": True,
            "cross_seed_promotion_final": True,
            "cross_seed_prior_run_id": "seed1-run",
        },
        challenger_summary={
            "status": "ready",
            "promotion_metric_scope": "post_training_oos",
            "policy_raw_compare": {
                "status": "ready",
                "winner": "challenger",
                "promotion_metric_scope": "post_training_oos",
                "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
                "rolling_research_account_evidence": _continuous_account_evidence(),
            },
            "formal_reference_eval": {
                "status": "executed",
                "execution_semantics": "legacy_formal_semantics",
                "temporal_oos_qualification": {
                    "status": "ok",
                    "challenger_training_as_of_date": "2026-07-24",
                    "compare_window_start": "2026-07-27",
                    "compare_window_end": "2026-08-28",
                    "can_be_used_for_replace_decision": True,
                },
            },
        },
        runtime_metadata={
            "training_release_lane": "formal_challenger",
            "request_purpose": "formal_challenger",
            "as_of_date": "2026-08-04",
            "compare_baseline_run_id": "legacy-formal-baseline",
            "compare_baseline_as_of_date": "2026-07-31",
            "compare_baseline_source": "legacy_formal_compare",
        },
    )

    assert gate["allowed"] is True
    assert gate["reason"] == "promotion_and_compare_summary_ready"


def test_registry_write_gate_blocks_diagnostic_only_even_when_promoted() -> None:
    gate = _evaluate_registry_write_gate(
        promotion_decision={
            "decision": "promote",
            "promoted": True,
            "reason": "model_gate_passed",
        },
        challenger_summary={"status": "ready"},
        runtime_metadata={
            "training_release_lane": "formal_challenger",
            "request_purpose": "same_pool_paired_control",
            "as_of_date": "2026-06-26",
            "compare_baseline_as_of_date": "2026-06-26",
        },
    )

    assert bool(gate.get("allowed")) is False
    assert str(gate.get("reason") or "") == "diagnostic_only_forbids_registry_write"
