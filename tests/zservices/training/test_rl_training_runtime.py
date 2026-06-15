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
from zservices.training.rl_training_runtime_metadata import _apply_completed_manifest_metadata
from zservices.training.rl_training_runtime_observation import _normalize_env_family_id
from zservices.training.rl_training_runtime_promotion import (
    _apply_training_release_gate as _apply_training_release_gate_impl,
    _build_model_gate_metric_breakdown as _build_model_gate_metric_breakdown_impl,
    _evaluate_promotion_decision as _evaluate_promotion_decision_impl,
    _resolve_compare_profitability_metric,
    _resolve_gate_rolling_20d_profitability_after_fee,
    _resolve_gate_rolling_20d_profitability_after_fee_mean,
    _resolve_model_gate_profile,
    _resolve_recent_profitability_metric,
    _resolve_window_eval_summary,
)


def _ensure_gate_rolling_20d(summary: dict[str, Any] | None) -> dict[str, Any]:
    out = dict(summary or {})
    rolling_p50 = out.get("rolling_20d_profitability_after_fee_p50")
    rolling_ready = isinstance(rolling_p50, (int, float))
    rolling_mean_payload = (
        out.get("rolling_20d_profitability_after_fee")
        if isinstance(out.get("rolling_20d_profitability_after_fee"), dict)
        else {}
    )
    rolling_mean = rolling_mean_payload.get("mean") if isinstance(rolling_mean_payload, dict) else None
    if not rolling_ready:
        if isinstance(rolling_mean, (int, float)):
            out["rolling_20d_profitability_after_fee_p50"] = float(rolling_mean)
        else:
            trader_windows = out.get("trader_window_eval_summaries")
            window_20d = trader_windows.get("window_20d") if isinstance(trader_windows, dict) else {}
            window_20d_profitability = (
                window_20d.get("profitability_after_fee") if isinstance(window_20d, dict) else None
            )
            if not isinstance(window_20d_profitability, (int, float)):
                window_20d_profitability = out.get("profitability_after_fee")
            if isinstance(window_20d_profitability, (int, float)):
                value = float(window_20d_profitability)
                out["rolling_20d_profitability_after_fee_p50"] = value
                out["rolling_20d_profitability_after_fee"] = {"mean": value}
    trader_windows = out.get("trader_window_eval_summaries")
    if isinstance(trader_windows, dict) and not isinstance(out.get("trader_window_band_eval_summaries"), dict):
        band_summaries: dict[str, dict[str, Any]] = {}
        risk_source = trader_windows.get("window_20d") if isinstance(trader_windows.get("window_20d"), dict) else {}
        risk_metric_keys = (
            "max_drawdown_mean",
            "risk_adjusted_return_mean",
            "win_rate_mean",
            "trade_win_rate_mean",
            "turnover_cost_ratio",
        )
        band_sources = {
            "band_5d": (("window_5d", "window_10d"), 5),
            "band_10d": (("window_10d", "window_20d"), 10),
            "band_20d": (("window_20d", "window_60d"), 20),
            "band_60d": (("window_60d",), 60),
        }
        for band_key, (window_keys, window_days) in band_sources.items():
            window_summary: Any = None
            for window_key in window_keys:
                candidate = trader_windows.get(window_key)
                if isinstance(candidate, dict):
                    window_summary = candidate
                    break
            if not isinstance(window_summary, dict):
                continue
            band_summary = dict(window_summary)
            band_summary.setdefault("window_days", int(window_days))
            for metric_key in risk_metric_keys:
                if isinstance(band_summary.get(metric_key), (int, float)):
                    continue
                if isinstance(risk_source, dict) and isinstance(risk_source.get(metric_key), (int, float)):
                    band_summary[metric_key] = float(risk_source[metric_key])
                elif isinstance(out.get(metric_key), (int, float)):
                    band_summary[metric_key] = float(out[metric_key])
            band_summaries[band_key] = band_summary
        if band_summaries:
            out["trader_window_band_eval_summaries"] = band_summaries
    return out


def _apply_training_release_gate(**kwargs: Any) -> dict[str, Any]:
    # Unit fixtures here use compact legacy window summaries; normalize them so
    # production gate code remains strict about current artifact fields.
    challenger_summary = _ensure_gate_rolling_20d(kwargs.get("challenger_summary"))
    incumbent_candidate = kwargs.get("incumbent_candidate")
    if isinstance(incumbent_candidate, dict):
        incumbent_candidate = dict(incumbent_candidate)
        incumbent_summary = incumbent_candidate.get("summary")
        incumbent_candidate["summary"] = _ensure_gate_rolling_20d(
            incumbent_summary if isinstance(incumbent_summary, dict) else {}
        )
    kwargs["challenger_summary"] = challenger_summary
    kwargs["incumbent_candidate"] = incumbent_candidate
    return _apply_training_release_gate_impl(**kwargs)


