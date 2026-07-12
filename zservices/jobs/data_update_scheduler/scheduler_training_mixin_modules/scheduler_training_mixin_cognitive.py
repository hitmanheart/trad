"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_cognitive.py
文件名：scheduler_training_mixin_cognitive.py
文件职责：
- 承载认知层只读任务执行：P0 相似环境、P1 每日简报、P2 复盘案卷；
- 保持 scheduler_training_mixin.py 为唯一对外稳定入口。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from zinfra.logging import get_logger

from ..state_store import DataUpdateTask

logger = get_logger(__name__)

if TYPE_CHECKING:
    pass

COGNITIVE_REPORT_EXCEPTIONS = (
    ImportError,
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)
COGNITIVE_CLOUD_REVIEW_EXCEPTIONS = (
    ImportError,
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


def _as_json_dict(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _as_json_list(value: object) -> list[object]:
    if not isinstance(value, list):
        return []
    return list(value)


def _int_or_default(value: object, default: int) -> int:
    candidate = value or default
    if not isinstance(candidate, (int, float, str)):
        raise TypeError("task metadata integer value must be int, float, or str")
    return int(candidate)


def _execute_market_env_regime_similarity(
    self: object, task: DataUpdateTask, trace_id: str
) -> bool:
    try:
        from zservices.market_env.regime_similarity_service import generate_market_env_regime_similarity_report

        report = generate_market_env_regime_similarity_report(
            as_of_date=str(task.metadata.get("as_of_date") or "") or None,
            index_symbol=str(task.metadata.get("index_symbol") or "") or None,
            top_k=_int_or_default(task.metadata.get("top_k"), 5),
            write=True,
        )
        task.metadata["market_env_regime_similarity"] = {
            "generated": True,
            "status": str(report.get("status") or ""),
            "as_of_date": str(report.get("as_of_date") or ""),
        }
        return True
    except COGNITIVE_REPORT_EXCEPTIONS as exc:  # pragma: no cover
        logger.warning("[%s] market_env_regime_similarity 生成失败（不阻断主链）: %s", trace_id, exc, exc_info=True)
        task.metadata["market_env_regime_similarity"] = {"generated": False, "error": str(exc)}
        return True


def _execute_trading_plan_briefing(self: object, task: DataUpdateTask, trace_id: str) -> bool:
    try:
        from zservices.preflight.trading_plan_briefing_service import generate_trading_plan_briefing_report

        report = generate_trading_plan_briefing_report(
            as_of_date=str(task.metadata.get("as_of_date") or "") or None,
            write=True,
        )
        task.metadata["trading_plan_briefing"] = {
            "generated": True,
            "status": str(report.get("status") or ""),
            "as_of_date": str(report.get("as_of_date") or ""),
        }
        return True
    except COGNITIVE_REPORT_EXCEPTIONS as exc:  # pragma: no cover
        logger.warning("[%s] trading_plan_briefing 生成失败（不阻断主链）: %s", trace_id, exc, exc_info=True)
        task.metadata["trading_plan_briefing"] = {"generated": False, "error": str(exc)}
        return True


def _execute_review_case_pack(self: object, task: DataUpdateTask, trace_id: str) -> bool:
    try:
        from zservices.preflight.review_case_pack_service import generate_review_case_pack_report
        from zservices.preflight.review_memory_service import generate_review_memory_report
        from zservices.preflight.strategy_quality_service import generate_strategy_quality_report
        from zservices.review.cloud_review_auto_service import run_cloud_review_auto

        report = generate_review_case_pack_report(
            as_of_date=str(task.metadata.get("as_of_date") or "") or None,
            source_lane=str(task.metadata.get("source_lane") or "real"),
            write=True,
        )
        memory = generate_review_memory_report(
            as_of_date=str(task.metadata.get("as_of_date") or "") or None,
            write=True,
        )
        quality = generate_strategy_quality_report(
            as_of_date=str(task.metadata.get("as_of_date") or "") or None,
            write=True,
        )
        task.metadata["review_case_pack"] = {
            "generated": True,
            "status": str(report.get("status") or ""),
            "case_id": str(_as_json_dict(report.get("case_meta")).get("case_id") or ""),
        }
        task.metadata["review_memory"] = {
            "generated": True,
            "status": str(memory.get("status") or ""),
            "warning_count": len(_as_json_list(memory.get("active_experience_warnings"))),
        }
        task.metadata["strategy_quality"] = {
            "generated": True,
            "status": str(quality.get("status") or ""),
            "primary_focus_code": str(_as_json_dict(quality.get("summary")).get("primary_focus_code") or ""),
        }
        try:
            cloud_review = run_cloud_review_auto(
                as_of_date=str(task.metadata.get("as_of_date") or "") or None,
                review_scene="governance_case",
                producer_task_type="review_case_pack",
            )
            task.metadata["cloud_review"] = {
                "generated": str(cloud_review.get("status") or "") in {"ok", "invalid_cloud_review_response"},
                "status": str(cloud_review.get("status") or ""),
                "review_scene": str(cloud_review.get("review_scene") or ""),
                "evidence_level": str(cloud_review.get("evidence_level") or ""),
                "active_profile": str(cloud_review.get("active_profile") or ""),
                "model": str(cloud_review.get("model") or ""),
            }
        except COGNITIVE_CLOUD_REVIEW_EXCEPTIONS as cloud_exc:  # pragma: no cover
            logger.warning("[%s] cloud_review_auto 生成失败（不阻断主链）: %s", trace_id, cloud_exc, exc_info=True)
            task.metadata["cloud_review"] = {"generated": False, "error": str(cloud_exc)}
        return True
    except COGNITIVE_REPORT_EXCEPTIONS as exc:  # pragma: no cover
        logger.warning("[%s] review_case_pack 生成失败（不阻断主链）: %s", trace_id, exc, exc_info=True)
        task.metadata["review_case_pack"] = {"generated": False, "error": str(exc)}
        task.metadata["review_memory"] = {"generated": False, "error": str(exc)}
        task.metadata["strategy_quality"] = {"generated": False, "error": str(exc)}
        task.metadata["cloud_review"] = {"generated": False, "error": str(exc)}
        return True
