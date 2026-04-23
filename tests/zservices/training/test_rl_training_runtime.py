"""
Path: tests/zservices/training/test_rl_training_runtime.py
Role: minimal contract test for trader RL training runtime (facts-only, local inputs)
"""

from __future__ import annotations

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
    _evaluate_promotion_decision,
    _evaluate_bootstrap_incumbent_decision,
    _compute_compare_score,
    _MultiSymbolTradingEnv,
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
                callback.num_timesteps = int(self.num_timesteps) + int(total_timesteps)
                callback._on_step()
                callback._on_training_end()
            except Exception:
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


@pytest.fixture(autouse=True)
def _stub_formal_universe_loader(monkeypatch) -> None:
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._load_universe_symbols_from_stock_pool",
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


def test_seat_portfolio_env_net_fee_reward_subtracts_rate_only_fee() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        reward_mode="log_return_net_fee",
        turnover_penalty_coef=0.0,
        invalid_action_penalty=0.0,
    )

    _obs, info = env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    assert list(info.get("symbols") or []) == ["000001.SZ"]
    _obs2, reward, _terminated, _truncated, step_info = env.step(np.asarray([1], dtype=int))

    trades = [t for t in list(step_info.get("trades") or []) if isinstance(t, dict) and bool(t.get("executed"))]
    assert len(trades) == 1
    executed_value = float(trades[0].get("value") or 0.0)
    expected_fee = max(executed_value * 0.00018, 5.0)
    assert str(step_info.get("fee_reward_model") or "") == "broker_min5_v1"
    assert abs(float(step_info.get("estimated_fee_value") or 0.0) - expected_fee) < 1e-9
    assert abs(float(step_info.get("estimated_fee_ratio") or 0.0) - (expected_fee / 10_000.0)) < 1e-12
    assert abs(float(reward) - (-(expected_fee / 10_000.0))) < 1e-12


def test_seat_portfolio_env_applies_light_holding_count_penalty_and_records_summary() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        reward_mode="log_return",
        preferred_holding_count_min=1,
        preferred_holding_count_max=1,
        holding_count_penalty_coef=0.01,
    )

    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    _obs2, reward, _terminated, _truncated, step_info = env.step(np.asarray([0], dtype=int))

    summary = dict(step_info.get("holding_style_summary") or {})
    assert summary["band_status"] == "below_min"
    assert summary["current_holding_count"] == 0
    assert summary["holding_count_distance"] == 1
    assert abs(float(step_info.get("holding_count_penalty") or 0.0) - 0.01) < 1e-9
    assert float(reward) < 0.0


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


def test_rl_training_runtime_writes_manifest_and_history(tmp_path: Path) -> None:
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        candidate_symbols_by_trader={"opportunistic": ["000001.SZ", "000002.SZ"]},
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 64,
            "stage2_timesteps": 32,
            "eval_episodes": 2,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
        },
    )

    assert res.get("success") is True
    manifest_path = Path(str(res.get("manifest_path")))
    assert manifest_path.exists()
    history_path = Path(str(res.get("history_path")))
    assert history_path.exists()
    assert res.get("artifact_id")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    metrics = manifest.get("metrics") if isinstance(manifest, dict) else {}
    quality_gate = metrics.get("quality_gate") if isinstance(metrics, dict) else {}
    eval_metrics = metrics.get("eval") if isinstance(metrics.get("eval"), dict) else {}
    observation_contract = (meta or {}).get("observation_contract") if isinstance(meta, dict) else {}
    observation_runtime_consistency = (
        (meta or {}).get("observation_runtime_consistency") if isinstance(meta, dict) else {}
    )
    shadow_path = Path(str((meta or {}).get("learned_fields_artifact_path") or ""))
    assert shadow_path.exists()
    assert isinstance(quality_gate, dict)
    assert "passed" in quality_gate
    assert "reasons" in quality_gate
    assert str(quality_gate.get("win_rate_metric_name") or "") == "positive_day_rate"
    assert "positive_day_rate_mean" in quality_gate
    assert "trade_win_rate_mean" in quality_gate
    assert isinstance(eval_metrics, dict)
    assert "positive_day_rate_mean" in eval_metrics
    assert "trade_win_rate_mean" in eval_metrics
    sell_diag = eval_metrics.get("sell_execution_diagnostics") if isinstance(eval_metrics, dict) else {}
    assert isinstance(sell_diag, dict)
    assert "trade_win_rate_mean" in sell_diag
    assert "sell_profit_trade_count_mean" in sell_diag
    assert "sell_loss_trade_count_mean" in sell_diag
    assert str((meta or {}).get("optimization_lane") or "") == "baseline"
    assert str((meta or {}).get("optimization_pack_id") or "").startswith("baseline__stable__")
    assert str((meta or {}).get("compare_baseline_source") or "") != ""
    assert str((meta or {}).get("optimization_summary_line") or "").startswith("优化类型=基线续训｜")
    assert str((meta or {}).get("observation_profile") or "") == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert str((meta or {}).get("observation_profile_effective") or "") == f"custom_from_{RL_OBSERVATION_SCHEMA_VERSION_FORMAL}"
    assert str((meta or {}).get("observation_profile_status") or "") == "explicit_flag_override"
    assert str((meta or {}).get("observation_schema_version") or "") == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert str((meta or {}).get("observation_schema_lifecycle") or "") == "formal"
    assert bool((meta or {}).get("observation_schema_history_only")) is False
    assert str((meta or {}).get("feature_set_id") or "") == (
        f"{RL_OBSERVATION_SCHEMA_VERSION_FORMAL}__tech21__fund0__sector0__cyq0__market6__behavior5__portfolio5"
    )
    assert str((meta or {}).get("observation_builder_id") or "") == "stable_trading_env_v6"
    assert isinstance(observation_contract, dict)
    assert int(observation_contract.get("feature_count") or 0) == 37
    assert int(((observation_contract.get("feature_group_counts") or {}).get("technical") or 0)) == 21
    assert int(((observation_contract.get("feature_group_counts") or {}).get("market_env") or 0)) == 6
    assert int(((observation_contract.get("feature_group_counts") or {}).get("market_env_probe") or 0)) == 0
    assert int(((observation_contract.get("feature_group_counts") or {}).get("stock_behavior") or 0)) == 5
    assert int(((observation_contract.get("feature_group_counts") or {}).get("portfolio") or 0)) == 5
    assert isinstance(observation_runtime_consistency, dict)
    assert observation_runtime_consistency.get("status") == "ok"
    entries = observation_runtime_consistency.get("entries")
    assert isinstance(entries, list)
    assert len(entries) >= 3
    assert {str(item.get("stage") or "") for item in entries} >= {"stage1_train_env", "stage2_train_env", "eval_env"}
    runtime_timing = (meta or {}).get("runtime_timing") if isinstance(meta, dict) else {}
    segments = (runtime_timing or {}).get("segments") if isinstance(runtime_timing, dict) else {}
    assert isinstance(runtime_timing, dict)
    assert str(runtime_timing.get("started_at_utc") or "").endswith("Z")
    assert isinstance(segments, dict)
    for key in (
        "selection_broad_load",
        "selection_and_data_prep_total",
        "warm_start_total",
        "stage1_learn",
        "stage1_progress_write",
        "stage2_env_build",
        "stage2_contract_checks",
        "stage2_set_env",
        "stage2_learn",
        "stage2_progress_write",
        "eval_total",
        "artifact_save",
        "learning_fields_shadow",
        "total_runtime",
    ):
        seg = segments.get(key)
        assert isinstance(seg, dict)
        assert float(seg.get("seconds") or 0.0) >= 0.0
    shadow = json.loads(shadow_path.read_text(encoding="utf-8"))
    assert shadow.get("mode") == "shadow"
    assert shadow.get("trader_type") == "stable"
    assert shadow.get("run_id") == manifest.get("run_id")
    symbols_payload = shadow.get("symbols") if isinstance(shadow.get("symbols"), dict) else {}
    assert isinstance(symbols_payload, dict)
    assert symbols_payload
    first = symbols_payload.get("000001.SZ") or next(iter(symbols_payload.values()))
    assert isinstance(first, dict)
    assert "trader_intended_target_position" in first
    assert "urgency" in first
    assert str(first.get("observation_schema_version") or "") == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert str(first.get("feature_set_id") or "") == (
        f"{RL_OBSERVATION_SCHEMA_VERSION_FORMAL}__tech21__fund0__sector0__cyq0__market6__behavior5__portfolio5"
    )


@pytest.mark.slow
@pytest.mark.timeout(300)
def test_rl_training_runtime_records_dummy_vector_env_manifest(tmp_path: Path) -> None:
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        candidate_symbols_by_trader={"stable": ["000001.SZ", "000002.SZ"]},
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 64,
            "stage2_timesteps": 32,
            "eval_episodes": 2,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 2,
            "vector_env_enabled": True,
            "vector_env_backend": "dummy",
            "vector_env_num_envs": 2,
            "vector_env_mode": "diagnostic_only",
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    assert isinstance(meta, dict)

    vector_env = meta.get("vector_env")
    assert isinstance(vector_env, dict)
    assert vector_env.get("enabled_requested") is True
    assert vector_env.get("enabled_effective") is True
    assert str(vector_env.get("backend_effective") or "") == "dummy"
    assert int(vector_env.get("num_envs_effective") or 0) == 2
    assert str(vector_env.get("mode") or "") == "diagnostic_only"

    vector_consistency = meta.get("vector_env_consistency")
    assert isinstance(vector_consistency, dict)
    assert vector_consistency.get("observation_contract_check_passed") is True
    assert vector_consistency.get("action_space_contract_check_passed") is True

    runtime_timing = meta.get("runtime_timing")
    assert isinstance(runtime_timing, dict)
    vector_timing = runtime_timing.get("vector_env")
    assert isinstance(vector_timing, dict)
    assert float(vector_timing.get("env_build_sec") or 0.0) >= 0.0
    assert float(vector_timing.get("learn_wall_time_sec") or 0.0) > 0.0
    assert float(vector_timing.get("eval_wall_time_sec") or 0.0) >= 0.0
    assert float(vector_timing.get("steps_per_sec") or 0.0) > 0.0

    stage_breakdown = vector_timing.get("stage_breakdown")
    assert isinstance(stage_breakdown, dict)
    assert str(((stage_breakdown.get("stage1") or {}).get("env_class")) or "") == "DummyVecEnv"
    assert int(((stage_breakdown.get("stage1") or {}).get("num_envs")) or 0) == 2
    assert str(((stage_breakdown.get("stage2") or {}).get("env_class")) or "") == "DummyVecEnv"
    assert int(((stage_breakdown.get("stage2") or {}).get("num_envs")) or 0) == 2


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


def test_seat_portfolio_env_reuses_market_state_cache_within_same_step(monkeypatch) -> None:
    import numpy as np
    from strategies.ai_traders import trader_stable as trader_stable_mod

    dates = pd.date_range("2025-01-01", periods=80, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    call_counter = {"count": 0}
    original_get_state = trader_stable_mod.TradingEnv._get_state

    def _wrapped_get_state(self, *args, **kwargs):
        call_counter["count"] += 1
        return original_get_state(self, *args, **kwargs)

    monkeypatch.setattr(trader_stable_mod.TradingEnv, "_get_state", _wrapped_get_state)

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )

    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._clear_runtime_observation_caches()
    call_counter["count"] = 0

    env._build_state()
    env._build_state()
    assert call_counter["count"] == 1

    env._current_step = 1
    env._build_state()
    assert call_counter["count"] == 2


def test_seat_portfolio_env_build_state_reuses_symbol_runtime_view_within_single_call(monkeypatch) -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=80, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )

    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._positions["000001.SZ"] = 100.0
    env._avg_costs["000001.SZ"] = 10.0
    env._purchase_dates["000001.SZ"] = [(pd.Timestamp("2025-01-10"), 100.0)]

    sellable_counter = {"count": 0}
    risk_counter = {"count": 0}
    original_get_sellable_shares = env._get_sellable_shares
    original_risk_check = env._risk_manager.check_stop_loss_take_profit

    def _wrapped_get_sellable_shares(*args, **kwargs):
        sellable_counter["count"] += 1
        return original_get_sellable_shares(*args, **kwargs)

    def _wrapped_risk_check(*args, **kwargs):
        risk_counter["count"] += 1
        return original_risk_check(*args, **kwargs)

    monkeypatch.setattr(env, "_get_sellable_shares", _wrapped_get_sellable_shares)
    monkeypatch.setattr(env._risk_manager, "check_stop_loss_take_profit", _wrapped_risk_check)

    env._build_state()

    assert sellable_counter["count"] == 1
    assert risk_counter["count"] == 1


def test_rl_training_runtime_manifest_records_sector_env_calibration_snapshot(tmp_path: Path, monkeypatch) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"
    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )

    class _FakeSectorProvider:
        def __init__(self, udm) -> None:  # noqa: ANN001
            self._udm = udm

        def prepare_range(self, *, start_date, end_date, member_date=None) -> None:  # noqa: ANN001
            _ = start_date, end_date, member_date

        def diagnostics(self) -> dict[str, object]:
            return {
                "member_snapshot_fallback_used": False,
                "member_snapshot_earliest_anchor_used": False,
                "member_snapshot_requested_date": "20260101",
                "member_snapshot_effective_date": "20260101",
            }

        def attach_sector_features_to_stock_df(self, *, stock_df, con_code, member_date=None):  # noqa: ANN001
            out = stock_df.copy()
            out["sector_pct_change"] = 0.1
            out["sector_turnover_rate"] = 0.2
            out["sector_count"] = 1.0
            out["industry_net_amount"] = 1.0
            out["industry_net_amount_rate"] = 0.1
            out["concept_net_amount"] = 0.5
            out["concept_net_amount_rate"] = 0.05
            out["sector_heat_level_code"] = 0.0
            out["sector_heat_strength"] = 0.2
            out["sector_heat_persistence"] = 0.2
            out["sector_breadth_ratio"] = 0.6
            out["sector_concentration_hhi"] = 0.2
            out["industry_moneyflow_strength"] = 0.1
            out["concept_moneyflow_strength"] = 0.05
            return out

    monkeypatch.setattr(
        "zinfra.persistence.unified_data_manager.get_local_unified_data_manager",
        lambda: object(),
    )
    monkeypatch.setattr(
        "zservices.sector.sector_feature_provider.SectorFeatureProvider",
        _FakeSectorProvider,
    )
    monkeypatch.setattr(
        "zservices.sector.sector_feature_provider.load_sector_env_calibration_snapshot",
        lambda **kwargs: {
            "ready": True,
            "status": "ready",
            "reason": "",
            "model_version_id": "sector_env_v_test",
            "artifact_path": "runtime_data/sector_env_training_runs/sector_env_v_test/manifest.json",
            "calibration": {"heat_strength_high": 0.3},
            "source": "runtime_data/sector_env_model_last.json",
        },
    )
    monkeypatch.setattr(
        "zservices.preflight.d1_observation_preflight_service.run_d1_observation_preflight",
        lambda **kwargs: {
            "status": "success",
            "reason": "",
            "latest_complete_trade_date": "2025-12-31",
        },
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": True,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 64,
            "stage2_timesteps": 32,
            "eval_episodes": 2,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    assert bool((meta or {}).get("sector_env_calibration_ready")) is True
    assert str((meta or {}).get("sector_env_calibration_status") or "") == "ready"
    assert str((meta or {}).get("sector_env_model_version_id") or "") == "sector_env_v_test"
    assert str((meta or {}).get("sector_env_calibration_source") or "") == "runtime_data/sector_env_model_last.json"


def test_build_market_env_preflight_summary_reads_formal_daily_facts(monkeypatch) -> None:
    symbol_map = {
        "000001.SZ": pd.DataFrame(
            {"close": [1.0, 1.1, 1.2]},
            index=pd.to_datetime(["2026-03-10", "2026-03-11", "2026-03-12"]),
        )
    }

    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.resolve_active_market_env_model_context",
        lambda: {
            "status": "ready",
            "model_version_id": "market_env_v_test",
            "model_feature_profile": "index_core_v2",
            "model_feature_count": 12,
        },
    )
    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.load_market_env_daily_facts_frame",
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


def test_evaluate_promotion_decision_promotes_initial_incumbent_even_if_gates_fail() -> None:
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

    assert str(decision.get("decision") or "") == "promote_initial_incumbent"
    assert bool(decision.get("promoted")) is True
    assert str(decision.get("reason") or "") == "no_incumbent_available"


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
    assert str(((diag.get("cost_diagnostics") or {}).get("status") or "")) == "degraded"
    assert str(((diag.get("action_diagnostics") or {}).get("status") or "")) == "degraded"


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


def test_rl_training_runtime_clamps_risk_pressure_reward_scale_in_formal_mode(tmp_path: Path) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 16,
            "stage2_timesteps": 8,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
            "schedule_mode": "formal",
            "risk_pressure_reward_scale": 1.0,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    reward_params = (meta or {}).get("reward_params_effective") if isinstance(meta, dict) else {}
    assert float((meta or {}).get("risk_pressure_reward_scale_requested") or 0.0) == 1.0
    assert float((meta or {}).get("formal_risk_pressure_reward_scale_cap") or 0.0) == 0.25
    assert float((meta or {}).get("risk_pressure_reward_scale_effective") or 0.0) == 0.25
    assert float((meta or {}).get("risk_pressure_reward_scale") or 0.0) == 0.25
    assert float((reward_params or {}).get("risk_pressure_reward_scale") or 0.0) == 0.25
    assert str((meta or {}).get("reward_shaping_guardrail_status") or "") == "clamped_to_formal_cap"
    assert str((meta or {}).get("reward_shaping_guardrail_reason") or "") == "formal_training_caps_runtime_reward_shaping"
    assert str((meta or {}).get("reward_shaping_guardrail_mode_source") or "") == "schedule_mode"
    assert str((meta or {}).get("reward_shaping_guardrail_mode_value") or "") == "formal"