def _normalize_incumbent_candidate(candidate: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(candidate, dict):
        return candidate
    out = dict(candidate)
    incumbent_summary = out.get("summary")
    out["summary"] = _ensure_gate_rolling_20d(incumbent_summary if isinstance(incumbent_summary, dict) else {})
    return out


def _build_model_gate_metric_breakdown(**kwargs: Any) -> tuple[dict[str, Any], float, float, dict[str, Any]]:
    kwargs["challenger_summary"] = _ensure_gate_rolling_20d(kwargs.get("challenger_summary"))
    incumbent_summary = kwargs.get("incumbent_summary")
    kwargs["incumbent_summary"] = _ensure_gate_rolling_20d(
        incumbent_summary if isinstance(incumbent_summary, dict) else {}
    )
    return _build_model_gate_metric_breakdown_impl(**kwargs)


def _evaluate_promotion_decision(**kwargs: Any) -> dict[str, Any]:
    kwargs["challenger_summary"] = _ensure_gate_rolling_20d(kwargs.get("challenger_summary"))
    kwargs["incumbent_candidate"] = _normalize_incumbent_candidate(kwargs.get("incumbent_candidate"))
    return _evaluate_promotion_decision_impl(**kwargs)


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


def test_resolve_vector_env_runtime_config_blocks_subproc_when_fundamental_enabled() -> None:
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

    assert cfg["enabled_effective"] is False
    assert cfg["backend_effective"] == "disabled"
    assert cfg["fallback_reason"] == "subproc_backend_incompatible_with_fundamental_phase_a"
    assert cfg["compatibility_status"] == "blocked_subproc_fundamental_incompatible_phase_a"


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


def test_build_eval_compare_summary_keeps_ready_when_no_trade_eval_has_zero_costs() -> None:
    out = _build_eval_compare_summary(
        eval_metrics={
            "profitability_mean": 0.0,
            "risk_adjusted_return_mean": 0.0,
            "max_drawdown_mean": 0.0,
            "win_rate_mean": 0.0,
            "trade_win_rate_mean": 0.0,
            "cost_diagnostics": {
                "status": "ready",
                "executed": {
                    "notional_total": 0.0,
                },
                "estimated_fees_abs": {
                    "realistic_with_min_commission": 0.0,
                },
            },
            "action_diagnostics": {"status": "ready"},
        },
        quality_passed=False,
        evidence_gate={"passed": True},
    )

    assert str(out.get("status") or "") == "ready"
    assert out["turnover_cost_ratio"] == pytest.approx(0.0)
    assert str(out.get("turnover_cost_ratio_source") or "") == "zero_notional_no_trade_cost_diagnostics"
    assert "turnover_cost_ratio_missing_from_cost_diagnostics" not in list(out.get("errors") or [])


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


def test_compute_compare_score_prefers_rolling_20d_profitability_after_fee_when_available() -> None:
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
            "rolling_20d_profitability_after_fee_p50": 0.07,
            "rolling_20d_profitability_after_fee": {"mean": 0.08},
        },
        weights,
    )

    assert score == pytest.approx(0.07)


def test_rl_promotion_profitability_metrics_do_not_degrade_to_profitability_mean() -> None:
    summary = {
        "profitability_mean": 0.40,
        "rolling_20d_profitability_after_fee_p50": 0.30,
        "trader_window_eval_summaries": {
            "window_20d": {"profitability_mean": 0.25},
        },
    }

    compare_value, compare_source = _resolve_compare_profitability_metric(summary)
    recent_value, recent_source = _resolve_recent_profitability_metric(summary)
    rolling_mean, rolling_mean_source = _resolve_gate_rolling_20d_profitability_after_fee_mean(summary)
    window_value, window_source, _payload = _resolve_window_eval_summary(summary, "window_20d")

    assert compare_value == 0.0
    assert compare_source == "profitability_after_fee_missing"
    assert recent_value == 0.0
    assert recent_source == "recent_profitability_after_fee_missing"
    assert rolling_mean is None
    assert rolling_mean_source == "rolling_20d_profitability_after_fee_mean_missing"
    assert window_value is None
    assert window_source == "window_20d_missing"


