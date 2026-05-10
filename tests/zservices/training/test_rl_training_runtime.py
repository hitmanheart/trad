"""RL training runtime tests split by responsibility.

This file imports shared fixtures/helpers from tests.zservices.rl_training_runtime_test_support.
"""

from __future__ import annotations

# ruff: noqa: F403,F405
from tests.zservices.rl_training_runtime_test_support import *
from zservices.training.rl_training_runtime import (
    _SEAT_ENV_FAMILY_ID,
    _build_post_eval_gate_and_compare_payloads,
    _instantiate_training_env_from_factory_config,
)
from zservices.training.rl_training_runtime_observation import _normalize_env_family_id
from zservices.training.rl_training_runtime_promotion import _apply_training_release_gate


def test_normalize_reward_mode_defaults_to_formal_and_rejects_unknown() -> None:
    assert _normalize_reward_mode("") == RL_REWARD_MODE_FORMAL
    assert _normalize_reward_mode(None) == RL_REWARD_MODE_FORMAL
    assert _normalize_reward_mode("log_return") == RL_REWARD_MODE_LOG_RETURN
    assert _normalize_reward_mode("log_return_net_fee") == RL_REWARD_MODE_NET_FEE
    with pytest.raises(ValueError, match="unsupported_reward_mode"):
        _normalize_reward_mode("bad_reward_mode")


def test_resolve_vector_env_runtime_config_defaults_to_disabled() -> None:
    cfg = _resolve_vector_env_runtime_config(
        meta={},
        env_family="seat_portfolio_v1",
        enable_fundamental=False,
        fundamental_analyzer=None,
    )

    assert cfg["enabled_requested"] is False
    assert cfg["enabled_effective"] is False
    assert cfg["backend_effective"] == "disabled"
    assert cfg["num_envs_effective"] == 1
    assert cfg["mode"] == "disabled"


def test_normalize_env_family_defaults_to_seat_and_rejects_unknown() -> None:
    assert _normalize_env_family_id("") == _SEAT_ENV_FAMILY_ID
    assert _normalize_env_family_id(None) == _SEAT_ENV_FAMILY_ID
    assert _normalize_env_family_id("default") == _SEAT_ENV_FAMILY_ID
    assert _normalize_env_family_id("seat") == _SEAT_ENV_FAMILY_ID
    assert _normalize_env_family_id("single_symbol_episode_v1") == "single_symbol_episode_v1"
    with pytest.raises(ValueError, match="unsupported_env_family"):
        _normalize_env_family_id("mystery_env")


def test_training_env_factory_retires_legacy_single_symbol_env_family() -> None:
    with pytest.raises(ValueError, match="legacy_training_env_family_retired:single_symbol_episode_v1"):
        _instantiate_training_env_from_factory_config(
            {
                "env_family": "single_symbol_episode_v1",
                "kwargs": {},
            }
        )


def test_resolve_vector_env_runtime_config_enables_dummy_for_seat_env() -> None:
    cfg = _resolve_vector_env_runtime_config(
        meta={
            "vector_env_enabled": True,
            "vector_env_backend": "dummy",
            "vector_env_num_envs": 3,
            "vector_env_mode": "diagnostic_only",
        },
        env_family="seat_portfolio_v1",
        enable_fundamental=False,
        fundamental_analyzer=None,
    )

    assert cfg["enabled_requested"] is True
    assert cfg["enabled_effective"] is True
    assert cfg["backend_effective"] == "dummy"
    assert cfg["num_envs_effective"] == 3
    assert cfg["mode"] == "diagnostic_only"
    assert cfg["compatibility_status"] == "enabled_dummy"


def test_resolve_vector_env_runtime_config_falls_back_subproc_to_dummy_when_fundamental_enabled() -> None:
    cfg = _resolve_vector_env_runtime_config(
        meta={
            "vector_env_enabled": True,
            "vector_env_backend": "subproc",
            "vector_env_num_envs": 2,
            "vector_env_mode": "active",
        },
        env_family="seat_portfolio_v1",
        enable_fundamental=True,
        fundamental_analyzer=object(),
    )

    assert cfg["enabled_effective"] is True
    assert cfg["backend_effective"] == "dummy"
    assert cfg["fallback_reason"] == "subproc_backend_incompatible_with_fundamental_phase_a"
    assert cfg["compatibility_status"] == "fallback_subproc_to_dummy_phase_a"


def test_formal_schedule_runtime_rejects_legacy_single_symbol_env_family() -> None:
    with pytest.raises(ValueError, match="legacy_env_family_not_allowed_for_formal_schedule"):
        run_scheduled_trader_rl_training_job(
            trader_type="stable",
            window_days=90,
            trigger_source="training_schedule_runner",
            extra_metadata={
                "schedule_source": "training_schedule.json",
                "training_schedule_trigger_source": "training_schedule_runner",
                "env_family": "single_symbol_episode_v1",
            },
        )