def test_rl_training_runtime_keeps_small_risk_pressure_reward_scale_in_formal_mode(tmp_path: Path) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 16,
            "stage2_timesteps": 8,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
            "schedule_mode": "formal",
            "risk_pressure_reward_scale": 0.25,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    reward_params = (meta or {}).get("reward_params_effective") if isinstance(meta, dict) else {}
    assert float((meta or {}).get("risk_pressure_reward_scale_effective") or 0.0) == 0.25
    assert float((meta or {}).get("risk_pressure_reward_scale") or 0.0) == 0.25
    assert float((reward_params or {}).get("risk_pressure_reward_scale") or 0.0) == 0.25


def test_rl_training_runtime_persists_holding_style_reward_params(tmp_path: Path, monkeypatch) -> None:
    _install_fast_training_stub(monkeypatch)
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"
    symbols = [f"{i:06d}.SZ" for i in range(1, 4)]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)
    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        json.dumps({"candidate_symbols_by_trader": {"stable": symbols}}) + "\n",
        encoding="utf-8",
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "as_of_date": "2025-08-01",
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "enable_market_env_features": False,
            "enable_stock_behavior_features": False,
            "max_broad_symbols": 3,
            "max_fine_symbols": 3,
            "stage1_timesteps": 64,
            "stage2_timesteps": 32,
            "eval_episodes": 2,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 42,
            "preferred_holding_count_min": 1,
            "preferred_holding_count_max": 2,
            "holding_count_penalty_coef": 0.02,
            "disable_incumbent_resolution": True,
            "registry_write_enabled": False,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    meta = dict(manifest.get("metadata") or {})
    reward_params = dict(meta.get("reward_params_effective") or {})
    selection = dict(manifest.get("selection") or {})
    assert int(meta.get("preferred_holding_count_min") or 0) == 1
    assert int(meta.get("preferred_holding_count_max") or 0) == 2
    assert float(meta.get("holding_count_penalty_coef_requested") or 0.0) == 0.02
    assert float(meta.get("holding_count_penalty_coef") or 0.0) == 0.01
    assert float(reward_params.get("holding_count_penalty_coef") or 0.0) == 0.01
    assert float(selection.get("holdout_ratio") or 0.0) == 0.2
    assert str(selection.get("holdout_strategy") or "") == "seeded_ratio_split_v1"
    assert str((meta or {}).get("reward_shaping_guardrail_status") or "") == "formal_within_cap"
    assert str((meta or {}).get("reward_shaping_guardrail_reason") or "") == "formal_training_allows_weak_runtime_reward_shaping_with_cap"


def test_rl_training_runtime_promotes_initial_incumbent_and_writes_registry(tmp_path: Path, monkeypatch) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr("zservices.training.rl_training_runtime.find_best_incumbent_model", lambda *args, **kwargs: None)

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 32,
            "stage2_timesteps": 16,
            "cold_start_stage1_timesteps": 48,
            "cold_start_stage2_timesteps": 24,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 7,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    compare = (manifest.get("metrics") or {}).get("compare") if isinstance(manifest, dict) else {}
    registry_path = Path(str((meta or {}).get("incumbent_registry_path") or ""))
    assert str((meta or {}).get("training_mode") or "") == "scratch"
    assert int((meta or {}).get("stage1_timesteps_effective") or 0) == 48
    assert int((meta or {}).get("stage2_timesteps_effective") or 0) == 24
    assert registry_path.exists()
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    incumbents = registry.get("incumbents") if isinstance(registry, dict) else {}
    stable_row = incumbents.get("stable") if isinstance(incumbents, dict) else {}
    assert isinstance(stable_row, dict)
    assert str(stable_row.get("artifact_id") or "") == str(res.get("artifact_id") or "")
    decision = (compare or {}).get("promotion_decision") if isinstance(compare, dict) else {}
    assert str((decision or {}).get("decision") or "") == "promote_initial_incumbent"
    assert bool((decision or {}).get("promoted")) is True


