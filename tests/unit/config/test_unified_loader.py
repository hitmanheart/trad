"""
文件路径：tests/unit/config/test_unified_loader.py
文件名：test_unified_loader.py
文件职责：保护统一配置 loader 的 JSON 回退与既有 overlay 合并语义。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from config.unified_loader import load_json_config, merge_additional_configs


def test_load_json_config_uses_fresh_default_for_missing_file(tmp_path: Path) -> None:
    payload = load_json_config(
        tmp_path / "missing.json",
        default_config=lambda: {"system": {"log_level": "INFO"}},
        logger=logging.getLogger(__name__),
    )

    assert payload == {"system": {"log_level": "INFO"}}


def test_merge_additional_configs_preserves_existing_overlay_paths(tmp_path: Path) -> None:
    (tmp_path / "strategies.yml").write_text("stable:\n  enabled: true\n", encoding="utf-8")
    system_dir = tmp_path / "system"
    system_dir.mkdir()
    (system_dir / "visualization_config.yaml").write_text("theme: light\n", encoding="utf-8")
    (system_dir / "evolution_enhancement_config.yaml").write_text(
        "evolution_enhancement:\n  enabled: true\n",
        encoding="utf-8",
    )
    strategy_dir = tmp_path / "strategies"
    strategy_dir.mkdir()
    (strategy_dir / "trend.json").write_text(json.dumps({"window": 20}), encoding="utf-8")
    payload: dict[str, object] = {"strategies": {"default": "stable"}}

    merge_additional_configs(
        payload,
        config_dir=tmp_path,
        load_json=lambda path: json.loads(path.read_text(encoding="utf-8")),
        logger=logging.getLogger(__name__),
    )

    strategies = payload["strategies"]
    assert isinstance(strategies, dict)
    assert strategies["default"] == "stable"
    assert strategies["definitions"] == {"stable": {"enabled": True}}
    assert strategies["configs"] == {"trend": {"window": 20}}
    assert payload["visualization"] == {"theme": "light"}
    assert payload["evolution_enhancement"] == {"enabled": True}
