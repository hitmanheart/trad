"""
Path: tests/zservices/rl_training_runtime_test_support.py
File: rl_training_runtime_test_support.py
Role: shared fixtures and helpers for split trader RL training runtime tests
"""

from __future__ import annotations

# This module intentionally re-exports runtime symbols for split tests that use import *.
# ruff: noqa: F401,I001

import json
import logging
from collections.abc import Generator
from pathlib import Path

import pandas as pd
import pytest
import zservices.training.rl_training_runtime as rl_runtime

from share.contracts.model_version_contracts import (
    POLICY_RAW_EQUAL_SEAT_PER_SEAT_CAPITAL,
    RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE,
    RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE,
    RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    RL_OBSERVATION_SCHEMA_VERSION_LEGACY,
    RL_REWARD_MODE_FORMAL,
    RL_REWARD_MODE_LOG_RETURN,
    RL_REWARD_MODE_NET_FEE,
    get_formal_rl_observation_schema_version,
)
from zservices.training.rl_training_runtime import (
    _acquire_runtime_process_lock_with_retry,
    _build_bootstrap_incumbent_registry_lock_path,
    _build_eval_compare_summary,
    _build_latest_seat_shadow_observation,
    _build_market_env_preflight_summary,
    _reconcile_market_env_preflight_effective_state,
    _normalize_reward_mode,
    _resolve_vector_env_runtime_config,
    _assert_env_matches_observation_contract,
    _assert_observation_vector_matches_contract,
    _filter_symbols_for_local_d1_features,
    _build_action_space_identity,
    _build_bootstrap_incumbent_registry_path,
    _evaluate_registry_write_gate,
    _get_rl_training_prepared_cache_dir,
    _build_incumbent_registry_lock_path,
    _build_training_repeat_plan,
    _build_curriculum_window_plan,
    _apply_observation_schema_lifecycle_promotion_guard,
    _evaluate_promotion_decision,
    _evaluate_bootstrap_incumbent_decision,
    _compute_compare_score,
    _resolve_incumbent_candidate,
    _resolve_shadow_reset_policy,
    _resolve_forced_continue_candidate,
    _resolve_observation_profile,
    _should_replace_bootstrap_incumbent,
    _summarize_training_repeat_results,
    _restrict_symbols_to_formal_universe,
    _SeatPortfolioEnv,
    _select_algo,
    _clip_symbol_map_to_recent_window,
    _write_rl_training_prepared_cache_pickle,
    run_scheduled_trader_rl_training_job,
)
from zservices.training.rl_training_runtime_incumbent import _should_exclude_fallback_incumbent_from_compare

RL_TRAINING_TEST_SUPPORT_CALLBACK_EXCEPTIONS = (
    AttributeError,
    RuntimeError,
    TypeError,
    ValueError,
)


class _FastFakeAlgo:
    def __init__(self, _policy, env, **_kwargs) -> None:
        self.env = env
        self.num_timesteps = 0

    def learn(self, total_timesteps: int, callback=None, reset_num_timesteps: bool = True):
        total_timesteps = int(total_timesteps or 0)
        if reset_num_timesteps:
            self.num_timesteps = 0
        if callback is not None:
            try:
                callback.num_timesteps = int(self.num_timesteps)
                callback._on_training_start()
                if hasattr(callback, "_on_rollout_start"):
                    callback._on_rollout_start()
                callback.num_timesteps = int(self.num_timesteps) + int(total_timesteps)
                callback._on_step()
                if hasattr(callback, "_on_rollout_end"):
                    callback._on_rollout_end()
                callback._on_training_end()
            except RL_TRAINING_TEST_SUPPORT_CALLBACK_EXCEPTIONS:
                pass
        self.num_timesteps = int(self.num_timesteps) + int(total_timesteps)
        return self

    def set_env(self, env) -> None:
        self.env = env

    def get_env(self):
        return self

    def seed(self, seed: int) -> list[int]:
        self.bound_environment_seed = int(seed)
        return [int(seed)]

    def predict(self, _observation, state=None, episode_start=None, deterministic: bool = True):
        import numpy as np

        _ = episode_start, deterministic
        action_space = getattr(self.env, "action_space", None)
        num_envs = int(getattr(self.env, "num_envs", 1) or 1)
        if hasattr(action_space, "n"):
            action = np.zeros((num_envs,), dtype=int) if num_envs > 1 else 0
            return action, state
        shape = tuple(getattr(action_space, "shape", ()) or ())
        base = np.zeros(shape, dtype=np.float32)
        action = np.repeat(base[None, ...], num_envs, axis=0) if num_envs > 1 else base
        return action, state