def test_evaluate_promotion_decision_records_profitability_metric_used() -> None:
    decision = _evaluate_promotion_decision(
        challenger_artifact_id="artifact_new",
        challenger_summary={
            "trader_type": "stable",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_mean": 0.02,
            "profitability_after_fee": 0.18,
            "rolling_20d_profitability_after_fee_p50": 0.28,
            "rolling_20d_profitability_after_fee": {"mean": 0.30},
            "risk_adjusted_return_mean": 1.05,
            "max_drawdown_mean": -0.08,
            "win_rate_mean": 0.60,
            "trade_win_rate_mean": 0.56,
            "turnover_cost_ratio": 0.001,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.18},
                "window_20d": {
                    "profitability_after_fee": 0.28,
                    "max_drawdown_mean": -0.08,
                    "risk_adjusted_return_mean": 1.05,
                    "win_rate_mean": 0.60,
                    "turnover_cost_ratio": 0.001,
                },
                "window_60d": {"profitability_after_fee": 0.18},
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
                "profitability_mean": 0.09,
                "profitability_after_fee": 0.01,
                "rolling_20d_profitability_after_fee_p50": 0.01,
                "rolling_20d_profitability_after_fee": {"mean": 0.01},
                "risk_adjusted_return_mean": 0.72,
                "max_drawdown_mean": -0.09,
                "win_rate_mean": 0.55,
                "trade_win_rate_mean": 0.52,
                "turnover_cost_ratio": 0.001,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.01},
                    "window_20d": {
                        "profitability_after_fee": 0.01,
                        "max_drawdown_mean": -0.09,
                        "risk_adjusted_return_mean": 0.72,
                        "win_rate_mean": 0.55,
                        "turnover_cost_ratio": 0.001,
                    },
                    "window_60d": {"profitability_after_fee": 0.01},
                },
                "offline_eval_window_average_return_20d": 0.01,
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
        release_gate_version="rl_model_gate_v1",
    )

    assert bool(decision["promoted"]) is True
    assert str(decision.get("challenger_profitability_metric_used") or "") == "rolling_20d_profitability_after_fee_p50"
    assert str(decision.get("incumbent_profitability_metric_used") or "") == "rolling_20d_profitability_after_fee_p50"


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
    assert str(decision.get("release_gate_mode") or "") == "unified_champion_replace_gate_v1_stable"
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
    assert str(decision.get("reason") or "") == "release_gate_score_below_threshold"
    assert str(decision.get("release_gate_mode") or "") == "unified_champion_replace_gate_v1"
    assert bool(decision.get("release_gate_hard_passed")) is True
    assert bool(decision.get("release_gate_passed")) is False
    assert str(decision.get("release_gate_decision_reason") or "") == "release_gate_score_below_threshold"
    assert float(decision.get("release_gate_total_score") or 0.0) >= 60.0
    assert float(decision.get("release_gate_score_delta") or 0.0) < 2.0
    assert bool(decision.get("legacy_compare_promoted")) is True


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
    assert str(decision.get("release_gate_mode") or "") == "unified_champion_replace_gate_v1_stable"
    metric_breakdown = decision.get("release_gate_metric_breakdown") or {}
    thresholds = metric_breakdown.get("thresholds") or {}
    gate_profile = metric_breakdown.get("gate_profile") or {}
    assert thresholds["challenger_total_score_min"] == pytest.approx(60.0)
    assert thresholds["score_delta_min"] == pytest.approx(2.0)
    assert gate_profile["mode"] == "unified_champion_replace_gate_v1_stable"
    assert gate_profile["score_weights"]["long_horizon_profitability_after_fee"] == pytest.approx(60.0)
    assert gate_profile["score_weights"]["recent_horizon_profitability_after_fee"] == pytest.approx(10.0)
    assert float(decision.get("release_gate_score_delta") or 0.0) > 2.0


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
        profile = _resolve_model_gate_profile(
            challenger_summary={"trader_type": trader_type},
            release_gate_version="unified_champion_replace_gate_v1",
        )
        assert str(profile.get("profile_id") or "") == profile_id
        assert str(profile.get("trader_type") or "") == trader_type
        assert str(profile.get("version") or "") == "rl_model_gate_v2"
        window_keys = profile.get("window_metric_keys") or {}
        assert window_keys.get("primary") == primary_key
        assert window_keys.get("secondary") == secondary_key
        assert window_keys.get("tertiary") == tertiary_key
        score_weights = profile.get("score_weights") or {}
        assert score_weights["primary_window_profitability_after_fee"] == pytest.approx(0.0)
        assert score_weights["secondary_window_profitability_after_fee"] == pytest.approx(0.0)
        assert score_weights["tertiary_window_profitability_after_fee"] == pytest.approx(0.0)
        assert score_weights["long_horizon_profitability_after_fee"] > 0.0
        assert score_weights["recent_horizon_profitability_after_fee"] > 0.0
        assert bool(profile.get("style_windows_advisory_only")) is True
        thresholds = profile.get("thresholds") or {}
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
    assert bool(decision.get("release_gate_passed")) is False
    assert bool(decision.get("promoted")) is True
    assert str(decision.get("decision") or "") == "promote"
    assert str(decision.get("reason") or "") == "model_gate_passed"
    assert str(decision.get("model_gate_reason") or "") == "model_gate_passed"
    assert str(decision.get("release_gate_decision_reason") or "") == "release_gate_score_below_threshold"
    assert str(decision.get("model_gate_profile_id") or "") == "opportunistic_model_gate_v1"
    assert str(decision.get("business_advisory_level") or "") == "none"