def test_runtime_registry_lock_paths_are_stable(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    assert _build_incumbent_registry_lock_path(runtime_dir).as_posix().endswith(
        "runtime_data/tmp/locks/trader_rl_incumbent_registry.lock"
    )
    assert _build_bootstrap_incumbent_registry_lock_path(runtime_dir).as_posix().endswith(
        "runtime_data/tmp/locks/trader_rl_bootstrap_incumbent_registry.lock"
    )


def test_acquire_runtime_process_lock_with_retry_retries_until_available(monkeypatch, tmp_path: Path) -> None:
    from zservices.training import rl_training_runtime as mod

    events: list[str] = []

    class _DummyLock:
        def release(self) -> None:
            events.append("release")

    calls = {"count": 0}

    def _fake_try_acquire_process_lock(*, path: str):
        calls["count"] += 1
        events.append(path)
        if calls["count"] < 3:
            return None
        return _DummyLock()

    monkeypatch.setattr(mod, "try_acquire_process_lock", _fake_try_acquire_process_lock)
    monkeypatch.setattr(mod.time, "sleep", lambda *_args, **_kwargs: None)
    lock = _acquire_runtime_process_lock_with_retry(
        path=tmp_path / "runtime_data" / "tmp" / "locks" / "x.lock",
        timeout_seconds=0.01,
        poll_seconds=0.0,
    )

    assert calls["count"] == 3
    assert isinstance(lock, _DummyLock)


def test_rl_training_runtime_reuses_incumbent_with_continue_settings(tmp_path: Path, monkeypatch) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr("zservices.training.rl_training_runtime.find_best_incumbent_model", lambda *args, **kwargs: None)

    first = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 11,
        },
    )
    assert first.get("success") is True
    first_manifest_path = Path(str(first.get("manifest_path")))
    first_manifest = json.loads(first_manifest_path.read_text(encoding="utf-8"))
    first_meta = first_manifest.get("metadata") if isinstance(first_manifest, dict) else {}
    first_compare = (first_manifest.get("metrics") or {}).get("compare") if isinstance(first_manifest, dict) else {}
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_at_utc": "2026-03-17T00:00:00Z",
                "incumbents": {
                    "stable": {
                        "artifact_id": str(first.get("artifact_id") or ""),
                        "trader_type": "stable",
                        "as_of_date": str(first.get("as_of_date") or "2026-03-17"),
                        "manifest_path": str(first_manifest_path.as_posix()),
                        "signature": dict((first_meta or {}).get("model_compatibility_signature") or {}),
                        "summary": dict((first_compare or {}).get("challenger_summary") or {}),
                        "compare_score": float((first_compare or {}).get("challenger_score") or 0.0),
                        "promotion_decision": {
                            "decision": "promote_initial_incumbent",
                            "promoted": True,
                            "reason": "test_seed_registry_bootstrap",
                        },
                        "updated_at_utc": "2026-03-17T00:00:00Z",
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    second = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "continue_stage1_scale": 0.5,
            "continue_stage2_scale": 0.5,
            "continue_lr_scale": 0.25,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 12,
        },
    )

    assert second.get("success") is True
    manifest = json.loads(Path(str(second.get("manifest_path"))).read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    compare = (manifest.get("metrics") or {}).get("compare") if isinstance(manifest, dict) else {}
    decision = (compare or {}).get("promotion_decision") if isinstance(compare, dict) else {}
    assert str((meta or {}).get("training_mode") or "") == "self_bootstrap_continue"
    assert str((meta or {}).get("parent_artifact_id") or "") == str(first.get("artifact_id") or "")
    assert str((meta or {}).get("incumbent_artifact_id_before_run") or "") == str(first.get("artifact_id") or "")
    assert str((meta or {}).get("optimization_lane") or "") == "baseline"
    assert str((meta or {}).get("compare_baseline_run_id") or "") == str(first_manifest.get("run_id") or "")
    assert str((meta or {}).get("compare_baseline_source") or "") == "registry"
    assert str((meta or {}).get("optimization_summary_line") or "").startswith("优化类型=基线续训｜")
    assert int((meta or {}).get("stage1_timesteps_effective") or 0) == 12
    assert int((meta or {}).get("stage2_timesteps_effective") or 0) == 6
    assert float((meta or {}).get("continue_lr_scale") or 0.0) == pytest.approx(0.25)
    algo_cfg_effective = (meta or {}).get("algo_cfg_effective") if isinstance(meta, dict) else {}
    assert float((algo_cfg_effective or {}).get("learning_rate") or 0.0) > 0.0
    assert isinstance(compare, dict)
    assert isinstance(decision, dict)
    assert str((meta or {}).get("incumbent_candidate_source") or "") == "registry"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    stable_row = ((registry.get("incumbents") or {}).get("stable") if isinstance(registry, dict) else None) or {}
    assert str(stable_row.get("artifact_id") or "") == str(first.get("artifact_id") or "")


def test_rl_training_runtime_disable_incumbent_resolution_ignores_existing_registry(tmp_path: Path) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"
    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"opportunistic":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )

    first = run_scheduled_trader_rl_training_job(
        trader_type="opportunistic",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 21,
        },
    )
    assert first.get("success") is True
    first_manifest = json.loads(Path(str(first.get("manifest_path"))).read_text(encoding="utf-8"))
    first_meta = first_manifest.get("metadata") if isinstance(first_manifest, dict) else {}
    first_compare = (first_manifest.get("metrics") or {}).get("compare") if isinstance(first_manifest, dict) else {}
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_at_utc": "2026-03-24T00:00:00Z",
                "incumbents": {
                    "opportunistic": {
                        "artifact_id": str(first.get("artifact_id") or ""),
                        "trader_type": "opportunistic",
                        "as_of_date": "2026-03-24",
                        "manifest_path": str(first.get("manifest_path") or ""),
                        "signature": dict((first_meta or {}).get("model_compatibility_signature") or {}),
                        "summary": dict((first_compare or {}).get("challenger_summary") or {}),
                        "compare_score": float((first_compare or {}).get("challenger_score") or 0.0),
                        "promotion_decision": {"decision": "promote_initial_incumbent", "promoted": True},
                        "updated_at_utc": "2026-03-24T00:00:00Z",
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    second = run_scheduled_trader_rl_training_job(
        trader_type="opportunistic",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 22,
            "disable_incumbent_resolution": True,
            "registry_write_enabled": False,
            "optimization_lane": "algo_tune",
            "optimization_pack_id": "opportunistic_algo_tune_disable_resolution",
        },
    )

    assert second.get("success") is True
    second_manifest = json.loads(Path(str(second.get("manifest_path"))).read_text(encoding="utf-8"))
    second_meta = second_manifest.get("metadata") if isinstance(second_manifest, dict) else {}
    assert bool((second_meta or {}).get("disable_incumbent_resolution")) is True
    assert str((second_meta or {}).get("incumbent_candidate_source") or "") == "disabled_by_metadata"
    assert str((second_meta or {}).get("incumbent_artifact_id_before_run") or "") == ""
    assert str((second_meta or {}).get("optimization_lane") or "") == "algo_tune"
    assert str((second_meta or {}).get("optimization_summary_line") or "").startswith("优化类型=算法调优｜")
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    opp_row = ((registry.get("incumbents") or {}).get("opportunistic") if isinstance(registry, dict) else None) or {}
    assert str(opp_row.get("artifact_id") or "") == str(first.get("artifact_id") or "")


def test_rl_training_runtime_records_explicit_optimization_context(tmp_path: Path) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 16,
            "stage2_timesteps": 8,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
            "optimization_lane": "algo_tune",
            "optimization_pack_id": "stable_algo_tune_v1",
            "compare_baseline_run_id": "rl_stable_baseline_manual",
            "compare_baseline_artifact_id": "artifact_manual_baseline",
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    compare = (manifest.get("metrics") or {}).get("compare") if isinstance(manifest, dict) else {}
    optimization_context = (meta or {}).get("optimization_context") if isinstance(meta, dict) else {}
    assert str((meta or {}).get("optimization_lane") or "") == "algo_tune"
    assert str((meta or {}).get("optimization_pack_id") or "") == "stable_algo_tune_v1"
    assert str((meta or {}).get("compare_baseline_run_id") or "") == "rl_stable_baseline_manual"
    assert str((meta or {}).get("compare_baseline_artifact_id") or "") == "artifact_manual_baseline"
    assert str((meta or {}).get("compare_baseline_source") or "") == "explicit_metadata"
    assert "优化类型=算法调优" in str((meta or {}).get("optimization_summary_line") or "")
    assert isinstance(optimization_context, dict)
    assert str((optimization_context or {}).get("optimization_pack_id") or "") == "stable_algo_tune_v1"
    assert str((((compare or {}).get("optimization_context") or {}).get("compare_baseline_run_id") or "")) == "rl_stable_baseline_manual"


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


def test_resolve_shadow_reset_policy_triggers_on_streak_and_drift(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    history_path = runtime_dir / "training_history.json"
    history_path.write_text(
        json.dumps(
            [
                {
                    "trader_type": "stable",
                    "metadata": {
                        "training_mode": "self_bootstrap_continue",
                        "compare_summary": {"quality_gate_passed": False},
                        "promotion_decision": {
                            "promoted": False,
                            "reason": "challenger_quality_gate_failed",
                            "score_improvement": -0.03,
                        },
                    },
                },
                {
                    "trader_type": "stable",
                    "metadata": {
                        "training_mode": "self_bootstrap_continue",
                        "compare_summary": {"quality_gate_passed": False},
                        "promotion_decision": {
                            "promoted": False,
                            "reason": "max_drawdown_degraded_too_much",
                            "score_improvement": -0.01,
                        },
                    },
                },
            ],
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    selection_path = tmp_path / "selection_symbols.json"
    selection_path.write_text(
        json.dumps({"fine_symbols": ["000001.SZ", "000002.SZ", "000003.SZ"]}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "metadata": {
                    "selection_artifact_path": str(selection_path.as_posix()),
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    policy = _resolve_shadow_reset_policy(
        history_path=history_path,
        trader_type="stable",
        incumbent_candidate={"manifest_path": str(manifest_path.as_posix())},
        current_fine_symbols=["000888.SZ", "000999.SZ"],
        meta={
            "shadow_reset_enabled": True,
            "shadow_reset_min_spacing_runs": 1,
            "shadow_reset_trigger_no_promotion_streak": 2,
            "shadow_reset_trigger_regression_streak": 2,
            "shadow_reset_trigger_quality_fail_streak": 2,
            "shadow_reset_trigger_fine_symbol_overlap_min": 0.35,
        },
    )
    assert bool(policy.get("triggered")) is True
    assert "no_promotion_streak_exceeded" in list(policy.get("reasons") or [])
    assert "regression_streak_exceeded" in list(policy.get("reasons") or [])
    assert "quality_fail_streak_exceeded" in list(policy.get("reasons") or [])
    assert "fine_symbol_pool_overlap_below_min" in list(policy.get("reasons") or [])


def test_resolve_shadow_reset_policy_can_be_forced_for_explicit_diagnostic(tmp_path: Path) -> None:
    incumbent_run_dir = tmp_path / "runtime_data" / "training_runs" / "incumbent_run"
    incumbent_run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = incumbent_run_dir / "manifest.json"
    manifest_path.write_text(json.dumps({"metadata": {}}, ensure_ascii=False) + "\n", encoding="utf-8")

    policy = _resolve_shadow_reset_policy(
        history_path=tmp_path / "runtime_data" / "training_history.json",
        trader_type="trend",
        incumbent_candidate={"artifact_id": "artifact_old", "manifest_path": str(manifest_path)},
        current_fine_symbols=["000001.SZ"],
        meta={
            "shadow_reset_enabled": True,
            "force_shadow_reset_candidate": True,
        },
    )

    assert policy["forced"] is True
    assert policy["triggered"] is True
    assert "forced_shadow_reset_candidate" in list(policy.get("reasons") or [])


def test_rl_training_runtime_uses_shadow_reset_candidate_without_overwriting_registry(
    tmp_path: Path,
    monkeypatch,
) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr("zservices.training.rl_training_runtime.find_best_incumbent_model", lambda *args, **kwargs: None)

    first = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 21,
        },
    )
    assert first.get("success") is True
    first_manifest = json.loads(Path(str(first.get("manifest_path"))).read_text(encoding="utf-8"))
    first_meta = first_manifest.get("metadata") if isinstance(first_manifest, dict) else {}
    first_compare = (first_manifest.get("metrics") or {}).get("compare") if isinstance(first_manifest, dict) else {}
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_at_utc": "2026-03-17T00:00:00Z",
                "incumbents": {
                    "stable": {
                        "artifact_id": str(first.get("artifact_id") or ""),
                        "trader_type": "stable",
                        "as_of_date": "2026-03-17",
                        "manifest_path": str(first.get("manifest_path") or ""),
                        "signature": dict((first_meta or {}).get("model_compatibility_signature") or {}),
                        "summary": dict((first_compare or {}).get("challenger_summary") or {}),
                        "compare_score": float((first_compare or {}).get("challenger_score") or 0.0),
                        "promotion_decision": {"decision": "promote_initial_incumbent", "promoted": True},
                        "updated_at_utc": "2026-03-17T00:00:00Z",
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    second = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "shadow_reset_enabled": True,
            "shadow_reset_min_spacing_runs": 1,
            "shadow_reset_trigger_no_promotion_streak": 1,
            "shadow_reset_trigger_regression_streak": 1,
            "shadow_reset_trigger_quality_fail_streak": 1,
            "shadow_reset_stage1_timesteps": 30,
            "shadow_reset_stage2_timesteps": 14,
            "shadow_reset_trigger_fine_symbol_overlap_min": 1.0,
            "allow_stable_shadow_reset": True,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 22,
        },
    )

    assert second.get("success") is True
    second_manifest = json.loads(Path(str(second.get("manifest_path"))).read_text(encoding="utf-8"))
    second_meta = second_manifest.get("metadata") if isinstance(second_manifest, dict) else {}
    second_decision = (((second_manifest.get("metrics") or {}).get("compare") or {}).get("promotion_decision") or {})
    assert str((second_meta or {}).get("training_mode") or "") == "shadow_reset_candidate"
    assert int((second_meta or {}).get("stage1_timesteps_effective") or 0) == 30
    assert int((second_meta or {}).get("stage2_timesteps_effective") or 0) == 14
    assert str((second_meta or {}).get("parent_artifact_id") or "") == ""
    assert str((second_meta or {}).get("incumbent_artifact_id_before_run") or "") == str(first.get("artifact_id") or "")
    assert bool(((second_meta or {}).get("shadow_reset_policy") or {}).get("triggered")) is True
    assert bool((((second_meta or {}).get("stable_shadow_reset_guard") or {}).get("explicit_opt_in"))) is True
    assert str((second_decision or {}).get("reason") or "") == "shadow_reset_candidate_observation_only"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    stable_row = ((registry.get("incumbents") or {}).get("stable") if isinstance(registry, dict) else None) or {}
    assert str(stable_row.get("artifact_id") or "") == str(first.get("artifact_id") or "")


def test_rl_training_runtime_blocks_stable_shadow_reset_without_explicit_opt_in(
    tmp_path: Path,
    monkeypatch,
) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr("zservices.training.rl_training_runtime.find_best_incumbent_model", lambda *args, **kwargs: None)

    first = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 31,
        },
    )
    assert first.get("success") is True
    first_manifest = json.loads(Path(str(first.get("manifest_path"))).read_text(encoding="utf-8"))
    first_meta = first_manifest.get("metadata") if isinstance(first_manifest, dict) else {}
    first_compare = (first_manifest.get("metrics") or {}).get("compare") if isinstance(first_manifest, dict) else {}
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_at_utc": "2026-03-17T00:00:00Z",
                "incumbents": {
                    "stable": {
                        "artifact_id": str(first.get("artifact_id") or ""),
                        "trader_type": "stable",
                        "as_of_date": "2026-03-17",
                        "manifest_path": str(first.get("manifest_path") or ""),
                        "signature": dict((first_meta or {}).get("model_compatibility_signature") or {}),
                        "summary": dict((first_compare or {}).get("challenger_summary") or {}),
                        "compare_score": float((first_compare or {}).get("challenger_score") or 0.0),
                        "promotion_decision": {"decision": "promote_initial_incumbent", "promoted": True},
                        "updated_at_utc": "2026-03-17T00:00:00Z",
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    second = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "shadow_reset_enabled": True,
            "shadow_reset_min_spacing_runs": 1,
            "shadow_reset_trigger_no_promotion_streak": 1,
            "shadow_reset_trigger_regression_streak": 1,
            "shadow_reset_trigger_quality_fail_streak": 1,
            "shadow_reset_stage1_timesteps": 30,
            "shadow_reset_stage2_timesteps": 14,
            "shadow_reset_trigger_fine_symbol_overlap_min": 1.0,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 32,
        },
    )

    assert second.get("success") is False
    assert "stable_shadow_reset_requires_explicit_opt_in" in str(second.get("error") or "")
    second_manifest = json.loads(Path(str(second.get("manifest_path"))).read_text(encoding="utf-8"))
    second_meta = second_manifest.get("metadata") if isinstance(second_manifest, dict) else {}
    assert str(second_manifest.get("status") or "") == "failed"
    assert bool((((second_meta or {}).get("stable_shadow_reset_guard") or {}).get("blocked"))) is True
    assert bool((((second_meta or {}).get("stable_shadow_reset_guard") or {}).get("explicit_opt_in"))) is False
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    stable_row = ((registry.get("incumbents") or {}).get("stable") if isinstance(registry, dict) else None) or {}
    assert str(stable_row.get("artifact_id") or "") == str(first.get("artifact_id") or "")


def test_rl_training_runtime_keeps_risk_pressure_reward_scale_for_non_formal_mode(tmp_path: Path) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 16,
            "stage2_timesteps": 8,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
            "schedule_mode": "smoke",
            "risk_pressure_reward_scale": 1.0,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    reward_params = (meta or {}).get("reward_params_effective") if isinstance(meta, dict) else {}
    assert float((meta or {}).get("risk_pressure_reward_scale_requested") or 0.0) == 1.0
    assert float((meta or {}).get("risk_pressure_reward_scale_effective") or 0.0) == 1.0
    assert float((meta or {}).get("risk_pressure_reward_scale") or 0.0) == 1.0
    assert float((reward_params or {}).get("risk_pressure_reward_scale") or 0.0) == 1.0
    assert str((meta or {}).get("reward_shaping_guardrail_status") or "") == "inactive"
    assert str((meta or {}).get("reward_shaping_guardrail_reason") or "") == "non_formal_mode"
    assert str((meta or {}).get("reward_shaping_guardrail_mode_source") or "") == "schedule_mode"
    assert str((meta or {}).get("reward_shaping_guardrail_mode_value") or "") == "smoke"


def test_rl_training_runtime_ignores_bootstrap_registry_when_no_formal_incumbent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr("zservices.training.rl_training_runtime.find_best_incumbent_model", lambda *args, **kwargs: None)

    first = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 31,
        },
    )

    assert first.get("success") is True
    first_manifest = json.loads(Path(str(first.get("manifest_path"))).read_text(encoding="utf-8"))
    first_meta = first_manifest.get("metadata") if isinstance(first_manifest, dict) else {}
    first_compare = (first_manifest.get("metrics") or {}).get("compare") if isinstance(first_manifest, dict) else {}
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    if registry_path.exists():
        registry_path.write_text('{"schema_version":1,"updated_at_utc":"2026-03-18T00:00:00Z","incumbents":{}}\n', encoding="utf-8")
    bootstrap_registry_path = _build_bootstrap_incumbent_registry_path(runtime_dir)
    bootstrap_registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_at_utc": "2026-03-18T00:00:00Z",
                "incumbents": {
                    "stable": {
                        "artifact_id": str(first.get("artifact_id") or ""),
                        "trader_type": "stable",
                        "as_of_date": "2026-03-18",
                        "manifest_path": str(first.get("manifest_path") or ""),
                        "signature": dict((first_meta or {}).get("model_compatibility_signature") or {}),
                        "summary": dict((first_compare or {}).get("challenger_summary") or {}),
                        "compare_score": float((first_compare or {}).get("challenger_score") or 0.0),
                        "bootstrap_decision": {
                            "decision": "skip_bootstrap_incumbent",
                            "recorded": False,
                            "reason": "bootstrap_registry_retired_from_mainline",
                        },
                        "updated_at_utc": "2026-03-18T00:00:00Z",
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    second = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 32,
        },
    )

    assert second.get("success") is True
    second_manifest = json.loads(Path(str(second.get("manifest_path"))).read_text(encoding="utf-8"))
    second_meta = second_manifest.get("metadata") if isinstance(second_manifest, dict) else {}
    assert str((second_meta or {}).get("training_mode") or "") == "scratch"
    assert str((second_meta or {}).get("parent_artifact_id") or "") == ""
    assert str((second_meta or {}).get("incumbent_candidate_source") or "") == "none"


def test_resolve_incumbent_candidate_ignores_bootstrap_and_uses_fallback_best(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    bootstrap_registry_path = _build_bootstrap_incumbent_registry_path(runtime_dir)
    bootstrap_registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_at_utc": "2026-03-20T00:00:00Z",
                "incumbents": {
                    "stable": {
                        "artifact_id": "bootstrap_artifact",
                        "trader_type": "stable",
                        "manifest_path": "/tmp/bootstrap_manifest.json",
                        "signature": {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
                        "compare_score": 0.12,
                    }
                },
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.find_best_incumbent_model",
        lambda *args, **kwargs: {
            "artifact_id": "fallback_artifact",
            "manifest_path": "/tmp/fallback_manifest.json",
            "signature": {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
            "compare_score": 0.42,
        },
    )

    candidate, source = _resolve_incumbent_candidate(
        store=object(),
        runtime_dir=runtime_dir,
        trader_type="stable",
        required_signature={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
        compare_cfg={},
    )

    assert str(source) == "fallback_best_eligible"
    assert str((candidate or {}).get("artifact_id") or "") == "fallback_artifact"


def test_select_algo_supports_minimal_algo_overrides() -> None:
    meta0: dict[str, object] = {}
    algo_cls, algo_cfg = _select_algo('stable', meta=meta0)
    assert algo_cls.__name__ == 'PPO'
    assert abs(float(algo_cfg['gamma']) - 0.99) < 1e-9
    assert abs(float(algo_cfg['ent_coef']) - 0.005) < 1e-9
    contract0 = meta0.get("algo_override_contract") if isinstance(meta0.get("algo_override_contract"), dict) else {}
    assert str(contract0.get("status") or "") == "no_overrides"


def test_resolve_forced_continue_candidate_reads_manifest_signature(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "metadata": {
                    "model_compatibility_signature": {
                        "trader_type": "stable",
                        "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
                        "feature_set_id": "abc",
                        "action_space_family": "continuous_target_position",
                    },
                    "compare_score": 1.23,
                },
                "metrics": {
                    "compare": {
                        "challenger_summary": {
                            "profitability_mean": 0.12,
                        }
                    }
                },
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    candidate, source = _resolve_forced_continue_candidate(
        meta={
            "force_continue_artifact_id": "artifact_x",
            "force_continue_manifest_path": str(manifest_path),
        },
        required_signature={
            "trader_type": "stable",
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
            "feature_set_id": "abc",
            "action_space_family": "continuous_target_position",
        },
    )

    assert source == "forced_continue_artifact"
    assert isinstance(candidate, dict)
    assert str(candidate.get("artifact_id") or "") == "artifact_x"
    assert float(candidate.get("compare_score") or 0.0) == pytest.approx(1.23)


def test_resolve_forced_continue_candidate_rejects_incompatible_signature(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        '{"metadata":{"model_compatibility_signature":{"observation_schema_version":"d1_observation_v2"}}}\n',
        encoding="utf-8",
    )

    candidate, source = _resolve_forced_continue_candidate(
        meta={
            "force_continue_artifact_id": "artifact_y",
            "force_continue_manifest_path": str(manifest_path),
        },
        required_signature={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
    )

    assert candidate is None
    assert source == "forced_continue_incompatible"

    meta2 = {
        'algo_overrides': {
            'gamma': 0.995,
            'ent_coef': 0.01,
            'learning_rate': 0.0002,
            'gae_lambda': 0.92,
            'vf_coef': 0.7,
            'max_grad_norm': 0.8,
            'clip_range': 0.15,
            'n_steps': 1024,
            'batch_size': 128,
        }
    }
    _algo_cls2, algo_cfg2 = _select_algo(
        'stable',
        meta=meta2,
    )
    assert abs(float(algo_cfg2['gamma']) - 0.995) < 1e-9
    assert abs(float(algo_cfg2['ent_coef']) - 0.01) < 1e-9
    assert abs(float(algo_cfg2['learning_rate']) - 0.0002) < 1e-12
    assert abs(float(algo_cfg2['gae_lambda']) - 0.92) < 1e-9
    assert abs(float(algo_cfg2['vf_coef']) - 0.7) < 1e-9
    assert abs(float(algo_cfg2['max_grad_norm']) - 0.8) < 1e-9
    assert abs(float(algo_cfg2['clip_range']) - 0.15) < 1e-9
    assert int(algo_cfg2['n_steps']) == 1024
    assert int(algo_cfg2['batch_size']) == 128
    contract2 = meta2.get("algo_override_contract") if isinstance(meta2.get("algo_override_contract"), dict) else {}
    assert str(contract2.get("status") or "") == "all_accepted"
    assert "clip_range" in list(contract2.get("accepted_keys") or [])

    meta3 = {
        'algo_overrides': {
            'gamma': 1.2,
            'ent_coef': -0.1,
            'learning_rate': 0.0,
            'gae_lambda': 1.5,
            'vf_coef': -1,
            'max_grad_norm': 0.0,
            'clip_range': 2.0,
            'n_steps': 1,
            'batch_size': 2,
            'policy_kwargs': {'net_arch': [64, 64]},
        }
    }
    _algo_cls3, algo_cfg3 = _select_algo(
        'stable',
        meta=meta3,
    )
    assert abs(float(algo_cfg3['gamma']) - 0.99) < 1e-9
    assert abs(float(algo_cfg3['ent_coef']) - 0.005) < 1e-9
    assert 'learning_rate' not in algo_cfg3
    assert 'gae_lambda' not in algo_cfg3
    assert 'vf_coef' not in algo_cfg3
    assert 'max_grad_norm' not in algo_cfg3
    assert 'clip_range' not in algo_cfg3
    assert 'n_steps' not in algo_cfg3
    assert 'batch_size' not in algo_cfg3
    contract3 = meta3.get("algo_override_contract") if isinstance(meta3.get("algo_override_contract"), dict) else {}
    assert str(contract3.get("status") or "") == "all_rejected"
    assert "policy_kwargs" in dict(contract3.get("rejected_overrides") or {})
    assert str(((contract3.get("rejected_overrides") or {}).get("policy_kwargs") or {}).get("reason") or "") == "not_in_formal_allowlist"

    meta4 = {'algo_overrides': {'clip_range': 0.1, 'n_steps': 64, 'learning_rate': 0.0003}}
    algo_cls4, algo_cfg4 = _select_algo(
        'opportunistic',
        meta=meta4,
    )
    assert algo_cls4.__name__ == 'PPO'
    assert abs(float(algo_cfg4['clip_range']) - 0.1) < 1e-9
    assert int(algo_cfg4['n_steps']) == 64
    assert abs(float(algo_cfg4['learning_rate']) - 0.0003) < 1e-12
    contract4 = meta4.get("algo_override_contract") if isinstance(meta4.get("algo_override_contract"), dict) else {}
    assert str(contract4.get("status") or "") == "all_accepted"
    assert "clip_range" in list(contract4.get("accepted_keys") or [])

    meta5 = {"algo_family_override": "ppo"}
    algo_cls5, algo_cfg5 = _select_algo(
        'opportunistic',
        meta=meta5,
    )
    assert algo_cls5.__name__ == 'PPO'
    assert abs(float(algo_cfg5['gamma']) - 0.99) < 1e-9
    assert abs(float(algo_cfg5['ent_coef']) - 0.02) < 1e-9
    assert str(meta5.get("algo_family_effective") or "") == "ppo"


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
        "enable_cyq_features": True,
        "enable_market_env_features": True,
        "enable_market_env_probe_features": False,
        "enable_stock_behavior_features": True,
    }
    assert dict(out.get("requested_switches") or {}) == {
        "enable_fundamental": False,
        "enable_sector_features": True,
        "enable_sector_weak_moneyflow_features": False,
        "enable_cyq_features": True,
        "enable_market_env_features": True,
        "enable_market_env_probe_features": False,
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
        "enable_cyq_features": True,
        "enable_market_env_features": False,
        "enable_market_env_probe_features": False,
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
        "enable_cyq_features": True,
        "enable_market_env_features": True,
        "enable_market_env_probe_features": False,
        "enable_stock_behavior_features": True,
    }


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


def test_rl_training_runtime_defaults_universe_to_stock_pool_and_restricts_candidates(
    tmp_path: Path,
    monkeypatch,
) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    all_symbols = ["000001.SZ", "000002.SZ", "000003.SZ"]
    for sym in all_symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000002.SZ","000003.SZ"]}}\n',
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._load_universe_symbols_from_stock_pool",
        lambda: ["000001.SZ", "000002.SZ"],
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 32,
            "stage2_timesteps": 16,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    selection = manifest.get("selection") if isinstance(manifest, dict) else {}
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    filters = (meta.get("selection_pool_filters") or {}) if isinstance(meta, dict) else {}

    assert selection.get("universe_source") == "stock_pool_manager"
    assert int(selection.get("universe_symbol_count") or 0) == 2
    assert set(selection.get("broad_symbols") or []) <= {"000001.SZ", "000002.SZ"}
    assert set(selection.get("fine_symbols") or []) <= {"000001.SZ", "000002.SZ"}
    assert int(((filters.get("candidate_formal_stock_pool") or {}).get("removed_count") or 0)) == 1


def test_rl_training_runtime_can_reuse_selection_artifact_for_pure_seed_compare(tmp_path: Path) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ", "000003.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        "{\"candidate_symbols_by_trader\":{\"stable\":[\"000001.SZ\",\"000002.SZ\",\"000003.SZ\"]}}\n",
        encoding="utf-8",
    )

    common_meta = {
        "runtime_dir": str(runtime_dir),
        "data_root": str(data_root),
        "universe_symbols": symbols,
        "enable_sector_features": False,
        "enable_cyq_features": False,
        "max_broad_symbols": 3,
        "max_fine_symbols": 3,
        "stage1_timesteps": 64,
        "stage2_timesteps": 32,
        "eval_episodes": 2,
        "window_size": 20,
        "initial_balance": 10_000.0,
    }

    res_a = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={**common_meta, "seed": 123},
    )
    assert res_a.get("success") is True
    manifest_a = json.loads(Path(str(res_a.get("manifest_path"))).read_text(encoding="utf-8"))
    run_id_a = str(manifest_a.get("run_id"))
    selection_a = manifest_a.get("selection") if isinstance(manifest_a.get("selection"), dict) else {}
    meta_a = manifest_a.get("metadata") if isinstance(manifest_a.get("metadata"), dict) else {}
    selection_artifact_a = Path(str(meta_a.get("selection_artifact_path") or ""))
    assert selection_artifact_a.exists()

    res_b = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            **common_meta,
            "seed": 7,
            "optimization_lane": "algo_tune",
            "selection_reuse_run_id": run_id_a,
            "selection_reuse_required": True,
            "compare_baseline_run_id": run_id_a,
        },
    )
    assert res_b.get("success") is True
    manifest_b = json.loads(Path(str(res_b.get("manifest_path"))).read_text(encoding="utf-8"))
    selection_b = manifest_b.get("selection") if isinstance(manifest_b.get("selection"), dict) else {}
    meta_b = manifest_b.get("metadata") if isinstance(manifest_b.get("metadata"), dict) else {}
    compare_b = ((manifest_b.get("metrics") or {}).get("compare") or {}) if isinstance(manifest_b, dict) else {}
    optimization_context_b = (
        compare_b.get("optimization_context") if isinstance(compare_b.get("optimization_context"), dict) else {}
    )

    assert selection_a.get("broad_symbols_hash") == selection_b.get("broad_symbols_hash")
    assert selection_a.get("fine_symbols_hash") == selection_b.get("fine_symbols_hash")
    assert selection_b.get("selection_mode") == "reused_artifact"
    assert selection_b.get("selection_reuse_run_id") == run_id_a
    assert (meta_b.get("selection_control") or {}).get("mode") == "reused_artifact"
    assert str(meta_b.get("selection_reuse_run_id") or "") == run_id_a
    assert bool(meta_b.get("selection_reuse_required")) is True
    assert "选股池=复用" in str(meta_b.get("selection_reuse_summary_line") or "")
    assert str(meta_b.get("compare_baseline_run_id") or "") == run_id_a
    assert str(meta_b.get("compare_baseline_source") or "") == "selection_reuse_control"
    assert str(optimization_context_b.get("selection_reuse_run_id") or "") == run_id_a
    assert bool(optimization_context_b.get("selection_reuse_required")) is True


def test_rl_training_runtime_prioritizes_trader_candidate_order_for_stage2(tmp_path: Path, monkeypatch) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ", "000003.SZ", "000004.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        json.dumps(
            {
                "candidate_symbols_by_trader": {
                    "stable": ["000004.SZ", "000003.SZ", "000002.SZ", "000001.SZ"]
                }
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._load_universe_symbols_from_stock_pool",
        lambda: list(symbols),
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 4,
            "max_fine_symbols": 2,
            "fine_selection_priority_mode": "candidate_order_prefix_then_seeded_backfill",
            "fine_selection_priority_ratio": 1.0,
            "fine_selection_min_ordered_count": 2,
            "fine_selection_backfill_shuffle": True,
            "stage1_timesteps": 32,
            "stage2_timesteps": 16,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    selection = manifest.get("selection") if isinstance(manifest, dict) else {}
    fine_stats = selection.get("fine_data_stats") if isinstance(selection, dict) else {}
    selection_artifact_path = Path(str(((manifest.get("metadata") or {}).get("selection_artifact_path") or "")))
    artifact = json.loads(selection_artifact_path.read_text(encoding="utf-8"))

    assert artifact.get("fine_symbols") == ["000004.SZ", "000003.SZ"]
    assert str(fine_stats.get("priority_mode") or "") == "candidate_order_prefix_then_seeded_backfill"
    assert bool(fine_stats.get("preserve_candidate_order")) is True
    assert int(fine_stats.get("ordered_prefix_loaded") or 0) == 2
    assert (selection.get("fine_selection_policy") or {}).get("mode") == "candidate_order_prefix_then_seeded_backfill"


def test_rl_training_runtime_manifest_records_candidate_snapshot_facts(tmp_path: Path) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ", "000003.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    candidate_path = runtime_dir / "candidate_symbols_by_trader__partial_stable__demo.json"
    candidate_path.write_text(
        json.dumps(
            {
                "request": {
                    "as_of_date": "2026-03-26",
                    "trader_types": ["stable"],
                },
                "diagnostics": {
                    "config": {
                        "config_version_id": "baseline",
                    }
                },
                "candidate_symbols_by_trader": {
                    "stable": ["000001.SZ", "000002.SZ"],
                },
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "candidate_snapshot_path": str(candidate_path),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 32,
            "stage2_timesteps": 16,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    selection = manifest.get("selection") if isinstance(manifest, dict) else {}

    assert str(selection.get("candidate_snapshot_name") or "") == candidate_path.name
    assert str(selection.get("candidate_snapshot_as_of_date") or "") == "2026-03-26"
    assert str(selection.get("candidate_generation_version_id") or "") == "baseline"
    assert bool(selection.get("candidate_snapshot_is_partial")) is True
    assert str(selection.get("candidate_snapshot_history_suffix") or "") == "partial_stable__demo"
    assert (selection.get("candidate_snapshot_trader_counts") or {}).get("stable") == 2


def test_multi_symbol_trading_env_reuses_cached_symbol_envs(monkeypatch) -> None:
    import numpy as np
    import pandas as pd
    from gymnasium import spaces

    init_calls: list[str] = []

    class StubTradingEnv:
        def __init__(
            self,
            *,
            data: pd.DataFrame,
            window_size: int,
            initial_balance: float,
            trader_id: str,
            risk_manager=None,
            enable_dynamic_risk_scaling: bool = True,
            enable_fundamental: bool = False,
            enable_sector_features: bool = False,
            enable_cyq_features: bool = False,
            enable_market_env_features: bool = False,
            fundamental_analyzer=None,
            reward_mode: str = "log_return",
            turnover_penalty_coef: float = 0.0,
            invalid_action_penalty: float = 0.0,
            state_standardization_mode: str = "window",
        ) -> None:
            _ = (
                window_size,
                initial_balance,
                trader_id,
                risk_manager,
                enable_dynamic_risk_scaling,
                enable_fundamental,
                enable_sector_features,
                enable_cyq_features,
                enable_market_env_features,
                fundamental_analyzer,
                reward_mode,
                turnover_penalty_coef,
                invalid_action_penalty,
                state_standardization_mode,
            )
            init_calls.append(str(data["symbol"].iloc[-1]))
            self.observation_space = spaces.Box(low=-np.inf, high=np.inf, shape=(3,), dtype=np.float32)
            self.action_space = spaces.Discrete(3)
            self.risk_manager = risk_manager
            self.risk_params = {"max_position_size": 0.8}

        def reset(self, seed=None):
            _ = seed
            return np.zeros(3, dtype=np.float32), {}

        def step(self, action):
            _ = action
            return np.zeros(3, dtype=np.float32), 0.0, True, False, {}

        def get_performance_metrics(self):
            return {}

    monkeypatch.setattr("strategies.ai_traders.trader_stable_legacy_env.TradingEnv", StubTradingEnv)

    dates = pd.date_range("2025-01-01", periods=40, freq="D")
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": np.linspace(10.0, 20.0, len(dates)),
            "high": np.linspace(10.5, 20.5, len(dates)),
            "low": np.linspace(9.5, 19.5, len(dates)),
            "close": np.linspace(10.0, 20.0, len(dates)),
            "volume": np.full(len(dates), 1000.0),
            "ma5": np.linspace(10.0, 20.0, len(dates)),
            "ma10": np.linspace(10.0, 20.0, len(dates)),
            "ma20": np.linspace(10.0, 20.0, len(dates)),
            "ma60": np.linspace(10.0, 20.0, len(dates)),
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": np.linspace(10.0, 20.0, len(dates)),
            "middleband": np.linspace(10.0, 20.0, len(dates)),
            "lowerband": np.linspace(10.0, 20.0, len(dates)),
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _MultiSymbolTradingEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )

    env.reset(seed=1)
    env.reset(seed=1)
    env.reset(seed=1)

    assert init_calls == ["000001.SZ"]



def test_rl_training_runtime_writes_shadow_artifact_for_opportunistic(tmp_path: Path) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"opportunistic":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="opportunistic",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 64,
            "stage2_timesteps": 32,
            "eval_episodes": 2,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
        },
    )

    assert res.get("success") is True
    manifest_path = Path(str(res.get("manifest_path")))
    assert manifest_path.exists()

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    shadow_path = Path(str((meta or {}).get("learned_fields_artifact_path") or ""))
    assert shadow_path.exists()

    shadow = json.loads(shadow_path.read_text(encoding="utf-8"))
    assert shadow.get("mode") == "shadow"
    assert shadow.get("trader_type") == "opportunistic"
    assert shadow.get("run_id") == manifest.get("run_id")
    symbols_payload = shadow.get("symbols") if isinstance(shadow.get("symbols"), dict) else {}
    assert isinstance(symbols_payload, dict)
    assert symbols_payload



def test_rl_training_runtime_writes_shadow_artifact_for_explorer(tmp_path: Path) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"explorer":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="explorer",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 64,
            "stage2_timesteps": 32,
            "eval_episodes": 2,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
        },
    )

    assert res.get("success") is True
    manifest_path = Path(str(res.get("manifest_path")))
    assert manifest_path.exists()

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    shadow_path = Path(str((meta or {}).get("learned_fields_artifact_path") or ""))
    assert shadow_path.exists()

    shadow = json.loads(shadow_path.read_text(encoding="utf-8"))
    assert shadow.get("mode") == "shadow"
    assert shadow.get("trader_type") == "explorer"
    assert shadow.get("run_id") == manifest.get("run_id")
    symbols_payload = shadow.get("symbols") if isinstance(shadow.get("symbols"), dict) else {}
    assert isinstance(symbols_payload, dict)
    assert symbols_payload


def test_seat_portfolio_env_supports_multi_asset_observation_and_actions() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")

    def _df(symbol: str, base: float) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": np.linspace(base, base + 10.0, len(dates)),
                "high": np.linspace(base + 0.5, base + 10.5, len(dates)),
                "low": np.linspace(base - 0.5, base + 9.5, len(dates)),
                "close": np.linspace(base, base + 10.0, len(dates)),
                "volume": np.full(len(dates), 1000.0),
                "ma5": np.linspace(base, base + 10.0, len(dates)),
                "ma10": np.linspace(base, base + 10.0, len(dates)),
                "ma20": np.linspace(base, base + 10.0, len(dates)),
                "ma60": np.linspace(base, base + 10.0, len(dates)),
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": np.linspace(base, base + 10.0, len(dates)),
                "middleband": np.linspace(base, base + 10.0, len(dates)),
                "lowerband": np.linspace(base, base + 10.0, len(dates)),
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ", 10.0),
            "000002.SZ": _df("000002.SZ", 20.0),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )

    obs, info = env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    assert tuple(env.action_space.nvec.tolist()) == (5, 5)
    assert list(info.get("symbols") or []) == ["000001.SZ", "000002.SZ"]
    assert obs.shape == env.observation_space.shape

    obs2, reward, terminated, truncated, step_info = env.step(np.asarray([1, 0], dtype=int))
    assert obs2.shape == env.observation_space.shape
    assert isinstance(float(reward), float)
    assert terminated is False
    assert truncated is False
    trades = step_info.get("trades") if isinstance(step_info, dict) else None
    assert isinstance(trades, list)
    assert any(str((t or {}).get("action") or "") == "buy" for t in trades if isinstance(t, dict))


