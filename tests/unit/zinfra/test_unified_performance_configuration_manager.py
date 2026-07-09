"""文件路径：tests/unit/zinfra/test_unified_performance_configuration_manager.py
文件名：test_unified_performance_configuration_manager.py
文件职责：覆盖统一性能配置管理器的 JSON 导出契约。
"""

import json
from pathlib import Path

from zinfra.web_performance.unified_performance_engine.configuration_manager import (
    ConfigurationManager,
    OptimizationConfig,
)


def test_export_config_serializes_datetime_and_enum(tmp_path: Path) -> None:
    manager = ConfigurationManager(str(tmp_path / "performance.json"))
    export_path = tmp_path / "exported_performance.json"

    assert manager.export_config(str(export_path)) is True

    payload = json.loads(export_path.read_text(encoding="utf-8"))
    assert isinstance(payload["created_at"], str)
    assert isinstance(payload["updated_at"], str)
    assert payload["profile"] == manager.current_config.profile.value


def test_configuration_manager_payload_annotations_do_not_regress_to_dynamic_any(
    tmp_path: Path,
) -> None:
    annotations = OptimizationConfig.__annotations__

    for annotation in (
        annotations["container_resource_limits"],
        ConfigurationManager.__init__.__annotations__,
        ConfigurationManager._initialize_validators.__annotations__,
    ):
        annotation_text = str(annotation)
        assert "A" + "ny" not in annotation_text

    manager = ConfigurationManager(str(tmp_path / "performance.json"))
    assert manager.validators == {}
