"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_candidate_generation_governance.py
文件名：scheduler_training_mixin_candidate_generation_governance.py
文件职责：从 scheduler_training_mixin.py 拆分：CandidateGeneration shadow 治理任务实现。
"""

from __future__ import annotations

import json
import os
from typing import Protocol

from zinfra.logging import get_logger

from ..state_store import DataUpdateTask

logger = get_logger(__name__)

CANDIDATE_GENERATION_GOVERNANCE_SNAPSHOT_EXCEPTIONS = (
    OSError,
    TypeError,
    ValueError,
    RuntimeError,
    AttributeError,
)
CANDIDATE_GENERATION_GOVERNANCE_EXCEPTIONS = (
    ImportError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
)


class _CandidateGenerationGovernanceConfigLike(Protocol):
    history_dir: str


class _CandidateGenerationGovernanceHost(Protocol):
    config: _CandidateGenerationGovernanceConfigLike


def _metadata_int(value: object, default: int) -> int:
    candidate = value or default
    if not isinstance(candidate, (int, float, str)):
        raise TypeError("candidate governance metadata integer value must be int, float, or str")
    return int(candidate)


def _execute_candidate_generation_governance(
    self: _CandidateGenerationGovernanceHost, task: DataUpdateTask, trace_id: str
) -> bool:
    """每周 CandidateGeneration shadow 治理评估任务。

    目标：
    - 评估 current vs challenger 的 shadow 选股收益表现；
    - 通过最小门槛后自动晋升 challenger（swap current/challenger）；
    - 全过程不影响生产选股/信号/计划，只影响下一周 candidate_generation 的候选集合。
    """
    try:
        import datetime as _dt

        from zservices.trading.candidate_generation_config.index_service import (
            get_candidate_generation_config_registry,
        )
        from zservices.trading.candidate_generation_governance_service import (
            evaluate_and_maybe_promote_candidate_generation,
        )

        as_of_date = task.metadata.get("as_of_date") or _dt.date.today().isoformat()
        env_tag = str(task.metadata.get("env_tag") or "global")

        horizon_days = _metadata_int(task.metadata.get("horizon_days"), 5)
        lookback_calendar_days = _metadata_int(task.metadata.get("lookback_calendar_days"), 45)
        min_samples = _metadata_int(task.metadata.get("min_samples"), 15)
        eval_top_k = _metadata_int(task.metadata.get("eval_top_k"), 50)

        # 默认仅做评估与落盘，不自动晋升（readiness gate 复杂度过高；需要人工决策）。
        dry_run = bool(task.metadata.get("dry_run", True))

        # 确保注册表已 bootstrap（无文件时也能生成 baseline/challenger）。
        reg = get_candidate_generation_config_registry(bootstrap=True)
        reg.ensure_bootstrap_defaults(env_tag=env_tag)

        decision = evaluate_and_maybe_promote_candidate_generation(
            as_of_date=str(as_of_date),
            env_tag=env_tag,
            horizon_days=horizon_days,
            lookback_calendar_days=lookback_calendar_days,
            min_samples=min_samples,
            dry_run=dry_run,
            enable_return_eval=True,
            eval_top_k=eval_top_k,
        )

        governance_metadata: dict[str, object] = {
            "as_of_date": as_of_date,
            "env_tag": env_tag,
            "dry_run": dry_run,
            "decision": decision.to_dict(),
        }
        task.metadata["candidate_generation_governance"] = governance_metadata

        # 快照落盘：便于不看日志也能快速确认“上次治理结论与原因”。
        try:
            runtime_dir = os.path.join(self.config.history_dir, "..", "..", "runtime_data")
            os.makedirs(runtime_dir, exist_ok=True)
            snapshot = {
                "as_of_date": as_of_date,
                "env_tag": env_tag,
                "dry_run": dry_run,
                "generated_at": _dt.datetime.now().isoformat(),
                "trace_id": trace_id,
                "decision": decision.to_dict(),
            }
            last_path = os.path.join(runtime_dir, "candidate_generation_governance_last.json")
            with open(last_path, "w", encoding="utf-8") as f:
                json.dump(snapshot, f, ensure_ascii=False, indent=2)

            hist_dir = os.path.join(runtime_dir, "candidate_generation_governance_history")
            os.makedirs(hist_dir, exist_ok=True)
            dated_path = os.path.join(
                hist_dir, f"{as_of_date}_candidate_generation_governance.json"
            )
            with open(dated_path, "w", encoding="utf-8") as f:
                json.dump(snapshot, f, ensure_ascii=False, indent=2)
        except CANDIDATE_GENERATION_GOVERNANCE_SNAPSHOT_EXCEPTIONS as exc:  # pragma: no cover - 观测增强兜底
            governance_metadata["snapshot_written"] = False
            governance_metadata["snapshot_write_error"] = str(exc)
            logger.warning(
                "[%s] 写入 CandidateGeneration 治理快照失败: %s",
                trace_id,
                exc,
                exc_info=True,
            )
        else:
            governance_metadata["snapshot_written"] = True

        logger.info(
            "[%s] CandidateGeneration 治理评估完成: action=%s, reason=%s,",
            trace_id,
            decision.action,
            decision.reason,
        )
        logger.debug(
            "[%s] CandidateGeneration 详细: current=%s, challenger=%s",
            trace_id,
            decision.current_version_id,
            decision.challenger_version_id,
        )
        return True

    except CANDIDATE_GENERATION_GOVERNANCE_EXCEPTIONS as exc:  # pragma: no cover
        logger.error(
            "[%s] CandidateGeneration 治理评估任务失败: %s",
            trace_id,
            exc,
            exc_info=True,
        )
        task.error_message = str(exc)
        return False
