"""
文件路径：zservices/governance/moe_canary_release_service.py
文件名：moe_canary_release_service.py
主要职责：为 DataUpdateScheduler 的 MoE Canary 治理任务
提供可导入的"守护型"实现。
避免因缺失模块导致调度器报错/重试风暴。
（守护型实现只做薄转发/可解释失败，避免静默降级）
"""

from __future__ import annotations

from typing import Any


def run_moe_canary_evaluation_and_maybe_rollback(
    trainer_type: str, hours: int = 24
) -> dict[str, Any]:
    """
    守护型实现（Fail-Open）：
    - 当前仓库缺少可用的 MoE Canary 评估/回滚编排实现时，返回 'insufficient_metrics'。
    - DataUpdateScheduler 会将该结果视为 '可解释的不可评估'，并跳过重试风暴。

    返回字段遵循 scheduler.py 的读取口径：
    - success/error/decision/applied/rollback_to/evaluation_source/offline_fallback
    """
    _ = (trainer_type, hours)
    return {
        "success": False,
        "error": "insufficient_metrics",
        "decision": "SKIP",
        "applied": False,
        "rollback_to": None,
        "evaluation_source": "offline_guard",
        "offline_fallback": True,
    }
