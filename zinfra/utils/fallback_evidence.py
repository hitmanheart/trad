"""
File: zinfra/utils/fallback_evidence.py
Name: fallback_evidence.py
Purpose: Best-effort runtime evidence writer for fallback counters (atomic write).

文件路径: zinfra/utils/fallback_evidence.py
文件名: fallback_evidence.py
主要功能/职责: 以 best-effort 方式把"降级/兼容/错误输入"的计数快照落盘到 runtime_data（原子写入），用于治理证据闭环；不作为生产语义依赖。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

from .atomic_file_writer import AtomicFileWriter

JsonDict = dict[str, object]


def fallback_counters_path(*, runtime_dir: Path | None = None) -> Path:
    """返回 legacy_fallback_counters.json 的落盘路径。

    约束：
    - 仅用于证据/治理（best-effort），不应作为业务逻辑的强依赖；
    - runtime_dir 由调用方提供（避免引入跨层依赖与循环导入）。
    """

    base = runtime_dir if runtime_dir is not None else Path("runtime_data")
    return base / "legacy_fallback_counters.json"


def write_fallback_evidence(
    *,
    module_key: str,
    counters: Mapping[str, int],
    runtime_dir: Path | None = None,
) -> None:
    """把 counters 快照写入 runtime_data/legacy_fallback_counters.json（best-effort）。

    JSON Schema（schema_version=1）：
    {
      "generated_at": "...",
      "schema_version": 1,
      "modules": {
        "<module_key>": {"<counter_name>": <int>, ...}
      }
    }
    """

    try:
        path = fallback_counters_path(runtime_dir=runtime_dir)

        existing: JsonDict = {}
        if path.exists():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(raw, Mapping):
                    existing = dict(raw)
            except (OSError, json.JSONDecodeError, TypeError, ValueError):
                existing = {}

        raw_modules = existing.get("modules")
        modules = dict(raw_modules) if isinstance(raw_modules, dict) else {}
        modules[str(module_key)] = {str(k): int(v) for k, v in dict(counters).items()}

        payload: JsonDict = {
            "generated_at": datetime.now().isoformat(),
            "schema_version": 1,
            "modules": modules,
        }

        AtomicFileWriter(backup=False).write_json_atomic(
            str(path),
            payload,
            indent=2,
            backup=False,
        )
    except (OSError, TypeError, ValueError):
        # 证据写入失败不应影响业务语义
        return


__all__ = ["fallback_counters_path", "write_fallback_evidence"]