def test_get_rl_training_prepared_cache_dir_honors_env_override(monkeypatch, tmp_path: Path) -> None:
    override_root = tmp_path / "fast_cache_root"
    monkeypatch.setenv("RL_TRAINING_PREPARED_CACHE_ROOT", str(override_root))

    out = _get_rl_training_prepared_cache_dir("ohlcv_parsed")

    assert out == override_root / "ohlcv_parsed"
    assert out.exists() is True


def test_write_rl_training_prepared_cache_pickle_throttles_prune_calls(
    monkeypatch,
    tmp_path: Path,
) -> None:
    prune_calls: list[str] = []
    rl_runtime._RL_TRAINING_PREPARED_CACHE_LAST_PRUNE_AT.clear()

    monkeypatch.setattr(
        rl_runtime,
        "_prune_rl_training_prepared_cache_dir",
        lambda kind: prune_calls.append(str(kind)) or {"removed_files": 0},
    )
    monkeypatch.setattr(
        rl_runtime.time,
        "monotonic",
        lambda: 150.0 if len(prune_calls) == 0 else 200.0,
    )
    monkeypatch.setattr(
        pd.DataFrame,
        "to_pickle",
        lambda self, path: Path(path).write_bytes(b"prepared-cache"),
    )

    payload = pd.DataFrame([{"close": 1.0}])
    cache_dir = tmp_path / "prepared"
    cache_dir.mkdir(parents=True, exist_ok=True)

    _write_rl_training_prepared_cache_pickle(
        cache_path=cache_dir / "first.pkl",
        payload=payload,
        kind="ohlcv_parsed",
    )
    _write_rl_training_prepared_cache_pickle(
        cache_path=cache_dir / "second.pkl",
        payload=payload,
        kind="ohlcv_parsed",
    )
    _write_rl_training_prepared_cache_pickle(
        cache_path=cache_dir / "third.pkl",
        payload=payload,
        kind="ohlcv_parsed",
    )

    assert prune_calls == ["ohlcv_parsed"]


def test_reconcile_market_env_preflight_effective_state_marks_runtime_recompute_ready() -> None:
    out = _reconcile_market_env_preflight_effective_state(
        preflight={
            "ready": False,
            "status": "range_not_covered_end",
            "reason": "range_not_covered_end",
            "required_range_start": "2023-08-07",
            "required_range_end": "2026-04-03",
        },
        frame_diag={
            "cache_source": "recomputed_runtime",
            "feature_trade_date_min": "2023-08-07",
            "feature_trade_date_max": "2026-04-03",
        },
    )

    assert out["cache_ready"] is False
    assert out["cache_status"] == "range_not_covered_end"
    assert out["effective_source"] == "recomputed_runtime"
    assert out["effective_ready"] is True
    assert out["effective_status"] == "ready"


def test_build_market_env_preflight_summary_reads_formal_daily_facts(monkeypatch) -> None:
    symbol_map = {
        "000001.SZ": pd.DataFrame(
            {"close": [1.0, 1.1, 1.2]},
            index=pd.to_datetime(["2026-03-10", "2026-03-11", "2026-03-12"]),
        )
    }

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_market_env.resolve_active_market_env_model_context",
        lambda: {
            "status": "ready",
            "model_version_id": "market_env_v_test",
            "model_feature_profile": "index_core_v2",
            "model_feature_count": 12,
        },
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_market_env.load_market_env_daily_facts_frame",
        lambda **kwargs: (
            pd.DataFrame({"x": [1.0]}),
            {
                "status": "ready",
                "schema_version": "market_env_daily_facts_v1",
                "pointer_path": "runtime_data/market_env_daily_facts_last.json",
                "path": "runtime_data/market_env_daily_facts/mock.csv",
                "trade_date_max": "2026-03-12",
            },
        ),
    )

    out = _build_market_env_preflight_summary(
        symbol_map=symbol_map,
        index_symbol="000001.SH",
        lookback_days=120,
    )

    assert bool(out.get("ready")) is True
    assert str(out.get("model_version_id") or "") == "market_env_v_test"
    assert str(out.get("feature_profile") or "") == "index_core_v2"
    assert int(out.get("feature_count") or 0) == 12
    assert str(out.get("cache_trade_date_max") or "") == "2026-03-12"
    assert str(out.get("data_path") or "") == "runtime_data/market_env_daily_facts/mock.csv"


