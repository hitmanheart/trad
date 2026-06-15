"""文件路径：tests/contracts/test_share_governance_retired_surface.py
文件名：test_share_governance_retired_surface.py
文件职责：约束 share.governance 历史 service_factory 实现退役后不得回流。
"""

from __future__ import annotations

from importlib import import_module
from pathlib import Path

import pytest


def test_share_governance_service_factory_file_stays_deleted() -> None:
    assert not Path("share/governance/service_factory.py").exists()


def test_share_governance_service_factory_module_is_not_importable() -> None:
    with pytest.raises(ModuleNotFoundError):
        import_module("share.governance.service_factory")
