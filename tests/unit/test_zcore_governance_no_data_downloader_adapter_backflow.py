# 文件路径：tests/unit/test_zcore_governance_no_data_downloader_adapter_backflow.py
# 文件名：test_zcore_governance_no_data_downloader_adapter_backflow.py
# 文件职责：约束 zcore 历史治理工厂退役后不得回流，也不得恢复对 zservices 下载适配器的反向依赖。

from importlib import import_module
from pathlib import Path

import pytest


def test_zcore_governance_service_factory_file_stays_deleted() -> None:
    assert not Path("zcore/rules/governance/service_factory.py").exists()


def test_zcore_governance_service_factory_module_is_not_importable() -> None:
    with pytest.raises(ModuleNotFoundError):
        import_module("zcore.rules.governance.service_factory")
