"""
文件路径：tests/unit/config/test_unified_writeback.py
文件名：test_unified_writeback.py
文件职责：保护统一配置主 SSOT 的写回资格与原子 JSON 落盘语义。
"""

from __future__ import annotations

import json
from pathlib import Path

from config.unified_writeback import is_persistable_path, write_json_atomic


def test_is_persistable_path_rejects_overlay_and_accepts_main_default_keys() -> None:
    main_config = {"risk_management": {"max_daily_loss": 0.05}}
    defaults: dict[str, dict[str, object]] = {"risk_management": {}, "training": {}}
    overlays = ("visualization", "strategies.definitions")

    assert is_persistable_path(
        "risk_management.max_daily_loss",
        main_config_data=main_config,
        overlay_managed_prefixes=overlays,
        default_config=defaults,
    )
    assert is_persistable_path(
        "training.epochs",
        main_config_data=main_config,
        overlay_managed_prefixes=overlays,
        default_config=defaults,
    )
    assert not is_persistable_path(
        "visualization.theme",
        main_config_data=main_config,
        overlay_managed_prefixes=overlays,
        default_config=defaults,
    )


def test_write_json_atomic_persists_payload_without_temp_files(tmp_path: Path) -> None:
    target = tmp_path / "config.json"

    write_json_atomic(target, {"risk_management": {"max_daily_loss": 0.07}})

    assert json.loads(target.read_text(encoding="utf-8")) == {"risk_management": {"max_daily_loss": 0.07}}
    assert list(tmp_path.glob(".config.json.tmp.*")) == []
