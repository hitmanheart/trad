"""
文件路径：tests/unit/share/contracts/test_model_version_lifecycle_contracts.py
文件名：test_model_version_lifecycle_contracts.py
文件职责：验证模型版本生命周期共享契约，确保 formal / history_only 留痕稳定可读。
"""

from __future__ import annotations

from share.contracts.model_version_contracts import (
    get_style_fit_shadow_supervised_version_contract,
    get_rl_observation_schema_lifecycle,
    get_stock_selection_feature_set_lifecycle,
)


def test_stock_selection_feature_set_lifecycle_marks_v5_history_only_and_v6_formal() -> None:
    assert get_stock_selection_feature_set_lifecycle("stock_selection_features_v5") == {
        "feature_set_version": "stock_selection_features_v5",
        "lifecycle": "history_only",
        "history_only": True,
        "is_formal": False,
    }
    assert get_stock_selection_feature_set_lifecycle("stock_selection_features_v6_sector_top3") == {
        "feature_set_version": "stock_selection_features_v6_sector_top3",
        "lifecycle": "formal",
        "history_only": False,
        "is_formal": True,
    }


def test_rl_observation_schema_lifecycle_marks_v5_history_only_and_v9_formal() -> None:
    assert get_rl_observation_schema_lifecycle("d1_observation_v5") == {
        "observation_schema_version": "d1_observation_v5",
        "lifecycle": "history_only",
        "history_only": True,
        "is_formal": False,
    }
    assert get_rl_observation_schema_lifecycle("d1_observation_v9_sector13") == {
        "observation_schema_version": "d1_observation_v9_sector13",
        "lifecycle": "formal",
        "history_only": False,
        "is_formal": True,
    }


def test_style_fit_shadow_version_contract_matches_current_formal_blend_boundary() -> None:
    contract = get_style_fit_shadow_supervised_version_contract()

    assert contract["status"] == "formal_blend_enabled"
    notes = list(contract.get("notes") or [])
    assert any("小权重混入 LGBM 主分" in str(item) for item in notes)
    assert any("不得直接进入真钱裁决或 RL 真值标签" in str(item) for item in notes)
