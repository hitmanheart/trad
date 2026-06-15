"""文件路径：tests/unit/zinfra/persistence/test_unified_data_validation_service_retired_surface.py
文件名：test_unified_data_validation_service_retired_surface.py
文件职责：约束 zinfra.persistence 历史统一验证服务实现退役后不得回流。
"""

from __future__ import annotations

from importlib import import_module
from pathlib import Path

import pytest


def test_unified_data_validation_service_impl_file_stays_deleted() -> None:
    assert not Path("zinfra/persistence/unified_data_validation_service_impl.py").exists()


def test_unified_data_validation_service_impl_module_is_not_importable() -> None:
    with pytest.raises(ModuleNotFoundError):
        import_module("zinfra.persistence.unified_data_validation_service_impl")