def test_apply_training_release_gate_v1_keeps_recent_profitability_hard_floor() -> None:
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


def test_apply_training_release_gate_v2_no_longer_hard_blocks_when_only_root_profitability_after_fee_delta_is_negative() -> None:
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

    assert bool(decision.get("model_gate_passed")) is True
    assert str(decision.get("model_gate_reason") or "") == "model_gate_passed"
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
            "rolling_20d_profitability_after_fee": {"mean": 0.11},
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
                "rolling_20d_profitability_after_fee": {"mean": 0.09},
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


def test_build_model_gate_metric_breakdown_v2_uses_rolling20_as_primary_profitability_anchor() -> None:
    breakdown, challenger_total, incumbent_total, gate_profile = _build_model_gate_metric_breakdown(
        challenger_summary={
            "trader_type": "trend",
            "rolling_20d_profitability_after_fee_p50": 0.028,
            "rolling_20d_profitability_after_fee": {"mean": 0.024},
            "profitability_after_fee": 0.45,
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
            "rolling_20d_profitability_after_fee_p50": 0.020,
            "rolling_20d_profitability_after_fee": {"mean": 0.018},
            "profitability_after_fee": 0.40,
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
    assert str(long_score.get("challenger_source") or "") == "rolling_20d_profitability_after_fee_p50"
    assert str(recent_score.get("challenger_source") or "") == "rolling_20d_profitability_after_fee.mean"
    assert float(long_score["challenger_score"]) > float(long_score["incumbent_score"])
    assert float(recent_score["challenger_score"]) > float(recent_score["incumbent_score"])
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
                "profitability_after_fee": 0.31,
                "recent_profitability_after_fee": 0.03,
                "max_drawdown_mean": -0.11,
                "risk_adjusted_return_mean": 0.60,
                "win_rate_mean": 0.55,
                "turnover_cost_ratio": 0.0015,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.08},
                    "window_20d": {
                        "profitability_after_fee": 0.10,
                        "max_drawdown_mean": -0.08,
                        "risk_adjusted_return_mean": 0.60,
                        "win_rate_mean": 0.55,
                        "turnover_cost_ratio": 0.0015,
                    },
                    "window_60d": {"profitability_after_fee": 0.11},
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
    assert str(decision.get("model_gate_reason") or "") == "max_drawdown_compensation_requirements_not_met"
    max_drawdown_gate = ((decision.get("model_gate_metric_breakdown") or {}).get("max_drawdown_gate") or {})
    observed = max_drawdown_gate.get("observed") or {}
    requirements = max_drawdown_gate.get("requirements") or {}
    assert float(max_drawdown_gate.get("degradation") or 0.0) == pytest.approx(0.07)
    assert float(observed.get("support_profitability_delta") or 0.0) == pytest.approx(0.07)
    assert float(observed.get("profit_per_drawdown") or 0.0) == pytest.approx(1.0)
    assert float(requirements.get("required_profit_per_drawdown") or 0.0) == pytest.approx(1.4)


def test_apply_training_release_gate_v2_trend_drawdown_compensation_can_pass_even_when_score_gate_blocks() -> None:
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
            "profitability_after_fee": 0.44,
            "recent_profitability_after_fee": 0.07,
            "max_drawdown_mean": -0.14,
            "risk_adjusted_return_mean": 0.92,
            "win_rate_mean": 0.57,
            "turnover_cost_ratio": 0.0014,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.19},
                "window_20d": {
                    "profitability_after_fee": 0.22,
                    "max_drawdown_mean": -0.12,
                    "risk_adjusted_return_mean": 0.92,
                    "win_rate_mean": 0.57,
                    "turnover_cost_ratio": 0.0014,
                },
                "window_60d": {"profitability_after_fee": 0.31},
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

    assert bool(decision.get("model_gate_passed")) is True
    assert str(decision.get("model_gate_reason") or "") == "model_gate_passed"
    max_drawdown_gate = ((decision.get("model_gate_metric_breakdown") or {}).get("max_drawdown_gate") or {})
    assert bool(max_drawdown_gate.get("passed")) is True
    assert bool(max_drawdown_gate.get("compensation_requirements_passed")) is True
    observed = max_drawdown_gate.get("observed") or {}
    requirements = max_drawdown_gate.get("requirements") or {}
    assert float(max_drawdown_gate.get("degradation") or 0.0) == pytest.approx(0.05)
    assert float(observed.get("support_profitability_delta") or 0.0) == pytest.approx(0.14)
    assert float(observed.get("profit_per_drawdown") or 0.0) == pytest.approx(2.8)
    assert float(requirements.get("required_profit_per_drawdown") or 0.0) == pytest.approx(1.8)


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
            "rolling_20d_profitability_after_fee": {"mean": 0.15},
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
                "rolling_20d_profitability_after_fee": {"mean": 0.11},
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
            "rolling_20d_profitability_after_fee": {"mean": 0.10},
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
                "rolling_20d_profitability_after_fee": {"mean": 0.07},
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


