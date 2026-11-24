"""RL training runtime tests split by responsibility.

This file imports shared fixtures/helpers from tests.zservices.rl_training_runtime_test_support.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

import zservices.training.rl_training_runtime as rl_runtime

# ruff: noqa: F403,F405
from share.contracts.model_version_contracts import (
    POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
    RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    RL_REWARD_MODE_FORMAL,
    RL_REWARD_MODE_LOG_RETURN,
    RL_REWARD_MODE_NET_FEE,
)
from share.contracts.trading_signal_contracts import BUY_QUANTITY_CONTRACT_VERSION
from tests.zservices.rl_training_runtime_test_support import *
from zservices.trading.named_seat_order_execution import NAMED_SEAT_EXECUTION_SEMANTICS
from zservices.training.rl_training_runtime import (
    _SEAT_ENV_FAMILY_ID,
    _apply_observation_schema_lifecycle_promotion_guard,
    _assert_env_matches_observation_contract,
    _assert_observation_vector_matches_contract,
    _build_curriculum_window_plan,
    _build_eval_compare_summary,
    _build_market_env_preflight_summary,
    _build_post_eval_gate_and_compare_payloads,
    _build_training_repeat_plan,
    _clip_symbol_map_to_recent_window,
    _compute_compare_score,
    _evaluate_bootstrap_incumbent_decision,
    _evaluate_registry_write_gate,
    _filter_symbols_for_local_d1_features,
    _get_rl_training_prepared_cache_dir,
    _instantiate_training_env_from_factory_config,
    _normalize_reward_mode,
    _reconcile_market_env_preflight_effective_state,
    _resolve_buy_execution_projection_mode,
    _resolve_observation_profile,
    _resolve_vector_env_runtime_config,
    _restrict_symbols_to_formal_universe,
    _select_algo,
    _should_replace_bootstrap_incumbent,
    _summarize_training_repeat_results,
    _write_rl_training_prepared_cache_pickle,
    run_scheduled_trader_rl_training_job,
)
from zservices.training.rl_training_runtime_env import _normalize_action_ids as _env_normalize_action_ids
from zservices.training.rl_training_runtime_eval import (
    RESEARCH_EXECUTION_TRACE_MAX_ROWS,
    _apply_eval_fee_impact_diagnostics,
    _build_eval_diagnostics_initial_state,
    _build_eval_reward_step_state,
    _build_eval_summary_payload,
    _estimate_executed_trade_fees_reward,
    _record_eval_step_info_diagnostics,
)
from zservices.training.rl_training_runtime_metadata import _apply_completed_manifest_metadata
from zservices.training.rl_training_runtime_observation import _normalize_env_family_id
from zservices.training.rl_training_runtime_progress import (
    _build_progress_callback_factory,
    _run_training_stage_with_progress,
)
from zservices.training.rl_training_runtime_promotion import (
    _apply_training_model_gate as _apply_training_model_gate_impl,
    _build_model_gate_metric_breakdown as _build_model_gate_metric_breakdown_impl,
    _evaluate_promotion_decision as _evaluate_promotion_decision_impl,
    _resolve_compare_profitability_metric,
    _resolve_recent_profitability_metric,
    _resolve_window_eval_summary,
)
from zservices.training.rl_training_runtime_training_flow_helpers import _resolve_training_policy_config_snapshot


def test_research_execution_trace_preserves_trade_context_with_fixed_bound() -> None:
    action_counts, bucket_state, continuous_state, trade_diag = _build_eval_diagnostics_initial_state(
        seat_target_position_buckets=[0.0, 0.2, 0.8],
    )
    trace: list[dict[str, object]] = []
    info = {
        "symbols": ["000001.SZ"],
        "slot_action_kinds": ["buy"],
        "slot_target_position_ratios": [0.02],
        "slot_target_position_ratio_raws": [0.1],
        "slot_current_position_ratios": [0.0],
        "trades": [
            {
                "action": "buy",
                "symbol": "000001.SZ",
                "executed": False,
                "reason": "lot_size_blocked",
                "current_price": 10.0,
                "trade_date": "2025-01-21",
                "pre_buy_balance": 10000.0,
                "available_cash_before_request": 10000.0,
                "requested_buy_value": 200.0,
                "requested_buy_shares": 20.0,
                "buy_lot_value": 1000.0,
            }
        ],
    }
    _record_eval_step_info_diagnostics(
        info=info,
        action_ids=[1],
        fallback_symbol="000001.SZ",
        symbols_touched=set(),
        action_counts=action_counts,
        bucket_action_state=bucket_state,
        continuous_action_state=continuous_state,
        trade_diag=trade_diag,
        fee_diag={},
        reward_step_state=_build_eval_reward_step_state(),
        reward_value=0.0,
        action_space_family="continuous_target_position",
        bucket_action_space_family_id="bucketed_target_position",
        continuous_action_space_family_id="continuous_target_position",
        seat_target_position_buckets=[0.0, 0.2, 0.8],
        continuous_action_edge_epsilon=1e-6,
        fee_model_rate_only=None,
        fee_model_with_min=None,
        order_cls=None,
        trade_cls=None,
        dt_module=None,
        execution_trace=trace,
        execution_trace_episode=3,
        execution_trace_step=7,
    )
    assert len(trace) == 1
    assert trace[0]["reason"] == "lot_size_blocked"
    assert trace[0]["current_price"] == pytest.approx(10.0)
    assert trace[0]["current_position_ratio"] == pytest.approx(0.0)
    assert trace[0]["trade_date"] == "2025-01-21"
    assert trace[0]["episode_index"] == 3
    assert trace[0]["step_index"] == 7

    info_without_position = dict(info)
    info_without_position.pop("slot_current_position_ratios")
    missing_position_trace: list[dict[str, object]] = []
    _record_eval_step_info_diagnostics(
        info=info_without_position,
        action_ids=[1],
        fallback_symbol="000001.SZ",
        symbols_touched=set(),
        action_counts=action_counts,
        bucket_action_state=bucket_state,
        continuous_action_state=continuous_state,
        trade_diag=trade_diag,
        fee_diag={},
        reward_step_state=_build_eval_reward_step_state(),
        reward_value=0.0,
        action_space_family="continuous_target_position",
        bucket_action_space_family_id="bucketed_target_position",
        continuous_action_space_family_id="continuous_target_position",
        seat_target_position_buckets=[0.0, 0.2, 0.8],
        continuous_action_edge_epsilon=1e-6,
        fee_model_rate_only=None,
        fee_model_with_min=None,
        order_cls=None,
        trade_cls=None,
        dt_module=None,
        execution_trace=missing_position_trace,
        execution_trace_episode=0,
        execution_trace_step=0,
    )
    assert "current_position_ratio" not in missing_position_trace[0]

    bounded_trace: list[dict[str, object]] = [
        {"row": idx} for idx in range(RESEARCH_EXECUTION_TRACE_MAX_ROWS - 1)
    ]
    bounded_trace_state: dict[str, object] = {"truncated": False}
    _record_eval_step_info_diagnostics(
        info=info,
        action_ids=[1],
        fallback_symbol="000001.SZ",
        symbols_touched=set(),
        action_counts=action_counts,
        bucket_action_state=bucket_state,
        continuous_action_state=continuous_state,
        trade_diag=trade_diag,
        fee_diag={},
        reward_step_state=_build_eval_reward_step_state(),
        reward_value=0.0,
        action_space_family="continuous_target_position",
        bucket_action_space_family_id="bucketed_target_position",
        continuous_action_space_family_id="continuous_target_position",
        seat_target_position_buckets=[0.0, 0.2, 0.8],
        continuous_action_edge_epsilon=1e-6,
        fee_model_rate_only=None,
        fee_model_with_min=None,
        order_cls=None,
        trade_cls=None,
        dt_module=None,
        execution_trace=bounded_trace,
        execution_trace_state=bounded_trace_state,
    )
    assert len(bounded_trace) == RESEARCH_EXECUTION_TRACE_MAX_ROWS
    assert bounded_trace_state["truncated"] is False
    _record_eval_step_info_diagnostics(
        info=info,
        action_ids=[1],
        fallback_symbol="000001.SZ",
        symbols_touched=set(),
        action_counts=action_counts,
        bucket_action_state=bucket_state,
        continuous_action_state=continuous_state,
        trade_diag=trade_diag,
        fee_diag={},
        reward_step_state=_build_eval_reward_step_state(),
        reward_value=0.0,
        action_space_family="continuous_target_position",
        bucket_action_space_family_id="bucketed_target_position",
        continuous_action_space_family_id="continuous_target_position",
        seat_target_position_buckets=[0.0, 0.2, 0.8],
        continuous_action_edge_epsilon=1e-6,
        fee_model_rate_only=None,
        fee_model_with_min=None,
        order_cls=None,
        trade_cls=None,
        dt_module=None,
        execution_trace=bounded_trace,
        execution_trace_state=bounded_trace_state,
    )
    assert len(bounded_trace) == RESEARCH_EXECUTION_TRACE_MAX_ROWS
    assert bounded_trace_state["truncated"] is True


def test_rl_training_runtime_rejects_unknown_formal_trader_type() -> None:
    with pytest.raises(ValueError, match="unsupported_formal_trader_type:legacy_aggressive"):
        run_scheduled_trader_rl_training_job(
            trader_type="legacy_aggressive",
            window_days=90,
            trigger_source="test",
        )


def test_rl_training_runtime_exports_normalize_action_ids_for_eval_runtime_context() -> None:
    import zservices.training.rl_training_runtime as runtime_mod

    assert runtime_mod._normalize_action_ids is _env_normalize_action_ids


def test_training_policy_config_snapshot_records_canonical_config(monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.trading.trading_policy_service as policy_mod

    config = {"schema_version": 7, "policy_version": "policy_test_v7", "stop_loss_policy": {"enabled": True}}

    def _fake_load_policy_config_snapshot() -> tuple[dict[str, object], dict[str, object]]:
        return config, {"source": "config/system/test.json", "load_diag": {"status": "success"}}

    monkeypatch.setattr(policy_mod, "load_policy_config_snapshot", _fake_load_policy_config_snapshot)

    override, snapshot = _resolve_training_policy_config_snapshot()

    canonical = json.dumps(config, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("utf-8")
    assert override == config
    assert snapshot["config"] == config
    assert snapshot["config_sha256"] == hashlib.sha256(canonical).hexdigest()
    assert snapshot["policy_version"] == "policy_test_v7"


def _normalize_gate_summary(summary: dict[str, Any] | None) -> dict[str, Any]:
    out = dict(summary or {})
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


def _as_int(value: object) -> int:
    assert isinstance(value, int | float | str | bytes | bytearray)
    return int(value)


def _as_float(value: object) -> float:
    assert isinstance(value, int | float | str | bytes | bytearray)
    return float(value)


def _as_object_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return value


def _as_object_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _apply_training_model_gate(**kwargs: Any) -> dict[str, Any]:
    # Unit fixtures here use compact legacy window summaries; normalize them so
    # production gate code remains strict about current artifact fields.
    challenger_summary = _normalize_gate_summary(kwargs.get("challenger_summary"))
    incumbent_candidate = kwargs.get("incumbent_candidate")
    if isinstance(incumbent_candidate, dict):
        incumbent_candidate = dict(incumbent_candidate)
        incumbent_summary = incumbent_candidate.get("summary")
        incumbent_candidate["summary"] = _normalize_gate_summary(
            incumbent_summary if isinstance(incumbent_summary, dict) else {}
        )
    kwargs["challenger_summary"] = challenger_summary
    kwargs["incumbent_candidate"] = incumbent_candidate
    return _apply_training_model_gate_impl(**kwargs)


def _apply_training_release_gate(**kwargs: Any) -> dict[str, Any]:
    return _apply_training_model_gate(**kwargs)


def _normalize_incumbent_candidate(candidate: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(candidate, dict):
        return candidate
    out = dict(candidate)
    incumbent_summary = out.get("summary")
    out["summary"] = _normalize_gate_summary(incumbent_summary if isinstance(incumbent_summary, dict) else {})
    return out


def _build_model_gate_metric_breakdown(**kwargs: Any) -> tuple[dict[str, Any], float, float, dict[str, Any]]:
    kwargs["challenger_summary"] = _normalize_gate_summary(kwargs.get("challenger_summary"))
    incumbent_summary = kwargs.get("incumbent_summary")
    kwargs["incumbent_summary"] = _normalize_gate_summary(
        incumbent_summary if isinstance(incumbent_summary, dict) else {}
    )
    return _build_model_gate_metric_breakdown_impl(**kwargs)


def _evaluate_promotion_decision(**kwargs: Any) -> dict[str, Any]:
    kwargs["challenger_summary"] = _normalize_gate_summary(kwargs.get("challenger_summary"))
    kwargs["incumbent_candidate"] = _normalize_incumbent_candidate(kwargs.get("incumbent_candidate"))
    return _evaluate_promotion_decision_impl(**kwargs)


from tests.zservices.training import rl_training_runtime_gate_extracted_tests as extracted_tests

globals().update(
    {name: getattr(extracted_tests, name) for name in dir(extracted_tests) if name.startswith("test_")}
)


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


def test_formal_schedule_runtime_rejects_legacy_single_symbol_env_family_after_date_resolution() -> None:
    with pytest.raises(ValueError, match="legacy_env_family_not_allowed_for_formal_schedule"):
        run_scheduled_trader_rl_training_job(
            trader_type="stable",
            window_days=90,
            as_of_date="2026-08-14",
            trigger_source="training_schedule_runner",
            extra_metadata={
                "schedule_source": "training_schedule.json",
                "training_schedule_trigger_source": "training_schedule_runner",
                "env_family": "single_symbol_episode_v1",
            },
        )


def test_formal_schedule_runtime_rejects_missing_training_date_before_environment_validation() -> None:
    with pytest.raises(ValueError, match="training_as_of_date_unresolved"):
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

    def fake_prune(kind: str) -> dict[str, int]:
        prune_calls.append(str(kind))
        return {"removed_files": 0}

    def fake_to_pickle(self: pd.DataFrame, path: str | Path) -> None:
        Path(path).write_bytes(b"prepared-cache")

    monkeypatch.setattr(
        rl_runtime,
        "_prune_rl_training_prepared_cache_dir",
        fake_prune,
    )
    monkeypatch.setattr(
        rl_runtime.time,
        "monotonic",
        lambda: 150.0 if len(prune_calls) == 0 else 200.0,
    )
    monkeypatch.setattr(
        pd.DataFrame,
        "to_pickle",
        fake_to_pickle,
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
    assert _as_int(out.get("feature_count") or 0) == 12
    assert str(out.get("cache_trade_date_max") or "") == "2026-03-12"
    assert str(out.get("data_path") or "") == "runtime_data/market_env_daily_facts/mock.csv"


def test_market_env_preflight_preserves_model_training_sample_end(monkeypatch) -> None:
    symbol_map = {
        "000001.SZ": pd.DataFrame(
            {"close": [1.0, 1.1]},
            index=pd.to_datetime(["2026-03-10", "2026-03-11"]),
        )
    }
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_market_env.resolve_active_market_env_model_context",
        lambda: {
            "status": "ready",
            "model_version_id": "market_env_v_test",
            "model_feature_profile": "index_core_v2",
            "model_feature_count": 12,
            "model_training_sample_start_date": "2025-01-01",
            "model_training_sample_end_date": "2026-03-11",
            "model_training_sample_dates_source": "registry.performance_metrics.sample_dates",
        },
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_market_env.load_market_env_daily_facts_frame",
        lambda **kwargs: (
            pd.DataFrame({"x": [1.0]}),
            {"status": "ready", "path": "runtime_data/market_env_daily_facts/mock.csv", "trade_date_max": "2026-03-11"},
        ),
    )

    out = _build_market_env_preflight_summary(
        symbol_map=symbol_map,
        index_symbol="000001.SH",
        lookback_days=120,
    )

    assert str(out.get("model_training_sample_end_date") or "") == "2026-03-11"
    assert str(out.get("model_training_sample_dates_source") or "") == "registry.performance_metrics.sample_dates"


@pytest.mark.parametrize(
    ("sample_end", "as_of_date", "expected_status", "expected_reason"),
    [
        ("2026-03-09", "2026-03-10", "passed", None),
        ("2026-03-11", "2026-03-10", "failed_model_fit_after_as_of", "market_env_model_fit_after_as_of"),
        ("", "2026-03-10", "unavailable_missing_training_cutoff", "market_env_pit_cutoff_unavailable"),
        ("2026/03/09", "2026-03-10", "unavailable_missing_training_cutoff", "market_env_pit_cutoff_unavailable"),
    ],
)
def test_post_eval_evidence_gate_checks_market_env_pit_cutoff(
    sample_end: str,
    as_of_date: str,
    expected_status: str,
    expected_reason: str | None,
) -> None:
    from zservices.training.rl_training_runtime_eval_diagnostics import _build_sector_evidence_gate_payload

    gate, _, _ = _build_sector_evidence_gate_payload(
        meta={
            "as_of_date": as_of_date,
            "enable_market_env_features": True,
            "market_env_features": {
                "enabled_effective": True,
                "preflight": {"model_training_sample_end_date": sample_end},
            },
        }
    )

    assert str(gate.get("market_env_pit_status") or "") == expected_status
    if expected_reason:
        assert expected_reason in list(gate.get("reasons") or [])
    else:
        assert bool(gate.get("passed")) is True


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
    assert _as_object_list(decision.get("decision_reasons") or []) == ["bootstrap_registry_retired_from_mainline"]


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
    assert "turnover_cost_ratio_missing_from_cost_diagnostics" in _as_object_list(out.get("errors") or [])
    assert "cost_diagnostics_status=degraded" in _as_object_list(out.get("notes") or [])
    diag = out.get("diagnostics_state")
    assert isinstance(diag, dict)
    cost_diag = diag.get("cost_diagnostics")
    action_diag = diag.get("action_diagnostics")
    assert isinstance(cost_diag, dict)
    assert isinstance(action_diag, dict)
    assert str(cost_diag.get("status") or "") == "degraded"
    assert str(action_diag.get("status") or "") == "degraded"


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


def _assert_fee_accounted_nav_reaches_promotion_unchanged(
    *,
    trades: list[dict[str, object]],
    profitability_from_nav: float,
    expected_fee: float,
) -> None:
    accounted_fee = _estimate_executed_trade_fees_reward(trades)
    assert accounted_fee == pytest.approx(expected_fee)
    notional_total = sum(_as_float(trade.get("value") or 0.0) for trade in trades)
    cost_diagnostics, profitability_after_fee = _apply_eval_fee_impact_diagnostics(
        fee_diag={
            "executed": {"notional_total": notional_total},
            "estimated_fees_abs": {
                "rate_only_min0": accounted_fee,
                "realistic_with_min_commission": accounted_fee,
            },
        },
        eval_episodes=1,
        initial_balance=100_000.0,
        profitability_mean=profitability_from_nav,
    )

    fee_impact = _as_object_dict(
        cost_diagnostics["estimated_fee_impact_on_profitability"]
    )
    assert fee_impact["realistic_with_min_commission"] == pytest.approx(
        accounted_fee / 100_000.0
    )
    assert profitability_after_fee["realistic_with_min_commission"] == pytest.approx(
        profitability_from_nav
    )

    eval_metrics = {
        "status": "ready",
        "profitability_mean": profitability_from_nav,
        "profitability_after_fee_estimate": profitability_after_fee,
        "risk_adjusted_return_mean": 0.0,
        "max_drawdown_mean": min(profitability_from_nav, 0.0),
        "win_rate_mean": 0.0,
        "trade_win_rate_mean": 0.0,
        "cost_diagnostics": cost_diagnostics,
        "action_diagnostics": {"status": "ready"},
    }
    window_summary = _build_eval_summary_payload(
        eval_metrics=eval_metrics,
        window_days=25,
        label="policy_raw",
    )
    assert window_summary["profitability_after_fee"] == pytest.approx(
        profitability_from_nav
    )
    promotion_summary = _build_eval_compare_summary(
        eval_metrics=eval_metrics,
        quality_passed=True,
        evidence_gate={"passed": True},
    )
    assert promotion_summary["profitability_after_fee"] == pytest.approx(
        profitability_from_nav
    )


def test_eval_single_buy_does_not_deduct_fee_twice_from_fee_accounted_nav() -> None:
    _assert_fee_accounted_nav_reaches_promotion_unchanged(
        trades=[
            {
                "executed": True,
                "symbol": "000001.SZ",
                "action": "buy",
                "value": 10_000.0,
                "transaction_fee": 5.0,
            }
        ],
        profitability_from_nav=-5.0 / 100_000.0,
        expected_fee=5.0,
    )
    assert _estimate_executed_trade_fees_reward(
        [
            {
                "executed": True,
                "symbol": "000001.SZ",
                "action": "buy",
                "value": 10_000.0,
            }
        ]
    ) == pytest.approx(5.0)


def test_eval_multi_fill_buy_keeps_one_minimum_commission_and_no_double_deduction() -> None:
    _assert_fee_accounted_nav_reaches_promotion_unchanged(
        trades=[
            {
                "executed": True,
                "symbol": "000001.SZ",
                "action": "buy",
                "value": 9_000.0,
                "transaction_fee": 5.0,
            },
            {
                "executed": True,
                "symbol": "000001.SZ",
                "action": "buy",
                "value": 1_000.0,
                "transaction_fee": 0.0,
            },
        ],
        profitability_from_nav=-5.0 / 100_000.0,
        expected_fee=5.0,
    )


def test_eval_round_trip_does_not_deduct_buy_and_sell_fees_twice_from_nav() -> None:
    _assert_fee_accounted_nav_reaches_promotion_unchanged(
        trades=[
            {
                "executed": True,
                "symbol": "600000.SH",
                "action": "buy",
                "value": 10_000.0,
                "transaction_fee": 5.0,
            },
            {
                "executed": True,
                "symbol": "600000.SH",
                "action": "sell",
                "value": 11_000.0,
                "transaction_fee": 16.0,
            },
        ],
        profitability_from_nav=(100_000.0 + 1_000.0 - 21.0) / 100_000.0 - 1.0,
        expected_fee=21.0,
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
    assert "turnover_cost_ratio_missing_from_cost_diagnostics" not in _as_object_list(out.get("errors") or [])


def test_compute_compare_score_uses_profitability_after_fee() -> None:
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


def test_rl_promotion_profitability_metrics_do_not_degrade_to_profitability_mean() -> None:
    summary = {
        "profitability_mean": 0.40,
        "trader_window_eval_summaries": {
            "window_20d": {"profitability_mean": 0.25},
        },
    }

    compare_value, compare_source = _resolve_compare_profitability_metric(summary)
    recent_value, recent_source = _resolve_recent_profitability_metric(summary)
    window_value, window_source, _payload = _resolve_window_eval_summary(summary, "window_20d")

    assert compare_value == 0.0
    assert compare_source == "profitability_after_fee_missing"
    assert recent_value == 0.0
    assert recent_source == "recent_profitability_after_fee_missing"
    assert window_value is None
    assert window_source == "window_20d_missing"


def test_recent_profitability_does_not_fallback_to_root_profitability_after_fee() -> None:
    summary = {
        "profitability_after_fee": 0.18,
    }

    recent_value, recent_source = _resolve_recent_profitability_metric(summary)

    assert recent_value == pytest.approx(0.0)
    assert recent_source == "recent_profitability_after_fee_missing"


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


def test_evaluate_registry_write_gate_blocks_research_only_lane_even_when_promoted() -> None:
    out = _evaluate_registry_write_gate(
        promotion_decision={
            "promoted": True,
            "reason": "model_gate_passed",
            "cross_seed_confirmation_required": True,
            "cross_seed_promotion_final": True,
            "cross_seed_prior_run_id": "seed1-run",
        },
        challenger_summary={"status": "ready"},
        runtime_metadata={"training_release_lane": "research_only", "request_purpose": "diagnostic_only"},
    )

    assert bool(out.get("allowed")) is False
    assert str(out.get("reason") or "") == "research_only_lane_forbids_registry_write"
    assert str(out.get("training_release_lane") or "") == "research_only"


def test_research_projection_mode_requires_research_only_lane() -> None:
    with pytest.raises(
        ValueError,
        match="research_projection_mode_requires_research_only_lane",
    ):
        _resolve_buy_execution_projection_mode(
            requested="research_lot_floor_projection_candidate_v1",
            training_release_lane="formal_challenger",
        )

    assert _resolve_buy_execution_projection_mode(
        requested="research_lot_floor_projection_candidate_v1",
        training_release_lane="research_only",
    ) == "research_lot_floor_projection_candidate_v1"
    assert _resolve_buy_execution_projection_mode(
        requested="research_budget_lot_priority_projection_candidate_v1",
        training_release_lane="research_only",
    ) == "research_budget_lot_priority_projection_candidate_v1"
    with pytest.raises(
        ValueError,
        match="research_projection_mode_requires_research_only_lane",
    ):
        _resolve_buy_execution_projection_mode(
            requested="research_budget_lot_priority_projection_candidate_v1",
            training_release_lane="formal_challenger",
        )
    assert _resolve_buy_execution_projection_mode(
        requested="unknown_mode",
        training_release_lane="formal_challenger",
    ) == "training_cash_only_v1"


def test_evaluate_registry_write_gate_blocks_schedule_marked_diagnostic_only() -> None:
    out = _evaluate_registry_write_gate(
        promotion_decision={
            "promoted": True,
            "reason": "model_gate_passed",
            "cross_seed_confirmation_required": True,
            "cross_seed_promotion_final": True,
            "cross_seed_prior_run_id": "seed1-run",
        },
        challenger_summary={"status": "ready"},
        runtime_metadata={"__schedule_meta__": {"diagnostic_only": True, "diagnostic_kind": "same_pool_paired_control"}},
    )

    assert bool(out.get("allowed")) is False
    assert str(out.get("reason") or "") == "diagnostic_only_forbids_registry_write"
    assert bool(out.get("diagnostic_only")) is True


def test_evaluate_registry_write_gate_blocks_stale_compare_baseline_window() -> None:
    out = _evaluate_registry_write_gate(
        promotion_decision={"promoted": True, "reason": "model_gate_passed"},
        challenger_summary={"status": "ready"},
        runtime_metadata={
            "as_of_date": "2026-06-16",
            "compare_baseline_as_of_date": "2026-06-05",
            "compare_baseline_source": "registry",
        },
    )

    assert bool(out.get("allowed")) is False
    assert str(out.get("reason") or "") == "compare_baseline_as_of_date_mismatch"
    assert str(out.get("compare_baseline_as_of_date") or "") == "2026-06-05"
    assert str(out.get("current_as_of_date") or "") == "2026-06-16"


def test_evaluate_registry_write_gate_blocks_missing_compare_baseline_window() -> None:
    out = _evaluate_registry_write_gate(
        promotion_decision={"promoted": True, "reason": "model_gate_passed"},
        challenger_summary={"status": "ready"},
        runtime_metadata={
            "as_of_date": "2026-06-16",
            "compare_baseline_run_id": "rl_stable_20260605_010101_1",
            "compare_baseline_manifest_path": "/app/runtime_data/training_runs/rl_stable_20260605_010101_1/manifest.json",
            "compare_baseline_source": "registry",
        },
    )

    assert bool(out.get("allowed")) is False
    assert str(out.get("reason") or "") == "compare_baseline_as_of_date_missing"
    assert str(out.get("current_as_of_date") or "") == "2026-06-16"


def test_evaluate_registry_write_gate_does_not_require_formal_profitability_for_raw_winner() -> None:
    shared = extracted_tests._shared_execution_identity()
    policy_raw_compare = extracted_tests._policy_raw_compare(
        training_as_of_date="2026-06-05",
        compare_window_start="2026-06-08",
        compare_window_end="2026-07-10",
    )
    out = _evaluate_registry_write_gate(
        promotion_decision={
            "promoted": True,
            "reason": "model_gate_passed",
            "cross_seed_confirmation_required": True,
            "cross_seed_promotion_final": True,
            "cross_seed_prior_run_id": "seed1-run",
        },
        challenger_summary={
            "status": "ready",
            "promotion_metric_scope": "recent_fair25d",
            "promotion_metric_scope_facts": policy_raw_compare["promotion_metric_scope_facts"],
            "policy_raw_compare": {
                **policy_raw_compare,
                "shared_execution_condition_identity": shared,
                "status": "ready",
                "winner": "challenger",
                "promotion_metric_scope": "recent_fair25d",
                "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
                "rolling_research_account_evidence": {
                    "status": "ok",
                    "semantics_version": "account_epoch_events_continuous_t1_v1",
                    "effective_execution_day_count": 25,
                    "continuity_contract_digest": "continuous-account-contract-v1",
                },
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
        runtime_metadata={"training_release_lane": "formal_challenger",
            "as_of_date": "2026-06-05",
            "training_policy_config_snapshot": extracted_tests._training_policy_snapshot(),
            "prepared_training_data_identity": extracted_tests._prepared_training_data_identity(),
            "training_risk_config_snapshot": shared["evaluation_risk_config_snapshot"], "relative_cross_seed_prior": {
            "identity": {"as_of_date": "2026-06-05", "selection_identity": {"training_policy_config_snapshot": extracted_tests._training_policy_snapshot(),
                "prepared_training_data_identity": extracted_tests._prepared_training_data_identity(),
                "training_risk_config_snapshot": shared["evaluation_risk_config_snapshot"]}},
            "policy_raw_compare": {
                **policy_raw_compare,
                "shared_execution_condition_identity": shared,
            },
        }},
    )

    assert bool(out.get("allowed")) is True
    assert str(out.get("reason") or "") == "promotion_and_compare_summary_ready"


def test_evaluate_registry_write_gate_requires_explicit_top_level_metric_scope() -> None:
    out = _evaluate_registry_write_gate(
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
                "compare_window_start": "2026-06-08",
                "compare_window_end": "2026-07-10",
                "status": "ready",
                "winner": "challenger",
                "promotion_metric_scope": "post_training_oos",
                "policy_raw_fairness_qualification": extracted_tests._policy_raw_compare(
                    training_as_of_date="2026-06-05",
                    compare_window_start="2026-06-08",
                    compare_window_end="2026-07-10",
                )["policy_raw_fairness_qualification"],
                "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
                "rolling_research_account_evidence": {
                    "status": "ok",
                    "semantics_version": "account_epoch_events_continuous_t1_v1",
                    "effective_execution_day_count": 25,
                    "continuity_contract_digest": "continuous-account-contract-v1",
                },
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
        runtime_metadata={"training_release_lane": "formal_challenger", "as_of_date": "2026-06-05"},
    )

    assert bool(out.get("allowed")) is False
    assert str(out.get("reason") or "") == "formal_challenger_requires_recent_fair25d"
    assert str(out.get("promotion_metric_scope") or "") == "unavailable"


def test_evaluate_registry_write_gate_rejects_post_training_oos_as_first_promotion_scope() -> None:
    out = _evaluate_registry_write_gate(
        promotion_decision={
            "promoted": True,
            "reason": "model_gate_passed",
            "cross_seed_confirmation_required": True,
            "cross_seed_promotion_final": True,
            "cross_seed_prior_run_id": "seed1-run",
        },
        challenger_summary={
            "status": "ready",
            "promotion_metric_scope": "post_training_oos",
            "policy_raw_compare": {
                "policy_raw_fairness_qualification": extracted_tests._policy_raw_compare()[
                    "policy_raw_fairness_qualification"
                ],
                "status": "ready",
                "winner": "challenger",
                "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
                "rolling_research_account_evidence": {
                    "status": "ok",
                    "semantics_version": "account_epoch_events_continuous_t1_v1",
                    "effective_execution_day_count": 25,
                    "continuity_contract_digest": "continuous-account-contract-v1",
                },
            },
            "temporal_overlap_diagnostic": {"status": "ok"},
        },
        runtime_metadata={"training_release_lane": "formal_challenger"},
    )

    assert bool(out.get("allowed")) is False
    assert str(out.get("reason") or "") == "formal_challenger_requires_recent_fair25d"


def test_evaluate_registry_write_gate_requires_paired_policy_raw_winner_for_formal_challenger() -> None:
    out = _evaluate_registry_write_gate(
        promotion_decision={"promoted": True, "reason": "model_gate_passed"},
        challenger_summary={
            "status": "ready",
            "policy_raw_compare": {
                "policy_raw_fairness_qualification": extracted_tests._policy_raw_compare()[
                    "policy_raw_fairness_qualification"
                ],
            },
        },
        runtime_metadata={"training_release_lane": "formal_challenger"},
    )

    assert bool(out.get("allowed")) is False
    assert str(out.get("reason") or "") == "formal_challenger_requires_paired_policy_raw_winner"


def test_evaluate_registry_write_gate_allows_formal_challenger_with_paired_formal_reference() -> None:
    shared = extracted_tests._shared_execution_identity()
    policy_raw_compare = extracted_tests._policy_raw_compare(
        training_as_of_date="2026-06-05",
        compare_window_start="2026-06-08",
        compare_window_end="2026-07-10",
    )
    out = _evaluate_registry_write_gate(
        promotion_decision={
            "promoted": True,
            "reason": "model_gate_passed",
            "cross_seed_confirmation_required": True,
            "cross_seed_promotion_final": True,
            "cross_seed_prior_run_id": "seed1-run",
        },
        challenger_summary={
            "status": "ready",
            "promotion_metric_scope": "recent_fair25d",
            "promotion_metric_scope_facts": policy_raw_compare["promotion_metric_scope_facts"],
            "policy_raw_compare": {
                **policy_raw_compare,
                "shared_execution_condition_identity": shared,
                "status": "ready",
                "winner": "challenger",
                "promotion_metric_scope": "recent_fair25d",
                "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
                "rolling_research_account_evidence": {
                    "status": "ok",
                    "semantics_version": "account_epoch_events_continuous_t1_v1",
                    "effective_execution_day_count": 25,
                    "continuity_contract_digest": "continuous-account-contract-v1",
                },
            },
            "effective_25d_evidence_status": "ok",
            "formal_reference_eval": {
                "status": "executed",
                "evidence_source": "research_paired_fair25d_fallback",
                "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS, "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
                "temporal_oos_qualification": {
                    "status": "ok",
                    "challenger_training_as_of_date": "2026-06-05",
                    "compare_window_start": "2026-06-08",
                    "compare_window_end": "2026-07-10",
                    "can_be_used_for_replace_decision": True,
                },
                "incumbent_compare_candidate": {
                    "artifact_id": "incumbent_artifact",
                    "summary": {"effective_25d_evidence_status": "ok"},
                },
            },
        },
        runtime_metadata={
            "training_policy_config_snapshot": extracted_tests._training_policy_snapshot(),
            "training_risk_config_snapshot": shared["evaluation_risk_config_snapshot"],
            "prepared_training_data_identity": extracted_tests._prepared_training_data_identity(),
            "relative_cross_seed_prior": {"policy_raw_compare": {
                **policy_raw_compare,
                "shared_execution_condition_identity": shared,
            },
            "identity": {"as_of_date": "2026-06-05", "selection_identity": {"training_policy_config_snapshot": extracted_tests._training_policy_snapshot(),
                    "prepared_training_data_identity": extracted_tests._prepared_training_data_identity(),
                    "training_risk_config_snapshot": shared["evaluation_risk_config_snapshot"]}}},
            "training_release_lane": "formal_challenger",
            "as_of_date": "2026-06-05",
            "compare_baseline_as_of_date": "2026-06-05",
            "compare_baseline_source": "registry",
        },
    )

    assert bool(out.get("allowed")) is True
    assert str(out.get("reason") or "") == "promotion_and_compare_summary_ready"


def test_evaluate_registry_write_gate_rejects_metric_scope_mismatch_even_when_temporal_status_is_ok() -> None:
    out = _evaluate_registry_write_gate(
        promotion_decision={
            "promoted": True,
            "reason": "model_gate_passed",
            "cross_seed_confirmation_required": True,
            "cross_seed_promotion_final": True,
            "cross_seed_prior_run_id": "seed1-run",
        },
        challenger_summary={
            "status": "ready",
            "promotion_metric_scope": "overlap_diagnostic",
            "policy_raw_compare": {
                "compare_window_start": "2026-06-08",
                "compare_window_end": "2026-07-10",
                "status": "ready",
                "winner": "challenger",
                "policy_raw_fairness_qualification": extracted_tests._policy_raw_compare(
                    training_as_of_date="2026-06-05",
                    compare_window_start="2026-06-08",
                    compare_window_end="2026-07-10",
                )["policy_raw_fairness_qualification"],
                "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
                "rolling_research_account_evidence": {
                    "status": "ok",
                    "semantics_version": "account_epoch_events_continuous_t1_v1",
                    "effective_execution_day_count": 25,
                    "continuity_contract_digest": "continuous-account-contract-v1",
                },
            },
            "formal_reference_eval": {
                "status": "executed",
                "temporal_oos_qualification": {
                    "status": "ok",
                    "challenger_training_as_of_date": "2026-06-05",
                    "compare_window_start": "2026-06-08",
                    "compare_window_end": "2026-07-10",
                    "can_be_used_for_replace_decision": True,
                },
            },
        },
        runtime_metadata={
            "training_release_lane": "formal_challenger",
            "as_of_date": "2026-06-05",
            "compare_baseline_as_of_date": "2026-06-05",
        },
    )

    assert bool(out.get("allowed")) is False
    assert str(out.get("reason") or "") == "formal_challenger_requires_recent_fair25d"
    assert str(out.get("promotion_metric_scope") or "") == "overlap_diagnostic"


def test_evaluate_registry_write_gate_rejects_overlap_even_when_valid_oos_is_also_present() -> None:
    shared = extracted_tests._shared_execution_identity()
    snapshot = {"evaluation_snapshot_input_receipt": extracted_tests._snapshot_input_receipt(start="2026-07-31", end="2026-09-04"),
                "compare_window_start": "2026-08-03", "compare_window_end": "2026-09-04"}
    overlap_qualification = extracted_tests._policy_raw_compare(
        training_as_of_date="2026-07-31",
        compare_window_start="2026-08-03",
        compare_window_end="2026-09-04",
    )["policy_raw_fairness_qualification"]
    overlap_qualification["temporal_oos_qualification"]["status"] = "research_current_overlap"
    out = _evaluate_registry_write_gate(
        promotion_decision={
            "promoted": True,
            "reason": "model_gate_passed",
            "cross_seed_confirmation_required": True,
            "cross_seed_promotion_final": True,
            "cross_seed_prior_run_id": "seed1-run",
        },
        challenger_summary={
            "status": "ready",
            "promotion_metric_scope": "post_training_oos",
            "policy_raw_compare": {
                **snapshot,
                "shared_execution_condition_identity": shared,
                "status": "ready",
                "winner": "challenger",
                "policy_raw_fairness_qualification": overlap_qualification,
                "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
                "rolling_research_account_evidence": {
                    "status": "ok",
                    "semantics_version": "account_epoch_events_continuous_t1_v1",
                    "effective_execution_day_count": 25,
                    "continuity_contract_digest": "continuous-account-contract-v1",
                },
            },
            "formal_reference_eval": {
                "fairness_window_qualification": {
                    "temporal_oos_qualification": {
                        "status": "research_current_overlap",
                    }
                },
            },
            "policy_raw_execution_evidence": {
                "temporal_oos_qualification": {
                    "status": "ok",
                    "challenger_training_as_of_date": "2026-07-31",
                    "compare_window_start": "2026-08-03",
                    "compare_window_end": "2026-09-04",
                    "can_be_used_for_replace_decision": True,
                },
            },
        },
        runtime_metadata={
            "training_policy_config_snapshot": extracted_tests._training_policy_snapshot(),
            "training_risk_config_snapshot": shared["evaluation_risk_config_snapshot"],
            "prepared_training_data_identity": extracted_tests._prepared_training_data_identity(),
            "relative_cross_seed_prior": {"policy_raw_compare": {**snapshot, "shared_execution_condition_identity": shared},
            "identity": {"as_of_date": "2026-07-31", "selection_identity": {"training_policy_config_snapshot": extracted_tests._training_policy_snapshot(),
                    "prepared_training_data_identity": extracted_tests._prepared_training_data_identity(),
                    "training_risk_config_snapshot": shared["evaluation_risk_config_snapshot"]}}},
            "training_release_lane": "formal_challenger",
            "as_of_date": "2026-07-31",
        },
    )
    assert bool(out.get("allowed")) is False
    assert str(out.get("reason") or "") == "formal_challenger_requires_recent_fair25d"
    assert str(out.get("temporal_oos_status") or "") == "research_current_overlap"


def test_build_post_eval_gate_and_compare_payloads_includes_recent_profitability_fields() -> None:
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
            "prepared_training_data_identity": {
                "contract_version": "test_digest_v1",
                "stage": "post_training_eval",
                "sha256": "recent-input",
            },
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
    assert _as_object_dict(challenger_compare_summary["recent_prepared_training_data_identity"])["sha256"] == "recent-input"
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
    assert "rolling_20d_profitability_after_fee" not in challenger_compare_summary
    assert challenger_compare_summary["position_holding_days"] == {}
    assert challenger_compare_summary["trader_window_band_eval_summaries"] == {}
    assert "avg_monthly_return_20d" not in challenger_compare_summary
    assert "long_horizon_window_days" not in challenger_compare_summary
    assert challenger_compare_summary["recent_compare_status"] == "ready"
    trader_window_summaries = _as_object_dict(challenger_compare_summary.get("trader_window_eval_summaries"))
    window_10d = _as_object_dict(trader_window_summaries.get("window_10d"))
    window_20d = _as_object_dict(trader_window_summaries.get("window_20d"))
    window_60d = _as_object_dict(trader_window_summaries.get("window_60d"))
    assert window_10d.get("window_days") == 10
    assert window_10d.get("profitability_after_fee") == pytest.approx(0.04)
    assert window_20d.get("profitability_after_fee") == pytest.approx(0.05)
    assert window_60d.get("risk_adjusted_return_mean") == pytest.approx(0.35)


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
    trader_window_summaries = _as_object_dict(challenger_compare_summary.get("trader_window_eval_summaries"))
    window_20d = _as_object_dict(trader_window_summaries.get("window_20d"))
    assert window_20d.get("profitability_after_fee") == pytest.approx(0.05)
    assert window_20d.get("profitability_after_fee_source") == (
        "eval_metrics.profitability_after_fee_estimate.realistic_with_min_commission"
    )
    assert window_20d.get("turnover_cost_ratio") == pytest.approx(0.0012)
    assert "eval_profitability_after_fee_20d_equivalent" not in challenger_compare_summary
    assert "eval_profitability_after_fee_20d_equivalent_base_trading_days" not in challenger_compare_summary
    assert "fixed_window_profitability_after_fee_20d" not in challenger_compare_summary
    assert "fixed_window_profitability_after_fee_20d_window_days" not in challenger_compare_summary
    assert "rolling_20d_profitability_after_fee" not in challenger_compare_summary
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

    band_summaries = _as_object_dict(challenger_compare_summary.get("trader_window_band_eval_summaries"))
    band_20d = _as_object_dict(band_summaries.get("band_20d"))
    assert band_20d.get("profitability_after_fee") == pytest.approx(0.06)
    assert band_20d.get("turnover_cost_ratio") == pytest.approx(0.0013)
    assert (
        band_20d.get("profitability_after_fee_source")
        == "eval_metrics.profitability_after_fee_estimate.realistic_with_min_commission"
    )


def test_build_post_eval_gate_and_compare_payloads_populates_holding_days_from_episode_metrics() -> None:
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
                },
                {
                    "avg_holding_period": 6.0,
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

    assert "rolling_20d_profitability_after_fee" not in challenger_compare_summary
    holding_days = _as_object_dict(challenger_compare_summary.get("position_holding_days"))
    assert holding_days.get("status") == "ready"
    assert _as_int(holding_days.get("sample_count")) == 2
    assert _as_float(holding_days.get("mean")) == pytest.approx(5.0)
    assert _as_float(holding_days.get("p50")) == pytest.approx(5.0)


def test_apply_completed_manifest_metadata_preserves_trader_window_eval_summaries() -> None:
    manifest_metadata: dict[str, object] = {
        "observation_runtime_consistency": {"status": "pending", "failure_reason": "stub"}
    }
    runtime_metadata: dict[str, object] = {}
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

    manifest_compare_summary = _as_object_dict(out_manifest.get("compare_summary"))
    runtime_compare_summary = _as_object_dict(out_runtime.get("compare_summary"))
    manifest_windows = _as_object_dict(manifest_compare_summary.get("trader_window_eval_summaries"))
    runtime_windows = _as_object_dict(runtime_compare_summary.get("trader_window_eval_summaries"))
    manifest_window_10d = _as_object_dict(manifest_windows.get("window_10d"))
    manifest_window_20d = _as_object_dict(manifest_windows.get("window_20d"))
    runtime_window_60d = _as_object_dict(runtime_windows.get("window_60d"))
    assert manifest_window_10d.get("window_days") == 10
    assert manifest_window_20d.get("profitability_after_fee") == pytest.approx(0.05)
    assert runtime_window_60d.get("profitability_after_fee") == pytest.approx(0.06)
    promotion = _as_object_dict(out_manifest.get("promotion_decision"))
    assert str(promotion.get("model_gate_version") or "") == "rl_model_gate_v2"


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
            "promotion_metric_scope": "recent_fair25d",
            "promotion_candidate_selection_policy": "pre_registered_single_candidate",
            "smoke_repeat_runs": 1,
            "repeat_seed_stride": 3,
            "schedule_goal_summary": "补最小重复训练证据",
        },
        repeat_group_id="batchA:stable:formal",
    )

    assert len(plan) == 2
    first_plan = plan[0]
    second_plan = plan[1]
    assert isinstance(first_plan, dict)
    assert isinstance(second_plan, dict)
    assert _as_int(first_plan.get("seed") or 0) == 42
    assert _as_int(second_plan.get("seed") or 0) == 45
    first_meta = first_plan.get("extra_metadata")
    second_meta = second_plan.get("extra_metadata")
    assert isinstance(first_meta, dict)
    assert isinstance(second_meta, dict)
    assert int(first_meta.get("repeat_index") or 0) == 1
    assert int(second_meta.get("repeat_index") or 0) == 2
    assert str(first_meta.get("schedule_execution_context") or "") == "formal_repeat_1_of_2"
    assert str(second_meta.get("schedule_execution_context") or "") == "formal_repeat_2_of_2"
    assert first_meta.get("promotion_metric_scope") == "recent_fair25d"
    assert second_meta.get("promotion_metric_scope") == "recent_fair25d"
    assert first_meta.get("promotion_candidate_selection_policy") == "pre_registered_single_candidate"
    assert second_meta.get("promotion_candidate_selection_policy") == "pre_registered_single_candidate"
    assert str(first_plan.get("repeat_selection_mode") or "") == "new_pool"
    assert str(second_plan.get("repeat_selection_mode") or "") == "same_pool"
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
                    "registry_write_applied": True,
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

    assert _as_int(summary.get("repeat_runs_planned") or 0) == 2
    assert _as_int(summary.get("repeat_runs_completed") or 0) == 2
    assert _as_int(summary.get("successful_runs") or 0) == 2
    assert _as_int(summary.get("quality_gate_passed_runs") or 0) == 1
    assert _as_int(summary.get("evidence_gate_passed_runs") or 0) == 1
    assert _as_int(summary.get("promoted_runs") or 0) == 1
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
    assert _as_int(plan.get("long_cycle_window_days") or 0) == 120
    assert _as_int(plan.get("recent_adaptation_window_days") or 0) == 40
    assert _as_int(plan.get("current_market_window_days") or 0) == 20

    dates = pd.date_range("2025-01-01", periods=100, freq="D")
    df = pd.DataFrame({"close": list(range(100))}, index=dates)
    clipped_map, stats = _clip_symbol_map_to_recent_window(
        {"000001.SZ": df},
        keep_days=20,
        min_rows_required=10,
    )
    assert _as_int(stats.get("symbols") or 0) == 1
    assert _as_int(stats.get("rows_before") or 0) == 100
    assert _as_int(stats.get("rows_after") or 0) == 20
    assert len(clipped_map["000001.SZ"]) == 20


def test_select_algo_supports_minimal_algo_overrides() -> None:
    meta0: dict[str, object] = {}
    algo_cls, algo_cfg = _select_algo('stable', meta=meta0)
    assert algo_cls.__name__ == 'PPO'
    assert abs(_as_float(algo_cfg['gamma']) - 0.99) < 1e-9
    assert abs(_as_float(algo_cfg['ent_coef']) - 0.005) < 1e-9
    contract0 = meta0.get("algo_override_contract") if isinstance(meta0.get("algo_override_contract"), dict) else {}
    assert isinstance(contract0, dict)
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
    assert _as_int(diag.get("input_count") or 0) == 2
    assert _as_int(diag.get("output_count") or 0) == 1
    assert _as_int(diag.get("removed_missing_cyq_count") or 0) == 1
    assert _as_object_list(diag.get("removed_missing_cyq_sample") or []) == ["000002.SZ"]


def test_restrict_symbols_to_formal_universe_keeps_only_stock_pool_symbols() -> None:
    out, diag = _restrict_symbols_to_formal_universe(
        symbols=["000001.SZ", "000002.SZ", "000003.SZ", "000001.SZ"],
        allowed_symbols=["000001.SZ", "000003.SZ"],
        label="universe_formal_stock_pool",
    )

    assert out == ["000001.SZ", "000003.SZ"]
    assert _as_int(diag.get("input_count") or 0) == 3
    assert _as_int(diag.get("allowed_count") or 0) == 2
    assert _as_int(diag.get("output_count") or 0) == 2
    assert _as_int(diag.get("removed_count") or 0) == 1
    assert _as_object_list(diag.get("removed_sample") or []) == ["000002.SZ"]


def test_resolve_observation_profile_defaults_to_frozen_d1_profile() -> None:
    out = _resolve_observation_profile({})

    assert str(out.get("observation_profile") or "") == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert str(out.get("observation_schema_version") or "") == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert str(out.get("selector_source") or "") == "observation_profile"
    assert str(out.get("profile_alias_status") or "") == "exact"
    assert str(out.get("effective_profile") or "") == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert str(out.get("status") or "") == "exact"
    assert _as_object_dict(out.get("expected_switches") or {}) == {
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
    assert _as_object_dict(out.get("requested_switches") or {}) == {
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
        "enable_holding_age_context": False,
        "enable_execution_lot_context": False,
        "enable_execution_quantity_context": False,
    }


def test_assert_env_matches_observation_contract_rejects_feature_count_mismatch() -> None:
    import numpy as np
    from gymnasium import spaces

    class _StubEnv:
        def __init__(self) -> None:
            self.observation_space: object = spaces.Box(low=-np.inf, high=np.inf, shape=(32,), dtype=np.float32)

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
    assert _as_object_list(out.get("explicit_override_keys") or []) == ["enable_fundamental"]
    assert _as_object_dict(out.get("requested_switches") or {}) == {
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
        "enable_holding_age_context": False,
        "enable_execution_lot_context": False,
        "enable_execution_quantity_context": False,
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
    assert _as_object_list(out.get("explicit_override_keys") or []) == []
    assert _as_object_list(out.get("ignored_compat_only_keys") or []) == ["enable_sector_weak_moneyflow_features"]
    assert _as_object_dict(out.get("requested_switches") or {}) == {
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
        "enable_holding_age_context": False,
        "enable_execution_lot_context": False,
        "enable_execution_quantity_context": False,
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
    requested_switches = _as_object_dict(out.get("requested_switches") or {})
    assert requested_switches.get("enable_market_env_raw_facts") is True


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
    requested_switches = _as_object_dict(out.get("requested_switches") or {})
    assert requested_switches.get("enable_market_env_raw_facts") is True
    assert requested_switches.get("enable_market_env_raw_breadth") is True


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
    assert _as_object_list(out.get("explicit_override_keys") or []) == ["enable_distribution_risk_candidate_features"]
    requested_switches = _as_object_dict(out.get("requested_switches") or {})
    assert requested_switches.get("enable_distribution_risk_candidate_features") is True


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


@pytest.mark.parametrize("budgets,num_envs", [((8, 8), 1), ((3, 2), 1), ((3, 2), 2)])
def test_training_progress_preserves_real_rollout_steps_and_stage_origin(
    budgets: tuple[int, int], num_envs: int,
) -> None:
    from stable_baselines3 import PPO
    from stable_baselines3.common.vec_env import DummyVecEnv

    from tests.zservices.training.rl_training_runtime_env_test_helpers import (
        build_env_market_frame,
        build_single_symbol_env,
    )
    from zservices.training.rl_training_runtime_metadata import _build_completed_manifest_stages

    env = DummyVecEnv([
        lambda: build_single_symbol_env(build_env_market_frame(close=[10.0] * 45))
        for _ in range(num_envs)
    ])
    model = PPO("MlpPolicy", env, n_steps=8, batch_size=8, n_epochs=1, seed=7, device="cpu")
    payloads: list[dict[str, object]] = []
    timing: list[dict[str, object]] = []

    def write_progress(payload: dict[str, object]) -> None:
        payloads.append(payload)

    factory = _build_progress_callback_factory(
        write_progress=write_progress, utc_now_iso_fn=lambda: "2026-10-17T00:00:00Z",
        diagnostic_exceptions=(OSError,), write_every_steps=1,
    )

    def record_vector(stage_name: str, **values: object) -> None:
        timing.append({"stage": stage_name, **values})

    actual: list[int] = []
    try:
        for index, budget in enumerate(budgets):
            start = len(payloads)
            steps, _ = _run_training_stage_with_progress(
                model=model, stage_name=f"stage{index + 1}", stage_total=budget,
                overall_total=sum(budgets), base_offset=budgets[0] if index else 0,
                selection_mode="test", env_obj=env, write_progress=write_progress,
                record_timing=lambda *_args, **_kwargs: None,
                set_timing_segment=lambda *_args, **_kwargs: None,
                record_vector_env_stage=record_vector, progress_callback_factory=factory,
                reset_num_timesteps=index == 0,
            )
            actual.append(steps)
            stage_payloads = [row for row in payloads[start:] if "stage_progress" in row]
            assert _as_object_dict(stage_payloads[0]["stage_progress"])["timesteps_done"] == 0
            assert _as_object_dict(stage_payloads[-1]["stage_progress"])["timesteps_done"] == budget
            assert all(0 <= _as_float(_as_object_dict(row["stage_progress"])["percent"]) <= 100
                       for row in stage_payloads)
        expected = 8 * num_envs
        assert actual == [expected, expected]
        assert model.num_timesteps == sum(actual)
        assert [row["timesteps"] for row in timing] == actual
        stages = _build_completed_manifest_stages(
            stage1_steps=actual[0], stage2_steps=actual[1],
            stage1_budget_steps=budgets[0], stage2_budget_steps=budgets[1],
            broad_stats={}, fine_stats={}, model_key="unit-test", artifact_id="no-artifact",
        )
        assert _as_object_dict(stages["stage1"])["timesteps"] == expected
        assert _as_object_dict(stages["stage2"])["timesteps"] == expected
        assert _as_object_dict(stages["stage2"])["timesteps_budget"] == budgets[1]
        if budgets == (3, 2) and num_envs == 1:
            reference = PPO("MlpPolicy", env, n_steps=8, batch_size=8, n_epochs=1, seed=7, device="cpu")
            reference.learn(total_timesteps=budgets[0])
            reference.learn(total_timesteps=budgets[1], reset_num_timesteps=False)
            expected_state = reference.policy.state_dict()
            for name, parameter in model.policy.state_dict().items():
                assert parameter.equal(expected_state[name]), name
    finally:
        env.close()


def test_training_progress_incomplete_stage_uses_actual_counter_origin() -> None:
    from stable_baselines3.common.callbacks import BaseCallback

    payloads: list[dict[str, object]] = []

    def write_progress(payload: dict[str, object]) -> None:
        payloads.append(payload)

    factory = _build_progress_callback_factory(
        write_progress=write_progress, utc_now_iso_fn=lambda: "2026-10-17T00:00:00Z",
        diagnostic_exceptions=(OSError,),
    )
    callback = factory(stage="stage2", stage_total=8, overall_total=11, base_offset=3)
    assert isinstance(callback, BaseCallback)
    callback.num_timesteps = 99
    callback._on_training_start()
    callback.num_timesteps = 101
    callback._on_training_end()
    final = payloads[-1]
    assert _as_object_dict(final["stage_progress"])["timesteps_done"] == 2
    assert _as_object_dict(final["overall"])["timesteps_done"] == 5


