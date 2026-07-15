"""
文件路径：tests/unit/zinfra/persistence/test_unified_data_manager_factory_contract.py
文件名：test_unified_data_manager_factory_contract.py
文件职责：验证 UnifiedDataManagerFactory 开放构造参数的 object 契约收窄。
"""

from __future__ import annotations

import inspect
from types import SimpleNamespace
from unittest.mock import Mock

from zinfra.persistence.unified_data_manager_factory import (
    UnifiedDataManagerFactory,
    clear_configured_unified_data_manager_factory_for_tests,
    configure_unified_data_manager_factory,
    get_unified_data_manager_factory,
    reset_unified_data_manager_factory,
    resolve_unified_data_manager_factory,
)


def test_factory_open_parameters_expose_object_contract() -> None:
    get_instance_sig = inspect.signature(UnifiedDataManagerFactory.get_instance)
    create_instance_sig = inspect.signature(UnifiedDataManagerFactory.create_instance)

    assert get_instance_sig.parameters["kwargs"].annotation is object
    assert create_instance_sig.parameters["data_loader"].annotation is object


def test_resolve_unified_data_manager_factory_prefers_explicit_and_owner_injection() -> None:
    explicit_factory = Mock()
    owner_public = SimpleNamespace(data_manager_factory=Mock())
    owner_private = SimpleNamespace(_data_manager_factory=Mock())

    assert resolve_unified_data_manager_factory(explicit_factory) is explicit_factory
    assert resolve_unified_data_manager_factory(owner=owner_public) is owner_public.data_manager_factory
    assert resolve_unified_data_manager_factory(owner=owner_private) is owner_private._data_manager_factory


def test_resolve_unified_data_manager_factory_falls_back_to_default_factory() -> None:
    factory = UnifiedDataManagerFactory()
    configure_unified_data_manager_factory(lambda: factory)
    try:
        resolved = resolve_unified_data_manager_factory()
        assert resolved is get_unified_data_manager_factory()
        assert resolved is factory
    finally:
        reset_unified_data_manager_factory()
        clear_configured_unified_data_manager_factory_for_tests()