def _install_fast_training_stub(monkeypatch) -> None:
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._select_algo",
        lambda *_args, **_kwargs: (_FastFakeAlgo, {}),
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.ModelArtifactStore.save_model",
        lambda self, *, model_key, model_obj, metadata=None: f"{model_key}__fake_artifact",
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.ModelArtifactStore.update_metadata",
        lambda self, *, artifact_id, metadata: None,
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.ModelArtifactStore.load_model",
        lambda self, *, artifact_id: _FastFakeAlgo("MlpPolicy", None),
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._copy_policy_state",
        lambda *_args, **_kwargs: None,
    )


@pytest.fixture(autouse=True)
def _stub_formal_universe_loader(monkeypatch) -> None:
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._load_universe_symbols_from_stock_pool",
        lambda: [],
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_data._load_universe_symbols_from_stock_pool",
        lambda: [],
    )


@pytest.fixture(autouse=True)
def _suppress_risk_manager_warning_noise() -> Generator[None]:
    logger = logging.getLogger("risk_manager")
    old_level = logger.level
    logger.setLevel(logging.ERROR)
    try:
        yield
    finally:
        logger.setLevel(old_level)


def _write_stock_daily_csv(path: Path, symbol: str, *, n: int = 220) -> None:
    dates = pd.date_range("2025-01-01", periods=int(n), freq="D")
    close = pd.Series(range(10, 10 + int(n)), index=dates, dtype=float)
    df = pd.DataFrame(
        {
            "symbol": symbol,
            "date": dates.date.astype(str),
            "open": close * 1.0,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "volume": 1000.0,
            "amount": 1000.0,
        }
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)


def _write_candidate_symbols_by_trader(
    runtime_dir: Path,
    candidate_symbols_by_trader: dict[str, list[str]],
    *,
    as_of_date: str = "2026-04-18",
) -> Path:
    runtime_dir.mkdir(parents=True, exist_ok=True)
    path = runtime_dir / "candidate_symbols_by_trader.json"
    path.write_text(
        json.dumps(
            {
                "request": {
                    "as_of_date": str(as_of_date),
                    "trader_types": sorted(candidate_symbols_by_trader),
                },
                "candidate_symbols_by_trader": candidate_symbols_by_trader,
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    return path


def _prepare_training_runtime_fixture(
    tmp_path: Path,
    *,
    symbols: list[str] | None = None,
    candidate_symbols_by_trader: dict[str, list[str]] | None = None,
    candidate_snapshot_as_of_date: str = "2026-04-18",
) -> tuple[Path, Path, list[str]]:
    symbols_eff = list(symbols or ["000001.SZ", "000002.SZ"])
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"
    calendar_path = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    calendar_path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "cal_date": pd.date_range("2025-01-01", periods=220, freq="D").strftime("%Y%m%d"),
            "is_open": 1,
        }
    ).to_csv(calendar_path, index=False)
    for sym in symbols_eff:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)
    if candidate_symbols_by_trader is not None:
        _write_candidate_symbols_by_trader(
            runtime_dir,
            candidate_symbols_by_trader,
            as_of_date=candidate_snapshot_as_of_date,
        )
    return data_root, runtime_dir, symbols_eff


