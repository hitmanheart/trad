"""
文件路径：tests/unit/zinfra/persistence/test_unified_data_manager_factory_contract.py
文件名：test_unified_data_manager_factory_contract.py
文件职责：验证 UnifiedDataManagerFactory 开放构造参数的 object 契约收窄。
"""

from __future__ import annotations

import inspect

from zinfra.persistence.unified_data_manager_factory import UnifiedDataManagerFactory


def test_factory_open_parameters_expose_object_contract() -> None:
    get_instance_sig = inspect.signature(UnifiedDataManagerFactory.get_instance)
    create_instance_sig = inspect.signature(UnifiedDataManagerFactory.create_instance)

    assert get_instance_sig.parameters["kwargs"].annotation is object
    assert create_instance_sig.parameters["data_loader"].annotation is object
