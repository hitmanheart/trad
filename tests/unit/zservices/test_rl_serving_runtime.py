"""
文件路径：tests/unit/zservices/test_rl_serving_runtime.py
文件名：test_rl_serving_runtime.py
文件职责：保护 trader RL serving runtime 的最小闭环，避免 live seat state 注入与 fail-closed 语义回归。
"""

from __future__ import annotations

import inspect
import json
import os
from pathlib import Path
from typing import Any, TypedDict

import numpy as np
import pandas as pd
import pytest

from share.contracts.model_version_contracts import RL_SECTOR_CALIBRATION_BINDING_VERSION
from tests.unit.zservices.market_env_training_runtime_test_helpers import install_replay_raw_index_sample

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _require_json_dict(value: object) -> JsonDict:
    assert isinstance(value, dict)
    result: JsonDict = {}
    for key, item in value.items():
        assert isinstance(key, str)
        result[key] = item
    return result


def _require_json_rows(value: object) -> JsonRows:
    assert isinstance(value, list)
    return [_require_json_dict(item) for item in value]


def _require_object_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return value


def _require_str_list(value: object) -> list[str]:
    return [_require_str(item) for item in _require_object_list(value)]


def _require_str(value: object) -> str:
    assert isinstance(value, str)
    return value


def _require_int(value: object) -> int:
    assert isinstance(value, int)
    assert not isinstance(value, bool)
    return value


def _require_float(value: object) -> float:
    assert isinstance(value, (int, float))
    assert not isinstance(value, bool)
    return float(value)


def _build_price_df(close_values: list[float]) -> pd.DataFrame:
    idx = pd.date_range("2026-01-01", periods=len(close_values), freq="B")
    return pd.DataFrame(
        {
            "date": idx,
            "open": close_values,
            "high": close_values,
            "low": close_values,
            "close": close_values,
            "volume": [1_000_000] * len(close_values),
        }
    )


@pytest.fixture
def local_serving_calendar(monkeypatch, tmp_path) -> None:
    """Provide an isolated calendar for tests with synthetic weekday price bars."""
    path = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    path.parent.mkdir(parents=True)
    days = pd.bdate_range("2025-01-01", "2026-12-31")
    pd.DataFrame({"cal_date": days.strftime("%Y%m%d"), "is_open": 1}).to_csv(path, index=False)
    monkeypatch.chdir(tmp_path)


def test_serving_cyq_validation_rejects_missing_real_bar_features() -> None:
    from zservices.training.rl_serving_runtime_observation import _validate_serving_cyq_features

    frame = _build_price_df([10.0, 10.2])
    with pytest.raises(ValueError, match="serving_cyq_features_missing:000001.SZ"):
        _validate_serving_cyq_features({"000001.SZ": frame}, window_size=2)


def test_serving_cyq_validation_allows_non_trading_rows_without_features() -> None:
    from zservices.training.rl_serving_runtime_observation import _validate_serving_cyq_features

    frame = _build_price_df([10.0, float("nan")])
    frame["cyq_winner_rate"] = [0.5, float("nan")]
    frame["cyq_cost_50pct"] = [10.0, float("nan")]
    frame["cyq_cost_band_width"] = [2.0, float("nan")]
    frame["cyq_price_to_cost50"] = [0.0, float("nan")]
    _validate_serving_cyq_features({"000001.SZ": frame}, window_size=2)


@pytest.fixture
def serving_date_contract(monkeypatch):
    """Exercise public prediction with the real environment and a captured model input."""
    from zservices.training import (
        rl_serving_runtime as runtime,
        rl_serving_runtime_observation as observation,
    )

    captured: dict[str, Any] = {"envs": [], "observations": [], "live_states": []}

    class CaptureModel:
        def predict(self, obs, deterministic=True):
            assert deterministic is True
            captured["observations"].append(np.asarray(obs).copy())
            return np.full(captured["seat_count"], 0.25, dtype=np.float32), None

    def load_bundle(**_kwargs):
        count = captured["seat_count"]
        meta = {
            "window_size": 20,
            "seed": 42,
            "state_standardization_mode": "window",
            "enable_fundamental": False,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "enable_market_env_features": False,
            "enable_stock_behavior_features": False,
        }
        meta.update(captured.get("meta_overrides", {}))
        signature = {
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": count,
        }
        return {
            "entry": {"trader_type": "stable", "artifact_id": "date-contract-test"},
            "meta": meta,
            "signature": signature,
            "observation_contract": runtime._resolve_observation_contract(meta=meta, signature=signature),
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": count,
            "model": CaptureModel(),
        }

    real_builder = runtime._build_runtime_env
    real_live_builder = runtime.build_live_seat_runtime_state

    def build_env(**kwargs):
        env = real_builder(**kwargs)
        captured["envs"].append(env)
        return env

    def build_live(**kwargs):
        state = real_live_builder(**kwargs)
        captured["live_states"].append(state)
        return state

    def calendar(*, symbol_map):
        start = min(frame.index.min() for frame in symbol_map.values())
        end = max(frame.index.max() for frame in symbol_map.values())
        return pd.DataFrame(index=pd.bdate_range(start, end)), {"status": "ready"}

    monkeypatch.setattr(runtime, "_load_serving_bundle", load_bundle)
    monkeypatch.setattr(runtime, "_build_runtime_env", build_env)
    monkeypatch.setattr(runtime, "build_live_seat_runtime_state", build_live)
    monkeypatch.setattr(observation, "_build_training_market_calendar_frame", calendar)

    def predict(frames, *, as_of=None, owned=None):
        captured["seat_count"] = len(frames)
        return runtime.predict_trader_rl_target_rows(
            trader_type="stable",
            as_of_date=as_of or "2026-04-03",
            ranked_symbols=list(frames),
            effective_scores={symbol: 1.0 for symbol in frames},
            selection_scores_raw={symbol: 1.0 for symbol in frames},
            symbol_to_df=frames,
            portfolio_context={"seat_state_snapshot": {"seats": {"stable": {
                "deployable_cash": 10_000.0,
                "reserved_cash": 0.0,
                "approved_buying_power": 10_000.0,
                "committed_capital": 0.0,
            }}}},
            owned_symbol_positions=owned or {},
            registry_path="runtime_data/trader_rl_incumbent_registry.json",
        )

    return predict, captured


@pytest.mark.parametrize("exit_with_error", [False, True])
def test_bound_risk_snapshot_controls_real_serving_environment(serving_date_contract, monkeypatch, tmp_path, exit_with_error):
    from strategies.risk.risk_manager import RiskManager
    from zservices.training.rl_serving_runtime_observation import (
        capture_initial_risk_config_snapshot,
        get_bound_serving_risk_snapshot,
        use_bound_serving_risk_snapshot,
    )

    predict, captured = serving_date_contract
    risk_path = tmp_path / "risk.json"
    monkeypatch.setattr(RiskManager, "PAPER_ACTIVE_RISK_OVERRIDES_PATH", risk_path)
    risk_path.write_text(json.dumps({"scope": "paper_only", "params": {"max_position_size": 0.4}}))
    _, snapshot = capture_initial_risk_config_snapshot()
    frame = _build_price_df([10.0] * 67)
    frames = {"AAA.SZ": frame}
    outputs = []
    try:
        with use_bound_serving_risk_snapshot(snapshot):
            outputs.append(predict(frames))
            risk_path.write_text(json.dumps({"scope": "paper_only", "params": {"max_position_size": 0.2}}))
            # Returned copies and equal nested bindings cannot mutate the live scope.
            copy = get_bound_serving_risk_snapshot()
            copy["config"]["max_position_size"] = 0.9
            with use_bound_serving_risk_snapshot(snapshot):
                outputs.append(predict(frames))
            _, conflicting = capture_initial_risk_config_snapshot()
            with pytest.raises(ValueError, match="scope_conflict"), use_bound_serving_risk_snapshot(conflicting):
                pass
            if exit_with_error:
                raise RuntimeError("isolated_failure")
    except RuntimeError as exc:
        assert exit_with_error and str(exc) == "isolated_failure"
    assert get_bound_serving_risk_snapshot() is None
    assert outputs[0]["rows"] == outputs[1]["rows"]
    np.testing.assert_array_equal(captured["observations"][0], captured["observations"][1])
    assert captured["envs"][0]._risk_manager is not captured["envs"][1]._risk_manager
    third = predict(frames)
    assert third["rows"][0]["rl_target_position_seat_local"] != outputs[0]["rows"][0]["rl_target_position_seat_local"]


@pytest.mark.parametrize("exit_with_error", [False, True])
def test_bound_policy_snapshot_controls_public_serving_observation(
    serving_date_contract, monkeypatch, tmp_path, exit_with_error,
):
    from copy import deepcopy

    from zservices.trading import trading_policy_service as policy
    from zservices.training.rl_serving_runtime_observation import (
        capture_initial_policy_config_snapshot,
        get_bound_serving_policy_snapshot,
        use_bound_serving_policy_snapshot,
    )

    predict, captured = serving_date_contract
    source = json.loads(policy.SSOT_POLICY_CONFIG_PATH.read_text(encoding="utf-8"))
    source["stop_loss_policy"]["enabled"] = True
    path = tmp_path / "policy.json"
    path.write_text(json.dumps(source), encoding="utf-8")
    monkeypatch.setattr(policy, "SSOT_POLICY_CONFIG_PATH", path)
    _, snapshot = capture_initial_policy_config_snapshot()
    saved = deepcopy(snapshot)
    expected_binding = {key: deepcopy(snapshot[key]) for key in ("schema_version", "config", "config_sha256")}
    frames = {"AAA.SZ": _build_price_df([9.4] * 67)}
    owned = {"AAA.SZ": {"shares_total": 100.0, "sellable_shares": 100.0, "avg_cost": 10.0}}
    outputs = []

    def current_signal():
        env = captured["envs"][-1]
        views = env._collect_state_symbol_views(current_step=env._current_step, for_trade=False)
        return views[0]["signal"]

    assert get_bound_serving_policy_snapshot() is None
    with use_bound_serving_policy_snapshot(None):
        assert get_bound_serving_policy_snapshot() is None
    try:
        with use_bound_serving_policy_snapshot(snapshot):
            assert get_bound_serving_policy_snapshot() == expected_binding
            outputs.append(predict(frames, owned=owned))
            assert outputs[-1]["status"] == "ready"
            assert current_signal() == "stop_loss"
            source["stop_loss_policy"]["enabled"] = False
            path.write_text(json.dumps(source), encoding="utf-8")
            copied = get_bound_serving_policy_snapshot()
            copied["config"]["stop_loss_policy"]["enabled"] = False
            same = json.loads(json.dumps(snapshot))
            same["source"] = "different-diagnostic-source"
            with use_bound_serving_policy_snapshot(same):
                outputs.append(predict(frames, owned=owned))
                assert current_signal() == "stop_loss"
            assert get_bound_serving_policy_snapshot() == expected_binding
            _, conflicting = capture_initial_policy_config_snapshot()
            with pytest.raises(ValueError, match="scope_conflict"), use_bound_serving_policy_snapshot(conflicting):
                pytest.fail("a conflicting nested policy must not enter the scope")
            assert get_bound_serving_policy_snapshot() == expected_binding
            if exit_with_error:
                raise RuntimeError("isolated_policy_failure")
    except RuntimeError as exc:
        assert exit_with_error and str(exc) == "isolated_policy_failure"
    assert get_bound_serving_policy_snapshot() is None
    assert snapshot == saved
    assert outputs[0]["rows"] == outputs[1]["rows"]
    np.testing.assert_array_equal(captured["observations"][0], captured["observations"][1])
    assert captured["envs"][0]._policy_config_override is not captured["envs"][1]._policy_config_override
    assert predict(frames, owned=owned)["status"] == "ready"
    assert current_signal() == "hold"
    assert not np.array_equal(captured["observations"][0], captured["observations"][-1])
    # A plan-layer partial override is a separate input; serving freezes its
    # original SSOT policy rather than treating absent stop-loss keys as disabled.


@pytest.mark.parametrize("case", ["empty", "old_schema", "bad_hash", "empty_config", "nonfinite"])
def test_bound_policy_snapshot_rejects_invalid_input_without_entering_scope(monkeypatch, tmp_path, case):
    import hashlib
    from copy import deepcopy

    from zservices.trading import trading_policy_service as policy
    from zservices.training.rl_serving_runtime_observation import (
        capture_initial_policy_config_snapshot,
        get_bound_serving_policy_snapshot,
        use_bound_serving_policy_snapshot,
    )

    source = json.loads(policy.SSOT_POLICY_CONFIG_PATH.read_text(encoding="utf-8"))
    path = tmp_path / "policy.json"
    path.write_text(json.dumps(source), encoding="utf-8")
    monkeypatch.setattr(policy, "SSOT_POLICY_CONFIG_PATH", path)
    _, snapshot = capture_initial_policy_config_snapshot()
    invalid = deepcopy(snapshot)
    if case == "empty":
        invalid.clear()
    elif case == "old_schema":
        invalid["schema_version"] = 0
    elif case == "bad_hash":
        invalid["config_sha256"] = "0" * 64
    elif case == "empty_config":
        invalid["config"] = {}
        invalid["config_sha256"] = hashlib.sha256(b"{}").hexdigest()
    elif case == "nonfinite":
        invalid["config"]["stop_loss_policy"]["min_bars"] = float("inf")
    assert get_bound_serving_policy_snapshot() is None
    with pytest.raises(ValueError), use_bound_serving_policy_snapshot(invalid):
        pytest.fail("an invalid policy must not enter the scope")
    assert get_bound_serving_policy_snapshot() is None
    with use_bound_serving_policy_snapshot(snapshot):
        before = get_bound_serving_policy_snapshot()
        with pytest.raises(ValueError), use_bound_serving_policy_snapshot(invalid):
            pytest.fail("an invalid nested policy must not replace its outer scope")
        assert get_bound_serving_policy_snapshot() == before
    assert get_bound_serving_policy_snapshot() is None


def _serving_sector_calibration_meta(*, binding_version=RL_SECTOR_CALIBRATION_BINDING_VERSION):
    return {
        "enable_sector_features": True,
        "sector_features": {
            "calibration": {
                "binding_version": binding_version,
                "ready": True,
                "model_version_id": "frozen-test-sector-calibration",
                "source": "test_frozen_manifest",
                "calibration": {"heat_strength_high": 0.3, "heat_strength_low": -0.2},
            },
        },
    }


@pytest.mark.parametrize("freeze_inputs", [False, True])
def test_sector_producer_calibration_reaches_legacy_public_serving_observation(
    serving_date_contract, monkeypatch, tmp_path, freeze_inputs,
):
    from contextlib import nullcontext

    from strategies.ai_traders.trader_stable_observation import D1_SECTOR_FEATURE_NAMES
    from tests.unit.zservices.sector.test_sector_feature_provider import (
        _FakeUdm,
        _write_sector_calibration,
    )
    from zservices.sector.sector_feature_provider import (
        SectorFeatureProvider,
        freeze_sector_env_calibration_snapshot,
    )

    monkeypatch.chdir(tmp_path)
    latest = tmp_path / "runtime_data" / "sector_env_model_last.json"
    _write_sector_calibration(latest, high=0.2)
    predict, captured = serving_date_contract
    captured["meta_overrides"] = {
        "enable_sector_features": True,
        "enable_sector_weak_moneyflow_features": False,
        "enable_sector_raw_facts": False,
        "sector_features": {"calibration": {
            "ready": True, "model_version_id": "legacy_source_label",
            "source": "runtime_data/sector_env_model_last.json",
        }},
    }
    prices = _build_price_df([10.0 + i / 10.0 for i in range(80)])
    original_prices = prices.copy(deep=True)
    owned = {"000001.SZ": {"shares_total": 100.0, "sellable_shares": 100.0, "avg_cost": 10.0}}
    original_owned = json.dumps(owned, sort_keys=True)
    producers = []

    def produce_and_predict(expected_high):
        sector_provider = SectorFeatureProvider(_FakeUdm(), cache_root=tmp_path / "cache")
        stock = pd.DataFrame({"close": [10.0, 10.0]}, index=pd.to_datetime(["2026-02-27", "2026-02-28"]))
        produced = sector_provider.attach_sector_features_to_stock_df(
            stock_df=stock, con_code="000001.SZ", member_date="20260228",
        )
        producers.append(produced.copy(deep=True))
        frame = prices.copy(deep=True)
        # Synthetic observation history: repeat the two real producer rows over
        # fixed price dates so window scaling sees both heat levels.
        row_indices = np.arange(len(frame)) % len(produced)
        for column in D1_SECTOR_FEATURE_NAMES:
            frame[column] = produced[column].to_numpy()[row_indices]
        frame.attrs.update(produced.attrs)
        original_frame = frame.copy(deep=True)
        result = predict({"000001.SZ": frame}, as_of=str(prices["date"].iloc[-1].date()), owned=owned)
        assert result["diagnostics"]["sector_calibration_binding"]["status"] == "legacy_external_input"
        assert result["diagnostics"]["sector_calibration_binding"]["model_version_id"] == f"sector_env_{expected_high}"
        assert result["diagnostics"]["sector_calibration_binding"]["heat_strength_high"] == expected_high
        assert result["diagnostics"]["sector_calibration_binding"]["heat_strength_low"] == -0.2
        pd.testing.assert_frame_equal(frame, original_frame)
        env = captured["envs"][-1]._get_or_create_symbol_env("000001.SZ")
        np.testing.assert_array_equal(env.data["sector_heat_level_code"], original_frame["sector_heat_level_code"])
        return captured["observations"][-1].copy()

    scope = freeze_sector_env_calibration_snapshot() if freeze_inputs else nullcontext()
    with scope:
        first = produce_and_predict(0.2)
        _write_sector_calibration(latest, high=0.8)
        second = produce_and_predict(0.2 if freeze_inputs else 0.8)

    assert producers[0].loc[pd.Timestamp("2026-02-27"), "sector_heat_level_code"] == 1.0
    assert producers[1].loc[pd.Timestamp("2026-02-27"), "sector_heat_level_code"] == (1.0 if freeze_inputs else 0.0)
    assert np.array_equal(first, second) is freeze_inputs
    pd.testing.assert_frame_equal(
        producers[0][list(D1_SECTOR_FEATURE_NAMES)].drop(columns="sector_heat_level_code"),
        producers[1][list(D1_SECTOR_FEATURE_NAMES)].drop(columns="sector_heat_level_code"),
    )
    third = produce_and_predict(0.8)
    assert producers[2].loc[pd.Timestamp("2026-02-27"), "sector_heat_level_code"] == 0.0
    assert not np.array_equal(first, third)
    assert captured["live_states"][0] == captured["live_states"][1] == captured["live_states"][2]
    pd.testing.assert_frame_equal(prices, original_prices)
    assert json.dumps(owned, sort_keys=True) == original_owned


def test_public_serving_sector_calibration_binding_overrides_upstream_code_and_ignores_latest(serving_date_contract, monkeypatch):
    from zservices.sector import sector_feature_provider as sector

    predict, captured = serving_date_contract
    captured["meta_overrides"] = _serving_sector_calibration_meta()
    frame = _build_price_df([10.0 + i / 10.0 for i in range(80)])
    frame["sector_heat_strength"] = np.resize(np.asarray([0.35, 0.25, -0.25, 0.3, -0.2, np.nan]), len(frame))
    frame["sector_heat_level_code"] = -7.0
    original = frame.copy(deep=True)
    monkeypatch.setattr(sector, "load_sector_env_calibration_snapshot", lambda **_: {
        "ready": True, "calibration": {"heat_strength_high": 0.1, "heat_strength_low": -0.1},
    })
    first = predict({"AAA.SZ": frame})
    binding = first["diagnostics"]["sector_calibration_binding"]
    assert binding["status"] == "bound"
    assert binding["binding_version"] == RL_SECTOR_CALIBRATION_BINDING_VERSION
    assert binding["heat_strength_high"] == pytest.approx(0.3)
    assert binding["heat_strength_low"] == pytest.approx(-0.2)
    env = captured["envs"][-1]
    bound = env._get_or_create_symbol_env("AAA.SZ").data
    strength = bound["sector_heat_strength"]
    expected = pd.Series(np.nan, index=bound.index, dtype=float)
    expected.loc[strength.notna()] = 0.0
    expected.loc[strength >= 0.3] = 1.0
    expected.loc[strength <= -0.2] = -1.0
    pd.testing.assert_series_equal(bound["sector_heat_level_code"], expected, check_names=False)
    assert bound.loc[strength.isna(), "sector_heat_level_code"].isna().all()
    assert np.isfinite(captured["observations"][-1]).all()
    np.testing.assert_array_equal(captured["observations"][-1], env._build_state())
    pd.testing.assert_frame_equal(frame, original)

    # Mutating the returned environment copy cannot contaminate the next call.
    bound["sector_heat_level_code"] = 99.0
    monkeypatch.setattr(sector, "load_sector_env_calibration_snapshot", lambda **_: {
        "ready": True, "calibration": {"heat_strength_high": 0.9, "heat_strength_low": -0.9},
    })
    second = predict({"AAA.SZ": frame})
    assert second["rows"] == first["rows"]
    np.testing.assert_array_equal(captured["observations"][-1], captured["observations"][-2])
    pd.testing.assert_frame_equal(frame, original)


