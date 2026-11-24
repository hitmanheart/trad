"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_rl_training.py
文件名：scheduler_training_mixin_rl_training.py
文件职责：从 scheduler_training_mixin.py 拆分：Trader RL 训练任务执行（facts-only）。
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Protocol

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
from share.types import TaskStatus
from zinfra.logging import get_logger
from zinfra.utils.process_lock import try_acquire_process_lock

from ..state_store import DataUpdateTask

logger = get_logger(__name__)

_PERIODIC_SCRATCH_CHALLENGER_LANE = "periodic_scratch_challenger"
RL_TRAINING_JSON_READ_EXCEPTIONS = (OSError, json.JSONDecodeError, TypeError, ValueError)
RL_TRAINING_TASK_EXCEPTIONS = (
    ImportError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
    json.JSONDecodeError,
)
TRAINING_SCHEDULE_RUNNER_EXCEPTIONS = (
    ImportError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
    json.JSONDecodeError,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]
_RL_TRAINING_CLI_PATH = Path(__file__).resolve().parents[4] / "tools" / "run_rl_training_from_schedule.py"
_RL_TRAINING_LOCK_ROOT = Path("runtime_data") / "tmp" / "locks"
_FORMAL_RL_TRADER_TYPES = frozenset(
    str(item).strip().lower() for item in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
)


def _build_scheduler_rl_trader_lock_path(*, trader_type: str) -> Path | None:
    normalized = str(trader_type or "").strip().lower()
    if normalized not in _FORMAL_RL_TRADER_TYPES:
        return None
    return _RL_TRAINING_LOCK_ROOT / f"rl_training_batch__{normalized}.lock"


class _TrainingFailureHost(Protocol):
    def _should_skip_training_failure(self, *, error_message: str) -> tuple[bool, str]: ...

    def _emit_training_skipped_alert(
        self,
        *,
        trace_id: str,
        task: DataUpdateTask,
        task_name: str,
        error_message: str,
        reason: str,
    ) -> None: ...


def _as_dict(value: object) -> JsonDict:
    return {str(k): v for k, v in value.items()} if isinstance(value, Mapping) else {}


def _int_or_zero(value: object, default: int = 0) -> int:
    try:
        if value is None or value == "":
            return int(default)
        return int(float(str(value).strip()))
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _optional_int(value: object) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError, OverflowError):
        return None


def _read_json_dict(path: Path) -> JsonDict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return _as_dict(payload)