def test_seat_portfolio_env_supports_configurable_target_buckets() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")

    def _df(symbol: str, base: float) -> pd.DataFrame:
        close = np.linspace(base, base + 5.0, len(dates))
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ", 10.0),
            "000002.SZ": _df("000002.SZ", 20.0),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        target_position_buckets=[0.0, 0.1, 0.3, 0.6, 0.85, 1.0],
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    _obs, info = env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    assert tuple(env.action_space.nvec.tolist()) == (6, 6)
    assert list(info.get("symbols") or []) == ["000001.SZ", "000002.SZ"]


def test_rl_training_runtime_records_seat_env_manifest_and_shadow(tmp_path: Path) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ", "000003.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ","000003.SZ"]}}\n',
        encoding="utf-8",
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "env_family": "seat_portfolio_v1",
            "seat_symbol_count": 2,
            "seat_target_position_buckets": [0.0, 0.2, 0.4, 0.7, 0.9, 1.0],
            "max_broad_symbols": 3,
            "max_fine_symbols": 3,
            "stage1_timesteps": 16,
            "stage2_timesteps": 8,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    assert str((meta or {}).get("env_family") or "") == "seat_portfolio_v1"
    assert str((meta or {}).get("env_family_effective") or "") == "seat_portfolio_v1"
    assert int((meta or {}).get("seat_symbol_count") or 0) == 2
    assert int((meta or {}).get("seat_symbol_count_effective") or 0) == 2
    assert int((meta or {}).get("seat_target_bucket_count_effective") or 0) == 6
    assert list((meta or {}).get("seat_target_position_buckets_effective") or []) == [0.0, 0.2, 0.4, 0.7, 0.9, 1.0]
    assert str((meta or {}).get("action_space_family") or "") == "bucketed_target_position"
    assert str((meta or {}).get("action_space_version") or "") == "v1"
    assert str((meta or {}).get("action_space_projection_mode") or "") == "target_position_ratio_v1"
    assert "envseat_portfolio_v1" in str((meta or {}).get("feature_set_id") or "")
    assert "__slotctx7" in str((meta or {}).get("feature_set_id") or "")
    assert "__tb6" in str((meta or {}).get("feature_set_id") or "")
    assert str((meta or {}).get("observation_builder_id") or "") == "seat_portfolio_env_v1"
    observation_contract = (meta or {}).get("observation_contract") if isinstance(meta, dict) else {}
    assert int(((observation_contract or {}).get("feature_group_counts") or {}).get("seat_position_context") or 0) == 7
    assert int(((observation_contract or {}).get("feature_group_counts") or {}).get("seat_summary") or 0) == 13
    assert int((observation_contract or {}).get("seat_target_bucket_count") or 0) == 6
    feature_names = list((observation_contract or {}).get("feature_names") or [])
    assert "slot0.slot_unrealized_pnl_ratio" in feature_names
    assert "slot0.slot_stop_loss_flag" in feature_names
    assert "slot0.slot_stop_loss_progress_ratio" in feature_names
    assert "slot0.slot_take_profit_progress_ratio" in feature_names
    assert "seat_sellable_position_ratio" in feature_names
    assert "seat_locked_position_ratio" in feature_names
    assert "seat_top_position_ratio" in feature_names
    assert "seat_position_concentration_hhi" in feature_names
    assert "seat_cash_reserve_surplus_ratio" in feature_names
    assert "seat_cash_reserve_gap_ratio" in feature_names
    reward_params = (meta or {}).get("reward_params_effective") if isinstance(meta, dict) else {}
    assert float((reward_params or {}).get("risk_pressure_reward_scale") or 0.0) == 0.25
    eval_metrics = (manifest.get("metrics") or {}).get("eval") if isinstance(manifest, dict) else {}
    action_diagnostics = (eval_metrics or {}).get("action_diagnostics") if isinstance(eval_metrics, dict) else {}
    bucket_usage = (action_diagnostics or {}).get("bucket_action_usage") if isinstance(action_diagnostics, dict) else {}
    risk_response_diagnostics = (eval_metrics or {}).get("risk_response_diagnostics") if isinstance(eval_metrics, dict) else {}
    buy_execution_diagnostics = (eval_metrics or {}).get("buy_execution_diagnostics") if isinstance(eval_metrics, dict) else {}
    cash_reserve_diagnostics = (eval_metrics or {}).get("cash_reserve_diagnostics") if isinstance(eval_metrics, dict) else {}
    assert isinstance(bucket_usage, dict)
    assert isinstance(risk_response_diagnostics, dict)
    assert isinstance(buy_execution_diagnostics, dict)
    assert isinstance(cash_reserve_diagnostics, dict)
    action_space_summary = (action_diagnostics or {}).get("action_space_summary") if isinstance(action_diagnostics, dict) else {}
    assert isinstance(action_space_summary, dict)
    assert str((action_space_summary or {}).get("family") or "") == "bucketed_target_position"
    assert str((action_space_summary or {}).get("version") or "") == "v1"
    assert str((action_space_summary or {}).get("projection_mode") or "") == "target_position_ratio_v1"
    assert "动作空间=目标仓位桶(v1)" in str((action_space_summary or {}).get("summary_line") or "")
    assert int(bucket_usage.get("configured_bucket_count") or 0) == 6
    assert list(bucket_usage.get("configured_target_position_buckets") or []) == [0.0, 0.2, 0.4, 0.7, 0.9, 1.0]
    assert int(bucket_usage.get("bucket_action_total") or 0) > 0
    counts = bucket_usage.get("bucket_action_counts") if isinstance(bucket_usage.get("bucket_action_counts"), dict) else {}
    rates = bucket_usage.get("bucket_action_rates") if isinstance(bucket_usage.get("bucket_action_rates"), dict) else {}
    assert isinstance(counts, dict)
    assert isinstance(rates, dict)
    assert list(sorted(counts.keys())) == [f"bucket_{idx}" for idx in range(6)]
    assert abs(sum(float(v or 0.0) for v in rates.values()) - 1.0) < 1e-6
    by_signal = (risk_response_diagnostics or {}).get("by_signal") if isinstance(risk_response_diagnostics, dict) else {}
    assert isinstance(by_signal, dict)
    assert set(by_signal.keys()) == {"stop_loss", "take_profit"}
    assert "buy_reallocation_fill_count_mean" in buy_execution_diagnostics
    assert "buy_reallocated_value_total_mean" in buy_execution_diagnostics
    assert "cash_reserve_ratio_mean" in cash_reserve_diagnostics
    assert "reserved_cash_target_mean" in cash_reserve_diagnostics
    assert "deployable_cash_target_hint_mean" in cash_reserve_diagnostics

    shadow_path = Path(str((meta or {}).get("learned_fields_artifact_path") or ""))
    shadow = json.loads(shadow_path.read_text(encoding="utf-8"))
    symbols_payload = shadow.get("symbols") if isinstance(shadow.get("symbols"), dict) else {}
    first = symbols_payload.get("000001.SZ") or next(iter(symbols_payload.values()))
    assert isinstance(first, dict)
    assert str(first.get("env_family") or "") == "seat_portfolio_v1"
    assert isinstance(first.get("shadow_context_symbols"), list)
    assert len(list(first.get("shadow_context_symbols") or [])) >= 1
    assert "target_bucket_id" in first
    assert "target_bucket_ratio" in first


