"""
文件路径: zservices/jobs/data_update_scheduler/scheduler_d1d2_evidence_check.py
文件名: scheduler_d1d2_evidence_check.py
主要功能/职责:
- 作为 daily_workflow 主链路护栏，在 TRADER_PLAN_EXPORT 之后自动生成 D1/D2 证据链报告；
- 对关键口径缺失执行 fail-fast，避免“坏产物”继续污染下游（signals / replay / paper SSOT）。
"""

from __future__ import annotations

from typing import Protocol

from zinfra.logging import get_logger
from zservices.preflight.d1d2_evidence_chain_service import (
    OUT_LAST,
    generate_d1d2_evidence_chain_report,
    summarize_d1d2_evidence_chain_issues,
)

from .state_store import DataUpdateTask

logger = get_logger(__name__)

D1D2_EVIDENCE_CHECK_EXCEPTIONS = (
    ImportError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
)


class _SchedulerLogger(Protocol):
    def info(self, msg: str, *args: object, **kwargs: object) -> None: ...

    def warning(self, msg: str, *args: object, **kwargs: object) -> None: ...

    def error(self, msg: str, *args: object, **kwargs: object) -> None: ...


class _D1D2EvidenceCheckScheduler(Protocol):
    logger: _SchedulerLogger


def execute_d1d2_evidence_check(
    scheduler: _D1D2EvidenceCheckScheduler,
    task: DataUpdateTask,
    trace_id: str,
) -> bool:
    """执行 D1/D2 证据链护栏任务。

    失败分级（与“赚钱目标”对齐）：
    - 硬失败：关键产物/关键口径缺失 -> 阻断下游任务（fail-fast）
    - 软失败：周度离线评估证据缺失 -> 仅记录 warning（不阻断每日主链路）
    """
    try:
        md = task.metadata or {}
        plan_root = str(md.get("plan_root") or md.get("plan_output_root") or "reports/trader_plans")
        offline_eval_last_raw = str(md.get("offline_eval_last") or "").strip()
        offline_eval_last = offline_eval_last_raw or None
        as_of_date = str(md.get("as_of_date") or "").strip() or None

        report = generate_d1d2_evidence_chain_report(
            plan_root=plan_root,
            offline_eval_last=offline_eval_last,
            as_of_date=as_of_date,
            write=True,
        )
        issues = summarize_d1d2_evidence_chain_issues(report if isinstance(report, dict) else {})

        task.metadata["d1d2_evidence_check"] = {
            "generated": True,
            "output_path": str(OUT_LAST).replace("\\", "/"),
            "as_of_date": issues.get("as_of_date"),
            "hard_failed": bool(issues.get("hard_failed")),
            "hard_missing": list(issues.get("hard_missing") or []),
            "warnings": list(issues.get("warnings") or []),
        }

        if bool(issues.get("hard_failed")):
            task.error_message = (
                "d1d2_evidence_check_failed: missing="
                + ",".join([str(x) for x in (issues.get("hard_missing") or [])])
            )
            logger.error("[%s] D1/D2 证据链护栏硬失败: %s", trace_id, task.error_message)
            return False

        if issues.get("warnings"):
            logger.warning(
                "[%s] D1/D2 证据链护栏软失败(warning): %s",
                trace_id,
                ",".join([str(x) for x in issues.get("warnings") or []]),
            )
        logger.info("[%s] D1/D2 证据链护栏通过: output=%s", trace_id, str(OUT_LAST).replace("\\", "/"))
        return True

    except D1D2_EVIDENCE_CHECK_EXCEPTIONS as exc:  # pragma: no cover - 护栏兜底：宁可 fail-fast 也不要静默放行
        task.metadata["d1d2_evidence_check"] = {"generated": False, "error": str(exc)}
        task.error_message = f"d1d2_evidence_check_error: {exc}"
        logger.error("[%s] D1/D2 证据链护栏执行异常: %s", trace_id, exc, exc_info=True)
        return False