def _execute_rl_training_task_unlocked(
    self: _TrainingFailureHost, task: DataUpdateTask, trace_id: str
) -> bool:
    """执行 Trader 级 RL 训练任务。

    当前版本:
    - 通过 zservices.training.rl_training_runtime.run_scheduled_trader_rl_training_job
      触发训练（facts-only，不改变生产交易行为）；
    - 训练执行历史由 rl_training_runtime 统一写入 runtime_data/training_runs/，
      供后续治理/展示消费。

    元数据约定 (task.metadata):
    - trader_type: Trader 类型字符串, 如 \"stable\" (必填, 无则默认 stable);
    - window_days: 可选, 训练窗口天数, 若缺失则尝试从 training_schedule.json 中读取；
      最终默认值由 RL runtime 的当前训练契约决定（当前为 80），不会使用系统自然日猜测训练截止日；
    - 其他字段: 透传到 RL runtime 的 extra_metadata 中, 如 workflow_id / trace_id 等。
    """
    try:
        from zservices.training.rl_training_runtime import (
            _build_training_repeat_plan,
            _summarize_training_repeat_results,
            run_scheduled_trader_rl_training_job,
        )
        from zservices.training.rl_training_runtime_data import (
            build_formal_training_candidate_binding,
            build_research_training_candidate_binding,
        )
        from zservices.training.rl_training_runtime_metadata import (
            _resolve_default_training_as_of_date,
            build_training_release_metadata,
        )
        from zservices.training.rl_training_runtime_registry import freeze_training_incumbent_registry
        from zservices.training.rl_training_runtime_schedule import (
            build_relative_cross_seed_prior,
            build_repeat_candidate_report_from_training_result,
            build_repeat_search_reuse_diagnostics,
            build_repeat_search_signature,
            build_repeat_selection_reuse_overrides_from_candidate_reports,
            build_skipped_training_repeat_result_entry,
            normalize_repeat_selection_mode,
            normalize_training_schedule_mode,
            primary_policy_raw_repeat_preliminary_passed,
        )

        trader_type = str(task.metadata.get("trader_type") or "stable")
        window_days = _optional_int(task.metadata.get("window_days"))

        # 若未显式指定 window_days, 尝试从 training_schedule.json 中读取
        if window_days is None:
            try:
                schedule_cfg: JsonDict = {}
                schedule_path = Path("config") / "training_schedule.json"
                if schedule_path.exists():
                    raw = schedule_path.read_text(encoding="utf-8").strip()
                    if raw:
                        obj = json.loads(raw)
                        schedule_cfg = obj if isinstance(obj, dict) else {}
                cfg = schedule_cfg.get(str(trader_type), {}) if schedule_cfg else {}
                if isinstance(cfg, dict) and "window_days" in cfg:
                    window_days = _optional_int(cfg.get("window_days"))
            except RL_TRAINING_JSON_READ_EXCEPTIONS:  # pragma: no cover - 防御性兜底
                window_days = None

        # 组装额外 metadata, 将 trace_id/任务 ID 等透传给训练服务
        extra_meta: JsonDict = _as_dict(task.metadata)
        extra_meta.setdefault("trace_id", trace_id)
        extra_meta.setdefault("workflow_id", task.metadata.get("workflow_id"))
        extra_meta.setdefault("data_update_task_id", task.task_id)
        schedule_mode = normalize_training_schedule_mode(extra_meta.get("schedule_mode") or extra_meta.get("mode"))
        task_digest = hashlib.sha256(str(task.task_id).encode("utf-8")).hexdigest()[:24]
        release_metadata = build_training_release_metadata(
            trader_type=trader_type,
            metadata=extra_meta,
            mode=schedule_mode,
            batch_id=f"scheduler_{task_digest}",
        )
        training_date = _resolve_default_training_as_of_date(extra_meta)
        if schedule_mode == "formal":
            existing_binding = _as_dict(extra_meta.get("formal_candidate_snapshot_binding"))
            bound_path = str(existing_binding.get("candidate_snapshot_path") or "").strip()
            candidate_path = str(extra_meta.get("candidate_snapshot_path") or bound_path).strip()
            bound_version = str(existing_binding.get("expected_stock_selector_version_id") or "").strip()
            expected_version = str(extra_meta.get("expected_candidate_stock_selector_version_id") or bound_version).strip()
            is_bound = str(existing_binding.get("status") or "").strip().lower() == "required"
            if is_bound:
                if str(existing_binding.get("expected_as_of_date") or "") != training_date:
                    raise ValueError("formal_candidate_binding_date_conflict")
                if not bound_path or Path(candidate_path) != Path(bound_path):
                    raise ValueError("formal_candidate_binding_path_conflict")
                if expected_version != bound_version:
                    raise ValueError("formal_candidate_binding_selector_conflict")
            candidate_binding = build_formal_training_candidate_binding(
                as_of_date=training_date,
                candidate_snapshot_path=Path(candidate_path) if candidate_path else None,
                expected_selector_version_id=expected_version if is_bound else expected_version or None,
                source_snapshot_root=str(existing_binding.get("source_snapshot_root") or ""),
                source=str(existing_binding.get("source") or ""),
            )
            extra_meta.update(candidate_binding)
            extra_meta["as_of_date"] = training_date
            task.metadata.update(candidate_binding)
            task.metadata["as_of_date"] = training_date
        elif not str(extra_meta.get("candidate_snapshot_path") or "").strip():
            candidate_binding = build_research_training_candidate_binding(as_of_date=training_date)
            extra_meta.update(candidate_binding)
            extra_meta["as_of_date"] = training_date
            task.metadata.update(candidate_binding)
        extra_meta["as_of_date"] = training_date
        task.metadata["as_of_date"] = training_date
        extra_meta.update(release_metadata)
        task.metadata.update(release_metadata)
        repeat_plan = _build_training_repeat_plan(
            trader_type=trader_type,
            mode=str(schedule_mode),
            base_seed=_int_or_zero(extra_meta.get("seed"), 42),
            metadata=extra_meta,
            repeat_group_id=f"{task.task_id}:{trader_type}:{schedule_mode}",
        )
        if str(schedule_mode).strip().lower() == "formal" and len(repeat_plan) > 1:
            frozen_path_text = str(extra_meta.get("frozen_incumbent_registry_path") or "").strip()
            if frozen_path_text:
                snapshot_path = Path(frozen_path_text)
                batch_id = str(extra_meta.get("frozen_incumbent_registry_batch_id") or "").strip()
            else:
                batch_id = f"scheduler_{task_digest}"
                snapshot_path = Path("runtime_data/tmp/rl_training_batch") / f"{batch_id}_incumbent_registry_snapshot.json"
            freeze_training_incumbent_registry(
                source_path=Path("runtime_data/trader_rl_incumbent_registry.json"),
                snapshot_path=snapshot_path,
                batch_id=batch_id,
                require_existing=bool(frozen_path_text),
            )
            extra_meta["frozen_incumbent_registry_path"] = snapshot_path.as_posix()
            extra_meta["frozen_incumbent_registry_batch_id"] = batch_id
            for key in ("frozen_incumbent_registry_path", "frozen_incumbent_registry_batch_id"):
                if key in extra_meta:
                    task.metadata[key] = extra_meta[key]
                    for repeat_item in repeat_plan:
                        repeat_meta = _as_dict(repeat_item.get("extra_metadata"))
                        repeat_meta[key] = extra_meta[key]
                        repeat_item["extra_metadata"] = repeat_meta
        repeat_results: JsonRows = []
        repeat_selection_reports: dict[str, JsonDict] = {}
        primary_result: JsonDict | None = None
        failed_repeat: JsonDict | None = None

        for repeat_item in repeat_plan:
            repeat_meta = _as_dict(repeat_item.get("extra_metadata"))
            repeat_index = _int_or_zero(repeat_item.get("repeat_index"))
            if (
                str(repeat_meta.get("schedule_mode") or "") == "formal"
                and bool(repeat_meta.get("formal_repeat_confirmation_required"))
                and repeat_index >= 2
                and primary_result is not None
                and not primary_policy_raw_repeat_preliminary_passed(result=primary_result)
            ):
                repeat_results.append(
                    build_skipped_training_repeat_result_entry(
                        repeat_item=repeat_item,
                        trader_type=trader_type,
                        repeat_search_signature={"status": "not_run"},
                        reason="primary_paired_policy_raw_compare_not_passed",
                    )
                )
                continue
            repeat_overrides: dict[str, JsonDict] = {}
            if repeat_index > 1:
                repeat_overrides = build_repeat_selection_reuse_overrides_from_candidate_reports(
                    trader_reports=repeat_selection_reports,
                    repeat_selection_mode=str(repeat_item.get("repeat_selection_mode") or ""),
                )
                repeat_meta.update(dict(repeat_overrides.get(str(trader_type)) or {}))
                if normalize_repeat_selection_mode(repeat_item.get("repeat_selection_mode")) == "same_pool":
                    reuse_meta = repeat_overrides.get(str(trader_type)) or {}
                    if not (
                        str(reuse_meta.get("selection_artifact_path") or "").strip()
                        or str(reuse_meta.get("selection_reuse_run_id") or "").strip()
                    ):
                        repeat_results.append(
                            build_skipped_training_repeat_result_entry(
                                repeat_item=repeat_item,
                                trader_type=trader_type,
                                repeat_search_signature={"status": "not_run"},
                                reason="same_pool_reuse_source_missing",
                            )
                        )
                        continue
                    primary_manifest: JsonDict = {}
                    primary_manifest_path = Path(str((primary_result or {}).get("manifest_path") or ""))
                    if primary_manifest_path.exists():
                        primary_manifest = _read_json_dict(primary_manifest_path)
                    prior = build_relative_cross_seed_prior(
                        result=primary_result or {},
                        manifest=primary_manifest,
                    )
                    if not prior:
                        repeat_results.append(
                            build_skipped_training_repeat_result_entry(
                                repeat_item=repeat_item,
                                trader_type=trader_type,
                                repeat_search_signature={"status": "not_run"},
                                reason="relative_cross_seed_prior_missing",
                            )
                        )
                        continue
                    repeat_meta["relative_cross_seed_prior"] = prior
            repeat_search_signature = build_repeat_search_signature(
                repeat_seed=_int_or_zero(repeat_item.get("seed")),
                continue_overrides=repeat_overrides,
                repeat_selection_mode=str(repeat_item.get("repeat_selection_mode") or ""),
            )
            res = run_scheduled_trader_rl_training_job(
                trader_type=trader_type,
                window_days=window_days,
                trigger_source="data_update_scheduler.rl_training_task",
                extra_metadata=repeat_meta,
                market_env_judge=getattr(self, "market_env_judge", None),
            )
            repeat_selection_reports.setdefault(
                str(trader_type),
                build_repeat_candidate_report_from_training_result(
                    trader_type=str(trader_type),
                    result=res,
                    continue_source_label="formal_repeat_selection_source",
                ),
            )
            repeat_record: JsonDict = {
                "repeat_index": int(repeat_index),
                "repeat_total": _int_or_zero(repeat_item.get("repeat_total")),
                "seed": _int_or_zero(repeat_item.get("seed")),
                "repeat_seed_offset": _int_or_zero(repeat_item.get("repeat_seed_offset")),
                "repeat_seed_stride": _int_or_zero(repeat_item.get("repeat_seed_stride")),
                "repeat_selection_mode": str(repeat_item.get("repeat_selection_mode") or ""),
                "repeat_group_id": str(repeat_item.get("repeat_group_id") or ""),
                "schedule_execution_context": str(repeat_item.get("schedule_execution_context") or ""),
                "continue_override_artifact_id": str(
                    (repeat_overrides.get(str(trader_type)) or {}).get("force_continue_artifact_id") or ""
                ),
                "continue_override_source": str(
                    (repeat_overrides.get(str(trader_type)) or {}).get("force_continue_source") or ""
                ),
                "selection_reuse_run_id": str(
                    (repeat_overrides.get(str(trader_type)) or {}).get("selection_reuse_run_id") or ""
                ),
                "selection_artifact_path": str(
                    (repeat_overrides.get(str(trader_type)) or {}).get("selection_artifact_path") or ""
                ),
                "search_signature": dict(repeat_search_signature),
                "result": res,
            }
            repeat_results.append(repeat_record)
            if primary_result is None and isinstance(res, dict):
                primary_result = _as_dict(res)
            if failed_repeat is None and (not bool((res or {}).get("success"))):
                failed_repeat = repeat_record
        ok = bool(repeat_results) and failed_repeat is None
        task.metadata["rl_training"] = dict(primary_result or {})
        task.metadata["rl_training_repeats"] = list(repeat_results)
        task.metadata["rl_training_repeat_summary"] = _summarize_training_repeat_results(
            repeat_plan=repeat_plan,
            repeat_results=repeat_results,
        )
        task.metadata["rl_training_repeat_search_reuse_diagnostics"] = build_repeat_search_reuse_diagnostics(
            repeat_reports=repeat_results,
        )
        if not ok:
            failed_result = _as_dict(failed_repeat.get("result") if isinstance(failed_repeat, dict) else None)
            err = str(failed_result.get("error") or "")
            repeat_idx = _int_or_zero((failed_repeat or {}).get("repeat_index"))
            repeat_total = _int_or_zero((failed_repeat or {}).get("repeat_total"), len(repeat_plan))
            msg = (
                f"RL 训练任务触发失败 [trader_type={trader_type}, repeat={repeat_idx}/{repeat_total}] {err}"
            ).strip()
            skip, reason = self._should_skip_training_failure(error_message=msg)
            task.metadata["rl_training_handling"] = {
                "ok": False,
                "decision": "skipped" if skip else "failed",
                "reason": reason or "",
            }
            if skip:
                logger.warning("[%s] %s -> skipped (facts-only)", trace_id, msg)
                self._emit_training_skipped_alert(
                    trace_id=trace_id,
                    task=task,
                    task_name="rl_training",
                    error_message=msg,
                    reason=reason or "data_insufficient",
                )
                return True
            logger.error("[%s] %s", trace_id, msg)
            task.error_message = msg
        else:
            task.metadata["rl_training_handling"] = {"ok": True, "decision": "completed"}
            logger.info(
                "[%s] RL 训练任务已触发 [trader_type=%s, window_days=%s, repeat_runs=%s]",
                trace_id,
                trader_type,
                window_days,
                len(repeat_plan),
            )
        return ok

    except RL_TRAINING_TASK_EXCEPTIONS as e:  # pragma: no cover - 防御性兜底
        logger.error("[%s] RL 训练任务执行失败: %s", trace_id, e, exc_info=True)
        task.error_message = str(e)
        return False