def test_evaluate_bootstrap_incumbent_decision_records_for_no_formal_incumbent() -> None:
    decision = _evaluate_bootstrap_incumbent_decision(
        incumbent_candidate=None,
        incumbent_source="none",
        promotion_decision={"decision": "keep_incumbent", "promoted": False},
        challenger_summary={
            "profitability_mean": -0.041,
            "max_drawdown_mean": -0.145,
            "evidence_gate_passed": True,
        },
        evidence_gate={"passed": True, "reasons": []},
        training_mode="scratch",
        meta={},
    )

    assert bool(decision.get("recorded")) is False
    assert str(decision.get("reason") or "") == "bootstrap_registry_retired_from_mainline"


def test_evaluate_bootstrap_incumbent_decision_rejects_bad_floor() -> None:
    decision = _evaluate_bootstrap_incumbent_decision(
        incumbent_candidate=None,
        incumbent_source="none",
        promotion_decision={"decision": "keep_incumbent", "promoted": False},
        challenger_summary={
            "profitability_mean": -0.41,
            "max_drawdown_mean": -0.46,
            "evidence_gate_passed": True,
        },
        evidence_gate={"passed": True, "reasons": []},
        training_mode="scratch",
        meta={},
    )

    assert bool(decision.get("recorded")) is False
    assert list(decision.get("decision_reasons") or []) == ["bootstrap_registry_retired_from_mainline"]


def test_evaluate_bootstrap_incumbent_decision_does_not_skip_for_fallback_only() -> None:
    decision = _evaluate_bootstrap_incumbent_decision(
        incumbent_candidate={"artifact_id": "legacy_best"},
        incumbent_source="fallback_best_eligible",
        promotion_decision={"decision": "keep_incumbent", "promoted": False},
        challenger_summary={
            "profitability_mean": 0.11,
            "max_drawdown_mean": -0.13,
            "evidence_gate_passed": True,
        },
        evidence_gate={"passed": True, "reasons": []},
        training_mode="self_bootstrap_continue",
        meta={},
    )

    assert bool(decision.get("recorded")) is False
    assert str(decision.get("reason") or "") == "bootstrap_registry_retired_from_mainline"


def test_evaluate_promotion_decision_blocks_initial_incumbent_when_gates_fail() -> None:
    decision = _evaluate_promotion_decision(
        challenger_artifact_id="artifact_new",
        challenger_summary={
            "quality_gate_passed": False,
            "evidence_gate_passed": False,
            "profitability_mean": -0.21,
            "max_drawdown_mean": -0.41,
        },
        incumbent_candidate=None,
        compare_cfg={},
    )

    assert str(decision.get("decision") or "") == "keep_incumbent"
    assert bool(decision.get("promoted")) is False
    assert str(decision.get("reason") or "") == "challenger_quality_gate_failed"


def test_observation_schema_lifecycle_guard_blocks_candidate_promotion() -> None:
    decision = _apply_observation_schema_lifecycle_promotion_guard(
        promotion_decision={
            "decision": "promote_initial_incumbent",
            "promoted": True,
            "reason": "no_incumbent_available",
            "decision_reasons": ["no_incumbent_available"],
        },
        observation_schema_lifecycle="candidate",
    )

    assert str(decision.get("decision") or "") == "keep_incumbent"
    assert bool(decision.get("promoted")) is False
    assert str(decision.get("reason") or "") == "observation_schema_lifecycle_not_formal"
    assert str(decision.get("observation_schema_lifecycle") or "") == "candidate"
    original = decision.get("candidate_schema_original_decision")
    assert isinstance(original, dict)
    assert str(original.get("decision") or "") == "promote_initial_incumbent"


def test_build_eval_compare_summary_marks_degraded_when_cost_or_action_diagnostics_missing() -> None:
    out = _build_eval_compare_summary(
        eval_metrics={
            "profitability_mean": 0.12,
            "risk_adjusted_return_mean": 0.34,
            "max_drawdown_mean": -0.08,
            "win_rate_mean": 0.57,
            "trade_win_rate_mean": 0.51,
            "cost_diagnostics": {
                "status": "degraded",
                "errors": ["fee_model_unavailable"],
            },
            "action_diagnostics": {
                "status": "degraded",
                "errors": ["action_space_summary_build_failed:test"],
                "diagnostics_state": {
                    "status": "degraded",
                },
            },
        },
        quality_passed=True,
        evidence_gate={"passed": True},
    )

    assert str(out.get("status") or "") == "degraded"
    assert str(out.get("turnover_cost_ratio_source") or "") == "default_zero_missing_cost_diagnostics"
    assert "turnover_cost_ratio_missing_from_cost_diagnostics" in list(out.get("errors") or [])
    assert "cost_diagnostics_status=degraded" in list(out.get("notes") or [])
    diag = out.get("diagnostics_state") if isinstance(out.get("diagnostics_state"), dict) else {}
    assert str((diag.get("cost_diagnostics") or {}).get("status") or "") == "degraded"
    assert str((diag.get("action_diagnostics") or {}).get("status") or "") == "degraded"


