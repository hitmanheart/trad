"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_trade_gate_offline_compare.py
文件名：scheduler_training_mixin_trade_gate_offline_compare.py
文件职责：从 scheduler_training_mixin.py 拆分：TradeGate 离线对照（facts-only）。
"""

from __future__ import annotations

from zinfra.logging import get_logger

from ..state_store import DataUpdateTask

logger = get_logger(__name__)

SCHEDULER_EVIDENCE_TASK_EXCEPTIONS = (
    ImportError,
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


def _int_metadata_or_default(value: object, default: int) -> int:
    """保留 scheduler metadata 的既有数值转换和失败语义。"""
    candidate = value or default
    if isinstance(candidate, (int, float, str, bytes, bytearray)):
        return int(candidate)
    raise TypeError(f"metadata value cannot be converted to int: {type(candidate).__name__}")


def _execute_trade_gate_offline_compare(
    self: object, task: DataUpdateTask, trace_id: str
) -> bool:
    """TradeGate 离线对照证据任务（月度定时跑；不改变交易行为）。

    目标：
    - 基于 A(post-signal) 与 B(pre-execution) 的历史事实，回放 signals 输入，
      生成多线路离线对照报告（baseline / governed / block / block_governed）；
    - 产物落盘为 SSOT：runtime_data/trade_gate_offline_compare_last.json（+history）
    - 不自动切换 gate_version_id，不自动晋升，不启用 enforce（只产出证据）。

    策略：
    - 该任务是“证据生成”，默认不阻塞生产链路；
    - 若证据不足（例如无可 join 的 A/B 历史），记录 reason 并返回 True，避免重试风暴。
    """
    try:
        from zservices.trading.trade_gate_offline_compare_service import (
            OUT_LAST,
            generate_trade_gate_offline_compare_report,
        )

        window_mode = str(task.metadata.get("window_mode") or "calendar_month_last_full")
        window_days = _int_metadata_or_default(task.metadata.get("window_days"), 45)

        report = generate_trade_gate_offline_compare_report(
            window_mode=window_mode,
            window_days=window_days,
            write=True,
        )
        report_status = str(report.get("review_status") or "unknown").strip().lower()
        report_error = report.get("error")
        # The service currently emits ``pending`` for a complete report that
        # is ready for manual review.  Keep this whitelist fail-closed: an
        # omitted or future status must not be advertised as usable evidence.
        report_usable = report_status == "pending"
        task.metadata["trade_gate_offline_compare"] = {
            # The scheduler evidence lane intentionally returns success to
            # avoid retry storms.  Keep the report's own status visible so a
            # written error artifact cannot be mistaken for usable evidence.
            # ``generated`` means the report writer returned an artifact.  It
            # must stay separate from ``report_usable``: an error report is
            # still a generated, auditable artifact, but cannot support review.
            "generated": True,
            "artifact_written": True,
            "report_status": report_status,
            "report_usable": report_usable,
            "error": report_error,
            "window_mode": window_mode,
            "window_days": int(window_days),
            "output_path": str(OUT_LAST).replace("\\", "/"),
            "summary": str(report.get("summary") or ""),
            "recommendation": report.get("recommendation"),
            "generated_at": report.get("generated_at"),
            "window_start": report.get("window_start"),
            "window_end": report.get("window_end"),
        }
        log_fn = logger.info if report_usable else logger.warning
        log_fn(
            "[%s] TradeGate 离线对照证据产物已写入: status=%s usable=%s window=%s %s->%s error=%s",
            trace_id,
            report_status,
            report_usable,
            window_mode,
            report.get("window_start"),
            report.get("window_end"),
            report_error,
        )
        return True

    except SCHEDULER_EVIDENCE_TASK_EXCEPTIONS as exc:  # pragma: no cover - 证据任务兜底
        msg = str(exc)
        task.metadata["trade_gate_offline_compare"] = {
            "generated": False,
            "error": msg,
        }
        if "No joined history days found" in msg or "No joined days within selected window" in msg:
            logger.warning(
                "[%s] TradeGate 离线对照证据不足（跳过重试）: %s",
                trace_id,
                msg,
            )
            return True
        logger.error(
            "[%s] TradeGate 离线对照证据任务失败: %s",
            trace_id,
            exc,
            exc_info=True,
        )
        return True