def test_rl_training_runtime_records_continuous_action_space_identity(tmp_path: Path) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ", "000003.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ","000003.SZ"]}}\n',
        encoding="utf-8",
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 2,
            "seat_target_position_buckets": [0.0, 0.2, 0.4, 0.7, 0.9, 1.0],
            "max_broad_symbols": 3,
            "max_fine_symbols": 3,
            "stage1_timesteps": 16,
            "stage2_timesteps": 8,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    assert str((meta or {}).get("action_space_family") or "") == "continuous_target_position"
    assert str((meta or {}).get("action_space_version") or "") == "v1"
    assert str((meta or {}).get("action_space_projection_mode") or "") == "target_position_ratio_v1"

    eval_metrics = (manifest.get("metrics") or {}).get("eval") if isinstance(manifest, dict) else {}
    action_diagnostics = (eval_metrics or {}).get("action_diagnostics") if isinstance(eval_metrics, dict) else {}
    bucket_usage = (action_diagnostics or {}).get("bucket_action_usage") if isinstance(action_diagnostics, dict) else None
    action_space_summary = (action_diagnostics or {}).get("action_space_summary") if isinstance(action_diagnostics, dict) else {}
    assert bucket_usage in (None, {})
    assert isinstance(action_space_summary, dict)
    assert str((action_space_summary or {}).get("family") or "") == "continuous_target_position"
    assert str((action_space_summary or {}).get("version") or "") == "v1"
    assert str((action_space_summary or {}).get("projection_mode") or "") == "target_position_ratio_v1"
    assert "动作空间=连续目标仓位(v1)" in str((action_space_summary or {}).get("summary_line") or "")
    assert "贴0边占比=" in str((action_space_summary or {}).get("summary_line") or "")
    assert "贴1边占比=" in str((action_space_summary or {}).get("summary_line") or "")
    assert "中间仓位占比=" in str((action_space_summary or {}).get("summary_line") or "")
    assert (action_space_summary or {}).get("lower_boundary_hit_rate") is not None
    assert (action_space_summary or {}).get("upper_boundary_hit_rate") is not None
    assert (action_space_summary or {}).get("non_boundary_rate") is not None

    shadow_path = Path(str((meta or {}).get("learned_fields_artifact_path") or ""))
    shadow = json.loads(shadow_path.read_text(encoding="utf-8"))
    symbols_payload = shadow.get("symbols") if isinstance(shadow.get("symbols"), dict) else {}
    first = symbols_payload.get("000001.SZ") or next(iter(symbols_payload.values()))
    assert isinstance(first, dict)
    assert str(first.get("env_family") or "") == "seat_portfolio_v1"
    assert "target_bucket_id" not in first
    assert "target_bucket_ratio" not in first
    assert "target_position_ratio_raw" in first


def test_rl_training_runtime_marks_action_diagnostics_degraded_when_action_space_summary_build_fails(
    tmp_path: Path,
    monkeypatch,
) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ", "000003.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ","000003.SZ"]}}\n',
        encoding="utf-8",
    )

    original = _build_action_space_identity
    call_counter = {"count": 0}

    def _patched_action_space_identity(*args, **kwargs):
        call_counter["count"] = int(call_counter["count"]) + 1
        if int(call_counter["count"]) >= 2:
            raise RuntimeError("simulated_action_space_summary_failure")
        return original(*args, **kwargs)

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._build_action_space_identity",
        _patched_action_space_identity,
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._evaluate_promotion_decision",
        lambda **_kwargs: {
            "decision": "promote_initial_incumbent",
            "promoted": True,
            "reason": "forced_promote_for_registry_gate_test",
            "decision_reasons": ["forced_promote_for_registry_gate_test"],
            "challenger_artifact_id": "forced",
            "challenger_compare_summary": {},
            "challenger_compare_score": 0.0,
            "compare_score_formula": {},
            "rollback_ready": True,
        },
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "env_family": "seat_portfolio_v1",
            "action_space_family": "bucketed_target_position",
            "seat_symbol_count": 2,
            "seat_target_position_buckets": [0.0, 0.2, 0.4, 0.7, 0.9, 1.0],
            "max_broad_symbols": 3,
            "max_fine_symbols": 3,
            "stage1_timesteps": 16,
            "stage2_timesteps": 8,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    eval_metrics = (manifest.get("metrics") or {}).get("eval") if isinstance(manifest, dict) else {}
    action_diagnostics = (eval_metrics or {}).get("action_diagnostics") if isinstance(eval_metrics, dict) else {}
    assert str((action_diagnostics or {}).get("status") or "") == "degraded"
    assert "action_space_summary_build_failed:simulated_action_space_summary_failure" in list(
        (action_diagnostics or {}).get("errors") or []
    )
    diag_state = (
        (action_diagnostics or {}).get("diagnostics_state")
        if isinstance((action_diagnostics or {}).get("diagnostics_state"), dict)
        else {}
    )
    components = (diag_state or {}).get("components") if isinstance((diag_state or {}).get("components"), dict) else {}
    action_space_state = (
        (components or {}).get("action_space_summary")
        if isinstance((components or {}).get("action_space_summary"), dict)
        else {}
    )
    assert str((action_space_state or {}).get("status") or "") == "error"
    reward_report = (manifest.get("metadata") or {}).get("reward_decomposition_report") if isinstance(manifest, dict) else {}
    assert str((reward_report or {}).get("status") or "") == "degraded"
    reward_audit = (manifest.get("metadata") or {}).get("reward_knob_influence_audit") if isinstance(manifest, dict) else {}
    assert bool((reward_audit or {}).get("facts_only")) is True
    assert str((reward_audit or {}).get("status") or "") in {"ready", "degraded"}
    knob_snapshot = (reward_audit or {}).get("knob_snapshot") if isinstance((reward_audit or {}).get("knob_snapshot"), dict) else {}
    influence = (reward_audit or {}).get("influence_estimates") if isinstance((reward_audit or {}).get("influence_estimates"), dict) else {}
    ratios = (reward_audit or {}).get("relative_ratio_vs_profitability_abs") if isinstance((reward_audit or {}).get("relative_ratio_vs_profitability_abs"), dict) else {}
    assert "ent_coef" in knob_snapshot
    assert "turnover_proxy_estimate" in influence
    assert "holding_count_penalty_last_mean_vs_profitability_abs" in ratios
    assert "近似影响占比审计" in " ".join(str(x) for x in ((reward_audit or {}).get("limitations") or []))
    compare_summary = (manifest.get("metadata") or {}).get("compare_summary") if isinstance(manifest, dict) else {}
    assert str((compare_summary or {}).get("status") or "") == "degraded"
    compare = (manifest.get("metrics") or {}).get("compare") if isinstance(manifest, dict) else {}
    decision = (compare or {}).get("promotion_decision") if isinstance(compare, dict) else {}
    assert str((decision or {}).get("decision") or "") == "promote_initial_incumbent"
    assert bool((decision or {}).get("promoted")) is True
    assert str((decision or {}).get("reason") or "") == "forced_promote_for_registry_gate_test"
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    assert not str((meta or {}).get("incumbent_registry_path") or "").strip()
    registry_gate = (meta or {}).get("registry_write_gate") if isinstance(meta, dict) else {}
    assert bool((registry_gate or {}).get("allowed")) is False
    assert str((registry_gate or {}).get("reason") or "") == "compare_summary_not_ready"
    assert bool((meta or {}).get("registry_write_skipped")) is True
    assert str((meta or {}).get("registry_write_skip_reason") or "") == "compare_summary_not_ready"
    serving_snapshots = (meta or {}).get("serving_model_snapshots") if isinstance(meta, dict) else {}
    assert str((serving_snapshots or {}).get("status") or "") == "skipped"
    assert str((serving_snapshots or {}).get("reason") or "") == "compare_summary_not_ready"


def test_rl_training_runtime_audits_registry_gate_block_when_compare_summary_not_ready(
    tmp_path: Path,
    monkeypatch,
) -> None:
    audit_events: list[dict[str, Any]] = []

    def _record_audit(*args, **kwargs):
        audit_events.append({"args": args, "kwargs": kwargs})

    monkeypatch.setattr("zservices.training.rl_training_runtime.audit_logger.log", _record_audit)
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.generate_trace_id",
        lambda: "test-trace-id",
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._evaluate_promotion_decision",
        lambda **_kwargs: {
            "decision": "promote_initial_incumbent",
            "promoted": True,
            "reason": "forced_promote_for_audit_test",
            "decision_reasons": ["forced_promote_for_audit_test"],
            "challenger_artifact_id": "forced",
            "challenger_compare_summary": {},
            "challenger_compare_score": 0.0,
            "compare_score_formula": {},
            "rollback_ready": True,
        },
    )

    test_rl_training_runtime_marks_action_diagnostics_degraded_when_action_space_summary_build_fails(
        tmp_path=tmp_path,
        monkeypatch=monkeypatch,
    )

    matched = [
        row
        for row in audit_events
        if str(((row.get("kwargs") or {}).get("resource") or "")) == "rl_training_registry_write_gate"
    ]
    assert matched
    details = (matched[-1].get("kwargs") or {}).get("details") if isinstance((matched[-1].get("kwargs") or {}).get("details"), dict) else {}
    assert str((details or {}).get("event") or "") == "registry_write_gate_blocked"
    assert str((details or {}).get("trace_id") or "") == "test-trace-id"
    gate = (details or {}).get("gate") if isinstance((details or {}).get("gate"), dict) else {}
    assert str((gate or {}).get("reason") or "") == "compare_summary_not_ready"


def test_seat_portfolio_env_allocates_cash_proportionally_across_buy_requests() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")

    def _df(symbol: str) -> pd.DataFrame:
        close = np.full(len(dates), 10.0)
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ"),
            "000002.SZ": _df("000002.SZ"),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        risk_pressure_reward_scale=1.0,
    )
    obs, info = env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    assert obs.shape == env.observation_space.shape
    assert list(info.get("symbols") or []) == ["000001.SZ", "000002.SZ"]

    _obs2, _reward, _terminated, _truncated, step_info = env.step(np.asarray([4, 4], dtype=int))
    trades = [t for t in list(step_info.get("trades") or []) if isinstance(t, dict) and str(t.get("action") or "") == "buy" and bool(t.get("executed"))]
    assert len(trades) == 2
    values = sorted(float(t.get("value") or 0.0) for t in trades)
    assert abs(float(step_info.get("buy_allocation_scale") or 0.0) - 0.625) < 1e-6
    assert abs(values[0] - 5000.0) < 1e-6
    assert abs(values[1] - 5000.0) < 1e-6
    buy_summary = step_info.get("buy_execution_summary") if isinstance(step_info, dict) else {}
    assert isinstance(buy_summary, dict)
    assert int(buy_summary.get("buy_request_count") or 0) == 2
    assert int(buy_summary.get("buy_trade_count") or 0) == 2
    assert int(buy_summary.get("buy_partial_fill_count") or 0) == 2
    assert int(buy_summary.get("buy_zero_fill_count") or 0) == 0
    assert int(buy_summary.get("buy_lot_size_adjusted_count") or 0) == 0
    assert int(buy_summary.get("buy_lot_size_blocked_count") or 0) == 0
    assert abs(float(buy_summary.get("requested_value_total") or 0.0) - 16000.0) < 1e-6
    assert abs(float(buy_summary.get("executed_value_total") or 0.0) - 10000.0) < 1e-6
    assert abs(float(buy_summary.get("fill_ratio_total") or 0.0) - 0.625) < 1e-6


def test_seat_portfolio_env_tracks_avg_cost_and_stop_loss_pressure() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.asarray([10.0] * 22 + [8.0] * (len(dates) - 22), dtype=float)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        risk_pressure_reward_scale=1.0,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    _obs1, _reward1, _terminated1, _truncated1, info1 = env.step(np.asarray([4], dtype=int))
    trades1 = [t for t in list(info1.get("trades") or []) if isinstance(t, dict) and bool(t.get("executed"))]
    assert trades1
    assert abs(float(env._avg_costs.get("000001.SZ") or 0.0) - 10.0) < 1e-6

    _obs2, reward2, _terminated2, _truncated2, info2 = env.step(np.asarray([4], dtype=int))
    risk_pressure = info2.get("risk_pressure_summary") if isinstance(info2, dict) else {}
    runtime_state = info2.get("risk_manager_runtime_state") if isinstance(info2, dict) else {}
    per_symbol = (risk_pressure or {}).get("per_symbol") if isinstance(risk_pressure, dict) else {}
    row = (per_symbol or {}).get("000001.SZ") if isinstance(per_symbol, dict) else {}
    assert isinstance(row, dict)
    assert bool((runtime_state or {}).get("has_error")) is False
    assert str(row.get("signal") or "") == "stop_loss"
    assert 0.0 < float(row.get("avg_cost") or 0.0) <= 10.0
    assert float(info2.get("risk_pressure_reward_adjustment") or 0.0) < 0.0
    assert float(reward2) < 0.0
    env._current_step += 1
    obs3 = env._build_state()
    seat_summary_count = 13
    seat_summary = obs3[-seat_summary_count:]
    assert float(seat_summary[4] or 0.0) > 0.0
    assert float(seat_summary[10] or 0.0) > 0.0
    slot_context = obs3[-(seat_summary_count + 7):-seat_summary_count]
    assert len(slot_context) == 7
    assert float(slot_context[0] or 0.0) > 0.0
    assert float(slot_context[2] or 0.0) < 0.0
    assert float(slot_context[3] or 0.0) == 1.0
    assert float(slot_context[4] or 0.0) == 0.0
    assert float(slot_context[5] or 0.0) > 1.0
    assert float(slot_context[6] or 0.0) == 0.0


def test_multi_symbol_env_records_runtime_risk_manager_state_error() -> None:
    import numpy as np

    class _BrokenRiskManager:
        asset_specific_risk = {}
        config = {}
        def __init__(self) -> None:
            self.calls = 0

        def get_trader_risk_params(self, _trader_id: str) -> dict:
            self.calls += 1
            if self.calls >= 2:
                raise RuntimeError("runtime_risk_params_failed")
            return {"max_position_size": 0.2}

        def check_stop_loss_take_profit(self, *, asset_id: str, entry_price: float, current_price: float):
            _ = (asset_id, entry_price, current_price)
            return "hold", current_price

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.asarray([10.0] * len(dates), dtype=float)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _MultiSymbolTradingEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        risk_manager=_BrokenRiskManager(),
    )

    env.reset(seed=1)

    assert str(getattr(env._env, "risk_manager_runtime_state_status", "") or "") == "error"
    assert "runtime_risk_params_failed" in str(
        getattr(env._env, "risk_manager_runtime_state_error", "") or ""
    )


def test_build_latest_seat_shadow_observation_returns_runtime_risk_status() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.asarray([10.0] * len(dates), dtype=float)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    obs, risk_meta, active_symbols = _build_latest_seat_shadow_observation(
        symbol_to_df={"000001.SZ": df},
        target_symbol="000001.SZ",
        seat_symbol_count=1,
        action_space_family="bucketed_target_position",
        target_position_buckets=[0.0, 0.5, 1.0],
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        risk_params_override={"max_position_size": 0.2},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        enable_market_env_features=False,
        enable_market_env_probe_features=False,
        enable_stock_behavior_features=False,
        fundamental_analyzer=None,
        fundamental_config=None,
        state_standardization_mode="window",
    )

    assert obs is not None
    assert active_symbols == ["000001.SZ"]
    assert str(risk_meta.get("runtime_state_status") or "") == "updated"


