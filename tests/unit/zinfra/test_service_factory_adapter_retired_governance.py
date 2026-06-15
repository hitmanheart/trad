"""ServiceFactoryAdapter retired governance tests."""

# 文件路径：tests/unit/zinfra/test_service_factory_adapter_retired_governance.py
# 文件名：test_service_factory_adapter_retired_governance.py
# 文件职责：约束零生产消费者的 ServiceFactoryAdapter 退役后不得回流。

from __future__ import annotations

from importlib import import_module
from pathlib import Path

import pytest


def test_service_factory_adapter_file_stays_deleted() -> None:
    assert not Path("zinfra/adapters/service_factory_adapter.py").exists()


def test_service_factory_adapter_module_is_not_importable() -> None:
    with pytest.raises(ModuleNotFoundError):
        import_module("zinfra.adapters.service_factory_adapter")
