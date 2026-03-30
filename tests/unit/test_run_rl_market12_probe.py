from __future__ import annotations

from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE
from tools.run_rl_market12_probe import _build_market12_probe_schedule


def test_build_market12_probe_schedule_keeps_probe_isolated() -> None:
    base = {
        "opportunistic": {
            "formal_repeat_runs": 2,
            "stage1_timesteps": 50000,
            "stage2_timesteps": 20000,
            "registry_write_enabled": True,
        },
        "explorer": {
            "formal_repeat_runs": 2,
            "stage1_timesteps": 50000,
            "stage2_timesteps": 20000,
            "registry_write_enabled": True,
        },
    }

    out = _build_market12_probe_schedule(
        base_schedule=base,
        trader_types=["opportunistic", "explorer"],
        observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE,
        stage1_timesteps=24000,
        stage2_timesteps=12000,
        eval_episodes=4,
    )

    assert out["opportunistic"]["registry_write_enabled"] is False
    assert out["explorer"]["registry_write_enabled"] is False
    assert out["opportunistic"]["request_purpose"] == "market12_probe"
    assert out["explorer"]["observation_schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE
    meta = out["__schedule_meta__"]
    assert meta["diagnostic_only"] is True
    assert meta["diagnostic_kind"] == "market12_probe"


def test_build_market12_probe_schedule_rejects_empty_trader_list() -> None:
    base = {
        "opportunistic": {
            "formal_repeat_runs": 2,
            "stage1_timesteps": 50000,
            "stage2_timesteps": 20000,
            "registry_write_enabled": True,
        }
    }

    try:
        _build_market12_probe_schedule(
            base_schedule=base,
            trader_types=[],
            observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE,
            stage1_timesteps=24000,
            stage2_timesteps=12000,
            eval_episodes=4,
        )
    except ValueError as exc:
        assert str(exc) == "market12_probe_trader_types_empty"
        return
    raise AssertionError("expected ValueError for empty trader list")