def test_public_serving_sector_calibration_binding_missing_strength_fails_then_recovers(serving_date_contract):
    from zservices.training.rl_serving_runtime import TraderRlServingRuntimeError

    predict, captured = serving_date_contract
    captured["meta_overrides"] = _serving_sector_calibration_meta()
    frame = _build_price_df([10.0] * 80)
    frame["sector_heat_level_code"] = 0.0
    original = frame.copy(deep=True)
    with pytest.raises(TraderRlServingRuntimeError, match="sector.*strength"):
        predict({"AAA.SZ": frame})
    assert not captured["observations"]
    pd.testing.assert_frame_equal(frame, original)
    frame["sector_heat_strength"] = 0.4
    assert predict({"AAA.SZ": frame})["status"] == "ready"
    assert (captured["envs"][-1]._get_or_create_symbol_env("AAA.SZ").data["sector_heat_level_code"] == 1.0).all()


@pytest.mark.parametrize("version", ["unknown_binding_v999", 0, False, None, ""])
def test_public_serving_sector_calibration_binding_rejects_unknown_version(serving_date_contract, version):
    from zservices.training.rl_serving_runtime import TraderRlServingRuntimeError

    predict, captured = serving_date_contract
    captured["meta_overrides"] = _serving_sector_calibration_meta(binding_version=version)
    frame = _build_price_df([10.0] * 80)
    frame["sector_heat_strength"] = 0.4
    with pytest.raises(TraderRlServingRuntimeError, match="sector.*binding.*version"):
        predict({"AAA.SZ": frame})
    assert not captured["observations"]


@pytest.mark.parametrize("mode", ["legacy", "legacy_unbound"])
@pytest.mark.parametrize("latest_state", ["invalid_threshold", "loader_error"])
def test_public_serving_sector_calibration_binding_legacy_does_not_load_latest(
    serving_date_contract, monkeypatch, mode, latest_state,
):
    from zservices.sector import sector_feature_provider as sector

    predict, captured = serving_date_contract
    meta = _serving_sector_calibration_meta()
    if mode == "legacy":
        meta["sector_features"] = {}
    else:
        meta["sector_features"]["calibration"].pop("binding_version")
    captured["meta_overrides"] = meta
    calls = []

    def load_latest(**_kwargs):
        calls.append(latest_state)
        if latest_state == "loader_error":
            raise RuntimeError("latest calibration must not be loaded for legacy serving")
        return {"ready": True, "calibration": {"heat_strength_high": [0.3], "heat_strength_low": {}}}

    monkeypatch.setattr(sector, "load_sector_env_calibration_snapshot", load_latest)
    frame = _build_price_df([10.0] * 80)
    frame["sector_heat_level_code"] = -0.75
    original = frame.copy(deep=True)
    result = predict({"AAA.SZ": frame})
    assert result["status"] == "ready"
    assert calls == []
    assert result["diagnostics"]["sector_calibration_binding"] == {
        "status": "legacy_external_input", "binding_version": "legacy_runtime_snapshot",
    }
    bound = captured["envs"][-1]._get_or_create_symbol_env("AAA.SZ").data
    assert (bound["sector_heat_level_code"] == -0.75).all()
    assert "sector_heat_strength" not in bound.columns
    pd.testing.assert_frame_equal(frame, original)


@pytest.mark.parametrize("mode", ["disabled", "raw7", "legacy", "legacy_unbound"])
def test_public_serving_sector_calibration_binding_preserves_bypass_and_legacy_inputs(serving_date_contract, mode):
    predict, captured = serving_date_contract
    meta = _serving_sector_calibration_meta(binding_version="unknown_binding_v999")
    if mode == "disabled":
        meta["enable_sector_features"] = False
    elif mode == "raw7":
        meta["enable_sector_raw_facts"] = True
    elif mode == "legacy_unbound":
        meta["sector_features"]["calibration"].pop("binding_version")
    else:
        meta["sector_features"] = {}
    captured["meta_overrides"] = meta
    frame = _build_price_df([10.0] * 80)
    frame["sector_heat_level_code"] = -0.75
    original = frame.copy(deep=True)
    result = predict({"AAA.SZ": frame})
    assert result["status"] == "ready"
    bound = captured["envs"][-1]._get_or_create_symbol_env("AAA.SZ").data
    expected_status = "unused" if mode in {"disabled", "raw7"} else "legacy_external_input"
    assert result["diagnostics"]["sector_calibration_binding"]["status"] == expected_status
    if mode in {"legacy", "legacy_unbound"}:
        assert result["diagnostics"]["sector_calibration_binding"] == {
            "status": "legacy_external_input", "binding_version": "legacy_runtime_snapshot",
        }
    assert (bound["sector_heat_level_code"] == -0.75).all()
    assert "sector_heat_strength" not in bound.columns
    pd.testing.assert_frame_equal(frame, original)


def test_public_serving_uses_as_of_observation_and_valuation_without_future_or_input_mutation(serving_date_contract):
    from zservices.training.rl_serving_runtime_observation import apply_live_state_to_seat_env

    predict, captured = serving_date_contract
    frame = _build_price_df([10.0 + i * i / 100.0 for i in range(80)])
    frame["rsi14"] = np.linspace(10.0, 90.0, len(frame))
    original = frame.copy(deep=True)
    owned = {"AAA.SZ": {"shares_total": 100.0, "sellable_shares": 100.0, "avg_cost": 10.0}}
    result = predict({"AAA.SZ": frame.iloc[::-1]}, owned=owned)
    assert result["status"] == "ready"
    env = captured["envs"][-1]
    view = env._get_or_create_symbol_env("AAA.SZ")
    as_of = pd.Timestamp("2026-04-03")
    expected_close = float(frame.loc[frame["date"] == as_of, "close"].iloc[0])
    assert len(view.data) > 20
    assert view.data.index.max() == as_of
    assert env._get_step_date(env=view, current_step=env._current_step, for_trade=False) == as_of
    assert env._get_step_date(env=view, current_step=env._current_step, for_trade=True) is None
    assert env._get_step_price(env=view, current_step=env._current_step, for_trade=False) == pytest.approx(expected_close)
    live = captured["live_states"][-1]
    assert live["total_capital_estimate"] == pytest.approx(10_000.0 + 100.0 * expected_close)
    assert live["position_rows"]["AAA.SZ"]["current_position_ratio"] == pytest.approx(
        100.0 * expected_close / live["total_capital_estimate"]
    )
    np.testing.assert_allclose(captured["observations"][-1], env._build_state())
    apply_live_state_to_seat_env(env=env, live_state=live, current_step=0)
    assert not np.allclose(captured["observations"][-1], env._build_state())
    pd.testing.assert_frame_equal(frame, original)

    causal = frame.loc[frame["date"] <= as_of].copy()
    repeated = predict({"AAA.SZ": causal}, owned=owned)
    assert repeated["rows"] == result["rows"]
    np.testing.assert_array_equal(captured["observations"][-1], captured["observations"][-2])


def test_public_serving_aligns_different_starts_and_missing_day_before_observation(serving_date_contract):
    predict, captured = serving_date_contract
    first = _build_price_df([10.0 + i / 10.0 for i in range(80)])
    first["trade_date"] = first["date"]
    second = _build_price_df([20.0 + i / 10.0 for i in range(80)]).iloc[8:].copy()
    second["trade_date"] = second["date"]
    missing = pd.Timestamp("2026-03-30")
    second = second.loc[second["date"] != missing]
    originals = {"AAA.SZ": first.copy(deep=True), "BBB.SZ": second.copy(deep=True)}
    predict({"AAA.SZ": first, "BBB.SZ": second})
    env = captured["envs"][-1]
    frames = [env._get_or_create_symbol_env(symbol).data for symbol in ("AAA.SZ", "BBB.SZ")]
    assert frames[0].index.equals(frames[1].index)
    assert frames[0].index[0] == pd.Timestamp("2026-01-13")
    for frame in frames:
        assert pd.DatetimeIndex(frame["date"]).equals(frame.index)
        assert pd.DatetimeIndex(frame["trade_date"]).equals(frame.index)
        assert frame.index[-1] == pd.Timestamp("2026-04-03")
    assert frames[1].loc[missing, "volume"] == 0.0
    assert not bool(frames[1].loc[missing, "rl_real_trading_bar"])
    for symbol in ("AAA.SZ", "BBB.SZ"):
        view = env._get_or_create_symbol_env(symbol)
        assert env._get_step_date(env=view, current_step=env._current_step, for_trade=False) == pd.Timestamp("2026-04-03")
    np.testing.assert_array_equal(captured["observations"][-1], env._build_state())
    pd.testing.assert_frame_equal(first, originals["AAA.SZ"])
    pd.testing.assert_frame_equal(second, originals["BBB.SZ"])


def test_public_serving_marks_missing_request_day_as_nontradable_and_keeps_last_real_valuation(serving_date_contract):
    predict, captured = serving_date_contract
    first = _build_price_df([10.0 + i / 10.0 for i in range(80)])
    second = _build_price_df([20.0 + i / 10.0 for i in range(80)])
    as_of = pd.Timestamp("2026-04-03")
    second = second.loc[second["date"] < as_of].copy()
    second["trade_date"] = second["date"]
    last_real_close = float(second["close"].iloc[-1])
    original = second.copy(deep=True)
    owned = {"BBB.SZ": {"shares_total": 100.0, "sellable_shares": 100.0, "avg_cost": 20.0}}
    assert predict({"AAA.SZ": first, "BBB.SZ": second}, owned=owned)["status"] == "ready"
    env = captured["envs"][-1]
    view = env._get_or_create_symbol_env("BBB.SZ")
    assert view.data.index[-1] == as_of
    row = view.data.loc[as_of]
    assert row["date"] == as_of
    assert row["trade_date"] == as_of
    assert row["volume"] == 0.0
    assert not bool(row["rl_real_trading_bar"])
    assert row["close"] == pytest.approx(last_real_close)
    assert env._get_step_price(env=view, current_step=env._current_step, for_trade=False) == pytest.approx(last_real_close)
    live = captured["live_states"][-1]
    assert live["total_capital_estimate"] == pytest.approx(10_000.0 + 100.0 * last_real_close)
    assert live["position_rows"]["BBB.SZ"]["current_position_ratio"] == pytest.approx(
        100.0 * last_real_close / live["total_capital_estimate"]
    )
    pd.testing.assert_frame_equal(second, original)


@pytest.mark.parametrize("case", ["unavailable", "missing_as_of"])
def test_public_serving_rejects_unavailable_or_incomplete_calendar(serving_date_contract, monkeypatch, case):
    from zservices.training import rl_serving_runtime_observation as observation
    from zservices.training.rl_serving_runtime import TraderRlServingRuntimeError

    predict, captured = serving_date_contract
    as_of = pd.Timestamp("2026-04-03")

    def calendar(*, symbol_map):
        if case == "unavailable":
            return pd.DataFrame(), {"status": "blocked", "reason": "test_calendar_unavailable"}
        start = min(frame.index.min() for frame in symbol_map.values())
        return pd.DataFrame(index=pd.bdate_range(start, as_of - pd.Timedelta(days=1))), {"status": "ready"}

    monkeypatch.setattr(observation, "_build_training_market_calendar_frame", calendar)
    reason = "serving_calendar_unavailable" if case == "unavailable" else "serving_request_date_market_data_unavailable"
    with pytest.raises(TraderRlServingRuntimeError, match=reason):
        predict({"AAA.SZ": _build_price_df([10.0] * 80)})
    assert not captured["observations"]
    assert not captured["envs"]


@pytest.mark.parametrize("rows", [20, 19])
def test_public_serving_requires_full_observation_window(serving_date_contract, rows):
    from zservices.training.rl_serving_runtime import TraderRlServingRuntimeError

    predict, captured = serving_date_contract
    frame = _build_price_df([10.0] * rows)
    as_of = frame["date"].iloc[-1].date().isoformat()
    if rows == 20:
        assert predict({"AAA.SZ": frame}, as_of=as_of)["status"] == "ready"
        assert captured["envs"][-1]._current_step == 0
    else:
        with pytest.raises(TraderRlServingRuntimeError, match="serving_observation_window_insufficient"):
            predict({"AAA.SZ": frame}, as_of=as_of)
        assert not captured["observations"]


@pytest.mark.parametrize("case, reason", [
    ("missing", "serving_symbol_trade_date_missing"),
    ("invalid", "serving_symbol_trade_date_invalid"),
    ("column_conflict", "serving_symbol_trade_date_conflict"),
    ("index_conflict", "serving_symbol_trade_date_conflict"),
    ("duplicate", "serving_symbol_trade_date_duplicate"),
    ("old", "serving_request_date_market_data_unavailable"),
    ("empty", "no_active_symbols_for_rl_serving"),
])
def test_public_serving_date_failure_then_valid_retry_is_idempotent(serving_date_contract, case, reason):
    from zservices.training.rl_serving_runtime import TraderRlServingRuntimeError

    predict, captured = serving_date_contract
    valid = _build_price_df([10.0 + i / 10.0 for i in range(80)])
    bad = valid.copy(deep=True)
    if case == "missing":
        bad = bad.drop(columns="date")
    elif case == "invalid":
        bad["date"] = bad["date"].astype(str)
        bad.loc[0, "date"] = "invalid"
    elif case == "column_conflict":
        bad["trade_date"] = bad["date"] + pd.Timedelta(days=1)
    elif case == "index_conflict":
        bad.index = pd.DatetimeIndex(bad["date"] + pd.Timedelta(days=1))
    elif case == "duplicate":
        bad.loc[1, "date"] = bad.loc[0, "date"]
    elif case == "old":
        bad = bad.loc[bad["date"] < pd.Timestamp("2026-04-03")]
    elif case == "empty":
        bad = bad.iloc[:0]
    original = bad.copy(deep=True)
    with pytest.raises(TraderRlServingRuntimeError, match=reason):
        predict({"AAA.SZ": bad})
    assert not captured["observations"]
    pd.testing.assert_frame_equal(bad, original)
    first = predict({"AAA.SZ": valid})
    second = predict({"AAA.SZ": valid})
    assert second["rows"] == first["rows"]
    np.testing.assert_array_equal(captured["observations"][-1], captured["observations"][-2])


class _PredictTraderRlTargetRowsKwargs(TypedDict):
    trader_type: str
    as_of_date: str
    ranked_symbols: list[str]
    effective_scores: dict[str, float]
    selection_scores_raw: dict[str, float]
    symbol_to_df: dict[str, pd.DataFrame]
    portfolio_context: dict[str, Any] | None
    owned_symbol_positions: dict[str, dict[str, Any]] | None
    registry_path: str


def test_rl_serving_formal_entry_signature_excludes_final_decision_fields() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_trader_rl_serving as serving_mod,
    )
    from zservices.training import rl_serving_runtime as runtime_mod, rl_serving_runtime_observation as observation_mod

    runtime_params = set(inspect.signature(runtime_mod.predict_trader_rl_target_rows).parameters.keys())
    observation_params = set(inspect.signature(observation_mod.build_live_seat_runtime_state).parameters.keys())
    serving_params = set(inspect.signature(serving_mod.build_trader_signals_from_rl_serving).parameters.keys())

    required_runtime_fields = {
        "trader_type",
        "as_of_date",
        "ranked_symbols",
        "effective_scores",
        "selection_scores_raw",
        "symbol_to_df",
        "portfolio_context",
        "owned_symbol_positions",
        "registry_path",
    }
    assert required_runtime_fields.issubset(runtime_params)
    assert {"ranked_symbols", "symbol_to_df", "portfolio_context", "owned_symbol_positions"}.issubset(observation_params)
    assert {
        "ranked_symbols",
        "selection_scores_raw",
        "effective_scores",
        "symbol_to_df",
        "portfolio_context",
        "owned_symbol_positions",
    }.issubset(serving_params)

    forbidden_keywords = (
        "promotion",
        "team_gate",
        "market_env_bias",
        "capital_scale",
        "execution_gate",
        "profitability_gate",
    )
    for params in (runtime_params, observation_params, serving_params):
        for key in params:
            normalized = str(key).strip().lower()
            assert all(token not in normalized for token in forbidden_keywords), normalized

    disallowed_post_processed_fields = {
        "budget_block_reason",
        "desired_delta_position",
        "final_target_position",
        "orders",
        "policy_entry_score",
        "scheduled_target_today",
        "seat_action_mode",
        "seat_budget_ok",
    }
    assert runtime_params.isdisjoint(disallowed_post_processed_fields)
    assert observation_params.isdisjoint(disallowed_post_processed_fields)
    assert serving_params.isdisjoint(disallowed_post_processed_fields)


def test_live_seat_runtime_state_ignores_terminal_fields_in_owned_positions() -> None:
    from zservices.training.rl_serving_runtime_observation import build_live_seat_runtime_state

    out = build_live_seat_runtime_state(
        trader_type="stable",
        as_of_date="2026-04-03",
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
        ranked_symbols=["AAA.SZ"],
        owned_symbol_positions={
            "AAA.SZ": {
                "shares_total": 100.0,
                "sellable_shares": 80.0,
                "locked_shares_today": 20.0,
                "avg_cost": 9.0,
                "posterior_scale": 1.05,
                "posterior_shrink": 0.9,
                "position_sizing": {"mode_effective": "bayes_kelly"},
                "policy_entry_score": 0.7,
                "final_target_position": 0.12,
                "desired_delta_position": 0.07,
                "orders": [{"symbol": "AAA.SZ", "action": "sell"}],
                "scheduled_target_today": 0.0,
                "reward": 1.0,
                "observation": {"leak": True},
                "action_space": ["hold", "sell"],
                "training_label": "leaked_label",
                "serving_default_inputs": {"schema": "leaked"},
            }
        },
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "deployable_cash": 9000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 9000.0,
                        "committed_capital": 1000.0,
                    }
                }
            }
        },
        seat_symbol_count=1,
    )

    assert out["status"] == "ready"
    position_rows = _require_json_dict(out["position_rows"])
    row = _require_json_dict(position_rows["AAA.SZ"])
    assert row == {
        "symbol": "AAA.SZ",
        "shares_total": 100.0,
        "sellable_shares": 80.0,
        "locked_shares_today": 20.0,
        "avg_cost": 9.0,
        "last_price": 10.0,
        "market_value": 1000.0,
        "current_position_ratio": 0.1,
        "has_position": True,
        "purchase_lots": [],
    }
    assert out["positions"] == {"AAA.SZ": 100.0}
    assert out["avg_costs"] == {"AAA.SZ": 9.0}


def test_live_seat_runtime_state_fails_closed_when_held_symbol_market_data_missing() -> None:
    from zservices.training.rl_serving_runtime_observation import build_live_seat_runtime_state

    out = build_live_seat_runtime_state(
        trader_type="stable",
        as_of_date="2026-04-03",
        symbol_to_df={"BBB.SZ": _build_price_df([20.0] * 80)},
        ranked_symbols=["BBB.SZ"],
        owned_symbol_positions={
            "AAA.SZ": {
                "shares_total": 100.0,
                "sellable_shares": 100.0,
                "locked_shares_today": 0.0,
                "avg_cost": 9.0,
            }
        },
        portfolio_context={},
        seat_symbol_count=2,
    )

    assert out == {
        "status": "error",
        "reason": "held_symbol_market_data_missing",
        "held_symbols_missing_market_data": ["AAA.SZ"],
    }


def test_live_seat_runtime_state_orders_holdings_by_earliest_open_lot() -> None:
    from zservices.training.rl_serving_runtime_observation import build_live_seat_runtime_state

    out = build_live_seat_runtime_state(
        trader_type="trend",
        as_of_date="2026-08-04",
        symbol_to_df={
            "000001.SZ": _build_price_df([10.0] * 80),
            "000002.SZ": _build_price_df([20.0] * 80),
        },
        ranked_symbols=["000001.SZ", "000002.SZ"],
        owned_symbol_positions={
            "000001.SZ": {
                "shares_total": 100.0,
                "sellable_shares": 100.0,
                "avg_cost": 9.0,
                "purchase_lots": [{"buy_date": "2026-08-03", "quantity": 100.0}],
            },
            "000002.SZ": {
                "shares_total": 100.0,
                "sellable_shares": 100.0,
                "avg_cost": 18.0,
                "purchase_lots": [{"buy_date": "2026-07-30", "quantity": 100.0}],
            },
        },
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "trend": {
                        "deployable_cash": 10_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 10_000.0,
                        "committed_capital": 3_000.0,
                    }
                }
            }
        },
        seat_symbol_count=2,
    )

    assert out["status"] == "ready"
    assert out["active_symbols"] == ["000002.SZ", "000001.SZ"]
    assert _require_json_dict(out.get("projection"))["held_symbols"] == [
        "000002.SZ",
        "000001.SZ",
    ]


