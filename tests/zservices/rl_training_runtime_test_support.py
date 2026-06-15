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
from pathlib import Path

import pandas as pd
import pytest
import zservices.training.rl_training_runtime as rl_runtime

from share.contracts.model_version_contracts import (
    RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    RL_OBSERVATION_SCHEMA_VERSION_LEGACY,
    RL_REWARD_MODE_FORMAL,
    RL_REWARD_MODE_LOG_RETURN,
    RL_REWARD_MODE_NET_FEE,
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
def _suppress_risk_manager_warning_noise() -> None:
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


def _prepare_training_runtime_fixture(
    tmp_path: Path,
    *,
    symbols: list[str] | None = None,
    candidate_symbols_by_trader: dict[str, list[str]] | None = None,
) -> tuple[Path, Path, list[str]]:
    symbols_eff = list(symbols or ["000001.SZ", "000002.SZ"])
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"
    for sym in symbols_eff:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)
    if candidate_symbols_by_trader is not None:
        runtime_dir.mkdir(parents=True, exist_ok=True)
        (runtime_dir / "candidate_symbols_by_trader.json").write_text(
            json.dumps(
                {"candidate_symbols_by_trader": candidate_symbols_by_trader},
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
    return data_root, runtime_dir, symbols_eff


__all__ = [name for name in globals() if not name.startswith("__")]
