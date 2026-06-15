# 文件路径：tests/unit/zinfra/test_app_config_manager_object_contract.py
# 文件名：test_app_config_manager_object_contract.py
# 文件职责：回归测试应用配置管理器的开放配置值契约，避免重新退回 Any。

from __future__ import annotations

from inspect import signature

from zinfra.config.app_config_manager import AppConfigManager, get_config, set_config


def test_app_config_manager_keeps_object_value_contract() -> None:
    manager_get_sig = signature(AppConfigManager.get)
    manager_set_sig = signature(AppConfigManager.set)
    module_get_sig = signature(get_config)
    module_set_sig = signature(set_config)

    assert manager_get_sig.parameters["default"].annotation is object
    assert manager_get_sig.return_annotation is object
    assert manager_set_sig.parameters["value"].annotation is object
    assert module_get_sig.parameters["default"].annotation is object
    assert module_get_sig.return_annotation is object
    assert module_set_sig.parameters["value"].annotation is object


def test_app_config_manager_object_contract_preserves_nested_values() -> None:
    manager = AppConfigManager(default_config={"service": {"enabled": True}})

    assert manager.get("service.enabled") is True
    assert manager.get("service.missing", default={"fallback": 1}) == {"fallback": 1}

    payload = {"thresholds": [1, 2, 3], "mode": "safe"}
    manager.set("service.payload", payload)
    assert manager.get("service.payload") == payload