def test_live_seat_runtime_research_budget_filter_preserves_holdings_and_selector_order() -> None:
    from zservices.training.rl_serving_runtime_observation import build_live_seat_runtime_state

    out = build_live_seat_runtime_state(
        trader_type="stable",
        as_of_date="2026-04-03",
        symbol_to_df={
            "HELD.SZ": _build_price_df([30.0] * 80),
            "EXPENSIVE.SZ": _build_price_df([600.0] * 80),
            "AFFORDABLE.SZ": _build_price_df([20.0] * 80),
        },
        ranked_symbols=["EXPENSIVE.SZ", "AFFORDABLE.SZ"],
        owned_symbol_positions={
            "HELD.SZ": {
                "shares_total": 100.0,
                "sellable_shares": 100.0,
                "locked_shares_today": 0.0,
                "avg_cost": 25.0,
            }
        },
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "deployable_cash": 5_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 5_000.0,
                        "committed_capital": 3_000.0,
                    }
                }
            }
        },
        seat_symbol_count=2,
        research_candidate_budget_filter={
            "enabled": True,
            "training_release_lane": "research_only",
            "registry_write_enabled": False,
            "registry_path_name": "trader_rl_serving_registry_override.json",
        },
    )

    assert out["status"] == "ready"
    assert out["active_symbols"] == ["HELD.SZ", "AFFORDABLE.SZ"]
    filter_diag = _require_json_dict(out["research_candidate_budget_filter"])
    assert filter_diag["status"] == "ready"
    assert filter_diag["budget"] == 5_000.0
    excluded = _require_object_list(filter_diag["excluded_preview"])
    assert _require_json_dict(excluded[0])["reason"] == "candidate_one_lot_exceeds_budget"


@pytest.mark.parametrize("enabled", [True, False])
def test_research_budget_filter_uses_star_minimum_without_changing_formal_candidates(enabled: bool) -> None:
    from zservices.training.rl_serving_runtime_observation import _apply_research_candidate_budget_filter

    ranked = ["688601.SH", "000001.SZ"]
    kept, diagnostic = _apply_research_candidate_budget_filter(
        ranked_symbols=ranked, available_symbols=set(ranked), held_symbols=[],
        last_prices={symbol: 10.0 for symbol in ranked}, approved_buying_power=1_500.0,
        deployable_cash=1_500.0,
        research_filter={"enabled": enabled, "training_release_lane": "research_only",
                         "registry_write_enabled": False,
                         "registry_path_name": "trader_rl_serving_registry_override.json"},
    )
    assert kept == (["000001.SZ"] if enabled else ranked)
    if enabled:
        from share.contracts.trading_signal_contracts import BUY_QUANTITY_CONTRACT_VERSION

        assert "lot_size" not in diagnostic
        assert diagnostic["buy_quantity_contract_version"] == BUY_QUANTITY_CONTRACT_VERSION
        rows = _require_object_list(diagnostic["excluded_preview"])
        assert _require_json_dict(rows[0])["one_lot_notional"] == 2_000.0


def test_live_seat_runtime_research_budget_filter_fails_closed_without_budget() -> None:
    from zservices.training.rl_serving_runtime_observation import build_live_seat_runtime_state

    out = build_live_seat_runtime_state(
        trader_type="stable",
        as_of_date="2026-04-03",
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
        ranked_symbols=["AAA.SZ"],
        owned_symbol_positions={},
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "deployable_cash": 0.0,
                        "approved_buying_power": 0.0,
                    }
                }
            }
        },
        seat_symbol_count=1,
        research_candidate_budget_filter={
            "enabled": True,
            "training_release_lane": "research_only",
            "registry_write_enabled": False,
            "registry_path_name": "trader_rl_serving_registry_override.json",
        },
    )

    assert out["status"] == "error"
    assert out["reason"] == "research_candidate_budget_missing"


def test_rl_serving_runtime_fail_closed_when_held_symbols_exceed_seat_capacity(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "trend", "artifact_id": "artifact-demo"},
            "meta": {"enable_stock_behavior_features": False},
            "signature": {},
            "manifest_path": "runtime_data/training_runs/demo/manifest.json",
            "observation_contract": {"feature_count": 10},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 1,
            "seat_target_position_buckets": [0.0, 0.5, 1.0],
            "model": object(),
        },
    )

    symbol_to_df = {
        "AAA.SZ": _build_price_df([10.0] * 80),
        "BBB.SZ": _build_price_df([20.0] * 80),
    }
    portfolio_context = {
        "seat_state_snapshot": {
            "seats": {
                "trend": {
                    "deployable_cash": 90_000.0,
                    "reserved_cash": 0.0,
                    "approved_buying_power": 90_000.0,
                    "committed_capital": 10_000.0,
                }
            }
        }
    }

    with pytest.raises(mod.TraderRlServingRuntimeError, match="held_symbols_exceed_seat_capacity"):
        mod.predict_trader_rl_target_rows(
            trader_type="trend",
            as_of_date="2026-04-03",
            ranked_symbols=["AAA.SZ", "BBB.SZ"],
            effective_scores={"AAA.SZ": 1.0, "BBB.SZ": 0.8},
            selection_scores_raw={"AAA.SZ": 0.2, "BBB.SZ": 0.1},
            symbol_to_df=symbol_to_df,
            portfolio_context=portfolio_context,
            owned_symbol_positions={
                "AAA.SZ": {"shares_total": 100.0, "sellable_shares": 100.0, "locked_shares_today": 0.0, "avg_cost": 9.0},
                "BBB.SZ": {"shares_total": 100.0, "sellable_shares": 100.0, "locked_shares_today": 0.0, "avg_cost": 19.0},
            },
            registry_path="runtime_data/trader_rl_incumbent_registry.json",
        )


def test_rl_serving_runtime_builds_live_target_rows(
    monkeypatch, local_serving_calendar,
) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "trend", "artifact_id": "artifact-demo"},
            "meta": {"enable_stock_behavior_features": False},
            "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
            "manifest_path": "runtime_data/training_runs/demo/manifest.json",
            "observation_contract": {"feature_count": 10},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 2,
            "seat_symbol_count_source": "incumbent_signature",
            "seat_symbol_count_source_semantics": "formal_signature",
            "seat_target_position_buckets": [0.0, 0.5, 1.0],
            "model": object(),
        },
    )
    monkeypatch.setattr(
        mod,
        "_predict_live_target_position_ratios",
        lambda **kwargs: {
            "status": "ready",
            "observation_feature_count": 10,
            "slot_rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position_ratio_raw": 0.8,
                    "target_position": 0.08,
                    "runtime_max_position_size": 0.1,
                    "target_bucket_id": None,
                },
                {
                    "symbol": "BBB.SZ",
                    "slot_index": 1,
                    "target_position_ratio_raw": 0.3,
                    "target_position": 0.03,
                    "runtime_max_position_size": 0.1,
                    "target_bucket_id": None,
                },
            ],
        },
    )

    out = mod.predict_trader_rl_target_rows(
        trader_type="trend",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ", "BBB.SZ"],
        effective_scores={"AAA.SZ": 1.0, "BBB.SZ": 0.7},
        selection_scores_raw={"AAA.SZ": 0.4, "BBB.SZ": 0.2},
        symbol_to_df={
            "AAA.SZ": _build_price_df([10.0] * 80),
            "BBB.SZ": _build_price_df([20.0] * 80),
        },
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "trend": {
                        "deployable_cash": 90_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 90_000.0,
                        "committed_capital": 10_000.0,
                        "feature_snapshot": {"reserved_cash_ratio": 0.15},
                    }
                }
            }
        },
        owned_symbol_positions={
            "AAA.SZ": {
                "shares_total": 500.0,
                "sellable_shares": 500.0,
                "locked_shares_today": 0.0,
                "avg_cost": 9.0,
            }
        },
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
    )

    assert out["status"] == "ready"
    rows = _require_json_rows(out["rows"])
    assert len(rows) == 2
    by_symbol = {str(row["symbol"]): row for row in rows}
    assert by_symbol["AAA.SZ"]["action_hint"] == "buy"
    assert abs(_require_float(by_symbol["AAA.SZ"]["current_position"]) - 0.05) < 1e-9
    assert abs(_require_float(by_symbol["AAA.SZ"]["delta_target_position"]) - 0.03) < 1e-9
    assert bool(by_symbol["AAA.SZ"]["seat_budget_ok"]) is True
    assert str(by_symbol["AAA.SZ"]["seat_action_mode"]) == "active_buy"
    assert _require_float(by_symbol["AAA.SZ"]["cash_reserve_ratio_hint"]) == 0.15
    assert abs(_require_float(by_symbol["AAA.SZ"]["local_urgency_before_rebalance_scheduler"]) - 0.655) < 1e-9
    assert str(by_symbol["AAA.SZ"]["local_urgency_source"]) == "rl_target_gap_v1"
    assert "urgency" not in by_symbol["AAA.SZ"]
    assert "urgency_source" not in by_symbol["AAA.SZ"]
    assert by_symbol["AAA.SZ"]["budget_block_reason"] is None
    assert by_symbol["BBB.SZ"]["action_hint"] == "buy"
    assert _require_float(by_symbol["BBB.SZ"]["target_position"]) == 0.03
    diagnostics = _require_json_dict(out["diagnostics"])
    action_counts = _require_json_dict(diagnostics["action_counts"])
    seat_action_mode_counts = _require_json_dict(diagnostics["seat_action_mode_counts"])
    projection = _require_json_dict(diagnostics["projection"])
    assert list(action_counts.items()) == [("buy", 2), ("reduce", 0), ("sell", 0), ("hold", 0)]
    assert list(seat_action_mode_counts.items()) == [
        ("active_buy", 2), ("limited_buy", 0), ("blocked", 0),
        ("held_keep", 0), ("held_reduce", 0), ("held_exit", 0),
    ]
    assert projection["projected_symbol_count"] == 2
    assert diagnostics["seat_symbol_count_source"] == "incumbent_signature"
    assert diagnostics["seat_symbol_count_source_semantics"] == "formal_signature"
    assert projection["projection_loss_status"] == "no_ranked_projection_loss"


def test_rl_serving_runtime_records_projection_loss_diagnostics(
    monkeypatch, local_serving_calendar,
) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "trend", "artifact_id": "artifact-demo"},
            "meta": {"enable_stock_behavior_features": False},
            "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
            "manifest_path": "runtime_data/training_runs/demo/manifest.json",
            "observation_contract": {"feature_count": 10},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 1,
            "seat_symbol_count_source": "incumbent_signature",
            "seat_target_position_buckets": [0.0, 0.5, 1.0],
            "model": object(),
        },
    )
    monkeypatch.setattr(
        mod,
        "_predict_live_target_position_ratios",
        lambda **kwargs: {
            "status": "ready",
            "observation_feature_count": 10,
            "slot_rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position_ratio_raw": 0.8,
                    "target_position": 0.08,
                    "runtime_max_position_size": 0.1,
                    "target_bucket_id": None,
                },
            ],
        },
    )

    out = mod.predict_trader_rl_target_rows(
        trader_type="trend",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ", "BBB.SZ"],
        effective_scores={"AAA.SZ": 0.8, "BBB.SZ": 0.9},
        selection_scores_raw={"AAA.SZ": 0.3, "BBB.SZ": 0.4},
        symbol_to_df={
            "AAA.SZ": _build_price_df([10.0] * 80),
            "BBB.SZ": _build_price_df([20.0] * 80),
        },
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "trend": {
                        "deployable_cash": 90_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 90_000.0,
                        "committed_capital": 10_000.0,
                    }
                }
            }
        },
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
    )

    diagnostics = _require_json_dict(out.get("diagnostics"))
    projection = _require_json_dict(diagnostics.get("projection"))
    assert projection["dropped_ranked_symbol_count"] == 1
    assert projection["projection_loss_status"] == "seat_blocking_new_candidates"
    assert projection["dropped_ranked_symbols_sample"] == ["BBB.SZ"]
    assert abs(_require_float(projection["dropped_ranked_score_sum"]) - 0.9) < 1e-9


def test_rl_serving_runtime_converts_seat_local_targets_to_account_ratios_and_limits_buy_delta(
    monkeypatch, local_serving_calendar,
) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "trend", "artifact_id": "artifact-demo"},
            "meta": {"enable_stock_behavior_features": False},
            "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
            "manifest_path": "runtime_data/training_runs/demo/manifest.json",
            "observation_contract": {"feature_count": 10},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 1,
            "seat_target_position_buckets": [0.0, 0.5, 1.0],
            "model": object(),
        },
    )
    monkeypatch.setattr(
        mod,
        "_predict_live_target_position_ratios",
        lambda **kwargs: {
            "status": "ready",
            "observation_feature_count": 10,
            "slot_rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position_ratio_raw": 1.0,
                    "target_position": 0.4,
                    "runtime_max_position_size": 0.4,
                    "target_bucket_id": None,
                },
                {
                    "symbol": "BBB.SZ",
                    "slot_index": 1,
                    "target_position_ratio_raw": 1.0,
                    "target_position": 0.4,
                    "runtime_max_position_size": 0.4,
                    "target_bucket_id": None,
                }
            ],
        },
    )

    def _portfolio_context(*, deployable_cash: float, status: str) -> dict[str, object]:
        def _seat(total_capital: float) -> dict[str, object]:
            return {"feature_snapshot": {"total_capital_estimate": total_capital}}

        return {
            "seat_state_snapshot": {
                "seats": {
                    "trend": {
                        **_seat(45_000.0),
                        "status": status,
                        "deployable_cash": deployable_cash,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 45_000.0,
                        "committed_capital": 0.0,
                    },
                    "stable": _seat(55_000.0),
                    "opportunistic": _seat(55_000.0),
                    "explorer": _seat(45_000.0),
                }
            }
        }

    full_budget = mod.predict_trader_rl_target_rows(
        trader_type="trend",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ", "BBB.SZ"],
        effective_scores={"AAA.SZ": 1.0, "BBB.SZ": 0.9},
        selection_scores_raw={"AAA.SZ": 0.4, "BBB.SZ": 0.3},
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80), "BBB.SZ": _build_price_df([10.0] * 80)},
        portfolio_context=_portfolio_context(deployable_cash=45_000.0, status="active"),
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
    )
    full_budget_row = _require_json_rows(full_budget["rows"])[0]
    assert abs(_require_float(full_budget_row["rl_target_position_seat_local"]) - 0.4) < 1e-9
    assert abs(_require_float(full_budget_row["seat_to_account_position_scale"]) - 0.225) < 1e-9
    assert abs(_require_float(full_budget_row["target_position"]) - 0.09) < 1e-9
    assert str(full_budget_row["seat_action_mode"]) == "active_buy"

    constrained = mod.predict_trader_rl_target_rows(
        trader_type="trend",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ", "BBB.SZ"],
        effective_scores={"AAA.SZ": 1.0, "BBB.SZ": 0.9},
        selection_scores_raw={"AAA.SZ": 0.4, "BBB.SZ": 0.3},
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80), "BBB.SZ": _build_price_df([10.0] * 80)},
        portfolio_context=_portfolio_context(deployable_cash=9_000.0, status="limited"),
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
    )
    constrained_rows = _require_json_rows(constrained["rows"])
    constrained_row = constrained_rows[0]
    assert abs(_require_float(constrained_row["seat_buy_delta_scale"]) - 0.25) < 1e-9
    assert abs(_require_float(constrained_row["rl_target_position_seat_local_after_budget"]) - 0.1) < 1e-9
    assert abs(_require_float(constrained_row["target_position"]) - 0.0225) < 1e-9
    assert abs(sum(_require_float(row["rl_target_position_seat_local_after_budget"]) for row in constrained_rows) - 0.2) < 1e-9
    assert str(constrained_row["action_hint"]) == "buy"
    assert str(constrained_row["seat_action_mode"]) == "limited_buy"


def test_equal_seat_explicit_position_scale_is_independent_of_other_seats() -> None:
    from zservices.training import rl_serving_runtime as mod

    context = {
        "seat_state_snapshot": {
            "seats": {
                "stable": {
                    "seat_to_account_position_scale": 0.225,
                    "feature_snapshot": {"total_capital_estimate": 45_000.0},
                },
                "trend": {
                    "feature_snapshot": {"total_capital_estimate": 10_000.0},
                },
                "opportunistic": {
                    "feature_snapshot": {"total_capital_estimate": 80_000.0},
                },
                "explorer": {
                    "feature_snapshot": {"total_capital_estimate": 20_000.0},
                },
            }
        }
    }

    scale, account_total, source = mod._resolve_seat_to_account_position_scale(
        portfolio_context=context,
        trader_type="stable",
        seat_total_capital_estimate=45_000.0,
    )

    assert scale == pytest.approx(0.225)
    assert account_total == pytest.approx(200_000.0)
    assert source == "seat_snapshot_explicit_position_scale"


def test_seat_local_reduce_cannot_reverse_to_account_rebalance_buy(
    monkeypatch, local_serving_calendar,
) -> None:
    """同一标的在统一比例换算后，rebalancer 不得把席位减仓反向为全账户买入。"""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_rebalance_scheduler as scheduler,
    )
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "trend", "artifact_id": "artifact-demo"},
            "meta": {"enable_stock_behavior_features": False},
            "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
            "manifest_path": "runtime_data/training_runs/demo/manifest.json",
            "observation_contract": {"feature_count": 10},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 1,
            "seat_target_position_buckets": [0.0, 0.5, 1.0],
            "model": object(),
        },
    )
    monkeypatch.setattr(
        mod,
        "_predict_live_target_position_ratios",
        lambda **kwargs: {
            "status": "ready",
            "observation_feature_count": 10,
            "slot_rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position_ratio_raw": 0.5,
                    "target_position": 0.2,
                    "runtime_max_position_size": 0.4,
                    "target_bucket_id": None,
                }
            ],
        },
    )
    def _seat() -> JsonDict:
        return {"feature_snapshot": {"total_capital_estimate": 50_000.0}}

    rows = _require_json_rows(
        mod.predict_trader_rl_target_rows(
            trader_type="trend",
            as_of_date="2026-04-03",
            ranked_symbols=["AAA.SZ"],
            effective_scores={"AAA.SZ": 0.9},
            selection_scores_raw={"AAA.SZ": 0.8},
            symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
            portfolio_context={
                "seat_state_snapshot": {
                    "seats": {
                        "trend": {
                            **_seat(),
                            "status": "active",
                            "deployable_cash": 35_000.0,
                            "reserved_cash": 0.0,
                            "approved_buying_power": 35_000.0,
                            "committed_capital": 0.0,
                        },
                        "stable": _seat(),
                        "opportunistic": _seat(),
                        "explorer": _seat(),
                    }
                }
            },
            owned_symbol_positions={
                "AAA.SZ": {
                    "shares_total": 1_500.0,
                    "sellable_shares": 1_500.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 10.0,
                }
            },
            registry_path="runtime_data/trader_rl_incumbent_registry.json",
        )["rows"]
    )
    row = rows[0]
    assert str(row["action_hint"]) == "reduce"
    assert abs(_require_float(row["current_position"]) - 0.075) < 1e-9
    assert abs(_require_float(row["target_position"]) - 0.05) < 1e-9

    _scheduled, diagnostics = scheduler.apply_rebalance_scheduler(
        as_of_date="2026-04-03",
        signals={"AAA.SZ": {**row, "team_score": 0.5}},
        current_position_by_symbol={"AAA.SZ": _require_float(row["current_position"])},
        mode_requested="static_urgency_v1",
        apply_mode_requested="enforce",
        max_trade_fraction_per_day=1.0,
    )
    per_symbol = _require_json_dict(_require_json_dict(diagnostics["per_symbol"])["AAA.SZ"])
    assert _require_float(per_symbol["desired_delta_position"]) < 0.0
    assert _require_float(per_symbol["scheduled_delta_today"]) < 0.0


def test_rl_serving_runtime_explains_budget_block_reason(
    monkeypatch, local_serving_calendar,
) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "trend", "artifact_id": "artifact-demo"},
            "meta": {"enable_stock_behavior_features": False},
            "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
            "manifest_path": "runtime_data/training_runs/demo/manifest.json",
            "observation_contract": {"feature_count": 10},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 1,
            "seat_target_position_buckets": [0.0, 0.5, 1.0],
            "model": object(),
        },
    )
    monkeypatch.setattr(
        mod,
        "_predict_live_target_position_ratios",
        lambda **kwargs: {
            "status": "ready",
            "observation_feature_count": 10,
            "slot_rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position_ratio_raw": 0.8,
                    "target_position": 0.08,
                    "runtime_max_position_size": 0.1,
                    "target_bucket_id": None,
                },
            ],
        },
    )

    out = mod.predict_trader_rl_target_rows(
        trader_type="trend",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ"],
        effective_scores={"AAA.SZ": 1.0},
        selection_scores_raw={"AAA.SZ": 0.4},
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "trend": {
                        "deployable_cash": 0.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 0.0,
                        "committed_capital": 10_000.0,
                    }
                }
            }
        },
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
    )

    row = _require_json_rows(out["rows"])[0]
    assert str(row["action_hint"]) == "hold"
    assert bool(row["seat_budget_ok"]) is False
    assert str(row["seat_action_mode"]) == "blocked"
    assert str(row["budget_block_reason"]) == "approved_buying_power_exhausted+deployable_cash_exhausted"
    assert _require_float(row["local_urgency_before_rebalance_scheduler"]) <= 0.15


