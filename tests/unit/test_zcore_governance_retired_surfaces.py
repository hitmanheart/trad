"""文件路径：tests/unit/test_zcore_governance_retired_surfaces.py
文件名：test_zcore_governance_retired_surfaces.py
文件职责：约束 zcore.rules.governance 下已退役历史实现不得回流。
"""

from __future__ import annotations

from importlib import import_module
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    ("rel_path", "module_name"),
    [
        ("zcore/rules/governance/health_monitor.py", "zcore.rules.governance.health_monitor"),
        ("zcore/rules/governance/tribe_manager.py", "zcore.rules.governance.tribe_manager"),
        (
            "zcore/rules/governance/evolution_monitor.py",
            "zcore.rules.governance.evolution_monitor",
        ),
    ],
)
def test_zcore_governance_historical_modules_stay_deleted(
    rel_path: str, module_name: str
) -> None:
    assert not Path(rel_path).exists()
    with pytest.raises(ModuleNotFoundError):
        import_module(module_name)