def _build_training_runtime_metadata(
    *,
    runtime_dir: Path,
    data_root: Path,
    universe_symbols: list[str],
    stage1_timesteps: int = 24,
    stage2_timesteps: int = 12,
    eval_episodes: int = 1,
    window_size: int = 20,
    initial_balance: float = POLICY_RAW_EQUAL_SEAT_PER_SEAT_CAPITAL,
    seed: int = 123,
    extra_metadata: dict | None = None,
) -> dict:
    metadata = {
        "runtime_dir": str(runtime_dir),
        "data_root": str(data_root),
        "universe_symbols": list(universe_symbols),
        "as_of_date": "2026-04-18",
        "max_broad_symbols": len(universe_symbols),
        "max_fine_symbols": len(universe_symbols),
        "stage1_timesteps": int(stage1_timesteps),
        "stage2_timesteps": int(stage2_timesteps),
        "eval_episodes": int(eval_episodes),
        "window_size": int(window_size),
        "initial_balance": float(initial_balance),
        "seed": int(seed),
    }
    explicit_metadata = extra_metadata or {}
    schema = explicit_metadata.get("observation_schema_version") or explicit_metadata.get("observation_profile")
    if schema not in (
        RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE,
        RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE,
    ):
        metadata.update(enable_sector_features=False, enable_cyq_features=False)
    metadata.update(extra_metadata or {})
    return metadata


def _run_training_runtime_job(
    *,
    trader_type: str,
    runtime_dir: Path,
    data_root: Path,
    universe_symbols: list[str],
    window_days: int = 90,
    trigger_source: str = "test",
    stage1_timesteps: int = 24,
    stage2_timesteps: int = 12,
    eval_episodes: int = 1,
    window_size: int = 20,
    initial_balance: float = POLICY_RAW_EQUAL_SEAT_PER_SEAT_CAPITAL,
    seed: int = 123,
    extra_metadata: dict | None = None,
) -> dict:
    metadata_extra = dict(extra_metadata or {})
    metadata_extra.setdefault(
        "observation_schema_version",
        get_formal_rl_observation_schema_version(trader_type),
    )
    return run_scheduled_trader_rl_training_job(
        trader_type=trader_type,
        window_days=int(window_days),
        trigger_source=trigger_source,
        market_env_judge=object(),
        extra_metadata=_build_training_runtime_metadata(
            runtime_dir=runtime_dir,
            data_root=data_root,
            universe_symbols=universe_symbols,
            stage1_timesteps=stage1_timesteps,
            stage2_timesteps=stage2_timesteps,
            eval_episodes=eval_episodes,
            window_size=window_size,
            initial_balance=initial_balance,
            seed=seed,
            extra_metadata=metadata_extra,
        ),
    )


def _load_manifest_from_result(res: dict) -> tuple[Path, dict]:
    manifest_path = Path(str(res.get("manifest_path")))
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert isinstance(manifest, dict)
    return manifest_path, manifest


def _manifest_metadata(manifest: dict) -> dict:
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    assert isinstance(meta, dict)
    return meta


def _manifest_compare(manifest: dict) -> dict:
    compare = (manifest.get("metrics") or {}).get("compare") if isinstance(manifest, dict) else {}
    assert isinstance(compare, dict)
    return compare


def _build_incumbent_registry_row(
    *,
    trader_type: str,
    run_result: dict,
    manifest: dict,
    manifest_path: Path | None = None,
    as_of_date: str = "2026-03-17",
    promotion_decision: dict | None = None,
) -> dict:
    meta = _manifest_metadata(manifest)
    compare = _manifest_compare(manifest)
    return {
        "artifact_id": str(run_result.get("artifact_id") or ""),
        "trader_type": trader_type,
        "as_of_date": str(run_result.get("as_of_date") or as_of_date),
        "manifest_path": str((manifest_path.as_posix() if manifest_path is not None else run_result.get("manifest_path")) or ""),
        "signature": dict((meta or {}).get("model_compatibility_signature") or {}),
        "summary": dict((compare or {}).get("challenger_summary") or {}),
        "compare_score": float((compare or {}).get("challenger_score") or 0.0),
        "promotion_decision": dict(
            promotion_decision
            or {
                "decision": "promote_initial_incumbent",
                "promoted": True,
            }
        ),
        "updated_at_utc": f"{as_of_date}T00:00:00Z",
    }


