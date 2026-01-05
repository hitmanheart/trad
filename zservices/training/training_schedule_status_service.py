"""
文件路径：zservices/training/training_schedule_status_service.py
文件名：training_schedule_status_service.py
主要功能/职责：
- migration shim：为调度器提供 `load_training_schedule()` 的稳定导入面。
- 读取 `config/training_schedule.json`（缺失则返回空 dict，不误触发训练任务）。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DEFAULT_TRAINING_SCHEDULE_PATH = Path("config") / "training_schedule.json"


def load_training_schedule(
    *,
    config_path: str | Path | None = None,
) -> dict[str, Any]:
    """加载训练计划配置。

    约束：
    - 缺文件/空文件/非法 JSON：返回空 dict（由上游决定是否创建训练任务）。
    - 仅做读取与最小结构校验：不在这里发明默认计划，避免误触发训练。
    """
    path = Path(config_path) if config_path is not None else DEFAULT_TRAINING_SCHEDULE_PATH
    try:
        if not path.exists():
            return {}
        raw = path.read_text(encoding="utf-8")
        if not raw.strip():
            return {}
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


__all__ = ["DEFAULT_TRAINING_SCHEDULE_PATH", "load_training_schedule"]