def test_selection_scores_raw_shadow_summary_stays_local_and_attributable(
    monkeypatch, local_serving_calendar,
) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "trend", "artifact_id": "artifact-demo"},
            "meta": {"enable_stock_behavior_features": False},
            "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
            "manifest_path": "runtime_data/training_runs/demo/manifest.json",
            "observation_contract": {"feature_count": 10},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 2,
            "seat_symbol_count_source": "incumbent_signature",
            "seat_target_position_buckets": [0.0, 0.5, 1.0],
            "model": object(),
        },
    )
    monkeypatch.setattr(
        mod,
        "_predict_live_target_position_ratios",
        lambda **kwargs: {
            "status": "ready",
            "observation_feature_count": 10,
            "slot_rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position_ratio_raw": 0.8,
                    "target_position": 0.08,
                    "runtime_max_position_size": 0.1,
                    "target_bucket_id": None,
                },
                {
                    "symbol": "BBB.SZ",
                    "slot_index": 1,
                    "target_position_ratio_raw": 0.3,
                    "target_position": 0.03,
                    "runtime_max_position_size": 0.1,
                    "target_bucket_id": None,
                },
            ],
        },
    )

    baseline = mod.predict_trader_rl_target_rows(
        trader_type="trend",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ", "BBB.SZ"],
        effective_scores={"AAA.SZ": 1.0, "BBB.SZ": 0.7},
        selection_scores_raw={"AAA.SZ": 0.4, "BBB.SZ": 0.2},
        symbol_to_df={
            "AAA.SZ": _build_price_df([10.0] * 80),
            "BBB.SZ": _build_price_df([20.0] * 80),
        },
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "trend": {
                        "deployable_cash": 90_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 90_000.0,
                        "committed_capital": 10_000.0,
                    }
                }
            }
        },
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
    )

    summary = mod.build_selection_scores_raw_shadow_summary(
        trader_type="trend",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ", "BBB.SZ"],
        effective_scores={"AAA.SZ": 1.0, "BBB.SZ": 0.7},
        selection_scores_raw={"AAA.SZ": 0.4, "BBB.SZ": 0.2},
        symbol_to_df={
            "AAA.SZ": _build_price_df([10.0] * 80),
            "BBB.SZ": _build_price_df([20.0] * 80),
        },
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "trend": {
                        "deployable_cash": 90_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 90_000.0,
                        "committed_capital": 10_000.0,
                    }
                }
            }
        },
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
        baseline_result=baseline,
    )

    assert str(summary["field_under_test"]) == "selection_scores_raw"
    assert str(summary["shadow_mode"]) == "drop_input_visibility_only"
    assert summary["row_contract_stable"] is True
    assert summary["projection_stable"] is True
    assert summary["action_counts_stable"] is True
    assert summary["seat_action_mode_counts_stable"] is True
    assert summary["local_shadow_passed"] is True
    assert _require_int(summary["difference_symbol_count"]) == 0
    assert str(summary["attribution_hint"]) == "selection_scores_raw_only_affects_diagnostics"


def test_rl_serving_runtime_does_not_mutate_input_symbol_frames(
    monkeypatch, local_serving_calendar,
) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "stable", "artifact_id": "artifact-demo"},
            "meta": {"enable_stock_behavior_features": False},
            "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
            "manifest_path": "runtime_data/training_runs/demo/manifest.json",
            "observation_contract": {"feature_count": 10},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 1,
            "seat_symbol_count_source": "incumbent_signature",
            "seat_target_position_buckets": [0.0, 0.5, 1.0],
            "model": object(),
        },
    )

    def _mutating_predict(**kwargs):
        frames = dict(kwargs.get("symbol_to_df") or {})
        frame = frames["AAA.SZ"]
        frame["market_env_prob_trend_up"] = 1.0
        frame["gap_up_freq_20d"] = 0.1
        return {
            "status": "ready",
            "observation_feature_count": 10,
            "slot_rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position_ratio_raw": 0.99,
                    "target_position": 0.099,
                    "runtime_max_position_size": 0.1,
                    "target_bucket_id": None,
                }
            ],
        }

    monkeypatch.setattr(mod, "_predict_live_target_position_ratios", _mutating_predict)

    input_df = _build_price_df([10.0] * 80)
    original_columns = list(input_df.columns)

    out = mod.predict_trader_rl_target_rows(
        trader_type="stable",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ"],
        effective_scores={"AAA.SZ": 0.8},
        selection_scores_raw={"AAA.SZ": 0.3},
        symbol_to_df={"AAA.SZ": input_df},
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "deployable_cash": 90_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 90_000.0,
                        "committed_capital": 10_000.0,
                    }
                }
            }
        },
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
    )

    assert out["status"] == "ready"
    assert list(input_df.columns) == original_columns
    assert "market_env_prob_trend_up" not in input_df.columns
    assert "gap_up_freq_20d" not in input_df.columns


def test_rl_serving_attaches_manifest_bound_market_env_without_mutating_input(monkeypatch) -> None:
    from share.contracts.market_env_contracts import D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES
    from zservices.training import rl_serving_runtime as mod

    input_df = _build_price_df([10.0] * 5)
    original_columns = list(input_df.columns)
    trade_dates = pd.DatetimeIndex(pd.to_datetime(input_df["date"])).normalize()
    market_env_frame = pd.DataFrame(
        {
            **{name: [0.25] * len(trade_dates) for name in D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES},
            "market_env_model_version_id": ["market-v1"] * len(trade_dates),
        },
        index=trade_dates,
    )
    captured: dict[str, object] = {}

    def _load_bound(**kwargs: object) -> tuple[pd.DataFrame, JsonDict]:
        captured.update(kwargs)
        return market_env_frame, {
            "status": "ready",
            "model_version_id": "market-v1",
            "path": "runtime_data/market_env_daily_facts/market-v1.csv",
        }

    monkeypatch.setattr(mod, "_build_market_env_feature_frame_for_symbol_map", _load_bound)
    attached, diag = mod._attach_manifest_bound_market_env_features_for_serving(
        bundle={
            "meta": {
                "enable_market_env_features": True,
                "market_env_model_version_id": "market-v1",
                "market_env_features": {
                    "enabled_effective": True,
                    "index_symbol": "000001.SH",
                    "lookback_days": 120,
                },
            }
        },
        data_manager=object(),
        symbol_to_df={"AAA.SZ": input_df},
        observation_switches={
            "enable_market_env_features": True,
            "enable_market_env_raw_facts": True,
            "enable_market_env_raw_breadth": False,
            "enable_market_env_probe_features": False,
        },
        as_of_date="2026-04-03",
    )

    assert list(input_df.columns) == original_columns
    assert all(name in attached["AAA.SZ"].columns for name in D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES)
    assert all(float(attached["AAA.SZ"][name].iloc[-1]) == 0.25 for name in D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES)
    assert diag["status"] == "ready"
    assert diag["model_version_id"] == "market-v1"
    assert captured["market_env_model_version_id"] == "market-v1"
    assert captured["required_start_date"] == "2025-08-06"
    assert captured["required_end_date"] == "2026-04-03"


def test_rl_serving_reads_frozen_market_env_across_shared_model_lookbacks(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, local_serving_calendar,
) -> None:
    from zservices.market_env import daily_facts_runtime as facts
    from zservices.training import rl_serving_runtime as mod
    from zservices.training.rl_training_runtime_training_setup_helpers import (
        freeze_replay_bound_market_env_inputs,
    )

    monkeypatch.setattr(facts, "MARKET_ENV_DAILY_FACTS_DIR", tmp_path)
    plan_date = "2026-09-07"
    calendar = pd.read_csv(
        facts._resolve_trading_calendar_path(), dtype={"cal_date": str, "is_open": str}
    )
    dates = pd.to_datetime(
        calendar.loc[
            (calendar["is_open"] == "1")
            & calendar["cal_date"].between("20250101", "20261022"),
            "cal_date",
        ],
        format="%Y%m%d",
    )
    install_replay_raw_index_sample(tmp_path, monkeypatch, pd.DatetimeIndex(dates))
    facts_path = tmp_path / "market_env_daily_facts__000001.SH__market-v1.csv"
    source = pd.DataFrame({
        "trade_date": dates,
        "market_env_model_version_id": "market-v1",
        "market_env_probability_distribution_json": json.dumps({
            "high_volatility": 0.1, "low_volatility": 0.1,
            "trend_up": 0.2, "trend_down": 0.3, "neutral": 0.3,
        }),
    })
    source.to_csv(facts_path, index=False)
    entries: dict[str, object] = {}
    profiles: dict[str, JsonDict] = {}
    for trader, lookback in (("stable", 120), ("trend", 180)):
        meta: JsonDict = {
            "enable_market_env_features": True,
            "market_env_model_version_id": "market-v1",
            "market_env_features": {
                "enabled_effective": True, "index_symbol": "000001.SH",
                "lookback_days": lookback,
            },
            "observation_contract": {"feature_count": 485, "enable_market_env_features": True},
        }
        profiles[trader] = meta
        manifest_path = tmp_path / f"{trader}_manifest.json"
        manifest_path.write_text(json.dumps({"metadata": meta}), encoding="utf-8")
        entries[trader] = {"manifest_path": str(manifest_path)}
    registry_path = tmp_path / "registry.json"
    registry_path.write_text(json.dumps({"incumbents": entries}), encoding="utf-8")
    price_dates = dates.loc[
        (dates >= pd.Timestamp("2026-03-11"))
        & (dates <= pd.Timestamp(plan_date))
    ]
    price_frame = pd.DataFrame({"date": price_dates.to_numpy(), "close": 10.0}, index=price_dates)
    original_price_frame = price_frame.copy(deep=True)
    switches = {"enable_market_env_features": True, "enable_market_env_raw_facts": True}
    with freeze_replay_bound_market_env_inputs(
        registry_paths=[str(registry_path)], trader_types=["stable", "trend"],
        plan_dates=[plan_date, "2026-10-20"],
    ) as identities:
        stable_identity = _require_json_dict(identities[str(registry_path)]["stable"])
        trend_identity = _require_json_dict(identities[str(registry_path)]["trend"])
        assert stable_identity["range_start"] == trend_identity["range_start"] == "2025-09-12"
        assert stable_identity["range_end"] == trend_identity["range_end"] == "2026-10-20"
        # Refreshing a live source after freeze must not alter either consumer.
        source["market_env_probability_distribution_json"] = json.dumps({"trend_up": 1.0})
        source.to_csv(facts_path, index=False)
        expected_serving_starts = {"stable": "2026-01-10", "trend": "2025-09-12"}
        for trader in profiles:
            attached, diag = mod._attach_manifest_bound_market_env_features_for_serving(
                bundle={"meta": profiles[trader]}, data_manager=object(),
                symbol_to_df={"AAA.SZ": price_frame}, observation_switches=switches,
                as_of_date=plan_date,
            )
            assert diag["status"] == "ready"
            assert diag["model_version_id"] == "market-v1"
            assert diag["required_start_date"] == expected_serving_starts[trader]
            assert diag["required_end_date"] == plan_date
            assert float(attached["AAA.SZ"]["market_env_prob_trend_up"].iloc[-1]) == 0.2
    pd.testing.assert_frame_equal(price_frame, original_price_frame)


def test_rl_serving_reads_frozen_market_env_when_bound_start_is_weekend(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, local_serving_calendar,
) -> None:
    from zservices.market_env import daily_facts_runtime as facts
    from zservices.training import rl_serving_runtime as mod
    from zservices.training.rl_training_runtime_training_setup_helpers import (
        freeze_replay_bound_market_env_inputs,
    )

    monkeypatch.setattr(facts, "MARKET_ENV_DAILY_FACTS_DIR", tmp_path)
    model_version = "market-v1"
    facts_path = tmp_path / f"market_env_daily_facts__000001.SH__{model_version}.csv"
    calendar = pd.read_csv(
        facts._resolve_trading_calendar_path(), dtype={"cal_date": str, "is_open": str}
    )
    dates = pd.to_datetime(
        calendar.loc[
            (calendar["is_open"] == "1")
            & calendar["cal_date"].between("20250101", "20261022"),
            "cal_date",
        ],
        format="%Y%m%d",
    )
    install_replay_raw_index_sample(tmp_path, monkeypatch, pd.DatetimeIndex(dates))
    pd.DataFrame(
        {
            "trade_date": dates,
            "market_env_model_version_id": model_version,
            "market_env_probability_distribution_json": json.dumps(
                {"high_volatility": 0.1, "low_volatility": 0.1,
                 "trend_up": 0.2, "trend_down": 0.3, "neutral": 0.3}
            ),
        }
    ).to_csv(facts_path, index=False)
    meta: JsonDict = {
        "enable_market_env_features": True,
        "market_env_model_version_id": model_version,
        "market_env_features": {
            "enabled_effective": True, "index_symbol": "000001.SH", "lookback_days": 120,
        },
        "observation_contract": {"feature_count": 485, "enable_market_env_features": True},
    }
    manifest_path = tmp_path / "stable_manifest.json"
    manifest_path.write_text(json.dumps({"metadata": meta}), encoding="utf-8")
    registry_path = tmp_path / "registry.json"
    registry_path.write_text(
        json.dumps({"incumbents": {"stable": {"manifest_path": str(manifest_path)}}}),
        encoding="utf-8",
    )
    price_dates = dates.loc[
        (dates >= pd.Timestamp("2026-03-11"))
        & (dates <= pd.Timestamp("2026-09-07"))
    ]
    price_frame = pd.DataFrame({"date": price_dates.to_numpy(), "close": 10.0}, index=price_dates)
    with freeze_replay_bound_market_env_inputs(
        registry_paths=[str(registry_path)],
        trader_types=["stable"],
        plan_dates=["2026-09-07", "2026-10-20"],
    ):
        attached, diag = mod._attach_manifest_bound_market_env_features_for_serving(
            bundle={"meta": meta}, data_manager=object(), symbol_to_df={"AAA.SZ": price_frame},
            observation_switches={
                "enable_market_env_features": True,
                "enable_market_env_raw_facts": True,
                "enable_market_env_raw_breadth": False,
                "enable_market_env_probe_features": False,
            },
            as_of_date="2026-09-07",
        )
    assert diag["status"] == "ready"
    assert diag["required_start_date"] == "2026-01-10"
    assert float(attached["AAA.SZ"]["market_env_prob_trend_up"].iloc[-1]) == 0.2


def test_rl_serving_market_env_fails_closed_without_manifest_version() -> None:
    from zservices.training import rl_serving_runtime as mod

    with pytest.raises(mod.TraderRlServingRuntimeError, match="market_env_model_version_id_missing"):
        mod._attach_manifest_bound_market_env_features_for_serving(
            bundle={
                "meta": {
                    "enable_market_env_features": True,
                    "market_env_features": {
                        "enabled_effective": True,
                        "index_symbol": "000001.SH",
                        "lookback_days": 120,
                    }
                }
            },
            data_manager=object(),
            symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 5)},
            observation_switches={"enable_market_env_features": True},
        )


def test_rl_serving_market_env_fails_closed_when_bound_range_is_not_ready(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_build_market_env_feature_frame_for_symbol_map",
        lambda **kwargs: (
            pd.DataFrame(),
            {"status": "bound_range_not_covered_end", "model_version_id": "market-v1"},
        ),
    )

    with pytest.raises(
        mod.TraderRlServingRuntimeError,
        match="market_env_bound_facts_not_ready:bound_range_not_covered_end",
    ):
        mod._attach_manifest_bound_market_env_features_for_serving(
            bundle={
                "meta": {
                    "enable_market_env_features": True,
                    "market_env_model_version_id": "market-v1",
                    "market_env_features": {
                        "enabled_effective": True,
                        "index_symbol": "000001.SH",
                        "lookback_days": 120,
                    },
                }
            },
            data_manager=object(),
            symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 5)},
            observation_switches={"enable_market_env_features": True},
        )


def test_rl_serving_market_env_fails_closed_when_bound_middle_date_is_missing(monkeypatch) -> None:
    from share.contracts.market_env_contracts import D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES
    from zservices.training import rl_serving_runtime as mod

    input_df = _build_price_df([10.0] * 5)
    trade_dates = pd.DatetimeIndex(pd.to_datetime(input_df["date"])).normalize()
    market_env_frame = pd.DataFrame(
        {
            **{name: [0.25] * 4 for name in D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES},
            "market_env_model_version_id": ["market-v1"] * 4,
        },
        index=trade_dates.delete(2),
    )
    monkeypatch.setattr(
        mod,
        "_build_market_env_feature_frame_for_symbol_map",
        lambda **kwargs: (
            market_env_frame,
            {"status": "ready", "model_version_id": "market-v1", "path": "market-v1.csv"},
        ),
    )

    with pytest.raises(
        mod.TraderRlServingRuntimeError,
        match="market_env_bound_facts_dates_missing:AAA.SZ:2026-01-05",
    ):
        mod._attach_manifest_bound_market_env_features_for_serving(
            bundle={
                "meta": {
                    "enable_market_env_features": True,
                    "market_env_model_version_id": "market-v1",
                    "market_env_features": {
                        "enabled_effective": True,
                        "index_symbol": "000001.SH",
                        "lookback_days": 120,
                    },
                }
            },
            data_manager=object(),
            symbol_to_df={"AAA.SZ": input_df},
            observation_switches={
                "enable_market_env_features": True,
                "enable_market_env_raw_facts": True,
            },
        )


def test_rl_serving_market_env_fails_closed_when_required_feature_is_missing(monkeypatch) -> None:
    from share.contracts.market_env_contracts import D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES
    from zservices.training import rl_serving_runtime as mod

    input_df = _build_price_df([10.0] * 5)
    trade_dates = pd.DatetimeIndex(pd.to_datetime(input_df["date"])).normalize()
    missing_feature = D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES[-1]
    market_env_frame = pd.DataFrame(
        {
            **{
                name: [0.25] * len(trade_dates)
                for name in D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES
                if name != missing_feature
            },
            "market_env_model_version_id": ["market-v1"] * len(trade_dates),
        },
        index=trade_dates,
    )
    monkeypatch.setattr(
        mod,
        "_build_market_env_feature_frame_for_symbol_map",
        lambda **kwargs: (
            market_env_frame,
            {"status": "ready", "model_version_id": "market-v1", "path": "market-v1.csv"},
        ),
    )

    with pytest.raises(mod.TraderRlServingRuntimeError, match=f"features_missing:{missing_feature}"):
        mod._attach_manifest_bound_market_env_features_for_serving(
            bundle={
                "meta": {
                    "enable_market_env_features": True,
                    "market_env_model_version_id": "market-v1",
                    "market_env_features": {
                        "enabled_effective": True,
                        "index_symbol": "000001.SH",
                        "lookback_days": 120,
                    },
                }
            },
            data_manager=object(),
            symbol_to_df={"AAA.SZ": input_df},
            observation_switches={
                "enable_market_env_features": True,
                "enable_market_env_raw_facts": True,
            },
        )


def test_rl_serving_runtime_sanitizes_portfolio_context_before_live_state(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    captured: dict[str, object] = {}

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "stable", "artifact_id": "artifact-demo"},
            "meta": {"enable_stock_behavior_features": False},
            "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
            "manifest_path": "runtime_data/training_runs/demo/manifest.json",
            "observation_contract": {"feature_count": 10},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 1,
            "seat_symbol_count_source": "incumbent_signature",
            "seat_target_position_buckets": [0.0, 0.5, 1.0],
            "model": object(),
        },
    )

    def _capture_live_state(**kwargs):
        captured["portfolio_context"] = kwargs.get("portfolio_context")
        return {"status": "error", "reason": "captured_context"}

    monkeypatch.setattr(mod, "build_live_seat_runtime_state", _capture_live_state)

    with pytest.raises(mod.TraderRlServingRuntimeError, match="captured_context"):
        mod.predict_trader_rl_target_rows(
            trader_type="stable",
            as_of_date="2026-04-03",
            ranked_symbols=["AAA.SZ"],
            effective_scores={"AAA.SZ": 0.8},
            selection_scores_raw={"AAA.SZ": 0.2},
            symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
            portfolio_context={
                "seat_state_snapshot": {
                    "seats": {
                        "stable": {
                            "deployable_cash": 90_000.0,
                            "reserved_cash": 0.0,
                            "approved_buying_power": 90_000.0,
                            "committed_capital": 10_000.0,
                        }
                    }
                },
                "team_gate": {"weights_by_trader": {"stable": 1.2}},
                "market_env_bias": {"mode": "shadow", "status": "ok"},
                "promotion_evidence": {"decision": "hold"},
                "capital_scale_hint": 0.3,
            },
            owned_symbol_positions={},
            registry_path="runtime_data/trader_rl_incumbent_registry.json",
        )

    safe_ctx = captured.get("portfolio_context")
    assert isinstance(safe_ctx, dict)
    assert set(safe_ctx.keys()) == {"seat_state_snapshot"}
    assert "team_gate" not in safe_ctx
    assert "market_env_bias" not in safe_ctx
    assert "promotion_evidence" not in safe_ctx
    assert "capital_scale_hint" not in safe_ctx