def test_seat_portfolio_env_summarizes_sellable_and_locked_position_ratios() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)

    def _df(symbol: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ"),
            "000002.SZ": _df("000002.SZ"),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    current_date = env._get_step_date(
        env=env._get_or_create_symbol_env("000001.SZ"),
        current_step=int(env._current_step),
        for_trade=False,
    )
    assert current_date is not None
    env._balance = 0.0
    env._positions = {"000001.SZ": 100.0, "000002.SZ": 100.0}
    env._avg_costs = {"000001.SZ": 10.0, "000002.SZ": 10.0}
    env._purchase_dates = {
        "000001.SZ": [(pd.Timestamp("2024-12-31"), 100.0)],
        "000002.SZ": [(pd.Timestamp(current_date), 100.0)],
    }

    obs = env._build_state()
    seat_summary = obs[-13:]
    assert abs(float(seat_summary[4] or 0.0) - 0.5) < 1e-6
    assert abs(float(seat_summary[5] or 0.0) - 0.5) < 1e-6


def test_seat_portfolio_env_summarizes_position_concentration() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)

    def _df(symbol: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ"),
            "000002.SZ": _df("000002.SZ"),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    env._balance = 0.0
    env._positions = {"000001.SZ": 150.0, "000002.SZ": 50.0}
    env._avg_costs = {"000001.SZ": 10.0, "000002.SZ": 10.0}
    env._purchase_dates = {
        "000001.SZ": [(pd.Timestamp("2024-12-31"), 150.0)],
        "000002.SZ": [(pd.Timestamp("2024-12-31"), 50.0)],
    }

    obs = env._build_state()
    seat_summary = obs[-13:]
    assert abs(float(seat_summary[6] or 0.0) - 0.75) < 1e-6
    assert abs(float(seat_summary[7] or 0.0) - 0.625) < 1e-6


def test_seat_portfolio_env_summarizes_cash_reserve_surplus_and_gap() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close_stop = np.asarray([10.0] * 22 + [8.0] * (len(dates) - 22), dtype=float)

    def _df(symbol: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close_stop,
                "high": close_stop,
                "low": close_stop,
                "close": close_stop,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close_stop,
                "ma10": close_stop,
                "ma20": close_stop,
                "ma60": close_stop,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close_stop,
                "middleband": close_stop,
                "lowerband": close_stop,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": _df("000001.SZ")},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._positions = {"000001.SZ": 100.0}
    env._avg_costs = {"000001.SZ": 10.0}
    env._purchase_dates = {"000001.SZ": [(pd.Timestamp("2024-12-31"), 100.0)]}
    env._balance = 0.0
    env._current_step = 4

    obs_gap = env._build_state()
    seat_summary_gap = obs_gap[-13:]
    assert abs(float(seat_summary_gap[10] or 0.0) - 0.5) < 1e-6
    assert abs(float(seat_summary_gap[11] or 0.0) - 0.0) < 1e-6
    assert abs(float(seat_summary_gap[12] or 0.0) - 0.5) < 1e-6

    env._balance = 1000.0
    obs_surplus = env._build_state()
    seat_summary_surplus = obs_surplus[-13:]
    expected_cash_ratio = float(1000.0 / (1000.0 + 800.0))
    expected_surplus = float(max(0.0, expected_cash_ratio - 0.5))
    assert abs(float(seat_summary_surplus[10] or 0.0) - 0.5) < 1e-6
    assert abs(float(seat_summary_surplus[11] or 0.0) - expected_surplus) < 1e-6
    assert abs(float(seat_summary_surplus[12] or 0.0) - 0.0) < 1e-6


def test_seat_portfolio_env_rewards_de_risking_under_stop_loss_pressure() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.asarray([10.0] * 22 + [8.0] * (len(dates) - 22), dtype=float)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        risk_pressure_reward_scale=1.0,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    env.step(np.asarray([4], dtype=int))
    env._purchase_dates = {"000001.SZ": [(pd.Timestamp("2024-12-20"), float(env._positions.get("000001.SZ") or 0.0))]}
    _obs2, reward2, _terminated2, _truncated2, info2 = env.step(np.asarray([1], dtype=int))
    risk_response = info2.get("risk_response_summary") if isinstance(info2, dict) else {}
    by_signal = risk_response.get("by_signal") if isinstance(risk_response, dict) else {}
    stop_loss_summary = by_signal.get("stop_loss") if isinstance(by_signal, dict) else {}
    assert int((stop_loss_summary or {}).get("seen_count") or 0) == 1
    assert int((stop_loss_summary or {}).get("de_risking_count") or 0) == 1
    assert int((stop_loss_summary or {}).get("holding_risk_count") or 0) == 0
    assert int((stop_loss_summary or {}).get("adding_risk_count") or 0) == 0
    assert float((stop_loss_summary or {}).get("avg_de_risk_ratio") or 0.0) >= 0.70
    assert float(info2.get("risk_pressure_reward_adjustment") or 0.0) > 0.0
    assert float(reward2) > -1.0


def test_seat_portfolio_env_prioritizes_stop_loss_sell_before_take_profit_sell() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close_stop = np.full(len(dates), 8.0)
    close_tp = np.full(len(dates), 12.0)

    def _df(symbol: str, close: np.ndarray) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ", close_stop),
            "000002.SZ": _df("000002.SZ", close_tp),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    env._positions = {"000001.SZ": 100.0, "000002.SZ": 100.0}
    env._avg_costs = {"000001.SZ": 10.0, "000002.SZ": 10.0}
    env._purchase_dates = {
        "000001.SZ": [(pd.Timestamp("2025-01-01"), 100.0)],
        "000002.SZ": [(pd.Timestamp("2025-01-01"), 100.0)],
    }

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([0, 0], dtype=int))
    sell_trades = [t for t in list(info.get("trades") or []) if isinstance(t, dict) and str(t.get("action") or "") == "sell" and bool(t.get("executed"))]
    assert len(sell_trades) == 2
    assert str(sell_trades[0].get("symbol") or "") == "000001.SZ"
    assert str(sell_trades[0].get("sell_priority_signal") or "") == "stop_loss"
    summary = info.get("sell_priority_summary") if isinstance(info, dict) else {}
    assert isinstance(summary, dict)
    assert list(summary.get("ordered_symbols") or [])[:2] == ["000001.SZ", "000002.SZ"]
    assert list(summary.get("ordered_signals") or [])[:2] == ["stop_loss", "take_profit"]


def test_seat_portfolio_env_reports_sell_execution_summary_and_episode_metrics() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close_stop = np.full(len(dates), 8.0)
    close_tp = np.full(len(dates), 12.0)

    def _df(symbol: str, close: np.ndarray) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ", close_stop),
            "000002.SZ": _df("000002.SZ", close_tp),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    env._episode_max_steps = 1
    env._positions = {"000001.SZ": 100.0, "000002.SZ": 100.0}
    env._avg_costs = {"000001.SZ": 10.0, "000002.SZ": 10.0}
    env._purchase_dates = {
        "000001.SZ": [(pd.Timestamp("2025-01-01"), 100.0)],
        "000002.SZ": [(pd.Timestamp("2025-01-01"), 100.0)],
    }

    _obs, _reward, terminated, _truncated, info = env.step(np.asarray([0, 0], dtype=int))
    assert terminated is True

    summary = info.get("sell_execution_summary") if isinstance(info, dict) else {}
    assert isinstance(summary, dict)
    assert int(summary.get("sell_trade_count") or 0) == 2
    by_signal = summary.get("by_signal") if isinstance(summary.get("by_signal"), dict) else {}
    assert int(by_signal.get("stop_loss") or 0) == 1
    assert int(by_signal.get("take_profit") or 0) == 1
    assert int(by_signal.get("rebalance") or 0) == 0
    assert float(summary.get("stop_loss_realized_pnl_ratio_mean") or 0.0) < 0.0
    assert float(summary.get("take_profit_realized_pnl_ratio_mean") or 0.0) > 0.0

    episode_metrics = info.get("episode_metrics") if isinstance(info, dict) else {}
    assert isinstance(episode_metrics, dict)
    assert int(episode_metrics.get("sell_trade_count") or 0) == 2
    assert int(episode_metrics.get("sell_stop_loss_count") or 0) == 1
    assert int(episode_metrics.get("sell_take_profit_count") or 0) == 1
    assert int(episode_metrics.get("sell_rebalance_count") or 0) == 0
    assert float(episode_metrics.get("sell_stop_loss_realized_pnl_ratio_mean") or 0.0) < 0.0
    assert float(episode_metrics.get("sell_take_profit_realized_pnl_ratio_mean") or 0.0) > 0.0
    risk_response = info.get("risk_response_summary") if isinstance(info, dict) else {}
    by_signal_response = risk_response.get("by_signal") if isinstance(risk_response, dict) else {}
    stop_loss_response = by_signal_response.get("stop_loss") if isinstance(by_signal_response, dict) else {}
    take_profit_response = by_signal_response.get("take_profit") if isinstance(by_signal_response, dict) else {}
    assert int((stop_loss_response or {}).get("seen_count") or 0) == 1
    assert int((stop_loss_response or {}).get("de_risking_count") or 0) == 1
    assert int((take_profit_response or {}).get("seen_count") or 0) == 1
    assert int((take_profit_response or {}).get("de_risking_count") or 0) == 1
    episode_risk_response = episode_metrics.get("risk_response_summary") if isinstance(episode_metrics, dict) else {}
    episode_by_signal_response = episode_risk_response.get("by_signal") if isinstance(episode_risk_response, dict) else {}
    assert int((((episode_by_signal_response.get("stop_loss") if isinstance(episode_by_signal_response, dict) else {}) or {}).get("seen_count") or 0)) == 1
    assert int((((episode_by_signal_response.get("take_profit") if isinstance(episode_by_signal_response, dict) else {}) or {}).get("seen_count") or 0)) == 1


def test_seat_portfolio_env_reports_adding_risk_when_buying_under_stop_loss_pressure() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.asarray([10.0] * 22 + [8.0] * (len(dates) - 22), dtype=float)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        risk_pressure_reward_scale=0.0,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env.step(np.asarray([4], dtype=int))
    env._purchase_dates = {"000001.SZ": [(pd.Timestamp("2024-12-20"), float(env._positions.get("000001.SZ") or 0.0))]}
    _obs2, _reward2, _terminated2, _truncated2, info2 = env.step(np.asarray([4], dtype=int))
    risk_response = info2.get("risk_response_summary") if isinstance(info2, dict) else {}
    by_signal = risk_response.get("by_signal") if isinstance(risk_response, dict) else {}
    stop_loss_summary = by_signal.get("stop_loss") if isinstance(by_signal, dict) else {}
    assert int((stop_loss_summary or {}).get("seen_count") or 0) == 1
    assert int((stop_loss_summary or {}).get("adding_risk_count") or 0) == 1
    assert float((stop_loss_summary or {}).get("adding_risk_rate") or 0.0) == 1.0


def test_seat_portfolio_env_reports_buy_execution_summary_in_episode_metrics() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)

    def _df(symbol: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ"),
            "000002.SZ": _df("000002.SZ"),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    env._episode_max_steps = 1

    _obs, _reward, terminated, _truncated, info = env.step(np.asarray([4, 4], dtype=int))
    assert terminated is True

    episode_metrics = info.get("episode_metrics") if isinstance(info, dict) else {}
    assert isinstance(episode_metrics, dict)
    assert int(episode_metrics.get("buy_request_count") or 0) == 2
    assert int(episode_metrics.get("buy_trade_count") or 0) == 2
    assert int(episode_metrics.get("buy_partial_fill_count") or 0) == 2
    assert int(episode_metrics.get("buy_zero_fill_count") or 0) == 0
    assert int(episode_metrics.get("buy_lot_size_adjusted_count") or 0) == 0
    assert int(episode_metrics.get("buy_lot_size_blocked_count") or 0) == 0
    assert abs(float(episode_metrics.get("buy_requested_value_total") or 0.0) - 16000.0) < 1e-6
    assert abs(float(episode_metrics.get("buy_executed_value_total") or 0.0) - 10000.0) < 1e-6
    assert abs(float(episode_metrics.get("buy_fill_ratio_total") or 0.0) - 0.625) < 1e-6


def test_seat_portfolio_env_reports_bucket_action_summary_in_info_and_episode_metrics() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)

    def _df(symbol: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ"),
            "000002.SZ": _df("000002.SZ"),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    env._episode_max_steps = 1

    _obs, _reward, terminated, _truncated, info = env.step(np.asarray([0, 4], dtype=int))
    assert terminated is True
    assert list(info.get("slot_target_bucket_ids") or []) == [0, 4]

    summary = info.get("bucket_action_summary") if isinstance(info, dict) else {}
    assert isinstance(summary, dict)
    counts = summary.get("bucket_action_counts") if isinstance(summary.get("bucket_action_counts"), dict) else {}
    rates = summary.get("bucket_action_rates") if isinstance(summary.get("bucket_action_rates"), dict) else {}
    assert int(summary.get("configured_bucket_count") or 0) == 5
    assert list(summary.get("configured_target_position_buckets") or []) == [0.0, 0.25, 0.5, 0.75, 1.0]
    assert int(summary.get("bucket_action_total") or 0) == 2
    assert int((counts or {}).get("bucket_0") or 0) == 1
    assert int((counts or {}).get("bucket_4") or 0) == 1
    assert abs(float((rates or {}).get("bucket_0") or 0.0) - 0.5) < 1e-6
    assert abs(float((rates or {}).get("bucket_4") or 0.0) - 0.5) < 1e-6
    assert abs(float(summary.get("zero_bucket_rate") or 0.0) - 0.5) < 1e-6
    assert abs(float(summary.get("top_bucket_rate") or 0.0) - 0.5) < 1e-6
    assert abs(float(summary.get("edge_bucket_rate") or 0.0) - 1.0) < 1e-6
    assert abs(float(summary.get("non_edge_bucket_rate") or 0.0) - 0.0) < 1e-6
    assert int(summary.get("distinct_bucket_count") or 0) == 2
    assert abs(float(summary.get("avg_target_bucket_id") or 0.0) - 2.0) < 1e-6
    assert abs(float(summary.get("avg_target_position_ratio") or 0.0) - 0.4) < 1e-6
    assert bool(summary.get("bucket_saturation_suspected")) is False

    episode_metrics = info.get("episode_metrics") if isinstance(info, dict) else {}
    assert isinstance(episode_metrics, dict)
    episode_summary = (
        episode_metrics.get("bucket_action_summary")
        if isinstance(episode_metrics.get("bucket_action_summary"), dict)
        else {}
    )
    assert isinstance(episode_summary, dict)
    assert int(episode_summary.get("bucket_action_total") or 0) == 2
    assert abs(float(episode_summary.get("avg_target_position_ratio") or 0.0) - 0.4) < 1e-6


def test_seat_portfolio_env_supports_continuous_target_position_actions() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)

    def _df(symbol: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ"),
            "000002.SZ": _df("000002.SZ"),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        action_space_family="continuous_target_position",
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    _obs0, reset_info = env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    env._episode_max_steps = 1

    assert tuple(env.action_space.shape) == (2,)
    assert str(reset_info.get("action_space_family") or "") == "continuous_target_position"

    _obs, _reward, terminated, _truncated, info = env.step(np.asarray([0.5, 1.0], dtype=np.float32))
    assert terminated is True
    assert str(info.get("action_space_family") or "") == "continuous_target_position"
    assert list(info.get("slot_target_bucket_ids") or []) == []
    assert "bucket_action_summary" not in info
    raw_ratios = list(info.get("slot_target_position_ratio_raws") or [])
    target_ratios = list(info.get("slot_target_position_ratios") or [])
    assert len(raw_ratios) == 2
    assert len(target_ratios) == 2
    assert abs(float(raw_ratios[0]) - 0.5) < 1e-6
    assert abs(float(raw_ratios[1]) - 1.0) < 1e-6
    assert abs(float(target_ratios[0]) - 0.4) < 1e-6
    assert abs(float(target_ratios[1]) - 0.8) < 1e-6

    episode_metrics = info.get("episode_metrics") if isinstance(info, dict) else {}
    assert isinstance(episode_metrics, dict)
    assert "bucket_action_summary" not in episode_metrics


def test_build_action_space_identity_surfaces_continuous_edge_breakdown() -> None:
    out = _build_action_space_identity(
        env_family="seat_portfolio_v1",
        action_space_family="continuous_target_position",
        continuous_action_usage={
            "boundary_hit_rate": 0.7,
            "lower_boundary_hit_rate": 0.3,
            "upper_boundary_hit_rate": 0.4,
            "non_boundary_rate": 0.3,
            "avg_target_position_ratio": 0.42,
            "avg_target_position_delta_abs": 0.18,
        },
    )

    assert isinstance(out, dict)
    assert str(out.get("family") or "") == "continuous_target_position"
    assert abs(float(out.get("boundary_hit_rate") or 0.0) - 0.7) < 1e-6
    assert abs(float(out.get("lower_boundary_hit_rate") or 0.0) - 0.3) < 1e-6
    assert abs(float(out.get("upper_boundary_hit_rate") or 0.0) - 0.4) < 1e-6
    assert abs(float(out.get("non_boundary_rate") or 0.0) - 0.3) < 1e-6
    summary_line = str(out.get("summary_line") or "")
    assert "贴0边占比=30.0%" in summary_line
    assert "贴1边占比=40.0%" in summary_line
    assert "中间仓位占比=30.0%" in summary_line


def test_seat_portfolio_env_buy_rounds_down_to_a_share_lot_size() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=1_500.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([4], dtype=int))
    buy_trades = [
        t for t in list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "buy" and bool(t.get("executed"))
    ]
    assert len(buy_trades) == 1
    assert float(buy_trades[0].get("requested_buy_shares") or 0.0) == 120.0
    assert float(buy_trades[0].get("shares") or 0.0) == 100.0
    assert int(buy_trades[0].get("buy_lot_size") or 0) == 100
    assert abs(float(env._positions.get("000001.SZ") or 0.0) - 100.0) < 1e-6
    assert abs(float(env._balance) - 500.0) < 1e-6

    buy_summary = info.get("buy_execution_summary") if isinstance(info, dict) else {}
    assert isinstance(buy_summary, dict)
    assert int(buy_summary.get("buy_lot_size_adjusted_count") or 0) == 1
    assert int(buy_summary.get("buy_lot_size_blocked_count") or 0) == 0
    assert abs(float(buy_summary.get("executed_value_total") or 0.0) - 1000.0) < 1e-6