def test_evaluate_promotion_decision_blocks_initial_promotion_when_compare_summary_not_ready() -> None:
    decision = _evaluate_promotion_decision(
        challenger_artifact_id="artifact_new",
        challenger_summary={
            "status": "degraded",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_mean": 0.09,
            "max_drawdown_mean": -0.12,
        },
        incumbent_candidate=None,
        compare_cfg={},
    )

    assert str(decision.get("decision") or "") == "keep_incumbent"
    assert bool(decision.get("promoted")) is False
    assert str(decision.get("reason") or "") == "challenger_compare_summary_not_ready"


def test_build_eval_compare_summary_exposes_profitability_after_fee_from_estimate() -> None:
    out = _build_eval_compare_summary(
        eval_metrics={
            "profitability_mean": 0.08,
            "profitability_after_fee_estimate": {
                "realistic_with_min_commission": 0.05,
            },
            "risk_adjusted_return_mean": 0.12,
            "max_drawdown_mean": -0.09,
            "win_rate_mean": 0.55,
            "trade_win_rate_mean": 0.51,
            "cost_diagnostics": {
                "status": "ready",
                "estimated_fees_ratio_of_notional": {
                    "realistic_with_min_commission": 0.002,
                },
            },
            "action_diagnostics": {"status": "ready"},
        },
        quality_passed=True,
        evidence_gate={"passed": True},
    )

    assert out["profitability_mean"] == pytest.approx(0.08)
    assert out["profitability_after_fee"] == pytest.approx(0.05)
    assert (
        str(out.get("profitability_after_fee_source") or "")
        == "eval_metrics.profitability_after_fee_estimate.realistic_with_min_commission"
    )


def test_compute_compare_score_prefers_profitability_after_fee_when_available() -> None:
    weights = {
        "weights": {
            "profitability": 1.0,
            "risk_adjusted_return": 0.0,
            "max_drawdown": 0.0,
            "win_rate": 0.0,
            "trade_win_rate": 0.0,
            "turnover_cost": 0.0,
        }
    }

    score = _compute_compare_score(
        {
            "profitability_mean": 0.2,
            "profitability_after_fee": 0.03,
        },
        weights,
    )

    assert score == pytest.approx(0.03)


def test_evaluate_promotion_decision_records_profitability_metric_used() -> None:
    decision = _evaluate_promotion_decision(
        challenger_artifact_id="artifact_new",
        challenger_summary={
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_mean": 0.02,
            "profitability_after_fee": 0.08,
            "risk_adjusted_return_mean": 0.0,
            "max_drawdown_mean": -0.1,
            "win_rate_mean": 0.5,
            "trade_win_rate_mean": 0.5,
            "turnover_cost_ratio": 0.001,
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_mean": 0.09,
                "profitability_after_fee": 0.01,
                "risk_adjusted_return_mean": 0.0,
                "max_drawdown_mean": -0.1,
                "win_rate_mean": 0.5,
                "trade_win_rate_mean": 0.5,
                "turnover_cost_ratio": 0.001,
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
        },
    )

    assert bool(decision["promoted"]) is True
    assert str(decision.get("challenger_profitability_metric_used") or "") == "profitability_after_fee"
    assert str(decision.get("incumbent_profitability_metric_used") or "") == "profitability_after_fee"


def test_evaluate_registry_write_gate_blocks_promoted_result_when_compare_summary_not_ready() -> None:
    out = _evaluate_registry_write_gate(
        promotion_decision={"promoted": True},
        challenger_summary={"status": "degraded"},
    )

    assert bool(out.get("allowed")) is False
    assert str(out.get("status") or "") == "blocked"
    assert str(out.get("reason") or "") == "compare_summary_not_ready"


def test_evaluate_registry_write_gate_blocks_compare_not_ready_even_when_promotion_already_stopped() -> None:
    out = _evaluate_registry_write_gate(
        promotion_decision={"promoted": False, "reason": "challenger_compare_summary_not_ready"},
        challenger_summary={"status": "degraded"},
    )

    assert bool(out.get("allowed")) is False
    assert str(out.get("reason") or "") == "compare_summary_not_ready"