def _execute_rl_training_task(
    self: _TrainingFailureHost, task: DataUpdateTask, trace_id: str
) -> bool:
    """执行单席 RL 叶子任务，并复用批量 runner 的跨进程席位锁。

    调度器的 `RL_TRAINING` 任务和批量 CLI 最终都进入同一个 RL runtime；
    这里的锁只负责运行期互斥，不改变训练、评估、registry 或正式交易语义。
    """
    trader_type = str(task.metadata.get("trader_type") or "stable").strip().lower()
    if trader_type not in _FORMAL_RL_TRADER_TYPES:
        message = f"unsupported_formal_trader_type:{trader_type or 'empty'}"
        task.metadata["rl_training_handling"] = {
            "ok": False,
            "decision": "blocked",
            "reason": "unsupported_formal_trader_type",
            "trader_type": trader_type,
            "facts_only": True,
        }
        task.error_message = message
        logger.error("[%s] 拒绝未知正式 RL 席位: %s", trace_id, message)
        return False
    lock_path = _build_scheduler_rl_trader_lock_path(trader_type=trader_type)
    lock = try_acquire_process_lock(path=str(lock_path)) if lock_path is not None else None
    if lock_path is not None and lock is None:
        task.metadata["rl_training_handling"] = {
            "ok": True,
            "decision": "skipped_duplicate_active_owner",
            "trader_type": trader_type,
            "lock_path": str(lock_path),
            "facts_only": True,
        }
        logger.warning(
            "[%s] 跳过重复 RL 叶子任务：席位已由另一训练入口持有 [trader_type=%s, lock=%s]",
            trace_id,
            trader_type,
            lock_path,
        )
        return True
    try:
        from zservices.sector.sector_feature_provider import freeze_sector_env_calibration_snapshot

        if str(task.metadata.get("schedule_mode") or task.metadata.get("mode") or "").strip().lower() == "smoke":
            return _execute_rl_training_task_unlocked(self, task, trace_id)
        with freeze_sector_env_calibration_snapshot():
            return _execute_rl_training_task_unlocked(self, task, trace_id)
    finally:
        if lock is not None:
            try:
                lock.release()
            except (OSError, RuntimeError):
                logger.warning("[%s] RL 训练席位锁释放失败: %s", trace_id, lock_path, exc_info=True)