def test_seat_portfolio_env_blocks_buy_when_less_than_one_a_share_lot() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=900.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([4], dtype=int))
    buy_trades = [
        t for t in list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "buy"
    ]
    assert len(buy_trades) == 1
    assert bool(buy_trades[0].get("executed")) is False
    assert str(buy_trades[0].get("reason") or "") == "lot_size_blocked"
    assert float(buy_trades[0].get("requested_buy_shares") or 0.0) == 72.0
    assert int(buy_trades[0].get("buy_lot_size") or 0) == 100
    assert abs(float(env._positions.get("000001.SZ") or 0.0)) < 1e-6
    assert abs(float(env._balance) - 900.0) < 1e-6

    buy_summary = info.get("buy_execution_summary") if isinstance(info, dict) else {}
    assert isinstance(buy_summary, dict)
    assert int(buy_summary.get("buy_trade_count") or 0) == 0
    assert int(buy_summary.get("buy_zero_fill_count") or 0) == 1
    assert int(buy_summary.get("buy_lot_size_blocked_count") or 0) == 1


def test_seat_portfolio_env_reallocates_leftover_cash_after_lot_rounding() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 1.0)

    def _df(symbol: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ"),
            "000002.SZ": _df("000002.SZ"),
        },
        window_size=20,
        initial_balance=350.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([4, 4], dtype=int))
    trades = [
        t for t in list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "buy" and bool(t.get("executed"))
    ]
    assert len(trades) == 3
    reallocated = [t for t in trades if bool(t.get("buy_reallocation_fill"))]
    assert len(reallocated) == 1
    assert str(reallocated[0].get("symbol") or "") == "000001.SZ"
    assert float(reallocated[0].get("value") or 0.0) == 100.0
    assert abs(float(env._positions.get("000001.SZ") or 0.0) - 200.0) < 1e-6
    assert abs(float(env._positions.get("000002.SZ") or 0.0) - 100.0) < 1e-6
    assert abs(float(env._balance) - 50.0) < 1e-6

    buy_summary = info.get("buy_execution_summary") if isinstance(info, dict) else {}
    assert isinstance(buy_summary, dict)
    assert int(buy_summary.get("buy_request_count") or 0) == 2
    assert int(buy_summary.get("buy_trade_count") or 0) == 2
    assert int(buy_summary.get("buy_partial_fill_count") or 0) == 2
    assert int(buy_summary.get("buy_zero_fill_count") or 0) == 0
    assert int(buy_summary.get("buy_lot_size_adjusted_count") or 0) == 2
    assert int(buy_summary.get("buy_lot_size_blocked_count") or 0) == 0
    assert int(buy_summary.get("buy_reallocation_fill_count") or 0) == 1
    assert abs(float(buy_summary.get("buy_reallocated_value_total") or 0.0) - 100.0) < 1e-6
    assert abs(float(buy_summary.get("requested_value_total") or 0.0) - 560.0) < 1e-6
    assert abs(float(buy_summary.get("executed_value_total") or 0.0) - 300.0) < 1e-6


def test_seat_portfolio_env_blocks_buy_when_limit_up(monkeypatch) -> None:
    import numpy as np

    import zservices.training.rl_training_runtime as mod

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )
    monkeypatch.setattr(mod, "load_suspend_snapshot", lambda _trade_date: set())
    monkeypatch.setattr(
        mod,
        "load_stk_limit_snapshot",
        lambda _trade_date: {"000001.SZ": {"up_limit": 10.0, "down_limit": 9.0}},
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([4], dtype=int))
    buy_trades = [
        t for t in list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "buy"
    ]
    assert len(buy_trades) == 1
    assert bool(buy_trades[0].get("executed")) is False
    assert str(buy_trades[0].get("reason") or "") == "limit_up_block_buy"
    assert abs(float(env._positions.get("000001.SZ") or 0.0)) < 1e-6


def test_seat_portfolio_env_blocks_sell_when_suspended(monkeypatch) -> None:
    import numpy as np

    import zservices.training.rl_training_runtime as mod

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )
    monkeypatch.setattr(mod, "load_suspend_snapshot", lambda _trade_date: {"000001.SZ"})
    monkeypatch.setattr(mod, "load_stk_limit_snapshot", lambda _trade_date: {})

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._positions = {"000001.SZ": 100.0}
    env._avg_costs = {"000001.SZ": 10.0}
    env._purchase_dates = {"000001.SZ": [(pd.Timestamp("2025-01-01"), 100.0)]}

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([0], dtype=int))
    sell_trades = [
        t for t in list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "sell"
    ]
    assert len(sell_trades) == 1
    assert bool(sell_trades[0].get("executed")) is False
    assert str(sell_trades[0].get("reason") or "") == "suspended_snapshot"
    assert abs(float(env._positions.get("000001.SZ") or 0.0) - 100.0) < 1e-6


def test_seat_portfolio_env_only_sells_preexisting_lot_under_t_plus_1() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._positions = {"000001.SZ": 200.0}
    env._avg_costs = {"000001.SZ": 10.0}
    next_trade_date = env._get_step_date(
        env=env._get_or_create_symbol_env("000001.SZ"),
        current_step=1,
        for_trade=True,
    )
    assert next_trade_date is not None
    env._purchase_dates = {
        "000001.SZ": [
            (pd.Timestamp("2025-01-05"), 100.0),
            (pd.Timestamp(next_trade_date), 100.0),
        ]
    }

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([0], dtype=int))
    sell_trades = [
        t for t in list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "sell" and bool(t.get("executed"))
    ]
    assert len(sell_trades) == 1
    assert abs(float(sell_trades[0].get("shares") or 0.0) - 100.0) < 1e-6
    assert abs(float(sell_trades[0].get("sellable_shares") or 0.0) - 100.0) < 1e-6
    assert abs(float(env._positions.get("000001.SZ") or 0.0) - 100.0) < 1e-6
    remaining_lots = list(env._purchase_dates.get("000001.SZ") or [])
    assert len(remaining_lots) == 1
    assert pd.Timestamp(remaining_lots[0][0]) == pd.Timestamp(next_trade_date)
    assert abs(float(remaining_lots[0][1] or 0.0) - 100.0) < 1e-6


def test_seat_portfolio_env_reports_cash_reserve_hint_when_stop_loss_pressure_blocks_exit() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close_stop = np.asarray([10.0] * 22 + [8.0] * (len(dates) - 22), dtype=float)
    close_buy = np.full(len(dates), 10.0)

    def _df(symbol: str, close: np.ndarray) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ", close_stop),
            "000002.SZ": _df("000002.SZ", close_buy),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    env._positions = {"000001.SZ": 100.0, "000002.SZ": 0.0}
    env._avg_costs = {"000001.SZ": 10.0, "000002.SZ": 0.0}
    env._purchase_dates = {
        "000001.SZ": [(pd.Timestamp("2025-01-23"), 100.0)],
        "000002.SZ": [],
    }
    env._current_step = 1

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([0, 4], dtype=int))
    controls = info.get("buy_side_risk_controls") if isinstance(info, dict) else {}
    assert isinstance(controls, dict)
    assert str(controls.get("mode") or "") == "diagnostic_only"
    assert float(controls.get("cash_reserve_ratio") or 0.0) >= 0.20
    assert float(info.get("buy_allocation_scale") or 0.0) == float(info.get("buy_base_allocation_scale") or 0.0)
    episode_metrics = env.get_performance_metrics()
    cash_reserve_summary = episode_metrics.get("cash_reserve_summary") if isinstance(episode_metrics, dict) else {}
    assert isinstance(cash_reserve_summary, dict)
    assert int(cash_reserve_summary.get("pressured_step_count") or 0) >= 1
    assert float(cash_reserve_summary.get("cash_reserve_ratio_mean") or 0.0) >= 0.20
    assert float(cash_reserve_summary.get("reserved_cash_target_mean") or 0.0) >= 0.0
    assert float(cash_reserve_summary.get("deployable_cash_target_hint_mean") or 0.0) >= 0.0

    buy_trades = [
        t for t in list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "buy" and bool(t.get("executed"))
    ]
    assert len(buy_trades) == 1
    assert float(buy_trades[0].get("value") or 0.0) <= float(buy_trades[0].get("requested_buy_value") or 0.0)
    assert float(buy_trades[0].get("shares") or 0.0) % 100.0 == 0.0
    assert int(buy_trades[0].get("buy_lot_size") or 0) == 100