def test_rl_serving_runtime_emits_portfolio_context_guard_summary(
    monkeypatch, local_serving_calendar,
) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "trend", "artifact_id": "artifact-demo"},
            "meta": {"enable_stock_behavior_features": False},
            "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
            "manifest_path": "runtime_data/training_runs/demo/manifest.json",
            "observation_contract": {"feature_count": 10},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 1,
            "seat_symbol_count_source": "incumbent_signature",
            "seat_target_position_buckets": [0.0, 0.5, 1.0],
            "model": object(),
        },
    )
    monkeypatch.setattr(
        mod,
        "_predict_live_target_position_ratios",
        lambda **kwargs: {
            "status": "ready",
            "observation_feature_count": 10,
            "slot_rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position_ratio_raw": 0.8,
                    "target_position": 0.08,
                    "runtime_max_position_size": 0.1,
                    "target_bucket_id": None,
                }
            ],
        },
    )

    out = mod.predict_trader_rl_target_rows(
        trader_type="trend",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ"],
        effective_scores={"AAA.SZ": 1.0},
        selection_scores_raw={"AAA.SZ": 0.4},
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "trend": {
                        "deployable_cash": 90_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 90_000.0,
                        "committed_capital": 10_000.0,
                    }
                }
            },
            "team_gate": {"weights_by_trader": {"trend": 1.1}},
            "market_env_bias": {"mode": "shadow"},
            "promotion_evidence": {"decision": "hold"},
        },
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
    )

    diagnostics = _require_json_dict(out.get("diagnostics"))
    guard = _require_json_dict(diagnostics.get("portfolio_context_guard"))
    assert str(guard.get("policy") or "") == "seat_state_snapshot_only_v1"
    assert guard.get("kept_keys") == ["seat_state_snapshot"]
    assert guard.get("input_keys") == ["market_env_bias", "promotion_evidence", "seat_state_snapshot", "team_gate"]
    assert guard.get("dropped_keys") == ["market_env_bias", "promotion_evidence", "team_gate"]
    assert guard.get("dropped_terminal_like_keys") == ["market_env_bias", "promotion_evidence", "team_gate"]


def test_portfolio_context_guard_marks_posterior_and_order_outputs_as_terminal_like() -> None:
    from zservices.training import rl_serving_runtime as mod

    guard = mod.build_portfolio_context_guard_summary(
        {
            "seat_state_snapshot": {"seats": {"stable": {}}},
            "posterior_scale": 1.05,
            "posterior_shrink": 0.9,
            "position_sizing": {"mode_effective": "bayes_kelly"},
            "policy_entry_score": 0.7,
            "final_target_position": 0.12,
            "desired_delta_position": 0.07,
            "scheduled_target_today": 0.03,
            "orders": [{"symbol": "AAA.SZ", "action": "buy"}],
            "positions": {"AAA.SZ": {"shares": 100}},
            "reward": 1.0,
            "observation": {"leak": True},
            "action_space": ["hold", "buy"],
            "training_label": "leaked_label",
            "serving_default_inputs": {"schema": "leaked"},
        }
    )

    assert guard["kept_keys"] == ["seat_state_snapshot"]
    assert guard["dropped_keys"] == [
        "action_space",
        "desired_delta_position",
        "final_target_position",
        "observation",
        "orders",
        "policy_entry_score",
        "position_sizing",
        "positions",
        "posterior_scale",
        "posterior_shrink",
        "reward",
        "scheduled_target_today",
        "serving_default_inputs",
        "training_label",
    ]
    assert guard["dropped_terminal_like_keys"] == [
        "action_space",
        "desired_delta_position",
        "final_target_position",
        "observation",
        "orders",
        "policy_entry_score",
        "position_sizing",
        "positions",
        "posterior_scale",
        "posterior_shrink",
        "reward",
        "scheduled_target_today",
        "serving_default_inputs",
        "training_label",
    ]


def test_selection_scores_raw_shadow_summary_stays_stable_when_predictor_mutates_local_frames(
    monkeypatch, local_serving_calendar,
) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "stable", "artifact_id": "artifact-demo"},
            "meta": {"enable_stock_behavior_features": False},
            "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
            "manifest_path": "runtime_data/training_runs/demo/manifest.json",
            "observation_contract": {"feature_count": 10},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 1,
            "seat_symbol_count_source": "incumbent_signature",
            "seat_target_position_buckets": [0.0, 0.5, 1.0],
            "model": object(),
        },
    )

    def _mutating_predict(**kwargs):
        frames = dict(kwargs.get("symbol_to_df") or {})
        frame = frames["AAA.SZ"]
        frame["market_env_prob_trend_up"] = 1.0
        frame["gap_up_freq_20d"] = 0.1
        return {
            "status": "ready",
            "observation_feature_count": 10,
            "slot_rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position_ratio_raw": 0.99,
                    "target_position": 0.099,
                    "runtime_max_position_size": 0.1,
                    "target_bucket_id": None,
                }
            ],
        }

    monkeypatch.setattr(mod, "_predict_live_target_position_ratios", _mutating_predict)

    baseline = mod.predict_trader_rl_target_rows(
        trader_type="stable",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ"],
        effective_scores={"AAA.SZ": 0.8},
        selection_scores_raw={"AAA.SZ": 0.3},
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "deployable_cash": 90_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 90_000.0,
                        "committed_capital": 10_000.0,
                    }
                }
            }
        },
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
    )

    summary = mod.build_selection_scores_raw_shadow_summary(
        trader_type="stable",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ"],
        effective_scores={"AAA.SZ": 0.8},
        selection_scores_raw={"AAA.SZ": 0.3},
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "deployable_cash": 90_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 90_000.0,
                        "committed_capital": 10_000.0,
                    }
                }
            }
        },
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
        baseline_result=baseline,
    )

    assert summary["row_contract_stable"] is True
    assert summary["local_shadow_passed"] is True
    assert _require_int(summary["difference_symbol_count"]) == 0


def test_effective_scores_shadow_summary_allows_only_post_processing_differences(
    monkeypatch, local_serving_calendar,
) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "stable", "artifact_id": "artifact-demo"},
            "meta": {"enable_stock_behavior_features": False},
            "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
            "manifest_path": "runtime_data/training_runs/demo/manifest.json",
            "observation_contract": {"feature_count": 10},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 1,
            "seat_symbol_count_source": "incumbent_signature",
            "seat_target_position_buckets": [0.0, 0.5, 1.0],
            "model": object(),
        },
    )
    monkeypatch.setattr(
        mod,
        "_predict_live_target_position_ratios",
        lambda **kwargs: {
            "status": "ready",
            "observation_feature_count": 10,
            "slot_rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position_ratio_raw": 0.8,
                    "target_position": 0.08,
                    "runtime_max_position_size": 0.1,
                    "target_bucket_id": None,
                },
            ],
        },
    )

    baseline = mod.predict_trader_rl_target_rows(
        trader_type="stable",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ"],
        effective_scores={"AAA.SZ": 0.8},
        selection_scores_raw={"AAA.SZ": 0.3},
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "deployable_cash": 90_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 90_000.0,
                        "committed_capital": 10_000.0,
                    }
                }
            }
        },
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
    )

    summary = mod.build_effective_scores_shadow_summary(
        trader_type="stable",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ"],
        effective_scores={"AAA.SZ": 0.8},
        selection_scores_raw={"AAA.SZ": 0.3},
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "deployable_cash": 90_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 90_000.0,
                        "committed_capital": 10_000.0,
                    }
                }
            }
        },
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
        baseline_result=baseline,
    )

    assert str(summary["field_under_test"]) == "effective_scores"
    assert summary["row_contract_stable"] is True
    assert summary["local_shadow_passed"] is True
    assert _require_int(summary["difference_symbol_count"]) == 1
    assert _require_int(summary["allowed_difference_symbol_count"]) == 1
    assert _require_int(summary["unexpected_difference_symbol_count"]) == 0
    assert str(summary["attribution_hint"]) == "effective_scores_affects_post_processing_only"
    assert summary["projection_stable"] is True
    assert summary["action_counts_stable"] is True
    assert summary["seat_action_mode_counts_stable"] is True
    diff_example = _require_json_rows(summary["difference_examples"])[0]
    assert set(_require_object_list(diff_example["diff_fields"])).issubset(
        {"confidence", "effective_selection_score", "raw_strength"}
    )
    stable_fields = {
        "action_hint",
        "current_position",
        "delta_target_position",
        "seat_action_mode",
        "target_position",
        "target_position_ratio_raw",
        "local_urgency_before_rebalance_scheduler",
    }
    baseline_row = _require_json_dict(diff_example["baseline"])
    shadow_row = _require_json_dict(diff_example["shadow"])
    for field in stable_fields:
        assert baseline_row[field] == shadow_row[field]
    assert diff_example["unexpected_diff_fields"] == []


def test_effective_scores_rank_based_shadow_summary_uses_ranked_order(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    captured: dict[str, object] = {}

    def _shadow_predict(**kwargs):
        effective_scores = dict(kwargs.get("effective_scores") or {})
        captured["effective_scores"] = dict(effective_scores)
        rows = []
        for symbol in list(kwargs.get("ranked_symbols") or []):
            rows.append(
                {
                    "symbol": str(symbol),
                    "slot_index": len(rows),
                    "target_position": 0.05,
                    "target_position_ratio_raw": 0.5,
                    "target_bucket_id": None,
                    "current_position": 0.0,
                    "delta_target_position": 0.05,
                    "action_hint": "buy",
                    "seat_action_mode": "active_buy",
                    "seat_state_applied": True,
                    "seat_budget_ok": True,
                    "budget_block_reason": None,
                    "approved_buying_power": 90000.0,
                    "deployable_cash": 90000.0,
                    "confidence": float(effective_scores.get(str(symbol), 0.0)),
                    "local_urgency_before_rebalance_scheduler": 0.75,
                    "local_urgency_source": "rl_target_gap_v1",
                    "raw_strength": float(effective_scores.get(str(symbol), 0.0)),
                    "effective_selection_score": float(effective_scores.get(str(symbol), 0.0)),
                    "has_position": False,
                    "sellable_shares": 0.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 0.0,
                    "reasoning": "demo",
                }
            )
        return {
            "status": "ready",
            "rows": list(rows),
            "diagnostics": {
                "status": "ready",
                "projection": {
                    "status": "ready",
                    "held_symbol_count": 0,
                    "projected_symbol_count": 2,
                    "seat_symbol_count": 2,
                    "held_symbols": [],
                    "ranked_symbol_count": 2,
                    "new_candidate_slots_available": 2,
                    "selected_ranked_symbol_count": 2,
                    "dropped_ranked_symbol_count": 0,
                    "dropped_ranked_symbols_sample": [],
                    "projection_loss_status": "none",
                },
                "action_counts": {"buy": 2},
                "seat_action_mode_counts": {"active_buy": 2},
            },
        }

    monkeypatch.setattr(mod, "predict_trader_rl_target_rows", _shadow_predict)

    baseline = {
        "status": "ready",
        "rows": [
            {
                "symbol": "AAA.SZ",
                "slot_index": 0,
                "target_position": 0.05,
                "target_position_ratio_raw": 0.5,
                "target_bucket_id": None,
                "current_position": 0.0,
                "delta_target_position": 0.05,
                "action_hint": "buy",
                "seat_action_mode": "active_buy",
                "seat_state_applied": True,
                "seat_budget_ok": True,
                "budget_block_reason": None,
                "approved_buying_power": 90000.0,
                "deployable_cash": 90000.0,
                "confidence": 0.6,
                "local_urgency_before_rebalance_scheduler": 0.75,
                "local_urgency_source": "rl_target_gap_v1",
                "raw_strength": 0.6,
                "effective_selection_score": 0.6,
                "has_position": False,
                "sellable_shares": 0.0,
                "locked_shares_today": 0.0,
                "avg_cost": 0.0,
                "reasoning": "demo",
            },
            {
                "symbol": "BBB.SZ",
                "slot_index": 1,
                "target_position": 0.05,
                "target_position_ratio_raw": 0.5,
                "target_bucket_id": None,
                "current_position": 0.0,
                "delta_target_position": 0.05,
                "action_hint": "buy",
                "seat_action_mode": "active_buy",
                "seat_state_applied": True,
                "seat_budget_ok": True,
                "budget_block_reason": None,
                "approved_buying_power": 90000.0,
                "deployable_cash": 90000.0,
                "confidence": 0.4,
                "local_urgency_before_rebalance_scheduler": 0.75,
                "local_urgency_source": "rl_target_gap_v1",
                "raw_strength": 0.4,
                "effective_selection_score": 0.4,
                "has_position": False,
                "sellable_shares": 0.0,
                "locked_shares_today": 0.0,
                "avg_cost": 0.0,
                "reasoning": "demo",
            },
        ],
        "diagnostics": {
            "status": "ready",
            "projection": {
                "status": "ready",
                "held_symbol_count": 0,
                "projected_symbol_count": 2,
                "seat_symbol_count": 2,
                "held_symbols": [],
                "ranked_symbol_count": 2,
                "new_candidate_slots_available": 2,
                "selected_ranked_symbol_count": 2,
                "dropped_ranked_symbol_count": 0,
                "dropped_ranked_symbols_sample": [],
                "projection_loss_status": "none",
            },
            "action_counts": {"buy": 2},
            "seat_action_mode_counts": {"active_buy": 2},
        },
    }

    summary = mod.build_effective_scores_rank_based_shadow_summary(
        trader_type="stable",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ", "BBB.SZ"],
        effective_scores={"AAA.SZ": 0.6, "BBB.SZ": 0.4},
        selection_scores_raw={"AAA.SZ": 0.3, "BBB.SZ": 0.2},
        symbol_to_df={
            "AAA.SZ": _build_price_df([10.0] * 80),
            "BBB.SZ": _build_price_df([20.0] * 80),
        },
        portfolio_context={"seat_state_snapshot": {"seats": {"stable": {}}}},
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
        baseline_result=baseline,
    )

    assert captured["effective_scores"] == {"AAA.SZ": 1.0, "BBB.SZ": 0.5}
    assert str(summary["field_under_test"]) == "effective_scores"
    assert str(summary["effective_scores_replacement_policy"]) == "rank_based_effective_score_v1"
    assert str(summary["shadow_effective_scores_source"]) == "rank_based_effective_score_v1"
    assert summary["row_contract_stable"] is True
    assert summary["local_shadow_passed"] is True
    assert _require_int(summary["unexpected_difference_symbol_count"]) == 0
    assert str(summary["attribution_hint"]) == "effective_scores_replaced_by_rank_based_effective_score_v1"


def test_effective_scores_rank_based_candidate_scores_are_direct_rank_conversion() -> None:
    from zservices.training import rl_serving_runtime as mod

    scores = mod.derive_effective_scores_rank_based_candidate_scores(
        ranked_symbols=["AAA.SZ", "BBB.SZ", "AAA.SZ", ""],
    )

    assert scores == {"AAA.SZ": 1.0, "BBB.SZ": 0.5}


def test_effective_scores_rank_based_candidate_scores_empty_input_returns_empty_scores() -> None:
    from zservices.training import rl_serving_runtime as mod

    scores = mod.derive_effective_scores_rank_based_candidate_scores(
        ranked_symbols=["", "  "],
    )

    assert scores == {}
    assert mod.derive_effective_scores_rank_based_candidate_scores(ranked_symbols=None) == {}


def test_ranked_symbols_shadow_summary_uses_deterministic_shadow_order(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    captured: dict[str, object] = {}

    def _shadow_predict(**kwargs):
        captured["ranked_symbols"] = list(kwargs.get("ranked_symbols") or [])
        return {
            "status": "ready",
            "rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position": 0.05,
                    "target_position_ratio_raw": 0.5,
                    "target_bucket_id": None,
                    "current_position": 0.0,
                    "delta_target_position": 0.05,
                    "action_hint": "buy",
                    "seat_action_mode": "active_buy",
                    "seat_state_applied": True,
                    "seat_budget_ok": True,
                    "budget_block_reason": None,
                    "approved_buying_power": 90000.0,
                    "deployable_cash": 90000.0,
                    "confidence": 0.85,
                    "local_urgency_before_rebalance_scheduler": 0.75,
                    "local_urgency_source": "rl_target_gap_v1",
                    "raw_strength": 0.85,
                    "effective_selection_score": 0.9,
                    "has_position": False,
                    "sellable_shares": 0.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 0.0,
                    "reasoning": "demo",
                }
            ],
            "diagnostics": {
                "status": "ready",
                "projection": {
                    "status": "ready",
                    "held_symbol_count": 0,
                    "projected_symbol_count": 1,
                    "seat_symbol_count": 1,
                    "held_symbols": [],
                    "ranked_symbol_count": 2,
                    "new_candidate_slots_available": 1,
                    "selected_ranked_symbol_count": 1,
                    "dropped_ranked_symbol_count": 1,
                    "dropped_ranked_symbols_sample": ["BBB.SZ"],
                    "projection_loss_status": "seat_blocking_new_candidates",
                },
                "action_counts": {"buy": 1},
                "seat_action_mode_counts": {"active_buy": 1},
            },
        }

    monkeypatch.setattr(mod, "predict_trader_rl_target_rows", _shadow_predict)

    baseline = {
        "status": "ready",
        "rows": [
            {
                "symbol": "AAA.SZ",
                "slot_index": 0,
                "target_position": 0.05,
                "target_position_ratio_raw": 0.5,
                "target_bucket_id": None,
                "current_position": 0.0,
                "delta_target_position": 0.05,
                "action_hint": "buy",
                "seat_action_mode": "active_buy",
                "seat_state_applied": True,
                "seat_budget_ok": True,
                "budget_block_reason": None,
                "approved_buying_power": 90000.0,
                "deployable_cash": 90000.0,
                "confidence": 0.85,
                "local_urgency_before_rebalance_scheduler": 0.75,
                "local_urgency_source": "rl_target_gap_v1",
                "raw_strength": 0.85,
                "effective_selection_score": 0.9,
                "has_position": False,
                "sellable_shares": 0.0,
                "locked_shares_today": 0.0,
                "avg_cost": 0.0,
                "reasoning": "demo",
            }
        ],
        "diagnostics": {
            "status": "ready",
            "projection": {
                "status": "ready",
                "held_symbol_count": 0,
                "projected_symbol_count": 1,
                "seat_symbol_count": 1,
                "held_symbols": [],
                "ranked_symbol_count": 2,
                "new_candidate_slots_available": 1,
                "selected_ranked_symbol_count": 1,
                "dropped_ranked_symbol_count": 1,
                "dropped_ranked_symbols_sample": ["BBB.SZ"],
                "projection_loss_status": "seat_blocking_new_candidates",
            },
            "action_counts": {"buy": 1},
            "seat_action_mode_counts": {"active_buy": 1},
        },
    }

    summary = mod.build_ranked_symbols_shadow_summary(
        trader_type="stable",
        as_of_date="2026-04-03",
        ranked_symbols=["ZZZ.SZ", "AAA.SZ"],
        effective_scores={"AAA.SZ": 0.9, "BBB.SZ": 0.5},
        selection_scores_raw={"AAA.SZ": 0.2, "BBB.SZ": 0.1},
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80), "BBB.SZ": _build_price_df([8.0] * 80)},
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "deployable_cash": 90_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 90_000.0,
                        "committed_capital": 10_000.0,
                    }
                }
            }
        },
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
        baseline_result=baseline,
    )

    assert captured["ranked_symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert str(summary["field_under_test"]) == "ranked_symbols"
    assert summary["row_contract_stable"] is True
    assert summary["projection_stable"] is True
    assert summary["local_shadow_passed"] is True
    assert str(summary["shadow_ranked_symbols_source"]) == "effective_scores_then_selection_scores_raw_then_symbol"
    assert _require_object_list(summary["shadow_ranked_symbols_sample"]) == ["AAA.SZ", "BBB.SZ"]
    assert str(summary["attribution_hint"]) == "ranked_symbols_replaced_by_deterministic_shadow_order"


@pytest.mark.parametrize(("count", "expected"), [
    (None, False), ("bad", False), ({}, False), (float("nan"), False),
    (-1, False), (0, False), (2, True), ("3", True),
])
def test_serving_observation_switch_group_fallback_preserves_precedence_and_order(count, expected):
    from zservices.training import rl_serving_runtime as runtime

    meta = {"observation_schema_version": "d1_observation_v1", "enable_sector_features": False}
    contract = {"feature_group_counts": {"sector": count}, "enable_sector_raw_facts": True}
    switches = runtime._resolve_serving_observation_switches(meta=meta, observation_contract=contract)
    assert switches["enable_sector_features"] is expected
    assert switches["enable_sector_raw_facts"] is True
    assert list(switches) == [
        "enable_fundamental", "enable_sector_features", "enable_sector_weak_moneyflow_features",
        "enable_sector_raw_facts", "enable_cyq_features", "enable_market_env_features",
        "enable_market_env_probe_features", "enable_market_env_raw_facts", "enable_market_env_raw_breadth",
        "enable_market_env_global_once", "enable_holding_age_context", "enable_execution_lot_context",
        "enable_execution_quantity_context", "enable_stock_behavior_features",
        "enable_distribution_risk_candidate_features",
    ]
    contract["enable_sector_features"] = False
    assert runtime._resolve_serving_observation_switches(meta=meta, observation_contract=contract)["enable_sector_features"] is False


def test_serving_observation_switch_group_preserves_unhandled_overflow():
    from zservices.training import rl_serving_runtime as runtime

    with pytest.raises(OverflowError):
        runtime._resolve_serving_observation_switches(
            meta={"observation_schema_version": "d1_observation_v1"},
            observation_contract={"feature_group_counts": {"sector": float("inf")}},
        )


def test_build_runtime_env_applies_schema_profile_switches_without_explicit_enable_keys(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    captured: dict[str, object] = {}

    class _FakeSeatPortfolioEnv:
        def __init__(self, **kwargs) -> None:
            captured.update(kwargs)

        def reset(self, *args, **kwargs):
            return None

    monkeypatch.setattr(mod, "_SeatPortfolioEnv", _FakeSeatPortfolioEnv)

    bundle = {
        "entry": {"trader_type": "explorer", "artifact_id": "artifact-demo"},
        "meta": {
            "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
            "window_size": 30,
            "seed": 42,
        },
        "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
        "manifest_path": "runtime_data/training_runs/demo/manifest.json",
        "observation_contract": {"feature_count": 501},
        "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position",
        "seat_symbol_count": 8,
        "seat_target_position_buckets": [0.0, 0.25, 0.5, 0.75, 1.0],
        "model": object(),
    }

    mod._build_runtime_env(
        bundle=bundle,
        active_symbols=["AAA.SZ"],
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
        initial_balance=100000.0,
    )

    assert captured["enable_fundamental"] is False
    assert captured["enable_sector_features"] is True
    assert captured["enable_sector_weak_moneyflow_features"] is False
    assert captured["enable_cyq_features"] is True
    assert captured["enable_market_env_features"] is True
    assert captured["enable_market_env_probe_features"] is False
    assert captured["enable_stock_behavior_features"] is True


def test_build_runtime_env_prefers_manifest_observation_contract_switches(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    captured: dict[str, object] = {}

    class _FakeSeatPortfolioEnv:
        def __init__(self, **kwargs) -> None:
            captured.update(kwargs)

        def reset(self, *args, **kwargs):
            return None

    monkeypatch.setattr(mod, "_SeatPortfolioEnv", _FakeSeatPortfolioEnv)

    bundle = {
        "entry": {"trader_type": "explorer", "artifact_id": "artifact-demo"},
        "meta": {
            "observation_schema_version": "d1_observation_v1",
            "window_size": 30,
            "seed": 42,
        },
        "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
        "manifest_path": "runtime_data/training_runs/demo/manifest.json",
        "observation_contract": {
            "feature_count": 597,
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
            "enable_distribution_risk_candidate_features": True,
            "feature_group_counts": {
                "technical": 23,
                "sector": 13,
                "cyq": 4,
                "market_env": 16,
                "stock_behavior": 5,
                "distribution_risk_candidate": 6,
                "portfolio": 5,
            },
        },
        "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position",
        "seat_symbol_count": 8,
        "seat_target_position_buckets": [0.0, 0.25, 0.5, 0.75, 1.0],
        "model": object(),
    }

    mod._build_runtime_env(
        bundle=bundle,
        active_symbols=["AAA.SZ"],
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
        initial_balance=100000.0,
    )

    assert captured["enable_sector_features"] is True
    assert captured["enable_sector_weak_moneyflow_features"] is False
    assert captured["enable_sector_raw_facts"] is False
    assert captured["enable_cyq_features"] is True
    assert captured["enable_market_env_features"] is True
    assert captured["enable_market_env_raw_facts"] is True
    assert captured["enable_market_env_raw_breadth"] is False
    assert captured["enable_stock_behavior_features"] is True
    assert captured["enable_distribution_risk_candidate_features"] is True


def test_build_runtime_env_defaults_window_size_to_current_course_window(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    captured: dict[str, object] = {}

    class _FakeSeatPortfolioEnv:
        def __init__(self, **kwargs) -> None:
            captured.update(kwargs)

        def reset(self, *args, **kwargs):
            return None

    monkeypatch.setattr(mod, "_SeatPortfolioEnv", _FakeSeatPortfolioEnv)

    bundle = {
        "entry": {"trader_type": "explorer", "artifact_id": "artifact-demo"},
        "meta": {
            "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
            "seed": 42,
        },
        "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
        "manifest_path": "runtime_data/training_runs/demo/manifest.json",
        "observation_contract": {"feature_count": 501},
        "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position",
        "seat_symbol_count": 8,
        "seat_target_position_buckets": [0.0, 0.25, 0.5, 0.75, 1.0],
        "model": object(),
    }

    mod._build_runtime_env(
        bundle=bundle,
        active_symbols=["AAA.SZ"],
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
        initial_balance=100000.0,
    )

    assert captured["window_size"] == 20


def test_predict_live_target_position_ratios_uses_runtime_max_position_size(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    class _FixedTargetModel:
        def predict(self, _obs, deterministic: bool = True):
            return np.asarray([0.4], dtype=np.float32), None

    monkeypatch.setattr(
        mod,
        "_extract_runtime_risk_meta_from_env",
        lambda _env: {
            "max_position_size": 0.35,
            "buy_step_ratio": 0.2,
            "runtime_state_status": "updated",
            "runtime_state_error": None,
        },
    )
    meta = {
        "window_size": 20,
        "seed": 42,
        "state_standardization_mode": "window",
    }
    signature = {
        "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position",
        "seat_symbol_count": 1,
    }
    contract = mod._resolve_observation_contract(meta=dict(meta), signature=dict(signature))
    bundle = {
        "entry": {"trader_type": "stable", "artifact_id": "artifact-risk-meta-test"},
        "meta": dict(meta),
        "signature": dict(signature),
        "observation_contract": dict(contract),
        "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position",
        "seat_symbol_count": 1,
        "seat_target_position_buckets": [0.0, 0.25, 0.5, 0.75, 1.0],
        "model": _FixedTargetModel(),
    }

    out = mod._predict_live_target_position_ratios(
        bundle=dict(bundle),
        active_symbols=["AAA.SZ"],
        live_state={"total_capital_estimate": 100_000.0},
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
    )

    row = _require_json_rows(out["slot_rows"])[0]
    assert row["symbol"] == "AAA.SZ"
    assert abs(_require_float(row["target_position_ratio_raw"]) - 0.4) < 1e-6
    assert abs(_require_float(row["runtime_max_position_size"]) - 0.35) < 1e-6
    assert abs(_require_float(row["target_position"]) - (0.35 * 0.4)) < 1e-6


def test_deterministically_migrated_model_rejects_partial_active_slots() -> None:
    from zservices.training import rl_serving_runtime as mod

    with pytest.raises(
        mod.TraderRlServingRuntimeError,
        match="deterministic_observation_migration_requires_full_active_slots:actual=7:expected=8",
    ):
        mod._predict_live_target_position_ratios(
            bundle={
                "entry": {"trader_type": "stable"},
                "meta": {
                    "deterministic_observation_migration": {
                        "requires_full_active_slots": True,
                    }
                },
                "seat_symbol_count": 8,
            },
            active_symbols=[f"{index:06d}.SZ" for index in range(7)],
            live_state={},
            symbol_to_df={},
        )


def test_predict_trader_rl_target_rows_attaches_distribution_risk_candidate_features(
    monkeypatch, local_serving_calendar,
) -> None:
    from zservices.training import rl_serving_runtime as mod

    called: dict[str, object] = {}

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "meta": {"window_size": 20, "seed": 7, "enable_stock_behavior_features": False},
            "observation_contract": {
                "feature_count": 10,
                "enable_distribution_risk_candidate_features": True,
                "feature_group_counts": {"distribution_risk_candidate": 6},
            },
            "runtime_root": "runtime_data",
            "seat_symbol_count": 1,
            "manifest_path": "runtime_data/training_runs/rl_stable_demo/manifest.json",
            "entry": {"trader_type": "stable", "artifact_id": "artifact-demo"},
        },
    )
    monkeypatch.setattr(
        mod,
        "_attach_distribution_risk_candidate_features_for_serving",
        lambda **kwargs: called.update(kwargs) or dict(kwargs.get("symbol_to_df") or {}),
    )
    monkeypatch.setattr(
        mod,
        "build_live_seat_runtime_state",
        lambda **kwargs: {
            "status": "ready",
            "active_symbols": ["AAA.SZ"],
            "projection": {},
            "position_rows": {},
            "approved_buying_power": 0.0,
            "deployable_cash": 0.0,
            "total_capital_estimate": 100000.0,
            "balance_cash": 100000.0,
        },
    )
    monkeypatch.setattr(
        mod,
        "_predict_live_target_position_ratios",
        lambda **kwargs: {
            "slot_rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position": 0.0,
                    "target_position_ratio_raw": 0.0,
                    "runtime_max_position_size": 0.5,
                    "target_bucket_id": None,
                }
            ],
            "observation_feature_count": 10,
        },
    )

    mod.predict_trader_rl_target_rows(
        trader_type="stable",
        as_of_date="2026-05-29",
        ranked_symbols=["AAA.SZ"],
        effective_scores={"AAA.SZ": 0.8},
        selection_scores_raw={"AAA.SZ": 0.7},
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 120)},
        portfolio_context={},
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
    )

    assert str(called.get("runtime_root") or "") == "runtime_data"
    called_symbol_to_df = called.get("symbol_to_df")
    assert isinstance(called_symbol_to_df, dict)
    assert list(called_symbol_to_df.keys()) == ["AAA.SZ"]


