"""
文件路径：tests/unit/test_zinfra_di_surface_governance.py
文件名：test_zinfra_di_surface_governance.py
文件职责：约束 zinfra.di 与 zinfra.external.implementations 的聚合导出面只保留当前正式 DI 入口，防止历史容器导出回流。
"""

from __future__ import annotations

import zinfra.adapters as zinfra_adapters
import zinfra.di as zinfra_di
import zinfra.external.implementations as external_impl


def test_zinfra_di_keeps_formal_exports_and_retires_audit_container_reexport() -> None:
    assert hasattr(zinfra_di, "Container")
    assert hasattr(zinfra_di, "ServiceBootstrap")
    assert hasattr(zinfra_di, "get_container")
    assert not hasattr(zinfra_di, "AuditServiceContainer")


def test_zinfra_external_implementations_does_not_reexport_audit_container() -> None:
    assert not hasattr(external_impl, "YamlConfigManager")
    assert not hasattr(external_impl, "CsvDataManager")
    assert not hasattr(external_impl, "ServiceGovernanceFactory")
    assert not hasattr(external_impl, "AuditServiceContainer")


def test_zinfra_adapters_does_not_reexport_implementation_classes() -> None:
    assert not hasattr(zinfra_adapters, "AuditServiceAdapter")
    assert not hasattr(zinfra_adapters, "LoggerAdapter")
    assert not hasattr(zinfra_adapters, "ServiceFactoryAdapter")
