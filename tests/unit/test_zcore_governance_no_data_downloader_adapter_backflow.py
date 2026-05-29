# 文件路径：tests/unit/test_zcore_governance_no_data_downloader_adapter_backflow.py
# 文件名：test_zcore_governance_no_data_downloader_adapter_backflow.py
# 文件职责：防止 zcore 历史治理工厂恢复对 zservices 下载适配器的反向依赖。

from pathlib import Path
from typing import Any, cast


def test_zcore_governance_factory_does_not_expose_data_downloader_adapter() -> None:
    from zcore.rules.governance.service_factory import ServiceGovernanceFactory

    factory = cast(Any, ServiceGovernanceFactory)()

    assert not hasattr(factory, "create_unified_data_downloader_adapter")


def test_zcore_governance_factory_does_not_import_zservices_download_adapter() -> None:
    source = Path("zcore/rules/governance/service_factory.py").read_text(encoding="utf-8")

    assert "zservices.data_download_adapter" not in source