def test_build_runtime_env_observation_uses_seat_native_market_state_full_vector() -> None:
    from strategies.ai_traders.trader_stable_observation import build_symbol_market_observation_view
    from zservices.training import rl_serving_runtime as mod

    close = np.asarray([10.0 + i * 0.1 for i in range(80)], dtype=float)
    symbol_to_df = {
        "AAA.SZ": pd.DataFrame(
            {
                "date": pd.date_range("2026-01-01", periods=len(close), freq="B"),
                "open": close,
                "high": close + 0.2,
                "low": close - 0.2,
                "close": close,
                "volume": np.full(len(close), 1_000_000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.linspace(-0.1, 0.1, len(close)),
                "macdsignal": np.zeros(len(close)),
                "macdhist": np.zeros(len(close)),
                "rsi14": np.full(len(close), 50.0),
                "slowk": np.full(len(close), 50.0),
                "slowd": np.full(len(close), 50.0),
                "fastj": np.full(len(close), 50.0),
                "upperband": close + 1.0,
                "middleband": close,
                "lowerband": close - 1.0,
                "volume_ma5": np.full(len(close), 1_000_000.0),
                "volume_ma10": np.full(len(close), 1_000_000.0),
            }
        )
    }
    meta = {
        "window_size": 20,
        "seed": 42,
        "state_standardization_mode": "window",
    }
    signature = {
        "env_family": "seat_portfolio_v1",
        "action_space_family": "target_position_bucket",
        "seat_symbol_count": 1,
    }
    contract = mod._resolve_observation_contract(meta=dict(meta), signature=dict(signature))
    bundle = {
        "entry": {"trader_type": "stable", "artifact_id": "artifact-demo"},
        "meta": dict(meta),
        "signature": dict(signature),
        "observation_contract": dict(contract),
        "env_family": "seat_portfolio_v1",
        "action_space_family": "target_position_bucket",
        "seat_symbol_count": 1,
        "seat_target_position_buckets": [0.0, 0.25, 0.5, 0.75, 1.0],
        "model": object(),
    }

    helper_env = mod._build_runtime_env(
        bundle=dict(bundle),
        active_symbols=["AAA.SZ"],
        symbol_to_df=dict(symbol_to_df),
        initial_balance=100_000.0,
    )
    assert helper_env._frozen_runtime_risk_state is None
    assert helper_env._frozen_training_market_env_labels is None
    helper_obs = helper_env._build_state()
    helper_view = build_symbol_market_observation_view(
        data=symbol_to_df["AAA.SZ"],
        current_step=0,
        window_size=20,
        enable_sector_features=False,
        enable_sector_weak_moneyflow_features=False,
        enable_cyq_features=False,
        enable_market_env_features=False,
        enable_market_env_probe_features=False,
        enable_stock_behavior_features=False,
        state_standardization_mode="window",
    )
    helper_market_state = np.asarray(helper_view["market_state"], dtype=np.float32)
    mod._assert_observation_vector_matches_contract(
        stage="rl_serving:test",
        observation_contract=dict(contract),
        observation=helper_obs,
        source="seat_portfolio_env_live_state",
    )

    helper_observation_shape = helper_env.observation_space.shape
    assert helper_observation_shape is not None
    assert helper_obs.shape == tuple(helper_observation_shape)
    np.testing.assert_allclose(helper_obs[: len(helper_market_state)], helper_market_state, rtol=1e-6, atol=1e-6)


def test_training_and_serving_seat_env_snapshots_match_for_same_empty_seat_world() -> None:
    from zservices.training import rl_serving_runtime as serving_mod
    from zservices.training.rl_serving_runtime_observation import (
        apply_live_state_to_seat_env,
        build_live_seat_runtime_state,
    )
    from zservices.training.rl_training_runtime import (
        _extract_runtime_risk_meta_from_env,
        _SeatPortfolioEnv,
    )

    close_a = np.asarray([10.0 + i * 0.05 for i in range(80)], dtype=float)
    close_b = np.asarray([20.0 + i * 0.08 for i in range(80)], dtype=float)
    dates = pd.date_range("2026-01-01", periods=len(close_a), freq="B")
    symbol_to_df = {
        "AAA.SZ": pd.DataFrame(
            {
                "date": dates,
                "open": close_a,
                "high": close_a + 0.2,
                "low": close_a - 0.2,
                "close": close_a,
                "volume": np.full(len(close_a), 1_000_000.0),
                "ma5": close_a,
                "ma10": close_a,
                "ma20": close_a,
                "ma60": close_a,
                "macd": np.linspace(-0.1, 0.1, len(close_a)),
                "macdsignal": np.zeros(len(close_a)),
                "macdhist": np.zeros(len(close_a)),
                "rsi14": np.full(len(close_a), 50.0),
                "slowk": np.full(len(close_a), 50.0),
                "slowd": np.full(len(close_a), 50.0),
                "fastj": np.full(len(close_a), 50.0),
                "upperband": close_a + 1.0,
                "middleband": close_a,
                "lowerband": close_a - 1.0,
                "volume_ma5": np.full(len(close_a), 1_000_000.0),
                "volume_ma10": np.full(len(close_a), 1_000_000.0),
            }
        ),
        "BBB.SZ": pd.DataFrame(
            {
                "date": dates,
                "open": close_b,
                "high": close_b + 0.2,
                "low": close_b - 0.2,
                "close": close_b,
                "volume": np.full(len(close_b), 1_000_000.0),
                "ma5": close_b,
                "ma10": close_b,
                "ma20": close_b,
                "ma60": close_b,
                "macd": np.linspace(-0.05, 0.05, len(close_b)),
                "macdsignal": np.zeros(len(close_b)),
                "macdhist": np.zeros(len(close_b)),
                "rsi14": np.full(len(close_b), 50.0),
                "slowk": np.full(len(close_b), 50.0),
                "slowd": np.full(len(close_b), 50.0),
                "fastj": np.full(len(close_b), 50.0),
                "upperband": close_b + 1.0,
                "middleband": close_b,
                "lowerband": close_b - 1.0,
                "volume_ma5": np.full(len(close_b), 1_000_000.0),
                "volume_ma10": np.full(len(close_b), 1_000_000.0),
            }
        ),
    }
    window_size = 20
    seat_symbol_count = 2
    initial_balance = 100_000.0
    meta = {
        "window_size": window_size,
        "seed": 42,
        "state_standardization_mode": "window",
        "action_space_family": "continuous_target_position",
    }
    profile = serving_mod._resolve_observation_profile(dict(meta))
    training_env = _SeatPortfolioEnv(
        symbol_to_df=dict(symbol_to_df),
        window_size=window_size,
        initial_balance=initial_balance,
        trader_id="stable_rl_serving",
        seed=42,
        seat_symbol_count=seat_symbol_count,
        action_space_family="continuous_target_position",
        disable_dynamic_risk_scaling=False,
        enable_fundamental=bool(profile.get("enable_fundamental")),
        enable_sector_features=bool(profile.get("enable_sector_features")),
        enable_sector_weak_moneyflow_features=bool(profile.get("enable_sector_weak_moneyflow_features")),
        enable_sector_raw_facts=bool(profile.get("enable_sector_raw_facts")),
        enable_cyq_features=bool(profile.get("enable_cyq_features")),
        enable_market_env_features=bool(profile.get("enable_market_env_features")),
        enable_market_env_probe_features=bool(profile.get("enable_market_env_probe_features")),
        enable_market_env_raw_facts=bool(profile.get("enable_market_env_raw_facts")),
        enable_market_env_raw_breadth=bool(profile.get("enable_market_env_raw_breadth")),
        enable_stock_behavior_features=bool(profile.get("enable_stock_behavior_features")),
        reward_mode="net_fee",
        turnover_penalty_coef=0.0,
        invalid_action_penalty=0.0,
        risk_pressure_reward_scale=0.0,
        target_position_buckets=[0.0, 0.25, 0.5, 0.75, 1.0],
        state_standardization_mode="window",
    )
    _reset_obs, training_reset_info = training_env.reset(
        seed=0,
        options={"fixed_active_symbols": ["AAA.SZ", "BBB.SZ"]},
    )
    training_active_symbols = _require_str_list(training_reset_info.get("symbols"))
    training_latest_start = min(
        max(0, int(len(training_env._get_or_create_symbol_env(sym).data)) - int(training_env._window_size))
        for sym in training_env._active_symbols
    )
    training_env._current_step = int(training_latest_start)
    training_obs = np.asarray(training_env._build_state(), dtype=np.float32)
    training_risk_meta = _extract_runtime_risk_meta_from_env(training_env._get_or_create_symbol_env("AAA.SZ"))

    signature = {
        "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position",
        "seat_symbol_count": seat_symbol_count,
    }
    contract = serving_mod._resolve_observation_contract(meta=dict(meta), signature=dict(signature))
    bundle = {
        "entry": {"trader_type": "stable", "artifact_id": "artifact-snapshot"},
        "meta": dict(meta),
        "signature": dict(signature),
        "observation_contract": dict(contract),
        "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position",
        "seat_symbol_count": seat_symbol_count,
        "seat_target_position_buckets": [0.0, 0.25, 0.5, 0.75, 1.0],
        "model": object(),
    }
    live_state = build_live_seat_runtime_state(
        trader_type="stable",
        as_of_date="2026-04-03",
        symbol_to_df=dict(symbol_to_df),
        ranked_symbols=list(training_active_symbols),
        owned_symbol_positions={},
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "deployable_cash": initial_balance,
                        "reserved_cash": 0.0,
                        "approved_buying_power": initial_balance,
                        "committed_capital": 0.0,
                    }
                }
            }
        },
        seat_symbol_count=seat_symbol_count,
    )

    assert live_state["status"] == "ready"
    assert _require_str_list(live_state.get("active_symbols")) == training_active_symbols

    serving_env = serving_mod._build_runtime_env(
        bundle=dict(bundle),
        active_symbols=list(training_active_symbols),
        symbol_to_df=dict(symbol_to_df),
        initial_balance=initial_balance,
    )
    latest_start = min(
        max(0, int(len(serving_env._get_or_create_symbol_env(sym).data)) - int(serving_env._window_size))
        for sym in serving_env._active_symbols
    )
    apply_live_state_to_seat_env(
        env=serving_env, live_state=dict(live_state), current_step=int(latest_start),
    )
    serving_obs = np.asarray(serving_env._build_state(), dtype=np.float32)
    serving_risk_meta = _extract_runtime_risk_meta_from_env(serving_env._get_or_create_symbol_env("AAA.SZ"))

    serving_mod._assert_observation_vector_matches_contract(
        stage="rl_serving:test_snapshot_alignment",
        observation_contract=dict(contract),
        observation=serving_obs,
        source="seat_portfolio_env_live_state",
    )

    assert serving_obs.shape == training_obs.shape
    training_observation_shape = training_env.observation_space.shape
    serving_observation_shape = serving_env.observation_space.shape
    assert training_observation_shape is not None
    assert serving_observation_shape is not None
    assert tuple(training_observation_shape) == tuple(training_obs.shape)
    assert tuple(serving_observation_shape) == tuple(serving_obs.shape)
    assert str(live_state.get("status") or "") == "ready"
    assert live_state.get("positions") == {"AAA.SZ": 0.0, "BBB.SZ": 0.0}
    assert live_state.get("avg_costs") == {"AAA.SZ": 0.0, "BBB.SZ": 0.0}
    assert _require_float(live_state.get("balance_cash")) == initial_balance
    assert serving_risk_meta == training_risk_meta
    np.testing.assert_allclose(serving_obs, training_obs, rtol=1e-6, atol=1e-6)

    noop_action = np.asarray([0.0, 0.0], dtype=np.float32)
    with pytest.raises(ValueError, match="observation_only_episode_cannot_execute"):
        serving_env.step(noop_action)
    assert serving_env._balance == initial_balance
    assert serving_env._positions == {"AAA.SZ": 0.0, "BBB.SZ": 0.0}
    np.testing.assert_array_equal(serving_env._build_state(), serving_obs)