def test_resolve_gate_rolling_20d_profitability_after_fee_ignores_legacy_eq20() -> None:
    value, source = _resolve_gate_rolling_20d_profitability_after_fee(
        {
            "eval_profitability_after_fee_20d_equivalent": 0.018,
            "eval_profitability_after_fee_20d_equivalent_source": "legacy_fallback",
        }
    )

    assert value is None
    assert source == "rolling_20d_profitability_after_fee_missing"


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
        trader_window_eval_metrics={
            "window_10d": {
                "label": "10d",
                "window_days": 10,
                "metrics": {
                    "status": "ready",
                    "profitability_mean": 0.06,
                    "profitability_after_fee": 0.04,
                    "profitability_after_fee_source": "eval_metrics.profitability_after_fee",
                    "risk_adjusted_return_mean": 0.30,
                    "max_drawdown_mean": -0.05,
                    "win_rate_mean": 0.58,
                    "trade_win_rate_mean": 0.54,
                    "turnover_cost_ratio": 0.0011,
                },
            },
            "window_20d": {
                "label": "20d",
                "window_days": 20,
                "metrics": {
                    "status": "ready",
                    "profitability_mean": 0.07,
                    "profitability_after_fee": 0.05,
                    "profitability_after_fee_source": "eval_metrics.profitability_after_fee",
                    "risk_adjusted_return_mean": 0.31,
                    "max_drawdown_mean": -0.07,
                    "win_rate_mean": 0.57,
                    "trade_win_rate_mean": 0.53,
                    "turnover_cost_ratio": 0.0012,
                },
            },
            "window_60d": {
                "label": "60d",
                "window_days": 60,
                "metrics": {
                    "status": "ready",
                    "profitability_mean": 0.09,
                    "profitability_after_fee": 0.06,
                    "profitability_after_fee_source": "eval_metrics.profitability_after_fee",
                    "risk_adjusted_return_mean": 0.35,
                    "max_drawdown_mean": -0.09,
                    "win_rate_mean": 0.56,
                    "trade_win_rate_mean": 0.52,
                    "turnover_cost_ratio": 0.0013,
                },
            },
        },
        trader_window_band_eval_metrics=None,
        trader_type=None,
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
    assert challenger_compare_summary["trader_type"] == ""
    assert challenger_compare_summary["recent_profitability_after_fee"] == pytest.approx(0.03)
    assert challenger_compare_summary["recent_profitability_after_fee_source"] == "eval_metrics.profitability_after_fee"
    assert "eval_profitability_after_fee_20d_equivalent" not in challenger_compare_summary
    assert "eval_profitability_after_fee_20d_equivalent_source" not in challenger_compare_summary
    assert "eval_profitability_after_fee_20d_equivalent_target_trading_days" not in challenger_compare_summary
    assert "eval_profitability_after_fee_20d_equivalent_base_trading_days" not in challenger_compare_summary
    assert "fixed_window_profitability_after_fee_20d" not in challenger_compare_summary
    assert "fixed_window_profitability_after_fee_20d_source" not in challenger_compare_summary
    assert "fixed_window_profitability_after_fee_20d_window_days" not in challenger_compare_summary
    assert challenger_compare_summary["approx_window_profitability_after_fee_20d"] is None
    assert challenger_compare_summary["approx_window_profitability_after_fee_20d_window_min_days"] == 18
    assert challenger_compare_summary["approx_window_profitability_after_fee_20d_window_max_days"] == 22
    assert challenger_compare_summary["rolling_20d_profitability_after_fee"] == {}
    assert challenger_compare_summary["position_holding_days"] == {}
    assert challenger_compare_summary["trader_window_band_eval_summaries"] == {}
    assert "avg_monthly_return_20d" not in challenger_compare_summary
    assert "long_horizon_window_days" not in challenger_compare_summary
    assert challenger_compare_summary["recent_horizon_window_days"] == 120
    assert challenger_compare_summary["recent_compare_status"] == "ready"
    trader_window_summaries = challenger_compare_summary["trader_window_eval_summaries"]
    assert trader_window_summaries["window_10d"]["window_days"] == 10
    assert trader_window_summaries["window_10d"]["profitability_after_fee"] == pytest.approx(0.04)
    assert trader_window_summaries["window_20d"]["profitability_after_fee"] == pytest.approx(0.05)
    assert trader_window_summaries["window_60d"]["risk_adjusted_return_mean"] == pytest.approx(0.35)


