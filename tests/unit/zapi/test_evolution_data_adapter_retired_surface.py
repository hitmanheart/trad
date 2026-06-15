"""文件路径：tests/unit/zapi/test_evolution_data_adapter_retired_surface.py
文件名：test_evolution_data_adapter_retired_surface.py
文件职责：约束 zapi 历史 EvolutionDataAdapter 副本退役后不得回流。
"""

from __future__ import annotations

from importlib import import_module
from pathlib import Path

import pytest


def test_zapi_evolution_data_adapter_file_stays_deleted() -> None:
    assert not Path("zapi/adapters/evolution_data_adapter.py").exists()


def test_zapi_evolution_data_adapter_module_is_not_importable() -> None:
    with pytest.raises(ModuleNotFoundError):
        import_module("zapi.adapters.evolution_data_adapter")
