"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_team_gate_long_window_compare.py
文件名：scheduler_training_mixin_team_gate_long_window_compare.py
文件职责：从 scheduler_training_mixin.py 拆分：Team Gate 长窗 apply/off 对照证据任务（sandbox-only, facts-only）。
"""

from __future__ import annotations

from zinfra.logging import get_logger

from ..state_store import DataUpdateTask

logger = get_logger(__name__)

JsonDict = dict[str, object]

SCHEDULER_EVIDENCE_TASK_EXCEPTIONS = (
    ImportError,
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


def _as_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _int_metadata_or_default(value: object, default: int) -> int:
    """保留 scheduler metadata 的既有数值转换和失败语义。"""
    candidate = value or default
    if isinstance(candidate, (int, float, str, bytes, bytearray)):
        return int(candidate)
    raise TypeError(f"metadata value cannot be converted to int: {type(candidate).__name__}")


def _execute_team_gate_long_window_compare(
    self: object, task: DataUpdateTask, trace_id: str
) -> bool:
    """Team Gate 长窗 apply/off 对照证据任务（研究/重大决策；sandbox-only）。"""
    try:
        from zservices.trading.team_gate_long_window_compare_service import (
            generate_team_gate_long_window_compare_report,
        )

        sandbox_root = str(task.metadata.get("sandbox_root") or "temp/team_gate_apply_18m")
        months = _int_metadata_or_default(task.metadata.get("months"), 18)
        start_date_raw = task.metadata.get("start_date")
        start_date = str(start_date_raw).strip() if start_date_raw is not None and str(start_date_raw).strip() else None
        end_date_raw = task.metadata.get("end_date")
        end_date = str(end_date_raw).strip() if end_date_raw is not None and str(end_date_raw).strip() else None
        update_every_trading_days = _int_metadata_or_default(
            task.metadata.get("update_every_trading_days"), 5
        )
        warmup_trading_days = _int_metadata_or_default(
            task.metadata.get("warmup_trading_days"), 60
        )
        mode = str(task.metadata.get("mode") or "full_research").strip() or "full_research"
        resume = bool(task.metadata.get("resume", False))
        reuse_existing_artifacts = bool(task.metadata.get("reuse_existing_artifacts", False))
        stop_after_stage = str(task.metadata.get("stop_after_stage") or "").strip() or None
        trader_types_raw = task.metadata.get("trader_types")
        trader_types = [str(x) for x in trader_types_raw if str(x).strip()] if isinstance(trader_types_raw, list) and trader_types_raw else None
        request_id = str(task.metadata.get("request_id") or "").strip() or None
        request_source = str(task.metadata.get("request_source") or "").strip() or None
        request_purpose = str(task.metadata.get("request_purpose") or "").strip() or None
        request_preset = str(task.metadata.get("request_preset") or "").strip() or None

        report = generate_team_gate_long_window_compare_report(
            sandbox_root=sandbox_root,
            months=months,
            start_date=start_date,
            end_date=end_date,
            update_every_trading_days=update_every_trading_days,
            warmup_trading_days=warmup_trading_days,
            trader_types=trader_types,
            mode=mode,
            resume=resume,
            reuse_existing_artifacts=reuse_existing_artifacts,
            stop_after_stage=stop_after_stage,
            request_id=request_id,
            request_source=request_source,
            request_purpose=request_purpose,
            request_preset=request_preset,
        )
        artifacts = _as_dict(report.get("artifacts"))
        results = _as_dict(report.get("results"))
        diff = _as_dict(results.get("diff"))
        off_result = _as_dict(results.get("off"))
        apply_result = _as_dict(results.get("apply"))
        task.metadata["team_gate_long_window_compare"] = {
            "generated": True,
            "sandbox_root": sandbox_root,
            "months": int(months),
            "start_date": start_date,
            "end_date": report.get("window_end") or end_date,
            "mode": mode,
            "resume": bool(resume),
            "reuse_existing_artifacts": bool(reuse_existing_artifacts),
            "stop_after_stage": stop_after_stage,
            "output_path": artifacts.get("final_summary_path"),
            "off_total_return": off_result.get("total_return"),
            "apply_total_return": apply_result.get("total_return"),
            "total_return_delta": diff.get("total_return_delta"),
            "generated_at": report.get("generated_at"),
            "request_id": request_id,
            "request_source": request_source,
            "request_purpose": request_purpose,
            "request_preset": request_preset,
        }
        logger.info(
            "[%s] Team Gate 长窗对照生成完成: sandbox=%s end=%s months=%s",
            trace_id,
            sandbox_root,
            report.get("window_end") or end_date,
            months,
        )
        return True
    except SCHEDULER_EVIDENCE_TASK_EXCEPTIONS as exc:  # pragma: no cover - 研究任务兜底
        task.metadata["team_gate_long_window_compare"] = {
            "generated": False,
            "error": str(exc),
        }
        logger.error(
            "[%s] Team Gate 长窗对照任务失败: %s",
            trace_id,
            exc,
            exc_info=True,
        )
        return True
