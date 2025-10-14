#!/usr/bin/env python3
"""MoE训练上下文管理器

提供统一的训练模式错误处理、日志记录和审计追踪功能。
使用上下文管理器模式而非装饰器，以保持与项目现有架构一致。

设计原则：
- 统一的异常捕获和错误处理
- 与审计系统无缝集成
- 记录训练时长和关键事件
- 支持分布式训练场景
"""

import time
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from zinfra.base.audit import audit_logger
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)


class TrainingError(Exception):
    """训练过程中的自定义异常"""

    def __init__(
        self, message: str, mode: str | None = None, original_error: Exception | None = None
    ):
        self.mode = mode
        self.original_error = original_error
        super().__init__(message)


@dataclass
class TrainingContext:
    """训练上下文信息"""

    mode_name: str
    trace_id: str | None
    start_time: float
    enable_audit: bool = True
    metadata: dict[str, Any] | None = None


@contextmanager
def training_mode_context(
    mode_name: str,
    trace_id: str | None = None,
    enable_audit: bool = True,
    **metadata,
) -> Generator[TrainingContext, None, None]:
    """训练模式上下文管理器

    统一处理训练模式的错误捕获、日志记录和审计追踪。

    Args:
        mode_name: 训练模式名称（如"联合"、"分阶段"、"专家独立"）
        trace_id: 审计追踪ID
        enable_audit: 是否启用审计追踪
        **metadata: 额外的上下文元数据

    Yields:
        TrainingContext: 训练上下文对象

    Raises:
        TrainingError: 训练过程中发生错误

    Example:
        >>> with training_mode_context("联合训练", trace_id="abc123") as ctx:
        ...     # 训练逻辑
        ...     pass
    """
    start_time = time.time()
    context = TrainingContext(
        mode_name=mode_name,
        trace_id=trace_id,
        start_time=start_time,
        enable_audit=enable_audit,
        metadata=metadata or {},
    )

    logger.info(
        f"开始{mode_name}训练",
        extra={
            "trace_id": trace_id,
            "mode": mode_name,
            "metadata": metadata,
        },
    )

    # 审计追踪：训练开始
    if enable_audit and trace_id:
        audit_logger.log_event(
            trace_id=trace_id,
            stage=f"moe_{mode_name}_training_start",
            event_type="training_start",
            data={
                "mode": mode_name,
                "timestamp": start_time,
                **metadata,
            },
        )

    try:
        yield context

    except Exception as e:
        duration = time.time() - start_time
        error_msg = f"{mode_name}训练失败: {e!s}"

        logger.error(
            error_msg,
            exc_info=True,
            extra={
                "trace_id": trace_id,
                "mode": mode_name,
                "duration_seconds": duration,
                "error_type": type(e).__name__,
            },
        )

        # 审计追踪：训练失败
        if enable_audit and trace_id:
            audit_logger.log_error(
                trace_id=trace_id,
                stage=f"moe_{mode_name}_training_error",
                error=error_msg,
                error_type=type(e).__name__,
                data={
                    "mode": mode_name,
                    "duration_seconds": duration,
                    "metadata": metadata,
                },
            )

        # 抛出统一的训练错误
        raise TrainingError(error_msg, mode=mode_name, original_error=e) from e

    finally:
        duration = time.time() - start_time

        logger.info(
            f"{mode_name}训练完成",
            extra={
                "trace_id": trace_id,
                "mode": mode_name,
                "duration_seconds": duration,
            },
        )

        # 审计追踪：训练完成
        if enable_audit and trace_id:
            audit_logger.log_event(
                trace_id=trace_id,
                stage=f"moe_{mode_name}_training_complete",
                event_type="training_complete",
                data={
                    "mode": mode_name,
                    "duration_seconds": duration,
                    **metadata,
                },
            )


