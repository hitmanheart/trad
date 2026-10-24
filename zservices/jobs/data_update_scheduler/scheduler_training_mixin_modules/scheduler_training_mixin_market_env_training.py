"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_market_env_training.py
文件名：scheduler_training_mixin_market_env_training.py
文件职责：从 scheduler_training_mixin.py 拆分：MarketEnv 训练任务执行（facts-only）。

正式产物提醒：
- MarketEnv 模型训练完成后，会同步刷新 `runtime_data/market_env_daily_facts_last.json`
- 该指针指向按交易日落盘的市场环境事实文件，供 RL 训练优先复用
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Protocol

from zinfra.logging import get_logger

from ..state_store import DataUpdateTask

logger = get_logger(__name__)
JsonDict = dict[str, object]

MARKET_ENV_DAILY_FACTS_REFRESH_EXCEPTIONS = (
    ImportError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
)
MARKET_ENV_TRAINING_TASK_EXCEPTIONS = (
    ImportError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
)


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
    return dict(value) if isinstance(value, dict) else {}


def _int_or_default(value: object, default: int) -> int:
    try:
        if value is None or value == "":
            return int(default)
        return int(float(str(value).strip()))
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _str_or_none(value: object) -> str | None:
    text = str(value or "").strip()
    return text or None


def _string_list(value: object) -> list[str]:
    if isinstance(value, str):
        return [s.strip() for s in value.split(",") if s.strip()]
    if isinstance(value, Iterable):
        return [str(s).strip() for s in value if str(s).strip()]
    return []


