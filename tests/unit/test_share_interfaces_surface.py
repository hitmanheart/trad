"""
文件路径：tests/unit/test_share_interfaces_surface.py
文件名：test_share_interfaces_surface.py
主要功能/职责：约束 share.interfaces 聚合入口只暴露当前正式主链在用的接口，防止历史兼容导出回流。
"""

from __future__ import annotations

from pathlib import Path

import share.interfaces as share_interfaces
import share.interfaces.i_service_factory as service_factory_module


def test_share_interfaces_keeps_formal_exports_and_retires_zero_consumer_exports() -> None:
    formal_names = [
        "IAuditService",
        "IIndicatorCalculator",
        "IMarketEnvJudge",
        "IValidationCacheManager",
    ]
    for name in formal_names:
        assert hasattr(share_interfaces, name), f"{name} 应继续作为 share.interfaces 正式聚合导出"

    retired_names = [
        "ILogger",
        "IServiceContainer",
        "IServiceFactoryAdapter",
        "IUnifiedServiceFactory",
        "IUnifiedServiceRegistry",
        "ValidationLevel",
    ]
    for name in retired_names:
        assert not hasattr(share_interfaces, name), f"{name} 不应回流到 share.interfaces 聚合入口"


def test_retired_share_interface_legacy_files_do_not_return() -> None:
    assert not hasattr(service_factory_module, "IServiceFactoryAdapter")
    assert not hasattr(service_factory_module, "IUnifiedServiceFactory")
    assert not Path("share/interfaces/i_service_container.py").exists()
    assert not Path("share/interfaces/i_unified_service_registry.py").exists()
    assert not Path("share/types/service_types.py").exists()