def test_training_and_serving_seat_env_snapshots_match_for_same_held_position_world() -> None:
    from zservices.training import rl_serving_runtime as serving_mod
    from zservices.training.rl_serving_runtime_observation import (
        apply_live_state_to_seat_env,
        build_live_seat_runtime_state,
    )
    from zservices.training.rl_training_runtime import _SeatPortfolioEnv

    close = np.asarray([10.0] * 80, dtype=float)
    dates = pd.date_range("2026-01-01", periods=len(close), freq="B")
    symbol_to_df = {
        "AAA.SZ": pd.DataFrame(
            {
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(close), 1_000_000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(close)),
                "macdsignal": np.zeros(len(close)),
                "macdhist": np.zeros(len(close)),
                "rsi14": np.full(len(close), 50.0),
                "slowk": np.full(len(close), 50.0),
                "slowd": np.full(len(close), 50.0),
                "fastj": np.full(len(close), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(close), 1_000_000.0),
                "volume_ma10": np.full(len(close), 1_000_000.0),
            }
        )
    }
    window_size = 20
    initial_balance = 10_000.0
    meta = {
        "window_size": window_size,
        "seed": 42,
        "state_standardization_mode": "window",
        "action_space_family": "continuous_target_position",
    }
    profile = serving_mod._resolve_observation_profile(dict(meta))
    training_env = _SeatPortfolioEnv(
        symbol_to_df=dict(symbol_to_df),
        window_size=window_size,
        initial_balance=initial_balance,
        trader_id="stable_rl_serving",
        seed=42,
        seat_symbol_count=1,
        action_space_family="continuous_target_position",
        disable_dynamic_risk_scaling=False,
        enable_fundamental=bool(profile.get("enable_fundamental")),
        enable_sector_features=bool(profile.get("enable_sector_features")),
        enable_sector_weak_moneyflow_features=bool(profile.get("enable_sector_weak_moneyflow_features")),
        enable_sector_raw_facts=bool(profile.get("enable_sector_raw_facts")),
        enable_cyq_features=bool(profile.get("enable_cyq_features")),
        enable_market_env_features=bool(profile.get("enable_market_env_features")),
        enable_market_env_probe_features=bool(profile.get("enable_market_env_probe_features")),
        enable_market_env_raw_facts=bool(profile.get("enable_market_env_raw_facts")),
        enable_market_env_raw_breadth=bool(profile.get("enable_market_env_raw_breadth")),
        enable_stock_behavior_features=bool(profile.get("enable_stock_behavior_features")),
        reward_mode="net_fee",
        turnover_penalty_coef=0.0,
        invalid_action_penalty=0.0,
        risk_pressure_reward_scale=0.0,
        target_position_buckets=[0.0, 0.25, 0.5, 0.75, 1.0],
        state_standardization_mode="window",
    )
    _obs, info = training_env.reset(seed=0, options={"fixed_active_symbols": ["AAA.SZ"]})
    assert _require_str_list(info.get("symbols")) == ["AAA.SZ"]

    as_of_date = "2026-04-03"
    training_env._balance = 8_000.0
    training_env._positions = {"AAA.SZ": 200.0}
    training_env._avg_costs = {"AAA.SZ": 9.0}
    training_env._purchase_dates = {
        "AAA.SZ": [
            (pd.Timestamp("2026-03-27"), 120.0),
            (pd.Timestamp(as_of_date), 80.0),
        ]
    }
    latest_start = min(
        max(0, int(len(training_env._get_or_create_symbol_env(sym).data)) - int(training_env._window_size))
        for sym in training_env._active_symbols
    )
    training_env._current_step = int(latest_start)
    training_obs = np.asarray(training_env._build_state(), dtype=np.float32)

    signature = {
        "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position",
        "seat_symbol_count": 1,
    }
    contract = serving_mod._resolve_observation_contract(meta=dict(meta), signature=dict(signature))
    bundle = {
        "entry": {"trader_type": "stable", "artifact_id": "artifact-snapshot-held"},
        "meta": dict(meta),
        "signature": dict(signature),
        "observation_contract": dict(contract),
        "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position",
        "seat_symbol_count": 1,
        "seat_target_position_buckets": [0.0, 0.25, 0.5, 0.75, 1.0],
        "model": object(),
    }
    live_state = build_live_seat_runtime_state(
        trader_type="stable",
        as_of_date=as_of_date,
        symbol_to_df=dict(symbol_to_df),
        ranked_symbols=["AAA.SZ"],
        owned_symbol_positions={
            "AAA.SZ": {
                "shares_total": 200.0,
                "sellable_shares": 120.0,
                "locked_shares_today": 80.0,
                "avg_cost": 9.0,
            }
        },
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "deployable_cash": 7_000.0,
                        "reserved_cash": 1_000.0,
                        "approved_buying_power": 8_000.0,
                        "committed_capital": 2_000.0,
                    }
                }
            }
        },
        seat_symbol_count=1,
    )

    assert live_state["status"] == "ready"
    assert live_state.get("positions") == {"AAA.SZ": 200.0}
    assert live_state.get("avg_costs") == {"AAA.SZ": 9.0}
    assert _require_float(live_state.get("balance_cash")) == 8_000.0
    purchase_dates = _require_json_dict(live_state.get("purchase_dates"))
    assert _require_object_list(purchase_dates.get("AAA.SZ")) == [
        (pd.Timestamp("2026-03-29"), 120.0),
        (pd.Timestamp("2026-04-03"), 80.0),
    ]

    serving_env = serving_mod._build_runtime_env(
        bundle=dict(bundle),
        active_symbols=["AAA.SZ"],
        symbol_to_df=dict(symbol_to_df),
        initial_balance=10_000.0,
    )
    latest_start = min(
        max(0, int(len(serving_env._get_or_create_symbol_env(sym).data)) - int(serving_env._window_size))
        for sym in serving_env._active_symbols
    )
    apply_live_state_to_seat_env(
        env=serving_env, live_state=dict(live_state), current_step=int(latest_start),
    )
    serving_obs = np.asarray(serving_env._build_state(), dtype=np.float32)

    assert serving_env._positions == training_env._positions
    assert serving_env._avg_costs == training_env._avg_costs
    assert float(serving_env._balance) == float(training_env._balance)
    assert serving_obs.shape == training_obs.shape
    np.testing.assert_allclose(serving_obs, training_obs, rtol=1e-6, atol=1e-6)