def _load_selector_bound_market_env_version_ids(
    registry_path: Path = Path("runtime_data") / "stock_selector_registry__global.json",
) -> list[str]:
    if not registry_path.exists():
        return []
    try:
        raw_payload = json.loads(registry_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return []
    payload = _as_dict(raw_payload)
    current = _as_dict(payload.get("current"))
    config = _as_dict(current.get("config"))
    bindings = _as_dict(config.get("lgbm_ranker_market_env_model_version_ids"))
    return sorted(
        {
            str(version_id).strip()
            for version_id in bindings.values()
            if str(version_id or "").strip()
        }
    )


def _resolve_runtime_path(raw_path: object) -> Path:
    path = Path(str(raw_path or "").strip())
    if path.exists():
        return path
    text = path.as_posix()
    if text.startswith("/app/"):
        app_relative = Path(text.removeprefix("/app/"))
        if app_relative.exists():
            return app_relative
    return path


def _load_rl_bound_market_env_version_ids(
    registry_path: Path = Path("runtime_data") / "trader_rl_incumbent_registry.json",
) -> list[str]:
    """Read MarketEnv versions bound by formal RL incumbent manifests."""

    try:
        raw_payload = json.loads(registry_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return []
    payload = _as_dict(raw_payload)
    raw_incumbents = payload.get("incumbents")
    if not isinstance(raw_incumbents, dict):
        return []
    versions: set[str] = set()
    for raw_entry in raw_incumbents.values():
        entry = _as_dict(raw_entry)
        direct_version = str(entry.get("market_env_model_version_id") or "").strip()
        if direct_version:
            versions.add(direct_version)
            continue
        manifest_path = _resolve_runtime_path(entry.get("manifest_path"))
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            continue
        metadata = _as_dict(_as_dict(manifest).get("metadata"))
        version = str(metadata.get("market_env_model_version_id") or "").strip()
        if not version:
            market_env_features = _as_dict(metadata.get("market_env_features"))
            coverage = _as_dict(market_env_features.get("coverage"))
            version = str(coverage.get("model_version_id") or "").strip()
        if version:
            versions.add(version)
    return sorted(versions)


def _load_bound_market_env_version_ids() -> tuple[list[str], list[str], list[str]]:
    """Return selector, RL, and unioned consumer-bound MarketEnv versions."""

    selector_versions = _load_selector_bound_market_env_version_ids()
    rl_versions = _load_rl_bound_market_env_version_ids()
    all_versions = sorted(set(selector_versions).union(rl_versions))
    return selector_versions, rl_versions, all_versions


def _refresh_bound_market_env_daily_facts(
    *,
    active_model_version_id: str,
    index_symbols: list[str],
    as_of_date: str | None,
    lookback_days: int,
) -> JsonDict:
    from zservices.market_env.daily_facts_runtime import (
        ensure_market_env_daily_facts_ready_for_model_version,
    )

    selector_bound_versions, rl_bound_versions, bound_versions = _load_bound_market_env_version_ids()
    versions_to_refresh = [
        version_id
        for version_id in bound_versions
        if version_id != str(active_model_version_id or "").strip()
    ]
    results: dict[str, object] = {}
    failed_versions: list[str] = []
    for version_id in versions_to_refresh:
        result = ensure_market_env_daily_facts_ready_for_model_version(
            model_version_id=version_id,
            index_symbols=list(index_symbols),
            as_of_date=as_of_date,
            lookback_days=int(lookback_days),
        )
        results[version_id] = result
        if not bool(result.get("success")):
            failed_versions.append(version_id)
    return {
        "status": "ready" if not failed_versions else "attention",
        "success": not failed_versions,
        "bound_model_version_ids": bound_versions,
        "selector_bound_model_version_ids": selector_bound_versions,
        "rl_bound_model_version_ids": rl_bound_versions,
        "refreshed_model_version_ids": versions_to_refresh,
        "failed_model_version_ids": failed_versions,
        "results_by_model_version_id": results,
        "active_pointer_updated": False,
    }


def _refresh_market_breadth_daily_facts(*, as_of_date: object) -> JsonDict:
    try:
        from zservices.market_env.market_breadth_service import generate_market_breadth_daily_report

        report = generate_market_breadth_daily_report(
            as_of_date=str(as_of_date or "") or None,
            write=True,
        )
        artifacts = _as_dict(report.get("artifacts"))
        requested_trade_date = str(as_of_date or "").replace("-", "").strip()
        source_trade_date = str(report.get("source_trade_date") or "").replace("-", "").strip()
        source_matches_requested = bool(
            not requested_trade_date or source_trade_date == requested_trade_date
        )
        report_status = str(report.get("status") or "")
        report_reason = str(report.get("reason") or "")
        return {
            "generated": report_status in {"ready", "partial"} and source_matches_requested,
            "status": report_status,
            "reason": (
                report_reason
                if report_reason
                else "" if source_matches_requested else "source_trade_date_mismatch"
            ),
            "as_of_date": str(report.get("as_of_date") or ""),
            "source_trade_date": str(report.get("source_trade_date") or ""),
            "requested_trade_date": requested_trade_date,
            "source_trade_date_matches_requested": source_matches_requested,
            "last_path": str(artifacts.get("last_path") or ""),
            "history_path": str(artifacts.get("history_path") or ""),
            "facts_only": True,
            "no_behavior_change": True,
        }
    except MARKET_ENV_DAILY_FACTS_REFRESH_EXCEPTIONS as exc:  # pragma: no cover
        return {
            "generated": False,
            "status": "error",
            "reason": str(exc),
            "facts_only": True,
            "no_behavior_change": True,
        }


def _refresh_sector_resonance_daily_facts(*, as_of_date: object) -> JsonDict:
    try:
        from zservices.sector.sector_resonance_daily_service import generate_sector_resonance_daily_report

        report = generate_sector_resonance_daily_report(
            as_of_date=str(as_of_date or "") or None,
            write=True,
        )
        artifacts = _as_dict(report.get("artifacts"))
        return {
            "generated": str(report.get("status") or "") == "ready",
            "status": str(report.get("status") or ""),
            "reason": str(report.get("reason") or ""),
            "as_of_date": str(report.get("as_of_date") or ""),
            "source_trade_date": str(report.get("source_trade_date") or ""),
            "last_path": str(artifacts.get("last_path") or ""),
            "history_path": str(artifacts.get("history_path") or ""),
            "manifest_last": str(artifacts.get("manifest_last") or ""),
            "facts_only": True,
            "no_behavior_change": True,
        }
    except MARKET_ENV_DAILY_FACTS_REFRESH_EXCEPTIONS as exc:  # pragma: no cover
        return {
            "generated": False,
            "status": "error",
            "reason": str(exc),
            "facts_only": True,
            "no_behavior_change": True,
        }


def _refresh_raw_snapshot_coverage_after_facts_refresh(*, as_of_date: object) -> JsonDict:
    """Refresh the existing coverage SSOT after derived daily facts are written."""

    try:
        from zinfra.utils.atomic_file_writer import AtomicFileWriter
        from zservices.data.data_download_web_service_helpers import load_base_stock_pool_symbols
        from zservices.preflight.raw_snapshot_coverage_audit_service import (
            OUT_LAST_DEFAULT,
            generate_raw_snapshot_coverage_audit_report,
        )

        requested_day = str(as_of_date or "").replace("-", "").strip()
        if len(requested_day) != 8 or not requested_day.isdigit():
            return {
                "generated": False,
                "status": "skipped",
                "reason": "missing_or_invalid_as_of_date",
                "facts_only": True,
                "transaction_behavior_unchanged": True,
            }
        expected_symbols = load_base_stock_pool_symbols()
        report = generate_raw_snapshot_coverage_audit_report(
            end_day=requested_day,
            lookback_years=0.2,
            write=False,
            cyq_expected_symbols=expected_symbols,
        )
        report_status = str(report.get("status") or "")
        if report_status != "success":
            return {
                "generated": False,
                "status": report_status or "error",
                "reason": "coverage_audit_failed",
                "facts_only": True,
                "transaction_behavior_unchanged": True,
            }
        summary = report.get("summary")
        summary_dict = dict(summary) if isinstance(summary, dict) else {}
        latest_present_day = ""
        datasets = report.get("datasets")
        if isinstance(datasets, list):
            for item in datasets:
                row = dict(item) if isinstance(item, dict) else {}
                if str(row.get("key") or "") == "stock_daily_snapshot":
                    latest_present_day = str(row.get("latest_present_day") or "").replace("-", "")
                    break
        if not latest_present_day:
            return {
                "generated": False,
                "status": "skipped",
                "reason": "missing_stock_daily_frontier",
                "facts_only": True,
                "transaction_behavior_unchanged": True,
            }
        if requested_day < latest_present_day:
            return {
                "generated": False,
                "status": "skipped",
                "reason": "historical_end_day_would_regress_latest",
                "end_day": requested_day,
                "latest_present_day": latest_present_day,
                "facts_only": True,
                "transaction_behavior_unchanged": True,
            }
        AtomicFileWriter.write_text(
            OUT_LAST_DEFAULT,
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            backup=False,
        )
        readiness = report.get("rl_raw_env_facts_readiness")
        return {
            "generated": True,
            "status": report_status,
            "output_path": str(OUT_LAST_DEFAULT).replace("\\", "/"),
            "end_day": requested_day,
            "latest_present_day": latest_present_day,
            "missing_required_total": summary_dict.get("missing_required_total"),
            "rl_raw_env_facts_readiness": dict(readiness) if isinstance(readiness, dict) else {},
            "facts_only": True,
            "transaction_behavior_unchanged": True,
        }
    except MARKET_ENV_DAILY_FACTS_REFRESH_EXCEPTIONS as exc:  # pragma: no cover
        return {
            "generated": False,
            "status": "error",
            "reason": str(exc),
            "facts_only": True,
            "transaction_behavior_unchanged": True,
        }


def _execute_market_env_training_task(
    self: _TrainingFailureHost, task: DataUpdateTask, trace_id: str
) -> bool:
    """执行 MarketEnv 环境模型训练任务。

    当前版本：
    - 通过 zservices.market_env.training_runtime.run_scheduled_market_env_training_job
      触发一次离线训练 + 简单验证评估；
    - 训练/评估元数据写入 models/registry 下的 JSON 文件，供内省/监控消费。

    元数据约定 (task.metadata)：
    - window_days: 训练窗口天数，缺失时使用默认 365；
    - index_universe: 指数代码列表，如 ["000001.SH", "399001.SZ"]；
    - sampling_strategy: 可选采样策略标签，仅记录在元数据中；
    - as_of_date: 业务日期 (YYYY-MM-DD)，缺失时使用当前日期。
    """
    try:
        from zservices.market_env.daily_facts_runtime import ensure_active_market_env_daily_facts_ready
        from zservices.market_env.sector_env_training_runtime import run_scheduled_sector_env_training_job
        from zservices.market_env.training_runtime import run_scheduled_market_env_training_job

        meta: JsonDict = dict(task.metadata or {})
        if bool(meta.get("facts_refresh_only")):
            refresh_index_universe = _string_list(meta.get("index_universe")) or ["000001.SH"]
            refresh_lookback_days = max(20, _int_or_default(meta.get("market_env_lookback_days"), 120))
            refresh_as_of_date = _str_or_none(meta.get("as_of_date"))
            result = ensure_active_market_env_daily_facts_ready(
                index_symbols=list(refresh_index_universe),
                as_of_date=refresh_as_of_date,
                lookback_days=int(refresh_lookback_days),
                allow_refresh=True,
            )
            task.metadata["market_env_daily_facts_refresh"] = result
            active_ready = bool(result.get("success"))
            bound_refresh = _refresh_bound_market_env_daily_facts(
                active_model_version_id=str(result.get("model_version_id") or ""),
                index_symbols=list(refresh_index_universe),
                as_of_date=refresh_as_of_date,
                lookback_days=int(refresh_lookback_days),
            )
            task.metadata["bound_market_env_daily_facts_refresh"] = bound_refresh
            bound_ready = bool(bound_refresh.get("success"))
            selector_facts_ready = bool(active_ready and bound_ready)
            failure_reason = (
                ""
                if selector_facts_ready
                else (
                    str(result.get("status") or "active_market_env_daily_facts_refresh_failed")
                    if not active_ready
                    else str(
                        bound_refresh.get("status")
                        or "bound_market_env_daily_facts_refresh_failed"
                    )
                )
            )
            task.metadata["market_env_training_handling"] = {
                "ok": selector_facts_ready,
                "decision": "completed" if selector_facts_ready else "failed",
                "reason": failure_reason,
            }
            breadth_refresh = _refresh_market_breadth_daily_facts(as_of_date=refresh_as_of_date)
            task.metadata["market_breadth_daily_refresh"] = breadth_refresh
            if bool(breadth_refresh.get("generated")):
                logger.info(
                    "[%s] Market breadth 日级事实刷新完成 [status=%s, source_trade_date=%s]",
                    trace_id,
                    breadth_refresh.get("status"),
                    breadth_refresh.get("source_trade_date"),
                )
            else:
                logger.warning(
                    "[%s] Market breadth 日级事实刷新未完成，但不阻断 daily_workflow: %s",
                    trace_id,
                    breadth_refresh,
                )
            if not selector_facts_ready:
                task.error_message = failure_reason
                logger.error(
                    "[%s] MarketEnv 日级事实未覆盖正式 selector 目标日，阻断后续选股: "
                    "active_ready=%s, bound_ready=%s",
                    trace_id,
                    active_ready,
                    bound_ready,
                )
                return False
            sector_refresh = _refresh_sector_resonance_daily_facts(as_of_date=refresh_as_of_date)
            task.metadata["sector_resonance_daily_refresh"] = sector_refresh
            if bool(sector_refresh.get("generated")):
                logger.info(
                    "[%s] Sector resonance 日级事实刷新完成 [status=%s, source_trade_date=%s]",
                    trace_id,
                    sector_refresh.get("status"),
                    sector_refresh.get("source_trade_date"),
                )
            else:
                logger.warning(
                    "[%s] Sector resonance 日级事实刷新未完成，但不阻断 daily_workflow: %s",
                    trace_id,
                    sector_refresh,
                )
            coverage_refresh = _refresh_raw_snapshot_coverage_after_facts_refresh(
                as_of_date=refresh_as_of_date,
            )
            task.metadata["raw_snapshot_coverage_refresh"] = coverage_refresh
            if not bool(coverage_refresh.get("generated")):
                logger.warning(
                    "[%s] raw snapshot coverage 刷新未完成，但不阻断 daily_workflow: %s",
                    trace_id,
                    coverage_refresh,
                )
            logger.info(
                "[%s] MarketEnv 日级事实刷新完成 [version_id=%s, source=%s]",
                trace_id,
                result.get("model_version_id"),
                result.get("source"),
            )
            return True
        cadence_weeks = max(1, _int_or_default(meta.get("cadence_weeks"), 1))
        as_of_date = _str_or_none(meta.get("as_of_date"))
        as_of_ts = datetime.strptime(str(as_of_date), "%Y-%m-%d") if isinstance(as_of_date, str) and len(str(as_of_date)) == 10 else datetime.now()
        if cadence_weeks > 1 and int(as_of_ts.isocalendar().week) % cadence_weeks != 0:
            result = {
                "success": True,
                "status": "skipped",
                "reason": "cadence_gate",
                "cadence_weeks": int(cadence_weeks),
                "iso_week": int(as_of_ts.isocalendar().week),
            }
            task.metadata["market_env_training"] = result
            task.metadata["market_env_training_handling"] = {"ok": True, "decision": "skipped"}
            logger.info("[%s] 环境训练任务按 cadence_weeks=%s 跳过", trace_id, cadence_weeks)
            return True
        window_days = _int_or_default(meta.get("window_days"), 365)
        index_universe = _string_list(meta.get("index_universe"))
        sampling_strategy = _str_or_none(meta.get("sampling_strategy"))
        as_of_date = _str_or_none(meta.get("as_of_date"))
        model_scope = str(meta.get("model_scope") or "market").strip().lower()

        extra_meta: JsonDict = dict(meta)
        extra_meta.setdefault("trace_id", trace_id)
        extra_meta.setdefault("workflow_id", meta.get("workflow_id"))
        extra_meta.setdefault("data_update_task_id", task.task_id)

        if model_scope == "sector":
            result = run_scheduled_sector_env_training_job(
                window_days=window_days,
                as_of_date=as_of_date,
                trigger_source="data_update_scheduler.sector_env_training_task",
                extra_metadata=extra_meta,
            )
        else:
            result = run_scheduled_market_env_training_job(
                window_days=window_days,
                index_universe=index_universe or None,
                as_of_date=as_of_date,
                sampling_strategy=sampling_strategy,
                trigger_source="data_update_scheduler.market_env_training_task",
                extra_metadata=extra_meta,
            )

        ok = bool(result.get("success"))
        task.metadata["market_env_training"] = result

        if not ok:
            msg = result.get("error", "MarketEnv 训练任务失败")
            skip, reason = self._should_skip_training_failure(error_message=str(msg))
            task.metadata["market_env_training_handling"] = {
                "ok": False,
                "decision": "skipped" if skip else "failed",
                "reason": reason or "",
            }
            if skip:
                logger.warning("[%s] %s -> skipped (facts-only)", trace_id, msg)
                self._emit_training_skipped_alert(
                    trace_id=trace_id,
                    task=task,
                    task_name="market_env_training",
                    error_message=str(msg),
                    reason=reason or "data_insufficient",
                )
                return True
            logger.error("[%s] %s", trace_id, msg)
            task.error_message = str(msg)
        else:
            task.metadata["market_env_training_handling"] = {"ok": True, "decision": "completed"}
            logger.info(
                "[%s] MarketEnv 训练任务已完成 [version_id=%s, job_id=%s]",
                trace_id,
                result.get("version_id"),
                result.get("job_id"),
            )

        return ok

    except MARKET_ENV_TRAINING_TASK_EXCEPTIONS as e:  # pragma: no cover - 防御性兜底
        logger.error("[%s] MarketEnv 训练任务执行失败: %s", trace_id, e, exc_info=True)
        task.error_message = str(e)
        return False
