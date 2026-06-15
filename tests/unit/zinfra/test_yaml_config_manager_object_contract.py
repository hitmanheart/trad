"""YamlConfigManager object contract tests."""

# 文件路径：tests/unit/zinfra/test_yaml_config_manager_object_contract.py
# 文件名：test_yaml_config_manager_object_contract.py
# 文件职责：验证 YAML 配置适配器开放配置值类型收窄后仍保持读写行为。

import inspect

from zinfra.external.implementations.config.yaml_config_manager import YamlConfigManager


def test_yaml_config_manager_uses_object_value_contract() -> None:
    assert inspect.signature(YamlConfigManager.load_config).return_annotation == dict[str, object]
    assert inspect.signature(YamlConfigManager.get_config).parameters["default"].annotation is object
    assert inspect.signature(YamlConfigManager.get_config).return_annotation is object
    assert inspect.signature(YamlConfigManager.set_config).parameters["value"].annotation is object


def test_yaml_config_manager_reads_and_writes_mapping_values(tmp_path) -> None:
    path = tmp_path / "config.yaml"
    manager = YamlConfigManager(config_path=str(path))

    manager.set_config("threshold", 0.7)
    manager.set_config("symbols", ["SPY", "QQQ"])
    manager.save_config()

    reloaded = YamlConfigManager()
    config = reloaded.load_config(str(path))

    assert config["threshold"] == 0.7
    assert config["symbols"] == ["SPY", "QQQ"]
    assert reloaded.get_config("missing", "fallback") == "fallback"