@contextmanager
def epoch_context(
    mode_name: str,
    epoch: int,
    total_epochs: int,
    trace_id: str | None = None,
) -> Generator[None, None, None]:
    """Epoch级别的上下文管理器

    用于跟踪单个epoch的执行情况。

    Args:
        mode_name: 训练模式名称
        epoch: 当前epoch编号
        total_epochs: 总epoch数
        trace_id: 审计追踪ID

    Example:
        >>> for epoch in range(total_epochs):
        ...     with epoch_context("联合训练", epoch, total_epochs) as ctx:
        ...         # epoch训练逻辑
        ...         pass
    """
    start_time = time.time()

    logger.debug(
        f"{mode_name} - Epoch {epoch + 1}/{total_epochs} 开始",
        extra={"trace_id": trace_id, "epoch": epoch, "total_epochs": total_epochs},
    )

    try:
        yield

    except Exception as e:
        duration = time.time() - start_time
        logger.error(
            f"{mode_name} - Epoch {epoch + 1}/{total_epochs} 失败: {e!s}",
            exc_info=True,
            extra={
                "trace_id": trace_id,
                "epoch": epoch,
                "duration_seconds": duration,
            },
        )
        raise

    finally:
        duration = time.time() - start_time
        logger.debug(
            f"{mode_name} - Epoch {epoch + 1}/{total_epochs} 完成，耗时: {duration:.2f}秒",
            extra={"trace_id": trace_id, "epoch": epoch, "duration_seconds": duration},
        )


@contextmanager
def batch_context(
    mode_name: str,
    batch_idx: int,
    total_batches: int | None = None,
    log_interval: int = 10,
) -> Generator[None, None, None]:
    """Batch级别的上下文管理器

    用于跟踪批次处理，支持间隔日志记录以避免日志过多。

    Args:
        mode_name: 训练模式名称
        batch_idx: 当前批次编号
        total_batches: 总批次数（可选）
        log_interval: 日志记录间隔（每N个批次记录一次）

    Example:
        >>> for batch_idx, batch in enumerate(train_loader):
        ...     with batch_context("联合训练", batch_idx, len(train_loader)):
        ...         # 批次处理逻辑
        ...         pass
    """
    start_time = time.time()

    # 间隔日志记录
    should_log = (batch_idx % log_interval == 0) or (
        total_batches and batch_idx == total_batches - 1
    )

    if should_log:
        batch_info = f"Batch {batch_idx + 1}"
        if total_batches:
            batch_info += f"/{total_batches}"
        logger.debug(f"{mode_name} - {batch_info} 开始")

    try:
        yield

    except Exception as e:
        duration = time.time() - start_time
        logger.error(
            f"{mode_name} - Batch {batch_idx + 1} 失败: {e!s}",
            exc_info=True,
            extra={"batch_idx": batch_idx, "duration_seconds": duration},
        )
        raise

    finally:
        if should_log:
            duration = time.time() - start_time
            logger.debug(
                f"{mode_name} - Batch {batch_idx + 1} 完成，耗时: {duration:.3f}秒",
                extra={"batch_idx": batch_idx, "duration_seconds": duration},
            )


def validate_training_config(config: Any, required_fields: list[str]) -> None:
    """验证训练配置完整性

    Args:
        config: 训练配置对象
        required_fields: 必需的字段列表

    Raises:
        ValueError: 配置缺少必需字段
    """
    missing_fields = []
    for field in required_fields:
        if not hasattr(config, field):
            missing_fields.append(field)

    if missing_fields:
        error_msg = f"训练配置缺少必需字段: {', '.join(missing_fields)}"
        logger.error(error_msg)
        raise ValueError(error_msg)


def log_training_metrics(
    mode_name: str,
    epoch: int,
    metrics: dict[str, float],
    trace_id: str | None = None,
) -> None:
    """记录训练指标

    Args:
        mode_name: 训练模式名称
        epoch: 当前epoch
        metrics: 指标字典
        trace_id: 审计追踪ID
    """
    # 格式化指标输出
    metrics_str = ", ".join([f"{k}={v:.4f}" for k, v in metrics.items()])

    logger.info(
        f"{mode_name} - Epoch {epoch + 1} 指标: {metrics_str}",
        extra={
            "trace_id": trace_id,
            "epoch": epoch,
            "metrics": metrics,
        },
    )

    # 审计追踪：记录指标
    if trace_id:
        audit_logger.log_metrics(
            trace_id=trace_id,
            stage=f"moe_{mode_name}_training_epoch_{epoch}",
            metrics=metrics,
        )