def _write_incumbent_registry(
    runtime_dir: Path,
    *,
    trader_type: str,
    run_result: dict,
    manifest: dict,
    manifest_path: Path | None = None,
    as_of_date: str = "2026-03-17",
    promotion_decision: dict | None = None,
) -> Path:
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_at_utc": f"{as_of_date}T00:00:00Z",
                "incumbents": {
                    trader_type: _build_incumbent_registry_row(
                        trader_type=trader_type,
                        run_result=run_result,
                        manifest=manifest,
                        manifest_path=manifest_path,
                        as_of_date=as_of_date,
                        promotion_decision=promotion_decision,
                    )
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return registry_path


def _load_incumbent_registry_row(registry_path: Path, trader_type: str) -> dict:
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    incumbents = registry.get("incumbents") if isinstance(registry, dict) else {}
    row = incumbents.get(trader_type) if isinstance(incumbents, dict) else {}
    assert isinstance(row, dict)
    return row


def _run_training_and_seed_incumbent_registry(
    *,
    trader_type: str,
    runtime_dir: Path,
    data_root: Path,
    universe_symbols: list[str],
    window_days: int = 90,
    trigger_source: str = "test",
    stage1_timesteps: int = 24,
    stage2_timesteps: int = 12,
    eval_episodes: int = 1,
    window_size: int = 20,
    initial_balance: float = POLICY_RAW_EQUAL_SEAT_PER_SEAT_CAPITAL,
    seed: int = 123,
    extra_metadata: dict | None = None,
    registry_as_of_date: str = "2026-03-17",
    promotion_decision: dict | None = None,
    include_manifest_path: bool = False,
) -> tuple[dict, Path, dict, Path]:
    first = _run_training_runtime_job(
        trader_type=trader_type,
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=universe_symbols,
        window_days=window_days,
        trigger_source=trigger_source,
        stage1_timesteps=stage1_timesteps,
        stage2_timesteps=stage2_timesteps,
        eval_episodes=eval_episodes,
        window_size=window_size,
        initial_balance=initial_balance,
        seed=seed,
        extra_metadata=extra_metadata,
    )
    assert first.get("success") is True
    first_manifest_path, first_manifest = _load_manifest_from_result(first)
    registry_path = _write_incumbent_registry(
        runtime_dir,
        trader_type=trader_type,
        run_result=first,
        manifest=first_manifest,
        manifest_path=first_manifest_path if include_manifest_path else None,
        as_of_date=registry_as_of_date,
        promotion_decision=promotion_decision,
    )
    return first, first_manifest_path, first_manifest, registry_path


def _build_stable_shadow_reset_metadata(
    *,
    allow_stable_shadow_reset: bool = False,
    shadow_reset_stage1_timesteps: int = 30,
    shadow_reset_stage2_timesteps: int = 14,
) -> dict:
    metadata = {
        "shadow_reset_enabled": True,
        "shadow_reset_min_spacing_runs": 1,
        "shadow_reset_trigger_no_promotion_streak": 1,
        "shadow_reset_trigger_regression_streak": 1,
        "shadow_reset_trigger_quality_fail_streak": 1,
        "shadow_reset_stage1_timesteps": int(shadow_reset_stage1_timesteps),
        "shadow_reset_stage2_timesteps": int(shadow_reset_stage2_timesteps),
        "shadow_reset_trigger_fine_symbol_overlap_min": 1.0,
    }
    if allow_stable_shadow_reset:
        metadata["allow_stable_shadow_reset"] = True
    return metadata


def _build_smoke_continue_disabled_metadata(
    *,
    stage1_timesteps: int = 16,
    stage2_timesteps: int = 8,
    cold_start_stage1_timesteps: int = 1000,
    cold_start_stage2_timesteps: int = 500,
) -> dict:
    return {
        "stage1_timesteps": int(stage1_timesteps),
        "stage2_timesteps": int(stage2_timesteps),
        "cold_start_stage1_timesteps": int(cold_start_stage1_timesteps),
        "cold_start_stage2_timesteps": int(cold_start_stage2_timesteps),
        "disable_incumbent_continue": True,
        "registry_write_enabled": False,
        "schedule_mode": "smoke",
    }


def _build_bootstrap_incumbent_registry_row(
    *,
    trader_type: str,
    run_result: dict,
    manifest: dict,
    as_of_date: str = "2026-03-18",
    bootstrap_decision: dict | None = None,
) -> dict:
    meta = _manifest_metadata(manifest)
    compare = _manifest_compare(manifest)
    return {
        "artifact_id": str(run_result.get("artifact_id") or ""),
        "trader_type": trader_type,
        "as_of_date": str(as_of_date),
        "manifest_path": str(run_result.get("manifest_path") or ""),
        "signature": dict((meta or {}).get("model_compatibility_signature") or {}),
        "summary": dict((compare or {}).get("challenger_summary") or {}),
        "compare_score": float((compare or {}).get("challenger_score") or 0.0),
        "bootstrap_decision": dict(
            bootstrap_decision
            or {
                "decision": "skip_bootstrap_incumbent",
                "recorded": False,
                "reason": "bootstrap_registry_retired_from_mainline",
            }
        ),
        "updated_at_utc": f"{as_of_date}T00:00:00Z",
    }


def _write_bootstrap_incumbent_registry(
    runtime_dir: Path,
    *,
    incumbents: dict[str, dict],
    updated_at_utc: str = "2026-03-18T00:00:00Z",
) -> Path:
    bootstrap_registry_path = _build_bootstrap_incumbent_registry_path(runtime_dir)
    bootstrap_registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_at_utc": str(updated_at_utc),
                "incumbents": dict(incumbents),
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return bootstrap_registry_path


def _build_formal_fallback_continue_blocked_metadata() -> dict:
    return {
        "schedule_mode": "formal",
    }


def _build_research_only_fallback_compare_metadata(
    *,
    optimization_pack_id: str = "opportunistic_algo_tune_fallback_compare_cut",
) -> dict:
    return {
        "schedule_mode": "smoke",
        "registry_write_enabled": False,
        "training_release_lane": "research_only",
        "request_purpose": "optuna_research",
        "disable_incumbent_continue": True,
        "optimization_lane": "algo_tune",
        "optimization_pack_id": str(optimization_pack_id),
    }


def _build_fallback_incumbent_candidate(
    *,
    trader_type: str,
    run_result: dict,
    manifest: dict,
    manifest_path: Path | None = None,
    as_of_date: str,
) -> dict:
    return _build_incumbent_registry_row(
        trader_type=trader_type,
        run_result=run_result,
        manifest=manifest,
        manifest_path=manifest_path,
        as_of_date=as_of_date,
    )


def _install_fallback_incumbent_candidate(monkeypatch, *, candidate: dict) -> None:
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.find_best_incumbent_model",
        lambda *args, **kwargs: dict(candidate),
    )