def test_summarize_training_evidence_surfaces_d1_observation_context(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_trader_signals_snapshot as mod

    run_dir = tmp_path / "runtime_data" / "training_runs" / "rl_stable_demo"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    shadow_path = run_dir / "learning_fields_shadow.json"

    manifest_path.write_text(
        json.dumps(
            {
                "run_id": "rl_stable_demo",
                "status": "completed",
                "metrics": {
                    "quality_gate": {"passed": True, "reasons": []},
                    "evidence_gate": {"passed": True},
                    "eval": {
                        "episodes": 15,
                        "episode_metrics": [{"episode": 1}],
                        "action_diagnostics": {
                            "action_space_summary": {
                                "family": "bucketed_target_position",
                                "version": "v1",
                                "projection_mode": "target_position_ratio_v1",
                                "summary_line": "动作空间=目标仓位桶(v1)｜投影=target_position_ratio_v1｜档位=5｜边缘桶占比=100.0%｜平均目标仓位=60.0%",
                            },
                            "bucket_action_usage": {
                                "configured_bucket_count": 5,
                                "configured_target_position_buckets": [0.0, 0.25, 0.5, 0.75, 1.0],
                                "bucket_action_counts": {
                                    "bucket_0": 8,
                                    "bucket_1": 0,
                                    "bucket_2": 0,
                                    "bucket_3": 0,
                                    "bucket_4": 12,
                                },
                                "bucket_action_rates": {
                                    "bucket_0": 0.4,
                                    "bucket_1": 0.0,
                                    "bucket_2": 0.0,
                                    "bucket_3": 0.0,
                                    "bucket_4": 0.6,
                                },
                                "edge_bucket_rate": 1.0,
                                "non_edge_bucket_rate": 0.0,
                                "distinct_bucket_count": 2,
                                "avg_target_bucket_id": 2.4,
                                "avg_target_position_ratio": 0.6,
                                "bucket_saturation_suspected": True,
                            }
                        },
                        "risk_response_diagnostics": {
                            "by_signal": {
                                "stop_loss": {
                                    "seen_count_total": 3,
                                    "de_risking_count_total": 2,
                                    "holding_risk_count_total": 0,
                                    "adding_risk_count_total": 1,
                                    "de_risk_rate": 2.0 / 3.0,
                                    "adding_risk_rate": 1.0 / 3.0,
                                    "avg_de_risk_ratio": 0.7,
                                },
                                "take_profit": {
                                    "seen_count_total": 2,
                                    "de_risking_count_total": 2,
                                    "holding_risk_count_total": 0,
                                    "adding_risk_count_total": 0,
                                    "de_risk_rate": 1.0,
                                    "adding_risk_rate": 0.0,
                                    "avg_de_risk_ratio": 0.5,
                                },
                            }
                        },
                        "buy_execution_diagnostics": {
                            "buy_request_count_mean": 2.0,
                            "buy_trade_count_mean": 1.0,
                            "buy_partial_fill_count_mean": 1.0,
                            "buy_reallocation_fill_count_mean": 1.0,
                            "buy_reallocated_value_total_mean": 100.0,
                            "buy_fill_ratio_total_mean": 0.625,
                        },
                        "cash_reserve_diagnostics": {
                            "cash_reserve_step_count_mean": 6.0,
                            "cash_reserve_pressured_step_count_mean": 2.0,
                            "cash_reserve_ratio_mean": 0.2,
                            "reserved_cash_target_mean": 2000.0,
                            "deployable_cash_target_hint_mean": 8000.0,
                        },
                        "sell_execution_diagnostics": {
                            "sell_trade_count_mean": 2.0,
                            "sell_stop_loss_count_mean": 1.0,
                            "sell_take_profit_count_mean": 1.0,
                            "sell_rebalance_count_mean": 0.0,
                            "sell_realized_pnl_ratio_mean": -0.05,
                            "sell_stop_loss_realized_pnl_ratio_mean": -0.20,
                            "sell_take_profit_realized_pnl_ratio_mean": 0.10,
                            "sell_rebalance_realized_pnl_ratio_mean": None,
                        },
                    },
                },
                "stages": {
                    "stage1": {"timesteps": 64},
                    "stage2": {"timesteps": 32},
                },
                "metadata": {
                    "latest_complete_trade_date": "20260311",
                    "observation_schema_version": "d1_observation_v2",
                    "feature_set_id": "d1_observation_v2__tech21__fund0__sector7__cyq4__market6__portfolio5",
                    "action_space_family": "bucketed_target_position",
                    "action_space_version": "v1",
                    "action_space_projection_mode": "target_position_ratio_v1",
                    "optimization_context": {
                        "optimization_lane": "algo_tune",
                        "optimization_pack_id": "stable_algo_tune_v1",
                        "compare_baseline_run_id": "rl_stable_baseline_001",
                        "compare_baseline_artifact_id": "artifact_baseline_001",
                        "compare_baseline_source": "explicit_metadata",
                        "optimization_summary_line": "优化类型=算法调优｜优化包=stable_algo_tune_v1｜对照基线=rl_stable_baseline_001",
                    },
                    "registry_write_gate": {
                        "allowed": False,
                        "status": "blocked",
                        "reason": "compare_summary_not_ready",
                        "compare_summary_status": "degraded",
                    },
                    "observation_preflight": {
                        "status": "success",
                        "reason": "ok",
                        "latest_date_based_complete_trade_date": "20260311",
                        "required_sources": ["moneyflow", "ths_daily", "moneyflow_ind_ths", "moneyflow_cnt_ths", "cyq_perf"],
                        "source_latest_dates": {
                            "moneyflow": "20260311",
                            "ths_daily": "20260311",
                            "moneyflow_ind_ths": "20260311",
                            "moneyflow_cnt_ths": "20260311",
                        },
                        "cyq_missing_symbols_count": 0,
                        "cyq_missing_symbols_sample": [],
                        "cyq_missing_columns_by_symbol": {},
                        "sector_mapping": {"status": "success", "missing_sector_codes_sample": []},
                        "auto_repair_hints": {
                            "required_open_day_repair": {
                                "eligible": False,
                                "dataset_keys": [],
                                "source_names": [],
                                "target_trade_date": "20260311",
                            },
                            "cyq_history_bootstrap": {
                                "eligible": False,
                                "symbols_count": 0,
                                "symbols_sample": [],
                            },
                            "manual_investigation": {"required": False, "reasons": []},
                        },
                    },
                    "sector_features": {"enabled_effective": True},
                    "cyq_features": {"enabled_effective": True},
                    "market_env_features": {"enabled_effective": True},
                    "learned_fields_artifact_path": str(shadow_path.as_posix()),
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    shadow_path.write_text(
        json.dumps(
            {
                "mode": "shadow",
                "symbols": {
                    "000001.SZ": {
                        "action_name": "buy",
                        "observation_builder_id": "stable_trading_env_v6",
                        "observation_schema_version": "d1_observation_v2",
                        "feature_set_id": "d1_observation_v2__tech21__fund0__sector7__cyq4__market6__portfolio5",
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    (tmp_path / "runtime_data" / "required_open_day_snapshot_gap_repair_last.json").write_text(
        json.dumps(
            {
                "status": "success",
                "end_day": "20260311",
                "missing_required_end_day_keys": [],
                "attempted_repairs": [
                    {"dataset_key": "ths_daily_snapshot", "day": "20260311"},
                    {"dataset_key": "ths_industry_moneyflow_snapshot", "day": "20260311"},
                    {"dataset_key": "ths_concept_moneyflow_snapshot", "day": "20260311"},
                ],
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    out = mod._summarize_training_evidence(
        symbol="000001.SZ",
        training_run_id="rl_stable_demo",
        training_manifest_path=str(manifest_path.as_posix()),
        cache={},
    )

    assert isinstance(out, dict)
    assert bool(out.get("ready_for_learned_fields")) is True
    assert list(out.get("quality_gate_reasons") or []) == []
    assert str(out.get("observation_preflight_status") or "") == "success"
    assert str(out.get("latest_complete_trade_date") or "") == "20260311"
    assert str(out.get("latest_date_based_complete_trade_date") or "") == "20260311"
    assert str(out.get("observation_latest_complete_trade_date_resolution_status") or "") == "exact_date_based"
    assert list(out.get("observation_required_sources") or []) == ["moneyflow", "ths_daily", "moneyflow_ind_ths", "moneyflow_cnt_ths", "cyq_perf"]
    assert str(((out.get("observation_source_latest_dates") or {}).get("ths_daily") or "")) == "20260311"
    assert int(out.get("observation_cyq_missing_symbols_count") or 0) == 0
    assert int(out.get("observation_cyq_suspend_exempt_symbol_count") or 0) == 0
    assert str(out.get("observation_sector_mapping_status") or "") == "success"
    assert bool(out.get("observation_auto_repair_required_open_day_eligible")) is False
    assert bool(out.get("observation_auto_repair_cyq_history_bootstrap_eligible")) is False
    assert bool(out.get("observation_auto_repair_manual_investigation_required")) is False
    assert str(out.get("observation_required_open_day_repair_alignment_status") or "") == "not_needed"
    assert bool(out.get("enable_sector_features_effective")) is True
    assert bool(out.get("enable_cyq_features_effective")) is True
    assert str(out.get("observation_schema_version") or "") == "d1_observation_v2"
    assert str(out.get("feature_set_id") or "") == "d1_observation_v2__tech21__fund0__sector7__cyq4__market6__portfolio5"
    assert str(out.get("action_space_family") or "") == "bucketed_target_position"
    assert str(out.get("action_space_version") or "") == "v1"
    assert str(out.get("action_space_projection_mode") or "") == "target_position_ratio_v1"
    assert bool(out.get("action_space_summary_found")) is True
    assert "动作空间=目标仓位桶(v1)" in str(out.get("action_space_summary_line") or "")
    assert bool(out.get("optimization_context_found")) is True
    assert str(out.get("optimization_lane") or "") == "algo_tune"
    assert str(out.get("optimization_pack_id") or "") == "stable_algo_tune_v1"
    assert str(out.get("compare_baseline_run_id") or "") == "rl_stable_baseline_001"
    assert str(out.get("compare_baseline_source") or "") == "explicit_metadata"
    assert "优化类型=算法调优" in str(out.get("optimization_summary_line") or "")
    assert bool(out.get("registry_write_gate_found")) is True
    assert bool(out.get("registry_write_gate_allowed")) is False
    assert str(out.get("registry_write_gate_reason") or "") == "compare_summary_not_ready"
    assert "训练对比摘要未就绪" in str(out.get("registry_write_gate_summary_line") or "")
    assert str(out.get("shadow_observation_builder_id") or "") == "stable_trading_env_v6"
    assert bool(out.get("bucket_action_usage_found")) is True
    assert int(out.get("bucket_configured_count") or 0) == 5
    assert int(out.get("bucket_distinct_bucket_count") or 0) == 2
    assert abs(float(out.get("bucket_edge_rate") or 0.0) - 1.0) < 1e-6
    assert abs(float(out.get("bucket_avg_target_position_ratio") or 0.0) - 0.6) < 1e-6
    assert bool(out.get("bucket_saturation_suspected")) is True
    assert "bucket=5档" in str(out.get("bucket_action_usage_summary_line") or "")
    assert bool(out.get("risk_response_observed")) is True
    assert int(out.get("risk_stop_loss_seen_count") or 0) == 3
    assert abs(float(out.get("risk_stop_loss_de_risk_rate") or 0.0) - (2.0 / 3.0)) < 1e-6
    assert abs(float(out.get("risk_stop_loss_adding_risk_rate") or 0.0) - (1.0 / 3.0)) < 1e-6
    assert int(out.get("risk_take_profit_seen_count") or 0) == 2
    assert "止损响应=3次" in str(out.get("risk_response_summary_line") or "")
    assert bool(out.get("buy_execution_observed")) is True
    assert bool(out.get("buy_reallocation_observed")) is True
    assert abs(float(out.get("buy_fill_ratio_total_mean") or 0.0) - 0.625) < 1e-6
    assert abs(float(out.get("buy_reallocation_fill_count_mean") or 0.0) - 1.0) < 1e-6
    assert abs(float(out.get("buy_reallocated_value_total_mean") or 0.0) - 100.0) < 1e-6
    assert "买入满足率=62.5%" in str(out.get("buy_execution_summary_line") or "")
    assert "二次回填=1.0次" in str(out.get("buy_execution_summary_line") or "")
    assert bool(out.get("cash_reserve_observed")) is True
    assert abs(float(out.get("cash_reserve_ratio_mean") or 0.0) - 0.2) < 1e-6
    assert abs(float(out.get("reserved_cash_target_mean") or 0.0) - 2000.0) < 1e-6
    assert abs(float(out.get("deployable_cash_target_hint_mean") or 0.0) - 8000.0) < 1e-6
    assert "现金保留提示=20.0%" in str(out.get("cash_reserve_summary_line") or "")
    assert "目标留现=2000.0" in str(out.get("cash_reserve_summary_line") or "")
    assert bool(out.get("sell_execution_observed")) is True
    assert abs(float(out.get("sell_trade_count_mean") or 0.0) - 2.0) < 1e-6
    assert abs(float(out.get("sell_stop_loss_count_mean") or 0.0) - 1.0) < 1e-6
    assert abs(float(out.get("sell_take_profit_count_mean") or 0.0) - 1.0) < 1e-6
    assert abs(float(out.get("sell_realized_pnl_ratio_mean") or 0.0) - (-0.05)) < 1e-6
    assert "卖出执行=2.0笔" in str(out.get("sell_execution_summary_line") or "")
    assert "信号=止损=1.0/止盈=1.0" in str(out.get("sell_execution_summary_line") or "")


def test_summarize_training_evidence_surfaces_suspend_exemption_and_resolution_status(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_trader_signals_snapshot as mod

    run_dir = tmp_path / "runtime_data" / "training_runs" / "rl_stable_demo_suspend"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    shadow_path = run_dir / "learning_fields_shadow.json"

    manifest_path.write_text(
        json.dumps(
            {
                "run_id": "rl_stable_demo_suspend",
                "status": "completed",
                "metrics": {
                    "quality_gate": {"passed": True, "reasons": []},
                    "evidence_gate": {"passed": True},
                    "eval": {"episodes": 15, "episode_metrics": [{"episode": 1}]},
                },
                "stages": {"stage1": {"timesteps": 64}, "stage2": {"timesteps": 32}},
                "metadata": {
                    "latest_complete_trade_date": "20260306",
                    "observation_preflight": {
                        "status": "success",
                        "reason": "ok",
                        "latest_date_based_complete_trade_date": "20260306",
                        "latest_complete_trade_date_resolution_status": "exact_date_based_with_suspend_exemption",
                        "required_sources": ["moneyflow", "ths_daily", "moneyflow_ind_ths", "moneyflow_cnt_ths", "cyq_perf"],
                        "source_latest_dates": {
                            "moneyflow": "20260306",
                            "ths_daily": "20260306",
                            "moneyflow_ind_ths": "20260306",
                            "moneyflow_cnt_ths": "20260306",
                        },
                        "cyq_missing_symbols_count": 0,
                        "cyq_missing_symbols_sample": [],
                        "cyq_missing_columns_by_symbol": {},
                        "cyq_suspend_exempt_symbol_count": 1,
                        "cyq_suspend_exempt_symbols_sample": ["600673.SH"],
                        "cyq_tradability_context_missing_symbols_sample": [],
                        "sector_mapping": {"status": "success", "missing_sector_codes_sample": []},
                        "auto_repair_hints": {
                            "required_open_day_repair": {"eligible": False, "dataset_keys": [], "source_names": [], "target_trade_date": "20260306"},
                            "cyq_history_bootstrap": {"eligible": False, "symbols_count": 0, "symbols_sample": []},
                            "manual_investigation": {"required": False, "reasons": []},
                        },
                    },
                    "sector_features": {"enabled_effective": True},
                    "cyq_features": {"enabled_effective": True},
                    "learned_fields_artifact_path": str(shadow_path.as_posix()),
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    shadow_path.write_text(
        json.dumps(
            {
                "mode": "shadow",
                "symbols": {
                    "600673.SH": {
                        "action_name": "hold",
                        "observation_builder_id": "stable_trading_env_v6",
                        "observation_schema_version": "d1_observation_v2",
                        "feature_set_id": "d1_observation_v2__tech21__fund0__sector7__cyq4__market6__portfolio5",
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    out = mod._summarize_training_evidence(
        symbol="600673.SH",
        training_run_id="rl_stable_demo_suspend",
        training_manifest_path=str(manifest_path.as_posix()),
        cache={},
    )

    assert isinstance(out, dict)
    assert list(out.get("quality_gate_reasons") or []) == []
    assert str(out.get("observation_latest_complete_trade_date_resolution_status") or "") == "exact_date_based_with_suspend_exemption"
    assert int(out.get("observation_cyq_suspend_exempt_symbol_count") or 0) == 1
    assert list(out.get("observation_cyq_suspend_exempt_symbols_sample") or []) == ["600673.SH"]


def test_summarize_training_evidence_compares_required_open_day_repair_last_with_preflight(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_trader_signals_snapshot as mod

    run_dir = tmp_path / "runtime_data" / "training_runs" / "rl_stable_demo_gap"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    shadow_path = run_dir / "learning_fields_shadow.json"

    manifest_path.write_text(
        json.dumps(
            {
                "run_id": "rl_stable_demo_gap",
                "status": "completed",
                "metrics": {
                    "quality_gate": {"passed": True, "reasons": []},
                    "evidence_gate": {"passed": True},
                    "eval": {"episodes": 15, "episode_metrics": [{"episode": 1}]},
                },
                "stages": {"stage1": {"timesteps": 64}, "stage2": {"timesteps": 32}},
                "metadata": {
                    "observation_preflight": {
                        "status": "blocked",
                        "reason": "no_latest_complete_trade_date",
                        "latest_date_based_complete_trade_date": None,
                        "required_sources": ["moneyflow", "ths_daily", "moneyflow_ind_ths", "moneyflow_cnt_ths", "cyq_perf"],
                        "source_latest_dates": {
                            "moneyflow": "20260312",
                            "ths_daily": "20260311",
                            "moneyflow_ind_ths": "20260312",
                            "moneyflow_cnt_ths": "20260312",
                        },
                        "auto_repair_hints": {
                            "required_open_day_repair": {
                                "eligible": True,
                                "dataset_keys": ["ths_daily_snapshot"],
                                "source_names": ["ths_daily"],
                                "target_trade_date": "20260312",
                            },
                            "cyq_history_bootstrap": {"eligible": False, "symbols_count": 0, "symbols_sample": []},
                            "manual_investigation": {"required": False, "reasons": []},
                        },
                    },
                    "learned_fields_artifact_path": str(shadow_path.as_posix()),
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    shadow_path.write_text(json.dumps({"mode": "shadow", "symbols": {"000001.SZ": {"action_name": "buy"}}}, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "runtime_data" / "required_open_day_snapshot_gap_repair_last.json").write_text(
        json.dumps(
            {
                "status": "partial",
                "end_day": "20260312",
                "missing_required_end_day_keys": ["ths_daily_snapshot"],
                "attempted_repairs": [{"dataset_key": "ths_daily_snapshot", "day": "20260312"}],
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    out = mod._summarize_training_evidence(
        symbol="000001.SZ",
        training_run_id="rl_stable_demo_gap",
        training_manifest_path=str(manifest_path.as_posix()),
        cache={},
    )

    assert isinstance(out, dict)
    assert str(out.get("observation_required_open_day_repair_alignment_status") or "") == "still_missing_after_repair"
    assert bool(out.get("observation_required_open_day_repair_last_found")) is True
    assert str(out.get("observation_required_open_day_repair_last_status") or "") == "partial"
    assert str(out.get("observation_required_open_day_repair_last_end_day") or "") == "20260312"
    assert list(out.get("observation_required_open_day_repair_relevant_dataset_keys") or []) == ["ths_daily_snapshot"]
    assert list(out.get("observation_required_open_day_repair_relevant_attempted_dataset_keys") or []) == ["ths_daily_snapshot"]
    assert list(out.get("observation_required_open_day_repair_relevant_pending_dataset_keys") or []) == ["ths_daily_snapshot"]


def test_summarize_training_evidence_surfaces_continuous_action_space_identity(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_trader_signals_snapshot as mod

    run_dir = tmp_path / "runtime_data" / "training_runs" / "rl_stable_demo_continuous"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    shadow_path = run_dir / "learning_fields_shadow.json"

    manifest_path.write_text(
        json.dumps(
            {
                "run_id": "rl_stable_demo_continuous",
                "status": "completed",
                "metrics": {
                    "quality_gate": {"passed": True, "reasons": []},
                    "evidence_gate": {"passed": True},
                    "eval": {
                        "episodes": 15,
                        "episode_metrics": [{"episode": 1}],
                        "action_diagnostics": {
                            "action_space_summary": {
                                "family": "continuous_target_position",
                                "version": "v1",
                                "projection_mode": "target_position_ratio_v1",
                                "summary_line": "动作空间=连续目标仓位(v1)｜投影=target_position_ratio_v1｜边界贴边占比=25.0%｜平均目标仓位=42.0%｜平均调仓幅度=18.0%",
                            }
                        },
                    },
                },
                "stages": {"stage1": {"timesteps": 64}, "stage2": {"timesteps": 32}},
                "metadata": {
                    "action_space_family": "continuous_target_position",
                    "action_space_version": "v1",
                    "action_space_projection_mode": "target_position_ratio_v1",
                    "learned_fields_artifact_path": str(shadow_path.as_posix()),
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    shadow_path.write_text(
        json.dumps(
            {
                "mode": "shadow",
                "symbols": {
                    "000001.SZ": {
                        "action_name": "buy",
                        "target_position_ratio_raw": 0.8,
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    out = mod._summarize_training_evidence(
        symbol="000001.SZ",
        training_run_id="rl_stable_demo_continuous",
        training_manifest_path=str(manifest_path.as_posix()),
        cache={},
    )

    assert isinstance(out, dict)
    assert str(out.get("action_space_family") or "") == "continuous_target_position"
    assert str(out.get("action_space_version") or "") == "v1"
    assert str(out.get("action_space_projection_mode") or "") == "target_position_ratio_v1"
    assert bool(out.get("action_space_summary_found")) is True
    assert "动作空间=连续目标仓位(v1)" in str(out.get("action_space_summary_line") or "")
    assert bool(out.get("bucket_action_usage_found")) is False
    assert out.get("bucket_action_usage_summary_line") is None


def test_summarize_training_evidence_surfaces_quality_gate_reasons(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_trader_signals_snapshot as mod

    run_dir = tmp_path / "runtime_data" / "training_runs" / "rl_stable_demo_quality_failed"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    shadow_path = run_dir / "learning_fields_shadow.json"

    manifest_path.write_text(
        json.dumps(
            {
                "run_id": "rl_stable_demo_quality_failed",
                "status": "completed",
                "metrics": {
                    "quality_gate": {"passed": False, "reasons": ["profitability_below_min", "win_rate_below_min"]},
                    "evidence_gate": {"passed": True},
                    "eval": {"episodes": 15, "episode_metrics": [{"episode": 1}]},
                },
                "stages": {"stage1": {"timesteps": 64}, "stage2": {"timesteps": 32}},
                "metadata": {
                    "learned_fields_artifact_path": str(shadow_path.as_posix()),
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    shadow_path.write_text(json.dumps({"mode": "shadow", "symbols": {"000001.SZ": {"action_name": "hold"}}}, ensure_ascii=False), encoding="utf-8")

    out = mod._summarize_training_evidence(
        symbol="000001.SZ",
        training_run_id="rl_stable_demo_quality_failed",
        training_manifest_path=str(manifest_path.as_posix()),
        cache={},
    )

    assert list(out.get("quality_gate_reasons") or []) == ["profitability_below_min", "win_rate_below_min"]


def test_rl_training_runtime_can_disable_continue_and_registry_writes(tmp_path: Path, monkeypatch) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr("zservices.training.rl_training_runtime.find_best_incumbent_model", lambda *args, **kwargs: None)

    first = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 11,
        },
    )
    assert first.get("success") is True
    first_manifest = json.loads(Path(str(first.get("manifest_path"))).read_text(encoding="utf-8"))
    first_meta = first_manifest.get("metadata") if isinstance(first_manifest, dict) else {}
    first_compare = (first_manifest.get("metrics") or {}).get("compare") if isinstance(first_manifest, dict) else {}
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_at_utc": "2026-03-21T00:00:00Z",
                "incumbents": {
                    "stable": {
                        "artifact_id": str(first.get("artifact_id") or ""),
                        "trader_type": "stable",
                        "as_of_date": "2026-03-21",
                        "manifest_path": str(first.get("manifest_path") or ""),
                        "signature": dict((first_meta or {}).get("model_compatibility_signature") or {}),
                        "summary": dict((first_compare or {}).get("challenger_summary") or {}),
                        "compare_score": float((first_compare or {}).get("challenger_score") or 0.0),
                        "promotion_decision": {"decision": "promote_initial_incumbent", "promoted": True},
                        "updated_at_utc": "2026-03-21T00:00:00Z",
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    second = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 12,
            "disable_incumbent_continue": True,
            "registry_write_enabled": False,
        },
    )
    assert second.get("success") is True
    second_manifest = json.loads(Path(str(second.get("manifest_path"))).read_text(encoding="utf-8"))
    second_meta = second_manifest.get("metadata") if isinstance(second_manifest, dict) else {}
    assert str((second_meta or {}).get("training_mode") or "") == "scratch_no_continue"
    assert bool((second_meta or {}).get("disable_incumbent_continue")) is True
    assert bool((second_meta or {}).get("registry_write_enabled")) is False
    assert bool((second_meta or {}).get("registry_write_skipped")) is True
    assert str((second_meta or {}).get("parent_artifact_id") or "") == ""
    assert str((second_meta or {}).get("incumbent_artifact_id_before_run") or "") == str(first.get("artifact_id") or "")
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    stable_row = ((registry.get("incumbents") or {}).get("stable") if isinstance(registry, dict) else None) or {}
    assert str(stable_row.get("artifact_id") or "") == str(first.get("artifact_id") or "")
