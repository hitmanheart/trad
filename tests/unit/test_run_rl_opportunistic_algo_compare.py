import json
from pathlib import Path

from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from tools.run_rl_opportunistic_algo_compare import (
    _build_algo_compare_schedule,
    _extract_child_batch_payload,
)


def test_build_algo_compare_schedule_disables_registry_and_continue() -> None:
    base = {
        "opportunistic": {
            "formal_repeat_runs": 2,
            "stage1_timesteps": 50000,
            "stage2_timesteps": 20000,
            "eval_episodes": 6,
            "shadow_reset_enabled": True,
        }
    }

    out = _build_algo_compare_schedule(
        base_schedule=base,
        algo_family="ppo",
        observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        stage1_timesteps=20000,
        stage2_timesteps=8000,
        eval_episodes=4,
        optimization_lane="algo_tune",
        optimization_pack_id="opp_algo_cmp_v1",
    )

    node = out["opportunistic"]
    assert node["algo_family_override"] == "ppo"
    assert node["registry_write_enabled"] is False
    assert node["disable_incumbent_continue"] is True
    assert node["shadow_reset_enabled"] is False
    assert node["stage1_timesteps"] == 20000
    assert node["stage2_timesteps"] == 8000
    assert node["eval_episodes"] == 4
    assert node["optimization_lane"] == "algo_tune"


def test_extract_child_batch_payload_supports_multiline_json_stdout(tmp_path: Path) -> None:
    batch_path = tmp_path / "batch.json"
    batch_path.write_text(
        json.dumps({"batch_id": "b1", "results_by_trader_type": {"opportunistic": {"result": {"run_id": "r1"}}}}, ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )

    batch_obj, batch_result_path = _extract_child_batch_payload(
        {
            "stdout": json.dumps(
                {"status": "success", "batch_id": "b1", "result_path": str(batch_path.as_posix())},
                ensure_ascii=False,
                indent=2,
            )
        }
    )

    assert str(batch_result_path.as_posix()) == str(batch_path.as_posix())
    assert str(batch_obj.get("batch_id") or "") == "b1"