def _execute_rl_policy_raw_oos_recheck(
    self: object, task: DataUpdateTask, trace_id: str
) -> bool:
    """Reuse the canonical CLI orchestration for an isolated completed-run OOS recheck."""
    logger_instance = getattr(self, "logger", logger)
    run_id = str(task.metadata.get("training_run_id") or "").strip()
    evaluation_end_date = str(task.metadata.get("evaluation_end_date") or "").strip()
    safe_run_id = bool(run_id) and all(
        char.isascii() and (char.isalnum() or char in "._-") for char in run_id
    )
    expected_run_dir = Path("runtime_data") / "training_runs" / run_id
    supplied_run_dir = Path(str(task.metadata.get("run_dir") or "")).resolve()
    if (
        not safe_run_id
        or Path(run_id).name != run_id
        or run_id in {".", ".."}
        or supplied_run_dir != expected_run_dir.resolve()
        or task.metadata.get("research_only") is not True
        or task.metadata.get("no_promotion") is not True
        or task.metadata.get("registry_write_enabled") is not False
    ):
        task.metadata["policy_raw_oos_recheck"] = {
            "status": "blocked",
            "reason": "policy_raw_oos_task_identity_invalid",
            "facts_only": True,
        }
        task.error_message = "policy_raw_oos_task_identity_invalid"
        task.status = TaskStatus.FAILED
        return False

    command = [
        sys.executable,
        str(_RL_TRAINING_CLI_PATH),
        "--oos-run-dir",
        str(supplied_run_dir),
        "--oos-evaluation-end-date",
        evaluation_end_date,
        "--execute-oos-recheck",
    ]
    if task.metadata.get("post_training_oos_monitoring") is True:
        command.append("--post-training-oos-monitor")
    try:
        proc = subprocess.run(command, capture_output=True, text=True, check=False)
        stdout_raw = str(proc.stdout or "").strip()
        outcome_raw = json.loads(stdout_raw) if stdout_raw else {}
        outcome = dict(outcome_raw) if isinstance(outcome_raw, dict) else {}
    except RL_TRAINING_TASK_EXCEPTIONS as exc:
        task.metadata["policy_raw_oos_recheck"] = {
            "status": "failed",
            "reason": "policy_raw_oos_cli_failed",
            "exception_type": type(exc).__name__,
            "facts_only": True,
        }
        task.error_message = "policy_raw_oos_cli_failed"
        task.status = TaskStatus.FAILED
        logger_instance.error("[%s] RL policy RAW OOS CLI failed", trace_id, exc_info=True)
        return False

    status = str(outcome.get("status") or "").strip().lower()
    task.metadata["policy_raw_oos_recheck"] = {
        "status": status or "failed",
        "reason": str(outcome.get("reason") or ""),
        "request_path": str(outcome.get("request_path") or ""),
        "result_path": str(outcome.get("result_path") or ""),
        "run_id": run_id,
        "evaluation_end_date": evaluation_end_date,
        "registry_write_enabled": False,
        "facts_only": True,
    }
    if int(proc.returncode) == 0 and status == "ready":
        run_root = supplied_run_dir.resolve()
        compare_root = (run_root / "policy_raw_compare").resolve()
        request_path = Path(str(outcome.get("request_path") or "")).resolve()
        result_path = Path(str(outcome.get("result_path") or "")).resolve()
        try:
            request_path.relative_to(compare_root)
            result_path.relative_to(compare_root)
            expected_sidecar_prefix = f"oos_recheck_{evaluation_end_date.replace('-', '')}_"
            if (
                request_path.parent != result_path.parent
                or not request_path.parent.name.startswith(expected_sidecar_prefix)
                or request_path.name != "policy_raw_compare_request.json"
                or result_path.name != "policy_raw_compare_result.json"
            ):
                raise ValueError("policy_raw_oos_result_path_invalid")
            request_payload = json.loads(request_path.read_text(encoding="utf-8"))
            result_payload = json.loads(result_path.read_text(encoding="utf-8"))
            if not isinstance(request_payload, dict) or not isinstance(result_payload, dict):
                raise ValueError("policy_raw_oos_result_contract_invalid")
            request_digest = hashlib.sha256(
                json.dumps(request_payload, ensure_ascii=True, sort_keys=True).encode("utf-8")
            ).hexdigest()
            result_identity_matches = (
                str(result_payload.get("record_type") or "")
                == "research_only_policy_raw_compare_result"
                and str(result_payload.get("status") or "").strip().lower() == "ready"
                and str(result_payload.get("request_sha256") or "") == request_digest
                and str(request_payload.get("run_id") or "") == run_id
                and str(request_payload.get("evaluation_end_date") or "") == evaluation_end_date
                and str(request_payload.get("trader_type") or "").strip().lower()
                == str(task.metadata.get("trader_type") or "").strip().lower()
            )
        except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError):
            result_identity_matches = False
        if result_identity_matches:
            return True
        reason = "policy_raw_oos_result_identity_invalid"
    else:
        reason = str(outcome.get("reason") or "policy_raw_oos_result_not_ready")
    task.error_message = f"policy_raw_oos_recheck_{status or 'failed'}:{reason}"
    task.status = TaskStatus.FAILED
    logger_instance.error("[%s] RL policy RAW OOS not ready: %s", trace_id, reason)
    return False


