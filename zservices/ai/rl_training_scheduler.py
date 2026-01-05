"""
文件路径：zservices/ai/rl_training_scheduler.py
文件名：rl_training_scheduler.py
主要功能：migration shim（恢复 legacy import surface）
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any


def _is_test_env() -> bool:
    return bool(os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("UNITTEST_RUNNING"))


def run_scheduled_training_task(
    *,
    trader_type: str,
    window_days: int | None = None,
    trigger_source: str | None = None,
    extra_metadata: dict[str, Any] | None = None,
) -> bool:
    """调度器入口（shim）。

    当前阶段：仅保证导入不崩溃 + 明确 fail-fast（返回 False）。
    """
    _ = window_days
    _ = trigger_source

    if _is_test_env():
        return False

    try:
        runtime_dir = Path("runtime_data")
        runtime_dir.mkdir(parents=True, exist_ok=True)
        path = runtime_dir / "training_history.json"

        entry: dict[str, Any] = {
            "timestamp": datetime.now().isoformat(),
            "status": "not_implemented",
            "trader_type": str(trader_type),
            "message": "rl_training_scheduler shim: RL 训练 runtime 未接入",
            "metadata": dict(extra_metadata or {}),
        }

        history: list[dict[str, Any]] = []
        if path.exists():
            raw = path.read_text(encoding="utf-8")
            obj = json.loads(raw) if raw.strip() else []
            if isinstance(obj, list):
                history = [x for x in obj if isinstance(x, dict)]

        history.append(entry)
        if len(history) > 200:
            history = history[-200:]

        path.write_text(
            json.dumps(history, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    except Exception:
        return False

    return False


__all__ = ["run_scheduled_training_task"]
