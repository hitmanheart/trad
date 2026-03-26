from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from tools.run_rl_shadow_reset_diagnostic import _build_shadow_reset_diagnostic_schedule


def test_build_shadow_reset_diagnostic_schedule_marks_explicit_diagnostic() -> None:
    base = {
        "trend": {
            "formal_repeat_runs": 2,
            "stage1_timesteps": 50000,
            "stage2_timesteps": 20000,
            "shadow_reset_enabled": False,
        }
    }

    out = _build_shadow_reset_diagnostic_schedule(
        base_schedule=base,
        trader_type="trend",
        observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        stage1_timesteps=70000,
        stage2_timesteps=28000,
        eval_episodes=4,
    )

    node = out["trend"]
    assert node["shadow_reset_enabled"] is True
    assert node["force_shadow_reset_candidate"] is True
    assert node["registry_write_enabled"] is False
    assert node["request_purpose"] == "shadow_reset_diagnostic"
    meta = out["__schedule_meta__"]
    assert meta["diagnostic_only"] is True
    assert meta["diagnostic_kind"] == "shadow_reset_diagnostic"
    assert meta["shadow_reset_diagnostic_allowed"] is True
