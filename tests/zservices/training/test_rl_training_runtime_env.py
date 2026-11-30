"""
Path: tests/zservices/training/test_rl_training_runtime_env.py
File: test_rl_training_runtime_env.py
Role: environment, action-space, and execution-summary coverage for trader RL training runtime
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import cast

import numpy as np
import pandas as pd
import pytest
from gymnasium import spaces
from stable_baselines3.common.base_class import BaseAlgorithm
from stable_baselines3.common.vec_env import VecEnv

import zservices.training.rl_training_runtime as rl_runtime
import zservices.training.rl_training_runtime_env as runtime_env_mod
import zservices.training.rl_training_runtime_helpers as runtime_helpers
import zservices.training.rl_training_runtime_seat_env as seat_env_mod
from share.contracts.cost_assumptions_contract import estimate_a_share_trade_fee_reward

# ruff: noqa: F403,F405
from tests.zservices.rl_training_runtime_test_support import *
from tests.zservices.training.rl_training_runtime_env_test_helpers import (
    build_env_market_frame,
    build_single_symbol_env,
)
from zservices.training.rl_training_runtime import (
    _build_action_space_identity,
    _build_latest_seat_shadow_observation,
    _SeatPortfolioEnv,
)
from zservices.training.rl_training_runtime_env import EnvFactoryConfig, TrainingGymEnv
from zservices.training.rl_training_runtime_eval import _estimate_executed_trade_fees_reward
from zservices.training.rl_training_runtime_step_helpers import (
    _fit_affordable_buy,
    _float_or_default,
    _int_or_default,
    execute_buy_requests,
    execute_sell_requests,
)
from zservices.training.rl_training_runtime_tradability_helpers import (
    build_tradability_market_facts,
    build_tradability_market_snapshot,
)


def _as_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _short_history_training_maps() -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    dates = pd.bdate_range("2026-08-03", periods=53)
    native: dict[str, pd.DataFrame] = {}
    for number in range(1, 4):
        symbol = f"00000{number}.SZ"
        frame = build_env_market_frame(close=np.linspace(10.0 + number, 12.0 + number, 53), symbol=symbol)
        frame.index = dates
        frame["date"] = dates
        # Keep precomputed technical inputs identical when comparing window origins.
        frame["volume_ratio_10d"] = 1.0
        frame["relative_strength_20d"] = 0.0
        native[symbol] = frame.iloc[20:].copy() if number == 1 else frame
    return native, pd.DataFrame(index=dates)


def _short_history_seat_env(
    frames: dict[str, pd.DataFrame], *, random_start: bool = False, execution_lot: bool = False,
) -> _SeatPortfolioEnv:
    return _SeatPortfolioEnv(
        symbol_to_df=frames, window_size=20, initial_balance=50_000.0,
        trader_id="stable_rl_trainer", seed=19, seat_symbol_count=2,
        action_space_family="continuous_target_position", disable_dynamic_risk_scaling=True,
        enable_fundamental=False, enable_sector_features=False, enable_cyq_features=False,
        enable_market_env_features=execution_lot, enable_market_env_global_once=execution_lot,
        enable_execution_lot_context=execution_lot,
        episode_start_policy="seeded_random_start_v1" if random_start else "fixed_zero_v1",
    )


@pytest.mark.parametrize("include_late", [False, True])
def test_preserved_history_basket_matches_native_basket_economics_and_dates(
    monkeypatch: pytest.MonkeyPatch, include_late: bool,
) -> None:
    from zservices.training.rl_training_runtime_market_env import _align_symbol_map_to_market_calendar

    native, calendar = _short_history_training_maps()
    padded, diag = _align_symbol_map_to_market_calendar(
        symbol_map=native, market_env_frame=calendar, preserve_symbol_history=True,
    )
    assert diag["calendar_rows"] == 53
    assert padded["000001.SZ"].iloc[:20][["open", "high", "low", "close"]].isna().all().all()
    assert not padded["000001.SZ"].iloc[:20]["rl_real_trading_bar"].any()
    padded = {symbol: frame.iloc[-45:].copy() for symbol, frame in padded.items()}
    active = ["000001.SZ", "000002.SZ"] if include_late else ["000002.SZ", "000003.SZ"]
    reference, _ = _align_symbol_map_to_market_calendar(
        symbol_map={symbol: native[symbol] for symbol in active}, market_env_frame=calendar,
    )
    reference = {symbol: frame.iloc[-45:].copy() for symbol, frame in reference.items()}
    env = _short_history_seat_env(padded)
    baseline = _short_history_seat_env(reference)
    for instance in (env, baseline):
        monkeypatch.setattr(instance, "_check_symbol_tradability", lambda **_kwargs: {"is_tradable": True})
    options: dict[str, object] = {"fixed_active_symbols": active}
    expected_steps = 13 if include_late else 25
    first_obs: np.ndarray | None = None
    for _episode in range(2):
        obs, info = env.reset(seed=7, options=options)
        expected_obs, _ = baseline.reset(seed=7, options=options)
        np.testing.assert_allclose(obs, expected_obs, rtol=1e-6, atol=1e-6)
        if first_obs is None:
            first_obs = obs.copy()
        else:
            np.testing.assert_array_equal(obs, first_obs)
        assert info["episode_start_step"] == (12 if include_late else 0)
        assert env._episode_max_steps - env._current_step == expected_steps
        executed = 0
        for step in range(expected_steps):
            for for_trade in (False, True):
                dates = [env._get_step_date(env=env._get_or_create_symbol_env(symbol),
                    current_step=env._current_step, for_trade=for_trade) for symbol in active]
                expected_dates = [baseline._get_step_date(env=baseline._get_or_create_symbol_env(symbol),
                    current_step=baseline._current_step, for_trade=for_trade) for symbol in active]
                assert dates == expected_dates
                assert len(set(dates)) == 1
                assert dates[0] == padded[active[0]].index[(12 if include_late else 0) + step + 19 + int(for_trade)]
            action = np.asarray([0.5, 0.25] if step % 3 != 2 else [0.0, 0.0], dtype=np.float32)
            obs, reward, done, truncated, result = env.step(action)
            expected_obs, expected_reward, expected_done, expected_truncated, expected_result = baseline.step(action)
            np.testing.assert_allclose(obs, expected_obs, rtol=1e-6, atol=1e-6)
            assert reward == pytest.approx(expected_reward, abs=1e-12)
            assert (done, truncated) == (expected_done, expected_truncated)
            assert done is (step == expected_steps - 1)
            assert env._balance == pytest.approx(baseline._balance)
            assert env._positions == baseline._positions
            assert env._avg_costs == baseline._avg_costs
            assert env._purchase_dates == baseline._purchase_dates
            assert result["trades"] == expected_result["trades"]
            executed += sum(bool(row.get("executed")) for row in _as_list(result["trades"]) if isinstance(row, dict))
        assert executed > 0


@pytest.mark.parametrize("include_late", [False, True])
def test_preserved_history_random_start_respects_basket_warmup(include_late: bool) -> None:
    from zservices.training.rl_training_runtime_market_env import _align_symbol_map_to_market_calendar

    native, calendar = _short_history_training_maps()
    padded, _ = _align_symbol_map_to_market_calendar(
        symbol_map=native, market_env_frame=calendar, preserve_symbol_history=True,
    )
    active = ["000001.SZ", "000002.SZ"] if include_late else ["000002.SZ", "000003.SZ"]
    sequences: list[list[int]] = []
    for _ in range(2):
        env = _short_history_seat_env(padded, random_start=True)
        starts = []
        for _episode in range(15):
            _, info = env.reset(options={"fixed_active_symbols": active})
            start = _as_int(info["episode_start_step"])
            if include_late:
                assert start == 20
                assert env._episode_max_steps - start == 13
            else:
                assert 0 <= start <= 8
                assert env._episode_max_steps - start >= 25
            starts.append(start)
        sequences.append(starts)
    assert sequences[0] == sequences[1]
    if not include_late:
        assert len(set(sequences[0])) > 1


def test_preserved_history_v13_constructs_when_first_sorted_symbol_is_late() -> None:
    from zservices.training.rl_training_runtime_market_env import _align_symbol_map_to_market_calendar

    native, calendar = _short_history_training_maps()
    padded, _ = _align_symbol_map_to_market_calendar(
        symbol_map=native, market_env_frame=calendar, preserve_symbol_history=True,
    )
    env = _short_history_seat_env(padded, execution_lot=True)
    assert env._symbols[0] == "000001.SZ"
    observation, _ = env.reset(options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    assert env._current_step == 20
    assert observation.shape == env.observation_space.shape
    assert np.isfinite(observation).all()
    assert env._get_step_price(env=env._get_or_create_symbol_env("000001.SZ"),
        current_step=env._current_step, for_trade=False) == padded["000001.SZ"].iloc[39]["close"]
    old_observation, _ = env.reset(options={"fixed_active_symbols": ["000002.SZ", "000003.SZ"]})
    assert env._current_step == 0
    assert np.isfinite(old_observation).all()
    repeated, _ = env.reset(options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    assert env._current_step == 20
    np.testing.assert_array_equal(repeated, observation)


@pytest.mark.parametrize("leading_rows", [0, 25])
def test_preserved_history_rejects_basket_with_warmup_but_no_execution_day(leading_rows: int) -> None:
    frame = build_env_market_frame(close=np.full(leading_rows + 20, 10.0))
    frame.index = pd.DatetimeIndex(frame["date"])
    if leading_rows:
        frame.iloc[:leading_rows, frame.columns.get_indexer(["open", "high", "low", "close"])] = np.nan
    env = _short_history_seat_env({"000001.SZ": frame})
    with pytest.raises(ValueError, match="active_basket_execution_window_empty"):
        env.reset(options={"fixed_active_symbols": ["000001.SZ"]})


def test_preserved_history_observation_only_allows_exact_warmup_and_refuses_execution() -> None:
    frame = build_env_market_frame(close=np.linspace(10.0, 12.0, 20))
    frame.index = pd.DatetimeIndex(frame["date"])
    env = _short_history_seat_env({"000001.SZ": frame}, execution_lot=True)
    observation, info = env.reset(options={
        "fixed_active_symbols": ["000001.SZ"], "observation_only": True,
    })
    latest, _, symbols = env.build_latest_observation_sample(target_symbol="000001.SZ")
    np.testing.assert_array_equal(latest, observation)
    assert np.isfinite(latest).all()
    assert symbols == ["000001.SZ"]
    assert info["episode_max_steps"] == 0
    symbol_env = env._get_or_create_symbol_env("000001.SZ")
    assert env._get_step_date(env=symbol_env, current_step=env._current_step, for_trade=False) == frame.index[-1]
    assert env._get_step_date(env=symbol_env, current_step=env._current_step, for_trade=True) is None
    with pytest.raises(ValueError, match="observation_only_episode_cannot_execute"):
        env.step(np.asarray([0.5, 0.0], dtype=np.float32))
    assert env._balance == 50_000.0
    assert env._positions == {"000001.SZ": 0.0}


def test_step_rejections_keep_each_slot_identity_and_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    symbols = ["000001.SZ", "000002.SZ"]
    frames = {symbol: build_env_market_frame(close=np.full(60, 10.0), symbol=symbol) for symbol in symbols}
    env = _SeatPortfolioEnv(
        symbol_to_df=frames, window_size=20, initial_balance=10_000.0,
        trader_id="stable_rl_trainer", seed=42, seat_symbol_count=2,
        action_space_family="continuous_target_position",
        risk_params_override={"max_position_size": 0.8}, disable_dynamic_risk_scaling=True,
        invalid_action_penalty=0.001, enable_fundamental=False,
        enable_sector_features=False, enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": symbols})
    env._balance = 9_000.0
    env._positions = {symbols[0]: 100.0}
    env._avg_costs = {symbols[0]: 10.0}
    calls: list[tuple[str, str]] = []

    def reject(*, symbol: str, side: str, **_kwargs: object) -> dict[str, object]:
        calls.append((symbol, side))
        reason = "suspended_block_sell" if side == "sell" else "limit_up_block_buy"
        return {"is_tradable": False, "reasons": [reason], "details": {"blocked_symbol": symbol}}

    monkeypatch.setattr(env, "_check_symbol_tradability", reject)
    _, _, _, _, info = env.step(np.asarray([0.0, 0.5], dtype=np.float32))
    trades = [_as_dict(row) for row in _as_list(info.get("trades"))]
    assert calls == [(symbols[0], "sell"), (symbols[1], "buy")]
    assert [(row["symbol"], row["action"], row["slot_index"], row["reason"]) for row in trades] == [
        (symbols[0], "sell", 0, "suspended_block_sell"),
        (symbols[1], "buy", 1, "limit_up_block_buy"),
    ]
    assert [row["target_bucket_id"] for row in trades] == [None, None]
    assert [row["target_position_ratio"] for row in trades] == pytest.approx([0.0, 0.4])
    assert all(row["attempted"] is True and row["executed"] is False for row in trades)
    for row, symbol in zip(trades, symbols, strict=True):
        assert row["tradability_reasons"] == [row["reason"]]
        assert row["tradability_details"] == {"blocked_symbol": symbol}
    assert "requested_buy_value" not in trades[0]
    assert trades[1]["requested_buy_value"] == pytest.approx(4_000.0)
    assert trades[1]["requested_buy_shares"] == pytest.approx(400.0)
    assert trades[1]["available_cash_before_request"] is None
    assert info["invalid_action_count"] == 2
    assert info["invalid_action_reward_penalty"] == pytest.approx(0.002)
    assert env._positions == {symbols[0]: 100.0}
    assert env._balance == 9_000.0


@pytest.mark.parametrize("action_family", ["continuous_target_position", "bucketed_target_position"])
def test_hold_with_invalid_trade_price_creates_no_rejection(
    monkeypatch: pytest.MonkeyPatch, action_family: str,
) -> None:
    frame = build_env_market_frame(close=np.full(60, 10.0))
    frame.loc[frame.index[20], "open"] = float("nan")
    env = build_single_symbol_env(
        frame, initial_balance=10_000.0, trader_id="stable_rl_trainer",
        action_space_family=action_family, invalid_action_penalty=0.001,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    initial_positions = dict(env._positions)

    def unexpected_check(**_kwargs: object) -> dict[str, object]:
        pytest.fail("a hold must not reach execution tradability checks")

    monkeypatch.setattr(env, "_check_symbol_tradability", unexpected_check)
    dtype = np.float32 if action_family == "continuous_target_position" else np.int64
    _, _, _, _, info = env.step(np.asarray([0], dtype=dtype))
    assert _as_list(info.get("trades")) == []
    assert info["invalid_action_count"] == 0
    assert info["invalid_action_reward_penalty"] == 0.0
    assert env._positions == initial_positions
    assert env._balance == 10_000.0


@pytest.mark.parametrize("initial_source", ["missing", "invalid", "legacy_scope", "paper"])
def test_run_risk_snapshot_isolates_env_stages_from_source_changes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, initial_source: str,
) -> None:
    import hashlib

    from strategies.risk.risk_manager import RiskManager
    from zservices.training.rl_training_runtime_training_flow_helpers import _resolve_training_risk_config_snapshot

    path = tmp_path / "risk.json"
    monkeypatch.setattr(RiskManager, "PAPER_ACTIVE_RISK_OVERRIDES_PATH", path)
    if initial_source == "invalid":
        path.write_text("{", encoding="utf-8")
    elif initial_source in {"paper", "legacy_scope"}:
        path.write_text(json.dumps({"scope": "paper_only" if initial_source == "paper" else "legacy",
            "params": {"max_position_size": 0.3}}), encoding="utf-8")
    config, receipt = _resolve_training_risk_config_snapshot()
    expected_cap = config["max_position_size"]
    canonical = json.dumps(config, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode()
    assert receipt["config_sha256"] == hashlib.sha256(canonical).hexdigest()
    assert bool(receipt["paper_active_override"]) is (initial_source == "paper")
    receipt_copy = json.loads(json.dumps(receipt))
    frame = build_env_market_frame(close=[10.0] * 60)

    def make_env() -> _SeatPortfolioEnv:
        env = rl_runtime._build_training_env(
            env_family="seat_portfolio_v1", seat_symbol_count=1,
            action_space_family="continuous_target_position", symbol_to_df={"000001.SZ": frame},
            window_size=20, initial_balance=50_000.0, trader_id="stable_rl_trainer", seed=17,
            risk_params_override={"buy_step_ratio": 0.1}, risk_config_override=config,
            disable_dynamic_risk_scaling=True,
        )
        assert isinstance(env, _SeatPortfolioEnv)
        return env

    first = make_env()
    first.freeze_training_runtime_risk_snapshot()
    path.write_text(json.dumps({"scope": "paper_only", "params": {"max_position_size": 0.1}}), encoding="utf-8")
    second = make_env()
    second.freeze_training_runtime_risk_snapshot()
    diagnostic = make_env()
    assert diagnostic._frozen_runtime_risk_state is None
    fixed_symbols: dict[str, object] = {"fixed_active_symbols": ["000001.SZ"]}
    outcomes = []
    for env in (first, second, diagnostic):
        obs, _ = env.reset(seed=17, options=fixed_symbols)
        next_obs, reward, done, truncated, _ = env.step(np.asarray([1.0], dtype=np.float32))
        outcomes.append((obs, next_obs, reward, done, truncated, dict(env._positions)))
        assert env._risk_manager.config["max_position_size"] == expected_cap
        assert env._get_or_create_symbol_env("000001.SZ").risk_params["buy_step_ratio"] == 0.1
        assert env._risk_manager._paper_active_override_diag is None
    for outcome in outcomes[1:]:
        np.testing.assert_array_equal(outcomes[0][0], outcome[0])
        np.testing.assert_array_equal(outcomes[0][1], outcome[1])
        assert outcomes[0][2:] == outcome[2:]
    assert first._risk_manager is not second._risk_manager
    first._risk_manager.config["max_position_size"] = 0.9
    assert second._risk_manager.config["max_position_size"] == expected_cap
    assert config["max_position_size"] == expected_cap
    assert receipt == receipt_copy
    assert RiskManager().config["max_position_size"] == 0.1


@pytest.mark.parametrize("case", ["normal", "restored", "missing", "empty", "old_schema", "missing_field", "bad_hash", "nonfinite", "explicit_conflict"])
def test_confirmation_seed_inherits_training_risk_before_constructing_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, case: str,
) -> None:
    from copy import deepcopy

    from strategies.risk.risk_manager import RiskManager
    from zservices.training import rl_training_runtime_training_flow_helpers as flow
    from zservices.training.rl_training_runtime_schedule import build_training_selection_identity

    path = tmp_path / "risk.json"
    monkeypatch.setattr(RiskManager, "PAPER_ACTIVE_RISK_OVERRIDES_PATH", path)
    path.write_text(json.dumps({"scope": "paper_only", "params": {"max_position_size": 0.3}}))
    first_config, first_snapshot = flow._resolve_training_risk_config_snapshot()
    prior = {"identity": {"selection_identity": build_training_selection_identity(meta={"training_risk_config_snapshot": first_snapshot})}}
    meta = {"schedule_mode": "formal", "repeat_index": 2, "formal_repeat_confirmation_required": True,
            "relative_cross_seed_prior": prior}
    path.write_text(json.dumps({"scope": "paper_only", "params": {"max_position_size": 0.1}}))
    assert RiskManager().config["max_position_size"] == 0.1

    def unexpected_capture():
        pytest.fail("confirmation seed must not capture current risk source")

    monkeypatch.setattr(flow, "capture_initial_risk_config_snapshot", unexpected_capture)
    snapshot = prior["identity"]["selection_identity"]["training_risk_config_snapshot"]
    if case == "restored":
        meta = json.loads(json.dumps(meta))
        meta["training_risk_config_snapshot"] = deepcopy(first_snapshot)
    elif case == "missing":
        prior["identity"]["selection_identity"].pop("training_risk_config_snapshot")
    elif case == "empty":
        snapshot.clear()
    elif case == "old_schema":
        snapshot["schema_version"] = 0
    elif case == "missing_field":
        snapshot["config"].pop("stop_loss_threshold")
    elif case == "bad_hash":
        snapshot["config_sha256"] = "0" * 64
    elif case == "nonfinite":
        snapshot["config"]["max_position_size"] = float("nan")
    elif case == "explicit_conflict":
        meta["training_risk_config_snapshot"] = deepcopy(first_snapshot)
        meta["training_risk_config_snapshot"]["config"]["max_position_size"] = 0.8
    if case not in {"normal", "restored"}:
        with pytest.raises(ValueError, match="formal_repeat_training_risk_snapshot"):
            flow._resolve_training_risk_config_snapshot(meta=meta)
        return
    saved = deepcopy(meta)
    for _ in range(2):
        config, inherited = flow._resolve_training_risk_config_snapshot(meta=meta)
        assert config == first_config
        env = build_single_symbol_env(build_env_market_frame(close=[10.0] * 60), risk_config_override=config)
        assert env._risk_manager.config == first_config
        config["max_position_size"] = 0.9
        inherited["config"]["max_position_size"] = 0.9
    assert meta == saved


def test_run_risk_snapshot_rejects_empty_or_ambiguous_binding() -> None:
    from strategies.risk.risk_manager import RiskManager

    frame = build_env_market_frame(close=[10.0] * 60)
    with pytest.raises(ValueError, match="risk_config_override_empty_or_conflicting_manager"):
        build_single_symbol_env(frame, risk_config_override={})
    with pytest.raises(ValueError, match="risk_config_override_empty_or_conflicting_manager"):
        build_single_symbol_env(frame, risk_config_override={"max_position_size": 0.4}, risk_manager=RiskManager())


@pytest.mark.parametrize("case", [
    "normal", "restored", "missing", "empty", "old_schema", "bad_hash",
    "empty_config", "nonfinite", "explicit_conflict",
])
def test_confirmation_seed_policy_snapshot_validates_and_inherits_before_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, case: str,
) -> None:
    import hashlib
    from copy import deepcopy

    from zservices.trading import trading_policy_service as policy
    from zservices.training import rl_training_runtime_training_flow_helpers as flow
    from zservices.training.rl_training_runtime_schedule import build_training_selection_identity

    source = json.loads(policy.SSOT_POLICY_CONFIG_PATH.read_text(encoding="utf-8"))
    source["stop_loss_policy"]["enabled"] = True
    path = tmp_path / "policy.json"
    path.write_text(json.dumps(source), encoding="utf-8")
    monkeypatch.setattr(policy, "SSOT_POLICY_CONFIG_PATH", path)
    first_config, first_snapshot = flow._resolve_training_policy_config_snapshot()
    selection = build_training_selection_identity(meta={"training_policy_config_snapshot": first_snapshot})
    snapshot = selection["training_policy_config_snapshot"]
    assert snapshot == {key: first_snapshot[key] for key in ("schema_version", "config", "config_sha256")}
    meta = json.loads(json.dumps({
        "schedule_mode": "formal", "repeat_index": 2, "formal_repeat_confirmation_required": True,
        "relative_cross_seed_prior": {"identity": {"selection_identity": selection}},
    }))
    snapshot = meta["relative_cross_seed_prior"]["identity"]["selection_identity"]["training_policy_config_snapshot"]
    source["stop_loss_policy"]["enabled"] = False
    path.write_text(json.dumps(source), encoding="utf-8")
    if case == "restored":
        meta["training_policy_config_snapshot"] = deepcopy(first_snapshot)
        meta["training_policy_config_snapshot"]["source"] = "different-diagnostic-path"
    elif case == "missing":
        meta["relative_cross_seed_prior"]["identity"]["selection_identity"].pop("training_policy_config_snapshot")
    elif case == "empty":
        snapshot.clear()
    elif case == "old_schema":
        snapshot["schema_version"] = 0
    elif case == "bad_hash":
        snapshot["config_sha256"] = "0" * 64
    elif case == "empty_config":
        snapshot["config"] = {}
        snapshot["config_sha256"] = hashlib.sha256(b"{}").hexdigest()
    elif case == "nonfinite":
        snapshot["config"]["stop_loss_policy"]["min_bars"] = float("nan")
    elif case == "explicit_conflict":
        conflict = deepcopy(first_snapshot)
        conflict["config"]["stop_loss_policy"]["enabled"] = False
        conflict["config_sha256"] = hashlib.sha256(json.dumps(
            conflict["config"], ensure_ascii=True, sort_keys=True, separators=(",", ":"),
        ).encode()).hexdigest()
        meta["training_policy_config_snapshot"] = conflict
    if case not in {"normal", "restored"}:
        expected = "formal_repeat_training_policy_snapshot_mismatch" if case == "explicit_conflict" else "formal_repeat_training_policy_snapshot_invalid:prior"
        with pytest.raises(ValueError, match=expected):
            flow._resolve_training_policy_config_snapshot(meta=meta)
        return

    saved = deepcopy(meta)
    results = []
    environments = []
    for _stage in ("stage1", "stage2", "rebuilt"):
        config, inherited = flow._resolve_training_policy_config_snapshot(meta=meta)
        assert config == first_config
        env = build_single_symbol_env(build_env_market_frame(close=[9.4] * 60), policy_config_override=config)
        env.reset(seed=17, options={"fixed_active_symbols": ["000001.SZ"]})
        env._positions["000001.SZ"] = 100.0
        env._avg_costs["000001.SZ"] = 10.0
        env._clear_runtime_observation_caches()
        observation = env._build_state()
        views = env._collect_state_symbol_views(current_step=env._current_step, for_trade=False)
        assert views[0]["signal"] == "stop_loss"
        results.append(observation)
        environments.append(env)
        config["stop_loss_policy"]["enabled"] = False
        inherited["config"]["stop_loss_policy"]["enabled"] = False
    for result in results[1:]:
        np.testing.assert_array_equal(result, results[0])
    assert environments[0]._policy_config_override is not environments[1]._policy_config_override
    assert meta == saved
    assert first_snapshot["config"]["stop_loss_policy"]["enabled"] is True
    current_config, _ = flow._resolve_training_policy_config_snapshot(meta={"training_release_lane": "research_only"})
    independent = build_single_symbol_env(build_env_market_frame(close=[9.4] * 60), policy_config_override=current_config)
    independent.reset(seed=17, options={"fixed_active_symbols": ["000001.SZ"]})
    independent._positions["000001.SZ"] = 100.0
    independent._avg_costs["000001.SZ"] = 10.0
    independent._clear_runtime_observation_caches()
    assert not np.array_equal(independent._build_state(), results[0])
    assert independent._collect_state_symbol_views(current_step=independent._current_step, for_trade=False)[0]["signal"] == "hold"


@pytest.mark.parametrize("lane", ["research_only", "diagnostic_only"])
def test_policy_snapshot_research_and_diagnostic_keep_independent_source(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, lane: str,
) -> None:
    from zservices.trading import trading_policy_service as policy
    from zservices.training.rl_training_runtime_training_flow_helpers import _resolve_training_policy_config_snapshot

    config = json.loads(policy.SSOT_POLICY_CONFIG_PATH.read_text(encoding="utf-8"))
    config["stop_loss_policy"]["enabled"] = False
    path = tmp_path / "policy.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    monkeypatch.setattr(policy, "SSOT_POLICY_CONFIG_PATH", path)
    meta = {"schedule_mode": "formal", "repeat_index": 2, "formal_repeat_confirmation_required": True,
            "relative_cross_seed_prior": {}, lane: True}
    if lane == "research_only":
        meta["training_release_lane"] = "research_only"
    actual, receipt = _resolve_training_policy_config_snapshot(meta=meta)
    assert actual == config
    assert receipt["config"] == config


@pytest.mark.parametrize("backend", ["dummy", "subproc"])
def test_run_risk_snapshot_reaches_independent_vector_workers(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, backend: str,
) -> None:
    from strategies.risk.risk_manager import RiskManager
    from zservices.training.rl_training_runtime_training_flow_helpers import _resolve_training_risk_config_snapshot

    path = tmp_path / "risk.json"
    monkeypatch.setattr(RiskManager, "PAPER_ACTIVE_RISK_OVERRIDES_PATH", path)
    path.write_text(json.dumps({"scope": "paper_only", "params": {"max_position_size": 0.3}}), encoding="utf-8")
    config, _ = _resolve_training_risk_config_snapshot()
    path.write_text(json.dumps({"scope": "paper_only", "params": {"max_position_size": 0.1}}), encoding="utf-8")
    env = rl_runtime._build_learning_env(
        vector_env_config={"enabled_effective": True, "backend_effective": backend, "num_envs_effective": 2},
        env_family="seat_portfolio_v1", seat_symbol_count=1, action_space_family="continuous_target_position",
        symbol_to_df={"000001.SZ": build_env_market_frame(close=[10.0] * 60)},
        window_size=20, initial_balance=50_000.0, trader_id="stable_rl_trainer", seed=17,
        risk_config_override=config, disable_dynamic_risk_scaling=True,
    )
    assert isinstance(env, VecEnv)
    try:
        snapshots = env.get_attr("_frozen_runtime_risk_state")
        assert all(snapshot["risk_params"]["max_position_size"] == 0.3 for snapshot in snapshots)
        env.reset()
        env.step(np.ones((2, 1), dtype=np.float32))
        positions = env.get_attr("_positions")
        assert positions == [{"000001.SZ": 1500.0}, {"000001.SZ": 1500.0}]
    finally:
        env.close()


def _as_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return value


def test_frozen_training_tradability_survives_live_source_change_and_episode_reset(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    from share.utils import tradability_snapshot_loaders as loaders
    from zservices.training.rl_training_runtime_tradability_helpers import build_training_tradability_snapshots

    suspend_dir = tmp_path / "stock" / "suspend" / "daily"
    suspend_dir.mkdir(parents=True)
    monkeypatch.setattr(loaders, "_resolve_raw_root", lambda: str(tmp_path))
    frame = build_env_market_frame(close=[10.0] * 60)
    snapshots = build_training_tradability_snapshots(symbol_maps=[{"000001.SZ": frame}])
    for day in ("20250121", "20250122"):
        (suspend_dir / f"{day}_suspend.csv").write_text(f"ts_code,trade_date\n000001.SZ,{day}\n", encoding="utf-8")
        assert loaders.load_suspend_snapshot(day) == {"000001.SZ"}
    env = build_single_symbol_env(
        frame, action_space_family="continuous_target_position",
        risk_params_override={"max_position_size": 0.8}, training_tradability_snapshots=snapshots,
    )
    snapshots["20250121"]["suspended"].append("000001.SZ")
    snapshots["20250122"]["stk_limit"]["000001.SZ"] = {"up_limit": 10.0, "down_limit": 9.0}

    def unexpected_live_read(_day: str) -> object:
        raise AssertionError("bound training environment must not reread live tradability")

    monkeypatch.setattr(rl_runtime, "load_suspend_snapshot", unexpected_live_read)
    monkeypatch.setattr(rl_runtime, "load_stk_limit_snapshot", unexpected_live_read)
    for _episode in range(2):
        env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
        first = env.step(np.asarray([0.5], dtype=np.float32))
        second = env.step(np.asarray([1.0], dtype=np.float32))
        assert any(row["executed"] for row in first[4]["trades"])
        assert any(row["executed"] for row in second[4]["trades"])
        assert env._positions == {"000001.SZ": 700.0}


@pytest.mark.parametrize("snapshots", [{}, {"20250120": {"as_of_date": "20250120", "suspended": [], "stk_limit": {}}}])
def test_bound_training_tradability_missing_execution_day_rejects_without_live_fallback(
    monkeypatch: pytest.MonkeyPatch, snapshots: dict[str, object],
) -> None:
    from zservices.training.rl_training_runtime_tradability_helpers import FrozenTrainingTradabilitySnapshot

    def unexpected_live_read(_day: str) -> object:
        raise AssertionError("missing bound date must not fall back to live")

    monkeypatch.setattr(rl_runtime, "load_suspend_snapshot", unexpected_live_read)
    monkeypatch.setattr(rl_runtime, "load_stk_limit_snapshot", unexpected_live_read)
    env = build_single_symbol_env(
        build_env_market_frame(close=[10.0] * 60), action_space_family="continuous_target_position",
        risk_params_override={"max_position_size": 0.8},
        training_tradability_snapshots=cast(dict[str, FrozenTrainingTradabilitySnapshot], snapshots),
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    with pytest.raises(ValueError, match="frozen_training_tradability_date_unavailable:20250121"):
        env.step(np.asarray([1.0], dtype=np.float32))
    assert not any(env._positions.values())


@pytest.mark.parametrize("row", [
    {"as_of_date": "20250120", "suspended": [], "stk_limit": {}},
    {"as_of_date": "20250121", "suspended": "000001.SZ", "stk_limit": {}},
    {"as_of_date": "20250121", "suspended": [], "stk_limit": {"000001.SZ": {"up_limit": float("nan"), "down_limit": 9.0}}},
])
def test_training_tradability_binding_rejects_invalid_rows(row: dict[str, object]) -> None:
    from zservices.training.rl_training_runtime_tradability_helpers import FrozenTrainingTradabilitySnapshot

    with pytest.raises(ValueError, match="training_tradability_snapshot_"):
        build_single_symbol_env(
            build_env_market_frame(close=[10.0] * 60),
            training_tradability_snapshots={"20250121": cast(FrozenTrainingTradabilitySnapshot, row)},
        )


@pytest.mark.parametrize("backend", ["dummy", "subproc"])
def test_frozen_training_tradability_reaches_independent_vector_workers(backend: str) -> None:
    from zservices.training.rl_training_runtime_tradability_helpers import FrozenTrainingTradabilitySnapshot

    snapshots: dict[str, FrozenTrainingTradabilitySnapshot] = {
        "20250121": {"as_of_date": "20250121", "suspended": [], "stk_limit": {}},
    }
    env = rl_runtime._build_learning_env(
        vector_env_config={"enabled_effective": True, "backend_effective": backend, "num_envs_effective": 2},
        env_family="seat_portfolio_v1", seat_symbol_count=1, action_space_family="continuous_target_position",
        symbol_to_df={"000001.SZ": build_env_market_frame(close=[10.0] * 60)},
        window_size=20, initial_balance=50_000.0, trader_id="stable_rl_trainer", seed=17,
        risk_params_override={"max_position_size": 0.8}, disable_dynamic_risk_scaling=True,
        training_tradability_snapshots=snapshots,
    )
    assert isinstance(env, VecEnv)
    try:
        snapshots["20250121"]["suspended"].append("000001.SZ")
        caches = env.get_attr("_tradability_snapshot_cache")
        assert all(cache["20250121"]["suspended"] == set() for cache in caches)
        if backend == "dummy":
            caches[0]["20250121"]["suspended"].add("000001.SZ")
        else:
            blocked = {"20250121": {"as_of_date": "20250121", "suspended": {"000001.SZ"}, "stk_limit": {}}}
            env.set_attr("_tradability_snapshot_cache", blocked, indices=0)
        env.reset()
        env.step(np.ones((2, 1), dtype=np.float32))
        positions = env.get_attr("_positions")
        assert not any(positions[0].values())
        assert positions[1] == {"000001.SZ": 4000.0}
    finally:
        env.close()


@pytest.mark.parametrize("backend", ["single", "dummy", "subproc"])
def test_execution_lot_context_reaches_training_workers_and_real_shadow(backend: str) -> None:
    frame = build_env_market_frame(close=[10.0] * 60)
    common = {
        "seat_symbol_count": 1, "action_space_family": "continuous_target_position",
        "symbol_to_df": {"000001.SZ": frame}, "window_size": 20,
        "initial_balance": 50_000.0, "trader_id": "stable_rl_trainer",
        "risk_params_override": {"max_position_size": 0.8}, "disable_dynamic_risk_scaling": True,
        "enable_fundamental": False, "enable_sector_features": False, "enable_cyq_features": False,
        "enable_market_env_features": True, "enable_market_env_probe_features": False,
        "enable_market_env_global_once": True, "enable_holding_age_context": False,
        "enable_execution_lot_context": True, "enable_stock_behavior_features": False,
    }
    env = rl_runtime._build_learning_env(
        vector_env_config={"enabled_effective": backend != "single", "backend_effective": backend,
            "num_envs_effective": 2},
        env_family="seat_portfolio_v1", seed=17, **common,
    )
    try:
        reset_result = env.reset()
        if isinstance(env, VecEnv):
            observations = reset_result
            assert env.get_attr("_enable_execution_lot_context") == [True, True]
            assert env.get_attr("_enable_holding_age_context") == [False, False]
        else:
            observations = reset_result[0][None, :]
            assert env._enable_execution_lot_context is True
            assert env._enable_holding_age_context is False
        observation, _, active = rl_runtime._build_latest_seat_shadow_observation(
            target_symbol="000001.SZ", target_position_buckets=None,
            fundamental_analyzer=None, fundamental_config=None, state_standardization_mode="window", **common,
        )
        assert active == ["000001.SZ"]
        assert observation is not None
        assert observations.shape[1] == len(observation)
        np.testing.assert_array_equal(observations[0], observation)
    finally:
        env.close()


def test_detach_env_handles_missing_attributes_and_independent_setter_failure() -> None:
    class SetterFailure:
        def __init__(self) -> None:
            self._vec_normalize_env: object | None = object()

        @property
        def env(self) -> object:
            return self

        @env.setter
        def env(self, _value: object) -> None:
            raise TypeError("setter failure")

    rl_runtime._detach_env(cast(BaseAlgorithm, object()))
    model = SetterFailure()
    rl_runtime._detach_env(cast(BaseAlgorithm, model))
    assert model._vec_normalize_env is None


@pytest.mark.parametrize("date_source", ["column", "index"])
def test_training_tradability_producer_identity_tracks_only_date_relevant_source_facts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, date_source: str,
) -> None:
    from share.utils import tradability_snapshot_loaders as loaders
    from zservices.training.rl_training_runtime_tradability_helpers import (
        build_training_tradability_identity,
        build_training_tradability_snapshots,
        validate_training_tradability_identity,
    )

    monkeypatch.setattr(loaders, "_resolve_raw_root", lambda: str(tmp_path))
    suspend_dir, limit_dir = tmp_path / "stock" / "suspend" / "daily", tmp_path / "stock" / "stk_limit" / "daily"
    suspend_dir.mkdir(parents=True)
    limit_dir.mkdir(parents=True)
    suspend_path, limit_path = suspend_dir / "20250121_suspend.csv", limit_dir / "20250121_stk_limit.csv"
    suspend_path.write_text("ts_code,trade_date\n999999.SZ,20250121\n", encoding="utf-8")
    limit_path.write_text("symbol,date,up_limit,down_limit\n000001.SZ,20250121,11,9\n999999.SZ,20250121,22,18\n", encoding="utf-8")
    frames = {
        "000001.SZ": pd.DataFrame({"date": pd.to_datetime(["2025-01-21"])}),
        "000002.SZ": pd.DataFrame({"date": pd.to_datetime(["2025-01-22"])}),
    }
    if date_source == "index":
        frames = {symbol: frame.set_index("date") for symbol, frame in frames.items()}
    baseline = build_training_tradability_snapshots(symbol_maps=[frames, frames])
    identity = build_training_tradability_identity(baseline)
    assert baseline == {
        "20250121": {"as_of_date": "20250121", "suspended": [], "stk_limit": {"000001.SZ": {"up_limit": 11.0, "down_limit": 9.0}}},
        "20250122": {"as_of_date": "20250122", "suspended": [], "stk_limit": {}},
    }
    assert identity["date_count"] == 2
    assert identity["date_start"] == "20250121" and identity["date_end"] == "20250122"
    assert validate_training_tradability_identity(identity) == identity
    assert build_training_tradability_snapshots(symbol_maps=[frames]) == baseline
    assert build_training_tradability_identity(build_training_tradability_snapshots(symbol_maps=[frames])) == identity
    suspend_path.write_text("ts_code,trade_date\n000002.SZ,20250121\n888888.SZ,20250121\n", encoding="utf-8")
    limit_path.write_text(
        "symbol,date,up_limit,down_limit\n000001.SZ,20250121,11,9\n000002.SZ,20250121,99,1\n888888.SZ,20250121,3,1\n",
        encoding="utf-8",
    )
    assert build_training_tradability_identity(build_training_tradability_snapshots(symbol_maps=[frames])) == identity
    suspend_path.write_text("ts_code,trade_date\n000001.SZ,20250121\n", encoding="utf-8")
    assert build_training_tradability_identity(build_training_tradability_snapshots(symbol_maps=[frames])) != identity
    suspend_path.write_text("ts_code,trade_date\n", encoding="utf-8")
    limit_path.write_text("symbol,date,up_limit,down_limit\n000001.SZ,20250121,12,9\n", encoding="utf-8")
    assert build_training_tradability_identity(build_training_tradability_snapshots(symbol_maps=[frames])) != identity


@pytest.mark.parametrize("loader_name", ["load_suspend_snapshot", "load_stk_limit_snapshot"])
def test_training_tradability_producer_propagates_loader_failure(
    monkeypatch: pytest.MonkeyPatch, loader_name: str,
) -> None:
    from share.utils import tradability_snapshot_loaders as loaders
    from zservices.training.rl_training_runtime_tradability_helpers import build_training_tradability_snapshots

    monkeypatch.setattr(loaders, "load_suspend_snapshot", lambda _day: set())
    monkeypatch.setattr(loaders, "load_stk_limit_snapshot", lambda _day: {})

    def fail(_day: str) -> object:
        raise RuntimeError("source unavailable")

    monkeypatch.setattr(loaders, loader_name, fail)
    with pytest.raises(RuntimeError, match="source unavailable"):
        build_training_tradability_snapshots(symbol_maps=[{"000001.SZ": pd.DataFrame({"date": [pd.Timestamp("2025-01-21")]})}])


@pytest.mark.parametrize("field,value", [
    ("contract_version", "old"), ("sha256", "a" * 63), ("sha256", "z" * 64),
    ("date_count", True), ("date_count", 0), ("date_count", 3),
    ("date_start", "20250230"), ("date_start", "2025-01-21"),
    ("date_start", "20250123"), ("date_end", ""),
])
def test_training_tradability_identity_rejects_invalid_identity_field(field: str, value: object) -> None:
    from zservices.training.rl_training_runtime_tradability_helpers import validate_training_tradability_identity

    identity: dict[str, object] = {"contract_version": "training_tradability_snapshots_v1", "sha256": "a" * 64,
                                   "date_count": 2, "date_start": "20250121", "date_end": "20250122"}
    identity[field] = value
    with pytest.raises(ValueError, match="training_tradability_identity_"):
        validate_training_tradability_identity(identity)


def test_training_tradability_identity_empty_snapshot_is_not_valid_training_evidence() -> None:
    from zservices.training.rl_training_runtime_tradability_helpers import (
        build_training_tradability_identity,
        build_training_tradability_snapshots,
        validate_training_tradability_identity,
    )

    assert build_training_tradability_snapshots(symbol_maps=[]) == {}
    identity = build_training_tradability_identity({})
    assert identity["date_count"] == 0 and identity["date_start"] == identity["date_end"] == ""
    for invalid in (None, {}, identity):
        with pytest.raises(ValueError, match="training_tradability_identity_"):
            validate_training_tradability_identity(invalid)


@pytest.mark.parametrize("day", ["20250230", "2025-01-21", "not-a-date"])
def test_training_tradability_identity_rejects_invalid_snapshot_date(day: str) -> None:
    from zservices.training.rl_training_runtime_tradability_helpers import build_training_tradability_identity

    with pytest.raises(ValueError, match="training_tradability_snapshot_date_invalid"):
        build_training_tradability_identity({day: {"as_of_date": day, "suspended": [], "stk_limit": {}}})


def _as_int(value: object) -> int:
    assert isinstance(value, int | float | str | bytes | bytearray)
    return int(value)


def _as_float(value: object) -> float:
    assert isinstance(value, int | float | str | bytes | bytearray)
    return float(value)


def _require_timestamp(value: pd.Timestamp | None) -> pd.Timestamp:
    assert value is not None
    return value


def _require_multi_discrete(space: spaces.Space) -> spaces.MultiDiscrete:
    assert isinstance(space, spaces.MultiDiscrete)
    return space


def _require_box(space: spaces.Space) -> spaces.Box:
    assert isinstance(space, spaces.Box)
    return space


@pytest.mark.parametrize(
    ("value", "expected_float", "expected_int"),
    [
        (3, 3.0, 3),
        (3.75, 3.75, 3),
        (np.int64(7), 7.0, 7),
        (np.float32(2.5), 2.5, 2),
        ("4", 4.0, 4),
        (b"5", 5.0, 5),
    ],
)
def test_step_helper_numeric_fast_paths_preserve_conversion_semantics(
    value: object,
    expected_float: float,
    expected_int: int,
) -> None:
    assert _float_or_default(value) == pytest.approx(expected_float)
    assert _int_or_default(value) == expected_int


def test_step_helper_float_fast_path_preserves_decimal_text_conversion() -> None:
    assert _float_or_default("4.25") == pytest.approx(4.25)


@pytest.mark.parametrize("active_count", [1, 4, 8])
@pytest.mark.parametrize("action_family", ["continuous_target_position", "bucketed_target_position"])
def test_step_diagnostics_exclude_padding_without_changing_model_or_trading(
    active_count: int,
    action_family: str,
) -> None:
    frames = {
        f"{idx + 1:06d}.SZ": build_env_market_frame(
            close=np.full(60, 10.0), symbol=f"{idx + 1:06d}.SZ"
        )
        for idx in range(8)
    }
    symbols = list(frames)[:active_count]

    def _make_env(emit_step_info: bool) -> _SeatPortfolioEnv:
        return _SeatPortfolioEnv(
            symbol_to_df=frames,
            window_size=20,
            initial_balance=50_000.0,
            trader_id="stable_rl_trainer",
            seed=42,
            seat_symbol_count=8,
            action_space_family=action_family,
            risk_params_override={"max_position_size": 0.2},
            disable_dynamic_risk_scaling=True,
            reward_mode="log_return_net_fee",
            emit_step_info=emit_step_info,
        )

    env = _make_env(True)
    control = _make_env(False)
    full_obs, _ = env.reset(seed=42, options={"fixed_active_symbols": list(frames)})
    obs, _ = env.reset(seed=42, options={"fixed_active_symbols": symbols})
    control_obs, _ = control.reset(seed=42, options={"fixed_active_symbols": symbols})
    assert obs.shape == full_obs.shape == env.observation_space.shape
    assert env.action_space.shape == (8,)
    np.testing.assert_array_equal(obs, control_obs)
    continuous = action_family == "continuous_target_position"
    action_values = [1.0, 0.5, 0.0] if continuous else [4, 2, 0]
    total_fee = 0.0
    for value in action_values:
        action = np.full(8, value, dtype=np.float32 if continuous else np.int64)
        next_obs, reward, done, truncated, info = env.step(action)
        control_next, control_reward, control_done, control_truncated, control_info = control.step(action)
        np.testing.assert_array_equal(next_obs, control_next)
        assert next_obs.shape == full_obs.shape
        assert reward == control_reward
        assert (done, truncated) == (control_done, control_truncated) == (False, False)
        assert control_info == {}
        assert env._balance == control._balance
        assert env._positions == control._positions
        assert env._avg_costs == control._avg_costs
        assert env._purchase_dates == control._purchase_dates
        assert env.get_performance_metrics() == control.get_performance_metrics()
        assert info["symbols"] == symbols
        for field in (
            "slot_action_kinds",
            "slot_target_position_ratio_raws",
            "slot_target_position_ratios",
            "slot_current_position_ratios",
        ):
            assert len(_as_list(info[field])) == active_count
        assert len(_as_list(info["slot_target_bucket_ids"])) == (0 if continuous else active_count)
        total_fee += _as_float(info["estimated_fee_value"])
    assert total_fee > 0.0
    assert all(shares == 0.0 for shares in env._positions.values())


def test_seat_portfolio_env_net_fee_is_accounted_in_cash_and_not_double_subtracted() -> None:
    import numpy as np

    df = build_env_market_frame(close=np.full(60, 10.0))
    env = build_single_symbol_env(
        df,
        reward_mode="log_return_net_fee",
        turnover_penalty_coef=0.0,
        invalid_action_penalty=0.0,
    )

    _obs, info = env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    assert _as_list(info.get("symbols") or []) == ["000001.SZ"]
    _obs2, reward, _terminated, _truncated, step_info = env.step(np.asarray([1], dtype=int))

    trades = [t for t in _as_list(step_info.get("trades") or []) if isinstance(t, dict) and bool(t.get("executed"))]
    assert len(trades) == 1
    executed_value = _as_float(trades[0].get("value") or 0.0)
    expected_fee = max(executed_value * 0.00018, 5.0)
    shares = _as_float(trades[0].get("shares") or 0.0)
    assert str(step_info.get("fee_reward_model") or "") == "broker_min5_v1"
    assert abs(_as_float(step_info.get("estimated_fee_value") or 0.0) - expected_fee) < 1e-9
    assert abs(_as_float(step_info.get("estimated_fee_ratio") or 0.0) - (expected_fee / 10_000.0)) < 1e-12
    assert _as_float(step_info.get("fee_reward_penalty") or 0.0) == 0.0
    assert env._balance == pytest.approx(10_000.0 - executed_value - expected_fee)
    expected_nav = float(env._balance + shares * 10.0)
    expected_reward = float(np.log(expected_nav / 10_000.0))
    assert float(reward) == pytest.approx(expected_reward, abs=1e-12)
    assert _as_float(step_info.get("market_return_reward") or 0.0) == pytest.approx(expected_reward, abs=1e-12)


def test_seat_portfolio_env_trades_at_t_plus_1_open_and_marks_at_t_plus_1_close() -> None:
    close = np.full(60, 10.0)
    open_ = close.copy()
    open_[20] = 12.0
    env = build_single_symbol_env(
        build_env_market_frame(close=close, open_=open_),
        reward_mode="log_return_net_fee",
        turnover_penalty_coef=0.0,
        invalid_action_penalty=0.0,
    )

    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    _obs, reward, _terminated, _truncated, info = env.step(np.asarray([2], dtype=int))

    trades = [trade for trade in _as_list(info.get("trades") or []) if isinstance(trade, dict) and trade.get("executed")]
    assert len(trades) == 1
    trade = trades[0]
    assert _as_float(trade.get("price") or 0.0) == pytest.approx(12.0)
    shares = _as_float(trade.get("shares") or 0.0)
    fee = _as_float(trade.get("transaction_fee") or 0.0)
    expected_nav = float(10_000.0 - shares * 12.0 - fee + shares * 10.0)
    assert env._performance_history[-1] == pytest.approx(expected_nav)
    assert float(reward) == pytest.approx(np.log(expected_nav / 10_000.0), abs=1e-12)


def test_seat_portfolio_env_missing_t_plus_1_open_does_not_fake_close_execution() -> None:
    close = np.full(60, 10.0)
    open_ = close.copy()
    open_[20] = np.nan
    env = build_single_symbol_env(
        build_env_market_frame(close=close, open_=open_),
        reward_mode="log_return_net_fee",
        turnover_penalty_coef=0.0,
        invalid_action_penalty=0.0,
    )

    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([1], dtype=int))

    executed = [trade for trade in _as_list(info.get("trades") or []) if isinstance(trade, dict) and trade.get("executed")]
    assert executed == []
    assert env._positions["000001.SZ"] == 0.0
    assert env._balance == pytest.approx(10_000.0)


def test_missing_t_plus_1_open_preserves_existing_position_and_records_sell_intent() -> None:
    close = np.full(60, 10.0)
    open_ = close.copy()
    open_[20] = np.nan
    env = build_single_symbol_env(
        build_env_market_frame(close=close, open_=open_),
        reward_mode="log_return_net_fee",
        turnover_penalty_coef=0.0,
        invalid_action_penalty=0.0,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._balance = 9_000.0
    env._positions["000001.SZ"] = 100.0
    env._avg_costs["000001.SZ"] = 10.0
    env._purchase_dates["000001.SZ"] = [(pd.Timestamp("2025-01-01"), 100.0)]

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([0], dtype=int))

    sell_attempts = [
        trade
        for trade in _as_list(info.get("trades") or [])
        if isinstance(trade, dict) and str(trade.get("action") or "") == "sell"
    ]
    assert len(sell_attempts) == 1
    assert sell_attempts[0].get("executed") is False
    assert str(sell_attempts[0].get("reason") or "") == "invalid_price"
    assert env._positions["000001.SZ"] == pytest.approx(100.0)


def test_new_position_requires_t_plus_1_close_for_causal_valuation() -> None:
    close = np.full(60, 10.0)
    close[20] = 0.0
    env = build_single_symbol_env(
        build_env_market_frame(close=close, open_=np.full(60, 10.0)),
        reward_mode="log_return_net_fee",
        turnover_penalty_coef=0.0,
        invalid_action_penalty=0.0,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    with pytest.raises(RuntimeError, match="new_position_valuation_close_missing:000001.SZ"):
        env.step(np.asarray([1], dtype=int))

    assert env._balance == pytest.approx(10_000.0)
    assert env._positions["000001.SZ"] == 0.0


def test_t_plus_1_open_risk_uses_only_t_close_history_and_market_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    close = np.full(60, 10.0)
    close[20] = 1.0
    open_ = np.full(60, 9.0)
    frame = build_env_market_frame(close=close, open_=open_)
    frame["market_env_prob_trend_up"] = 0.0
    frame["market_env_prob_trend_down"] = 0.0
    frame.loc[19, "market_env_prob_trend_up"] = 0.9
    frame.loc[20, "market_env_prob_trend_down"] = 0.9
    seen: list[tuple[float, float, str]] = []

    def _capture_policy_signal(**kwargs: object) -> dict[str, object]:
        closes = kwargs.get("closes")
        assert isinstance(closes, list)
        seen.append(
            (
                _as_float(kwargs.get("current_price") or 0.0),
                _as_float(closes[-1]),
                str(kwargs.get("market_env") or ""),
            )
        )
        return {"signal": "hold", "sell_fraction": 0.0}

    monkeypatch.setattr(seat_env_mod, "_evaluate_trading_policy_stop_loss_signal", _capture_policy_signal)
    env = build_single_symbol_env(
        frame,
        reward_mode="log_return_net_fee",
        turnover_penalty_coef=0.0,
        invalid_action_penalty=0.0,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._balance = 9_000.0
    env._positions["000001.SZ"] = 100.0
    env._avg_costs["000001.SZ"] = 10.0
    env._purchase_dates["000001.SZ"] = [(pd.Timestamp("2025-01-01"), 100.0)]

    env.step(np.asarray([1], dtype=int))

    assert seen
    opening_risk_checks = [item for item in seen if item[0] == pytest.approx(9.0)]
    assert opening_risk_checks
    assert all(last_close == pytest.approx(10.0) for _current_price, last_close, _market_env in opening_risk_checks)
    assert all(market_env == "trend_up" for _current_price, _last_close, market_env in opening_risk_checks)


def test_missing_t_plus_1_close_keeps_existing_holding_at_last_known_close() -> None:
    close = np.full(60, 10.0)
    close[20] = 0.0
    open_ = np.full(60, 10.0)
    env = build_single_symbol_env(
        build_env_market_frame(close=close, open_=open_),
        reward_mode="log_return_net_fee",
        turnover_penalty_coef=0.0,
        invalid_action_penalty=0.0,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._balance = 9_000.0
    env._positions["000001.SZ"] = 100.0
    env._avg_costs["000001.SZ"] = 10.0
    env._purchase_dates["000001.SZ"] = [(pd.Timestamp("2025-01-01"), 100.0)]

    _obs, _reward, _terminated, _truncated, _info = env.step(np.asarray([1], dtype=int))

    assert env._performance_history[-1] == pytest.approx(10_000.0)
    assert env._positions["000001.SZ"] == pytest.approx(100.0)


def test_performance_metrics_include_initial_balance_anchor() -> None:
    env = build_single_symbol_env(build_env_market_frame(close=np.full(60, 10.0)))
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._performance_history = [9_000.0]

    metrics = env.get_performance_metrics()

    assert _as_float(metrics.get("profitability") or 0.0) == pytest.approx(-0.10)
    assert _as_float(metrics.get("max_drawdown") or 0.0) == pytest.approx(-0.10)
    assert _as_float(metrics.get("positive_day_rate") or 0.0) == pytest.approx(0.0)


def test_sell_execution_rounds_partial_exit_to_lot_and_allows_full_odd_lot_exit() -> None:
    symbol = "000001.SZ"
    env = build_single_symbol_env(
        build_env_market_frame(close=np.full(60, 10.0), symbol=symbol),
        symbol=symbol,
        reward_mode="log_return_net_fee",
    )
    env.reset(seed=1, options={"fixed_active_symbols": [symbol]})
    trade_date = env._get_step_date(
        env=env._get_or_create_symbol_env(symbol),
        current_step=0,
        for_trade=True,
    )
    assert trade_date is not None
    env._balance = 0.0
    env._positions[symbol] = 137.0
    env._avg_costs[symbol] = 9.98
    env._purchase_dates[symbol] = [(pd.Timestamp("2025-01-01"), 137.0)]
    trades: list[dict[str, object]] = []

    execute_sell_requests(
        env=env,
        sell_requests_sorted=[
            {
                "symbol": symbol,
                "current_price": 10.0,
                "shares": 137.0,
                "sellable_shares": 137.0,
                "trade_value": 375.0,
                "current_date": pd.Timestamp(trade_date),
                "target_position_ratio": 0.5,
            }
        ],
        trades=trades,
        turnover_value=0.0,
        lot_size=100,
    )
    assert env._positions[symbol] == pytest.approx(137.0)
    assert str(trades[-1].get("reason") or "") == "sell_lot_size_blocked"

    execute_sell_requests(
        env=env,
        sell_requests_sorted=[
            {
                "symbol": symbol,
                "current_price": 10.0,
                "shares": 137.0,
                "sellable_shares": 137.0,
                "trade_value": 1_370.0,
                "current_date": pd.Timestamp(trade_date),
                "target_position_ratio": 0.0,
                "signal": "rebalance",
            }
        ],
        trades=trades,
        turnover_value=0.0,
        lot_size=100,
    )
    assert env._positions[symbol] == 0.0
    assert _as_float(trades[-1].get("shares") or 0.0) == pytest.approx(137.0)
    assert _as_float(trades[-1].get("realized_pnl_ratio") or 0.0) < 0.0
    sell_summary = env._build_sell_execution_summary()
    assert _as_float(sell_summary.get("trade_win_rate") or 0.0) == 0.0


def test_seat_portfolio_env_sell_proceeds_are_net_of_broker_fee() -> None:
    symbol = "600000.SH"
    env = build_single_symbol_env(
        build_env_market_frame(close=np.full(60, 10.0), symbol=symbol),
        symbol=symbol,
        reward_mode="log_return_net_fee",
        turnover_penalty_coef=0.0,
        invalid_action_penalty=0.0,
    )
    env.reset(seed=1, options={"fixed_active_symbols": [symbol]})
    env._balance = 9_000.0
    env._positions[symbol] = 100.0
    env._avg_costs[symbol] = 10.0
    env._purchase_dates[symbol] = [(pd.Timestamp("2025-01-01"), 100.0)]

    _obs, reward, _terminated, _truncated, info = env.step(np.asarray([0], dtype=int))

    trades = [trade for trade in _as_list(info.get("trades") or []) if isinstance(trade, dict) and trade.get("executed")]
    assert len(trades) == 1
    fee = _as_float(trades[0].get("transaction_fee") or 0.0)
    assert fee == pytest.approx(6.02)
    assert env._balance == pytest.approx(9_993.98)
    assert float(reward) == pytest.approx(np.log(9_993.98 / 10_000.0), abs=1e-12)


def test_seat_portfolio_env_log_return_reward_is_zero_when_value_unchanged() -> None:
    import numpy as np

    df = build_env_market_frame(close=np.full(60, 10.0))
    env = build_single_symbol_env(
        df,
        reward_mode="log_return",
    )

    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    _obs, reward, _terminated, _truncated, info = env.step(np.asarray([0], dtype=int))

    assert _as_list(info.get("trades") or []) == []
    assert _as_int(info.get("invalid_action_count") or 0) == 0
    assert abs(_as_float(info.get("turnover_value") or 0.0)) < 1e-12
    assert abs(float(reward)) < 1e-12


def test_step_reward_does_not_change_when_prices_diverge_after_t_plus_1() -> None:
    shared = np.full(60, 10.0)
    divergent = shared.copy()
    divergent[22:] = 99.0
    rewards: list[float] = []
    next_observations: list[np.ndarray] = []

    for close in (shared, divergent):
        env = build_single_symbol_env(
            build_env_market_frame(close=close),
            reward_mode="log_return",
        )
        env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
        next_obs, reward, _terminated, _truncated, _info = env.step(np.asarray([1], dtype=int))
        rewards.append(float(reward))
        next_observations.append(np.asarray(next_obs, dtype=float))

    assert rewards[0] == pytest.approx(rewards[1], abs=1e-12)
    np.testing.assert_allclose(next_observations[0], next_observations[1], atol=0.0, rtol=0.0)


def test_learning_env_forces_minimal_step_info_without_exposing_a_schedule_switch() -> None:
    captured: dict[str, object] = {}

    def _fake_instantiate_env(_config: EnvFactoryConfig) -> TrainingGymEnv:
        return build_single_symbol_env(build_env_market_frame(close=[10.0] * 60))

    def _fake_build_training_env(**kwargs: object) -> TrainingGymEnv:
        captured.update(kwargs)
        return build_single_symbol_env(build_env_market_frame(close=[10.0] * 60))

    out = runtime_env_mod._build_learning_env(
        vector_env_config={"enabled_effective": False},
        instantiate_env_from_factory_config_fn=_fake_instantiate_env,
        build_training_env_fn=_fake_build_training_env,
        seed=17,
        emit_step_info=True,
    )

    assert out is not None
    assert captured["emit_step_info"] is False
    assert isinstance(out, _SeatPortfolioEnv)
    assert out._frozen_runtime_risk_state is not None
    assert out._frozen_training_market_env_labels is not None


def test_seat_portfolio_env_frozen_training_risk_snapshot_preserves_dynamics(monkeypatch: pytest.MonkeyPatch) -> None:
    import numpy as np

    class _CountingRiskManager:
        def __init__(self) -> None:
            self.asset_specific_risk: dict[str, object] = {}
            self.config: dict[str, object] = {
                "max_position_size": 0.2,
                "stop_loss_threshold": 0.06,
                "take_profit_threshold": 0.15,
            }
            self.calls = 0

        def get_trader_risk_params(self, _trader_id: str) -> dict[str, object]:
            self.calls += 1
            return dict(self.config)

    df = build_env_market_frame(close=np.linspace(10.0, 11.0, 60))
    normal_risk = _CountingRiskManager()
    frozen_risk = _CountingRiskManager()
    normal_env = build_single_symbol_env(df, seed=17, risk_manager=normal_risk, emit_step_info=False)
    frozen_env = build_single_symbol_env(df, seed=17, risk_manager=frozen_risk, emit_step_info=False)
    frozen_env.freeze_training_runtime_risk_snapshot()
    frozen_calls_after_snapshot = int(frozen_risk.calls)
    fixed_symbols: dict[str, object] = {"fixed_active_symbols": ["000001.SZ"]}
    normal_obs, _ = normal_env.reset(seed=17, options=fixed_symbols)
    frozen_obs, _ = frozen_env.reset(seed=17, options=fixed_symbols)
    np.testing.assert_allclose(normal_obs, frozen_obs, rtol=0.0, atol=0.0)

    for _ in range(32):
        normal_obs, normal_reward, normal_done, normal_truncated, _normal_info = normal_env.step(np.asarray([1], dtype=int))
        frozen_obs, frozen_reward, frozen_done, frozen_truncated, _frozen_info = frozen_env.step(np.asarray([1], dtype=int))
        np.testing.assert_allclose(normal_obs, frozen_obs, rtol=0.0, atol=0.0)
        assert float(normal_reward) == float(frozen_reward)
        assert bool(normal_done) is bool(frozen_done)
        assert bool(normal_truncated) is bool(frozen_truncated)
        if normal_done or normal_truncated:
            break

    assert int(frozen_risk.calls) == frozen_calls_after_snapshot
    assert int(normal_risk.calls) > int(frozen_risk.calls)

    frozen_symbol_env = frozen_env._get_or_create_symbol_env("000001.SZ")
    frozen_meta_before = runtime_helpers._extract_runtime_risk_meta_from_env(frozen_symbol_env)

    def _unexpected_runtime_meta_rebuild(**_kwargs: object) -> dict[str, object]:
        raise AssertionError("frozen_learning_risk_meta_must_not_rebuild")

    monkeypatch.setattr(runtime_helpers, "_build_runtime_risk_metadata_view", _unexpected_runtime_meta_rebuild)
    frozen_meta_after = runtime_helpers._extract_runtime_risk_meta_from_env(frozen_symbol_env)
    assert frozen_meta_after == frozen_meta_before
    frozen_meta_after["max_position_size"] = 0.0
    assert runtime_helpers._extract_runtime_risk_meta_from_env(frozen_symbol_env) == frozen_meta_before


def test_seat_portfolio_env_frozen_training_market_env_labels_preserve_dynamics() -> None:
    import numpy as np

    df = build_env_market_frame(close=np.linspace(10.0, 11.0, 60))
    df["market_env_prob_trend_up"] = np.where(np.arange(len(df.index)) % 2 == 0, 0.8, 0.1)
    df["market_env_prob_trend_down"] = np.where(np.arange(len(df.index)) % 2 == 0, 0.1, 0.8)
    normal_env = build_single_symbol_env(df, seed=17, emit_step_info=False)
    frozen_env = build_single_symbol_env(df, seed=17, emit_step_info=False)
    frozen_env.freeze_training_market_env_label_snapshot()
    assert frozen_env._frozen_training_market_env_labels is not None
    fixed_symbols: dict[str, object] = {"fixed_active_symbols": ["000001.SZ"]}
    normal_obs, _ = normal_env.reset(seed=17, options=fixed_symbols)
    frozen_obs, _ = frozen_env.reset(seed=17, options=fixed_symbols)
    np.testing.assert_allclose(normal_obs, frozen_obs, rtol=0.0, atol=0.0)

    for _ in range(32):
        normal_obs, normal_reward, normal_done, normal_truncated, normal_info = normal_env.step(
            np.asarray([4], dtype=int)
        )
        frozen_obs, frozen_reward, frozen_done, frozen_truncated, frozen_info = frozen_env.step(
            np.asarray([4], dtype=int)
        )
        np.testing.assert_allclose(normal_obs, frozen_obs, rtol=0.0, atol=0.0)
        assert float(normal_reward) == float(frozen_reward)
        assert bool(normal_done) is bool(frozen_done)
        assert bool(normal_truncated) is bool(frozen_truncated)
        assert normal_info == frozen_info
        if normal_done or normal_truncated:
            break


def test_seat_portfolio_env_minimal_step_info_preserves_episode_dynamics() -> None:
    import numpy as np

    df = build_env_market_frame(close=np.linspace(10.0, 11.0, 60))
    full_env = build_single_symbol_env(df, seed=17, emit_step_info=True)
    learning_env = build_single_symbol_env(df, seed=17, emit_step_info=False)
    fixed_symbols: dict[str, object] = {"fixed_active_symbols": ["000001.SZ"]}
    full_obs, _ = full_env.reset(seed=17, options=fixed_symbols)
    learning_obs, _ = learning_env.reset(seed=17, options=fixed_symbols)
    np.testing.assert_allclose(full_obs, learning_obs, rtol=0.0, atol=0.0)

    action = np.asarray([1], dtype=int)
    terminal_full_info: dict[str, object] | None = None
    terminal_learning_info: dict[str, object] | None = None
    for _ in range(64):
        full_obs, full_reward, full_done, full_truncated, full_info = full_env.step(action)
        learning_obs, learning_reward, learning_done, learning_truncated, learning_info = learning_env.step(action)
        np.testing.assert_allclose(full_obs, learning_obs, rtol=0.0, atol=0.0)
        assert float(full_reward) == float(learning_reward)
        assert bool(full_done) is bool(learning_done)
        assert bool(full_truncated) is bool(learning_truncated)
        if not full_done:
            assert learning_info == {}
            assert "trades" in full_info
            continue
        terminal_full_info = _as_dict(full_info)
        terminal_learning_info = _as_dict(learning_info)
        break

    assert terminal_full_info is not None
    assert terminal_learning_info is not None
    assert "trades" in terminal_full_info
    assert set(terminal_learning_info) == {"episode_metrics"}
    assert terminal_learning_info["episode_metrics"] == terminal_full_info["episode_metrics"]


def test_seat_portfolio_env_turnover_penalty_scales_with_executed_value() -> None:
    import numpy as np

    df = build_env_market_frame(close=np.full(60, 10.0))
    env = build_single_symbol_env(
        df,
        reward_mode="log_return",
        turnover_penalty_coef=0.5,
        invalid_action_penalty=0.0,
    )

    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    _obs, reward, _terminated, _truncated, info = env.step(np.asarray([1], dtype=int))

    turnover_value = _as_float(info.get("turnover_value") or 0.0)
    assert turnover_value > 0.0
    assert abs(float(reward) - (-(0.5 * turnover_value / 10_000.0))) < 1e-12


def test_seat_portfolio_env_applies_light_holding_count_penalty_and_records_summary() -> None:
    import numpy as np

    df = build_env_market_frame(close=np.full(60, 10.0))
    env = build_single_symbol_env(
        df,
        reward_mode="log_return",
        preferred_holding_count_min=1,
        preferred_holding_count_max=1,
        holding_count_penalty_coef=0.01,
    )

    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    _obs2, reward, _terminated, _truncated, step_info = env.step(np.asarray([0], dtype=int))

    summary = _as_dict(step_info.get("holding_style_summary") or {})
    assert summary["band_status"] == "below_min"
    assert summary["current_holding_count"] == 0
    assert summary["holding_count_distance"] == 1
    assert abs(_as_float(step_info.get("holding_count_penalty") or 0.0) - 0.01) < 1e-9
    reconstructed_reward = (
        _as_float(step_info.get("market_return_reward") or 0.0)
        - _as_float(step_info.get("fee_reward_penalty") or 0.0)
        - _as_float(step_info.get("turnover_reward_penalty") or 0.0)
        - _as_float(step_info.get("invalid_action_reward_penalty") or 0.0)
        + _as_float(step_info.get("risk_pressure_reward_adjustment") or 0.0)
        - _as_float(step_info.get("holding_count_penalty") or 0.0)
    )
    assert abs(float(reward) - reconstructed_reward) < 1e-12
    assert float(reward) < 0.0

def test_seat_portfolio_env_uses_precomputed_market_matrix_and_preserves_fallback_cache(monkeypatch) -> None:
    import numpy as np

    df = build_env_market_frame(close=np.full(80, 10.0))
    call_counter = {"count": 0}
    original_build_symbol_market_observation_view = rl_runtime.build_symbol_market_observation_view

    def _wrapped_build_symbol_market_observation_view(*args, **kwargs):
        call_counter["count"] += 1
        return original_build_symbol_market_observation_view(*args, **kwargs)

    monkeypatch.setattr(
        rl_runtime,
        "build_symbol_market_observation_view",
        _wrapped_build_symbol_market_observation_view,
    )

    env = build_single_symbol_env(df)

    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._clear_runtime_observation_caches()
    call_counter["count"] = 0

    env._build_state()
    env._build_state()
    assert call_counter["count"] == 0

    env._current_step = 1
    env._build_state()
    assert call_counter["count"] == 0

    symbol_env = env._get_or_create_symbol_env("000001.SZ")
    symbol_env._seat_cached_market_state_matrix = None
    env._clear_runtime_observation_caches()

    env._build_state()
    env._build_state()
    assert call_counter["count"] == 1


def test_seat_portfolio_env_precomputed_market_matrix_preserves_step_trajectory() -> None:
    import numpy as np

    df = build_env_market_frame(close=np.linspace(10.0, 12.0, 80))
    fast_env = build_single_symbol_env(df)
    fallback_env = build_single_symbol_env(df)
    reset_options: dict[str, object] = {"fixed_active_symbols": ["000001.SZ"]}
    fast_env.reset(seed=7, options=reset_options)
    fallback_env.reset(seed=7, options=reset_options)
    fallback_symbol_env = fallback_env._get_or_create_symbol_env("000001.SZ")
    fallback_symbol_env._seat_cached_market_state_matrix = None
    fast_env._clear_runtime_observation_caches()
    fallback_env._clear_runtime_observation_caches()

    np.testing.assert_allclose(fast_env._build_state(), fallback_env._build_state(), rtol=0.0, atol=0.0)
    action = np.asarray([1], dtype=int)
    for _ in range(4):
        fast_obs, fast_reward, fast_terminated, fast_truncated, fast_info = fast_env.step(action)
        fallback_obs, fallback_reward, fallback_terminated, fallback_truncated, fallback_info = fallback_env.step(action)

        np.testing.assert_allclose(fast_obs, fallback_obs, rtol=0.0, atol=0.0)
        assert fast_reward == fallback_reward
        assert fast_terminated == fallback_terminated
        assert fast_truncated == fallback_truncated
        assert fast_info["trades"] == fallback_info["trades"]
        assert fast_env._balance == fallback_env._balance
        assert fast_env._positions == fallback_env._positions
        assert fast_env._avg_costs == fallback_env._avg_costs


def test_seat_portfolio_env_reset_reuses_static_market_caches_without_changing_trajectory() -> None:
    import numpy as np

    frames = {
        f"{index:06d}.SZ": build_env_market_frame(
            close=np.linspace(10.0 + index, 12.0 + index, 80),
            symbol=f"{index:06d}.SZ",
        )
        for index in range(1, 3)
    }
    cached_env = _SeatPortfolioEnv(
        symbol_to_df=frames,
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=7,
        seat_symbol_count=2,
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        emit_step_info=False,
    )
    baseline_env = _SeatPortfolioEnv(
        symbol_to_df=frames,
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=7,
        seat_symbol_count=2,
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        emit_step_info=False,
    )
    options: dict[str, object] = {"fixed_active_symbols": list(frames)}
    action = np.asarray([1, 1], dtype=int)

    for _episode in range(2):
        cached_obs, _cached_reset_info = cached_env.reset(seed=7, options=options)
        baseline_obs, _baseline_reset_info = baseline_env.reset(seed=7, options=options)
        # This full clear recreates the pre-optimization reset behavior.
        baseline_env._clear_runtime_observation_caches()
        baseline_obs = baseline_env._build_state()
        np.testing.assert_allclose(cached_obs, baseline_obs, rtol=0.0, atol=0.0)

        for _step in range(4):
            cached_result = cached_env.step(action)
            baseline_result = baseline_env.step(action)
            np.testing.assert_allclose(cached_result[0], baseline_result[0], rtol=0.0, atol=0.0)
            assert cached_result[1:] == baseline_result[1:]

    assert cached_env._market_state_cache
    assert cached_env._step_price_cache
    assert cached_env._step_date_cache
    assert cached_env._tradability_result_cache


def test_seat_portfolio_env_does_not_zero_fill_market_observation_failure(monkeypatch) -> None:
    import numpy as np

    df = build_env_market_frame(close=np.full(80, 10.0))

    def _raise_market_observation_error(*_args, **_kwargs):
        raise RuntimeError("market_observation_fixture_error")

    env = build_single_symbol_env(df)
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    symbol_env = env._get_or_create_symbol_env("000001.SZ")
    symbol_env._seat_cached_market_state_matrix = None
    env._clear_runtime_observation_caches()

    monkeypatch.setattr(rl_runtime, "build_symbol_market_observation_view", _raise_market_observation_error)

    with pytest.raises(RuntimeError, match="rl_market_observation_build_failed"):
        env._build_state()


def test_seat_portfolio_env_price_date_fast_view_preserves_offsets_and_cache() -> None:
    import numpy as np

    from strategies.ai_traders.trader_stable_observation import build_symbol_price_date_fast_view

    dates = pd.date_range("2025-01-01", periods=12, freq="D")
    close = np.asarray([10.0 + i for i in range(len(dates))], dtype=float)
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
    fast_view = build_symbol_price_date_fast_view(data=df)
    close_values = fast_view["close_values"]
    date_values = fast_view["date_values"]
    assert close_values is not None
    assert date_values is not None
    np.testing.assert_allclose(np.asarray(close_values, dtype=np.float32), close.astype(np.float32))
    assert _require_timestamp(date_values[4]) == pd.Timestamp(dates[4])

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=3,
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
    symbol_env = env._get_or_create_symbol_env("000001.SZ")

    observed_price = env._get_step_price(env=symbol_env, current_step=2, for_trade=False)
    trade_price = env._get_step_price(env=symbol_env, current_step=2, for_trade=True)
    observed_date = env._get_step_date(env=symbol_env, current_step=2, for_trade=False)
    trade_date = env._get_step_date(env=symbol_env, current_step=2, for_trade=True)

    assert observed_price == float(close[4])
    assert trade_price == float(close[5])
    assert _require_timestamp(observed_date) == pd.Timestamp(dates[4])
    assert _require_timestamp(trade_date) == pd.Timestamp(dates[5])

    cached_close_values = symbol_env._seat_cached_close_values
    cached_date_values = symbol_env._seat_cached_date_values
    assert isinstance(cached_close_values, np.ndarray)
    assert isinstance(cached_date_values, list)
    cached_close_values[4] = 999.0
    cached_date_values[4] = pd.Timestamp("2099-01-01")
    assert env._get_step_price(env=symbol_env, current_step=2, for_trade=False) == float(close[4])
    assert _require_timestamp(env._get_step_date(env=symbol_env, current_step=2, for_trade=False)) == pd.Timestamp(dates[4])


def test_seat_portfolio_env_steps_observation_t_to_trade_and_state_t_plus_1() -> None:
    close = np.asarray([10.0 + index * 0.1 for index in range(30)], dtype=float)
    df = build_env_market_frame(close=close)
    env = build_single_symbol_env(df)
    _initial_obs, _reset_info = env.reset(
        seed=1,
        options={"fixed_active_symbols": ["000001.SZ"]},
    )
    symbol_env = env._get_or_create_symbol_env("000001.SZ")
    dates = list(pd.to_datetime(df["date"]))

    assert env._current_step == 0
    assert _require_timestamp(
        env._get_step_date(env=symbol_env, current_step=env._current_step, for_trade=False)
    ) == pd.Timestamp(dates[19])

    expected_trade_dates: list[pd.Timestamp] = []
    terminated = False
    first_step_info: dict[str, object] = {}
    first_purchase_date: pd.Timestamp | None = None
    while not terminated:
        expected_trade_dates.append(
            _require_timestamp(
                env._get_step_date(env=symbol_env, current_step=env._current_step, for_trade=True)
            )
        )
        _obs, _reward, terminated, _truncated, info = env.step(np.asarray([4], dtype=int))
        if len(expected_trade_dates) == 1:
            first_step_info = dict(info)
            purchase_lots = env._purchase_dates.get("000001.SZ") or []
            assert purchase_lots
            first_purchase_date = pd.Timestamp(purchase_lots[0][0])
            assert env._current_step == 1
            assert _require_timestamp(
                env._get_step_date(env=symbol_env, current_step=env._current_step, for_trade=False)
            ) == pd.Timestamp(dates[20])

    assert expected_trade_dates == [pd.Timestamp(value) for value in dates[20:30]]
    assert len(set(expected_trade_dates)) == 10
    buy_trades = [
        row
        for row in _as_list(first_step_info.get("trades") or [])
        if isinstance(row, dict) and row.get("action") == "buy" and bool(row.get("executed"))
    ]
    assert len(buy_trades) == 1
    assert _as_float(buy_trades[0].get("price")) == pytest.approx(float(close[20]))
    assert first_purchase_date == pd.Timestamp(dates[20])


def test_seat_portfolio_env_seeded_random_start_is_bounded_and_reproducible() -> None:
    df = build_env_market_frame(close=np.linspace(10.0, 15.7, 58))

    def build(seed: int) -> _SeatPortfolioEnv:
        return build_single_symbol_env(
            df,
            seed=seed,
            episode_start_policy="seeded_random_start_v1",
        )

    env_a = build(202608111)
    env_b = build(202608111)
    env_c = build(202608112)
    options: dict[str, object] = {"fixed_active_symbols": ["000001.SZ"]}

    def collect(env: _SeatPortfolioEnv) -> list[int]:
        starts: list[int] = []
        for index in range(12):
            _obs, info = env.reset(
                seed=17 if index == 0 else None,
                options=options,
            )
            start = _as_int(info.get("episode_start_step"))
            episode_max_steps = _as_int(info.get("episode_max_steps"))
            assert str(info.get("episode_start_policy") or "") == "seeded_random_start_v1"
            assert 0 <= start <= 13
            assert episode_max_steps - start >= 25
            assert env._positions == {"000001.SZ": 0.0}
            starts.append(start)
        return starts

    starts_a = collect(env_a)
    starts_b = collect(env_b)
    starts_c = collect(env_c)

    assert starts_a == starts_b
    assert starts_a != starts_c
    diagnostics = env_a.get_episode_start_sampling_diagnostics()
    assert diagnostics["start_steps"] == starts_a
    assert diagnostics["unique_start_steps"] == sorted(set(starts_a))
    assert diagnostics["seed_derivation"] == "numpy_seed_sequence_run_seed_stream_1_v1"


def test_seat_portfolio_env_default_episode_start_remains_zero() -> None:
    df = build_env_market_frame(close=np.linspace(10.0, 15.7, 58))
    env = build_single_symbol_env(df)

    for index in range(3):
        _obs, info = env.reset(
            seed=17 if index == 0 else None,
            options={"fixed_active_symbols": ["000001.SZ"]},
        )
        assert env._current_step == 0
        assert info["episode_start_policy"] == "fixed_zero_v1"
        assert info["episode_start_step"] == 0

    diagnostics = env.get_episode_start_sampling_diagnostics()
    assert diagnostics["episode_count"] == 3
    assert diagnostics["start_steps"] == [0, 0, 0]
    assert diagnostics["unique_start_steps"] == [0]


def test_episode_static_active_symbol_schedule_digest_is_seed_reproducible() -> None:
    frame = build_env_market_frame(close=np.linspace(10.0, 15.9, 60))
    symbol_map = {
        f"0000{index:02d}.SZ": frame.copy()
        for index in range(1, 11)
    }

    def build(seed: int) -> _SeatPortfolioEnv:
        return _SeatPortfolioEnv(
            symbol_to_df=symbol_map,
            window_size=20,
            initial_balance=50_000.0,
            trader_id="trend_rl_trainer",
            seed=seed,
            seat_symbol_count=8,
            active_symbol_permutation_policy="episode_static_v1",
        )

    env_a = build(42)
    env_b = build(42)
    env_c = build(43)
    for _index in range(6):
        env_a.reset()
        env_b.reset()
        env_c.reset()

    diag_a = env_a.get_episode_start_sampling_diagnostics()
    diag_b = env_b.get_episode_start_sampling_diagnostics()
    diag_c = env_c.get_episode_start_sampling_diagnostics()
    assert diag_a["active_symbol_schedule_digest_sha256"] == diag_b[
        "active_symbol_schedule_digest_sha256"
    ]
    assert diag_a["active_symbol_schedule_digest_sha256"] != diag_c[
        "active_symbol_schedule_digest_sha256"
    ]
    assert diag_a["active_symbol_schedule_count"] == 6
    assert diag_a["active_symbol_schedule_digest_contract_version"] == (
        "episode_index_ordered_symbols_jsonl_sha256_v1"
    )


def test_tradability_market_snapshot_reuses_frame_without_stale_values() -> None:
    import numpy as np

    df = build_env_market_frame(close=np.asarray([10.0 + index for index in range(80)], dtype=float))
    env = build_single_symbol_env(df)
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    symbol_env = env._get_or_create_symbol_env("000001.SZ")
    cache: dict[str, pd.DataFrame] = {}

    def build(*, current_step: int, market_snapshot_cache: dict[str, pd.DataFrame] | None) -> pd.DataFrame:
        return build_tradability_market_snapshot(
            symbol="000001.SZ",
            current_step=current_step,
            for_trade=True,
            window_size=20,
            get_or_create_symbol_env_fn=env._get_or_create_symbol_env,
            get_step_date_fn=env._get_step_date,
            diagnostic_exceptions=(RuntimeError, TypeError, ValueError, KeyError, AttributeError, IndexError),
            market_snapshot_cache=market_snapshot_cache,
        )

    uncached_first = build(current_step=0, market_snapshot_cache=None)
    cached_first = build(current_step=0, market_snapshot_cache=cache)
    pd.testing.assert_frame_equal(uncached_first, cached_first)

    uncached_second = build(current_step=1, market_snapshot_cache=None)
    cached_second = build(current_step=1, market_snapshot_cache=cache)
    assert cached_first is cached_second
    pd.testing.assert_frame_equal(uncached_second, cached_second)
    assert float(cached_second.loc["000001.SZ", "close"]) == float(symbol_env._seat_cached_close_values[21])


def test_tradability_market_facts_match_legacy_snapshot() -> None:
    import numpy as np

    df = build_env_market_frame(close=np.asarray([10.0 + index for index in range(80)], dtype=float))
    env = build_single_symbol_env(df)
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    facts = build_tradability_market_facts(
        symbol="000001.SZ",
        current_step=1,
        for_trade=True,
        window_size=20,
        get_or_create_symbol_env_fn=env._get_or_create_symbol_env,
        get_step_date_fn=env._get_step_date,
        diagnostic_exceptions=(RuntimeError, TypeError, ValueError, KeyError, AttributeError, IndexError),
    )
    snapshot = build_tradability_market_snapshot(
        symbol="000001.SZ",
        current_step=1,
        for_trade=True,
        window_size=20,
        get_or_create_symbol_env_fn=env._get_or_create_symbol_env,
        get_step_date_fn=env._get_step_date,
        diagnostic_exceptions=(RuntimeError, TypeError, ValueError, KeyError, AttributeError, IndexError),
    )

    assert str(facts["symbol"]) == "000001.SZ"
    assert str(facts["bar_date"]) == str(snapshot.loc["000001.SZ", "bar_date"])
    for column in ("open", "high", "low", "close", "volume"):
        assert float(facts[column]) == float(snapshot.loc["000001.SZ", column])


def test_seat_portfolio_env_tradability_facts_keep_dataframe_step_semantics(monkeypatch: pytest.MonkeyPatch) -> None:
    import numpy as np

    df = build_env_market_frame(close=np.linspace(10.0, 12.0, 80))
    facts_env = build_single_symbol_env(df, emit_step_info=True)
    dataframe_env = build_single_symbol_env(df, emit_step_info=True)

    def _legacy_dataframe_facts(*, symbol: str, current_step: int, for_trade: bool) -> pd.DataFrame:
        return build_tradability_market_snapshot(
            symbol=symbol,
            current_step=current_step,
            for_trade=for_trade,
            window_size=20,
            get_or_create_symbol_env_fn=dataframe_env._get_or_create_symbol_env,
            get_step_date_fn=dataframe_env._get_step_date,
            diagnostic_exceptions=(RuntimeError, TypeError, ValueError, KeyError, AttributeError, IndexError),
        )

    monkeypatch.setattr(dataframe_env, "_build_tradability_market_facts", _legacy_dataframe_facts)
    options: dict[str, object] = {"fixed_active_symbols": ["000001.SZ"]}
    facts_obs, _ = facts_env.reset(seed=17, options=options)
    dataframe_obs, _ = dataframe_env.reset(seed=17, options=options)
    np.testing.assert_allclose(facts_obs, dataframe_obs, rtol=0.0, atol=0.0)

    for action in (np.asarray([4], dtype=int), np.asarray([0], dtype=int), np.asarray([2], dtype=int)) * 12:
        facts_obs, facts_reward, facts_done, facts_truncated, facts_info = facts_env.step(action)
        dataframe_obs, dataframe_reward, dataframe_done, dataframe_truncated, dataframe_info = dataframe_env.step(action)
        np.testing.assert_allclose(facts_obs, dataframe_obs, rtol=0.0, atol=0.0)
        assert float(facts_reward) == float(dataframe_reward)
        assert bool(facts_done) is bool(dataframe_done)
        assert bool(facts_truncated) is bool(dataframe_truncated)
        assert facts_info == dataframe_info
        if facts_done or facts_truncated:
            break


def test_seat_portfolio_env_symbol_block_keeps_legacy_market_state_boundary() -> None:
    import numpy as np

    from strategies.ai_traders.trader_stable_observation import build_symbol_market_observation_view

    dates = pd.date_range("2025-01-01", periods=80, freq="D")
    close = np.linspace(10.0, 12.0, len(dates))
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close + 0.2,
            "low": close - 0.2,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.linspace(-0.1, 0.1, len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close + 1.0,
            "middleband": close,
            "lowerband": close - 1.0,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
            "sector_pct_change": np.linspace(-0.02, 0.02, len(dates)),
            "sector_turnover_rate": np.full(len(dates), 1.2),
            "sector_count": np.full(len(dates), 3.0),
            "industry_net_amount": np.full(len(dates), 1.0e8),
            "concept_net_amount": np.full(len(dates), 8.0e7),
            "industry_flow_balance_ratio": np.full(len(dates), 0.1),
            "concept_flow_balance_ratio": np.full(len(dates), 0.08),
            "industry_net_amount_per_company": np.full(len(dates), 2.0e6),
            "sector_heat_strength": np.full(len(dates), 0.5),
            "sector_heat_persistence": np.full(len(dates), 0.4),
            "sector_breadth_ratio": np.full(len(dates), 0.6),
            "sector_concentration_hhi": np.full(len(dates), 0.2),
            "cyq_winner_rate": np.full(len(dates), 0.55),
            "cyq_cost_50pct": np.full(len(dates), 10.5),
            "cyq_cost_band_width": np.full(len(dates), 1.1),
            "cyq_price_to_cost50": np.full(len(dates), 0.03),
            "market_env_prob_high_volatility": np.full(len(dates), 0.05),
            "market_env_prob_low_volatility": np.full(len(dates), 0.15),
            "market_env_prob_trend_up": np.full(len(dates), 0.55),
            "market_env_prob_trend_down": np.full(len(dates), 0.05),
            "market_env_prob_neutral": np.full(len(dates), 0.20),
            "market_env_probability_top1": np.full(len(dates), 0.55),
            "market_env_probability_top2_margin": np.full(len(dates), 0.35),
            "market_env_probability_entropy": np.full(len(dates), 0.72),
            "market_env_probability_missing_flag": np.zeros(len(dates)),
            "market_env_trend_axis_score_candidate": np.full(len(dates), 1.0),
            "market_env_volatility_axis_score_candidate": np.full(len(dates), -1.0),
            "market_env_location_axis_score_candidate": np.full(len(dates), 0.2),
            "market_env_transition_axis_score_candidate": np.zeros(len(dates)),
            "market_env_confidence_stability_axis_score_candidate": np.full(len(dates), 0.8),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.6, "buy_step_ratio": 0.2},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    symbol_env = env._get_or_create_symbol_env("000001.SZ")

    helper_view = build_symbol_market_observation_view(
        data=df,
        current_step=0,
        window_size=20,
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        state_standardization_mode="window",
    )
    block = env._build_symbol_block(
        symbol="000001.SZ",
        env=symbol_env,
        current_step=0,
        cash=float(env._initial_balance),
        total_portfolio_value=float(env._initial_balance),
    )
    helper_market_state = np.asarray(helper_view["market_state"], dtype=np.float32)

    np.testing.assert_allclose(
        block[: len(helper_market_state)],
        helper_market_state,
        rtol=1e-6,
        atol=1e-6,
    )
    runtime_meta = rl_runtime._extract_runtime_risk_meta_from_env(symbol_env)
    assert runtime_meta["max_position_size"] == 0.6
    assert runtime_meta["buy_step_ratio"] == 0.2


def test_symbol_market_observation_view_matches_legacy_probe_and_missing_columns() -> None:
    import numpy as np

    from strategies.ai_traders.trader_stable_observation import (
        D1_MARKET_ENV_PROBE_FEATURE_NAMES,
        D1_STOCK_BEHAVIOR_FEATURE_NAMES,
        build_symbol_market_observation_view,
    )

    dates = pd.date_range("2025-01-01", periods=80, freq="D")
    close = np.linspace(10.0, 11.0, len(dates))
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close + 0.1,
            "low": close - 0.1,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.linspace(-0.05, 0.05, len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close + 1.0,
            "middleband": close,
            "lowerband": close - 1.0,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )
    if D1_MARKET_ENV_PROBE_FEATURE_NAMES:
        df[D1_MARKET_ENV_PROBE_FEATURE_NAMES[0]] = np.linspace(0.0, 1.0, len(dates))
    if D1_STOCK_BEHAVIOR_FEATURE_NAMES:
        df[D1_STOCK_BEHAVIOR_FEATURE_NAMES[0]] = np.linspace(-1.0, 1.0, len(dates))

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_market_env_probe_features=True,
        enable_stock_behavior_features=True,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    symbol_env = env._get_or_create_symbol_env("000001.SZ")

    helper_view = build_symbol_market_observation_view(
        data=df,
        current_step=3,
        window_size=20,
        enable_market_env_probe_features=True,
        enable_stock_behavior_features=True,
        state_standardization_mode="window",
    )
    block = env._build_symbol_block(
        symbol="000001.SZ",
        env=symbol_env,
        current_step=3,
        cash=float(env._initial_balance),
        total_portfolio_value=float(env._initial_balance),
    )
    helper_market_state = np.asarray(helper_view["market_state"], dtype=np.float32)

    np.testing.assert_allclose(
        block[: len(helper_market_state)],
        helper_market_state,
        rtol=1e-6,
        atol=1e-6,
    )
    assert len(helper_view["feature_names"]) == len(helper_market_state)


def test_seat_portfolio_build_state_uses_seat_native_market_state_full_vector() -> None:
    import numpy as np

    from strategies.ai_traders.trader_stable_observation import build_symbol_market_observation_view

    dates = pd.date_range("2025-01-01", periods=80, freq="D")
    close = np.linspace(10.0, 12.0, len(dates))
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close + 0.2,
            "low": close - 0.2,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.linspace(-0.1, 0.1, len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close + 1.0,
            "middleband": close,
            "lowerband": close - 1.0,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
            "sector_pct_change": np.linspace(-0.02, 0.02, len(dates)),
            "sector_turnover_rate": np.full(len(dates), 1.2),
            "sector_count": np.full(len(dates), 3.0),
            "industry_net_amount": np.full(len(dates), 1.0e8),
            "concept_net_amount": np.full(len(dates), 8.0e7),
            "industry_flow_balance_ratio": np.full(len(dates), 0.1),
            "concept_flow_balance_ratio": np.full(len(dates), 0.08),
            "industry_net_amount_per_company": np.full(len(dates), 2.0e6),
            "sector_heat_strength": np.full(len(dates), 0.5),
            "sector_heat_persistence": np.full(len(dates), 0.4),
            "sector_breadth_ratio": np.full(len(dates), 0.6),
            "sector_concentration_hhi": np.full(len(dates), 0.2),
            "cyq_winner_rate": np.full(len(dates), 0.55),
            "cyq_cost_50pct": np.full(len(dates), 10.5),
            "cyq_cost_band_width": np.full(len(dates), 1.1),
            "cyq_price_to_cost50": np.full(len(dates), 0.03),
            "market_env_prob_high_volatility": np.full(len(dates), 0.05),
            "market_env_prob_low_volatility": np.full(len(dates), 0.15),
            "market_env_prob_trend_up": np.full(len(dates), 0.55),
            "market_env_prob_trend_down": np.full(len(dates), 0.05),
            "market_env_prob_neutral": np.full(len(dates), 0.20),
            "market_env_probability_top1": np.full(len(dates), 0.55),
            "market_env_probability_top2_margin": np.full(len(dates), 0.35),
            "market_env_probability_entropy": np.full(len(dates), 0.72),
            "market_env_probability_missing_flag": np.zeros(len(dates)),
            "market_env_trend_axis_score_candidate": np.full(len(dates), 1.0),
            "market_env_volatility_axis_score_candidate": np.full(len(dates), -1.0),
            "market_env_location_axis_score_candidate": np.full(len(dates), 0.2),
            "market_env_transition_axis_score_candidate": np.zeros(len(dates)),
            "market_env_confidence_stability_axis_score_candidate": np.full(len(dates), 0.8),
        }
    )

    helper_env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.6, "buy_step_ratio": 0.2},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
    )
    helper_env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    helper_obs = helper_env._build_state()
    helper_view = build_symbol_market_observation_view(
        data=df,
        current_step=0,
        window_size=20,
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        state_standardization_mode="window",
    )
    helper_market_state = np.asarray(helper_view["market_state"], dtype=np.float32)

    observation_shape = helper_env.observation_space.shape
    assert observation_shape is not None
    assert helper_obs.shape == tuple(observation_shape)
    np.testing.assert_allclose(helper_obs[: len(helper_market_state)], helper_market_state, rtol=1e-6, atol=1e-6)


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
    env._clear_runtime_observation_caches()

    sellable_counter = {"count": 0}
    original_get_sellable_shares = env._get_sellable_shares

    def _wrapped_get_sellable_shares(*args, **kwargs):
        sellable_counter["count"] += 1
        return original_get_sellable_shares(*args, **kwargs)

    monkeypatch.setattr(env, "_get_sellable_shares", _wrapped_get_sellable_shares)

    env._build_state()

    assert sellable_counter["count"] == 1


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
    assert tuple(_require_multi_discrete(env.action_space).nvec.tolist()) == (5, 5)
    assert _as_list(info.get("symbols") or []) == ["000001.SZ", "000002.SZ"]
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
    assert tuple(_require_multi_discrete(env.action_space).nvec.tolist()) == (6, 6)
    assert _as_list(info.get("symbols") or []) == ["000001.SZ", "000002.SZ"]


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
    assert _as_list(info.get("symbols") or []) == ["000001.SZ", "000002.SZ"]

    _obs2, _reward, _terminated, _truncated, step_info = env.step(np.asarray([4, 4], dtype=int))
    trades = [t for t in _as_list(step_info.get("trades") or []) if isinstance(t, dict) and str(t.get("action") or "") == "buy" and bool(t.get("executed"))]
    assert len(trades) == 2
    values = sorted(float(t.get("value") or 0.0) for t in trades)
    assert abs(_as_float(step_info.get("buy_allocation_scale") or 0.0) - 0.625) < 1e-6
    assert abs(values[0] - 4000.0) < 1e-6
    assert abs(values[1] - 5000.0) < 1e-6
    assert all(
        float(t.get("requested_buy_shares") or 0.0) == pytest.approx(800.0)
        for t in trades
    )
    buy_summary = step_info.get("buy_execution_summary") if isinstance(step_info, dict) else {}
    assert isinstance(buy_summary, dict)
    assert int(buy_summary.get("buy_request_count") or 0) == 2
    assert int(buy_summary.get("buy_trade_count") or 0) == 2
    assert int(buy_summary.get("buy_partial_fill_count") or 0) == 2
    assert int(buy_summary.get("buy_zero_fill_count") or 0) == 0
    assert int(buy_summary.get("buy_lot_size_adjusted_count") or 0) == 1
    assert int(buy_summary.get("buy_lot_size_blocked_count") or 0) == 0
    assert abs(float(buy_summary.get("requested_value_total") or 0.0) - 16000.0) < 1e-6
    assert abs(float(buy_summary.get("executed_value_total") or 0.0) - 9000.0) < 1e-6
    assert abs(float(buy_summary.get("fill_ratio_total") or 0.0) - 0.5625) < 1e-6


def test_seat_portfolio_env_tracks_avg_cost_and_stop_loss_pressure() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.asarray([10.0] * 21 + [9.49] * (len(dates) - 21), dtype=float)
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
    trades1 = [t for t in _as_list(info1.get("trades") or []) if isinstance(t, dict) and bool(t.get("executed"))]
    assert trades1
    buy_fee = sum(_as_float(trade.get("transaction_fee") or 0.0) for trade in trades1)
    bought_shares = sum(_as_float(trade.get("shares") or 0.0) for trade in trades1)
    expected_avg_cost = float(10.0 + buy_fee / bought_shares)
    assert float(env._avg_costs.get("000001.SZ") or 0.0) == pytest.approx(expected_avg_cost)

    _obs2, reward2, _terminated2, _truncated2, info2 = env.step(np.asarray([4], dtype=int))
    risk_pressure = _as_dict(info2.get("risk_pressure_summary") or {})
    runtime_state = _as_dict(info2.get("risk_manager_runtime_state") or {})
    per_symbol = _as_dict(risk_pressure.get("per_symbol") or {})
    row = _as_dict(per_symbol.get("000001.SZ") or {})
    assert bool(runtime_state.get("has_error")) is False
    assert str(row.get("signal") or "") == "stop_loss"
    assert _as_float(row.get("avg_cost") or 0.0) == pytest.approx(expected_avg_cost)
    assert str(row.get("response_quality") or "") == "adding_risk"
    assert _as_float(info2.get("risk_pressure_reward_adjustment") or 0.0) < 0.0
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
    assert float(slot_context[5] or 0.0) > 0.0
    assert float(slot_context[6] or 0.0) == 0.0


def test_seat_portfolio_env_formal_risk_pressure_uses_trading_policy_stop_loss_threshold() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.asarray([10.0] * 21 + [9.49] * (len(dates) - 21), dtype=float)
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
        risk_pressure_semantics="formal_trading_policy_v1",
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    env.step(np.asarray([4], dtype=int))
    _obs2, _reward2, _terminated2, _truncated2, info2 = env.step(np.asarray([4], dtype=int))
    risk_pressure = _as_dict(info2.get("risk_pressure_summary") if isinstance(info2, dict) else {})
    per_symbol = _as_dict(risk_pressure.get("per_symbol"))
    row = _as_dict(per_symbol.get("000001.SZ"))
    formal_stop_loss = _as_dict(row.get("formal_stop_loss"))
    assert str(risk_pressure.get("risk_pressure_semantics") or "") == "formal_trading_policy_v1"
    assert str(row.get("signal") or "") == "stop_loss"
    assert str(formal_stop_loss.get("severity") or "") == "mild"


def test_seat_portfolio_env_legacy_risk_pressure_alias_is_rejected() -> None:
    import numpy as np

    close = np.asarray([10.0] * 60, dtype=float)
    with pytest.raises(ValueError, match="retired risk_pressure_semantics"):
        _SeatPortfolioEnv(
            symbol_to_df={"000001.SZ": build_env_market_frame(close=close)},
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
            risk_pressure_semantics="risk_manager_fixed_threshold_v1",
        )


def test_seat_portfolio_env_default_risk_pressure_semantics_is_formal() -> None:
    import numpy as np

    close = np.asarray([10.0] * 21 + [9.49] * 39, dtype=float)
    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": build_env_market_frame(close=close)},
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
    _obs2, _reward2, _terminated2, _truncated2, info2 = env.step(np.asarray([4], dtype=int))

    risk_pressure = _as_dict(info2.get("risk_pressure_summary") if isinstance(info2, dict) else {})
    per_symbol = _as_dict(risk_pressure.get("per_symbol"))
    row = _as_dict(per_symbol.get("000001.SZ"))
    assert str(risk_pressure.get("risk_pressure_semantics") or "") == "formal_trading_policy_v1"
    assert str(row.get("signal") or "") == "stop_loss"


def test_seat_portfolio_env_forwards_training_policy_snapshot_to_stop_loss(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[dict[str, object]] = []

    def _fake_stop_loss(**kwargs: object) -> dict[str, object]:
        captured.append(dict(kwargs))
        return {"signal": "hold", "reason": "test"}

    monkeypatch.setattr(seat_env_mod, "_evaluate_trading_policy_stop_loss_signal", _fake_stop_loss)
    policy_snapshot = {"schema_version": 1, "policy_version": "test_policy_v1"}
    env = build_single_symbol_env(
        build_env_market_frame(close=[10.0] * 60),
        policy_config_override=policy_snapshot,
    )
    symbol_env = env._get_or_create_symbol_env("000001.SZ")

    signal = env._resolve_risk_signal(
        symbol="000001.SZ",
        env=symbol_env,
        current_step=0,
        for_trade=True,
        avg_cost=10.0,
        current_price=9.5,
    )

    assert str(signal.get("signal") or "") == "hold"
    assert len(captured) == 1
    assert captured[0].get("policy_config_override") == policy_snapshot


def test_seat_portfolio_env_forwards_training_policy_snapshot_to_risk_pressure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[dict[str, object]] = []

    def _fake_stop_loss(**kwargs: object) -> dict[str, object]:
        captured.append(dict(kwargs))
        return {"signal": "hold", "reason": "test"}

    monkeypatch.setattr(seat_env_mod, "_evaluate_trading_policy_stop_loss_signal", _fake_stop_loss)
    policy_snapshot = {"schema_version": 1, "policy_version": "test_policy_v1"}
    env = build_single_symbol_env(
        build_env_market_frame(close=[10.0] * 60),
        policy_config_override=policy_snapshot,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._positions["000001.SZ"] = 100.0
    env._avg_costs["000001.SZ"] = 10.0

    summary, _reward_adjustment = env._build_risk_pressure_summary(
        slot_action_plans=[{"slot_action_kind": "hold", "current_position_ratio": 0.1}]
    )

    stop_loss_count = summary.get("stop_loss_count")
    assert isinstance(stop_loss_count, int)
    assert stop_loss_count == 0
    assert len(captured) == 1
    assert captured[0].get("policy_config_override") == policy_snapshot


def test_seat_portfolio_env_reuses_trade_step_stop_loss_for_risk_pressure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[dict[str, object]] = []

    def _fake_stop_loss(**kwargs: object) -> dict[str, object]:
        captured.append(dict(kwargs))
        return {"signal": "stop_loss", "sell_fraction": 0.5, "reason": "test"}

    monkeypatch.setattr(seat_env_mod, "_evaluate_trading_policy_stop_loss_signal", _fake_stop_loss)
    env = build_single_symbol_env(
        build_env_market_frame(close=[10.0] * 60),
        policy_config_override={"schema_version": 1, "policy_version": "test_policy_v1"},
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._positions["000001.SZ"] = 100.0
    env._avg_costs["000001.SZ"] = 10.0
    symbol_env = env._get_or_create_symbol_env("000001.SZ")
    current_price = env._get_step_price(env=symbol_env, current_step=0, for_trade=True)

    first = env._resolve_risk_signal(
        symbol="000001.SZ",
        env=symbol_env,
        current_step=0,
        for_trade=True,
        avg_cost=10.0,
        current_price=current_price,
    )
    summary, _reward_adjustment = env._build_risk_pressure_summary(
        slot_action_plans=[{"slot_action_kind": "hold", "current_position_ratio": 0.1}]
    )

    assert str(first.get("signal") or "") == "stop_loss"
    assert _as_int(summary.get("stop_loss_count") or 0) == 1
    assert len(captured) == 1

    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._resolve_risk_signal(
        symbol="000001.SZ",
        env=symbol_env,
        current_step=0,
        for_trade=True,
        avg_cost=10.0,
        current_price=current_price,
    )
    assert len(captured) == 2


def test_seat_portfolio_env_reuses_static_tradability_result_across_episodes(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[dict[str, object]] = []

    def _fake_check_tradability(**kwargs: object) -> dict[str, object]:
        captured.append(dict(kwargs))
        return {
            "is_tradable": True,
            "reasons": ["ready"],
            "details": {"source": "fake"},
        }

    monkeypatch.setattr(seat_env_mod, "_helper_check_symbol_tradability", _fake_check_tradability)
    env = build_single_symbol_env(build_env_market_frame(close=[10.0] * 60))
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    current_date = pd.Timestamp("2025-01-21")

    first = env._check_symbol_tradability(
        symbol="000001.SZ",
        side="buy",
        current_step=0,
        current_date=current_date,
        for_trade=True,
    )
    first["details"] = {"source": "mutated"}
    second = env._check_symbol_tradability(
        symbol="000001.SZ",
        side="buy",
        current_step=0,
        current_date=current_date,
        for_trade=True,
    )

    assert len(captured) == 1
    assert _as_dict(second.get("details")) == {"source": "fake"}

    env.reset(seed=2, options={"fixed_active_symbols": ["000001.SZ"]})
    env._check_symbol_tradability(
        symbol="000001.SZ",
        side="buy",
        current_step=0,
        current_date=current_date,
        for_trade=True,
    )
    assert len(captured) == 1


def test_seat_portfolio_env_formal_semantics_suppresses_legacy_take_profit_pressure() -> None:
    import numpy as np

    close = np.full(60, 12.0, dtype=float)
    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": build_env_market_frame(close=close)},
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
        risk_pressure_semantics="formal_trading_policy_v1",
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env.apply_live_runtime_state(
        balance_cash=8_800.0,
        positions={"000001.SZ": 100.0},
        avg_costs={"000001.SZ": 10.0},
        purchase_dates={"000001.SZ": [(pd.Timestamp("2025-01-01"), 100.0)]},
        current_step=0,
    )

    symbol_views = env._collect_state_symbol_views(current_step=int(env._current_step), for_trade=False)
    view = dict(symbol_views[0])
    assert _as_float(view.get("pnl_ratio") or 0.0) > 0.0
    assert str(view.get("signal") or "") == "hold"
    assert _as_float(view.get("take_profit_progress_ratio") or 0.0) == 0.0


def test_seat_portfolio_env_sell_priority_uses_formal_stop_loss_semantics() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close_stop = np.full(len(dates), 9.49)
    close_hold = np.full(len(dates), 9.60)

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": build_env_market_frame(symbol="000001.SZ", close=close_stop),
            "000002.SZ": build_env_market_frame(symbol="000002.SZ", close=close_hold),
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
        risk_pressure_semantics="formal_trading_policy_v1",
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    env._positions = {"000001.SZ": 100.0, "000002.SZ": 100.0}
    env._avg_costs = {"000001.SZ": 10.0, "000002.SZ": 10.0}
    env._purchase_dates = {
        "000001.SZ": [(pd.Timestamp("2025-01-01"), 100.0)],
        "000002.SZ": [(pd.Timestamp("2025-01-01"), 100.0)],
    }

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([0, 0], dtype=int))

    summary = _as_dict(info.get("sell_priority_summary") if isinstance(info, dict) else {})
    sell_trades = [
        t
        for t in _as_list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "sell" and bool(t.get("executed"))
    ]
    assert str(sell_trades[0].get("symbol") or "") == "000001.SZ"
    assert str(sell_trades[0].get("sell_priority_signal") or "") == "stop_loss"
    assert _as_list(summary.get("ordered_signals") or [])[:2] == ["stop_loss", "hold"]


def test_seat_portfolio_env_formal_stop_loss_uses_market_env_multiplier() -> None:
    import numpy as np

    close = np.full(60, 9.49)
    df = build_env_market_frame(symbol="000001.SZ", close=close)
    df["market_env_prob_high_volatility"] = 0.05
    df["market_env_prob_low_volatility"] = 0.80
    df["market_env_prob_trend_up"] = 0.05
    df["market_env_prob_trend_down"] = 0.05
    df["market_env_prob_neutral"] = 0.05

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
        risk_pressure_semantics="formal_trading_policy_v1",
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._positions = {"000001.SZ": 100.0}
    env._avg_costs = {"000001.SZ": 10.0}

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([4], dtype=int))

    risk_pressure = _as_dict(info.get("risk_pressure_summary") if isinstance(info, dict) else {})
    per_symbol = _as_dict(risk_pressure.get("per_symbol"))
    row = _as_dict(per_symbol.get("000001.SZ"))
    formal_stop_loss = _as_dict(row.get("formal_stop_loss"))
    assert str(row.get("signal") or "") == "hold"
    assert str(formal_stop_loss.get("market_env") or "") == "low_volatility"
    assert _as_float(formal_stop_loss.get("threshold_multiplier") or 0.0) == 1.1
    assert str(formal_stop_loss.get("reason") or "") == "below_threshold"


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


def test_seat_portfolio_env_runtime_risk_meta_preserves_override_and_error_trace() -> None:
    import numpy as np

    class _FailingRiskManager:
        def __init__(self) -> None:
            self.call_count = 0

        def get_trader_risk_params(self, _trader_id: str) -> dict:
            self.call_count += 1
            if self.call_count == 1:
                return {
                    "max_position_size": 0.8,
                    "buy_step_ratio": 0.1,
                    "stop_loss_threshold": 0.06,
                    "take_profit_threshold": 0.15,
                }
            raise RuntimeError("risk_params_unavailable")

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
        risk_params_override={"max_position_size": 0.37, "buy_step_ratio": 0.23},
        risk_manager=_FailingRiskManager(),
        disable_dynamic_risk_scaling=False,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    symbol_env = env._get_or_create_symbol_env("000001.SZ")
    assert "stop_loss_threshold" not in symbol_env.risk_params
    assert "take_profit_threshold" not in symbol_env.risk_params
    runtime_meta = rl_runtime._extract_runtime_risk_meta_from_env(symbol_env)
    assert runtime_meta["max_position_size"] == 0.37
    assert runtime_meta["buy_step_ratio"] == 0.23
    assert runtime_meta["runtime_state_status"] == "error"
    assert "risk_params_unavailable" in str(runtime_meta["runtime_state_error"])
    assert "missing_required_risk_thresholds" in str(runtime_meta["runtime_state_error"])

    summary = env._build_runtime_risk_manager_state_summary()
    assert bool(summary["has_error"]) is True
    per_symbol = _as_dict(summary["per_symbol"])
    symbol_summary = _as_dict(per_symbol["000001.SZ"])
    assert symbol_summary.get("status") == "error"
    assert "risk_params_unavailable" in str(symbol_summary.get("error") or "")


def test_seat_portfolio_env_runtime_risk_meta_fails_closed_when_thresholds_missing() -> None:
    import numpy as np

    class _MissingThresholdRiskManager:
        def get_trader_risk_params(self, _trader_id: str) -> dict:
            return {"max_position_size": 0.8}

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
        risk_manager=_MissingThresholdRiskManager(),
        disable_dynamic_risk_scaling=False,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    symbol_env = env._get_or_create_symbol_env("000001.SZ")
    runtime_meta = rl_runtime._extract_runtime_risk_meta_from_env(symbol_env)
    assert runtime_meta["runtime_state_status"] == "error"
    assert "missing_required_risk_thresholds" in str(runtime_meta["runtime_state_error"])

    summary = env._build_runtime_risk_manager_state_summary()
    assert bool(summary["has_error"]) is True
    per_symbol = _as_dict(summary["per_symbol"])
    symbol_summary = _as_dict(per_symbol["000001.SZ"])
    assert symbol_summary.get("status") == "error"
    assert "missing_required_risk_thresholds" in str(symbol_summary.get("error") or "")


def test_seat_portfolio_env_continuous_target_ratio_uses_runtime_max_position_size() -> None:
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
        action_space_family="continuous_target_position",
        risk_params_override={"max_position_size": 0.37, "buy_step_ratio": 0.23},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([0.6], dtype=np.float32))
    raw_ratios = _as_list(info.get("slot_target_position_ratio_raws") or [])
    target_ratios = _as_list(info.get("slot_target_position_ratios") or [])
    assert len(raw_ratios) == 1
    assert len(target_ratios) == 1
    assert abs(_as_float(raw_ratios[0]) - 0.6) < 1e-6
    assert abs(_as_float(target_ratios[0]) - (0.37 * 0.6)) < 1e-6


def test_learning_fields_shadow_intended_target_uses_runtime_risk_metadata(tmp_path) -> None:
    import numpy as np

    class _TargetBucketModel:
        def predict(self, _obs, deterministic: bool = True):
            return np.asarray([2], dtype=int), None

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
    out_path = tmp_path / "learning_fields_shadow.json"

    summary = rl_runtime._build_learning_fields_shadow_artifact(
        model=cast(BaseAlgorithm, _TargetBucketModel()),
        symbol_to_df={"000001.SZ": df},
        trader_type="stable",
        run_id="risk-meta-test",
        as_of_date="2025-03-01",
        manifest_path=tmp_path / "manifest.json",
        out_path=out_path,
        artifact_id="artifact-risk-meta-test",
        initial_balance=10_000.0,
        window_size=20,
        risk_params_override={"max_position_size": 0.37, "buy_step_ratio": 0.23},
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
        ready_for_learned_fields=True,
        blocked_reasons=[],
        env_family="seat_portfolio_v1",
        seat_symbol_count=1,
        action_space_family="bucketed_target_position",
        seat_target_position_buckets=[0.0, 0.5, 1.0],
    )

    payload = json.loads(out_path.read_text(encoding="utf-8"))
    row = payload["symbols"]["000001.SZ"]
    assert summary["status"] == "success"
    assert row["target_bucket_id"] == 2
    assert row["target_bucket_ratio"] == 1.0
    assert abs(float(row["local_intended_target_position_before_position_sizing"]) - 0.37) < 1e-6
    assert row["max_position_size"] == 0.37
    assert row["buy_step_ratio"] == 0.23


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
    close = np.asarray([10.0] * 21 + [8.0] * (len(dates) - 21), dtype=float)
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
    assert _as_float(info2.get("risk_pressure_reward_adjustment") or 0.0) > 0.0
    assert float(reward2) > -1.0


def test_seat_portfolio_env_formal_stop_loss_prioritizes_before_rebalance() -> None:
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
        risk_pressure_semantics="formal_trading_policy_v1",
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    env._positions = {"000001.SZ": 100.0, "000002.SZ": 100.0}
    env._avg_costs = {"000001.SZ": 10.0, "000002.SZ": 10.0}
    env._purchase_dates = {
        "000001.SZ": [(pd.Timestamp("2025-01-01"), 100.0)],
        "000002.SZ": [(pd.Timestamp("2025-01-01"), 100.0)],
    }

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([0, 0], dtype=int))
    sell_trades = [t for t in _as_list(info.get("trades") or []) if isinstance(t, dict) and str(t.get("action") or "") == "sell" and bool(t.get("executed"))]
    assert len(sell_trades) == 2
    assert str(sell_trades[0].get("symbol") or "") == "000001.SZ"
    assert str(sell_trades[0].get("sell_priority_signal") or "") == "stop_loss"
    summary = _as_dict(info.get("sell_priority_summary") or {})
    assert _as_list(summary.get("ordered_symbols") or [])[:2] == ["000001.SZ", "000002.SZ"]
    assert _as_list(summary.get("ordered_signals") or [])[:2] == ["stop_loss", "hold"]
    risk_pressure = _as_dict(info.get("risk_pressure_summary") or {})
    assert str(risk_pressure.get("risk_pressure_semantics") or "") == "formal_trading_policy_v1"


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
    by_signal = _as_dict(summary.get("by_signal"))
    assert _as_int(by_signal.get("stop_loss") or 0) == 1
    assert _as_int(by_signal.get("take_profit") or 0) == 0
    assert _as_int(by_signal.get("rebalance") or 0) == 1
    assert float(summary.get("stop_loss_realized_pnl_ratio_mean") or 0.0) < 0.0
    assert summary.get("take_profit_realized_pnl_ratio_mean") is None
    assert float(summary.get("rebalance_realized_pnl_ratio_mean") or 0.0) > 0.0

    episode_metrics = info.get("episode_metrics") if isinstance(info, dict) else {}
    assert isinstance(episode_metrics, dict)
    assert int(episode_metrics.get("sell_trade_count") or 0) == 2
    assert int(episode_metrics.get("sell_stop_loss_count") or 0) == 1
    assert int(episode_metrics.get("sell_take_profit_count") or 0) == 0
    assert int(episode_metrics.get("sell_rebalance_count") or 0) == 1
    assert float(episode_metrics.get("sell_stop_loss_realized_pnl_ratio_mean") or 0.0) < 0.0
    assert episode_metrics.get("sell_take_profit_realized_pnl_ratio_mean") is None
    assert float(episode_metrics.get("sell_rebalance_realized_pnl_ratio_mean") or 0.0) > 0.0
    assert float(episode_metrics.get("avg_holding_period") or 0.0) > 0.0
    assert int(episode_metrics.get("position_holding_days_sample_count") or 0) >= 2
    assert "daily_profitability_after_fee_path" not in episode_metrics
    risk_response = _as_dict(info.get("risk_response_summary") if isinstance(info, dict) else {})
    by_signal_response = _as_dict(risk_response.get("by_signal"))
    stop_loss_response = _as_dict(by_signal_response.get("stop_loss"))
    assert _as_int(stop_loss_response.get("seen_count") or 0) == 1
    assert _as_int(stop_loss_response.get("de_risking_count") or 0) == 1
    episode_risk_response = _as_dict(episode_metrics.get("risk_response_summary"))
    episode_by_signal_response = _as_dict(episode_risk_response.get("by_signal"))
    episode_stop_loss_response = _as_dict(episode_by_signal_response.get("stop_loss"))
    episode_take_profit_response = _as_dict(episode_by_signal_response.get("take_profit"))
    assert _as_int(episode_stop_loss_response.get("seen_count") or 0) == 1
    assert _as_int(episode_take_profit_response.get("seen_count") or 0) == 0


def test_seat_portfolio_env_preserves_and_penalizes_adding_risk_under_formal_stop_loss_pressure() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.asarray([10.0] * 21 + [8.0] * (len(dates) - 21), dtype=float)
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
    _obs2, _reward2, _terminated2, _truncated2, info2 = env.step(np.asarray([4], dtype=int))
    buy_attempts = [
        trade
        for trade in _as_list(info2.get("trades") or [])
        if isinstance(trade, dict) and str(trade.get("action") or "") == "buy"
    ]
    sell_trades = [
        trade
        for trade in _as_list(info2.get("trades") or [])
        if isinstance(trade, dict) and str(trade.get("action") or "") == "sell" and bool(trade.get("executed"))
    ]
    risk_response = info2.get("risk_response_summary") if isinstance(info2, dict) else {}
    by_signal = risk_response.get("by_signal") if isinstance(risk_response, dict) else {}
    stop_loss_summary = by_signal.get("stop_loss") if isinstance(by_signal, dict) else {}
    risk_pressure = _as_dict(info2.get("risk_pressure_summary"))
    symbol_pressure = _as_dict(_as_dict(risk_pressure.get("per_symbol")).get("000001.SZ"))
    assert int((stop_loss_summary or {}).get("seen_count") or 0) == 1
    assert int((stop_loss_summary or {}).get("de_risking_count") or 0) == 0
    assert int((stop_loss_summary or {}).get("adding_risk_count") or 0) == 1
    assert _as_float(symbol_pressure.get("target_position_ratio")) > _as_float(
        symbol_pressure.get("current_position_ratio")
    )
    assert len(buy_attempts) == 1
    assert sell_trades == []
    assert _as_float(info2.get("risk_pressure_reward_adjustment") or 0.0) < 0.0


def test_seat_portfolio_env_keeps_buy_action_without_formal_stop_loss_pressure() -> None:
    import numpy as np

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": build_env_market_frame(close=np.full(60, 10.0))},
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
    env._purchase_dates = {"000001.SZ": [(pd.Timestamp("2024-12-20"), 100.0)]}
    env._balance = 9_000.0

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([4], dtype=int))

    buy_trades = [
        trade
        for trade in _as_list(info.get("trades") or [])
        if isinstance(trade, dict) and str(trade.get("action") or "") == "buy" and bool(trade.get("executed"))
    ]
    assert len(buy_trades) == 1
    risk_response = _as_dict(info.get("risk_response_summary"))
    stop_loss_summary = _as_dict(_as_dict(risk_response.get("by_signal")).get("stop_loss"))
    assert _as_int(stop_loss_summary.get("seen_count") or 0) == 0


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
    assert int(episode_metrics.get("buy_lot_size_adjusted_count") or 0) == 1
    assert int(episode_metrics.get("buy_lot_size_blocked_count") or 0) == 0
    assert abs(float(episode_metrics.get("buy_requested_value_total") or 0.0) - 16000.0) < 1e-6
    assert abs(float(episode_metrics.get("buy_executed_value_total") or 0.0) - 9000.0) < 1e-6
    assert abs(float(episode_metrics.get("buy_fill_ratio_total") or 0.0) - 0.5625) < 1e-6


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
    assert _as_list(info.get("slot_target_bucket_ids") or []) == [0, 4]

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

    action_shape = _require_box(env.action_space).shape
    assert action_shape is not None
    assert tuple(action_shape) == (2,)
    assert str(reset_info.get("action_space_family") or "") == "continuous_target_position"

    _obs, _reward, terminated, _truncated, info = env.step(np.asarray([0.5, 1.0], dtype=np.float32))
    assert terminated is True
    assert str(info.get("action_space_family") or "") == "continuous_target_position"
    assert _as_list(info.get("slot_target_bucket_ids") or []) == []
    assert "bucket_action_summary" not in info
    raw_ratios = _as_list(info.get("slot_target_position_ratio_raws") or [])
    target_ratios = _as_list(info.get("slot_target_position_ratios") or [])
    assert len(raw_ratios) == 2
    assert len(target_ratios) == 2
    assert abs(_as_float(raw_ratios[0]) - 0.5) < 1e-6
    assert abs(_as_float(raw_ratios[1]) - 1.0) < 1e-6
    assert abs(_as_float(target_ratios[0]) - 0.4) < 1e-6
    assert abs(_as_float(target_ratios[1]) - 0.8) < 1e-6

    episode_metrics = info.get("episode_metrics") if isinstance(info, dict) else {}
    assert isinstance(episode_metrics, dict)
    assert "bucket_action_summary" not in episode_metrics


def test_seat_portfolio_env_continuous_buy_blocks_sub_lot_request() -> None:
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
        invalid_action_penalty=0.001,
        trader_id="explorer_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        action_space_family="continuous_target_position",
        risk_params_override={"max_position_size": 0.2},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([0.1], dtype=np.float32))
    buy_trades = [
        t for t in _as_list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "buy"
    ]
    assert len(buy_trades) == 1
    assert bool(buy_trades[0].get("executed")) is False
    assert str(buy_trades[0].get("reason") or "") == "lot_size_blocked"
    assert float(buy_trades[0].get("current_price") or 0.0) == pytest.approx(10.0)
    assert str(buy_trades[0].get("trade_date") or "") == "2025-01-21"
    assert float(buy_trades[0].get("pre_buy_balance") or 0.0) == pytest.approx(10_000.0)
    assert float(buy_trades[0].get("available_cash_before_request") or 0.0) == pytest.approx(10_000.0)
    assert float(buy_trades[0].get("buy_lot_value") or 0.0) == pytest.approx(1_000.0)
    assert abs(float(buy_trades[0].get("requested_buy_value") or 0.0) - 200.0) < 1e-5
    assert abs(float(buy_trades[0].get("requested_buy_shares") or 0.0) - 20.0) < 1e-5
    assert abs(float(env._positions.get("000001.SZ") or 0.0)) < 1e-6
    assert abs(float(env._balance) - 10_000.0) < 1e-6
    assert int(info.get("invalid_action_count") or 0) == 0
    assert abs(float(info.get("invalid_action_reward_penalty") or 0.0)) < 1e-12

    buy_summary = info.get("buy_execution_summary") if isinstance(info, dict) else {}
    assert isinstance(buy_summary, dict)
    assert int(buy_summary.get("buy_trade_count") or 0) == 0
    assert int(buy_summary.get("buy_zero_fill_count") or 0) == 1
    assert int(buy_summary.get("buy_lot_size_blocked_count") or 0) == 1
    assert abs(float(buy_summary.get("requested_value_total") or 0.0) - 200.0) < 1e-5
    assert abs(float(buy_summary.get("executed_value_total") or 0.0)) < 1e-6


@pytest.mark.parametrize(("symbol", "minimum"), [("000001.SZ", 100), ("688601.SH", 200)])
def test_seat_portfolio_env_research_lot_floor_projection_executes_one_lot(symbol: str, minimum: int) -> None:
    env = build_single_symbol_env(
        build_env_market_frame(close=np.full(60, 10.0), symbol=symbol),
        symbol=symbol,
        initial_balance=10_000.0,
        trader_id="opportunistic_rl_trainer",
        risk_params_override={"max_position_size": 0.2},
        buy_execution_projection_mode="research_lot_floor_projection_candidate_v1",
    )
    env.reset(seed=1, options={"fixed_active_symbols": [symbol]})

    _obs, _reward, _terminated, _truncated, info = env.step(
        np.asarray([1.0], dtype=np.float32)
    )
    buy_trades = [
        t
        for t in _as_list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "buy"
    ]
    assert len(buy_trades) == 1
    trade = buy_trades[0]
    assert bool(trade.get("executed")) is True
    assert _as_float(trade.get("requested_buy_value") or 0.0) == pytest.approx(500.0)
    assert _as_float(trade.get("requested_buy_shares") or 0.0) == pytest.approx(50.0)
    assert _as_float(trade.get("projected_buy_value") or 0.0) == pytest.approx(minimum * 10.0)
    assert bool(trade.get("buy_execution_projection_applied")) is True
    assert _as_float(trade.get("shares") or 0.0) == pytest.approx(minimum)
    assert _as_float(env._positions.get(symbol) or 0.0) == pytest.approx(minimum)
    buy_summary = _as_dict(info.get("buy_execution_summary") or {})
    assert _as_float(buy_summary.get("requested_value_total") or 0.0) == pytest.approx(500.0)
    assert _as_float(buy_summary.get("executed_value_total") or 0.0) == pytest.approx(minimum * 10.0)
    assert _as_float(buy_summary.get("fill_ratio_total") or 0.0) == pytest.approx(1.0)


def test_seat_portfolio_env_research_lot_floor_projection_keeps_zero_and_cash_short() -> None:
    zero_target_env = build_single_symbol_env(
        build_env_market_frame(close=np.full(60, 10.0)),
        initial_balance=10_000.0,
        trader_id="opportunistic_rl_trainer",
        risk_params_override={"max_position_size": 0.2},
        buy_execution_projection_mode="research_lot_floor_projection_candidate_v1",
    )
    zero_target_env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    _obs, _reward, _terminated, _truncated, zero_info = zero_target_env.step(
        np.asarray([0.0], dtype=np.float32)
    )
    assert not any(
        isinstance(t, dict) and str(t.get("action") or "") == "buy"
        for t in _as_list(zero_info.get("trades") or [])
    )

    cash_short_env = build_single_symbol_env(
        build_env_market_frame(close=np.full(60, 10.0)),
        initial_balance=900.0,
        trader_id="opportunistic_rl_trainer",
        risk_params_override={"max_position_size": 0.2},
        buy_execution_projection_mode="research_lot_floor_projection_candidate_v1",
    )
    cash_short_env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    _obs, _reward, _terminated, _truncated, short_info = cash_short_env.step(
        np.asarray([1.0], dtype=np.float32)
    )
    short_buy = [
        t
        for t in _as_list(short_info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "buy"
    ]
    assert len(short_buy) == 1
    assert bool(short_buy[0].get("executed")) is False
    assert bool(short_buy[0].get("buy_execution_projection_applied")) is False
    assert str(short_buy[0].get("reason") or "") in {
        "lot_size_blocked",
        "insufficient_cash_with_fee",
    }


def test_research_budget_lot_priority_projection_prefers_affordable_lots() -> None:
    prices = {
        "000001.SZ": 165.10,
        "000002.SZ": 287.94,
        "000003.SZ": 465.01,
    }
    frames = {
        symbol: build_env_market_frame(
            close=np.full(60, price),
            symbol=symbol,
        )
        for symbol, price in prices.items()
    }

    def run(mode: str) -> list[dict[str, object]]:
        env = _SeatPortfolioEnv(
            symbol_to_df=frames,
            window_size=20,
            initial_balance=50_000.0,
            trader_id="stable_rl_trainer",
            seed=42,
            seat_symbol_count=3,
            action_space_family="continuous_target_position",
            risk_params_override={"max_position_size": 0.8},
            disable_dynamic_risk_scaling=True,
            enable_fundamental=False,
            enable_sector_features=False,
            enable_cyq_features=False,
            buy_execution_projection_mode=mode,
        )
        env.reset(seed=1, options={"fixed_active_symbols": list(prices)})
        _obs, _reward, _terminated, _truncated, info = env.step(
            np.asarray([0.05, 0.05, 0.052], dtype=np.float32)
        )
        return [
            _as_dict(row)
            for row in _as_list(info.get("trades") or [])
            if isinstance(row, dict) and str(row.get("action") or "") == "buy"
        ]

    lot_floor_trades = run("research_lot_floor_projection_candidate_v1")
    priority_trades = run("research_budget_lot_priority_projection_candidate_v1")
    lot_floor_executed = [
        str(row.get("symbol") or "")
        for row in lot_floor_trades
        if bool(row.get("executed"))
    ]
    priority_executed = [
        str(row.get("symbol") or "")
        for row in priority_trades
        if bool(row.get("executed"))
    ]

    assert lot_floor_executed == ["000003.SZ"]
    assert priority_executed == ["000001.SZ", "000002.SZ"]


@pytest.mark.parametrize(
    ("symbol", "price", "cash", "cap", "action", "expected_shares", "expected_reason"),
    [
        ("000001.SZ", 167.0, 50_000.0, 0.4, 0.0, 0, None),
        ("000001.SZ", 167.0, 50_000.0, 0.4, 0.83499, 0, "lot_size_blocked"),
        ("000001.SZ", 167.0, 50_000.0, 0.4, 0.835, 0, "lot_size_blocked"),
        ("000001.SZ", 167.0, 50_000.0, 0.4,
         float(np.nextafter(np.float32(0.835), np.float32(1.0))), 100, None),
        ("000001.SZ", 167.0, 50_000.0, 0.4, 1.0, 100, None),
        ("688601.SH", 80.0, 50_000.0, 0.4, 0.79999, 0, "lot_size_blocked"),
        ("688601.SH", 80.0, 50_000.0, 0.4, 0.8, 200, None),
        ("688601.SH", 120.0, 50_000.0, 0.4, 1.0, 0, "lot_size_blocked"),
        ("688601.SH", 10.0, 2_004.0, 1.0, 1.0, 0, "insufficient_cash_with_fee"),
    ],
)
def test_continuous_action_cap_reaches_legal_minimum_without_increasing_intent(
    symbol: str, price: float, cash: float, cap: float, action: float,
    expected_shares: int, expected_reason: str | None,
) -> None:
    env = build_single_symbol_env(
        build_env_market_frame(close=[price] * 60, symbol=symbol), symbol=symbol,
        initial_balance=cash, action_space_family="continuous_target_position",
        risk_params_override={"max_position_size": cap},
        buy_execution_projection_mode="training_cash_only_v1",
    )
    env.reset(seed=42, options={"fixed_active_symbols": [symbol]})
    raw_action = np.asarray([action], dtype=np.float32)
    _obs, _reward, _done, _truncated, info = env.step(raw_action)
    trades = [_as_dict(row) for row in _as_list(info.get("trades"))]
    assert env._positions[symbol] == expected_shares
    assert env._balance >= 0.0
    if action == 0.0:
        assert trades == []
        assert env._balance == cash
        return
    assert len(trades) == 1
    trade = trades[0]
    assert trade.get("reason") == expected_reason
    assert trade.get("executed") is (expected_shares > 0)
    requested = _as_float(trade["requested_buy_value"])
    assert requested == pytest.approx(cash * cap * float(raw_action[0]), abs=1e-9)
    assert expected_shares * price <= requested
    fee = estimate_a_share_trade_fee_reward(
        symbol=symbol, side="buy", trade_value=expected_shares * price,
    )
    assert env._balance == pytest.approx(cash - expected_shares * price - fee)


@pytest.mark.parametrize("emit_step_info", [True, False])
@pytest.mark.parametrize("final_close", [9.75, 10.25])
@pytest.mark.parametrize("last_action", ["buy", "carry", "sell"])
def test_terminal_mark_to_market_preserves_net_nav_reward_and_episode_consumer(
    emit_step_info: bool, final_close: float, last_action: str,
) -> None:
    from zservices.training.rl_training_runtime_eval import _record_eval_episode_completion

    actions = [1.0] if last_action == "buy" else [1.0, 0.0 if last_action == "sell" else 1.0]
    closes = [10.0] * 60
    closes[19 + len(actions)] = final_close
    frame = build_env_market_frame(close=closes, open_=[10.0] * 60)

    def make_env(*, terminal: bool) -> _SeatPortfolioEnv:
        env = build_single_symbol_env(
            frame.copy(deep=True), initial_balance=10_000.0,
            action_space_family="continuous_target_position",
            risk_params_override={"max_position_size": 0.4},
            buy_execution_projection_mode="training_cash_only_v1",
            reward_mode="log_return_net_fee", turnover_penalty_coef=0.0,
            invalid_action_penalty=0.0, risk_pressure_reward_scale=0.0,
            holding_count_penalty_coef=0.0, emit_step_info=emit_step_info,
        )
        env.reset(seed=42, options={"fixed_active_symbols": ["000001.SZ"]})
        env._episode_max_steps = len(actions) + int(not terminal)
        return env

    terminal_env = make_env(terminal=True)
    control_env = make_env(terminal=False)
    rewards: list[float] = []
    terminal_info: dict[str, object] = {}
    control_info: dict[str, object] = {}
    try:
        for index, action in enumerate(actions):
            vector = np.asarray([action], dtype=np.float32)
            _obs, reward, done, truncated, terminal_info = terminal_env.step(vector)
            _control_obs, control_reward, control_done, control_truncated, control_info = control_env.step(vector)
            assert done is (index == len(actions) - 1)
            assert not truncated and not control_done and not control_truncated
            assert reward == control_reward
            rewards.append(reward)
        metrics = _as_dict(terminal_info.get("episode_metrics"))
        control_metrics = control_env.get_performance_metrics()
        for key in ("profitability", "portfolio_value_history", "buy_trade_count", "sell_trade_count"):
            assert metrics[key] == control_metrics[key]
        buy_fee = estimate_a_share_trade_fee_reward(symbol="000001.SZ", side="buy", trade_value=4_000.0)
        sell_fee = (
            estimate_a_share_trade_fee_reward(symbol="000001.SZ", side="sell", trade_value=4_000.0)
            if last_action == "sell" else 0.0
        )
        # An open portfolio ends at its marked value, without an invented sale.
        expected_nav = 10_000.0 - buy_fee - sell_fee
        if last_action != "sell":
            expected_nav += 400.0 * (final_close - 10.0)
        assert terminal_env._balance == pytest.approx(expected_nav, abs=1e-9, rel=0.0)
        assert control_env._balance + control_env._positions["000001.SZ"] * final_close == pytest.approx(
            expected_nav, abs=1e-9, rel=0.0,
        )
        assert terminal_env._positions["000001.SZ"] == 0.0
        assert metrics["buy_trade_count"] == 1
        assert metrics["sell_trade_count"] == int(last_action == "sell")
        assert _as_float(metrics["profitability"]) == pytest.approx(expected_nav / 10_000.0 - 1.0)
        assert sum(rewards) == pytest.approx(float(np.log(expected_nav / 10_000.0)), abs=1e-12)
        assert metrics["position_holding_days_sample_count"] == 1
        if emit_step_info:
            assert terminal_info["trades"] == control_info["trades"]
            assert terminal_info["estimated_fee_value"] == control_info["estimated_fee_value"]
        else:
            assert set(terminal_info) == {"episode_metrics"}
            assert control_info == {}
        collected: list[dict[str, object]] = []
        _record_eval_episode_completion(
            metrics_list=collected, info=terminal_info, symbol="",
            episode_non_hold=True, episode_executed_trade=True,
        )
        assert collected == [metrics]
    finally:
        terminal_env.close()
        control_env.close()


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
    assert abs(_as_float(out.get("boundary_hit_rate") or 0.0) - 0.7) < 1e-6
    assert abs(_as_float(out.get("lower_boundary_hit_rate") or 0.0) - 0.3) < 1e-6
    assert abs(_as_float(out.get("upper_boundary_hit_rate") or 0.0) - 0.4) < 1e-6
    assert abs(_as_float(out.get("non_boundary_rate") or 0.0) - 0.3) < 1e-6
    summary_line = str(out.get("summary_line") or "")
    assert "贴0边占比=30.0%" in summary_line
    assert "贴1边占比=40.0%" in summary_line
    assert "中间仓位占比=30.0%" in summary_line


@pytest.mark.parametrize(
    ("symbol", "requested_shares", "expected_shares", "minimum"),
    [("000001.SZ", 120.0, 100.0, 100), ("688601.SH", 199.0, 0.0, 200),
     ("688601.SH", 200.0, 200.0, 200), ("688601.SH", 201.0, 201.0, 200),
     ("688601.SH", 299.0, 299.0, 200)],
)
def test_seat_portfolio_env_buy_rounds_down_to_a_share_lot_size(
    symbol: str, requested_shares: float, expected_shares: float, minimum: int,
) -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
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
        symbol_to_df={symbol: df},
        window_size=20,
        initial_balance=requested_shares * 10.0 / 0.8,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": [symbol]})

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([4], dtype=int))
    buy_trades = [
        t for t in _as_list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "buy"
    ]
    assert len(buy_trades) == 1
    assert float(buy_trades[0].get("requested_buy_shares") or 0.0) == pytest.approx(requested_shares)
    assert float(buy_trades[0].get("shares") or 0.0) == expected_shares
    assert int(buy_trades[0].get("buy_lot_size") or 0) == minimum
    assert float(env._positions.get(symbol) or 0.0) == expected_shares
    expected_fee = estimate_a_share_trade_fee_reward(symbol=symbol, side="buy", trade_value=expected_shares * 10.0)
    assert float(env._balance) == pytest.approx(requested_shares * 10.0 / 0.8 - expected_shares * 10.0 - expected_fee)

    buy_summary = info.get("buy_execution_summary") if isinstance(info, dict) else {}
    assert isinstance(buy_summary, dict)
    assert int(buy_summary.get("buy_lot_size_adjusted_count") or 0) == int(0 < expected_shares < requested_shares)
    assert int(buy_summary.get("buy_lot_size_blocked_count") or 0) == int(expected_shares == 0)
    assert float(buy_summary.get("executed_value_total") or 0.0) == expected_shares * 10.0


@pytest.mark.parametrize(
    ("symbol", "raw_shares", "cash", "expected"),
    [("688601.SH", 200.0, 2_004.0, 0.0),
     ("688601.SH", 201.0, 2_005.1, 200.0),
     ("000001.SZ", 200.0, 2_004.0, 100.0)],
)
def test_buy_fee_fit_preserves_symbol_minimum(
    symbol: str, raw_shares: float, cash: float, expected: float,
) -> None:
    env = build_single_symbol_env(build_env_market_frame(close=[10.0] * 60, symbol=symbol), symbol=symbol)
    shares, notional, fee = _fit_affordable_buy(
        env=env, symbol=symbol, current_price=10.0, raw_shares=raw_shares,
        available_cash=cash,
    )
    assert shares == expected
    assert notional + fee <= cash


@pytest.mark.parametrize("held_shares", [0.0, 200.0])
def test_star_reallocation_does_not_borrow_minimum_from_holdings(held_shares: float) -> None:
    symbol = "688601.SH"
    env = build_single_symbol_env(build_env_market_frame(close=[1.0] * 60, symbol=symbol), symbol=symbol)
    env.reset(seed=1, options={"fixed_active_symbols": [symbol]})
    env._positions[symbol] = held_shares
    env._balance = 500.0
    index = env._record_buy_execution_request(requested_value=100.0)
    trades: list[dict[str, object]] = []
    result = execute_buy_requests(
        env=env, buy_requests=[{"symbol": symbol, "current_price": 1.0,
                                "requested_value": 100.0, "buy_diag_index": index}],
        slot_action_plans=[], trades=trades, invalid_count=0, turnover_value=0.0, lot_size=100,
    )
    assert env._positions[symbol] == held_shares
    assert env._balance == 500.0
    assert result["invalid_count"] == 0
    assert len(trades) == 1 and trades[0]["reason"] == "lot_size_blocked"
    assert env._build_buy_execution_summary()["buy_lot_size_blocked_count"] == 1


def test_star_reallocation_starts_at_minimum_then_completes_same_request_by_one_share() -> None:
    symbols = ["688601.SH", "000001.SZ"]
    env = _SeatPortfolioEnv(
        symbol_to_df={symbol: build_env_market_frame(close=[1.0] * 60, symbol=symbol) for symbol in symbols},
        window_size=20, initial_balance=311.1, trader_id="stable_rl_trainer", seed=42,
        seat_symbol_count=2, disable_dynamic_risk_scaling=True,
        enable_fundamental=False, enable_sector_features=False, enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": symbols})
    requests: list[dict[str, object]] = []
    for symbol, value in zip(symbols, [201.0, 199.0], strict=True):
        index = env._record_buy_execution_request(requested_value=value)
        requests.append({"symbol": symbol, "current_price": 1.0, "requested_value": value, "buy_diag_index": index})
    trades: list[dict[str, object]] = []
    execute_buy_requests(
        env=env, buy_requests=requests, slot_action_plans=[], trades=trades,
        invalid_count=0, turnover_value=0.0, lot_size=100,
    )
    star_fills = [row for row in trades if row["symbol"] == symbols[0] and row["executed"]]
    assert [row["shares"] for row in star_fills] == [200.0, 1.0]
    assert env._positions == {symbols[0]: 201.0, symbols[1]: 100.0}
    expected_fee = sum(estimate_a_share_trade_fee_reward(symbol=symbol, side="buy", trade_value=value)
                       for symbol, value in zip(symbols, [201.0, 100.0], strict=True))
    assert env._balance == pytest.approx(311.1 - 301.0 - expected_fee)
    assert sum(_as_float(row.get("transaction_fee") or 0.0) for row in trades) == pytest.approx(expected_fee)


def test_star_reallocation_keeps_other_request_minimum_independent() -> None:
    symbol = "688601.SH"
    env = build_single_symbol_env(build_env_market_frame(close=[1.0] * 60, symbol=symbol), symbol=symbol)
    env.reset(seed=1, options={"fixed_active_symbols": [symbol]})
    env._balance = 1_000.0
    requests: list[dict[str, object]] = []
    for value in [200.0, 100.0]:
        index = env._record_buy_execution_request(requested_value=value)
        requests.append({"symbol": symbol, "current_price": 1.0, "requested_value": value, "buy_diag_index": index})
    trades: list[dict[str, object]] = []
    execute_buy_requests(
        env=env, buy_requests=requests, slot_action_plans=[], trades=trades,
        invalid_count=0, turnover_value=0.0, lot_size=100,
    )
    fills = [row for row in trades if row["executed"]]
    assert len(fills) == 1 and fills[0]["shares"] == 200.0
    assert env._positions[symbol] == 200.0
    assert env._build_buy_execution_summary()["buy_zero_fill_count"] == 1


@pytest.mark.parametrize("fees", [True, False])
@pytest.mark.parametrize("cash", [311.1, 500.0])
def test_star_single_candidate_batch_matches_per_share_reference(
    monkeypatch: pytest.MonkeyPatch, fees: bool, cash: float,
) -> None:
    import zservices.training.rl_training_runtime_step_helpers as helpers

    symbols = ["688601.SH", "000001.SZ"]
    values = [280.0, 199.0]
    prices = dict.fromkeys(symbols, 1.0)

    def run() -> tuple[dict[str, float], float, float, int]:
        env = _SeatPortfolioEnv(
            symbol_to_df={symbol: build_env_market_frame(close=[prices[symbol]] * 60, symbol=symbol) for symbol in symbols},
            window_size=20, initial_balance=cash, trader_id="stable_rl_trainer", seed=42,
            seat_symbol_count=len(symbols), disable_dynamic_risk_scaling=True,
            enable_fundamental=False, enable_sector_features=False, enable_cyq_features=False,
        )
        env.reset(seed=1, options={"fixed_active_symbols": symbols})
        if not fees:
            env._reward_mode = "log_return"
        requests: list[dict[str, object]] = []
        for symbol, value in zip(symbols, values, strict=True):
            index = env._record_buy_execution_request(requested_value=value)
            requests.append({"symbol": symbol, "current_price": prices[symbol],
                             "requested_value": value, "buy_diag_index": index})
        trades: list[dict[str, object]] = []
        execute_buy_requests(env=env, buy_requests=requests, slot_action_plans=[], trades=trades,
                             invalid_count=0, turnover_value=0.0, lot_size=100)
        assert env._positions.get(symbols[0], 0.0) <= 280.0
        assert env._balance >= 0.0
        return dict(env._positions), env._balance, sum(_as_float(row.get("transaction_fee") or 0.0) for row in trades), len(trades)

    actual = run()
    monkeypatch.setattr(helpers, "_fit_buy_reallocation_increment", lambda **_kwargs: 1)
    reference = run()
    assert actual[0] == reference[0]
    assert actual[1] == pytest.approx(reference[1])
    assert actual[2] == pytest.approx(reference[2])
    assert actual[3] <= reference[3]


@pytest.mark.parametrize("star_count", [1, 2])
def test_star_reallocation_uses_existing_bounded_scheduling_batches(star_count: int) -> None:
    symbols = [f"68860{i}.SH" for i in range(1, star_count + 1)] + [f"00000{i}.SZ" for i in range(1, 9 - star_count)]
    prices = {symbol: 1.0 if symbol.startswith("688") else 1_000.0 for symbol in symbols}
    env = _SeatPortfolioEnv(
        symbol_to_df={symbol: build_env_market_frame(close=[prices[symbol]] * 60, symbol=symbol) for symbol in symbols},
        window_size=20, initial_balance=50_000.0, trader_id="stable_rl_trainer", seed=42,
        seat_symbol_count=8, disable_dynamic_risk_scaling=True,
        enable_fundamental=False, enable_sector_features=False, enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": symbols})
    requests: list[dict[str, object]] = []
    for symbol in symbols:
        index = env._record_buy_execution_request(requested_value=40_000.0)
        requests.append({"symbol": symbol, "current_price": prices[symbol], "requested_value": 40_000.0,
                         "buy_diag_index": index})
    trades: list[dict[str, object]] = []
    execute_buy_requests(env=env, buy_requests=requests, slot_action_plans=[], trades=trades,
                         invalid_count=0, turnover_value=0.0, lot_size=100)
    fills = [row for row in trades if row["executed"]]
    reallocated = [row for row in fills if row.get("buy_reallocation_fill")]
    assert len(trades) < 810
    assert all(1.0 <= _as_float(row["shares"]) <= 100.0 for row in reallocated)
    assert all(env._positions.get(symbol, 0.0) * prices[symbol] <= 40_000.0 for symbol in symbols)
    spent = sum(_as_float(row["value"]) + _as_float(row.get("transaction_fee") or 0.0) for row in fills)
    assert env._balance >= 0.0
    assert env._balance + spent == pytest.approx(50_000.0)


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
        t for t in _as_list(info.get("trades") or [])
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
        t for t in _as_list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "buy" and bool(t.get("executed"))
    ]
    assert len(trades) == 3
    reallocated = [t for t in trades if bool(t.get("buy_reallocation_fill"))]
    assert len(reallocated) == 1
    assert str(reallocated[0].get("symbol") or "") == "000001.SZ"
    assert float(reallocated[0].get("value") or 0.0) == 100.0
    assert abs(float(env._positions.get("000001.SZ") or 0.0) - 200.0) < 1e-6
    assert abs(float(env._positions.get("000002.SZ") or 0.0) - 100.0) < 1e-6
    assert abs(float(env._balance) - 40.0) < 1e-6
    assert sum(_as_float(trade.get("transaction_fee") or 0.0) for trade in trades) == pytest.approx(10.0)
    assert _estimate_executed_trade_fees_reward(trades) == pytest.approx(10.0)
    assert _as_float(info.get("estimated_fee_value") or 0.0) == pytest.approx(10.0)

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


@pytest.mark.parametrize("action_family", ["continuous_target_position", "bucketed_target_position"])
@pytest.mark.parametrize(
    ("balance", "price", "bucket_id", "expected_fills", "expected_value"),
    [(350.0, 1.0, 4, 1, 100.0), (1000.0, 10.0, 1, 0, 0.0),
     (10_000.0, 1.0, 1, 0, 0.0), (350.0, 1.0, 0, 0, 0.0)],
    ids=["reallocated", "lot-blocked", "initial-fill-only", "no-request"],
)
def test_seat_reallocation_metrics_reach_eval_and_plan_consumer(
    tmp_path: Path, action_family: str, balance: float, price: float,
    bucket_id: int, expected_fills: int, expected_value: float,
) -> None:
    from zservices.trading.trading_plan_generation_shared import summarize_buy_execution_diagnostics
    from zservices.training.rl_training_runtime_eval import (
        _build_eval_result_payload,
        _record_eval_episode_completion,
    )

    symbols = ["000001.SZ", "000002.SZ"]
    env = _SeatPortfolioEnv(
        symbol_to_df={symbol: build_env_market_frame(close=np.full(60, price), symbol=symbol) for symbol in symbols},
        window_size=20, initial_balance=balance, trader_id="stable_rl_trainer", seed=42,
        seat_symbol_count=2, action_space_family=action_family,
        risk_params_override={"max_position_size": 0.8}, disable_dynamic_risk_scaling=True,
        enable_fundamental=False, enable_sector_features=False, enable_cyq_features=False,
    )
    action = (
        np.asarray([bucket_id, bucket_id], dtype=int)
        if action_family == "bucketed_target_position"
        else np.asarray([bucket_id / 4.0, bucket_id / 4.0], dtype=np.float32)
    )
    for _episode in range(2):
        env.reset(seed=1, options={"fixed_active_symbols": symbols})
        env._episode_max_steps = 1
        _obs, _reward, terminated, truncated, info = env.step(action)
        assert terminated and not truncated
        terminal_metrics = _as_dict(info["episode_metrics"])
        buy_summary = _as_dict(terminal_metrics["buy_execution_summary"])
        assert terminal_metrics["buy_reallocation_fill_count"] == buy_summary["buy_reallocation_fill_count"] == expected_fills
        assert terminal_metrics["buy_reallocated_value_total"] == pytest.approx(expected_value)
        assert terminal_metrics["buy_reallocated_value_total"] == buy_summary["buy_reallocated_value_total"]

        metrics_list: list[dict[str, object]] = []
        _record_eval_episode_completion(
            metrics_list=metrics_list, info=info, symbol="", episode_non_hold=False,
            episode_executed_trade=False,
        )
        result = _build_eval_result_payload(
            eval_episodes=1, metrics_list=metrics_list, profitability_mean=None,
            profitability_after_fee_estimate={}, risk_response_diagnostics={}, cost_diagnostics={},
            action_diagnostics={}, reward_step_decomposition={},
        )
        # Use the persisted eval shape consumed by the existing plan read model.
        manifest_path = tmp_path / "manifest.json"
        manifest_path.write_text(json.dumps({"metrics": {"eval": result}}), encoding="utf-8")
        manifest = _as_dict(json.loads(manifest_path.read_text(encoding="utf-8")))
        evaluation = _as_dict(_as_dict(manifest["metrics"])["eval"])
        diagnostics = _as_dict(evaluation["buy_execution_diagnostics"])
        consumed = summarize_buy_execution_diagnostics(diagnostics)
        assert consumed["buy_reallocation_fill_count_mean"] == float(expected_fills)
        assert consumed["buy_reallocated_value_total_mean"] == pytest.approx(expected_value)
        assert consumed["buy_reallocation_observed"] is (expected_fills > 0)


def test_continuous_buy_preserves_and_blocks_each_sub_lot_intent() -> None:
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
            "000003.SZ": _df("000003.SZ"),
        },
        window_size=20,
        initial_balance=1_000.0,
        trader_id="explorer_rl_trainer",
        seed=42,
        seat_symbol_count=3,
        action_space_family="continuous_target_position",
        risk_params_override={"max_position_size": 1.0},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ", "000003.SZ"]})

    _obs, _reward, _terminated, _truncated, info = env.step(
        np.asarray([0.4, 0.2, 0.9], dtype=np.float32)
    )
    buy_trades = [
        t
        for t in _as_list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "buy"
    ]
    assert len(buy_trades) == 3
    assert all(not bool(trade.get("executed")) for trade in buy_trades)
    assert all(str(trade.get("reason") or "") == "lot_size_blocked" for trade in buy_trades)
    assert {str(trade.get("symbol") or "") for trade in buy_trades} == {
        "000001.SZ",
        "000002.SZ",
        "000003.SZ",
    }

    buy_summary = info.get("buy_execution_summary") if isinstance(info, dict) else {}
    assert isinstance(buy_summary, dict)
    assert int(buy_summary.get("buy_request_count") or 0) == 3
    assert int(buy_summary.get("buy_trade_count") or 0) == 0
    assert int(buy_summary.get("buy_zero_fill_count") or 0) == 3
    assert int(buy_summary.get("buy_lot_size_blocked_count") or 0) == 3
    assert int(buy_summary.get("buy_reallocation_fill_count") or 0) == 0


@pytest.mark.parametrize(
    ("side", "price", "blocked"),
    [("buy", 3.11, True), ("buy", 3.10, False), ("sell", 4.57, True), ("sell", 4.58, False)],
)
def test_seat_step_respects_source_precision_at_price_limits(
    monkeypatch: pytest.MonkeyPatch, side: str, price: float, blocked: bool,
) -> None:
    symbol = "000001.SZ"
    close = np.full(60, 4.5)
    opening = close.copy()
    opening[20] = price
    frame = build_env_market_frame(close=close, open_=opening, symbol=symbol)
    limits = {"up_limit": 3.11, "down_limit": 2.55} if side == "buy" else {"up_limit": 5.59, "down_limit": 4.57}
    monkeypatch.setattr(rl_runtime, "load_suspend_snapshot", lambda _trade_date: set())
    monkeypatch.setattr(rl_runtime, "load_stk_limit_snapshot", lambda _trade_date: {symbol: limits})
    env = build_single_symbol_env(
        frame, symbol=symbol, action_space_family="continuous_target_position",
        risk_params_override={"max_position_size": 0.8},
    )
    env.reset(seed=42, options={"fixed_active_symbols": [symbol]})
    if side == "sell":
        env._positions[symbol] = 300.0
        env._avg_costs[symbol] = 4.5
        env._purchase_dates[symbol] = [(pd.Timestamp("2025-01-02"), 300.0)]
    action = np.asarray([0.8 if side == "buy" else 0.0], dtype=np.float32)
    _obs, _reward, _terminated, _truncated, info = env.step(action)
    trade, = [row for row in _as_list(info.get("trades")) if row.get("action") == side]
    assert bool(trade["executed"]) is not blocked
    if blocked:
        reason = "limit_up_block_buy" if side == "buy" else "limit_down_block_sell"
        assert trade["reason"] == reason
    else:
        assert trade["price"] == price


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
        invalid_action_penalty=0.001,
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
        t for t in _as_list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "buy"
    ]
    assert len(buy_trades) == 1
    assert bool(buy_trades[0].get("executed")) is False
    assert str(buy_trades[0].get("reason") or "") == "limit_up_block_buy"
    assert float(buy_trades[0].get("current_price") or 0.0) == pytest.approx(10.0)
    assert str(buy_trades[0].get("trade_date") or "") == "2025-01-21"
    assert float(buy_trades[0].get("pre_buy_balance") or 0.0) == pytest.approx(10_000.0)
    assert buy_trades[0].get("available_cash_before_request") is None
    assert float(buy_trades[0].get("buy_lot_value") or 0.0) == pytest.approx(1_000.0)
    assert float(buy_trades[0].get("requested_buy_value") or 0.0) == pytest.approx(8_000.0)
    assert float(buy_trades[0].get("requested_buy_shares") or 0.0) == pytest.approx(800.0)
    buy_summary = _as_dict(info.get("buy_execution_summary") or {})
    # 前置 tradability 拒单未进入资金分配器；execution summary 的分母只包含已入队请求。
    assert _as_int(buy_summary.get("buy_request_count") or 0) == 0
    assert _as_int(buy_summary.get("buy_zero_fill_count") or 0) == 0
    assert _as_int(buy_summary.get("buy_lot_size_blocked_count") or 0) == 0
    assert abs(float(env._positions.get("000001.SZ") or 0.0)) < 1e-6
    assert int(info.get("invalid_action_count") or 0) == 1
    assert float(info.get("invalid_action_reward_penalty") or 0.0) > 0.0


def test_seat_portfolio_env_reuses_tradability_snapshot_cache_across_reset(monkeypatch) -> None:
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
    calls: dict[str, int] = {"suspend": 0, "limit": 0}

    def _load_suspend(_trade_date):
        calls["suspend"] += 1
        return set()

    def _load_limit(_trade_date):
        calls["limit"] += 1
        return {}

    monkeypatch.setattr(mod, "load_suspend_snapshot", _load_suspend)
    monkeypatch.setattr(mod, "load_stk_limit_snapshot", _load_limit)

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
    env.step(np.asarray([2], dtype=int))
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env.step(np.asarray([2], dtype=int))

    assert calls == {"suspend": 1, "limit": 1}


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
        t for t in _as_list(info.get("trades") or [])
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
        t for t in _as_list(info.get("trades") or [])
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
    env._current_step = 2

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([0, 4], dtype=int))
    controls = info.get("buy_side_risk_controls") if isinstance(info, dict) else {}
    assert isinstance(controls, dict)
    assert str(controls.get("mode") or "") == "diagnostic_only"
    assert float(controls.get("cash_reserve_ratio") or 0.0) >= 0.20
    assert _as_float(info.get("buy_allocation_scale") or 0.0) == _as_float(info.get("buy_base_allocation_scale") or 0.0)
    episode_metrics = env.get_performance_metrics()
    cash_reserve_summary = episode_metrics.get("cash_reserve_summary") if isinstance(episode_metrics, dict) else {}
    assert isinstance(cash_reserve_summary, dict)
    assert int(cash_reserve_summary.get("pressured_step_count") or 0) >= 1
    assert float(cash_reserve_summary.get("cash_reserve_ratio_mean") or 0.0) >= 0.20
    assert float(cash_reserve_summary.get("reserved_cash_target_mean") or 0.0) >= 0.0
    assert float(cash_reserve_summary.get("deployable_cash_target_hint_mean") or 0.0) >= 0.0

    buy_trades = [
        t for t in _as_list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "buy" and bool(t.get("executed"))
    ]
    assert len(buy_trades) == 1
    assert float(buy_trades[0].get("value") or 0.0) <= float(buy_trades[0].get("requested_buy_value") or 0.0)
    assert float(buy_trades[0].get("shares") or 0.0) % 100.0 == 0.0
    assert int(buy_trades[0].get("buy_lot_size") or 0) == 100

    candidate_env = _SeatPortfolioEnv(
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
        buy_execution_projection_mode="risk_reserve_shared_projection_candidate_v1",
    )
    candidate_env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    candidate_env._positions = {"000001.SZ": 100.0, "000002.SZ": 0.0}
    candidate_env._avg_costs = {"000001.SZ": 10.0, "000002.SZ": 0.0}
    candidate_env._purchase_dates = {
        "000001.SZ": [(pd.Timestamp("2025-01-23"), 100.0)],
        "000002.SZ": [],
    }
    candidate_env._current_step = 2

    _obs, _reward, _terminated, _truncated, candidate_info = candidate_env.step(np.asarray([0, 4], dtype=int))
    candidate_controls = candidate_info.get("buy_side_risk_controls") if isinstance(candidate_info, dict) else {}
    assert isinstance(candidate_controls, dict)
    assert str(candidate_controls.get("mode") or "") == "risk_reserve_shared_projection"
    assert str(candidate_controls.get("projection_mode") or "") == "risk_reserve_shared_projection_candidate_v1"
    reserved_cash_target = _as_float(candidate_controls.get("reserved_cash_target") or 0.0)
    assert reserved_cash_target > 0.0
    assert float(candidate_env._balance) + 1e-6 >= reserved_cash_target
    assert float(candidate_env._balance) > float(env._balance)


def test_step_cyclic_active_symbol_permutation_rotates_only_after_action() -> None:
    frames = {
        "000001.SZ": build_env_market_frame(close=np.full(60, 10.0), symbol="000001.SZ"),
        "000002.SZ": build_env_market_frame(close=np.full(60, 11.0), symbol="000002.SZ"),
    }
    fixed_symbols = ["000001.SZ", "000002.SZ"]
    action = np.asarray([0.0, 0.0], dtype=np.float32)

    static_env = _SeatPortfolioEnv(
        symbol_to_df=frames,
        window_size=20,
        initial_balance=10_000.0,
        trader_id="explorer_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        action_space_family="continuous_target_position",
    )
    static_env.reset(seed=1, options={"fixed_active_symbols": fixed_symbols})
    static_env.step(action)
    assert static_env._active_symbols == fixed_symbols

    cyclic_env = _SeatPortfolioEnv(
        symbol_to_df=frames,
        window_size=20,
        initial_balance=10_000.0,
        trader_id="explorer_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        action_space_family="continuous_target_position",
        active_symbol_permutation_policy="step_cyclic_v1",
    )
    _obs, reset_info = cyclic_env.reset(seed=1, options={"fixed_active_symbols": fixed_symbols})
    assert reset_info["symbols"] == fixed_symbols

    cyclic_env.step(action)
    assert cyclic_env._active_symbols == list(reversed(fixed_symbols))
    cyclic_env.step(action)
    assert cyclic_env._active_symbols == fixed_symbols


def test_selector_daily_held_first_projection_preserves_holdings_and_rotates_candidates() -> None:
    symbols = ["000001.SZ", "000002.SZ", "000003.SZ"]
    frames = {
        symbol: build_env_market_frame(close=np.full(60, 10.0), symbol=symbol)
        for symbol in symbols
    }
    env = _SeatPortfolioEnv(
        symbol_to_df=frames,
        window_size=20,
        initial_balance=10_000.0,
        trader_id="trend_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        action_space_family="continuous_target_position",
        disable_dynamic_risk_scaling=True,
        active_symbol_permutation_policy="selector_daily_held_first_v1",
        ranked_symbols_by_date={
            "2025-01-20": ["000001.SZ", "000002.SZ", "000003.SZ"],
            "2025-01-21": ["000003.SZ", "000002.SZ", "000001.SZ"],
            "2025-01-22": ["000002.SZ", "000003.SZ", "000001.SZ"],
        },
    )

    _obs, reset_info = env.reset(seed=1)
    assert reset_info["symbols"] == ["000001.SZ", "000002.SZ"]

    env.step(np.asarray([0.5, 0.0], dtype=np.float32))
    assert env._positions["000001.SZ"] > 0.0
    assert env._active_symbols == ["000001.SZ", "000003.SZ"]

    env.step(np.asarray([0.0, 0.0], dtype=np.float32))
    assert env._positions["000001.SZ"] == 0.0
    assert env._active_symbols == ["000002.SZ", "000003.SZ"]


def test_selector_daily_projection_fails_closed_when_required_date_is_missing() -> None:
    symbol = "000001.SZ"
    env = _SeatPortfolioEnv(
        symbol_to_df={
            symbol: build_env_market_frame(close=np.full(60, 10.0), symbol=symbol)
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="trend_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        action_space_family="continuous_target_position",
        active_symbol_permutation_policy="selector_daily_held_first_v1",
        ranked_symbols_by_date={"2025-01-19": [symbol]},
    )

    with pytest.raises(RuntimeError, match="daily_selector_projection_rankings_missing:2025-01-20"):
        env.reset(seed=1)


def test_selector_daily_projection_orders_holdings_by_earliest_open_lot() -> None:
    symbols = ["000001.SZ", "000002.SZ", "000003.SZ"]
    env = _SeatPortfolioEnv(
        symbol_to_df={
            symbol: build_env_market_frame(close=np.full(60, 10.0), symbol=symbol)
            for symbol in symbols
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="trend_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        action_space_family="continuous_target_position",
        active_symbol_permutation_policy="selector_daily_held_first_v1",
        ranked_symbols_by_date={"2025-01-20": symbols},
    )
    env.reset(seed=1)
    env._positions = {"000001.SZ": 100.0, "000002.SZ": 100.0}
    env._purchase_dates = {
        "000001.SZ": [(pd.Timestamp("2025-01-19"), 100.0)],
        "000002.SZ": [(pd.Timestamp("2025-01-18"), 100.0)],
    }

    assert env._project_daily_selector_active_symbols(current_step=0) == [
        "000002.SZ",
        "000001.SZ",
    ]