def test_apply_training_release_gate_keeps_normal_formal_training_unchanged() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={"decision": "promote", "promoted": True, "reason": "challenger_outperforms_incumbent"},
        challenger_summary={
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.08,
            "recent_profitability_after_fee": 0.06,
            "max_drawdown_mean": -0.10,
            "risk_adjusted_return_mean": 0.40,
            "win_rate_mean": 0.55,
            "turnover_cost_ratio": 0.001,
        },
        incumbent_candidate=None,
        compare_cfg={},
        training_release_lane="",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    assert str(decision.get("decision") or "") == "promote_initial_incumbent"
    assert bool(decision.get("promoted")) is True
    assert str(decision.get("reason") or "") == "unified_release_gate_passed"
    assert str(decision.get("release_gate_mode") or "") == "unified_champion_replace_gate_v1"
    assert bool(decision.get("release_gate_passed")) is True
    assert bool(decision.get("legacy_compare_promoted")) is True


def test_apply_training_release_gate_blocks_formal_candidate_when_score_delta_too_small() -> None:
    decision = _apply_training_release_gate(
        promotion_decision={
            "decision": "promote",
            "promoted": True,
            "reason": "challenger_outperforms_incumbent",
            "decision_reasons": ["challenger_outperforms_incumbent"],
        },
        challenger_summary={
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.10,
            "recent_profitability_after_fee": 0.031,
            "max_drawdown_mean": -0.10,
            "risk_adjusted_return_mean": 0.40,
            "win_rate_mean": 0.55,
            "turnover_cost_ratio": 0.0020,
        },
        incumbent_candidate={
            "artifact_id": "artifact_old",
            "summary": {
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.09,
                "recent_profitability_after_fee": 0.030,
                "max_drawdown_mean": -0.10,
                "risk_adjusted_return_mean": 0.40,
                "win_rate_mean": 0.55,
                "turnover_cost_ratio": 0.0020,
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
    assert str(decision.get("reason") or "") == "release_gate_score_below_threshold"
    assert str(decision.get("release_gate_mode") or "") == "unified_champion_replace_gate_v1"
    assert bool(decision.get("release_gate_hard_passed")) is True
    assert bool(decision.get("release_gate_passed")) is False
    assert str(decision.get("release_gate_decision_reason") or "") == "release_gate_score_below_threshold"
    assert float(decision.get("release_gate_total_score") or 0.0) >= 60.0
    assert float(decision.get("release_gate_score_delta") or 0.0) < 2.0
    assert bool(decision.get("legacy_compare_promoted")) is True


def test_build_post_eval_gate_and_compare_payloads_includes_recent_horizon_fields() -> None:
    (
        quality_passed,
        quality_reasons,
        quality_gate_payload,
        evidence_gate,
        member_snapshot_fallback_used,
        member_snapshot_earliest_anchor_used,
        challenger_compare_summary,
        challenger_compare_score,
    ) = _build_post_eval_gate_and_compare_payloads(
        eval_metrics={
            "profitability_mean": 0.11,
            "profitability_after_fee": 0.08,
            "risk_adjusted_return_mean": 0.40,
            "max_drawdown_mean": -0.10,
            "win_rate_mean": 0.55,
            "trade_win_rate_mean": 0.52,
            "cost_diagnostics": {
                "status": "ready",
                "estimated_fees_ratio_of_notional": {"realistic_with_min_commission": 0.001},
            },
            "action_diagnostics": {"status": "ready"},
        },
        recent_eval_metrics={
            "profitability_mean": 0.05,
            "profitability_after_fee": 0.03,
            "risk_adjusted_return_mean": 0.28,
            "max_drawdown_mean": -0.06,
            "win_rate_mean": 0.57,
            "trade_win_rate_mean": 0.53,
            "cost_diagnostics": {
                "status": "ready",
                "estimated_fees_ratio_of_notional": {"realistic_with_min_commission": 0.001},
            },
            "action_diagnostics": {"status": "ready"},
        },
        meta={},
        compare_cfg={
            "weights": {
                "profitability": 0.45,
                "risk_adjusted_return": 0.25,
                "max_drawdown": 0.15,
                "win_rate": 0.10,
                "trade_win_rate": 0.0,
                "turnover_cost": 0.05,
            },
            "min_improvement_threshold": 0.006,
            "max_drawdown_degrade_tolerance": 0.03,
            "turnover_cost_degrade_tolerance": 0.003,
        },
        min_profitability=0.001,
        min_win_rate=0.01,
        curriculum_plan={
            "long_cycle_window_days": 730,
            "current_market_window_days": 120,
        },
    )

    assert quality_passed is True
    assert quality_reasons == []
    assert bool(quality_gate_payload.get("passed")) is True
    assert bool(evidence_gate.get("passed")) is True
    assert member_snapshot_fallback_used is False
    assert member_snapshot_earliest_anchor_used is False
    assert challenger_compare_score > 0.0
    assert challenger_compare_summary["profitability_after_fee"] == pytest.approx(0.08)
    assert challenger_compare_summary["recent_profitability_after_fee"] == pytest.approx(0.03)
    assert challenger_compare_summary["recent_profitability_after_fee_source"] == "eval_metrics.profitability_after_fee"
    assert challenger_compare_summary["long_horizon_window_days"] == 730
    assert challenger_compare_summary["recent_horizon_window_days"] == 120
    assert challenger_compare_summary["recent_compare_status"] == "ready"


def test_should_replace_bootstrap_incumbent_prefers_higher_compare_score() -> None:
    assert (
        _should_replace_bootstrap_incumbent(
            existing_bootstrap_candidate={
                "signature": {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
                "compare_score": 0.30,
            },
            required_signature={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
            challenger_compare_score=0.28,
        )
        is False
    )
    assert (
        _should_replace_bootstrap_incumbent(
            existing_bootstrap_candidate={
                "signature": {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
                "compare_score": 0.30,
            },
            required_signature={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
            challenger_compare_score=0.31,
        )
        is True
    )


def test_training_repeat_plan_builds_mode_specific_seed_offsets() -> None:
    plan = _build_training_repeat_plan(
        trader_type="stable",
        mode="formal",
        base_seed=42,
        metadata={
            "formal_repeat_runs": 2,
            "formal_repeat_selection_mode": "same_pool",
            "smoke_repeat_runs": 1,
            "repeat_seed_stride": 3,
            "schedule_goal_summary": "补最小重复训练证据",
        },
        repeat_group_id="batchA:stable:formal",
    )

    assert len(plan) == 2
    assert int(plan[0].get("seed") or 0) == 42
    assert int(plan[1].get("seed") or 0) == 45
    first_meta = plan[0].get("extra_metadata") if isinstance(plan[0].get("extra_metadata"), dict) else {}
    second_meta = plan[1].get("extra_metadata") if isinstance(plan[1].get("extra_metadata"), dict) else {}
    assert int(first_meta.get("repeat_index") or 0) == 1
    assert int(second_meta.get("repeat_index") or 0) == 2
    assert str(first_meta.get("schedule_execution_context") or "") == "formal_repeat_1_of_2"
    assert str(second_meta.get("schedule_execution_context") or "") == "formal_repeat_2_of_2"
    assert str(plan[0].get("repeat_selection_mode") or "") == "new_pool"
    assert str(plan[1].get("repeat_selection_mode") or "") == "same_pool"
    assert "训练安排=formal×2轮" in str(first_meta.get("training_schedule_arrangement_summary") or "")
    assert "目标=补最小重复训练证据" in str(first_meta.get("training_schedule_arrangement_summary") or "")


def test_training_repeat_summary_counts_quality_and_promotion() -> None:
    plan = _build_training_repeat_plan(
        trader_type="explorer",
        mode="formal",
        base_seed=7,
        metadata={"formal_repeat_runs": 2, "repeat_seed_stride": 2},
        repeat_group_id="batchB:explorer:formal",
    )
    summary = _summarize_training_repeat_results(
        repeat_plan=plan,
        repeat_results=[
            {
                "repeat_index": 1,
                "repeat_selection_mode": "new_pool",
                "result": {
                    "success": True,
                    "run_id": "run_a",
                    "evidence_gate": {"passed": True},
                    "metrics": {"compare": {"challenger_summary": {"quality_gate_passed": True}}},
                    "promotion_decision": {"decision": "promote"},
                },
            },
            {
                "repeat_index": 2,
                "repeat_selection_mode": "same_pool",
                "result": {
                    "success": True,
                    "run_id": "run_b",
                    "evidence_gate": {"passed": False},
                    "metrics": {"compare": {"challenger_summary": {"quality_gate_passed": False}}},
                    "promotion_decision": {"decision": "keep_incumbent"},
                },
            },
        ],
    )

    assert int(summary.get("repeat_runs_planned") or 0) == 2
    assert int(summary.get("repeat_runs_completed") or 0) == 2
    assert int(summary.get("successful_runs") or 0) == 2
    assert int(summary.get("quality_gate_passed_runs") or 0) == 1
    assert int(summary.get("evidence_gate_passed_runs") or 0) == 1
    assert int(summary.get("promoted_runs") or 0) == 1
    assert str(summary.get("primary_run_id") or "") == "run_a"
    assert str(summary.get("latest_run_id") or "") == "run_b"
    assert str(summary.get("latest_repeat_selection_mode") or "") == "same_pool"
    assert str(summary.get("primary_repeat_selection_mode") or "") == "new_pool"


def test_build_curriculum_window_plan_and_clip_symbol_map(tmp_path: Path) -> None:
    plan = _build_curriculum_window_plan(
        meta={
            "recent_adaptation_window_days": 40,
            "current_market_window_days": 20,
        },
        window_days=120,
        min_rows_required=10,
    )
    assert int(plan.get("long_cycle_window_days") or 0) == 120
    assert int(plan.get("recent_adaptation_window_days") or 0) == 40
    assert int(plan.get("current_market_window_days") or 0) == 20

    dates = pd.date_range("2025-01-01", periods=100, freq="D")
    df = pd.DataFrame({"close": list(range(100))}, index=dates)
    clipped_map, stats = _clip_symbol_map_to_recent_window(
        {"000001.SZ": df},
        keep_days=20,
        min_rows_required=10,
    )
    assert int(stats.get("symbols") or 0) == 1
    assert int(stats.get("rows_before") or 0) == 100
    assert int(stats.get("rows_after") or 0) == 20
    assert len(clipped_map["000001.SZ"]) == 20


def test_select_algo_supports_minimal_algo_overrides() -> None:
    meta0: dict[str, object] = {}
    algo_cls, algo_cfg = _select_algo('stable', meta=meta0)
    assert algo_cls.__name__ == 'PPO'
    assert abs(float(algo_cfg['gamma']) - 0.99) < 1e-9
    assert abs(float(algo_cfg['ent_coef']) - 0.005) < 1e-9
    contract0 = meta0.get("algo_override_contract") if isinstance(meta0.get("algo_override_contract"), dict) else {}
    assert str(contract0.get("status") or "") == "no_overrides"


def test_filter_symbols_for_local_d1_features_excludes_symbols_missing_cyq(tmp_path: Path) -> None:
    raw_root = tmp_path / "trad_data" / "unified" / "raw"
    (raw_root / "stock" / "cyq_perf" / "symbol").mkdir(parents=True, exist_ok=True)
    (raw_root / "stock" / "cyq_perf" / "symbol" / "000001.SZ_cyq_perf.csv").write_text(
        "trade_date,ts_code,winner_rate,cost_15pct,cost_50pct,cost_85pct\n20260228,000001.SZ,0.5,9,10,11\n",
        encoding="utf-8",
    )

    ready, diag = _filter_symbols_for_local_d1_features(
        symbols=["000001.SZ", "000002.SZ", "000001.SZ"],
        raw_root=raw_root,
        enable_cyq_features=True,
        label="universe",
    )

    assert ready == ["000001.SZ"]
    assert int(diag.get("input_count") or 0) == 2
    assert int(diag.get("output_count") or 0) == 1
    assert int(diag.get("removed_missing_cyq_count") or 0) == 1
    assert list(diag.get("removed_missing_cyq_sample") or []) == ["000002.SZ"]


def test_restrict_symbols_to_formal_universe_keeps_only_stock_pool_symbols() -> None:
    out, diag = _restrict_symbols_to_formal_universe(
        symbols=["000001.SZ", "000002.SZ", "000003.SZ", "000001.SZ"],
        allowed_symbols=["000001.SZ", "000003.SZ"],
        label="universe_formal_stock_pool",
    )

    assert out == ["000001.SZ", "000003.SZ"]
    assert int(diag.get("input_count") or 0) == 3
    assert int(diag.get("allowed_count") or 0) == 2
    assert int(diag.get("output_count") or 0) == 2
    assert int(diag.get("removed_count") or 0) == 1
    assert list(diag.get("removed_sample") or []) == ["000002.SZ"]


def test_resolve_observation_profile_defaults_to_frozen_d1_profile() -> None:
    out = _resolve_observation_profile({})

    assert str(out.get("observation_profile") or "") == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert str(out.get("observation_schema_version") or "") == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert str(out.get("selector_source") or "") == "observation_profile"
    assert str(out.get("profile_alias_status") or "") == "exact"
    assert str(out.get("effective_profile") or "") == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert str(out.get("status") or "") == "exact"
    assert dict(out.get("expected_switches") or {}) == {
        "enable_fundamental": False,
        "enable_sector_features": True,
        "enable_sector_weak_moneyflow_features": False,
        "enable_sector_raw_facts": False,
        "enable_cyq_features": True,
        "enable_market_env_features": True,
        "enable_market_env_probe_features": False,
        "enable_market_env_raw_facts": True,
        "enable_market_env_raw_breadth": False,
        "enable_stock_behavior_features": True,
    }
    assert dict(out.get("requested_switches") or {}) == {
        "enable_fundamental": False,
        "enable_sector_features": True,
        "enable_sector_weak_moneyflow_features": False,
        "enable_sector_raw_facts": False,
        "enable_cyq_features": True,
        "enable_market_env_features": True,
        "enable_market_env_probe_features": False,
        "enable_market_env_raw_facts": True,
        "enable_market_env_raw_breadth": False,
        "enable_stock_behavior_features": True,
    }


def test_assert_env_matches_observation_contract_rejects_feature_count_mismatch() -> None:
    import numpy as np
    from gymnasium import spaces

    class _StubEnv:
        def __init__(self) -> None:
            self.observation_space = spaces.Box(low=-np.inf, high=np.inf, shape=(32,), dtype=np.float32)

    with pytest.raises(RuntimeError, match="observation_contract_env_mismatch"):
        _assert_env_matches_observation_contract(
            stage="stage1_train_env",
            observation_contract={"feature_count": 37},
            env=_StubEnv(),
        )


def test_assert_observation_vector_matches_contract_rejects_feature_count_mismatch() -> None:
    import numpy as np

    with pytest.raises(RuntimeError, match="observation_contract_vector_mismatch"):
        _assert_observation_vector_matches_contract(
            stage="learning_fields_shadow:000001.SZ",
            observation_contract={"feature_count": 37},
            observation=np.zeros(32, dtype=np.float32),
            source="shadow_observation_builder",
        )


def test_resolve_observation_profile_marks_explicit_flag_override() -> None:
    out = _resolve_observation_profile(
        {
            "observation_profile": "d1_observation_v1",
            "enable_fundamental": True,
        }
    )

    assert str(out.get("observation_profile") or "") == "d1_observation_v1"
    assert str(out.get("observation_schema_version") or "") == "d1_observation_v1"
    assert str(out.get("effective_profile") or "") == "custom_from_d1_observation_v1"
    assert str(out.get("status") or "") == "explicit_flag_override"
    assert list(out.get("explicit_override_keys") or []) == ["enable_fundamental"]
    assert dict(out.get("requested_switches") or {}) == {
        "enable_fundamental": True,
        "enable_sector_features": True,
        "enable_sector_weak_moneyflow_features": False,
        "enable_sector_raw_facts": False,
        "enable_cyq_features": True,
        "enable_market_env_features": False,
        "enable_market_env_probe_features": False,
        "enable_market_env_raw_facts": False,
        "enable_market_env_raw_breadth": False,
        "enable_stock_behavior_features": False,
    }


def test_resolve_observation_profile_ignores_external_weak_moneyflow_override() -> None:
    out = _resolve_observation_profile(
        {
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
            "enable_sector_weak_moneyflow_features": True,
        }
    )

    assert str(out.get("observation_profile") or "") == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert str(out.get("observation_schema_version") or "") == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert str(out.get("effective_profile") or "") == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert str(out.get("status") or "") == "exact"
    assert list(out.get("explicit_override_keys") or []) == []
    assert list(out.get("ignored_compat_only_keys") or []) == ["enable_sector_weak_moneyflow_features"]
    assert dict(out.get("requested_switches") or {}) == {
        "enable_fundamental": False,
        "enable_sector_features": True,
        "enable_sector_weak_moneyflow_features": False,
        "enable_sector_raw_facts": False,
        "enable_cyq_features": True,
        "enable_market_env_features": True,
        "enable_market_env_probe_features": False,
        "enable_market_env_raw_facts": True,
        "enable_market_env_raw_breadth": False,
        "enable_stock_behavior_features": True,
    }


def test_resolve_observation_profile_supports_raw_env_facts_candidate() -> None:
    from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS

    out = _resolve_observation_profile(
        {
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS,
        }
    )

    assert str(out.get("observation_profile") or "") == RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS
    assert str(out.get("observation_schema_version") or "") == RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS
    assert str(out.get("effective_profile") or "") == RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS
    assert str(out.get("status") or "") == "exact"
    assert dict(out.get("requested_switches") or {})["enable_market_env_raw_facts"] is True


def test_resolve_observation_profile_supports_raw_env_facts_breadth_candidate() -> None:
    from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH

    out = _resolve_observation_profile(
        {
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH,
        }
    )

    assert str(out.get("observation_profile") or "") == RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH
    assert str(out.get("observation_schema_version") or "") == RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH
    assert str(out.get("effective_profile") or "") == RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH
    assert str(out.get("status") or "") == "exact"
    assert dict(out.get("requested_switches") or {})["enable_market_env_raw_facts"] is True
    assert dict(out.get("requested_switches") or {})["enable_market_env_raw_breadth"] is True


def test_resolve_observation_profile_prefers_schema_version_over_profile() -> None:
    out = _resolve_observation_profile(
        {
            "observation_schema_version": "d1_observation_v1",
            "observation_profile": "",
        }
    )

    assert str(out.get("observation_profile") or "") == "d1_observation_v1"
    assert str(out.get("observation_schema_version") or "") == "d1_observation_v1"
    assert str(out.get("selector_source") or "") == "observation_schema_version"
    assert str(out.get("profile_alias_status") or "") == "profile_alias_filled_from_schema"
