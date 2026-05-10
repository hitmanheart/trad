from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from tools.run_rl_periodic_scratch_challenger import _build_periodic_scratch_challenger_schedule


def test_build_periodic_scratch_challenger_schedule_marks_release_lane_and_scratch_mode() -> None:
    base = {
        "stable": {
            "formal_repeat_runs": 2,
            "stage1_timesteps": 50000,
            "stage2_timesteps": 20000,
            "eval_episodes": 6,
            "disable_incumbent_continue": False,
        }
    }

    out = _build_periodic_scratch_challenger_schedule(
        base_schedule=base,
        traders=["stable"],
        cycle_id="psc_20260509",
        observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        stage1_timesteps=70000,
        stage2_timesteps=28000,
        eval_episodes=4,
        requested_max_parallel_traders=4,
        expected_container="scheduler_iofast",
    )

    node = out["stable"]
    assert node["formal_repeat_runs"] == 1
    assert node["disable_incumbent_continue"] is True
    assert node["training_release_lane"] == "periodic_scratch_challenger"
    assert node["scratch_challenger_cycle_id"] == "psc_20260509"
    assert node["scratch_challenger_schedule_mode"] == "periodic"
    assert node["scratch_challenger_expected_container"] == "scheduler_iofast"
    assert node["scratch_challenger_replace_gate_version"] == "unified_champion_replace_gate_v1"
    assert node["requested_max_parallel_traders"] == 4
    assert node["preferred_container"] == "scheduler_iofast"
    assert node["observation_schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    meta = out["__schedule_meta__"]
    assert meta["training_release_lane"] == "periodic_scratch_challenger"
    assert meta["scratch_challenger_cycle_id"] == "psc_20260509"
