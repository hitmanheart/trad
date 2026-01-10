"""
Path: zservices/ai/rl_training_scheduler.py
File: rl_training_scheduler.py
Role: migration shim -> rl_training_runtime (Phase C1)

PAD: ============================================================================================================
PAD: (ASCII padding to avoid Windows tool byte-slice issues; do not remove unless the apply_patch tool is fixed.)
PAD: ============================================================================================================

文件路径：zservices/ai/rl_training_scheduler.py
文件名：rl_training_scheduler.py
主要功能：migration shim（恢复 legacy import surface）

注意：当前仍为 shim，不执行真实 RL 训练；但会落盘“可回放事实”（run_id/manifest/history），
用于后续 Phase C 的可复现闭环。
"""

from __future__ import annotations

import os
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

    当前阶段：
    - 仅保证导入不崩溃 + 明确 fail-fast（返回 False）；
    - 同时落盘可回放事实（run_id/manifest/training_history），为 Phase C 训练闭环做准备。

    强约束：不得在此处生成任何合成行情/假训练结果。
    """

    if _is_test_env():
        return False

    meta = dict(extra_metadata or {})
    seed = meta.get("seed")
    try:
        seed_int: int | None = int(seed) if seed is not None else None
    except (TypeError, ValueError):
        seed_int = None
    if seed_int is not None:
        meta["seed"] = seed_int

    try:
        from zservices.training.rl_training_runtime import run_scheduled_trader_rl_training_job

        res = run_scheduled_trader_rl_training_job(
            trader_type=str(trader_type),
            window_days=window_days,
            trigger_source=trigger_source,
            extra_metadata=meta,
        )
        return bool(res.get("success"))
    except Exception:
        return False


__all__ = ["run_scheduled_training_task"]
