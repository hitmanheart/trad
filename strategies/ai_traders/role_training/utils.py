"""
文件路径：strategies/ai_traders/role_training/utils.py
文件名：utils.py
主要职责：角色训练引擎内部共用工具函数（数值转换/审计日志/占位模型构建）。
"""

import logging
from typing import Any

import numpy as np

from ..unified_training_engine import ModelType, TrainingConfig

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
    """Return a minimal placeholder for model creation while keeping existing logging."""
    logger.info("开始构建%s模型（最小实现）", role_label)

    try:
        if config.model_type == ModelType.STABLE_BASELINES:
            logger.info("创建%s强化学习模型占位符", role_label)
            return

        if config.model_type == ModelType.PYTORCH:
            logger.info("创建%sPyTorch模型占位符", role_label)
            return

        if config.model_type == ModelType.NEURAL_NETWORK:
            logger.info("创建%s神经网络模型占位符", role_label)
            return

        logger.info("使用默认%s模型占位符", role_label)
        return

    except Exception as exc:
        logger.error("%s模型构建失败: %s", role_label, exc)
        raise ValueError(f"无法构建{role_label}模型: {exc}") from exc


__all__ = ["_audit_log", "_create_placeholder_model", "_to_float", "logger"]
