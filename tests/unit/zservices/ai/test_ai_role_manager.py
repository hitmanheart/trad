"""
文件路径：tests/unit/zservices/ai/test_ai_role_manager.py
文件名：test_ai_role_manager.py
文件职责：验证 AI 角色注册表的固定配置契约，避免数据需求配置退回宽泛 Any 或空转集成检查。
"""

from __future__ import annotations

from share.types import DataType
from zservices.ai.ai_role_manager import AIRoleManager


def test_default_ai_role_config_exposes_dragon_tiger_requirement() -> None:
    manager = AIRoleManager()

    config = manager.get_role_config("dragon_tiger_analyst")

    assert config is not None
    assert config["description"]
    assert DataType.DRAGON_TIGER_LIST.value in config["data_requirements"]


def test_ai_role_required_data_types_are_parsed_from_fixed_config() -> None:
    manager = AIRoleManager(
        {
            "custom_role": {
                "description": "Custom role",
                "data_requirements": [
                    DataType.DRAGON_TIGER_LIST.value,
                    "not_a_data_type",
                ],
            }
        }
    )

    role = manager.get_role("custom_role")

    assert role is not None
    assert role.get_required_data_types() == [DataType.DRAGON_TIGER_LIST]