def _execute_training_schedule_runner_task(
    self: object, task: DataUpdateTask, trace_id: str
) -> bool:
    """执行 training_schedule.json 周训练任务编排。"""
    try:
        from zservices.sector.sector_feature_provider import load_sector_env_calibration_snapshot

        task.metadata.setdefault("training_chain_owner", "canonical_batch_cli")
        task.metadata.setdefault("training_chain_source", "scheduler_training_schedule_runner")
        training_release_lane = str(task.metadata.get("training_release_lane") or "").strip().lower()
        schedule_variant = str(task.metadata.get("schedule_variant") or "").strip().lower()
        if (
            training_release_lane == _PERIODIC_SCRATCH_CHALLENGER_LANE
            or schedule_variant == _PERIODIC_SCRATCH_CHALLENGER_LANE
        ):
            task.error_message = "retired_periodic_scratch_challenger"
            logger.error("[%s] 已拒绝退役的 periodic scratch challenger 任务", trace_id)
            return False

        requested_as_of_date = str(task.metadata.get("as_of_date") or "").strip()
        require_sector_ready = bool(task.metadata.get("require_sector_env_calibration_ready", False))
        sector_snapshot = load_sector_env_calibration_snapshot()
        task.metadata["sector_env_calibration_preflight"] = dict(sector_snapshot)

        if require_sector_ready and not bool(sector_snapshot.get("ready")):
            reason = str(sector_snapshot.get("reason") or "sector_env_calibration_not_ready")
            msg = f"training_schedule_runner_blocked:{reason}"
            logger.error("[%s] 训练计划执行器阻断：%s", trace_id, msg)
            task.error_message = msg
            return False

        command = [
            sys.executable,
            str(_RL_TRAINING_CLI_PATH),
            "--mode",
            "formal",
            "--schedule-path",
            "config/training_schedule.json",
        ]
        if requested_as_of_date:
            command.extend(["--as-of-date", requested_as_of_date])
        requested_parallel = _int_or_zero(task.metadata.get("max_parallel_traders") or 4, 4)
        command.extend(["--max-parallel-traders", str(max(requested_parallel, 1))])

        proc = subprocess.run(command, capture_output=True, text=True, check=False)
        stdout_raw = str(proc.stdout or "").strip()
        stdout_json = json.loads(stdout_raw) if stdout_raw else {}
        result_path = str(stdout_json.get("result_path") or "").strip()
        batch_payload = {}
        if result_path:
                batch_path = Path(result_path)
                if batch_path.exists():
                    try:
                        batch_payload = json.loads(batch_path.read_text(encoding="utf-8"))
                    except RL_TRAINING_JSON_READ_EXCEPTIONS:
                        batch_payload = {}
        if int(proc.returncode) != 0:
            msg = f"training_schedule_runner_failed:returncode={int(proc.returncode)}"
            task.metadata["training_schedule_runner"] = {
                "ok": False,
                "returncode": int(proc.returncode),
                "command": list(command),
                "stdout": stdout_raw,
                "stderr": str(proc.stderr or "").strip(),
                "result_path": result_path,
                "as_of_date": requested_as_of_date,
            }
            logger.error("[%s] 训练计划执行器失败：%s", trace_id, msg)
            task.error_message = msg
            return False

        batch_status = str(batch_payload.get("status") or stdout_json.get("status") or "success")
        if batch_status in {"blocked", "failed", "skipped"}:
            reason = str(batch_payload.get("reason") or stdout_json.get("reason") or "batch_not_success")
            task.metadata["training_schedule_runner"] = {
                "ok": False,
                "status": batch_status,
                "reason": reason,
                "command": list(command),
                "result_path": result_path,
                "as_of_date": requested_as_of_date,
            }
            task.error_message = f"training_schedule_runner_{batch_status}:{reason}"
            return False

        results_by_trader = _as_dict(batch_payload.get("results_by_trader_type"))
        completed_traders = sorted(
            str(tt)
            for tt, node in results_by_trader.items()
            if isinstance(node, dict) and str(node.get("status") or "") == "done"
        )
        task.metadata["training_schedule_runner"] = {
            "ok": True,
            "status": str(batch_status),
            "command": list(command),
            "returncode": int(proc.returncode),
            "batch_id": str(batch_payload.get("batch_id") or stdout_json.get("batch_id") or ""),
            "result_path": result_path,
            "as_of_date": requested_as_of_date,
            "completed_traders": list(completed_traders),
            "completed_trader_count": int(len(completed_traders)),
            "sector_env_calibration_preflight": dict(sector_snapshot),
        }
        logger.info("[%s] 训练计划执行器已完成统一批次 [completed=%s]", trace_id, len(completed_traders))
        return True
    except TRAINING_SCHEDULE_RUNNER_EXCEPTIONS as e:  # pragma: no cover - 防御性兜底
        logger.error("[%s] 训练计划执行器执行失败: %s", trace_id, e, exc_info=True)
        task.error_message = str(e)
        return False
