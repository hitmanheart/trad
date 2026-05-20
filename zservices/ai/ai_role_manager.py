"""AI role manager.

This is a lightweight registry for AI roles used by integration/tests to check
data requirements alignment. It intentionally avoids dynamic discovery to keep
dependencies explicit and stable.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from share.types import DataType


@dataclass(frozen=True)
class AIRole:
    """AI role object (minimal contract)."""

    name: str
    config: dict[str, Any]

    def get_required_data_types(self) -> list[DataType]:
        requirements = self.config.get("data_requirements", [])
        data_types: list[DataType] = []
        for item in requirements:
            try:
                data_types.append(DataType.from_string(item))
            except (TypeError, ValueError):
                continue
        return data_types


class AIRoleManager:
    """AI role manager (minimal implementation)."""

    def __init__(self, role_configs: dict[str, dict[str, Any]] | None = None) -> None:
        self._role_configs = role_configs or self._default_role_configs()

    def get_available_roles(self) -> list[str]:
        return sorted(self._role_configs.keys())

    def get_role_config(self, role_name: str) -> dict[str, Any] | None:
        return self._role_configs.get(role_name)

    def get_role(self, role_name: str) -> AIRole | None:
        config = self.get_role_config(role_name)
        if not config:
            return None
        return AIRole(name=role_name, config=config)

    @staticmethod
    def _default_role_configs() -> dict[str, dict[str, Any]]:
        # Must include DRAGON_TIGER_LIST for data flow validation tests.
        return {
            "dragon_tiger_analyst": {
                "description": "Dragon tiger list analyst role (minimal).",
                "data_requirements": [DataType.DRAGON_TIGER_LIST.value],
            },
        }


_role_manager_instance: AIRoleManager | None = None


def get_ai_role_manager() -> AIRoleManager:
    """Get global AI role manager instance (for integration/tests)."""
    global _role_manager_instance
    if _role_manager_instance is None:
        _role_manager_instance = AIRoleManager()
    return _role_manager_instance
