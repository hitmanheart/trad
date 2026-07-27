"""
文件路径：tests/unit/zservices/training/test_rl_training_runtime_metadata.py
文件名：test_rl_training_runtime_metadata.py
文件职责：验证 RL runtime 元数据的冻结配置与奖励候选包边界。
"""

from zservices.training.rl_training_runtime_metadata import _apply_reward_candidate_pack_overrides


def test_reward_candidate_pack_does_not_override_frozen_optuna_configuration() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "opportunistic_reward_regression_v2a1",
        "algo_overrides": {"ent_coef": 0.011714829590529045},
        "frozen_optuna_handoff": {"configuration_lock": True},
    }

    result = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="opportunistic")

    assert result["status"] == "skipped_frozen_optuna_configuration"
    assert meta["algo_overrides"] == {"ent_coef": 0.011714829590529045}
