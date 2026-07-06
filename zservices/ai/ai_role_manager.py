"""
文件路径：zservices/ai/ai_role_manager.py
文件名：ai_role_manager.py
文件职责：提供轻量 AI 角色注册表，供数据需求契约检查和集成测试读取固定角色配置。

This is a lightweight registry for AI roles used by integration/tests to check
data requirements alignment. It intentionally avoids dynamic discovery to keep
dependencies explicit and stable.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from typing import TypedDict

from share.types import DataType


class AIRoleConfig(TypedDict):
    """Fixed AI role config shape used by role data-requirement checks."""

    description: str
    data_requirements: list[str]


@dataclass(frozen=True)
class AIRole:
    """AI role object (minimal contract)."""

    name: str
    config: AIRoleConfig

    def get_required_data_types(self) -> list[DataType]:
        data_types: list[DataType] = []
        for item in self.config["data_requirements"]:
            try:
                data_types.append(DataType.from_string(item))
            except (TypeError, ValueError):
                continue
        return data_types


class AIRoleManager:
    """AI role manager (minimal implementation)."""

    def __init__(self, role_configs: dict[str, AIRoleConfig] | None = None) -> None:
        self._role_configs = role_configs or self._default_role_configs()

    def get_available_roles(self) -> list[str]:
        return sorted(self._role_configs.keys())

    def get_role_config(self, role_name: str) -> AIRoleConfig | None:
        return self._role_configs.get(role_name)

    def get_role(self, role_name: str) -> AIRole | None:
        config = self.get_role_config(role_name)
        if not config:
            return None
        return AIRole(name=role_name, config=config)

    @staticmethod
    def _default_role_configs() -> dict[str, AIRoleConfig]:
        # Must include DRAGON_TIGER_LIST for data flow validation tests.
        return {
            "dragon_tiger_analyst": {
                "description": "Dragon tiger list analyst role (minimal).",
                "data_requirements": [DataType.DRAGON_TIGER_LIST.value],
            },
        }


@cache
def get_ai_role_manager() -> AIRoleManager:
    """Get global AI role manager instance (for integration/tests)."""
    return AIRoleManager()
