"""
文件路径：strategies/ai_traders/role_training/utils.py
文件名：utils.py
主要职责：角色训练引擎内部共用工具函数（数值转换/审计日志/训练占位实现的 fail-fast）。

注意：占位模型不允许进入真实训练/评估链路；必须 fail-fast，避免“看起来训练成功但实际无产物”的脑裂。
"""

from __future__ import annotations

import logging
from typing import Any

import numpy as np

from ..unified_training_engine import TrainingConfig

# 保持旧模块日志名称，避免日志维度“碎片化”
logger = logging.getLogger("strategies.ai_traders.role_training_engines")


def _to_float(value: Any) -> float:
    """宽松数值转换：兼容 list/ndarray/标量，异常时回退 0.0。"""

    if isinstance(value, list):
        if len(value) == 0:
            return 0.0
        try:
            return float(np.mean(value))
        except Exception:
            return 0.0
    try:
        return float(value)
    except Exception:
        return 0.0


def _audit_log(event: str, *, trace_id: str, data: dict[str, Any] | None = None) -> None:
    payload = {"trace_id": trace_id, "event": event, **(data or {})}
    logger.info("audit:%s", event, extra=payload)


def _create_placeholder_model(role_label: str, config: TrainingConfig):
    """占位模型：已明确禁止。

    原因：返回 None/假模型会让训练链路“表面成功、实际无产物”，并可能污染后续评估/晋升证据。
    当前阶段应当 fail-fast，直到实现真实模型训练与落盘产物。
    """

    _ = config
    logger.error("%s 模型创建尚未实现：禁止使用 placeholder 模型", role_label)
    raise NotImplementedError(
        f"{role_label} 模型创建尚未实现：禁止使用 placeholder 模型。请实现真实模型训练/落盘产物后再接入训练链路。"
    )


__all__ = ["_audit_log", "_create_placeholder_model", "_to_float", "logger"]
