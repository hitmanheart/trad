# 文件路径：config/unified_writeback.py
# 文件名：unified_writeback.py
# 文件职责：承接统一配置主 SSOT 的持久化资格判定和原子 JSON 写入，不管理有效配置或 overlay。

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Mapping
from pathlib import Path


def is_persistable_path(
    key_path: str,
    *,
    main_config_data: Mapping[str, object],
    overlay_managed_prefixes: tuple[str, ...],
    default_config: Mapping[str, object],
) -> bool:
    """Return whether a key belongs to the main config.json writeback domain."""
    for prefix in overlay_managed_prefixes:
        if key_path == prefix or key_path.startswith(prefix + "."):
            return False
    root = key_path.split(".", 1)[0]
    return root in main_config_data or root in default_config


def write_json_atomic(path: Path, data: Mapping[str, object]) -> None:
    """Persist JSON atomically and remove a temporary file after failures."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            delete=False,
            dir=str(path.parent),
            prefix=f".{path.name}.tmp.",
        ) as file:
            tmp_path = file.name
            json.dump(data, file, indent=2, ensure_ascii=False)
            file.flush()
            os.fsync(file.fileno())
        os.replace(tmp_path, path)
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


__all__ = ["is_persistable_path", "write_json_atomic"]