def test_load_serving_bundle_fail_closed_on_signature_mismatch(tmp_path) -> None:
    from zservices.training import rl_serving_runtime as mod

    manifest_path = tmp_path / "runtime_data" / "training_runs" / "rl_trend_demo" / "manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        """
{
  "metadata": {
    "model_compatibility_signature": {
      "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
      "feature_set_id": "feature_set_actual",
      "env_family": "seat_portfolio_v1",
      "action_space_family": "continuous_target_position",
      "seat_symbol_count": 10
    }
  }
}
        """.strip(),
        encoding="utf-8",
    )

    registry_path = tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json"
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    registry_path.write_text(
        f"""
{{
  "incumbents": {{
    "trend": {{
      "artifact_id": "artifact-trend-demo",
      "manifest_path": "{manifest_path.as_posix()}",
      "signature": {{
        "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
        "feature_set_id": "feature_set_registry",
        "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position",
        "seat_symbol_count": 10
      }}
    }}
  }}
}}
        """.strip(),
        encoding="utf-8",
    )

    with pytest.raises(mod.TraderRlServingRuntimeError, match="signature_mismatch:feature_set_id"):
        mod._load_serving_bundle(
            trader_type="trend",
            registry_path=registry_path,
        )


@pytest.mark.parametrize(
    ("registry_quantity", "manifest_quantity"),
    [
        ("current", "current"),
        ("obsolete", "obsolete"),
        (None, None),
        ("current", "obsolete"),
    ],
    ids=["current", "obsolete", "missing", "registry-manifest-mismatch"],
)
def test_load_serving_bundle_enforces_trend_v14_quantity_signature(
    tmp_path: Path, registry_quantity: str | None, manifest_quantity: str | None,
) -> None:
    from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE
    from share.contracts.trading_signal_contracts import BUY_QUANTITY_CONTRACT_VERSION
    from zinfra.persistence.filesystem_model_persistence import FileSystemModelPersistence
    from zservices.training import rl_serving_runtime as runtime

    schema = RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE
    signature = {
        "observation_schema_version": schema,
        "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position",
        "seat_symbol_count": 8,
    }
    quantity_key = "buy_quantity_contract_version"
    versions = {"current": BUY_QUANTITY_CONTRACT_VERSION, "obsolete": "obsolete_quantity_contract_v0"}
    manifest_signature = dict(signature)
    if manifest_quantity is not None:
        manifest_signature[quantity_key] = versions[manifest_quantity]
    registry_signature = dict(signature)
    if registry_quantity is not None:
        registry_signature[quantity_key] = versions[registry_quantity]

    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({
        "status": "completed",
        "metadata": {"observation_schema_version": schema, "model_compatibility_signature": manifest_signature},
    }), encoding="utf-8")
    registry = tmp_path / "trader_rl_incumbent_registry.json"
    artifact_id = "trend-v14-quantity-test"
    artifact_dir = tmp_path / "artifacts"
    registry.write_text(json.dumps({"incumbents": {"trend": {
        "trader_type": "trend",
        "artifact_id": artifact_id,
        "model_artifact_store_base_dir": str(artifact_dir),
        "manifest_path": str(manifest),
        "signature": registry_signature,
    }}}), encoding="utf-8")

    if registry_quantity == manifest_quantity == "current":
        store = FileSystemModelPersistence(base_dir=artifact_dir, auto_backup=False)
        model = {"marker": artifact_id}
        store.save_model(model, artifact_id, {"metadata_state": "final"})
        bundle = runtime._load_serving_bundle(trader_type="trend", registry_path=registry)
        assert bundle["model"] == model
        summary = bundle["signature_summary"]
        assert isinstance(summary, dict)
        assert summary[quantity_key] == BUY_QUANTITY_CONTRACT_VERSION
    else:
        with pytest.raises(runtime.TraderRlServingRuntimeError, match="signature_mismatch:buy_quantity_contract_version"):
            runtime._load_serving_bundle(trader_type="trend", registry_path=registry)


def test_load_serving_bundle_fail_closed_on_non_current_formal_observation_schema(tmp_path) -> None:
    from share.contracts.model_version_contracts import get_formal_rl_observation_schema_version
    from zservices.training import rl_serving_runtime as mod

    manifest_path = tmp_path / "runtime_data" / "training_runs" / "rl_trend_demo" / "manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        """
{
  "metadata": {
    "model_compatibility_signature": {
      "observation_schema_version": "d1_observation_v9_sector13",
      "feature_set_id": "feature_set_legacy",
      "env_family": "seat_portfolio_v1",
      "action_space_family": "continuous_target_position",
      "seat_symbol_count": 8
    }
  }
}
        """.strip(),
        encoding="utf-8",
    )

    registry_path = tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json"
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    registry_path.write_text(
        f"""
{{
  "incumbents": {{
    "trend": {{
      "artifact_id": "artifact-trend-demo",
      "manifest_path": "{manifest_path.as_posix()}",
      "signature": {{
        "observation_schema_version": "d1_observation_v9_sector13",
        "feature_set_id": "feature_set_legacy",
        "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position",
        "seat_symbol_count": 8
      }}
    }}
  }}
}}
        """.strip(),
        encoding="utf-8",
    )

    with pytest.raises(
        mod.TraderRlServingRuntimeError,
        match=(
            "unsupported_formal_observation_schema_version:"
            "d1_observation_v9_sector13:"
            f"expected={get_formal_rl_observation_schema_version('trend')}"
        ),
    ):
        mod._load_serving_bundle(
            trader_type="trend",
            registry_path=registry_path,
        )


def test_formal_serving_rejects_retired_v10_even_when_rollback_is_requested() -> None:
    from share.contracts.model_version_contracts import get_formal_rl_observation_schema_version
    from zservices.training import rl_serving_runtime as mod

    with pytest.raises(
        mod.TraderRlServingRuntimeError,
        match=(
            "unsupported_formal_observation_schema_version:"
            "d1_observation_v10_3_raw_env_sector_facts:"
            f"expected={get_formal_rl_observation_schema_version('trend')}"
        ),
    ):
        mod._validate_formal_serving_observation_schema(
            signature_summary={
                "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"
            },
            trader_type="trend",
        )


@pytest.fixture
def execution_lot_serving_bundle(tmp_path, monkeypatch):
    from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE
    from zservices.training import rl_serving_runtime as runtime

    schema = RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE
    captured = {"observations": [], "loads": []}

    class CaptureModel:
        def predict(self, observation, *, deterministic):
            assert deterministic is True
            captured["observations"].append(np.asarray(observation).copy())
            return np.zeros(8, dtype=np.float32), None

    class Persistence:
        def get_metadata(self, artifact_id):
            return {"metadata_state": "final"}

        def load_model(self, artifact_id):
            captured["loads"].append(artifact_id)
            return CaptureModel()

    monkeypatch.setattr(runtime, "_resolve_filesystem_persistence_for_entry", lambda **kwargs: Persistence())
    monkeypatch.setattr(runtime, "_resolve_filesystem_model_path", lambda **kwargs: tmp_path / "model.zip")
    meta = {
        "observation_schema_version": schema,
        "training_release_lane": "research_only",
        "registry_write_enabled": False,
        "observation_schema_lifecycle": "candidate",
        "window_size": 20,
        "seed": 42,
        "state_standardization_mode": "window",
    }
    signature = {
        "observation_schema_version": schema,
        "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position",
        "seat_symbol_count": 8,
    }
    contract = runtime._resolve_observation_contract(meta=meta, signature=signature)
    signature["feature_set_id"] = contract["feature_set_id"]
    flags = {"research_only_observation_schema_version": schema}

    def load(*, metadata_overrides=None, registry_filename="trader_rl_serving_registry_override.json",
             registry_signature_overrides=None, experiment_flags=flags):
        current_meta = {**meta, **(metadata_overrides or {}), "model_compatibility_signature": signature}
        manifest = tmp_path / "manifest.json"
        manifest_content = json.dumps({"status": "completed", "metadata": current_meta})
        if not manifest.exists() or manifest.read_text(encoding="utf-8") != manifest_content:
            manifest.write_text(manifest_content, encoding="utf-8")
        registry = tmp_path / registry_filename
        registry_content = json.dumps({"incumbents": {"stable": {
            "trader_type": "stable", "artifact_id": "execution-lot-test", "manifest_path": str(manifest),
            "signature": {**signature, **(registry_signature_overrides or {})},
        }}})
        if not registry.exists() or registry.read_text(encoding="utf-8") != registry_content:
            registry.write_text(registry_content, encoding="utf-8")
        return runtime._load_serving_bundle(
            trader_type="stable", registry_path=registry, research_experiment_flags=experiment_flags,
        )

    return load, captured, contract


def test_serving_bundle_loads_real_replaced_artifact_with_unchanged_stat(
    execution_lot_serving_bundle, tmp_path, monkeypatch,
):
    from zinfra.persistence.filesystem_model_persistence import FileSystemModelPersistence
    from zservices.training import rl_serving_runtime as runtime

    load, _, _ = execution_lot_serving_bundle
    store = FileSystemModelPersistence(base_dir=tmp_path / "artifacts", auto_backup=False)
    artifact = "execution-lot-test"
    store.save_model({"marker": "A"}, artifact, {"metadata_state": "final"})
    monkeypatch.setattr(runtime, "_resolve_filesystem_persistence_for_entry", lambda **kwargs: store)
    monkeypatch.setattr(runtime, "_resolve_filesystem_model_path", lambda **kwargs: store.get_model_path(artifact))
    first = load()
    assert first["model"] == {"marker": "A"}
    assert load()["serving_bundle_cache_hit"] is True
    model_path = store.get_model_path(artifact)
    stat = model_path.stat()
    metadata_path = store.get_metadata_path(artifact)
    original_metadata = metadata_path.read_bytes()
    store.save_model({"marker": "B"}, artifact, {"metadata_state": "final"})
    metadata_path.write_bytes(original_metadata)
    os.utime(model_path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert model_path.stat().st_size == stat.st_size
    assert model_path.stat().st_mtime_ns == stat.st_mtime_ns
    replaced = load()
    assert replaced["model"] == {"marker": "B"}
    assert replaced["serving_bundle_cache_hit"] is False
    assert load()["serving_bundle_cache_hit"] is True
    assert metadata_path.read_bytes() == original_metadata


def test_execution_lot_research_serving_loads_and_rechecks_authorization_on_cache_hit(execution_lot_serving_bundle):
    from zservices.training import rl_serving_runtime as runtime

    load, captured, contract = execution_lot_serving_bundle
    first = load()
    repeated = load()
    assert first["observation_contract"] == repeated["observation_contract"] == contract
    assert contract["feature_count"] == 493
    assert contract["enable_execution_lot_context"] is True
    assert contract["enable_holding_age_context"] is False
    assert repeated["serving_bundle_cache_hit"] is True
    with pytest.raises(runtime.TraderRlServingRuntimeError, match="unsupported_formal_observation_schema_version"):
        load(experiment_flags={})
    assert len(captured["loads"]) == 1


@pytest.mark.parametrize(("metadata_overrides", "registry_filename", "experiment_flags"), [
    ({}, "trader_rl_incumbent_registry.json", None),
    ({}, "trader_rl_serving_registry_override.json", None),
    ({}, "trader_rl_serving_registry_override.json", {}),
    ({}, "trader_rl_serving_registry_override.json", {"research_only_observation_schema_version": "d1_observation_v12_holding_age_candidate"}),
    ({"training_release_lane": "formal"}, "trader_rl_serving_registry_override.json", "correct"),
    ({"training_release_lane": ""}, "trader_rl_serving_registry_override.json", "correct"),
    ({"registry_write_enabled": True}, "trader_rl_serving_registry_override.json", "correct"),
    ({"registry_write_enabled": "false"}, "trader_rl_serving_registry_override.json", "correct"),
    ({"registry_write_enabled": None}, "trader_rl_serving_registry_override.json", "correct"),
    ({"observation_schema_lifecycle": "formal"}, "trader_rl_serving_registry_override.json", "correct"),
    ({}, "arbitrary_research_registry.json", "correct"),
])
def test_execution_lot_serving_rejects_formal_or_incomplete_research_authorization(
    execution_lot_serving_bundle, metadata_overrides, registry_filename, experiment_flags,
):
    from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE
    from zservices.training import rl_serving_runtime as runtime

    load, captured, _ = execution_lot_serving_bundle
    flags = {"research_only_observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE}
    with pytest.raises(runtime.TraderRlServingRuntimeError, match="unsupported_formal_observation_schema_version"):
        load(metadata_overrides=metadata_overrides, registry_filename=registry_filename,
             experiment_flags=flags if experiment_flags == "correct" else experiment_flags)
    assert captured["loads"] == []


@pytest.mark.parametrize("other_schema", ["d1_observation_v11_global_market_env_candidate", "d1_observation_v12_holding_age_candidate"])
def test_execution_lot_serving_rejects_other_schema_even_with_matching_dimensions(execution_lot_serving_bundle, other_schema):
    from zservices.training import rl_serving_runtime as runtime

    load, captured, contract = execution_lot_serving_bundle
    assert contract["feature_count"] == 493
    other_contract = runtime._resolve_observation_contract(
        meta={"observation_schema_version": other_schema},
        signature={"env_family": "seat_portfolio_v1", "seat_symbol_count": 8},
    )
    if "v12" in other_schema:
        assert other_contract["feature_count"] == contract["feature_count"]
        assert other_contract["feature_set_id"] != contract["feature_set_id"]
    with pytest.raises(runtime.TraderRlServingRuntimeError, match="signature_mismatch:observation_schema_version"):
        load(registry_signature_overrides={"observation_schema_version": other_schema})
    assert captured["loads"] == []


def test_execution_lot_serving_profile_and_contract_reach_real_environment(execution_lot_serving_bundle):
    from zservices.training import rl_serving_runtime as runtime

    load, captured, contract = execution_lot_serving_bundle
    bundle = load()
    switches = runtime._resolve_serving_observation_switches(meta=bundle["meta"], observation_contract=contract)
    assert switches["enable_execution_lot_context"] is True
    assert switches["enable_holding_age_context"] is False
    frame = _build_price_df([10.0] * 80)
    out = runtime._predict_live_target_position_ratios(
        bundle=bundle, active_symbols=["AAA.SZ"], symbol_to_df={"AAA.SZ": frame},
        live_state={"total_capital_estimate": 50_000.0, "balance_cash": 50_000.0,
                    "positions": {}, "avg_costs": {}, "position_rows": {}},
    )
    observation = captured["observations"][0]
    names = contract["feature_names"]
    assert observation.shape == (493,)
    assert observation[names.index("slot0.slot_reference_buy_lot_nav_ratio")] == pytest.approx(0.02)
    assert observation[names.index("slot1.slot_reference_buy_lot_nav_ratio")] == 0.0
    assert out["observation_feature_count"] == 493
    explicit_disabled = {**contract, "enable_execution_lot_context": False}
    with pytest.raises(runtime.TraderRlServingRuntimeError, match="execution_lot_context_requires_candidate_profile"):
        runtime._resolve_serving_observation_switches(meta=bundle["meta"], observation_contract=explicit_disabled)


def test_execution_quantity_trend_serving_uses_shared_rule(tmp_path, monkeypatch):
    from share.contracts.model_version_contracts import (
        RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE,
        RL_OBSERVATION_SCHEMA_VERSION_FORMAL_BY_TRADER,
        get_rl_observation_schema_lifecycle_for_trader,
    )
    from zservices.training import rl_serving_runtime as runtime

    schema = RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE
    assert RL_OBSERVATION_SCHEMA_VERSION_FORMAL_BY_TRADER["trend"] == schema
    assert {
        trader: version
        for trader, version in RL_OBSERVATION_SCHEMA_VERSION_FORMAL_BY_TRADER.items()
        if trader != "trend"
    } == {
        "stable": "d1_observation_v11_global_market_env_candidate",
        "opportunistic": "d1_observation_v11_global_market_env_candidate",
        "explorer": "d1_observation_v11_global_market_env_candidate",
    }
    assert get_rl_observation_schema_lifecycle_for_trader(schema, trader_type="trend")["lifecycle"] == "formal"
    meta = {
        "observation_schema_version": schema, "training_release_lane": "research_only",
        "registry_write_enabled": False, "observation_schema_lifecycle": "candidate",
        "window_size": 20, "seed": 42, "state_standardization_mode": "window",
    }
    signature = {
        "observation_schema_version": schema, "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position", "seat_symbol_count": 8,
    }
    contract = runtime._resolve_observation_contract(meta=meta, signature=signature)
    switches = runtime._resolve_serving_observation_switches(meta=meta, observation_contract=contract)
    assert switches["enable_execution_quantity_context"] is True
    assert contract["buy_quantity_contract_version"]
    with pytest.raises(runtime.TraderRlServingRuntimeError, match="execution_lot_context_requires_candidate_profile"):
        runtime._resolve_serving_observation_switches(
            meta=meta,
            observation_contract={**contract, "enable_execution_lot_context": False},
        )
    with pytest.raises(runtime.TraderRlServingRuntimeError, match="signature_mismatch:observation_schema_version"):
        runtime._resolve_serving_observation_switches(
            meta=meta,
            observation_contract={**contract, "schema_version": "d1_observation_v13_execution_lot_candidate"},
        )
    symbol = "688008.SH"
    frame = _build_price_df([10.0] * 80)
    bundle = {
        "meta": meta,
        "entry": {"trader_type": "trend"},
        "observation_contract": contract,
        "seat_target_position_buckets": [0.0, 0.25, 0.5, 0.75, 1.0],
        "seat_symbol_count": 8,
        "action_space_family": "continuous_target_position",
    }
    env = runtime._build_runtime_env(
        bundle=bundle, active_symbols=[symbol], symbol_to_df={symbol: frame}, initial_balance=50_000.0,
    )
    names = contract["feature_names"]
    observation, _ = env.reset(seed=0, options={"fixed_active_symbols": [symbol], "observation_only": True})
    assert env._enable_execution_quantity_context is True
    assert observation[names.index("slot0.slot_reference_buy_lot_nav_ratio")] == pytest.approx(0.04)
    runtime._validate_formal_serving_observation_schema(
        signature_summary={"observation_schema_version": schema}, meta=meta,
        registry_path=tmp_path / "trader_rl_serving_registry_override.json",
        research_experiment_flags={"research_only_observation_schema_version": schema},
        trader_type="trend",
    )
    runtime._validate_formal_serving_observation_schema(
        signature_summary={"observation_schema_version": schema}, meta=meta,
        registry_path=tmp_path / "trader_rl_serving_registry.json",
        trader_type="trend",
    )
    for trader_type in ("stable", "opportunistic", "explorer"):
        with pytest.raises(runtime.TraderRlServingRuntimeError, match="unsupported_formal_observation_schema_version"):
            runtime._validate_formal_serving_observation_schema(
                signature_summary={"observation_schema_version": schema}, meta=meta,
                registry_path=tmp_path / "trader_rl_serving_registry.json",
                trader_type=trader_type,
            )


@pytest.mark.parametrize("other_schema", ["d1_observation_v11_global_market_env_candidate", "d1_observation_v12_holding_age_candidate"])
def test_execution_lot_serving_rejects_forged_contract_profile_or_schema(execution_lot_serving_bundle, other_schema):
    from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE
    from zservices.training import rl_serving_runtime as runtime

    _, _, contract = execution_lot_serving_bundle
    with pytest.raises(runtime.TraderRlServingRuntimeError, match="execution_lot_context_requires_candidate_profile"):
        runtime._resolve_serving_observation_switches(
            meta={"observation_schema_version": other_schema}, observation_contract=contract,
        )
    with pytest.raises(runtime.TraderRlServingRuntimeError, match="signature_mismatch:observation_schema_version"):
        runtime._resolve_serving_observation_switches(
            meta={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE},
            observation_contract={**contract, "schema_version": other_schema},
        )
    with pytest.raises(runtime.TraderRlServingRuntimeError, match="signature_mismatch:observation_schema_version"):
        runtime._validate_formal_serving_observation_schema(
            signature_summary={"observation_schema_version": other_schema},
            meta={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE},
            trader_type="stable",
        )


def test_rl_serving_runtime_opportunistic_research_candidate_a_can_override_hold(
    monkeypatch, local_serving_calendar,
) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "manifest_path": "runtime_data/training_runs/rl_opp_demo/manifest.json",
            "meta": {"enable_stock_behavior_features": False},
            "entry": {"artifact_id": "artifact-opp-demo"},
            "signature": {
                "observation_schema_version": "demo",
                "feature_set_id": "demo",
                "seat_symbol_count": 1,
            },
            "signature_summary": {"status": "ok"},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 1,
            "seat_symbol_count_source": "incumbent_signature",
            "serving_bundle_cache_hit": False,
        },
    )
    monkeypatch.setattr(
        mod,
        "_predict_live_target_position_ratios",
        lambda **kwargs: {
            "status": "ready",
            "observation_feature_count": 10,
            "slot_rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position_ratio_raw": 0.99,
                    "target_position": 0.099,
                    "runtime_max_position_size": 0.1,
                    "target_bucket_id": None,
                }
            ],
        },
    )

    class _Behavior:
        amount_ratio_10v10 = 8.5
        return_skew_20d = 0.2
        turnover_spike_freq_20d = 0.4

    class _Provider:
        def get_stock_behavior_features(self, *, symbol: str, trade_date: str):
            _ = (symbol, trade_date)
            return _Behavior()

    import zservices.providers.stock_behavior_provider as behavior_mod

    monkeypatch.setattr(behavior_mod, "StockBehaviorProvider", _Provider)

    kwargs: _PredictTraderRlTargetRowsKwargs = {
        "trader_type": "opportunistic",
        "as_of_date": "2026-04-03",
        "ranked_symbols": ["AAA.SZ"],
        "effective_scores": {"AAA.SZ": 0.9},
        "selection_scores_raw": {"AAA.SZ": 0.3},
        "symbol_to_df": {
            "AAA.SZ": _build_price_df([10.0] * 80),
        },
        "portfolio_context": {
            "seat_state_snapshot": {
                "seats": {
                    "opportunistic": {
                        "deployable_cash": 0.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 0.0,
                        "committed_capital": 10_000.0,
                    }
                }
            }
        },
        "owned_symbol_positions": {
            "AAA.SZ": {
                "shares_total": 100.0,
                "sellable_shares": 100.0,
                "locked_shares_today": 0.0,
                "avg_cost": 9.0,
                "purchase_lots": [
                    {
                        "buy_date": "2026-03-20",
                        "quantity": 100.0,
                        "cost_price": 9.0,
                    }
                ],
            }
        },
        "registry_path": "runtime_data/trader_rl_incumbent_registry.json",
    }

    baseline = mod.predict_trader_rl_target_rows(**kwargs)
    baseline_row = _require_json_rows(baseline["rows"])[0]
    assert baseline_row["action_hint"] == "hold"
    assert baseline_row["research_experiment_candidate_a_applied"] is False

    candidate = mod.predict_trader_rl_target_rows(
        **kwargs,
        research_experiment_flags={"opportunistic_research_candidate_a": True},
    )
    row = _require_json_rows(candidate["rows"])[0]
    assert row["action_hint"] == "reduce"
    assert row["seat_action_mode"] == "held_reduce"
    assert row["research_experiment_candidate_a_applied"] is True
    assert row["research_experiment_candidate_a_hit"] is True
    assert row["research_experiment_candidate_b_hit"] is True
    assert _require_int(row["research_experiment_candidate_a_held_days_estimate"]) >= 5
    candidate_diagnostics = _require_json_dict(candidate["diagnostics"])
    assert candidate_diagnostics["research_experiment_flags"] == {
        "opportunistic_research_candidate_a": True
    }


def test_load_serving_bundle_rejects_failed_manifest_before_model_load(tmp_path) -> None:
    from zservices.training import rl_serving_runtime as mod

    manifest_path = tmp_path / "training_runs" / "failed" / "manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        '{"status": "failed", "stages": {"artifact": {"artifact_id": "failed-artifact"}}}',
        encoding="utf-8",
    )
    registry_path = tmp_path / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "incumbents": {
                    "trend": {
                        "artifact_id": "failed-artifact",
                        "manifest_path": str(manifest_path),
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(mod.TraderRlServingRuntimeError, match="manifest_not_completed:trend:failed"):
        mod._load_serving_bundle(trader_type="trend", registry_path=registry_path)


@pytest.fixture
def stock_behavior_serving_world(serving_date_contract, monkeypatch):
    from zservices.data.stock_behavior_runtime import STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS
    from zservices.providers.stock_behavior_provider import StockBehaviorProvider

    predict, captured = serving_date_contract
    captured["meta_overrides"] = {"enable_stock_behavior_features": True, "state_standardization_mode": "none"}
    raw = _build_price_df([10.0 + index / 10 for index in range(67)])
    features = pd.DataFrame(index=pd.DatetimeIndex(raw["date"]))
    for index, column in enumerate(STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS):
        features[column] = (index + 1) / 10.0 + np.arange(len(features)) / 1000.0
    features["ready_flag"] = 1
    features["missing_reason"] = ""
    response = {"frame": features, "calls": []}

    def provide(self, *, symbol, start_date, end_date):
        response["calls"].append((symbol, start_date, end_date))
        return response["frame"].copy(deep=True)

    monkeypatch.setattr(StockBehaviorProvider, "build_stock_behavior_feature_frame", provide)
    return predict, captured, raw, features, response


def _assert_stock_behavior_values_reach_model(*, captured, expected):
    from strategies.ai_traders.trader_stable_observation import D1_STOCK_BEHAVIOR_FEATURE_NAMES
    from zservices.training import rl_serving_runtime as runtime

    meta = {"enable_fundamental": False, "enable_sector_features": False, "enable_cyq_features": False,
            "enable_market_env_features": False, "enable_stock_behavior_features": True}
    contract = runtime._resolve_observation_contract(
        meta=meta, signature={"env_family": "seat_portfolio_v1", "seat_symbol_count": 1},
    )
    observation = captured["observations"][-1]
    for name in (*D1_STOCK_BEHAVIOR_FEATURE_NAMES, "relative_strength_20d", "volume_ratio_10d"):
        offset = contract["feature_names"].index("slot0." + name)
        assert observation[offset] == pytest.approx(float(expected[name]))
    assert captured["envs"][-1]._get_or_create_symbol_env("AAA.SZ").data["ready_flag"].iloc[-1] == 1


def test_public_stock_behavior_provider_values_override_raw_technical_fallbacks_and_reach_model(stock_behavior_serving_world):
    predict, captured, raw, features, response = stock_behavior_serving_world
    raw["relative_strength_20d"] = -0.75
    raw["volume_ratio_10d"] = 99.0
    original = raw.copy(deep=True)
    feature_original = features.copy(deep=True)
    first = predict({"AAA.SZ": raw})
    assert first["status"] == "ready"
    assert response["calls"] == [("AAA.SZ", "20260101", "20260403")]
    _assert_stock_behavior_values_reach_model(captured=captured, expected=features.iloc[-1])
    repeated = predict({"AAA.SZ": raw})
    assert repeated["rows"] == first["rows"]
    np.testing.assert_array_equal(captured["observations"][-1], captured["observations"][-2])
    pd.testing.assert_frame_equal(raw, original)
    pd.testing.assert_frame_equal(features, feature_original)


def test_public_stock_behavior_complete_prebound_frame_preserves_values_without_provider(stock_behavior_serving_world):
    predict, captured, raw, features, response = stock_behavior_serving_world
    complete = raw.set_index("date").join(features)
    complete["date"] = complete.index
    original = complete.copy(deep=True)
    result = predict({"AAA.SZ": complete})
    assert result["status"] == "ready"
    assert response["calls"] == []
    _assert_stock_behavior_values_reach_model(captured=captured, expected=features.iloc[-1])
    pd.testing.assert_frame_equal(complete, original)


def test_public_stock_behavior_complete_prebound_false_real_bar_flag_keeps_known_dates(stock_behavior_serving_world):
    predict, captured, raw, features, response = stock_behavior_serving_world
    complete = raw.set_index("date").join(features)
    complete["date"] = complete.index
    complete["rl_real_trading_bar"] = True
    complete.loc[complete.index[-3], "rl_real_trading_bar"] = False
    assert predict({"AAA.SZ": complete})["status"] == "ready"
    assert response["calls"] == []
    _assert_stock_behavior_values_reach_model(captured=captured, expected=features.iloc[-1])


@pytest.mark.parametrize(("column", "value"), [
    ("turnover_spike_freq_20d", float("nan")), ("return_skew_20d", float("inf")),
    ("relative_strength_20d", float("nan")), ("volume_ratio_10d", float("inf")), ("ready_flag", 0),
])
def test_public_stock_behavior_complete_prebound_invalid_values_reject_without_provider(stock_behavior_serving_world, column, value):
    from zservices.training.rl_serving_runtime import TraderRlServingRuntimeError

    predict, captured, raw, features, response = stock_behavior_serving_world
    complete = raw.set_index("date").join(features)
    complete["date"] = complete.index
    complete.loc[complete.index[-3], column] = value
    original = complete.copy(deep=True)
    with pytest.raises(TraderRlServingRuntimeError, match="serving_stock_behavior_"):
        predict({"AAA.SZ": complete})
    assert captured["observations"] == []
    assert response["calls"] == []
    pd.testing.assert_frame_equal(complete, original)


def test_public_stock_behavior_complete_prebound_missing_day_rejects_alignment_carry(stock_behavior_serving_world):
    from zservices.training.rl_serving_runtime import TraderRlServingRuntimeError

    predict, captured, raw, features, response = stock_behavior_serving_world
    complete = raw.set_index("date").join(features)
    complete["date"] = complete.index
    complete = complete.drop(index=complete.index[-3])
    original = complete.copy(deep=True)
    with pytest.raises(TraderRlServingRuntimeError, match="serving_stock_behavior_frozen_dates_missing"):
        predict({"AAA.SZ": complete})
    assert captured["observations"] == []
    assert response["calls"] == []
    pd.testing.assert_frame_equal(complete, original)


@pytest.mark.parametrize("partial", ["one_base", "all_base", "missing_ready", "missing_reason"])
def test_public_stock_behavior_partial_prebound_frame_rejected_before_predict(stock_behavior_serving_world, partial):
    from zservices.data.stock_behavior_runtime import STOCK_BEHAVIOR_FEATURE_COLUMNS
    from zservices.training.rl_serving_runtime import TraderRlServingRuntimeError

    predict, captured, raw, features, response = stock_behavior_serving_world
    if partial == "one_base":
        raw[STOCK_BEHAVIOR_FEATURE_COLUMNS[0]] = 0.1
    elif partial == "all_base":
        for column in STOCK_BEHAVIOR_FEATURE_COLUMNS:
            raw[column] = features[column].to_numpy()
    else:
        selected = features.drop(columns=["ready_flag" if partial == "missing_ready" else "missing_reason"])
        raw = raw.set_index("date").join(selected)
        raw["date"] = raw.index
    original = raw.copy(deep=True)
    with pytest.raises(TraderRlServingRuntimeError, match="serving_stock_behavior_"):
        predict({"AAA.SZ": raw})
    assert captured["observations"] == []
    assert response["calls"] == []
    pd.testing.assert_frame_equal(raw, original)


@pytest.mark.parametrize("failure", ["empty", "missing_day", "nan", "inf", "not_ready", "technical_nan", "technical_inf"])
def test_public_stock_behavior_invalid_provider_stops_predict_and_recovers_after_repair(stock_behavior_serving_world, failure):
    from zservices.training.rl_serving_runtime import TraderRlServingRuntimeError

    predict, captured, raw, features, response = stock_behavior_serving_world
    damaged = features.copy(deep=True)
    if failure == "empty":
        damaged = pd.DataFrame()
    elif failure == "missing_day":
        damaged = damaged.drop(index=damaged.index[-3])
    else:
        column = {"nan": "amplitude_mean_20d", "inf": "crash_tail_ratio_20d", "not_ready": "ready_flag",
                  "technical_nan": "relative_strength_20d", "technical_inf": "volume_ratio_10d"}[failure]
        damaged.loc[damaged.index[-3], column] = 0 if failure == "not_ready" else float("inf") if "inf" in failure else float("nan")
    response["frame"] = damaged
    original = raw.copy(deep=True)
    with pytest.raises(TraderRlServingRuntimeError, match="serving_stock_behavior_"):
        predict({"AAA.SZ": raw})
    assert captured["observations"] == []
    response["frame"] = features
    assert predict({"AAA.SZ": raw})["status"] == "ready"
    _assert_stock_behavior_values_reach_model(captured=captured, expected=features.iloc[-1])
    pd.testing.assert_frame_equal(raw, original)


def test_public_stock_behavior_disabled_avoids_provider(stock_behavior_serving_world):
    predict, captured, raw, _, response = stock_behavior_serving_world
    captured["meta_overrides"] = {"enable_stock_behavior_features": False}
    assert predict({"AAA.SZ": raw})["status"] == "ready"
    assert response["calls"] == []


def test_public_stock_behavior_raw_and_prebound_synthetic_missing_facts_match(stock_behavior_serving_world, monkeypatch):
    from strategies.ai_traders.trader_stable_observation import D1_STOCK_BEHAVIOR_FEATURE_NAMES
    from zservices.providers.stock_behavior_provider import StockBehaviorProvider
    from zservices.training.rl_serving_runtime import TraderRlServingRuntimeError

    predict, captured, raw, features, response = stock_behavior_serving_world
    absent_date = features.index[-3]
    complete_features = features.copy(deep=True)

    def provide(self, *, symbol, start_date, end_date):
        response["calls"].append((symbol, start_date, end_date))
        return complete_features.drop(index=absent_date) if symbol == "BBB.SZ" else complete_features.copy(deep=True)

    monkeypatch.setattr(StockBehaviorProvider, "build_stock_behavior_feature_frame", provide)
    missing_day_raw = raw.loc[raw["date"] != absent_date].copy()
    originals = {"AAA.SZ": raw.copy(deep=True), "BBB.SZ": missing_day_raw.copy(deep=True)}
    result = predict({"AAA.SZ": raw, "BBB.SZ": missing_day_raw})
    assert result["status"] == "ready"
    consumed = [*D1_STOCK_BEHAVIOR_FEATURE_NAMES, "relative_strength_20d", "volume_ratio_10d"]
    environment = captured["envs"][-1]
    aligned_missing = environment._symbol_to_df["BBB.SZ"]
    assert not bool(aligned_missing.loc[absent_date, "rl_real_trading_bar"])
    assert aligned_missing.loc[absent_date, consumed].isna().all()
    assert pd.isna(aligned_missing.loc[absent_date, "ready_flag"])
    raw_observation = captured["observations"][-1].copy()
    frozen = {symbol: frame.copy(deep=True) for symbol, frame in environment._symbol_to_df.items()}
    calls_before = list(response["calls"])
    repeated = predict(frozen)
    assert repeated["status"] == "ready"
    assert response["calls"] == calls_before
    np.testing.assert_array_equal(captured["observations"][-1], raw_observation)
    for symbol, original in originals.items():
        pd.testing.assert_frame_equal({"AAA.SZ": raw, "BBB.SZ": missing_day_raw}[symbol], original)
    partially_bound = {symbol: frame.copy(deep=True) for symbol, frame in frozen.items()}
    partially_bound["BBB.SZ"].loc[absent_date, consumed[0]] = 0.5
    with pytest.raises(TraderRlServingRuntimeError, match="serving_stock_behavior_"):
        predict(partially_bound)
    assert response["calls"] == calls_before
    frozen["BBB.SZ"].loc[absent_date, "rl_real_trading_bar"] = True
    predictions_before = len(captured["observations"])
    with pytest.raises(TraderRlServingRuntimeError, match="serving_stock_behavior_"):
        predict(frozen)
    assert len(captured["observations"]) == predictions_before
    assert response["calls"] == calls_before