def test_build_post_eval_gate_and_compare_payloads_propagates_trader_type_and_window_fee_fallbacks() -> None:
    (
        _quality_passed,
        _quality_reasons,
        _quality_gate_payload,
        _evidence_gate,
        _member_snapshot_fallback_used,
        _member_snapshot_earliest_anchor_used,
        challenger_compare_summary,
        _challenger_compare_score,
    ) = _build_post_eval_gate_and_compare_payloads(
        eval_metrics={
            "profitability_mean": 0.11,
            "profitability_after_fee_estimate": {"realistic_with_min_commission": 0.08},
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
            "profitability_after_fee_estimate": {"realistic_with_min_commission": 0.03},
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
        trader_window_eval_metrics={
            "window_20d": {
                "label": "20d",
                "window_days": 20,
                "metrics": {
                    "status": "ready",
                    "profitability_mean": 0.07,
                    "profitability_after_fee_estimate": {"realistic_with_min_commission": 0.05},
                    "risk_adjusted_return_mean": 0.31,
                    "max_drawdown_mean": -0.07,
                    "win_rate_mean": 0.57,
                    "trade_win_rate_mean": 0.53,
                    "cost_diagnostics": {
                        "status": "ready",
                        "estimated_fees_ratio_of_notional": {"realistic_with_min_commission": 0.0012},
                    },
                },
            },
        },
        trader_window_band_eval_metrics=None,
        trader_type="stable",
        meta={"trader_type": "stable"},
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

    assert challenger_compare_summary["trader_type"] == "stable"
    trader_window_summaries = challenger_compare_summary["trader_window_eval_summaries"]
    assert trader_window_summaries["window_20d"]["profitability_after_fee"] == pytest.approx(0.05)
    assert trader_window_summaries["window_20d"]["profitability_after_fee_source"] == (
        "eval_metrics.profitability_after_fee_estimate.realistic_with_min_commission"
    )
    assert trader_window_summaries["window_20d"]["turnover_cost_ratio"] == pytest.approx(0.0012)
    assert "eval_profitability_after_fee_20d_equivalent" not in challenger_compare_summary
    assert "eval_profitability_after_fee_20d_equivalent_base_trading_days" not in challenger_compare_summary
    assert "fixed_window_profitability_after_fee_20d" not in challenger_compare_summary
    assert "fixed_window_profitability_after_fee_20d_window_days" not in challenger_compare_summary
    assert challenger_compare_summary["rolling_20d_profitability_after_fee"] == {}
    assert challenger_compare_summary["position_holding_days"] == {}
    assert challenger_compare_summary["trader_window_band_eval_summaries"] == {}
    assert "avg_monthly_return_20d" not in challenger_compare_summary


def test_build_post_eval_gate_and_compare_payloads_band_summary_uses_after_fee_and_turnover_fallbacks() -> None:
    (
        _quality_passed,
        _quality_reasons,
        _quality_gate_payload,
        _evidence_gate,
        _member_snapshot_fallback_used,
        _member_snapshot_earliest_anchor_used,
        challenger_compare_summary,
        _challenger_compare_score,
    ) = _build_post_eval_gate_and_compare_payloads(
        eval_metrics={
            "profitability_mean": 0.11,
            "profitability_after_fee_estimate": {"realistic_with_min_commission": 0.08},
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
            "profitability_after_fee_estimate": {"realistic_with_min_commission": 0.03},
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
        trader_window_eval_metrics={
            "window_18d": {
                "label": "18d",
                "window_days": 18,
                "metrics": {
                    "status": "ready",
                    "profitability_mean": 0.06,
                    "profitability_after_fee_estimate": {"realistic_with_min_commission": 0.04},
                    "risk_adjusted_return_mean": 0.30,
                    "max_drawdown_mean": -0.05,
                    "win_rate_mean": 0.58,
                    "trade_win_rate_mean": 0.54,
                    "cost_diagnostics": {
                        "status": "ready",
                        "estimated_fees_ratio_of_notional": {"realistic_with_min_commission": 0.0011},
                    },
                },
            },
            "window_19d": {
                "label": "19d",
                "window_days": 19,
                "metrics": {
                    "status": "ready",
                    "profitability_mean": 0.07,
                    "profitability_after_fee_estimate": {"realistic_with_min_commission": 0.05},
                    "risk_adjusted_return_mean": 0.31,
                    "max_drawdown_mean": -0.06,
                    "win_rate_mean": 0.57,
                    "trade_win_rate_mean": 0.53,
                    "cost_diagnostics": {
                        "status": "ready",
                        "estimated_fees_ratio_of_notional": {"realistic_with_min_commission": 0.0012},
                    },
                },
            },
            "window_20d": {
                "label": "20d",
                "window_days": 20,
                "metrics": {
                    "status": "ready",
                    "profitability_mean": 0.08,
                    "profitability_after_fee_estimate": {"realistic_with_min_commission": 0.06},
                    "risk_adjusted_return_mean": 0.32,
                    "max_drawdown_mean": -0.07,
                    "win_rate_mean": 0.56,
                    "trade_win_rate_mean": 0.52,
                    "cost_diagnostics": {
                        "status": "ready",
                        "estimated_fees_ratio_of_notional": {"realistic_with_min_commission": 0.0013},
                    },
                },
            },
            "window_21d": {
                "label": "21d",
                "window_days": 21,
                "metrics": {
                    "status": "ready",
                    "profitability_mean": 0.09,
                    "profitability_after_fee_estimate": {"realistic_with_min_commission": 0.07},
                    "risk_adjusted_return_mean": 0.33,
                    "max_drawdown_mean": -0.08,
                    "win_rate_mean": 0.55,
                    "trade_win_rate_mean": 0.51,
                    "cost_diagnostics": {
                        "status": "ready",
                        "estimated_fees_ratio_of_notional": {"realistic_with_min_commission": 0.0014},
                    },
                },
            },
            "window_22d": {
                "label": "22d",
                "window_days": 22,
                "metrics": {
                    "status": "ready",
                    "profitability_mean": 0.10,
                    "profitability_after_fee_estimate": {"realistic_with_min_commission": 0.08},
                    "risk_adjusted_return_mean": 0.34,
                    "max_drawdown_mean": -0.09,
                    "win_rate_mean": 0.54,
                    "trade_win_rate_mean": 0.50,
                    "cost_diagnostics": {
                        "status": "ready",
                        "estimated_fees_ratio_of_notional": {"realistic_with_min_commission": 0.0015},
                    },
                },
            },
        },
        trader_window_band_eval_metrics={
            "band_20d": {
                "label": "approx20d",
                "window_days": 20,
                "min_window_days": 18,
                "max_window_days": 22,
                "member_window_days": [18, 19, 20, 21, 22],
                "metrics": {
                    "status": "ready",
                    "profitability_mean": 0.08,
                    "profitability_after_fee_estimate": {"realistic_with_min_commission": 0.06},
                    "risk_adjusted_return_mean": 0.32,
                    "max_drawdown_mean": -0.07,
                    "win_rate_mean": 0.56,
                    "trade_win_rate_mean": 0.52,
                    "cost_diagnostics": {
                        "status": "ready",
                        "estimated_fees_ratio_of_notional": {"realistic_with_min_commission": 0.0013},
                    },
                },
            },
        },
        trader_type="stable",
        meta={"trader_type": "stable"},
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

    band_20d = challenger_compare_summary["trader_window_band_eval_summaries"]["band_20d"]
    assert band_20d["profitability_after_fee"] == pytest.approx(0.06)
    assert band_20d["turnover_cost_ratio"] == pytest.approx(0.0013)
    assert (
        band_20d["profitability_after_fee_source"]
        == "eval_metrics.profitability_after_fee_estimate.realistic_with_min_commission"
    )


def test_build_post_eval_gate_and_compare_payloads_populates_rolling20_and_holding_days_from_episode_metrics() -> None:
    (
        _quality_passed,
        _quality_reasons,
        _quality_gate_payload,
        _evidence_gate,
        _member_snapshot_fallback_used,
        _member_snapshot_earliest_anchor_used,
        challenger_compare_summary,
        _challenger_compare_score,
    ) = _build_post_eval_gate_and_compare_payloads(
        eval_metrics={
            "profitability_mean": 0.10,
            "profitability_after_fee_estimate": {"realistic_with_min_commission": 0.08},
            "risk_adjusted_return_mean": 0.35,
            "max_drawdown_mean": -0.09,
            "win_rate_mean": 0.56,
            "trade_win_rate_mean": 0.52,
            "episode_metrics": [
                {
                    "avg_holding_period": 4.0,
                    "daily_profitability_after_fee_path": [0.001 * float(i) for i in range(25)],
                },
                {
                    "avg_holding_period": 6.0,
                    "daily_profitability_after_fee_path": [0.0005 * float(i) for i in range(22)],
                },
            ],
            "cost_diagnostics": {
                "status": "ready",
                "estimated_fees_ratio_of_notional": {"realistic_with_min_commission": 0.001},
            },
            "action_diagnostics": {"status": "ready"},
        },
        recent_eval_metrics={
            "profitability_mean": 0.05,
            "profitability_after_fee_estimate": {"realistic_with_min_commission": 0.03},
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
        trader_window_eval_metrics=None,
        trader_window_band_eval_metrics=None,
        trader_type="stable",
        meta={"trader_type": "stable"},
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

    rolling20 = challenger_compare_summary["rolling_20d_profitability_after_fee"]
    assert rolling20["status"] == "ready"
    assert rolling20["window_days"] == 20
    assert int(rolling20["sample_count"]) == 9
    assert rolling20["source"] == "episode_metrics.daily_profitability_after_fee_path"
    holding_days = challenger_compare_summary["position_holding_days"]
    assert holding_days["status"] == "ready"
    assert int(holding_days["sample_count"]) == 2
    assert float(holding_days["mean"]) == pytest.approx(5.0)
    assert float(holding_days["p50"]) == pytest.approx(5.0)


def test_apply_completed_manifest_metadata_preserves_trader_window_eval_summaries() -> None:
    manifest_metadata = {"observation_runtime_consistency": {"status": "pending", "failure_reason": "stub"}}
    runtime_metadata: dict[str, Any] = {}
    compare_summary = {
        "profitability_after_fee": 0.08,
        "trader_window_eval_summaries": {
            "window_10d": {"window_days": 10, "profitability_after_fee": 0.04},
            "window_20d": {"window_days": 20, "profitability_after_fee": 0.05},
            "window_60d": {"window_days": 60, "profitability_after_fee": 0.06},
        },
    }
    promotion_decision = {
        "model_gate_version": "rl_model_gate_v2",
        "model_gate_metric_breakdown": {
            "primary_window_profitability_after_fee_score": {"window_key": "window_20d"},
        },
    }

    out_manifest, out_runtime = _apply_completed_manifest_metadata(
        manifest_metadata=manifest_metadata,
        runtime_metadata=runtime_metadata,
        learned_fields_artifact_path=Path("runtime_data/tmp/learning_fields_shadow.json"),
        learning_fields_shadow_summary={},
        training_mode="formal",
        parent_artifact_id=None,
        parent_trader_type=None,
        incumbent_artifact_id_before_run=None,
        optimization_context={},
        compatibility_signature={},
        challenger_compare_summary=compare_summary,
        challenger_compare_score=0.42,
        promotion_decision=promotion_decision,
        bootstrap_incumbent_decision={},
        disable_incumbent_resolution=False,
    )

    manifest_windows = (((out_manifest.get("compare_summary") or {}).get("trader_window_eval_summaries")) or {})
    runtime_windows = (((out_runtime.get("compare_summary") or {}).get("trader_window_eval_summaries")) or {})
    assert manifest_windows["window_10d"]["window_days"] == 10
    assert manifest_windows["window_20d"]["profitability_after_fee"] == pytest.approx(0.05)
    assert runtime_windows["window_60d"]["profitability_after_fee"] == pytest.approx(0.06)
    assert str((out_manifest.get("promotion_decision") or {}).get("model_gate_version") or "") == "rl_model_gate_v2"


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
        "enable_distribution_risk_candidate_features": False,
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
        "enable_distribution_risk_candidate_features": False,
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
        "enable_distribution_risk_candidate_features": False,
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
        "enable_distribution_risk_candidate_features": False,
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


def test_resolve_observation_profile_supports_distribution_risk_candidate_override() -> None:
    out = _resolve_observation_profile(
        {
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
            "enable_distribution_risk_candidate_features": True,
        }
    )

    assert str(out.get("observation_profile") or "") == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert str(out.get("effective_profile") or "") == f"custom_from_{RL_OBSERVATION_SCHEMA_VERSION_FORMAL}"
    assert str(out.get("status") or "") == "explicit_flag_override"
    assert list(out.get("explicit_override_keys") or []) == ["enable_distribution_risk_candidate_features"]
    assert dict(out.get("requested_switches") or {})["enable_distribution_risk_candidate_features"] is True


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