def _write_bootstrap_registry_candidate(
    runtime_dir: Path,
    *,
    trader_type: str,
    artifact_id: str,
    manifest_path: str,
    signature: dict,
    compare_score: float,
    updated_at_utc: str = "2026-03-20T00:00:00Z",
) -> Path:
    return _write_bootstrap_incumbent_registry(
        runtime_dir,
        updated_at_utc=updated_at_utc,
        incumbents={
            trader_type: {
                "artifact_id": str(artifact_id),
                "trader_type": trader_type,
                "manifest_path": str(manifest_path),
                "signature": dict(signature),
                "compare_score": float(compare_score),
            }
        },
    )


def _install_raw_fallback_candidate(
    monkeypatch,
    *,
    artifact_id: str,
    manifest_path: str,
    signature: dict,
    compare_score: float,
) -> None:
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.find_best_incumbent_model",
        lambda *args, **kwargs: {
            "artifact_id": str(artifact_id),
            "manifest_path": str(manifest_path),
            "signature": dict(signature),
            "compare_score": float(compare_score),
        },
    )


def _write_formal_no_write_manifest(
    manifest_path: Path,
    *,
    registry_write_enabled: bool = False,
    observation_schema_lifecycle: str = "formal",
) -> Path:
    manifest_path.write_text(
        json.dumps(
            {
                "metadata": {
                    "registry_write_enabled": bool(registry_write_enabled),
                    "observation_schema_lifecycle": str(observation_schema_lifecycle),
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return manifest_path


def _write_registry_incumbent_row(
    runtime_dir: Path,
    *,
    trader_type: str,
    artifact_id: str,
    manifest_path: str,
    signature: dict,
    summary: dict,
    compare_score: float,
    updated_at_utc: str = "2026-03-20T00:00:00Z",
) -> Path:
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_at_utc": str(updated_at_utc),
                "incumbents": {
                    trader_type: {
                        "artifact_id": str(artifact_id),
                        "manifest_path": str(manifest_path),
                        "signature": dict(signature),
                        "summary": dict(summary),
                        "compare_score": float(compare_score),
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return registry_path


__all__ = [name for name in globals() if not name.startswith("__")]
