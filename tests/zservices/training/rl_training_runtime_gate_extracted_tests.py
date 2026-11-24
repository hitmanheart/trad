"""
文件路径：tests/zservices/training/rl_training_runtime_gate_extracted_tests.py
文件名：rl_training_runtime_gate_extracted_tests.py
文件职责：承接 RL training runtime 中首批 training release gate / model gate 合同测试，降低主测试文件体积。
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta

import pytest

# ruff: noqa: F403,F405
from share.contracts.model_version_contracts import (
    POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
    RL_SECTOR_CALIBRATION_BINDING_VERSION,
    RL_SERVING_DATE_SEMANTICS,
)
from share.contracts.trading_signal_contracts import BUY_QUANTITY_CONTRACT_VERSION
from tests.zservices.rl_training_runtime_test_support import *
from tests.zservices.training import test_rl_training_runtime as main_tests
from zservices.trading.named_seat_order_execution import NAMED_SEAT_EXECUTION_SEMANTICS
from zservices.training.rl_training_runtime_promotion import (
    _evaluate_registry_write_gate,
    _resolve_model_gate_profile,
    _resolve_recent_fair25d_freshness_status,
    _resolve_sector_calibration_temporal_status,
)
from zservices.training.rl_training_runtime_schedule import build_policy_raw_qualification_facts
from zservices.training.rl_training_runtime_tradability_helpers import build_training_tradability_identity

_apply_training_model_gate = main_tests._apply_training_model_gate
_apply_training_release_gate = main_tests._apply_training_release_gate
_build_model_gate_metric_breakdown = main_tests._build_model_gate_metric_breakdown
_evaluate_promotion_decision = main_tests._evaluate_promotion_decision


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_float(value: object) -> float:
    assert isinstance(value, int | float)
    return float(value)


def test_recent_fair25d_freshness_requires_explicit_three_day_facts() -> None:
    status, reason = _resolve_recent_fair25d_freshness_status(
        {
            "window_end": "2026-10-29",
            "window_start": "2026-09-24",
            "promotion_metric_scope_facts": {
                "freshness_status": "ok",
                "preflight_status": "success",
                "latest_mature_trading_day": "2026-10-30",
                "evaluation_end": "2026-10-29",
                "evaluation_window_start": "2026-09-24",
                "training_as_of_date": "2026-09-23",
                "freshness_source": "recent_fair25d_preflight.latest_complete_trade_date",
                "trading_day_lag": 1,
                "max_trading_day_lag": 3,
                "calendar_trading_days": ["2026-10-29", "2026-10-30"],
                "selection_policy": "pre_registered_single_candidate",
            }
        }
    )
    assert (status, reason) == ("ok", "recent_fair25d_fresh_and_pre_registered")

    stale_status, stale_reason = _resolve_recent_fair25d_freshness_status(
        {
            "window_end": "2026-10-24",
            "window_start": "2026-09-18",
            "promotion_metric_scope_facts": {
                "freshness_status": "ok",
                "preflight_status": "success",
                "latest_mature_trading_day": "2026-10-30",
                "evaluation_end": "2026-10-24",
                "evaluation_window_start": "2026-09-18",
                "training_as_of_date": "2026-09-17",
                "freshness_source": "recent_fair25d_preflight.latest_complete_trade_date",
                "trading_day_lag": 4,
                "max_trading_day_lag": 3,
                "calendar_trading_days": ["2026-10-24", "2026-10-25", "2026-10-26", "2026-10-27", "2026-10-30"],
                "selection_policy": "pre_registered_single_candidate",
            }
        }
    )
    assert (stale_status, stale_reason) == (
        "stale",
        "recent_fair25d_window_older_than_three_trading_days",
    )

    nested_status, nested_reason = _resolve_recent_fair25d_freshness_status(
        {
            "compare_summary": {
                "window_start": "2026-09-24",
                "window_end": "2026-10-29",
                "promotion_metric_scope_facts": {
                    "freshness_status": "ok",
                    "preflight_status": "success",
                    "latest_mature_trading_day": "2026-10-30",
                    "evaluation_end": "2026-10-29",
                    "evaluation_window_start": "2026-09-24",
                    "training_as_of_date": "2026-09-23",
                    "freshness_source": "recent_fair25d_preflight.latest_complete_trade_date",
                    "trading_day_lag": 1,
                    "max_trading_day_lag": 3,
                    "calendar_trading_days": ["2026-10-29", "2026-10-30"],
                    "selection_policy": "pre_registered_single_candidate",
                }
            }
        }
    )
    assert (nested_status, nested_reason) == (
        "ok",
        "recent_fair25d_fresh_and_pre_registered",
    )

    mismatched_status, mismatched_reason = _resolve_recent_fair25d_freshness_status(
        {
            "window_end": "2026-10-28",
            "window_start": "2026-09-24",
            "promotion_metric_scope_facts": {
                "freshness_status": "ok",
                "preflight_status": "success",
                "freshness_source": "recent_fair25d_preflight.latest_complete_trade_date",
                "latest_mature_trading_day": "2026-10-30",
                "evaluation_end": "2026-10-29",
                "evaluation_window_start": "2026-09-24",
                "training_as_of_date": "2026-09-23",
                "trading_day_lag": 1,
                "max_trading_day_lag": 3,
                "calendar_trading_days": ["2026-10-29", "2026-10-30"],
                "selection_policy": "pre_registered_single_candidate",
            },
        }
    )
    assert (mismatched_status, mismatched_reason) == (
        "unavailable",
        "recent_fair25d_freshness_dates_invalid",
    )

    overlapping = _resolve_recent_fair25d_freshness_status(
        {
            "window_start": "2026-09-24",
            "window_end": "2026-10-29",
            "promotion_metric_scope_facts": {
                "freshness_status": "ok",
                "preflight_status": "success",
                "latest_mature_trading_day": "2026-10-30",
                "evaluation_end": "2026-10-29",
                "evaluation_window_start": "2026-09-24",
                "training_as_of_date": "2026-09-24",
                "temporal_status": "research_current_overlap",
                "freshness_source": "recent_fair25d_preflight.latest_complete_trade_date",
                "trading_day_lag": 1,
                "max_trading_day_lag": 3,
                "calendar_trading_days": ["2026-10-29", "2026-10-30"],
                "selection_policy": "pre_registered_single_candidate",
            },
        }
    )
    assert overlapping == ("ok", "recent_fair25d_fresh_and_pre_registered")
    missing_overlap_label = {
        "window_start": "2026-09-24",
        "window_end": "2026-10-29",
        "promotion_metric_scope_facts": {
            "freshness_status": "ok",
            "preflight_status": "success",
            "latest_mature_trading_day": "2026-10-30",
            "evaluation_end": "2026-10-29",
            "evaluation_window_start": "2026-09-24",
            "training_as_of_date": "2026-09-24",
            "freshness_source": "recent_fair25d_preflight.latest_complete_trade_date",
            "trading_day_lag": 1,
            "max_trading_day_lag": 3,
            "calendar_trading_days": ["2026-10-29", "2026-10-30"],
            "selection_policy": "pre_registered_single_candidate",
        },
    }
    assert _resolve_recent_fair25d_freshness_status(missing_overlap_label) == (
        "unavailable",
        "recent_fair25d_temporal_status_missing",
    )


def test_registry_gate_allows_fresh_pre_registered_recent_fair25d_after_two_seeds() -> None:
    context = _relative_consensus_context()
    facts = {
        "freshness_status": "ok",
        "preflight_status": "success",
        "latest_mature_trading_day": "2026-07-16",
        "evaluation_end": "2026-07-16",
        "evaluation_window_start": "2026-06-12",
        "training_as_of_date": "2026-06-10",
        "freshness_source": "recent_fair25d_preflight.latest_complete_trade_date",
        "trading_day_lag": 0,
        "max_trading_day_lag": 3,
        "calendar_trading_days": ["2026-07-16"],
        "selection_policy": "pre_registered_single_candidate",
    }
    current = _relative_consensus_summary(total_return=0.02, rolling20=0.01, max_drawdown=-0.08)
    current_compare = _require_mapping(current["policy_raw_compare"])
    prior_compare = _require_mapping(context["prior"]["policy_raw_compare"])
    for compare in (current_compare, prior_compare):
        compare["promotion_metric_scope"] = "recent_fair25d"
        compare["promotion_metric_scope_facts"] = dict(facts)
        compare["compare_window_start"] = "2026-06-12"
        compare["compare_window_end"] = "2026-07-16"
        compare["compare_summary"]["window_start"] = "2026-06-12"
        compare["compare_summary"]["window_end"] = "2026-07-16"
        qualification = compare["compare_summary"]["policy_raw_execution_evidence"]["fairness_window_qualification"]["temporal_oos_qualification"]
        qualification["compare_window_start"] = "2026-06-12"
        canonical = _require_mapping(compare["policy_raw_fairness_qualification"])
        canonical["temporal_oos_qualification"]["compare_window_start"] = "2026-06-12"
        canonical["challenger_fairness_window_qualification"]["temporal_oos_qualification"]["compare_window_start"] = "2026-06-12"
    current["policy_raw_compare"] = current_compare
    current["window_end"] = "2026-07-16"
    current["window_start"] = "2026-06-12"
    context["prior"]["policy_raw_compare"] = prior_compare
    context["prior"]["challenger_compare_summary"]["window_end"] = "2026-07-16"
    current["promotion_metric_scope"] = "recent_fair25d"
    current["promotion_metric_scope_facts"] = dict(facts)
    context["prior"]["challenger_compare_summary"]["promotion_metric_scope"] = "recent_fair25d"
    context["prior"]["challenger_compare_summary"]["promotion_metric_scope_facts"] = dict(facts)
    result = _evaluate_registry_write_gate(
        promotion_decision={
            "promoted": True,
            "reason": "policy_raw_challenger_wins",
            "cross_seed_confirmation_required": True,
            "cross_seed_promotion_final": True,
            "cross_seed_prior_run_id": "prior-run",
        },
        challenger_summary=current,
        runtime_metadata={
            **context["current"]["selection_identity"],
            "training_release_lane": "formal_challenger",
            "as_of_date": "2026-06-10",
            "relative_cross_seed_prior": context["prior"],
        },
    )
    assert result["allowed"] is True, result
    assert result["reason"] == "promotion_and_compare_summary_ready"


def test_registry_gate_rejects_post_training_oos_as_first_promotion_scope() -> None:
    context = _relative_consensus_context()
    current = _relative_consensus_summary(total_return=0.02, rolling20=0.01, max_drawdown=-0.08)
    current["promotion_metric_scope"] = "post_training_oos"
    current["policy_raw_compare"]["promotion_metric_scope"] = "post_training_oos"
    result = _evaluate_registry_write_gate(
        promotion_decision={
            "promoted": True,
            "cross_seed_confirmation_required": True,
            "cross_seed_promotion_final": True,
            "cross_seed_prior_run_id": "prior-run",
        },
        challenger_summary=current,
        runtime_metadata={
            **context["current"]["selection_identity"],
            "training_release_lane": "formal_challenger",
            "as_of_date": "2026-06-10",
            "relative_cross_seed_prior": context["prior"],
        },
    )
    assert result["allowed"] is False
    assert result["reason"] == "formal_challenger_requires_recent_fair25d"


def _training_policy_snapshot():
    config = {"schema_version": 1, "stop_loss_policy": {"enabled": True}}
    encoded = json.dumps(config, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode()
    return {"schema_version": 1, "config": config, "config_sha256": hashlib.sha256(encoded).hexdigest()}


def _prepared_training_data_identity(*, suspended: bool = False):
    return {"execution_facts": build_training_tradability_identity({
        "20260610": {"as_of_date": "20260610", "suspended": ["000001.SZ"] if suspended else [],
                     "stk_limit": {"000001.SZ": {"up_limit": 11.0, "down_limit": 9.0}}},
    })}


def _shared_execution_identity():
    def digest(value):
        return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode("utf-8")).hexdigest()

    first_plan = date(2026, 6, 10)
    last_execution = date(2026, 7, 16)
    calendar = [first_plan + timedelta(days=index) for index in range((last_execution - first_plan).days + 1)]
    days = [day.isoformat() for day in calendar if day.weekday() < 5 and day != date(2026, 6, 19)]
    from dataclasses import asdict

    from config.unified_schema import RiskManagementConfig
    risk_config = asdict(RiskManagementConfig())
    body = {
        "identity_version": "production_aligned_shared_execution_conditions_v1",
        "evaluation_risk_config_snapshot": {"schema_version": 1, "config": risk_config, "config_sha256": digest(risk_config)},
        "evaluation_policy_config_snapshot": _training_policy_snapshot(),
        "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS, "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
        "commission": 0.0003, "slippage": 0.001, "cost_model_id": "fixture_cost_v1",
        "calendar_digest": digest(days), "expected_transition_count": 25,
        "transition_market_identities": [{
            "plan_date": days[index], "execution_date": days[index + 1], "universe_count": 1,
            "universe_digest": digest(["000001.SZ"]),
            "daily_digest": digest({"000001.SZ": {"open": 10.0 + index / 10}}),
            "limit_digest": digest({"000001.SZ": {"up_limit": 11.0}}),
            "suspend_digest": digest([]), "calendar_digest": digest(days[index:index + 2]),
        } for index in range(25)],
    }
    return {**body, "status": "ok", "reasons": [], "facts_only": True, "content_digest": digest(body)}


def _snapshot_input_receipt(*, start="2026-06-10", end="2026-07-16", generation="fixture-generation"):
    marker = {"schema_version": "trad_data_snapshot_generation_v1", "status": "ready",
              "generation_id": generation, "required_end_ymd": end.replace("-", "")}
    marker_bytes = json.dumps(marker, sort_keys=True).encode()
    body = {
        "schema_version": "trad_data_snapshot_input_receipt_v1",
        "coverage_start_date": start, "coverage_end_date": end,
        "files": [{"family": "snapshot_generation", "trade_date": "",
                   "relative_path": ".trad_snapshot_generation.json", "required_columns": [],
                   "expected_json_values": {"schema_version": "trad_data_snapshot_generation_v1", "status": "ready"},
                   "status": "ready", "size_bytes": len(marker_bytes),
                   "sha256": hashlib.sha256(marker_bytes).hexdigest(),
                   "observed_json_schema": {"schema_version": "trad_data_snapshot_generation_v1", "status": "ready"}}],
    }
    return {**body, "status": "ready", "file_count": 1, "issues": [], "facts_only": True,
            "content_digest": hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True,
                                                        separators=(",", ":")).encode()).hexdigest()}


@pytest.mark.parametrize("case, expected_status", [
    ("fit_before", "ok"), ("fit_equal_created_later", "ok"),
    ("future", "fit_after_training_cutoff"), ("missing_fit", "unavailable"),
    ("missing_identity", "unavailable"), ("default", "ok"),
    ("raw7", "unused"), ("disabled", "unused"), ("legacy", "legacy_unproven"),
    ("research_future", "fit_after_training_cutoff"),
    ("contract_enabled_top_disabled", "fit_after_training_cutoff"),
    ("contract_disabled_top_enabled", "unused"),
    ("contract_raw7", "unused"), ("effective_disabled", "unused"),
    ("contract_enabled_effective_disabled", "fit_after_training_cutoff"),
])
def test_registry_gate_rechecks_sector_calibration_fit_despite_claimed_oos(case, expected_status):
    compare = _policy_raw_compare(
        training_as_of_date="2026-07-24", compare_window_start="2026-07-27", compare_window_end="2026-08-28",
    )
    node = {
        "binding_version": RL_SECTOR_CALIBRATION_BINDING_VERSION,
        "ready": True, "model_version_id": "sector-model", "artifact_path": "sector-model/manifest.json",
        "data_start_date": "2026-01-01", "data_end_date": "2026-07-24",
        "created_at_utc": "2026-08-01T00:00:00Z",
        "calibration": {"heat_strength_high": 0.3, "heat_strength_low": -0.2},
    }
    metadata = {"training_release_lane": "formal_challenger", "as_of_date": "2026-07-24",
                "enable_sector_features": True, "sector_features": {"calibration": node},
                "training_policy_config_snapshot": _training_policy_snapshot(),
                "training_risk_config_snapshot": _shared_execution_identity()["evaluation_risk_config_snapshot"],
                "prepared_training_data_identity": _prepared_training_data_identity(),
                "relative_cross_seed_prior": {"policy_raw_compare": compare, "identity": {"as_of_date": "2026-07-24", "selection_identity": {
                    "training_policy_config_snapshot": _training_policy_snapshot(),
                    "training_risk_config_snapshot": _shared_execution_identity()["evaluation_risk_config_snapshot"],
                    "prepared_training_data_identity": _prepared_training_data_identity(),
                }}}}
    if case == "fit_before":
        node["data_end_date"] = "2026-07-23"
    elif case in {"future", "raw7", "disabled", "research_future"}:
        node["data_end_date"] = "2026-07-25"
        if case == "raw7":
            metadata["enable_sector_raw_facts"] = True
        elif case == "disabled":
            metadata["enable_sector_features"] = False
        elif case == "research_future":
            metadata["training_release_lane"] = "research_only"
    elif case == "missing_fit":
        node.pop("data_end_date")
    elif case == "missing_identity":
        node.pop("artifact_path")
    elif case == "default":
        node.clear()
        node.update({"binding_version": RL_SECTOR_CALIBRATION_BINDING_VERSION, "ready": False,
                     "calibration": {"heat_strength_high": 0.2, "heat_strength_low": -0.2}})
    elif case == "legacy":
        node.pop("binding_version")
    elif case in {
        "contract_enabled_top_disabled", "contract_disabled_top_enabled", "contract_raw7",
        "effective_disabled", "contract_enabled_effective_disabled",
    }:
        node["data_end_date"] = "2026-07-25"
        if case == "contract_enabled_top_disabled":
            metadata["enable_sector_features"] = False
            metadata["observation_contract"] = {"enable_sector_features": True}
        elif case == "contract_disabled_top_enabled":
            metadata["observation_contract"] = {"enable_sector_features": False}
        elif case == "contract_raw7":
            metadata["observation_contract"] = {"enable_sector_features": True, "enable_sector_raw_facts": True}
        elif case == "effective_disabled":
            metadata["observation_profile_effective_switches"] = {"enable_sector_features": False}
        else:
            metadata["observation_profile_effective_switches"] = {"enable_sector_features": False}
            metadata["observation_contract"] = {"enable_sector_features": True}
    assert _resolve_sector_calibration_temporal_status(metadata=metadata, training_as_of_date="2026-07-24") == expected_status
    summary = {
        "status": "ready", "promotion_metric_scope": "recent_fair25d",
        "promotion_metric_scope_facts": compare["promotion_metric_scope_facts"],
        "window_start": compare["compare_window_start"],
        "window_end": compare["compare_window_end"], "policy_raw_compare": compare,
    }
    decision = _evaluate_registry_write_gate(
        promotion_decision={"promoted": True, "reason": "policy_raw_challenger_wins",
                            "cross_seed_confirmation_required": True, "cross_seed_promotion_final": True,
                            "cross_seed_prior_run_id": "seed-1"},
        challenger_summary=summary, runtime_metadata=metadata,
    )
    if case == "research_future":
        assert decision["allowed"] is False
        assert decision["reason"] == "research_only_lane_forbids_registry_write"
    elif expected_status in {"ok", "unused", "legacy_unproven"}:
        assert decision["allowed"] is True
    else:
        assert decision["allowed"] is False
        assert decision["reason"] == f"sector_calibration_{expected_status}"


def _policy_raw_compare(
    *,
    account_seed_content_digest: str = "paired-account-v1",
    selector_snapshot_content_digest: str = "selector-v1",
    training_as_of_date: str = "2026-06-10",
    compare_window_start: str = "2026-06-11",
    compare_window_end: str = "2026-07-16",
) -> dict[str, object]:
    recent_fair25d_facts = {
        "freshness_status": "ok",
        "preflight_status": "success",
        "latest_mature_trading_day": compare_window_end,
        "evaluation_end": compare_window_end,
        "evaluation_window_start": compare_window_start,
        "training_as_of_date": training_as_of_date,
        "freshness_source": "recent_fair25d_preflight.latest_complete_trade_date",
        "trading_day_lag": 0,
        "max_trading_day_lag": 3,
        "calendar_trading_days": [compare_window_end],
        "selection_policy": "pre_registered_single_candidate",
    }
    compare: dict[str, object] = {
        "status": "ready",
        "winner": "challenger",
        "shared_execution_condition_identity": _shared_execution_identity(),
        "bound_market_env": {"challenger": {"trend": {"status": "disabled"}}, "incumbent": {"trend": {"status": "disabled"}}},
        "sector_calibration": {
            lane: {"trend": {"binding_version": "legacy_runtime_snapshot",
                             "heat_strength_high": 0.2, "heat_strength_low": -0.2}}
            for lane in ("challenger", "incumbent")
        },
        "evaluation_snapshot_input_receipt": _snapshot_input_receipt(start=training_as_of_date, end=compare_window_end),
        "rl_serving_date_semantics": RL_SERVING_DATE_SEMANTICS,
        "promotion_metric_scope": "recent_fair25d",
        "promotion_metric_scope_facts": recent_fair25d_facts,
        "evaluation_target_source": "policy_raw_seat_local",
        "incumbent_artifact_id": "incumbent-artifact",
        "compare_window_start": compare_window_start,
        "compare_window_end": compare_window_end,
        "compare_summary": {
            "window_start": compare_window_start,
            "window_end": compare_window_end,
            "promotion_metric_scope_facts": recent_fair25d_facts,
            "policy_raw_execution_evidence": {
                "actual_execution_alignment": {
                    "status": "ok",
                    "checked_execution_day_count": 25,
                    "execution_identity_scopes": ["named_seat_execution_input_sha256_v2"],
                },
                "fairness_window_qualification": {"status": "ok", "required_for_replace_decision": True, "can_be_used_for_replace_decision": True,
                    "temporal_oos_qualification": {
                    "status": "ok", "can_be_used_for_replace_decision": True,
                    "challenger_training_as_of_date": training_as_of_date,
                    "compare_window_start": compare_window_start, "compare_window_end": compare_window_end,
                }},
            },
        },
        "account_seed_content_digest": account_seed_content_digest,
        "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
        "selector_snapshot_content_digest": selector_snapshot_content_digest,
        "rolling_research_account_evidence": {
            "status": "ok",
            "semantics_version": "account_epoch_events_continuous_t1_v1",
            "effective_execution_day_count": 25,
            "continuity_contract_digest": "continuous-account-contract-v1",
        },
    }
    summary = _require_mapping(compare["compare_summary"])
    evidence = _require_mapping(summary["policy_raw_execution_evidence"])
    compare["policy_raw_fairness_qualification"] = build_policy_raw_qualification_facts(
        challenger_fairness=_require_mapping(evidence["fairness_window_qualification"]),
        incumbent_fairness={"can_be_used_for_replace_decision": True},
        promotion_metric_scope="recent_fair25d",
        recent_fair25d_status="ok",
        recent_fair25d_reason="recent_fair25d_fresh_and_pre_registered",
    )
    return compare


@pytest.mark.parametrize("change", [
    "same", "missing", "old_unstamped", "bad_hash", "status_incomplete", "short_rows",
    "daily_resigned", "fee_resigned", "suspend_resigned", "different_both_same",
])
def test_model_gate_requires_same_verified_execution_conditions_for_independent_seeds(change):
    challenger = _relative_consensus_summary(total_return=-0.035, rolling20=-0.04, max_drawdown=-0.10)
    incumbent = _relative_consensus_summary(total_return=-0.05, rolling20=-0.05, max_drawdown=-0.09)
    context = {**_relative_consensus_context(), "confirmation_required": True, "promotion_final": True}
    prior = _require_mapping(context["prior"])
    current_compare = _require_mapping(challenger["policy_raw_compare"])
    prior_compare = _require_mapping(prior["policy_raw_compare"])
    shared = _require_mapping(current_compare["shared_execution_condition_identity"])
    if change == "missing":
        current_compare.pop("shared_execution_condition_identity")
    elif change == "old_unstamped":
        shared.pop("content_digest")
    elif change == "bad_hash":
        shared["content_digest"] = "0" * 64
    elif change == "status_incomplete":
        shared["status"] = "incomplete"
    elif change == "short_rows":
        shared["transition_market_identities"] = shared["transition_market_identities"][:-1]
    elif change in {"daily_resigned", "fee_resigned", "suspend_resigned", "different_both_same"}:
        if change == "fee_resigned":
            shared["commission"] = 0.0005
        else:
            field = "suspend_digest" if change == "suspend_resigned" else "daily_digest"
            shared["transition_market_identities"][0][field] = "changed-actual-facts"
        body = {key: value for key, value in shared.items() if key not in {"status", "reasons", "content_digest", "facts_only"}}
        shared["content_digest"] = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode()).hexdigest()
    if change != "missing":
        current_compare["shared_execution_condition_identity"] = shared
    if change == "different_both_same":
        prior_compare["shared_execution_condition_identity"] = json.loads(json.dumps(shared))
    challenger["policy_raw_compare"] = current_compare
    prior["policy_raw_compare"] = prior_compare
    context["prior"] = prior
    decision = _apply_training_model_gate(
        promotion_decision={"decision": "keep_incumbent", "promoted": False, "reason": "model_gate_score_below_threshold"},
        challenger_summary=challenger,
        incumbent_candidate={"artifact_id": "incumbent-artifact", "summary": incumbent},
        compare_cfg={"max_drawdown_degrade_tolerance": 0.03, "turnover_cost_degrade_tolerance": 0.003},
        training_release_lane="", release_gate_version="unified_champion_replace_gate_v1",
        relative_cross_seed_context=context,
    )
    consensus = _require_mapping(_require_mapping(decision["model_gate_metric_breakdown"])["relative_cross_seed_consensus"])
    if change in {"same", "different_both_same"}:
        assert decision["promoted"] is True
        assert consensus["passed"] is True
    else:
        assert decision["promoted"] is False
        assert consensus["passed"] is False
        expected = (
            "policy_raw_cross_seed_shared_execution_condition_content_digest_mismatch"
            if change.endswith("_resigned") else "current_policy_raw_execution_condition_identity_invalid"
        )
        assert expected in consensus["reasons"]


@pytest.mark.parametrize("change", [
    "same", "current_missing", "prior_missing", "current_unstamped", "prior_bad_hash",
    "daily_resigned", "fee_resigned", "suspend_resigned", "different_both_same", "research_missing",
])
def test_registry_write_gate_independently_rechecks_execution_conditions(change):
    current = _policy_raw_compare()
    prior = _policy_raw_compare()
    if change in {"current_missing", "research_missing"}:
        current.pop("shared_execution_condition_identity")
    elif change == "prior_missing":
        prior.pop("shared_execution_condition_identity")
    elif change == "current_unstamped":
        current["shared_execution_condition_identity"].pop("content_digest")
    elif change == "prior_bad_hash":
        prior["shared_execution_condition_identity"]["content_digest"] = "0" * 64
    elif change in {"daily_resigned", "fee_resigned", "suspend_resigned", "different_both_same"}:
        shared = current["shared_execution_condition_identity"]
        if change == "fee_resigned":
            shared["slippage"] = 0.002
        else:
            field = "suspend_digest" if change == "suspend_resigned" else "daily_digest"
            shared["transition_market_identities"][0][field] = "changed-actual-facts"
        body = {key: value for key, value in shared.items() if key not in {"status", "reasons", "content_digest", "facts_only"}}
        shared["content_digest"] = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode()).hexdigest()
        if change == "different_both_same":
            prior["shared_execution_condition_identity"] = json.loads(json.dumps(shared))
    result = _evaluate_registry_write_gate(
        promotion_decision={"promoted": True, "reason": "policy_raw_challenger_wins",
                            "cross_seed_confirmation_required": True, "cross_seed_promotion_final": True,
                            "cross_seed_prior_run_id": "seed-1"},
        challenger_summary={
            "status": "ready", "promotion_metric_scope": "recent_fair25d",
            "promotion_metric_scope_facts": current["promotion_metric_scope_facts"],
            "window_start": current["compare_window_start"], "window_end": current["compare_window_end"],
            "policy_raw_compare": current,
            "formal_reference_eval": {"temporal_oos_qualification": {
                "status": "ok", "can_be_used_for_replace_decision": True,
                "challenger_training_as_of_date": "2026-06-10",
                "compare_window_start": "2026-06-11", "compare_window_end": "2026-07-16",
            }},
        },
        runtime_metadata={"training_release_lane": "research_only" if change == "research_missing" else "formal_challenger",
                          "as_of_date": "2026-06-10",
                          "training_policy_config_snapshot": _training_policy_snapshot(),
                          "training_risk_config_snapshot": _shared_execution_identity()["evaluation_risk_config_snapshot"],
                          "prepared_training_data_identity": _prepared_training_data_identity(),
                          "relative_cross_seed_prior": {"policy_raw_compare": prior, "identity": {"as_of_date": "2026-06-10", "selection_identity": {
                              "training_policy_config_snapshot": _training_policy_snapshot(),
                              "training_risk_config_snapshot": _shared_execution_identity()["evaluation_risk_config_snapshot"],
                              "prepared_training_data_identity": _prepared_training_data_identity(),
                          }}}},
    )
    if change in {"same", "different_both_same"}:
        assert result["allowed"] is True
    else:
        assert result["allowed"] is False
        expected = (
            "research_only_lane_forbids_registry_write" if change == "research_missing"
            else "formal_challenger_execution_condition_identity_mismatch" if change.endswith("_resigned")
            else "formal_challenger_execution_condition_identity_invalid"
        )
        assert result["reason"] == expected


@pytest.mark.parametrize(
    ("target", "scopes", "expected_reason"),
    [
        ("current", ["named_seat_execution_input_sha256_v1"],
         "formal_challenger_current_policy_raw_execution_identity_v2_required"),
        ("current", ["named_seat_execution_input_sha256_v1", "named_seat_execution_input_sha256_v2"],
         "formal_challenger_current_policy_raw_execution_identity_v2_required"),
        ("current", None,
         "formal_challenger_current_policy_raw_execution_identity_v2_required"),
        ("prior", ["named_seat_execution_input_sha256_v1"],
         "formal_challenger_prior_policy_raw_execution_identity_v2_required"),
        ("prior", ["named_seat_execution_input_sha256_v1", "named_seat_execution_input_sha256_v2"],
         "formal_challenger_prior_policy_raw_execution_identity_v2_required"),
        ("prior", None,
         "formal_challenger_prior_policy_raw_execution_identity_v2_required"),
    ],
)
def test_registry_write_gate_rejects_legacy_or_mixed_execution_identity_scopes(
    target, scopes, expected_reason
):
    current = _policy_raw_compare()
    prior = _policy_raw_compare()
    compare = current if target == "current" else prior
    evidence = compare["compare_summary"]["policy_raw_execution_evidence"]
    alignment = evidence["actual_execution_alignment"]
    if scopes is None:
        alignment.pop("execution_identity_scopes")
    else:
        alignment["execution_identity_scopes"] = scopes
    result = _evaluate_registry_write_gate(
        promotion_decision={"promoted": True, "reason": "policy_raw_challenger_wins",
                            "cross_seed_confirmation_required": True, "cross_seed_promotion_final": True,
                            "cross_seed_prior_run_id": "seed-1"},
        challenger_summary={
            "status": "ready", "promotion_metric_scope": "recent_fair25d",
            "promotion_metric_scope_facts": current["promotion_metric_scope_facts"],
            "window_start": current["compare_window_start"], "window_end": current["compare_window_end"],
            "policy_raw_compare": current,
        },
        runtime_metadata={
            "training_release_lane": "formal_challenger", "as_of_date": "2026-06-10",
            "training_policy_config_snapshot": _training_policy_snapshot(),
            "training_risk_config_snapshot": _shared_execution_identity()["evaluation_risk_config_snapshot"],
            "prepared_training_data_identity": _prepared_training_data_identity(),
            "relative_cross_seed_prior": {
                "policy_raw_compare": prior,
                "identity": {"as_of_date": "2026-06-10", "selection_identity": {
                    "training_policy_config_snapshot": _training_policy_snapshot(),
                    "training_risk_config_snapshot": _shared_execution_identity()["evaluation_risk_config_snapshot"],
                    "prepared_training_data_identity": _prepared_training_data_identity(),
                }},
            },
        },
    )
    assert result["allowed"] is False
    assert result["reason"] == expected_reason


@pytest.mark.parametrize("change", ["same", "current_missing", "prior_missing", "bad_hash", "resigned_generation", "wrong_window"])
def test_relative_consensus_requires_verified_same_evaluation_snapshot(change):
    from zservices.training.rl_training_runtime_promotion import _evaluate_relative_cross_seed_consensus

    challenger = _relative_consensus_summary(total_return=-0.035, rolling20=-0.04, max_drawdown=-0.10)
    context = _relative_consensus_context()
    current = challenger["policy_raw_compare"]
    prior = context["prior"]["policy_raw_compare"]
    if change == "current_missing":
        current.pop("evaluation_snapshot_input_receipt")
    elif change == "prior_missing":
        prior.pop("evaluation_snapshot_input_receipt")
    elif change == "bad_hash":
        current["evaluation_snapshot_input_receipt"]["content_digest"] = "0" * 64
    elif change == "resigned_generation":
        current["evaluation_snapshot_input_receipt"] = _snapshot_input_receipt(generation="different-generation")
    elif change == "wrong_window":
        current["evaluation_snapshot_input_receipt"] = _snapshot_input_receipt(end="2026-07-15")
    result = _evaluate_relative_cross_seed_consensus(
        context=context, challenger_summary=challenger,
        incumbent_candidate={"artifact_id": "incumbent-artifact"},
    )
    assert result["passed"] is (change == "same")
    if change != "same":
        assert any("snapshot" in reason for reason in result["reasons"])


@pytest.mark.parametrize("change", ["same", "missing", "bad_hash", "resigned_generation", "wrong_window", "research"])
def test_registry_gate_independently_checks_evaluation_snapshot(change):
    current = _policy_raw_compare()
    prior = _policy_raw_compare()
    if change in {"missing", "research"}:
        current.pop("evaluation_snapshot_input_receipt")
    elif change == "bad_hash":
        prior["evaluation_snapshot_input_receipt"]["content_digest"] = "0" * 64
    elif change == "resigned_generation":
        current["evaluation_snapshot_input_receipt"] = _snapshot_input_receipt(generation="different-generation")
    elif change == "wrong_window":
        current["evaluation_snapshot_input_receipt"] = _snapshot_input_receipt(start=current["compare_window_start"])
    result = _evaluate_registry_write_gate(
        promotion_decision={"promoted": True, "cross_seed_confirmation_required": True,
                            "cross_seed_promotion_final": True, "cross_seed_prior_run_id": "seed1"},
        challenger_summary={"status": "ready", "promotion_metric_scope": "recent_fair25d",
                            "promotion_metric_scope_facts": current["promotion_metric_scope_facts"],
                            "window_start": current["compare_window_start"], "window_end": current["compare_window_end"],
                            "policy_raw_compare": current, "formal_reference_eval": {"temporal_oos_qualification": {
                                "status": "ok", "can_be_used_for_replace_decision": True,
                                "challenger_training_as_of_date": "2026-06-10",
                                "compare_window_start": "2026-06-11", "compare_window_end": "2026-07-16"}}},
        runtime_metadata={"training_release_lane": "research_only" if change == "research" else "formal_challenger",
                          "as_of_date": "2026-06-10",
                          "training_policy_config_snapshot": _training_policy_snapshot(),
                          "training_risk_config_snapshot": _shared_execution_identity()["evaluation_risk_config_snapshot"],
                          "prepared_training_data_identity": _prepared_training_data_identity(),
                          "relative_cross_seed_prior": {"policy_raw_compare": prior, "identity": {"as_of_date": "2026-06-10", "selection_identity": {
                              "training_policy_config_snapshot": _training_policy_snapshot(),
                              "training_risk_config_snapshot": _shared_execution_identity()["evaluation_risk_config_snapshot"],
                              "prepared_training_data_identity": _prepared_training_data_identity(),
                          }}}},
    )
    assert result["allowed"] is (change == "same")
    if change == "research":
        assert result["reason"] == "research_only_lane_forbids_registry_write"
    elif change != "same":
        assert "snapshot" in result["reason"]


def _relative_consensus_summary(*, total_return: float, rolling20: float, max_drawdown: float) -> dict[str, object]:
    compare = _policy_raw_compare()
    return {
        "trader_type": "trend",
        "status": "ready",
        "quality_gate_passed": True,
        "evidence_gate_passed": True,
        "effective_25d_evidence_status": "ok",
        "effective_25d_evidence": {"plan_coverage_ratio": 1.0},
        "profitability_after_fee": total_return,
        "recent_profitability_after_fee": total_return,
        "rolling_20d_profitability_after_fee_p50": rolling20,
        "max_drawdown_mean": max_drawdown,
        "risk_adjusted_return_mean": -0.5,
        "win_rate_mean": 0.45,
        "turnover_cost_ratio": 0.001,
        "promotion_metric_scope": "recent_fair25d",
        "promotion_metric_scope_facts": compare["promotion_metric_scope_facts"],
        "window_start": compare["compare_window_start"],
        "window_end": compare["compare_window_end"],
        "policy_raw_compare": compare,
        "formal_reference_eval": {
            "status": "executed",
            "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS, "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
            "account_snapshot_root": "",
        },
        "diagnostics_state": {"window_start": "2026-06-11", "window_end": "2026-07-16"},
    }


def _relative_consensus_context(
    *,
    prior_seed: int = 101,
    current_seed: int = 102,
    account_snapshot_root: str = "/tmp/paired-account",
    account_seed_content_digest: str = "paired-account-v1",
) -> dict[str, object]:
    prior = _relative_consensus_summary(total_return=-0.04, rolling20=-0.03, max_drawdown=-0.10)
    prior["formal_reference_eval"] = {
        "status": "executed",
        "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS, "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
        "account_snapshot_root": account_snapshot_root,
        "account_seed_content_digest": account_seed_content_digest,
        "selector_snapshot_content_digest": "selector-v1",
    }
    return {
        "prior": {
            "provenance": "batch_policy_raw_repeat_result_v2",
            "run_id": "prior-run",
            "artifact_id": "prior-artifact",
            "identity": {
                "trader_type": "trend",
                "selection_identity": {"training_policy_config_snapshot": _training_policy_snapshot(),
                    "training_risk_config_snapshot": _shared_execution_identity()["evaluation_risk_config_snapshot"],
                    "prepared_training_data_identity": _prepared_training_data_identity()},
                "as_of_date": "2026-06-10",
                "seed": prior_seed,
                "repeat_group_id": "batch:trend:formal",
                "repeat_index": 1,
                "repeat_total": 2,
                "candidate_snapshot_path": "runtime_data/candidate_history/2026-06-10_candidate_symbols_by_trader.json",
                "candidate_snapshot_as_of_date": "2026-06-10",
                "incumbent_artifact_id": "incumbent-artifact",
            },
            "challenger_compare_summary": prior,
            "policy_raw_compare": _policy_raw_compare(
                account_seed_content_digest=account_seed_content_digest,
            ),
            "promotion_decision": {
                "incumbent_compare_summary": _relative_consensus_summary(
                    total_return=-0.05,
                    rolling20=-0.05,
                    max_drawdown=-0.09,
                ),
                "model_gate_metric_breakdown": {
                    "hard_failures": [],
                    "max_drawdown_gate": {"passed": True},
                },
            },
        },
        "current": {
            "trader_type": "trend",
            "selection_identity": {"training_policy_config_snapshot": _training_policy_snapshot(),
                "training_risk_config_snapshot": _shared_execution_identity()["evaluation_risk_config_snapshot"],
                "prepared_training_data_identity": _prepared_training_data_identity()},
            "schedule_mode": "formal",
            "as_of_date": "2026-06-10",
            "seed": current_seed,
            "repeat_group_id": "batch:trend:formal",
            "repeat_index": 2,
            "repeat_total": 2,
            "candidate_snapshot_path": "runtime_data/candidate_history/2026-06-10_candidate_symbols_by_trader.json",
            "candidate_snapshot_as_of_date": "2026-06-10",
            "incumbent_artifact_id": "incumbent-artifact",
        },
    }


@pytest.mark.parametrize("change", [
    "same", "current_training_missing", "current_training_changed", "current_window_missing",
    "current_cutoff_claim_changed", "current_start_claim_changed", "current_end_claim_changed",
    "current_conflicting_native_qualification", "current_replacement_flag_string",
    "prior_training_missing", "prior_training_changed", "prior_cutoff_claim_changed",
    "prior_start_claim_changed", "prior_qualification_missing", "prior_different_valid_window",
    "current_fairness_denied", "current_fairness_missing_permission", "current_fairness_nonbool_permission",
    "current_fairness_empty", "current_fairness_malformed",
    "prior_fairness_denied", "prior_fairness_missing_permission", "prior_fairness_nonbool_permission",
    "prior_fairness_empty", "prior_fairness_malformed",
    "current_incumbent_summary_denied", "current_incumbent_evidence_denied",
    "prior_incumbent_summary_denied", "prior_incumbent_evidence_denied",
    "current_incumbent_summary_allowed", "current_incumbent_evidence_allowed",
    "prior_incumbent_summary_allowed", "prior_incumbent_evidence_allowed",
])
def test_registry_gate_binds_each_seed_temporal_qualification_to_actual_training_and_compare(change):
    """Recent-lane freshness/qualification facts bind both independent seeds."""
    context = _relative_consensus_context()
    current = _policy_raw_compare()
    prior = context["prior"]["policy_raw_compare"]
    current_qualification = current["compare_summary"]["policy_raw_execution_evidence"]["fairness_window_qualification"]["temporal_oos_qualification"]
    prior_qualification = prior["compare_summary"]["policy_raw_execution_evidence"]["fairness_window_qualification"]["temporal_oos_qualification"]
    summary = {"status": "ready", "promotion_metric_scope": "recent_fair25d",
               "promotion_metric_scope_facts": current["promotion_metric_scope_facts"],
               "window_start": current["compare_window_start"], "window_end": current["compare_window_end"],
               "evaluation_target_source": "policy_raw_seat_local", "policy_raw_compare": current}
    metadata = {**context["current"]["selection_identity"], "training_release_lane": "formal_challenger",
                "as_of_date": "2026-06-10", "relative_cross_seed_prior": context["prior"]}

    if change == "current_training_missing":
        metadata.pop("as_of_date")
    elif change == "current_training_changed":
        metadata["as_of_date"] = "2026-06-11"
    elif change == "current_window_missing":
        current.pop("compare_window_start")
    elif change == "current_cutoff_claim_changed":
        current_qualification["challenger_training_as_of_date"] = "2026-06-09"
        current["policy_raw_fairness_qualification"]["temporal_oos_qualification"]["challenger_training_as_of_date"] = "2026-06-09"
    elif change == "current_start_claim_changed":
        current_qualification["compare_window_start"] = "2026-06-12"
        current["policy_raw_fairness_qualification"]["temporal_oos_qualification"]["compare_window_start"] = "2026-06-12"
    elif change == "current_end_claim_changed":
        current_qualification["compare_window_end"] = "2026-07-15"
        current["policy_raw_fairness_qualification"]["temporal_oos_qualification"]["compare_window_end"] = "2026-07-15"
    elif change == "current_conflicting_native_qualification":
        conflicting = {**current_qualification, "compare_window_start": "2026-06-12"}
        summary["formal_reference_eval"] = {"temporal_oos_qualification": conflicting}
    elif change == "current_replacement_flag_string":
        current_qualification["can_be_used_for_replace_decision"] = "false"
        current["policy_raw_fairness_qualification"]["can_be_used_for_model_promotion"] = False
        current["policy_raw_fairness_qualification"]["can_be_used_for_replace_decision"] = False
    elif change == "prior_training_missing":
        context["prior"]["identity"].pop("as_of_date")
    elif change == "prior_training_changed":
        context["prior"]["identity"]["as_of_date"] = "2026-06-09"
    elif change == "prior_cutoff_claim_changed":
        prior_qualification["challenger_training_as_of_date"] = "2026-06-09"
        prior["policy_raw_fairness_qualification"]["temporal_oos_qualification"]["challenger_training_as_of_date"] = "2026-06-09"
    elif change == "prior_start_claim_changed":
        prior_qualification["compare_window_start"] = "2026-06-12"
        prior["policy_raw_fairness_qualification"]["temporal_oos_qualification"]["compare_window_start"] = "2026-06-12"
    elif change == "prior_qualification_missing":
        prior["compare_summary"].clear()
        prior.pop("policy_raw_fairness_qualification", None)
    elif change == "prior_different_valid_window":
        prior["compare_window_start"] = prior_qualification["compare_window_start"] = "2026-06-12"
    elif "_fairness_" in change:
        compare = prior if change.startswith("prior_") else current
        evidence = compare["compare_summary"]["policy_raw_execution_evidence"]
        fairness = evidence["fairness_window_qualification"]
        # The canonical qualification is the current fact.  Mutating the
        # legacy nested copy alone must not change the gate; mirror the
        # mutation into canonical here when this case is intended to test a
        # current qualification failure.
        evidence["temporal_oos_qualification"] = dict(fairness["temporal_oos_qualification"])
        if change.endswith("denied"):
            fairness.update({"status": "historical_selector_override", "can_be_used_for_replace_decision": False,
                             "reason": "current_fair25d_requires_post_explicit_activation_selector_window"})
        elif change.endswith("missing_permission"):
            fairness.pop("can_be_used_for_replace_decision")
        elif change.endswith("nonbool_permission"):
            fairness["can_be_used_for_replace_decision"] = "false"
        elif change.endswith("empty"):
            evidence["fairness_window_qualification"] = {}
        else:
            evidence["fairness_window_qualification"] = ["not-a-fairness-object"]
        canonical = compare.get("policy_raw_fairness_qualification")
        if isinstance(canonical, dict):
            if change.endswith("denied"):
                canonical.update({"status": "unavailable", "can_be_used_for_model_promotion": False,
                                  "can_be_used_for_replace_decision": False,
                                  "reason": "legacy_fairness_denied"})
            elif change.endswith("missing_permission"):
                canonical["can_be_used_for_model_promotion"] = False
                canonical["can_be_used_for_replace_decision"] = False
            elif change.endswith("nonbool_permission"):
                canonical["can_be_used_for_model_promotion"] = "false"
            elif change.endswith("empty"):
                compare["policy_raw_fairness_qualification"] = {}
            else:
                compare["policy_raw_fairness_qualification"] = ["not-a-fairness-object"]
    elif "_incumbent_" in change:
        compare = prior if change.startswith("prior_") else current
        permission = change.endswith("allowed")
        evidence = {"evaluation_target_source": "policy_raw_seat_local", "fairness_window_qualification": {
            "status": "ok" if permission else "historical_selector_override",
            "required_for_replace_decision": True, "can_be_used_for_replace_decision": permission,
        }}
        if "_summary_" in change:
            compare["incumbent_compare_candidate"] = {"summary": {"policy_raw_execution_evidence": evidence}}
        else:
            compare["incumbent_policy_raw_execution_evidence"] = evidence
        canonical = compare.get("policy_raw_fairness_qualification")
        if isinstance(canonical, dict):
            incumbent_facts = canonical.get("incumbent_fairness_window_qualification")
            if isinstance(incumbent_facts, dict):
                incumbent_facts["can_be_used_for_replace_decision"] = permission
    result = _evaluate_registry_write_gate(
        promotion_decision={"promoted": True, "reason": "policy_raw_challenger_wins",
                            "cross_seed_confirmation_required": True, "cross_seed_promotion_final": True,
                            "cross_seed_prior_run_id": "prior-run"},
        challenger_summary=summary, runtime_metadata=metadata,
    )
    # Recent F25D uses freshness facts and paired identity for first promotion.
    # Temporal OOS claims are post-promotion monitoring data in this lane, so
    # changing those claims must not recreate the retired OOS-only gate.
    recent_temporal_monitor_changes = {
        "current_cutoff_claim_changed",
        "current_start_claim_changed",
        "current_end_claim_changed",
        "prior_cutoff_claim_changed",
        "prior_start_claim_changed",
    }
    expected_allowed = (
        change == "same"
        or change.endswith("_allowed")
        or change == "current_conflicting_native_qualification"
        or change in recent_temporal_monitor_changes
    )
    assert result["allowed"] is expected_allowed, result
    if not expected_allowed:
        if change in {
            "current_training_missing", "current_training_changed", "current_window_missing",
            "current_fairness_denied", "current_fairness_missing_permission",
            "current_fairness_nonbool_permission", "current_fairness_empty",
                "current_fairness_malformed", "current_replacement_flag_string",
                "current_incumbent_summary_denied", "current_incumbent_evidence_denied",
        }:
            expected = "formal_challenger_recent_fair25d_freshness_invalid"
            if (
                change.startswith("current_fairness")
                or change.startswith("current_incumbent_")
                or change == "current_replacement_flag_string"
            ):
                expected = "policy_raw_qualification_not_ready"
        elif change == "prior_qualification_missing":
            expected = "formal_challenger_prior_policy_raw_qualification_not_ready"
        elif change.startswith("prior_fairness") or change.startswith("prior_incumbent_"):
            expected = "formal_challenger_prior_policy_raw_qualification_not_ready"
        else:
            expected = (
                "formal_challenger_prior_temporal_oos_binding_invalid" if change.startswith("prior_")
                else "formal_challenger_temporal_oos_evidence_missing"
            )
        assert result["reason"] == expected


@pytest.mark.parametrize("consumer", ["consensus", "registry"])
@pytest.mark.parametrize("change", [
    "normal", "lanes_different", "unused", "current_missing", "prior_missing", "both_missing",
    "nonfinite", "bad_schema", "incumbent_changed",
])
def test_sector_calibration_identity_reaches_consensus_and_registry_gate(consumer, change):
    from zservices.training.rl_training_runtime_promotion import _evaluate_relative_cross_seed_consensus

    context = _relative_consensus_context()
    challenger = _relative_consensus_summary(total_return=-0.035, rolling20=-0.04, max_drawdown=-0.10)
    current_compare = _require_mapping(challenger["policy_raw_compare"])
    prior_context = _require_mapping(context["prior"])
    prior_compare = _require_mapping(prior_context["policy_raw_compare"])
    for compare in (current_compare, prior_compare):
        calibration = _require_mapping(compare["sector_calibration"])
        if change == "lanes_different":
            lane = _require_mapping(calibration["challenger"])
            values = _require_mapping(lane["trend"])
            values["heat_strength_high"] = 0.3
            lane["trend"] = values
            calibration["challenger"] = lane
        elif change == "unused":
            calibration = {lane: {"trend": {"status": "unused"}} for lane in ("challenger", "incumbent")}
        compare["sector_calibration"] = calibration
    if change in {"current_missing", "both_missing"}:
        current_compare.pop("sector_calibration")
    if change in {"prior_missing", "both_missing"}:
        prior_compare.pop("sector_calibration")
    if change in {"nonfinite", "bad_schema", "incumbent_changed"}:
        calibration = _require_mapping(current_compare["sector_calibration"])
        incumbent = _require_mapping(calibration["incumbent"])
        values = _require_mapping(incumbent["trend"])
        if change == "bad_schema":
            values["binding_version"] = "unknown_binding_version"
        else:
            values["heat_strength_high"] = float("nan") if change == "nonfinite" else 0.4
        incumbent["trend"] = values
        calibration["incumbent"] = incumbent
        current_compare["sector_calibration"] = calibration
    challenger["policy_raw_compare"] = current_compare
    prior_context["policy_raw_compare"] = prior_compare
    context["prior"] = prior_context
    expected_allowed = change in {"normal", "lanes_different", "unused"}
    if consumer == "consensus":
        result = _evaluate_relative_cross_seed_consensus(
            context=context, challenger_summary=challenger,
            incumbent_candidate={"artifact_id": "incumbent-artifact"},
        )
        assert result["passed"] is expected_allowed
        if not expected_allowed:
            expected_reason = (
                "policy_raw_cross_seed_sector_calibration_content_digest_mismatch"
                if change == "incumbent_changed"
                else "prior_policy_raw_sector_calibration_identity_invalid"
                if change in {"prior_missing", "both_missing"}
                else "current_policy_raw_sector_calibration_identity_invalid"
            )
            assert expected_reason in result["reasons"]
            if change == "both_missing":
                assert "current_policy_raw_sector_calibration_identity_invalid" in result["reasons"]
    else:
        challenger["promotion_metric_scope"] = "recent_fair25d"
        challenger["formal_reference_eval"] = {"temporal_oos_qualification": {
            "status": "ok", "can_be_used_for_replace_decision": True,
            "challenger_training_as_of_date": "2026-06-10",
            "compare_window_start": "2026-06-11", "compare_window_end": "2026-07-16",
        }}
        current_context = _require_mapping(context["current"])
        selection = _require_mapping(current_context["selection_identity"])
        result = _evaluate_registry_write_gate(
            promotion_decision={"promoted": True, "cross_seed_confirmation_required": True,
                                "cross_seed_promotion_final": True, "cross_seed_prior_run_id": "prior-run"},
            challenger_summary=challenger,
            runtime_metadata={**selection, "as_of_date": "2026-06-10", "training_release_lane": "formal_challenger",
                              "relative_cross_seed_prior": prior_context},
        )
        assert result["allowed"] is expected_allowed
        if not expected_allowed:
            expected_reason = (
                "formal_challenger_sector_calibration_identity_mismatch"
                if change == "incumbent_changed"
                else "formal_challenger_sector_calibration_identity_invalid"
            )
            assert result["reason"] == expected_reason


@pytest.mark.parametrize("consumer", ["consensus", "registry"])
@pytest.mark.parametrize("change", [
    "normal", "current_missing", "prior_missing", "both_missing", "bad_hash", "changed",
    "risk_first", "policy_first",
])
def test_training_execution_facts_reach_consensus_and_registry_gate(consumer, change):
    from zservices.training.rl_training_runtime_promotion import _evaluate_relative_cross_seed_consensus

    context = _relative_consensus_context()
    current = context["current"]["selection_identity"]
    prior = context["prior"]["identity"]["selection_identity"]
    expected_reason = "training_tradability_identity_missing_or_invalid"
    if change in {"current_missing", "both_missing", "risk_first", "policy_first"}:
        current["prepared_training_data_identity"].pop("execution_facts")
    if change in {"prior_missing", "both_missing", "risk_first", "policy_first"}:
        prior["prepared_training_data_identity"].pop("execution_facts")
    if change == "bad_hash":
        current["prepared_training_data_identity"]["execution_facts"]["sha256"] = "not-a-sha256"
    elif change == "changed":
        current["prepared_training_data_identity"] = _prepared_training_data_identity(suspended=True)
        expected_reason = "formal_repeat_training_execution_facts_mismatch"
    elif change in {"risk_first", "policy_first"}:
        field = change.removesuffix("_first")
        current.pop(f"training_{field}_config_snapshot")
        prior.pop(f"training_{field}_config_snapshot")
        expected_reason = f"formal_repeat_training_{field}_snapshot_invalid:prior"

    challenger = _relative_consensus_summary(total_return=-0.035, rolling20=-0.04, max_drawdown=-0.10)
    if consumer == "consensus":
        result = _evaluate_relative_cross_seed_consensus(
            context=context, challenger_summary=challenger,
            incumbent_candidate={"artifact_id": "incumbent-artifact"},
        )
        assert result["passed"] is (change == "normal")
    else:
        challenger["promotion_metric_scope"] = "recent_fair25d"
        challenger["formal_reference_eval"] = {"temporal_oos_qualification": {
            "status": "ok", "can_be_used_for_replace_decision": True,
            "challenger_training_as_of_date": "2026-06-10",
            "compare_window_start": "2026-06-11", "compare_window_end": "2026-07-16",
        }}
        result = _evaluate_registry_write_gate(
            promotion_decision={"promoted": True, "cross_seed_confirmation_required": True,
                                "cross_seed_promotion_final": True, "cross_seed_prior_run_id": "prior-run"},
            challenger_summary=challenger,
            runtime_metadata={**current, "as_of_date": "2026-06-10", "training_release_lane": "formal_challenger",
                              "relative_cross_seed_prior": context["prior"]},
        )
        assert result["allowed"] is (change == "normal")
    if change != "normal":
        assert result["reason"] == expected_reason


@pytest.mark.parametrize("field", ["risk", "policy"])
@pytest.mark.parametrize("change", ["normal", "missing", "both_missing", "changed", "bad_hash"])
def test_relative_consensus_checks_actual_training_risk_identity(change, field):
    from zservices.training.rl_training_runtime_promotion import _evaluate_relative_cross_seed_consensus

    context = _relative_consensus_context()
    key = f"training_{field}_config_snapshot"
    current = context["current"]["selection_identity"][key]
    if change in {"missing", "both_missing"}:
        context["current"]["selection_identity"].pop(key)
        if change == "both_missing":
            context["prior"]["identity"]["selection_identity"].pop(key)
    elif change == "changed":
        if field == "risk":
            current["config"]["max_position_size"] = 0.2
        else:
            current["config"]["stop_loss_policy"]["enabled"] = False
        current["config_sha256"] = hashlib.sha256(json.dumps(current["config"], ensure_ascii=True,
            sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    elif change == "bad_hash":
        current["config_sha256"] = "0" * 64
    result = _evaluate_relative_cross_seed_consensus(context=context, challenger_summary={"policy_raw_compare": _policy_raw_compare()},
        incumbent_candidate={"artifact_id": "incumbent-artifact"})
    assert result["passed"] is (change == "normal")
    if change != "normal":
        assert any(f"training_{field}_snapshot" in reason for reason in result["reasons"])


@pytest.mark.parametrize("current_semantics, prior_semantics", [
    (RL_SERVING_DATE_SEMANTICS, RL_SERVING_DATE_SEMANTICS),
    (None, RL_SERVING_DATE_SEMANTICS),
    ("first_window_v0", RL_SERVING_DATE_SEMANTICS),
    (RL_SERVING_DATE_SEMANTICS, None),
    (RL_SERVING_DATE_SEMANTICS, "first_window_v0"),
    ("first_window_v0", "first_window_v0"),
    ("as_of_aligned_latest_window_v1", RL_SERVING_DATE_SEMANTICS),
    (RL_SERVING_DATE_SEMANTICS, "as_of_aligned_latest_window_v1"),
    ("as_of_aligned_latest_window_v1", "as_of_aligned_latest_window_v1"),
    (None, None),
])
def test_model_gate_allows_two_seed_formal_relative_consensus_when_absolute_score_is_low(current_semantics, prior_semantics) -> None:
    challenger = _relative_consensus_summary(total_return=-0.035, rolling20=-0.04, max_drawdown=-0.10)
    challenger["formal_reference_eval"] = {
        "status": "executed",
        "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS, "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
        "account_snapshot_root": "/tmp/current-run-copy",
        "account_seed_content_digest": "paired-account-v1",
        "selector_snapshot_content_digest": "selector-v1",
    }
    incumbent = _relative_consensus_summary(total_return=-0.05, rolling20=-0.05, max_drawdown=-0.09)
    context = {
        **_relative_consensus_context(),
        "confirmation_required": True,
        "promotion_final": True,
    }
    prior = _require_mapping(context["prior"])
    current_compare = _require_mapping(challenger["policy_raw_compare"])
    prior_compare = _require_mapping(prior["policy_raw_compare"])
    for payload, semantics in ((current_compare, current_semantics), (prior_compare, prior_semantics)):
        if semantics is None:
            payload.pop("rl_serving_date_semantics")
        else:
            payload["rl_serving_date_semantics"] = semantics
    challenger["policy_raw_compare"] = current_compare
    prior["policy_raw_compare"] = prior_compare
    context["prior"] = prior
    decision = _apply_training_model_gate(
        promotion_decision={"decision": "keep_incumbent", "promoted": False, "reason": "model_gate_score_below_threshold"},
        challenger_summary=challenger,
        incumbent_candidate={"artifact_id": "incumbent-artifact", "summary": incumbent},
        compare_cfg={"max_drawdown_degrade_tolerance": 0.03, "turnover_cost_degrade_tolerance": 0.003},
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
        relative_cross_seed_context=context,
    )

    if current_semantics != RL_SERVING_DATE_SEMANTICS or prior_semantics != RL_SERVING_DATE_SEMANTICS:
        assert not bool(decision.get("promoted"))
        breakdown = _require_mapping(decision["model_gate_metric_breakdown"])
        consensus = _require_mapping(breakdown["relative_cross_seed_consensus"])
        assert not bool(consensus["passed"])
        expected_reason = (
            "current_policy_raw_serving_date_semantics_invalid"
            if current_semantics != RL_SERVING_DATE_SEMANTICS
            else "prior_policy_raw_serving_date_semantics_invalid"
        )
        assert expected_reason in consensus["reasons"]
        return
    assert bool(decision.get("promoted")) is True
    assert str(decision.get("reason") or "") == "policy_raw_cross_seed_consensus_passed"
    consensus = ((decision.get("model_gate_metric_breakdown") or {}).get("relative_cross_seed_consensus") or {})
    assert list(consensus.get("reasons") or []) == []
    assert bool(consensus.get("passed")) is True


def test_model_gate_ignores_formal_overlap_and_failures_when_policy_raw_consensus_passes() -> None:
    challenger = _relative_consensus_summary(total_return=0.011, rolling20=0.007, max_drawdown=-0.002)
    incumbent = _relative_consensus_summary(total_return=0.004, rolling20=0.001, max_drawdown=-0.005)
    overlap_fairness = {
        "temporal_oos_status": "research_current_overlap",
        "can_be_used_for_replace_decision": False,
    }
    challenger.update({"status": "degraded", "quality_gate_passed": False, "evidence_gate_passed": False})
    challenger["formal_reference_eval"] = {
        "status": "executed",
        "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS, "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
        "account_seed_content_digest": "paired-account-v1",
        "selector_snapshot_content_digest": "selector-v1",
        "fairness_window_qualification": overlap_fairness,
    }
    context = _relative_consensus_context()
    prior = _require_mapping(context["prior"])
    prior_summary = _require_mapping(prior["challenger_compare_summary"])
    prior_summary.update(
        {
            "status": "degraded",
            "quality_gate_passed": False,
            "evidence_gate_passed": False,
            "profitability_after_fee": 0.005,
            "recent_profitability_after_fee": 0.005,
            "rolling_20d_profitability_after_fee_p50": 0.003,
        }
    )
    prior_summary["formal_reference_eval"] = {
        "status": "executed",
        "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS, "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
        "account_seed_content_digest": "paired-account-v1",
        "selector_snapshot_content_digest": "selector-v1",
        "fairness_window_qualification": overlap_fairness,
    }
    prior_decision = _require_mapping(prior["promotion_decision"])
    prior_decision.pop("incumbent_compare_summary")
    prior_decision["model_gate_metric_breakdown"] = {
        "hard_failures": [
            "challenger_compare_summary_not_ready",
            "challenger_quality_gate_failed",
            "challenger_evidence_gate_failed",
        ],
        "max_drawdown_gate": {"passed": True},
    }
    prior["challenger_compare_summary"] = prior_summary
    prior["promotion_decision"] = prior_decision
    context["prior"] = prior
    context.update({"confirmation_required": True, "promotion_final": True})

    decision = _apply_training_model_gate(
        promotion_decision={"decision": "keep_incumbent", "promoted": False, "reason": "challenger_compare_summary_not_ready"},
        challenger_summary=challenger,
        incumbent_candidate={"artifact_id": "incumbent-artifact", "summary": incumbent},
        compare_cfg={"max_drawdown_degrade_tolerance": 0.03, "turnover_cost_degrade_tolerance": 0.003},
        training_release_lane="research_only",
        release_gate_version="unified_champion_replace_gate_v1",
        relative_cross_seed_context=context,
    )

    assert bool(decision.get("promoted")) is True
    consensus = _require_mapping(
        _require_mapping(decision["model_gate_metric_breakdown"])["relative_cross_seed_consensus"]
    )
    assert list(consensus.get("reasons") or []) == []
    assert bool(consensus.get("passed")) is True
    assert str(consensus.get("reason") or "") == "policy_raw_cross_seed_consensus_passed"
    assert consensus.get("formal_profitability_authority") is False


def test_model_gate_does_not_let_cross_seed_consensus_bypass_drawdown_safety_failure() -> None:
    challenger = _relative_consensus_summary(total_return=0.12, rolling20=0.10, max_drawdown=-0.30)
    incumbent = _relative_consensus_summary(total_return=0.04, rolling20=0.03, max_drawdown=-0.05)
    decision = _apply_training_model_gate(
        promotion_decision={"decision": "keep_incumbent", "promoted": False, "reason": "model_gate_score_below_threshold"},
        challenger_summary=challenger,
        incumbent_candidate={"artifact_id": "incumbent-artifact", "summary": incumbent},
        compare_cfg={"max_drawdown_degrade_tolerance": 0.03, "turnover_cost_degrade_tolerance": 0.003},
        training_release_lane="formal_challenger",
        release_gate_version="unified_champion_replace_gate_v1",
        relative_cross_seed_context={
            **_relative_consensus_context(),
            "confirmation_required": True,
            "promotion_final": True,
        },
    )

    assert bool(decision.get("promoted")) is False
    assert str(decision.get("reason") or "") == "max_drawdown_compensation_requirements_not_met"
    breakdown = _require_mapping(decision["model_gate_metric_breakdown"])
    assert bool(breakdown.get("cross_seed_safety_passed")) is False
    assert "max_drawdown_compensation_requirements_not_met" in list(
        breakdown.get("cross_seed_safety_failures") or []
    )


def test_model_gate_blocks_first_formal_repeat_even_when_its_single_seed_score_is_strong() -> None:
    challenger = _relative_consensus_summary(total_return=0.24, rolling20=0.21, max_drawdown=-0.08)
    incumbent = _relative_consensus_summary(total_return=0.02, rolling20=0.01, max_drawdown=-0.10)
    decision = _apply_training_model_gate(
        promotion_decision={"decision": "promote", "promoted": True, "reason": "challenger_outperforms_incumbent"},
        challenger_summary=challenger,
        incumbent_candidate={"artifact_id": "incumbent-artifact", "summary": incumbent},
        compare_cfg={"max_drawdown_degrade_tolerance": 0.03, "turnover_cost_degrade_tolerance": 0.003},
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
        relative_cross_seed_context={
            "confirmation_required": True,
            "promotion_final": False,
            "current": {
                "trader_type": "trend",
                "schedule_mode": "formal",
                "repeat_index": 1,
                "incumbent_artifact_id": "incumbent-artifact",
            },
        },
    )

    assert bool(decision.get("promoted")) is False
    assert str(decision.get("reason") or "") == "policy_raw_repeat_cross_seed_consensus_required"


def test_model_gate_rejects_relative_consensus_when_paired_account_snapshot_differs() -> None:
    challenger = _relative_consensus_summary(total_return=-0.035, rolling20=-0.04, max_drawdown=-0.10)
    challenger["policy_raw_compare"] = _policy_raw_compare(
        account_seed_content_digest="different-account-v2",
    )
    incumbent = _relative_consensus_summary(total_return=-0.05, rolling20=-0.05, max_drawdown=-0.09)
    decision = _apply_training_model_gate(
        promotion_decision={"decision": "keep_incumbent", "promoted": False, "reason": "model_gate_score_below_threshold"},
        challenger_summary=challenger,
        incumbent_candidate={"artifact_id": "incumbent-artifact", "summary": incumbent},
        compare_cfg={"max_drawdown_degrade_tolerance": 0.03, "turnover_cost_degrade_tolerance": 0.003},
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
        relative_cross_seed_context=_relative_consensus_context(),
    )

    consensus = ((decision.get("model_gate_metric_breakdown") or {}).get("relative_cross_seed_consensus") or {})
    assert "policy_raw_cross_seed_account_seed_content_digest_mismatch" in list(
        consensus.get("reasons") or []
    )


def test_model_gate_rejects_relative_consensus_when_repeat_seed_is_not_independent() -> None:
    challenger = _relative_consensus_summary(total_return=-0.035, rolling20=-0.04, max_drawdown=-0.10)
    challenger["formal_reference_eval"] = {
        "status": "executed",
        "account_snapshot_root": "/tmp/paired-account",
        "account_seed_content_digest": "paired-account-v1",
        "selector_snapshot_content_digest": "selector-v1",
    }
    incumbent = _relative_consensus_summary(total_return=-0.05, rolling20=-0.05, max_drawdown=-0.09)
    decision = _apply_training_model_gate(
        promotion_decision={"decision": "keep_incumbent", "promoted": False, "reason": "model_gate_score_below_threshold"},
        challenger_summary=challenger,
        incumbent_candidate={"artifact_id": "incumbent-artifact", "summary": incumbent},
        compare_cfg={"max_drawdown_degrade_tolerance": 0.03, "turnover_cost_degrade_tolerance": 0.003},
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
        relative_cross_seed_context=_relative_consensus_context(prior_seed=101, current_seed=101),
    )

    assert bool(decision.get("promoted")) is False
    consensus = ((decision.get("model_gate_metric_breakdown") or {}).get("relative_cross_seed_consensus") or {})
    assert "repeat_seed_not_independent" in list(consensus.get("reasons") or [])


def test_apply_training_release_gate_keeps_normal_formal_training_unchanged() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={"decision": "promote", "promoted": True, "reason": "challenger_outperforms_incumbent"},
        challenger_summary={
            "trader_type": "stable",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.22,
            "recent_profitability_after_fee": 0.06,
            "max_drawdown_mean": -0.10,
            "risk_adjusted_return_mean": 1.10,
            "win_rate_mean": 0.60,
            "turnover_cost_ratio": 0.001,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.18},
                "window_20d": {
                    "profitability_after_fee": 0.36,
                    "max_drawdown_mean": -0.10,
                    "risk_adjusted_return_mean": 1.10,
                    "win_rate_mean": 0.60,
                    "turnover_cost_ratio": 0.001,
                },
                "window_60d": {"profitability_after_fee": 0.24},
            },
            "offline_eval_window_average_return_20d": 0.36,
        },
        incumbent_candidate=None,
        compare_cfg={},
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    assert str(decision.get("decision") or "") == "promote_initial_incumbent"
    assert bool(decision.get("promoted")) is True
    assert str(decision.get("reason") or "") == "model_gate_passed"
    assert "legacy_release_gate" not in decision
    assert "legacy_compare_promoted" not in decision


def test_apply_training_release_gate_blocks_formal_candidate_when_score_delta_too_small() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "promote",
            "promoted": True,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
        },
        challenger_summary={
            "trader_type": "trend",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.10,
            "recent_profitability_after_fee": 0.031,
            "max_drawdown_mean": -0.10,
            "risk_adjusted_return_mean": 0.40,
            "win_rate_mean": 0.55,
            "turnover_cost_ratio": 0.0020,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.08},
                "window_20d": {
                    "profitability_after_fee": 0.10,
                    "max_drawdown_mean": -0.10,
                    "risk_adjusted_return_mean": 0.40,
                    "win_rate_mean": 0.55,
                    "turnover_cost_ratio": 0.0020,
                },
                "window_60d": {"profitability_after_fee": 0.11},
            },
            "offline_eval_window_average_return_20d": 0.10,
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "trend",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.09,
                "recent_profitability_after_fee": 0.030,
                "max_drawdown_mean": -0.10,
                "risk_adjusted_return_mean": 0.40,
                "win_rate_mean": 0.55,
                "turnover_cost_ratio": 0.0020,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.08},
                    "window_20d": {
                        "profitability_after_fee": 0.09,
                        "max_drawdown_mean": -0.10,
                        "risk_adjusted_return_mean": 0.40,
                        "win_rate_mean": 0.55,
                        "turnover_cost_ratio": 0.0020,
                    },
                    "window_60d": {"profitability_after_fee": 0.10},
                },
                "offline_eval_window_average_return_20d": 0.09,
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    assert bool(decision.get("promoted")) is False
    assert str(decision.get("reason") or "") == "model_gate_score_below_threshold"
    assert "legacy_release_gate" not in decision
    assert "legacy_compare_promoted" not in decision


def test_apply_training_release_gate_uses_stable_profile_when_trader_type_stable() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "promote",
            "promoted": True,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
        },
        challenger_summary={
            "trader_type": "stable",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.586445697226296,
            "recent_profitability_after_fee": 0.000490739065638443,
            "max_drawdown_mean": -0.19304086405140825,
            "risk_adjusted_return_mean": 1.4756630918751708,
            "win_rate_mean": 0.5055080062230904,
            "turnover_cost_ratio": 0.0008561848685877058,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.44},
                "window_20d": {
                    "profitability_after_fee": 0.52,
                    "max_drawdown_mean": -0.18,
                    "risk_adjusted_return_mean": 1.48,
                    "win_rate_mean": 0.51,
                    "turnover_cost_ratio": 0.00086,
                },
                "window_60d": {"profitability_after_fee": 0.57},
            },
            "offline_eval_window_average_return_20d": 0.52,
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "stable",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.4656606243258759,
                "recent_profitability_after_fee": 0.13280192720791417,
                "max_drawdown_mean": -0.20176346248829718,
                "risk_adjusted_return_mean": 1.231583464788364,
                "win_rate_mean": 0.4903798271534806,
                "turnover_cost_ratio": 0.0008598829526767394,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.34},
                    "window_20d": {
                        "profitability_after_fee": 0.41,
                        "max_drawdown_mean": -0.19,
                        "risk_adjusted_return_mean": 1.23,
                        "win_rate_mean": 0.49,
                        "turnover_cost_ratio": 0.00086,
                    },
                    "window_60d": {"profitability_after_fee": 0.47},
                },
                "offline_eval_window_average_return_20d": 0.41,
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    assert bool(decision.get("promoted")) is True
    assert str(decision.get("reason") or "") == "model_gate_passed"
    assert "legacy_release_gate" not in decision


def test_resolve_model_gate_profile_distinguishes_all_four_traders() -> None:
    expected = {
        "stable": "stable_model_gate_v1",
        "trend": "trend_model_gate_v1",
        "opportunistic": "opportunistic_model_gate_v1",
        "explorer": "explorer_model_gate_v1",
    }

    for trader_type, profile_id in expected.items():
        profile = _resolve_model_gate_profile(
            challenger_summary={"trader_type": trader_type},
            release_gate_version="rl_model_gate_v1",
        )
        assert str(profile.get("profile_id") or "") == profile_id
        assert str(profile.get("trader_type") or "") == trader_type
        assert str(profile.get("version") or "") == "rl_model_gate_v1"


def test_resolve_model_gate_profile_defaults_to_v2_for_formal_lane_versions() -> None:
    expected = {
        "stable": ("stable_model_gate_v2", 0.5, "band_20d", "band_10d", "band_5d"),
        "trend": ("trend_model_gate_v2", 0.5, "band_5d", "band_10d", "band_20d"),
        "opportunistic": ("opportunistic_model_gate_v2", 0.75, "band_10d", "band_5d", "band_20d"),
        "explorer": ("explorer_model_gate_v2", 0.5, "band_20d", "band_10d", "band_60d"),
    }

    for trader_type, (profile_id, score_delta_min, primary_key, secondary_key, tertiary_key) in expected.items():
        profile = _require_mapping(
            _resolve_model_gate_profile(
                challenger_summary={"trader_type": trader_type},
                release_gate_version="unified_champion_replace_gate_v1",
            )
        )
        assert str(profile.get("profile_id") or "") == profile_id
        assert str(profile.get("trader_type") or "") == trader_type
        assert str(profile.get("version") or "") == "rl_model_gate_v2"
        window_keys = _require_mapping(profile["window_metric_keys"])
        assert window_keys.get("primary") == primary_key
        assert window_keys.get("secondary") == secondary_key
        assert window_keys.get("tertiary") == tertiary_key
        score_weights = _require_mapping(profile["score_weights"])
        assert score_weights["primary_window_profitability_after_fee"] == pytest.approx(0.0)
        assert score_weights["secondary_window_profitability_after_fee"] == pytest.approx(0.0)
        assert score_weights["tertiary_window_profitability_after_fee"] == pytest.approx(0.0)
        assert _require_float(score_weights["long_horizon_profitability_after_fee"]) > 0.0
        assert _require_float(score_weights["recent_horizon_profitability_after_fee"]) > 0.0
        assert bool(profile.get("style_windows_advisory_only")) is True
        thresholds = _require_mapping(profile["thresholds"])
        assert thresholds["score_delta_min"] == pytest.approx(score_delta_min)


def test_apply_training_release_gate_promoted_uses_model_gate_not_legacy_release_gate() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "promote",
            "promoted": True,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
        },
        challenger_summary={
            "trader_type": "opportunistic",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.102,
            "recent_profitability_after_fee": 0.115,
            "max_drawdown_mean": -0.10,
            "risk_adjusted_return_mean": 0.72,
            "win_rate_mean": 0.58,
            "turnover_cost_ratio": 0.0015,
            "trader_window_eval_summaries": {
                "window_5d": {"profitability_after_fee": 0.14},
                "window_10d": {
                    "profitability_after_fee": 0.15,
                    "max_drawdown_mean": -0.10,
                    "risk_adjusted_return_mean": 0.72,
                    "win_rate_mean": 0.58,
                    "turnover_cost_ratio": 0.0015,
                },
                "window_20d": {"profitability_after_fee": 0.13},
            },
            "offline_eval_window_average_return_20d": 0.13,
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "opportunistic",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.10,
                "recent_profitability_after_fee": 0.10,
                "max_drawdown_mean": -0.10,
                "risk_adjusted_return_mean": 0.68,
                "win_rate_mean": 0.58,
                "turnover_cost_ratio": 0.0015,
                "trader_window_eval_summaries": {
                    "window_5d": {"profitability_after_fee": 0.10},
                    "window_10d": {
                        "profitability_after_fee": 0.10,
                        "max_drawdown_mean": -0.10,
                        "risk_adjusted_return_mean": 0.68,
                        "win_rate_mean": 0.58,
                        "turnover_cost_ratio": 0.0015,
                    },
                    "window_20d": {"profitability_after_fee": 0.10},
                },
                "offline_eval_window_average_return_20d": 0.10,
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="rl_model_gate_v1",
    )

    assert bool(decision.get("model_gate_passed")) is True
    assert bool(decision.get("promoted")) is True
    assert str(decision.get("decision") or "") == "promote"
    assert str(decision.get("reason") or "") == "model_gate_passed"
    assert str(decision.get("model_gate_reason") or "") == "model_gate_passed"
    assert "legacy_release_gate" not in decision
    assert str(decision.get("model_gate_profile_id") or "") == "opportunistic_model_gate_v1"
    assert str(decision.get("business_advisory_level") or "") == "none"


def test_apply_training_release_gate_strips_legacy_release_gate_fields_from_upstream_decision() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "promote",
            "promoted": True,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
            "legacy_compare_promoted": True,
            "legacy_compare_reason": "legacy_compare_only",
            "legacy_release_gate": {"passed": True},
            "release_gate_passed": True,
            "release_gate_hard_passed": True,
            "release_gate_decision_reason": "unified_release_gate_passed",
            "release_gate_total_score": 88.0,
            "release_gate_score_delta": 6.0,
            "release_gate_metric_breakdown": {"thresholds": {"challenger_total_score_min": 60.0}},
        },
        challenger_summary={
            "trader_type": "stable",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.18,
            "recent_profitability_after_fee": 0.04,
            "max_drawdown_mean": -0.10,
            "risk_adjusted_return_mean": 0.95,
            "win_rate_mean": 0.58,
            "turnover_cost_ratio": 0.0010,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.12},
                "window_20d": {
                    "profitability_after_fee": 0.18,
                    "max_drawdown_mean": -0.10,
                    "risk_adjusted_return_mean": 0.95,
                    "win_rate_mean": 0.58,
                    "turnover_cost_ratio": 0.0010,
                },
                "window_60d": {"profitability_after_fee": 0.22},
            },
            "offline_eval_window_average_return_20d": 0.18,
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "stable",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.14,
                "recent_profitability_after_fee": 0.03,
                "max_drawdown_mean": -0.11,
                "risk_adjusted_return_mean": 0.80,
                "win_rate_mean": 0.55,
                "turnover_cost_ratio": 0.0011,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.10},
                    "window_20d": {
                        "profitability_after_fee": 0.14,
                        "max_drawdown_mean": -0.11,
                        "risk_adjusted_return_mean": 0.80,
                        "win_rate_mean": 0.55,
                        "turnover_cost_ratio": 0.0011,
                    },
                    "window_60d": {"profitability_after_fee": 0.16},
                },
                "offline_eval_window_average_return_20d": 0.14,
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    for legacy_key in (
        "legacy_compare_promoted",
        "legacy_compare_reason",
        "legacy_release_gate",
        "release_gate_passed",
        "release_gate_hard_passed",
        "release_gate_decision_reason",
        "release_gate_total_score",
        "release_gate_score_delta",
        "release_gate_metric_breakdown",
    ):
        assert legacy_key not in decision
    assert bool(decision.get("model_gate_passed")) is True
    assert str(decision.get("reason") or "") == "model_gate_passed"


def test_apply_training_release_gate_v1_keeps_recent_profitability_as_advisory() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "promote",
            "promoted": True,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
        },
        challenger_summary={
            "trader_type": "stable",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.32,
            "recent_profitability_after_fee": -0.12,
            "max_drawdown_mean": -0.10,
            "risk_adjusted_return_mean": 0.85,
            "win_rate_mean": 0.56,
            "turnover_cost_ratio": 0.0010,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.18},
                "window_20d": {
                    "profitability_after_fee": 0.24,
                    "max_drawdown_mean": -0.10,
                    "risk_adjusted_return_mean": 0.85,
                    "win_rate_mean": 0.56,
                    "turnover_cost_ratio": 0.0010,
                },
                "window_60d": {"profitability_after_fee": 0.28},
            },
            "offline_eval_window_average_return_20d": 0.24,
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "stable",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.30,
                "recent_profitability_after_fee": 0.02,
                "max_drawdown_mean": -0.10,
                "risk_adjusted_return_mean": 0.80,
                "win_rate_mean": 0.55,
                "turnover_cost_ratio": 0.0010,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.09},
                    "window_20d": {
                        "profitability_after_fee": 0.18,
                        "max_drawdown_mean": -0.10,
                        "risk_adjusted_return_mean": 0.80,
                        "win_rate_mean": 0.55,
                        "turnover_cost_ratio": 0.0010,
                    },
                    "window_60d": {"profitability_after_fee": 0.20},
                },
                "offline_eval_window_average_return_20d": 0.18,
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="rl_model_gate_v1",
    )

    assert bool(decision.get("promoted")) is True
    assert bool(decision.get("model_gate_passed")) is True
    assert str(decision.get("model_gate_reason") or "") == "model_gate_passed"
    assert str(decision.get("reason") or "") == "model_gate_passed"
    assert str(decision.get("business_advisory_level") or "") == "severe"
    assert "recent_window_headwind" in list(decision.get("business_advisory_reasons") or [])
    model_breakdown = decision.get("model_gate_metric_breakdown") or {}
    assert "recent_profitability_after_fee_delta_below_negative_floor" not in list(model_breakdown.get("hard_failures") or [])
    recent_metrics = ((decision.get("business_advisory_metrics") or {}).get("recent_window_metrics") or {})
    assert float(recent_metrics.get("recent_profitability_after_fee_delta") or 0.0) < -0.10


def test_apply_training_release_gate_v2_keeps_recent_profitability_as_advisory_only() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "promote",
            "promoted": True,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
        },
        challenger_summary={
            "trader_type": "stable",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.34,
            "recent_profitability_after_fee": -0.12,
            "max_drawdown_mean": -0.10,
            "risk_adjusted_return_mean": 1.10,
            "win_rate_mean": 0.60,
            "turnover_cost_ratio": 0.0010,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.18},
                "window_20d": {
                    "profitability_after_fee": 0.36,
                    "max_drawdown_mean": -0.10,
                    "risk_adjusted_return_mean": 1.10,
                    "win_rate_mean": 0.60,
                    "turnover_cost_ratio": 0.0010,
                },
                "window_60d": {"profitability_after_fee": 0.24},
            },
            "offline_eval_window_average_return_20d": 0.36,
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "stable",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.30,
                "recent_profitability_after_fee": 0.02,
                "max_drawdown_mean": -0.10,
                "risk_adjusted_return_mean": 0.80,
                "win_rate_mean": 0.55,
                "turnover_cost_ratio": 0.0010,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.09},
                    "window_20d": {
                        "profitability_after_fee": 0.18,
                        "max_drawdown_mean": -0.10,
                        "risk_adjusted_return_mean": 0.80,
                        "win_rate_mean": 0.55,
                        "turnover_cost_ratio": 0.0010,
                    },
                    "window_60d": {"profitability_after_fee": 0.14},
                },
                "offline_eval_window_average_return_20d": 0.18,
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    assert bool(decision.get("promoted")) is True
    assert bool(decision.get("model_gate_passed")) is True
    assert str(decision.get("model_gate_reason") or "") == "model_gate_passed"
    assert str(decision.get("reason") or "") == "model_gate_passed"
    assert str(decision.get("model_gate_version") or "") == "rl_model_gate_v2"
    assert str(decision.get("model_gate_profile_id") or "") == "stable_model_gate_v2"
    assert str(decision.get("business_advisory_level") or "") == "severe"
    assert "recent_window_headwind" in list(decision.get("business_advisory_reasons") or [])
    model_breakdown = decision.get("model_gate_metric_breakdown") or {}
    assert "recent_profitability_after_fee_delta_below_negative_floor" not in list(model_breakdown.get("hard_failures") or [])
    recent_metrics = ((decision.get("business_advisory_metrics") or {}).get("recent_window_metrics") or {})
    assert float(recent_metrics.get("recent_profitability_after_fee_delta") or 0.0) < -0.10


def test_apply_training_release_gate_v2_keeps_win_rate_and_turnover_as_diagnostics_when_profit_is_worth_it() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "promote",
            "promoted": True,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
        },
        challenger_summary={
            "trader_type": "stable",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.48,
            "recent_profitability_after_fee": 0.08,
            "max_drawdown_mean": -0.10,
            "risk_adjusted_return_mean": 1.40,
            "win_rate_mean": 0.54,
            "turnover_cost_ratio": 0.0055,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.18},
                "window_20d": {
                    "profitability_after_fee": 0.28,
                    "max_drawdown_mean": -0.10,
                    "risk_adjusted_return_mean": 1.40,
                    "win_rate_mean": 0.54,
                    "turnover_cost_ratio": 0.0055,
                },
                "window_60d": {"profitability_after_fee": 0.34},
            },
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "stable",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.28,
                "recent_profitability_after_fee": 0.05,
                "max_drawdown_mean": -0.10,
                "risk_adjusted_return_mean": 0.95,
                "win_rate_mean": 0.58,
                "turnover_cost_ratio": 0.0010,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.08},
                    "window_20d": {
                        "profitability_after_fee": 0.16,
                        "max_drawdown_mean": -0.10,
                        "risk_adjusted_return_mean": 0.95,
                        "win_rate_mean": 0.58,
                        "turnover_cost_ratio": 0.0010,
                    },
                    "window_60d": {"profitability_after_fee": 0.18},
                },
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    assert bool(decision.get("promoted")) is True
    assert bool(decision.get("model_gate_passed")) is True
    assert str(decision.get("reason") or "") == "model_gate_passed"
    model_breakdown = decision.get("model_gate_metric_breakdown") or {}
    assert "win_rate_delta_below_floor" not in list(model_breakdown.get("hard_failures") or [])
    assert "turnover_cost_degraded_too_much" not in list(model_breakdown.get("hard_failures") or [])
    diagnostic_flags = list(model_breakdown.get("diagnostic_flags") or [])
    assert "win_rate_delta_below_floor" in diagnostic_flags
    assert "turnover_cost_degraded_too_much" in diagnostic_flags


def test_apply_training_release_gate_v2_blocks_negative_profitability_after_fee_delta() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
        },
        challenger_summary={
            "trader_type": "trend",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.18,
            "recent_profitability_after_fee": 0.05,
            "max_drawdown_mean": -0.10,
            "risk_adjusted_return_mean": 0.85,
            "win_rate_mean": 0.57,
            "turnover_cost_ratio": 0.0012,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.14},
                "window_20d": {
                    "profitability_after_fee": 0.22,
                    "max_drawdown_mean": -0.09,
                    "risk_adjusted_return_mean": 0.85,
                    "win_rate_mean": 0.57,
                    "turnover_cost_ratio": 0.0012,
                    "window_days": 20,
                },
                "window_60d": {"profitability_after_fee": 0.25},
            },
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "trend",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.24,
                "recent_profitability_after_fee": 0.03,
                "max_drawdown_mean": -0.09,
                "risk_adjusted_return_mean": 0.72,
                "win_rate_mean": 0.54,
                "turnover_cost_ratio": 0.0012,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.08},
                    "window_20d": {
                        "profitability_after_fee": 0.12,
                        "max_drawdown_mean": -0.08,
                        "risk_adjusted_return_mean": 0.72,
                        "win_rate_mean": 0.54,
                        "turnover_cost_ratio": 0.0012,
                    },
                    "window_60d": {"profitability_after_fee": 0.18},
                },
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    assert bool(decision.get("model_gate_passed")) is False
    hard_failures = list(((decision.get("model_gate_metric_breakdown") or {}).get("hard_failures")) or [])
    assert "profitability_after_fee_delta_negative" in hard_failures
    assert str(decision.get("model_gate_reason") or "") == "profitability_after_fee_delta_negative"
    model_breakdown = decision.get("model_gate_metric_breakdown") or {}
    assert "fixed_window_profitability_after_fee_20d_delta_negative" not in list(model_breakdown.get("hard_failures") or [])
    interpret = model_breakdown.get("interpretability_metrics") or {}
    assert "fixed_window_profitability_after_fee_20d" not in interpret
    assert "legacy_compat_metrics" not in model_breakdown
    assert "avg_monthly_return_20d" not in interpret
    assert "eval_profitability_after_fee_20d_equivalent" not in interpret


def test_apply_training_release_gate_v2_drops_fixed_window_profitability_after_fee_20d_legacy_metrics() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
        },
        challenger_summary={
            "trader_type": "trend",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "rolling_20d_profitability_after_fee_p50": 0.10,
            "profitability_after_fee": 0.30,
            "recent_profitability_after_fee": 0.05,
            "max_drawdown_mean": -0.10,
            "risk_adjusted_return_mean": 0.85,
            "win_rate_mean": 0.57,
            "turnover_cost_ratio": 0.0012,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.14},
                "window_20d": {
                    "profitability_after_fee": 0.08,
                    "max_drawdown_mean": -0.09,
                    "risk_adjusted_return_mean": 0.85,
                    "win_rate_mean": 0.57,
                    "turnover_cost_ratio": 0.0012,
                    "window_days": 20,
                },
                "window_60d": {"profitability_after_fee": 0.25},
            },
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "trend",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "rolling_20d_profitability_after_fee_p50": 0.08,
                "profitability_after_fee": 0.24,
                "recent_profitability_after_fee": 0.03,
                "max_drawdown_mean": -0.09,
                "risk_adjusted_return_mean": 0.72,
                "win_rate_mean": 0.54,
                "turnover_cost_ratio": 0.0012,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.08},
                    "window_20d": {
                        "profitability_after_fee": 0.12,
                        "max_drawdown_mean": -0.08,
                        "risk_adjusted_return_mean": 0.72,
                        "win_rate_mean": 0.54,
                        "turnover_cost_ratio": 0.0012,
                    },
                    "window_60d": {"profitability_after_fee": 0.18},
                },
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    assert bool(decision.get("model_gate_passed")) is True
    assert str(decision.get("model_gate_reason") or "") == "model_gate_passed"
    model_breakdown = decision.get("model_gate_metric_breakdown") or {}
    assert "fixed_window_profitability_after_fee_20d_delta_negative" not in list(model_breakdown.get("hard_failures") or [])
    assert "fixed_window_profitability_after_fee_20d" not in (model_breakdown.get("deltas") or {})
    assert "legacy_compat_metrics" not in model_breakdown


def test_build_model_gate_metric_breakdown_v2_uses_after_fee_as_primary_profitability_anchor() -> None:
    breakdown, challenger_total, incumbent_total, gate_profile = _build_model_gate_metric_breakdown(
        challenger_summary={
            "trader_type": "trend",
            "profitability_after_fee": 0.028,
            "recent_profitability_after_fee": 0.10,
            "max_drawdown_mean": -0.12,
            "risk_adjusted_return_mean": 1.00,
            "win_rate_mean": 0.58,
            "turnover_cost_ratio": 0.0010,
            "trader_window_eval_summaries": {
                "window_5d": {"profitability_after_fee": 0.52},
                "window_10d": {"profitability_after_fee": 0.62},
                "window_20d": {"profitability_after_fee": 0.74},
                "window_60d": {"profitability_after_fee": 0.80},
            },
        },
        incumbent_summary={
            "trader_type": "trend",
            "profitability_after_fee": 0.020,
            "recent_profitability_after_fee": 0.09,
            "max_drawdown_mean": -0.12,
            "risk_adjusted_return_mean": 0.95,
            "win_rate_mean": 0.57,
            "turnover_cost_ratio": 0.0010,
            "trader_window_eval_summaries": {
                "window_5d": {"profitability_after_fee": 0.44},
                "window_10d": {"profitability_after_fee": 0.48},
                "window_20d": {"profitability_after_fee": 0.55},
                "window_60d": {"profitability_after_fee": 0.60},
            },
        },
        release_gate_version="unified_champion_replace_gate_v1",
    )

    primary_score = breakdown.get("primary_window_profitability_after_fee_score") or {}
    secondary_score = breakdown.get("secondary_window_profitability_after_fee_score") or {}
    tertiary_score = breakdown.get("tertiary_window_profitability_after_fee_score") or {}
    long_score = breakdown.get("long_horizon_profitability_after_fee_score") or {}
    recent_score = breakdown.get("recent_horizon_profitability_after_fee_score") or {}
    assert gate_profile["profile_id"] == "trend_model_gate_v2"
    assert primary_score["score_range"] == {"min": -0.2, "max": 0.75}
    assert secondary_score["score_range"] == {"min": -0.2, "max": 0.65}
    assert tertiary_score["score_range"] == {"min": -0.2, "max": 0.85}
    assert primary_score["window_key"] == "band_5d"
    assert secondary_score["window_key"] == "band_10d"
    assert tertiary_score["window_key"] == "band_20d"
    assert float(primary_score["max_score"] or 0.0) == pytest.approx(0.0)
    assert float(secondary_score["max_score"] or 0.0) == pytest.approx(0.0)
    assert float(tertiary_score["max_score"] or 0.0) == pytest.approx(0.0)
    assert str(long_score.get("challenger_source") or "") == "profitability_after_fee"
    assert str(recent_score.get("challenger_source") or "") == "recent_profitability_after_fee"
    assert float(recent_score["max_score"] or 0.0) == pytest.approx(0.0)
    assert float(long_score["challenger_score"]) > float(long_score["incumbent_score"])
    assert float(recent_score["challenger_score"]) == pytest.approx(0.0)
    assert float(recent_score["incumbent_score"]) == pytest.approx(0.0)
    assert float(challenger_total) > float(incumbent_total)


def test_apply_training_release_gate_v2_allows_compensation_band_when_profit_offsets_drawdown() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "max_drawdown_degraded_too_much",
            "decision_reasons": ["max_drawdown_degraded_too_much"],
        },
        challenger_summary={
            "trader_type": "stable",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.48,
            "recent_profitability_after_fee": 0.08,
            "max_drawdown_mean": -0.15,
            "risk_adjusted_return_mean": 1.30,
            "win_rate_mean": 0.62,
            "turnover_cost_ratio": 0.0010,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.18},
                "window_20d": {
                    "profitability_after_fee": 0.28,
                    "max_drawdown_mean": -0.15,
                    "risk_adjusted_return_mean": 1.30,
                    "win_rate_mean": 0.62,
                    "turnover_cost_ratio": 0.0010,
                },
                "window_60d": {"profitability_after_fee": 0.34},
            },
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "stable",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.28,
                "recent_profitability_after_fee": 0.05,
                "max_drawdown_mean": -0.10,
                "risk_adjusted_return_mean": 0.95,
                "win_rate_mean": 0.58,
                "turnover_cost_ratio": 0.0010,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.08},
                    "window_20d": {
                        "profitability_after_fee": 0.16,
                        "max_drawdown_mean": -0.10,
                        "risk_adjusted_return_mean": 0.95,
                        "win_rate_mean": 0.58,
                        "turnover_cost_ratio": 0.0010,
                    },
                    "window_60d": {"profitability_after_fee": 0.18},
                },
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    assert bool(decision.get("promoted")) is True
    assert bool(decision.get("model_gate_passed")) is True
    model_breakdown = decision.get("model_gate_metric_breakdown") or {}
    max_drawdown_gate = model_breakdown.get("max_drawdown_gate") or {}
    assert bool(max_drawdown_gate.get("in_compensation_band")) is True
    assert bool(max_drawdown_gate.get("compensation_requirements_passed")) is True
    assert float(max_drawdown_gate.get("degradation") or 0.0) == pytest.approx(0.05)
    observed = max_drawdown_gate.get("observed") or {}
    requirements = max_drawdown_gate.get("requirements") or {}
    assert float(observed.get("profit_per_drawdown") or 0.0) == pytest.approx(4.0)
    assert float(requirements.get("required_profit_per_drawdown") or 0.0) == pytest.approx(2.5)


def test_evaluate_promotion_decision_uses_same_drawdown_compensation_rule_as_model_gate() -> None:
    decision = _evaluate_promotion_decision(
        challenger_artifact_id="artifact_new",
        challenger_summary={
            "trader_type": "stable",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.48,
            "recent_profitability_after_fee": 0.08,
            "max_drawdown_mean": -0.15,
            "risk_adjusted_return_mean": 1.30,
            "win_rate_mean": 0.62,
            "turnover_cost_ratio": 0.0010,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.18},
                "window_20d": {
                    "profitability_after_fee": 0.28,
                    "max_drawdown_mean": -0.15,
                    "risk_adjusted_return_mean": 1.30,
                    "win_rate_mean": 0.62,
                    "turnover_cost_ratio": 0.0010,
                },
                "window_60d": {"profitability_after_fee": 0.34},
            },
            "offline_eval_window_average_return_20d": 0.28,
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "stable",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.28,
                "recent_profitability_after_fee": 0.05,
                "max_drawdown_mean": -0.10,
                "risk_adjusted_return_mean": 0.95,
                "win_rate_mean": 0.58,
                "turnover_cost_ratio": 0.0010,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.08},
                    "window_20d": {
                        "profitability_after_fee": 0.16,
                        "max_drawdown_mean": -0.10,
                        "risk_adjusted_return_mean": 0.95,
                        "win_rate_mean": 0.58,
                        "turnover_cost_ratio": 0.0010,
                    },
                    "window_60d": {"profitability_after_fee": 0.18},
                },
                "offline_eval_window_average_return_20d": 0.16,
            },
        },
        compare_cfg={
            "weights": {
                "profitability": 1.0,
                "risk_adjusted_return": 0.0,
                "max_drawdown": 0.0,
                "win_rate": 0.0,
                "trade_win_rate": 0.0,
                "turnover_cost": 0.0,
            },
            "min_improvement_threshold": 0.0,
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        release_gate_version="unified_champion_replace_gate_v1",
    )

    assert bool(decision.get("promoted")) is True
    assert str(decision.get("reason") or "") == "model_gate_passed"
    model_breakdown = decision.get("model_gate_metric_breakdown") or {}
    max_drawdown_gate = model_breakdown.get("max_drawdown_gate") or {}
    assert bool(max_drawdown_gate.get("passed")) is True
    assert bool(max_drawdown_gate.get("in_compensation_band")) is True
    assert float((max_drawdown_gate.get("observed") or {}).get("profit_per_drawdown") or 0.0) == pytest.approx(4.0)


def test_apply_training_release_gate_v2_blocks_when_profit_per_drawdown_not_worth_it_for_explorer() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "max_drawdown_degraded_too_much",
            "decision_reasons": ["max_drawdown_degraded_too_much"],
        },
        challenger_summary={
            "trader_type": "explorer",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.38,
            "recent_profitability_after_fee": 0.04,
            "max_drawdown_mean": -0.18,
            "risk_adjusted_return_mean": 0.62,
            "win_rate_mean": 0.56,
            "turnover_cost_ratio": 0.0015,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.10},
                "window_20d": {
                    "profitability_after_fee": 0.15,
                    "max_drawdown_mean": -0.13,
                    "risk_adjusted_return_mean": 0.62,
                    "win_rate_mean": 0.56,
                    "turnover_cost_ratio": 0.0015,
                },
                "window_60d": {"profitability_after_fee": 0.17},
            },
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "explorer",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.26,
                "recent_profitability_after_fee": 0.03,
                "max_drawdown_mean": -0.10,
                "risk_adjusted_return_mean": 0.60,
                "win_rate_mean": 0.55,
                "turnover_cost_ratio": 0.0015,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.08},
                    "window_20d": {
                        "profitability_after_fee": 0.11,
                        "max_drawdown_mean": -0.09,
                        "risk_adjusted_return_mean": 0.60,
                        "win_rate_mean": 0.55,
                        "turnover_cost_ratio": 0.0015,
                    },
                    "window_60d": {"profitability_after_fee": 0.12},
                },
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    assert bool(decision.get("promoted")) is False
    assert str(decision.get("model_gate_reason") or "") == "model_gate_score_below_threshold"
    max_drawdown_gate = ((decision.get("model_gate_metric_breakdown") or {}).get("max_drawdown_gate") or {})
    assert bool(max_drawdown_gate.get("in_compensation_band")) is True
    assert bool(max_drawdown_gate.get("compensation_requirements_passed")) is True
    assert bool(max_drawdown_gate.get("passed")) is True


def test_apply_training_release_gate_v2_trend_drawdown_compensation_can_pass_even_when_score_gate_blocks() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "release_gate_score_below_threshold",
            "decision_reasons": ["release_gate_score_below_threshold"],
        },
        challenger_summary={
            "trader_type": "trend",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.46,
            "recent_profitability_after_fee": 0.07,
            "max_drawdown_mean": -0.15,
            "risk_adjusted_return_mean": 0.92,
            "win_rate_mean": 0.57,
            "turnover_cost_ratio": 0.0014,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.20},
                "window_20d": {
                    "profitability_after_fee": 0.24,
                    "max_drawdown_mean": -0.14,
                    "risk_adjusted_return_mean": 0.92,
                    "win_rate_mean": 0.57,
                    "turnover_cost_ratio": 0.0014,
                },
                "window_60d": {"profitability_after_fee": 0.30},
            },
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "trend",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.28,
                "recent_profitability_after_fee": 0.04,
                "max_drawdown_mean": -0.10,
                "risk_adjusted_return_mean": 0.70,
                "win_rate_mean": 0.55,
                "turnover_cost_ratio": 0.0014,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.07},
                    "window_20d": {
                        "profitability_after_fee": 0.12,
                        "max_drawdown_mean": -0.09,
                        "risk_adjusted_return_mean": 0.70,
                        "win_rate_mean": 0.55,
                        "turnover_cost_ratio": 0.0014,
                    },
                    "window_60d": {"profitability_after_fee": 0.18},
                },
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    assert bool(decision.get("promoted")) is True
    assert str(decision.get("model_gate_reason") or "") == "model_gate_passed"
    max_drawdown_gate = ((decision.get("model_gate_metric_breakdown") or {}).get("max_drawdown_gate") or {})
    assert bool(max_drawdown_gate.get("passed")) is True
    assert bool(max_drawdown_gate.get("compensation_requirements_passed")) is True


def test_apply_training_release_gate_v2_no_longer_hard_blocks_when_hard_cap_exceeded_but_value_is_worth_it() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "max_drawdown_degraded_too_much",
            "decision_reasons": ["max_drawdown_degraded_too_much"],
        },
        challenger_summary={
            "trader_type": "trend",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.52,
            "recent_profitability_after_fee": 0.08,
            "max_drawdown_mean": -0.18,
            "risk_adjusted_return_mean": 0.96,
            "win_rate_mean": 0.58,
            "turnover_cost_ratio": 0.0014,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.22},
                "window_20d": {
                    "profitability_after_fee": 0.28,
                    "max_drawdown_mean": -0.17,
                    "risk_adjusted_return_mean": 0.96,
                    "win_rate_mean": 0.58,
                    "turnover_cost_ratio": 0.0014,
                },
                "window_60d": {"profitability_after_fee": 0.38},
            },
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "trend",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.30,
                "recent_profitability_after_fee": 0.04,
                "max_drawdown_mean": -0.09,
                "risk_adjusted_return_mean": 0.70,
                "win_rate_mean": 0.55,
                "turnover_cost_ratio": 0.0014,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.07},
                    "window_20d": {
                        "profitability_after_fee": 0.12,
                        "max_drawdown_mean": -0.07,
                        "risk_adjusted_return_mean": 0.70,
                        "win_rate_mean": 0.55,
                        "turnover_cost_ratio": 0.0014,
                    },
                    "window_60d": {"profitability_after_fee": 0.18},
                },
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    max_drawdown_gate = ((decision.get("model_gate_metric_breakdown") or {}).get("max_drawdown_gate") or {})
    observed = max_drawdown_gate.get("observed") or {}
    assert bool(max_drawdown_gate.get("hard_cap_exceeded")) is True
    assert bool(max_drawdown_gate.get("compensation_requirements_passed")) is True
    assert bool(max_drawdown_gate.get("passed")) is True
    assert str(decision.get("model_gate_reason") or "") != "max_drawdown_degraded_too_much"
    assert float(max_drawdown_gate.get("degradation") or 0.0) == pytest.approx(0.09)
    assert float(observed.get("profit_per_drawdown") or 0.0) == pytest.approx(2.4444444444)


def test_apply_training_release_gate_uses_stable_primary_window_from_trader_window_summaries() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "promote",
            "promoted": True,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
        },
        challenger_summary={
            "trader_type": "stable",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.20,
            "recent_profitability_after_fee": 0.01,
            "max_drawdown_mean": -0.22,
            "risk_adjusted_return_mean": 0.40,
            "win_rate_mean": 0.45,
            "turnover_cost_ratio": 0.0040,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.16},
                "window_20d": {
                    "profitability_after_fee": 0.18,
                    "max_drawdown_mean": -0.09,
                    "risk_adjusted_return_mean": 1.20,
                    "win_rate_mean": 0.58,
                    "turnover_cost_ratio": 0.0010,
                },
                "window_60d": {"profitability_after_fee": 0.14},
            },
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "stable",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.19,
                "recent_profitability_after_fee": 0.08,
                "max_drawdown_mean": -0.10,
                "risk_adjusted_return_mean": 1.10,
                "win_rate_mean": 0.56,
                "turnover_cost_ratio": 0.0010,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.09},
                    "window_20d": {
                        "profitability_after_fee": 0.10,
                        "max_drawdown_mean": -0.10,
                        "risk_adjusted_return_mean": 1.10,
                        "win_rate_mean": 0.56,
                        "turnover_cost_ratio": 0.0010,
                    },
                    "window_60d": {"profitability_after_fee": 0.08},
                },
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="rl_model_gate_v1",
    )

    assert bool(decision.get("model_gate_passed")) is True
    model_breakdown = decision.get("model_gate_metric_breakdown") or {}
    primary_score = model_breakdown.get("primary_window_profitability_after_fee_score") or {}
    secondary_score = model_breakdown.get("secondary_window_profitability_after_fee_score") or {}
    max_drawdown_score = model_breakdown.get("max_drawdown_score") or {}
    rar_score = model_breakdown.get("sharpe_or_risk_adjusted_return_score") or {}
    win_rate_score = model_breakdown.get("win_rate_score") or {}
    gate_profile = model_breakdown.get("gate_profile") or {}
    deltas = model_breakdown.get("deltas") or {}
    assert primary_score.get("window_key") == "band_5d"
    assert secondary_score.get("window_key") == "band_10d"
    assert max_drawdown_score.get("challenger_source") == "band_5d.max_drawdown_mean"
    assert float(max_drawdown_score.get("challenger_value") or 0.0) == pytest.approx(-0.09)
    assert rar_score.get("challenger_source") == "band_5d.risk_adjusted_return_mean"
    assert win_rate_score.get("challenger_source") == "band_5d.win_rate_mean"
    assert gate_profile.get("window_metric_keys", {}).get("primary") == "band_5d"
    assert float(deltas.get("primary_window_profitability_after_fee") or 0.0) == pytest.approx(0.07)
    assert float(deltas.get("max_drawdown_mean") or 0.0) == pytest.approx(0.01)


def test_apply_training_release_gate_keeps_opportunistic_primary_window_lag_as_score_signal_not_hard_failure() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "promote",
            "promoted": True,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
        },
        challenger_summary={
            "trader_type": "opportunistic",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.25,
            "recent_profitability_after_fee": 0.12,
            "max_drawdown_mean": -0.09,
            "risk_adjusted_return_mean": 0.90,
            "win_rate_mean": 0.57,
            "turnover_cost_ratio": 0.0015,
            "trader_window_eval_summaries": {
                "window_5d": {"profitability_after_fee": 0.10},
                "window_10d": {"profitability_after_fee": 0.04},
                "window_20d": {"profitability_after_fee": 0.08},
            },
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "opportunistic",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.18,
                "recent_profitability_after_fee": 0.09,
                "max_drawdown_mean": -0.09,
                "risk_adjusted_return_mean": 0.80,
                "win_rate_mean": 0.56,
                "turnover_cost_ratio": 0.0015,
                "trader_window_eval_summaries": {
                    "window_5d": {"profitability_after_fee": 0.07},
                    "window_10d": {"profitability_after_fee": 0.06},
                    "window_20d": {"profitability_after_fee": 0.07},
                },
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="rl_model_gate_v1",
    )

    model_breakdown = decision.get("model_gate_metric_breakdown") or {}
    primary_score = model_breakdown.get("primary_window_profitability_after_fee_score") or {}
    secondary_score = model_breakdown.get("secondary_window_profitability_after_fee_score") or {}
    deltas = model_breakdown.get("deltas") or {}
    hard_failures = list(model_breakdown.get("hard_failures") or [])
    assert primary_score.get("window_key") == "band_10d"
    assert secondary_score.get("window_key") == "band_5d"
    assert float(deltas.get("primary_window_profitability_after_fee") or 0.0) == pytest.approx(-0.02)
    assert "primary_window_profitability_after_fee_delta_negative" not in hard_failures
    assert "fixed_window_profitability_after_fee_20d_delta_negative" not in hard_failures


def test_apply_training_release_gate_blocks_incumbent_without_weighted_window_summaries() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "promote",
            "promoted": True,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
        },
        challenger_summary={
            "trader_type": "trend",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.20,
            "rolling_20d_profitability_after_fee_p50": 0.16,
            "recent_profitability_after_fee": 0.05,
            "max_drawdown_mean": -0.10,
            "risk_adjusted_return_mean": 0.88,
            "win_rate_mean": 0.57,
            "turnover_cost_ratio": 0.0012,
            "trader_window_eval_summaries": {
                "window_5d": {"profitability_after_fee": 0.11},
                "window_10d": {"profitability_after_fee": 0.12},
                "window_20d": {
                    "profitability_after_fee": 0.16,
                    "max_drawdown_mean": -0.08,
                    "risk_adjusted_return_mean": 0.88,
                    "win_rate_mean": 0.57,
                    "turnover_cost_ratio": 0.0012,
                },
                "window_60d": {"profitability_after_fee": 0.18},
            },
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "trend",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.30,
                "rolling_20d_profitability_after_fee_p50": 0.12,
                "recent_profitability_after_fee": 0.04,
                "max_drawdown_mean": -0.09,
                "risk_adjusted_return_mean": 0.70,
                "win_rate_mean": 0.55,
                "turnover_cost_ratio": 0.0014,
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="rl_model_gate_v1",
    )

    assert bool(decision.get("model_gate_passed")) is False
    assert str(decision.get("model_gate_reason") or "") == "incumbent_primary_window_profitability_missing"
    hard_failures = list(((decision.get("model_gate_metric_breakdown") or {}).get("hard_failures")) or [])
    diagnostic_flags = list(((decision.get("model_gate_metric_breakdown") or {}).get("diagnostic_flags")) or [])
    assert "incumbent_fixed_window_profitability_after_fee_20d_missing" not in hard_failures
    assert "incumbent_primary_window_profitability_missing" in hard_failures
    assert "incumbent_secondary_window_profitability_missing" in hard_failures
    assert "incumbent_tertiary_window_profitability_missing" in hard_failures
    assert "incumbent_primary_window_profitability_missing" not in diagnostic_flags
    assert "incumbent_secondary_window_profitability_missing" not in diagnostic_flags
    assert "incumbent_tertiary_window_profitability_missing" not in diagnostic_flags
    assert "max_drawdown_gate_skipped_due_to_missing_primary_window_metrics" in diagnostic_flags
    deltas = (decision.get("model_gate_metric_breakdown") or {}).get("deltas") or {}
    assert deltas.get("primary_window_profitability_after_fee") is None


def test_apply_training_release_gate_v2_treats_secondary_and_tertiary_windows_as_auxiliary_only() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "promote",
            "promoted": True,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
        },
        challenger_summary={
            "trader_type": "stable",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.58,
            "rolling_20d_profitability_after_fee_p50": 0.12,
            "recent_profitability_after_fee": 0.06,
            "max_drawdown_mean": -0.08,
            "risk_adjusted_return_mean": 1.12,
            "win_rate_mean": 0.61,
            "turnover_cost_ratio": 0.0010,
            "trader_window_eval_summaries": {
                "window_5d": {
                    "profitability_after_fee": 0.60,
                    "rolling_20d_profitability_after_fee_p50": 0.12,
                    "max_drawdown_mean": -0.08,
                    "risk_adjusted_return_mean": 1.12,
                    "win_rate_mean": 0.61,
                    "turnover_cost_ratio": 0.0010,
                },
            },
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "trader_type": "stable",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.36,
                "rolling_20d_profitability_after_fee_p50": 0.08,
                "recent_profitability_after_fee": 0.03,
                "max_drawdown_mean": -0.10,
                "risk_adjusted_return_mean": 0.82,
                "win_rate_mean": 0.55,
                "turnover_cost_ratio": 0.0012,
                "trader_window_eval_summaries": {
                    "window_5d": {
                        "profitability_after_fee": 0.36,
                        "rolling_20d_profitability_after_fee_p50": 0.08,
                        "max_drawdown_mean": -0.10,
                        "risk_adjusted_return_mean": 0.82,
                        "win_rate_mean": 0.55,
                        "turnover_cost_ratio": 0.0012,
                    },
                },
            },
        },
        compare_cfg={
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    model_breakdown = decision.get("model_gate_metric_breakdown") or {}
    hard_failures = list(model_breakdown.get("hard_failures") or [])
    diagnostic_flags = list(model_breakdown.get("diagnostic_flags") or [])
    primary_score = model_breakdown.get("primary_window_profitability_after_fee_score") or {}
    secondary_score = model_breakdown.get("secondary_window_profitability_after_fee_score") or {}
    tertiary_score = model_breakdown.get("tertiary_window_profitability_after_fee_score") or {}
    assert bool(decision.get("model_gate_passed")) is True
    assert float(primary_score.get("max_score") or 0.0) == pytest.approx(0.0)
    assert float(secondary_score.get("max_score") or 0.0) == pytest.approx(0.0)
    assert float(tertiary_score.get("max_score") or 0.0) == pytest.approx(0.0)
    assert "challenger_primary_window_profitability_missing" not in hard_failures
    assert "challenger_secondary_window_profitability_missing" not in hard_failures
    assert "challenger_tertiary_window_profitability_missing" not in hard_failures
    assert "challenger_primary_window_profitability_missing" in diagnostic_flags
    assert "challenger_secondary_window_profitability_missing" in diagnostic_flags
    assert "challenger_tertiary_window_profitability_missing" not in diagnostic_flags
