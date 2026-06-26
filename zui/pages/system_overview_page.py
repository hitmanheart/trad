"""\
文件路径：zui/pages/system_overview_page.py
文件名：system_overview_page.py
主要功能/职责：系统概览页（只展示可追溯的真实运行时信息与落盘事实；缺失则空态；禁止演示/模拟/硬编码指标）。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pandas as pd
import streamlit as st

from share.contracts.model_version_contracts import get_rl_observation_schema_lifecycle
from zinfra.logging import get_logger
from zservices.trading.promotion_evidence_service import describe_execution_sanity_scope_caption, humanize_rejection_reason_category
from zui.base import ZBasePage
from zui.pages.system_overview_cognitive_readout_helpers import (
    build_cognitive_readout_display_blocks as _build_cognitive_readout_display_blocks,
    build_cognitive_readout_summary as _build_cognitive_readout_summary,
)
from zui.pages.system_overview_page_sections import (
    humanize_service_dataframe as _humanize_service_dataframe,
    render_background_service_status_section,
    render_cognitive_review_summary_section,
    render_evidence_progress_and_governance_section,
    render_governance_scan_cards_section,
    render_paper_trading_summary_section,
    render_periodic_workbench_section,
    render_promotion_and_paper_auto_section,
    render_promotion_evidence_summary_section,
    render_system_status_intro_section,
    render_trade_gate_offline_compare_section,
    render_trading_plan_offline_eval_section,
    service_state_to_cn as _service_state_to_cn,
)
from zui.pages.system_overview_periodic_workbench_helpers import (
    build_active_training_summary as _periodic_build_active_training_summary,
    build_daily_workflow_summary as _periodic_build_daily_workflow_summary,
    build_periodic_non_training_workbench_rows as _periodic_build_periodic_non_training_workbench_rows,
    build_periodic_workbench_rows as _periodic_build_periodic_workbench_rows,
    build_rl_regular_training_workbench_row as _periodic_build_rl_regular_training_workbench_row,
    canonical_training_job_key as _periodic_canonical_training_job_key,
    extract_market_env_pointer_trade_date_max as _periodic_extract_market_env_pointer_trade_date_max,
    history_metadata as _periodic_history_metadata,
    match_periodic_history_entries as _periodic_match_periodic_history_entries,
    overlay_row_with_active_training_task as _periodic_overlay_row_with_active_training_task,
    summarize_active_training_profile as _periodic_summarize_active_training_profile,
    summarize_periodic_history_entry as _periodic_summarize_periodic_history_entry,
)
from zui.pages.system_overview_team_seat_readout_helpers import (
    extract_team_seat_readout_from_offline_eval,
)
from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
    _build_formal_plan_status_for_as_of_date,
)
from zui.services.manual_review_data_service import (
    TRADE_GATE_OFFLINE_COMPARE_LAST,
    is_acknowledged,
)
from zui.services.system_tools_data_service import (
    get_background_services_status,
    get_data_update_history_entries,
    get_data_update_schedule_config,
    get_git_info,
    get_runtime_info,
)

try:
    from zinfra.config import mongo_settings, path_settings, redis_settings
except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError):
    mongo_settings = None  # type: ignore[assignment]
    path_settings = None  # type: ignore[assignment]
    redis_settings = None  # type: ignore[assignment]

try:
    from zservices.preflight import redis_readout_cache_service as _redis_readout_cache_service
except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError):
    _redis_readout_cache_service = None  # type: ignore[assignment]

logger = get_logger(__name__)

_STATUS_LABELS: dict[str, str] = {
    "ok": "正常",
    "ready": "已就绪",
    "success": "成功",
    "completed": "已完成",
    "running": "运行中",
    "pending": "等待中",
    "partial": "部分完成",
    "error": "错误",
    "failed": "失败",
    "missing": "暂缺",
    "unknown": "未知",
}

_SERVICE_OVERVIEW_COLUMN_LABELS: dict[str, str] = {
    "service_id": "服务编号",
    "display_name": "服务名称",
    "status": "运行状态",
    "状态(中文)": "状态说明",
    "service_type": "服务类型",
    "restart_count": "重启次数",
    "last_start_time": "最近启动时间",
    "last_stop_time": "最近停止时间",
    "auto_start": "自动启动",
    "restart_policy": "重启策略",
    "error_message": "错误信息",
}

_SCHEDULE_CONFIG_COLUMN_LABELS: dict[str, str] = {
    "task": "任务标识",
    "cron": "调度表达式",
}

_TASK_HISTORY_COLUMN_LABELS: dict[str, str] = {
    "_file": "来源文件",
    "task_type": "任务类型",
    "status": "执行结果",
    "created_at": "创建时间",
    "started_at": "开始时间",
    "completed_at": "结束时间",
    "error": "错误摘要",
    "error_message": "错误详情",
}

_ACTIVE_TRAINING_COLUMN_LABELS: dict[str, str] = {
    "job_name_en": "任务英文名",
    "job_name_zh": "任务中文名",
    "targets": "训练对象",
    "active_traders": "当前活跃 Trader",
    "started_at_utc": "开始时间",
    "progress_pct": "整体进度",
    "eta": "预计剩余时间",
    "last_event": "最近事件",
    "profile_summary": "关键参数",
    "result_path": "结果文件",
}

_SERVICE_MANAGEMENT_COLUMN_LABELS: dict[str, str] = {
    "service_id": "服务编号",
    "display_name": "服务名称",
    "status": "运行状态",
    "service_type": "服务类型",
    "restart_count": "重启次数",
    "last_start_time": "最近启动时间",
    "last_stop_time": "最近停止时间",
    "auto_start": "自动启动",
    "restart_policy": "重启策略",
    "error_message": "错误信息",
}


def _try_read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _status_text(value: object) -> str:
    text = str(value or "").strip()
    if not text:
        return "暂缺"
    return _STATUS_LABELS.get(text.lower(), text)


def _text_or_dash(value: object) -> str:
    text = str(value or "").strip()
    return text or "-"


def _humanize_task_history_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    view = df.copy()
    if "status" in view.columns:
        view["status"] = view["status"].apply(_status_text)
    for col in ["_file", "task_type", "created_at", "started_at", "completed_at", "error", "error_message"]:
        if col in view.columns:
            view[col] = view[col].apply(_text_or_dash)
    return view


def _humanize_periodic_workbench_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    view = df.copy()
    if "last_status" in view.columns:
        view["last_status"] = view["last_status"].apply(_status_text)
    for col in ["job_name_en", "job_name_zh", "business_meaning_zh", "frequency", "cron", "last_started_at", "last_finished_at", "last_result_summary", "progress_pct", "eta", "artifact_path"]:
        if col in view.columns:
            view[col] = view[col].apply(_text_or_dash)
    return view


def _load_context_hub_index_readout() -> dict[str, Any]:
    """只读读取 context_hub Mongo 索引状态；Mongo 不可用时回退文件 SSOT。"""
    cache_service = _redis_readout_cache_service
    context_hub_key = (
        cache_service.CONTEXT_HUB_INDEX_READOUT_KEY if cache_service is not None else ""
    )

    if cache_service is not None:
        cached = cache_service.readout_cache_get_json(context_hub_key)
        if isinstance(cached, dict):
            return cached

    try:
        from zservices.preflight.context_hub_mongo.index_service import (
            get_context_hub_mongo_collection,
            query_context_hub_mongo_index,
        )

        client, collection = get_context_hub_mongo_collection()
        try:
            rows = query_context_hub_mongo_index(collection=collection, limit=200)
        finally:
            client.close()
        if rows:
            missing_required = [
                row
                for row in rows
                if bool(row.get("required")) and not bool(row.get("exists"))
            ]
            topics = sorted({str(row.get("topic") or "") for row in rows if str(row.get("topic") or "")})
            payload = {
                "source": "mongo",
                "status": "ok" if not missing_required else "missing_required_assets",
                "asset_count": len(rows),
                "topic_count": len(topics),
                "missing_required_count": len(missing_required),
            }
            if cache_service is not None:
                cache_service.readout_cache_set_json(context_hub_key, payload)
            return payload
    except (ImportError, OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
        pass

    try:
        from zservices.preflight.asset_manifest.index_service import generate_context_hub_manifest

        manifest = generate_context_hub_manifest(write=False)
        assets = manifest.get("assets") if isinstance(manifest.get("assets"), list) else []
        topic_order = manifest.get("topic_order") if isinstance(manifest.get("topic_order"), list) else []
        missing_required = manifest.get("missing_required_assets")
        payload = {
            "source": "file",
            "status": str(manifest.get("status") or "unknown"),
            "asset_count": len([item for item in assets if isinstance(item, dict)]),
            "topic_count": len(topic_order),
            "missing_required_count": len(missing_required) if isinstance(missing_required, list) else 0,
        }
        if cache_service is not None:
            cache_service.readout_cache_set_json(context_hub_key, payload)
        return payload
    except (ImportError, OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as exc:
        return {
            "source": "unavailable",
            "status": "error",
            "asset_count": 0,
            "topic_count": 0,
            "missing_required_count": 0,
            "error": str(exc),
        }


def _format_context_hub_index_readout(readout: dict[str, Any] | None = None) -> str:
    payload = readout if isinstance(readout, dict) else _load_context_hub_index_readout()
    source = str(payload.get("source") or "-")
    status = str(payload.get("status") or "-")
    assets = int(payload.get("asset_count") or 0)
    topics = int(payload.get("topic_count") or 0)
    missing = int(payload.get("missing_required_count") or 0)
    return f"{source}/{status}/assets={assets}/topics={topics}/missing_required={missing}"


def _load_trad_data_asset_index_readout() -> dict[str, Any]:
    """只读读取 trad_data Mongo 文件资产索引状态；Mongo 不可用时回退 derived 文件 SSOT。"""
    cache_service = _redis_readout_cache_service
    trad_data_key = (
        cache_service.TRAD_DATA_ASSET_INDEX_READOUT_KEY if cache_service is not None else ""
    )

    if cache_service is not None:
        cached = cache_service.readout_cache_get_json(trad_data_key)
        if isinstance(cached, dict):
            return cached

    try:
        from zservices.data.trad_data_asset_index.index_service import (
            get_trad_data_asset_index_collection,
            summarize_trad_data_asset_index,
        )

        client, collection = get_trad_data_asset_index_collection(server_selection_timeout_ms=1000)
        try:
            summary = summarize_trad_data_asset_index(collection=collection)
        finally:
            client.close()
        if int(summary.get("asset_count") or 0) > 0:
            payload = {
                "source": "mongo",
                "status": str(summary.get("status") or "ok"),
                "asset_count": int(summary.get("asset_count") or 0),
                "dataset_count": int(summary.get("dataset_count") or 0),
                "latest_trade_date": str(summary.get("latest_trade_date") or ""),
            }
            if cache_service is not None:
                cache_service.readout_cache_set_json(trad_data_key, payload)
            return payload
    except (ImportError, OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
        pass

    try:
        from zservices.data.trad_data_asset_index.index_service import build_trad_data_asset_documents

        docs = build_trad_data_asset_documents(
            unified_root=Path("trad_data") / "unified",
            include_raw=False,
            include_derived=True,
        )
        dates = sorted({str(doc.get("trade_date") or "") for doc in docs if str(doc.get("trade_date") or "")})
        datasets = sorted({str(doc.get("dataset") or "") for doc in docs if str(doc.get("dataset") or "")})
        payload = {
            "source": "file",
            "status": "ok",
            "asset_count": len(docs),
            "dataset_count": len(datasets),
            "latest_trade_date": dates[-1] if dates else "",
        }
        if cache_service is not None:
            cache_service.readout_cache_set_json(trad_data_key, payload)
        return payload
    except (ImportError, OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as exc:
        return {
            "source": "unavailable",
            "status": "error",
            "asset_count": 0,
            "dataset_count": 0,
            "latest_trade_date": "",
            "error": str(exc),
        }


def _format_trad_data_asset_index_readout(readout: dict[str, Any] | None = None) -> str:
    payload = readout if isinstance(readout, dict) else _load_trad_data_asset_index_readout()
    source = str(payload.get("source") or "-")
    status = str(payload.get("status") or "-")
    assets = int(payload.get("asset_count") or 0)
    datasets = int(payload.get("dataset_count") or 0)
    latest = str(payload.get("latest_trade_date") or "-")
    return f"{source}/{status}/assets={assets}/datasets={datasets}/latest={latest}"


def _load_latest_stock_selection_snapshot() -> dict[str, Any] | None:
    """读取最近一次 stock_selection_by_trader 的落盘事实（只读）。"""
    root = Path("runtime_data") / "stock_selection_history"
    if not root.exists():
        return None
    files = sorted([p for p in root.glob("*_stock_selection_by_trader.json") if p.is_file()])
    if not files:
        return None
    latest = files[-1]
    obj = _try_read_json_dict(latest)
    if obj is not None:
        obj["_snapshot_path"] = str(latest.as_posix())
    return obj


def _load_latest_trader_rl_training_entries() -> dict[str, dict[str, Any]]:
    """Load latest Trader RL training facts grouped by trader_type (facts-only)."""
    path = Path("runtime_data") / "training_history.json"
    try:
        if not path.exists():
            return {}
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, list) or not raw:
            return {}
        items = [x for x in raw if isinstance(x, dict) and x.get("trainer") == "trader_rl_runtime"]
        latest: dict[str, dict[str, Any]] = {}
        for item in items:
            enriched = dict(item)
            metadata = enriched.get("metadata") if isinstance(enriched.get("metadata"), dict) else {}
            lifecycle = get_rl_observation_schema_lifecycle(metadata.get("observation_schema_version"))
            if isinstance(metadata, dict):
                metadata = dict(metadata)
                metadata.setdefault("observation_schema_lifecycle", str(lifecycle.get("lifecycle") or "unknown"))
                metadata.setdefault("observation_schema_history_only", bool(lifecycle.get("history_only")))
                enriched["metadata"] = metadata
            tt = str(item.get("trader_type") or "").strip().lower()
            if not tt:
                continue
            prev = latest.get(tt)
            if prev is None:
                latest[tt] = enriched
                continue
            if str(item.get("timestamp") or "") >= str(prev.get("timestamp") or ""):
                latest[tt] = enriched
        return latest
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return {}


def _batch_request_purposes(batch_obj: dict[str, Any] | None) -> set[str]:
    results = (
        batch_obj.get("results_by_trader_type")
        if isinstance(batch_obj, dict) and isinstance(batch_obj.get("results_by_trader_type"), dict)
        else {}
    )
    purposes: set[str] = set()
    for node in results.values():
        if not isinstance(node, dict):
            continue
        planned = node.get("planned") if isinstance(node.get("planned"), dict) else {}
        meta = planned.get("meta") if isinstance(planned.get("meta"), dict) else {}
        purpose = str(meta.get("request_purpose") or "").strip().lower()
        if purpose:
            purposes.add(purpose)
    return purposes


def _formal_batch_priority(batch_obj: dict[str, Any] | None) -> int:
    purposes = _batch_request_purposes(batch_obj)
    if "periodic_scratch_challenger" in purposes:
        return 0
    if "same_pool_paired_control" in purposes:
        return 3
    if any(purpose.endswith("_same_day_current_formal_baseline_evidence") for purpose in purposes):
        return 2
    if purposes:
        return 1
    return 1


def _load_preferred_formal_batch_latest() -> dict[str, Any] | None:
    batch_path = Path("runtime_data") / "tmp" / "rl_training_batch_last.json"
    latest_payload = _try_read_json_dict(batch_path)
    batch_dir = Path("runtime_data") / "tmp" / "rl_training_batch"
    candidates: list[tuple[int, float, Path, dict[str, Any]]] = []
    if batch_dir.exists():
        for path in batch_dir.glob("*.json"):
            payload = _try_read_json_dict(path)
            if not isinstance(payload, dict):
                continue
            if str(payload.get("mode") or "").strip().lower() != "formal":
                continue
            try:
                mtime = path.stat().st_mtime
            except OSError:
                mtime = 0.0
            candidates.append((_formal_batch_priority(payload), mtime, path, payload))
    if isinstance(latest_payload, dict):
        selected_path = batch_path
        selected_payload = dict(latest_payload)
        if candidates:
            candidates.sort(key=lambda item: (item[0], -item[1]))
            best_priority, _, best_path, best_payload = candidates[0]
            if best_priority < _formal_batch_priority(latest_payload):
                selected_path = best_path
                selected_payload = dict(best_payload)
        selected_payload["_report_path"] = str(selected_path.as_posix())
        return selected_payload
    if candidates:
        candidates.sort(key=lambda item: (item[0], -item[1]))
        _, _, best_path, best_payload = candidates[0]
        payload = dict(best_payload)
        payload["_report_path"] = str(best_path.as_posix())
        return payload
    return None


def _load_latest_rl_manual_compat_training_report() -> dict[str, Any] | None:
    """兼容层：优先正式 batch last；若不存在则回退手工正式训练兼容报告。"""
    obj = _load_preferred_formal_batch_latest()
    if isinstance(obj, dict):
        return obj

    latest_path = Path("runtime_data") / "tmp" / "rl_manual_compat_training_last.json"
    legacy_latest_path = Path("runtime_data") / "tmp" / "rl_high_budget_training_last.json"
    candidates: list[tuple[tuple[str, str, str], dict[str, Any]]] = []

    def _append_candidate(path: Path) -> None:
        payload = _try_read_json_dict(path)
        if not isinstance(payload, dict):
            return
        enriched = dict(payload)
        enriched["_report_path"] = str(path.as_posix())
        dry_run = bool(enriched.get("dry_run"))
        status = str(enriched.get("status") or "").strip().lower()
        finished_at = str(enriched.get("finished_at_utc") or enriched.get("generated_at") or enriched.get("started_at_utc") or "")
        started_at = str(enriched.get("started_at_utc") or "")
        status_rank = "2" if status == "success" else ("1" if status else "0")
        score = (
            "1" if not dry_run else "0",
            status_rank,
            finished_at or started_at,
            path.name,
        )
        candidates.append((score, enriched))

    root = Path("runtime_data") / "tmp" / "rl_high_budget_training"
    if root.exists():
        for path in sorted(root.glob("*.json")):
            _append_candidate(path)
    if latest_path.exists():
        _append_candidate(latest_path)
    if legacy_latest_path.exists():
        _append_candidate(legacy_latest_path)
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def _load_latest_rl_high_budget_training_report() -> dict[str, Any] | None:
    """旧 helper 名兼容包装，便于迁移期测试继续 monkeypatch。"""
    return _load_latest_rl_manual_compat_training_report()


def _load_latest_rl_manual_compat_training_progress() -> dict[str, Any] | None:
    """兼容层：旧 manual-compat progress 仍可读，供迁移期工作台展示。"""
    path = Path("runtime_data") / "tmp" / "rl_manual_compat_training_progress_last.json"
    obj = _try_read_json_dict(path)
    if not isinstance(obj, dict):
        legacy_path = Path("runtime_data") / "tmp" / "rl_high_budget_training_progress_last.json"
        obj = _try_read_json_dict(legacy_path)
        if isinstance(obj, dict):
            obj["_progress_path"] = str(legacy_path.as_posix())
            return obj
    if isinstance(obj, dict):
        obj["_progress_path"] = str(path.as_posix())
    return obj if isinstance(obj, dict) else None


def _load_latest_rl_high_budget_training_progress() -> dict[str, Any] | None:
    """旧 helper 名兼容包装，便于迁移期测试继续 monkeypatch。"""
    return _load_latest_rl_manual_compat_training_progress()


def _load_active_training_tasks() -> list[dict[str, Any]]:
    """读取当前运行中训练事实（只读）。"""
    from zservices.training.training_activity_runtime import list_active_training_tasks

    return list_active_training_tasks()


def _load_latest_market_env_training_history_entry() -> dict[str, Any] | None:
    path = Path("runtime_data") / "market_env_training_history.json"
    try:
        if not path.exists():
            return None
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, list) or not raw:
            return None
        items = [x for x in raw if isinstance(x, dict)]
        return items[-1] if items else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _load_latest_sector_env_training_history_entry() -> dict[str, Any] | None:
    path = Path("runtime_data") / "sector_env_training_history.json"
    try:
        if not path.exists():
            return None
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, list) or not raw:
            return None
        items = [x for x in raw if isinstance(x, dict)]
        return items[-1] if items else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _load_market_env_daily_facts_pointer() -> dict[str, Any] | None:
    path = Path("runtime_data") / "market_env_daily_facts_last.json"
    obj = _try_read_json_dict(path)
    if isinstance(obj, dict):
        obj["_pointer_path"] = str(path.as_posix())
    return obj if isinstance(obj, dict) else None


def _load_sector_env_calibration_snapshot() -> dict[str, Any] | None:
    path = Path("runtime_data") / "sector_env_model_last.json"
    obj = _try_read_json_dict(path)
    if isinstance(obj, dict):
        obj["_snapshot_path"] = str(path.as_posix())
    return obj if isinstance(obj, dict) else None


def _load_review_artifact_snapshot(
    *,
    file_name: str,
    history_dir_name: str,
    as_of_date: str | None = None,
) -> dict[str, Any] | None:
    review_root = Path("runtime_data") / "review"
    if as_of_date:
        hist_dir = review_root / history_dir_name
        candidates = sorted(hist_dir.glob(f"{str(as_of_date)}__*.json")) if hist_dir.exists() else []
        if candidates:
            latest = candidates[-1]
            obj = _try_read_json_dict(latest)
            if isinstance(obj, dict):
                obj["_snapshot_path"] = str(latest.as_posix())
                return obj
    path = review_root / file_name
    obj = _try_read_json_dict(path)
    if isinstance(obj, dict):
        obj["_snapshot_path"] = str(path.as_posix())
    return obj if isinstance(obj, dict) else None


def _load_review_memory_snapshot(*, as_of_date: str | None = None) -> dict[str, Any] | None:
    return _load_review_artifact_snapshot(
        file_name="review_memory_last.json",
        history_dir_name="review_memory_history",
        as_of_date=as_of_date,
    )


def _load_strategy_quality_snapshot(*, as_of_date: str | None = None) -> dict[str, Any] | None:
    return _load_review_artifact_snapshot(
        file_name="strategy_quality_last.json",
        history_dir_name="strategy_quality_history",
        as_of_date=as_of_date,
    )


def _load_cloud_review_snapshot(*, as_of_date: str | None = None) -> dict[str, Any] | None:
    return _load_review_artifact_snapshot(
        file_name="cloud_review_last.json",
        history_dir_name="cloud_review_history",
        as_of_date=as_of_date,
    )


def _load_rl_attribution_snapshot(*, as_of_date: str | None = None) -> dict[str, Any] | None:
    root = Path("runtime_data")
    if as_of_date:
        hist_dir = root / "rl_attribution_history"
        candidates = sorted(hist_dir.glob(f"{str(as_of_date)}__*.json")) if hist_dir.exists() else []
        if candidates:
            latest = candidates[-1]
            obj = _try_read_json_dict(latest)
            if isinstance(obj, dict):
                obj["_snapshot_path"] = str(latest.as_posix())
                return obj
    path = root / "rl_attribution_last.json"
    obj = _try_read_json_dict(path)
    if isinstance(obj, dict):
        obj["_snapshot_path"] = str(path.as_posix())
    return obj if isinstance(obj, dict) else None


def _build_rl_workspace_entry_summary(
    *,
    rl_latest: dict[str, dict[str, Any]],
    rl_manual_compat_last: dict[str, Any] | None,
) -> dict[str, Any]:
    latest = rl_latest if isinstance(rl_latest, dict) else {}
    ready_count = sum(1 for item in latest.values() if isinstance(item, dict) and str(item.get("status") or "").strip())
    schema_versions = [
        str(((item.get("metadata") or {}).get("observation_schema_version")) or "").strip()
        for item in latest.values()
        if isinstance(item, dict) and isinstance(item.get("metadata"), dict)
    ]
    schema_versions = [item for item in schema_versions if item]
    latest_schema = max(schema_versions) if schema_versions else "-"
    manual_training = rl_manual_compat_last if isinstance(rl_manual_compat_last, dict) else {}
    acceptance = (
        manual_training.get("acceptance_summary")
        if isinstance(manual_training.get("acceptance_summary"), dict)
        else {}
    )
    promoted = list(acceptance.get("promoted_traders") or [])
    return {
        "latest_ready_trader_count": int(ready_count),
        "latest_schema": latest_schema,
        "high_budget_status": str(manual_training.get("status") or "missing"),
        "manual_compat_status": str(manual_training.get("status") or "missing"),
        "manual_training_status": str(manual_training.get("status") or "missing"),
        "promoted_count": int(len(promoted)),
        "promoted_traders": promoted,
        "manual_training_report_path": str(
            manual_training.get("_report_path") or "runtime_data/tmp/rl_manual_compat_training_last.json"
        ),
        "report_path": str(
            manual_training.get("_report_path") or "runtime_data/tmp/rl_manual_compat_training_last.json"
        ),
    }


def _extract_market_env_pointer_trade_date_max(pointer: dict[str, Any]) -> str:
    return _periodic_extract_market_env_pointer_trade_date_max(pointer)


def _normalize_utc_text(value: object) -> str:
    raw = str(value or "").strip()
    return raw if raw else "-"


def _format_eta_compact(seconds: object) -> str:
    try:
        if seconds is None:
            return "-"
        total = max(int(float(seconds)), 0)
    except (TypeError, ValueError, OverflowError):
        return "-"
    hours, rem = divmod(total, 3600)
    minutes, _secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


def _format_progress_pct(value: object) -> str:
    try:
        if value is None:
            return "-"
        return f"{float(value):.1f}%"
    except (TypeError, ValueError, OverflowError):
        return "-"


def _load_manifest_summary(manifest_path: object) -> dict[str, Any]:
    raw = str(manifest_path or "").strip()
    if not raw:
        return {}
    path = Path(raw)
    if not path.exists() and raw.startswith("/app/"):
        path = Path(raw.replace("/app/", "", 1))
    obj = _try_read_json_dict(path)
    return obj if isinstance(obj, dict) else {}


def _build_rl_regular_training_workbench_row(latest_by_trader: dict[str, dict[str, Any]]) -> dict[str, Any]:
    return _periodic_build_rl_regular_training_workbench_row(
        latest_by_trader,
        load_manifest_summary=_load_manifest_summary,
        normalize_utc_text=_normalize_utc_text,
    )


def _coerce_float(value: object) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _format_metric_float(value: object, *, digits: int = 6) -> str:
    coerced = _coerce_float(value)
    if coerced is None:
        return "-"
    return f"{coerced:.{digits}f}"


def _history_metadata(entry: dict[str, Any]) -> dict[str, Any]:
    return _periodic_history_metadata(entry)


def _canonical_training_job_key(job_key: object) -> str:
    return _periodic_canonical_training_job_key(job_key)


def _summarize_active_training_profile(task: dict[str, Any]) -> str:
    return _periodic_summarize_active_training_profile(task)


def _build_active_training_summary(task: dict[str, Any], *, fallback: str) -> str:
    if not isinstance(task, dict) or not task:
        return fallback
    return _periodic_build_active_training_summary(
        task,
        summarize_profile=_summarize_active_training_profile,
    )


def _overlay_row_with_active_training_task(row: dict[str, Any], task: dict[str, Any] | None) -> dict[str, Any]:
    return _periodic_overlay_row_with_active_training_task(
        row,
        task,
        normalize_utc_text=_normalize_utc_text,
        format_progress_pct=_format_progress_pct,
        format_eta_compact=_format_eta_compact,
        summarize_profile=_summarize_active_training_profile,
    )


def _match_periodic_history_entries(
    entries: list[dict[str, Any]],
    *,
    task_type: str,
    schedule_job_id: str | None = None,
    workflow_prefix: str | None = None,
    download_mode: str | None = None,
) -> list[dict[str, Any]]:
    return _periodic_match_periodic_history_entries(
        entries,
        task_type=task_type,
        schedule_job_id=schedule_job_id,
        workflow_prefix=workflow_prefix,
        download_mode=download_mode,
    )


def _build_daily_workflow_summary(entry: dict[str, Any]) -> str:
    return _periodic_build_daily_workflow_summary(
        entry,
        format_trad_data_asset_index_readout=_format_trad_data_asset_index_readout,
        build_formal_plan_status_for_as_of_date=_build_formal_plan_status_for_as_of_date,
        plan_root=Path("reports") / "trader_plans",
    )


def _summarize_periodic_history_entry(entry: dict[str, Any]) -> str:
    return _periodic_summarize_periodic_history_entry(
        entry,
        build_daily_workflow_summary=_build_daily_workflow_summary,
        format_context_hub_index_readout=_format_context_hub_index_readout,
        format_trad_data_asset_index_readout=_format_trad_data_asset_index_readout,
    )


def _build_periodic_non_training_workbench_rows(*, schedule: dict[str, str], history_entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return _periodic_build_periodic_non_training_workbench_rows(
        schedule=schedule,
        history_entries=history_entries,
        normalize_utc_text=_normalize_utc_text,
        summarize_periodic_history_entry=_summarize_periodic_history_entry,
    )


def _build_periodic_workbench_rows(*, schedule: dict[str, str], history_entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return _periodic_build_periodic_workbench_rows(
        schedule=schedule,
        history_entries=history_entries,
        rl_latest=_load_latest_trader_rl_training_entries(),
        manual_training_report=_load_latest_rl_manual_compat_training_report() or {},
        manual_training_progress=_load_latest_rl_manual_compat_training_progress() or {},
        active_training_tasks=_load_active_training_tasks(),
        market_env_last=_load_latest_market_env_training_history_entry() or {},
        sector_env_last=_load_latest_sector_env_training_history_entry() or {},
        market_env_pointer=_load_market_env_daily_facts_pointer() or {},
        sector_env_snapshot=_load_sector_env_calibration_snapshot() or {},
        weekly_evidence=_try_read_json_dict(Path("runtime_data") / "weekly_evidence_progress_last.json") or {},
        weekly_governance=_try_read_json_dict(Path("runtime_data") / "weekly_governance_review_last.json") or {},
        load_manifest_summary=_load_manifest_summary,
        normalize_utc_text=_normalize_utc_text,
        format_metric_float=_format_metric_float,
        format_progress_pct=_format_progress_pct,
        format_eta_compact=_format_eta_compact,
        summarize_periodic_history_entry=_summarize_periodic_history_entry,
        summarize_active_training_profile=_summarize_active_training_profile,
    )


def _extract_team_seat_readout_from_offline_eval(tp_eval: dict[str, Any] | None) -> dict[str, Any] | None:
    return extract_team_seat_readout_from_offline_eval(tp_eval)


def _load_stock_selector_base_config() -> dict[str, Any]:
    """读取 StockSelector 基础配置（SSOT：config/config.json）。"""
    path = Path("config") / "config.json"
    try:
        if not path.exists():
            return {}
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return {}
        blk = raw.get("stock_selector")
        return dict(blk) if isinstance(blk, dict) else {}
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return {}


def _load_stock_selector_registry(*, env_tag: str = "global") -> dict[str, Any]:
    """读取 StockSelector 配置版本注册表（runtime SSOT）。"""
    safe = str(env_tag or "global").replace("/", "_")
    path = Path("runtime_data") / f"stock_selector_registry__{safe}.json"
    try:
        obj = _try_read_json_dict(path)
        return obj if isinstance(obj, dict) else {}
    except (OSError, RuntimeError, TypeError, ValueError):
        return {}


def _resolve_effective_stock_selector_config(*, env_tag: str = "global") -> dict[str, Any]:
    """base_config + current.config（overlay）合成 effective_config（只读展示）。"""
    base = _load_stock_selector_base_config()
    reg = _load_stock_selector_registry(env_tag=env_tag)
    current = reg.get("current") if isinstance(reg.get("current"), dict) else {}
    overlay = current.get("config") if isinstance(current.get("config"), dict) else {}

    eff = dict(base)
    eff.update(overlay)
    eff["_env_tag"] = str(env_tag)
    eff["_version_id"] = str(current.get("version_id") or "lgbm_ranker_formal_default")
    return eff


if TYPE_CHECKING:
    from zservices.governance.service_factory import get_service_factory
    from zservices.governance.service_orchestrator import ServiceOrchestrator
else:
    try:
        from zservices.governance.service_factory import get_service_factory
        from zservices.governance.service_orchestrator import ServiceOrchestrator
    except (ImportError, RuntimeError, AttributeError):
        get_service_factory = None  # type: ignore[assignment]

        class ServiceOrchestrator:  # type: ignore[no-redef]
            def __init__(self, *args: object, **kwargs: object) -> None:
                pass

            def get_orchestration_status(self) -> dict[str, object]:
                return {}


class SystemOverviewPage(ZBasePage):
    """系统概览页面（真实信息优先）。"""

    def __init__(self) -> None:
        super().__init__(page_name="system_overview", title="🖥️ 系统概览")

        self.service_orchestrator: ServiceOrchestrator | None = None
        try:
            if get_service_factory is not None:
                self.service_orchestrator = ServiceOrchestrator(
                    service_factory=get_service_factory(),
                )
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("初始化 ServiceOrchestrator 失败: %s", e)
            self.service_orchestrator = None

    # UnifiedBaseManager 抽象方法实现
    def _initialize_impl(self) -> None:
        pass

    def _start_impl(self) -> None:
        pass

    def _stop_impl(self) -> None:
        pass

    def render_content(self) -> None:
        st.markdown("---")
        st.info("系统概览现在只保留首页驾驶舱摘要。详细排障、系统工具、配置和后台服务，请转到对应专题页。")

        # 去重：本页只保留首页驾驶舱摘要；详细排障和工具入口转到专题页。
        sections = {
            "system_status": "📊 系统状态",
            "periodic_workbench": "🗂️ 周期工作台",
        }
        selected = st.radio(
            "系统概览分区",
            options=list(sections.keys()),
            format_func=lambda key: sections.get(str(key), str(key)),
            index=0,
            horizontal=True,
            key="system_overview_section",
            label_visibility="collapsed",
        )

        if selected == "periodic_workbench":
            self._render_periodic_workbench()
        else:
            self._render_system_status()

    def _render_system_status(self) -> None:
        render_system_status_intro_section(
            st=st,
            service_orchestrator=self.service_orchestrator,
            logger=logger,
            coerce_service_states_from_orchestration_status=_coerce_service_states_from_orchestration_status,
            load_latest_trader_rl_training_entries=_load_latest_trader_rl_training_entries,
            load_latest_rl_manual_compat_training_report=_load_latest_rl_manual_compat_training_report,
            build_rl_workspace_entry_summary=_build_rl_workspace_entry_summary,
            text_or_dash=_text_or_dash,
            status_text=_status_text,
        )

        st.divider()
        tp_eval = _try_read_json_dict(Path("runtime_data") / "trading_plan_offline_eval_last.json") or {}
        render_trading_plan_offline_eval_section(
            st=st,
            tp_eval=tp_eval,
            text_or_dash=_text_or_dash,
            status_text=_status_text,
            extract_team_seat_readout_from_offline_eval=_extract_team_seat_readout_from_offline_eval,
        )

        # Promotion evidence + paper lane auto actions (facts-only).
        review_memory = _load_review_memory_snapshot()
        strategy_quality = _load_strategy_quality_snapshot()
        rl_attribution = _load_rl_attribution_snapshot()
        cognitive = _build_cognitive_readout_summary(
            review_memory=review_memory,
            strategy_quality=strategy_quality,
            cloud_review=None,
            rl_attribution=rl_attribution,
        )
        render_cognitive_review_summary_section(
            st=st,
            review_memory=review_memory,
            strategy_quality=strategy_quality,
            rl_attribution=rl_attribution,
            cognitive=cognitive,
            build_cognitive_readout_display_blocks=_build_cognitive_readout_display_blocks,
            text_or_dash=_text_or_dash,
            status_text=_status_text,
        )

        # Promotion evidence + paper lane auto actions (facts-only).
        pe = _try_read_json_dict(Path("runtime_data") / "promotion_evidence_last.json") or {}
        pae = _try_read_json_dict(Path("runtime_data") / "paper_active" / "paper_auto_evolution_last.json") or {}
        prp = _try_read_json_dict(
            Path("runtime_data") / "paper_active" / "paper_risk_management_promotion_last.json"
        ) or {}
        render_promotion_and_paper_auto_section(
            st=st,
            promotion_evidence=pe,
            paper_auto_evolution=pae,
            paper_risk_promotion=prp,
            text_or_dash=_text_or_dash,
            status_text=_status_text,
        )

        st.divider()
        paper_last = _try_read_json_dict(Path("runtime_data") / "paper_trading_last.json") or {}
        render_paper_trading_summary_section(
            st=st,
            paper_last=paper_last,
            try_read_json_dict=_try_read_json_dict,
        )

        st.divider()
        tg = _try_read_json_dict(TRADE_GATE_OFFLINE_COMPARE_LAST) or {}
        report_id = (
            str(tg.get("run_id") or "").strip()
            or str(tg.get("generated_at") or "").strip()
            or "last"
        )
        item_id = f"trade_gate_offline_compare:{report_id}"
        render_trade_gate_offline_compare_section(
            st=st,
            trade_gate_compare=tg,
            source_path_text=TRADE_GATE_OFFLINE_COMPARE_LAST.as_posix(),
            acked=bool(is_acknowledged(item_id=item_id)),
            item_id=item_id,
            text_or_dash=_text_or_dash,
            status_text=_status_text,
        )

        pe_path = Path("runtime_data") / "promotion_evidence_last.json"
        pe = _try_read_json_dict(pe_path) or {}
        report_id2 = (
            str(pe.get("run_id") or "").strip()
            or str(pe.get("generated_at") or "").strip()
            or "last"
        )
        item_id2 = f"promotion_evidence:{report_id2}"
        render_promotion_evidence_summary_section(
            st=st,
            promotion_evidence=pe,
            source_path_text=pe_path.as_posix(),
            acked=bool(is_acknowledged(item_id=item_id2)),
            item_id=item_id2,
            text_or_dash=_text_or_dash,
            status_text=_status_text,
            humanize_rejection_reason_category=humanize_rejection_reason_category,
            describe_execution_sanity_scope_caption=describe_execution_sanity_scope_caption,
        )

        cov_path = Path("runtime_data") / "local_data_coverage_last.json"
        cov = _try_read_json_dict(cov_path) or {}
        prog_path = Path("runtime_data") / "weekly_evidence_progress_last.json"
        prog = _try_read_json_dict(prog_path) or {}
        wgr_path = Path("runtime_data") / "weekly_governance_review_last.json"
        wgr = _try_read_json_dict(wgr_path) or {}
        render_evidence_progress_and_governance_section(
            st=st,
            local_data_coverage=cov,
            local_data_coverage_path_text=cov_path.as_posix(),
            weekly_evidence_progress=prog,
            weekly_evidence_progress_path_text=prog_path.as_posix(),
            weekly_governance_review=wgr,
            weekly_governance_review_path_text=wgr_path.as_posix(),
            text_or_dash=_text_or_dash,
            status_text=_status_text,
            format_metric_float=_format_metric_float,
        )

        scan_path = Path("runtime_data") / "invisible_mainline_scan_last.json"
        scan = _try_read_json_dict(scan_path) or {}
        audit_path = Path("runtime_data") / "import_surface_audit_last.json"
        audit = _try_read_json_dict(audit_path) or {}
        render_governance_scan_cards_section(
            st=st,
            invisible_mainline_scan=scan,
            invisible_mainline_scan_path_text=scan_path.as_posix(),
            import_surface_audit=audit,
            import_surface_audit_path_text=audit_path.as_posix(),
            status_text=_status_text,
        )

        services = get_background_services_status()
        all_status: object | None = None
        if self.service_orchestrator is not None:
            try:
                all_status = self.service_orchestrator.get_orchestration_status()
            except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
                logger.error("获取编排状态失败: %s", e)
                all_status = None
        service_states = _coerce_service_states_from_orchestration_status(all_status)
        render_background_service_status_section(
            st=st,
            services=services,
            service_states=service_states,
            all_status=all_status,
            humanize_service_dataframe=_humanize_service_dataframe,
            service_state_to_cn=_service_state_to_cn,
            service_overview_column_labels=_SERVICE_OVERVIEW_COLUMN_LABELS,
        )

    def _render_scheduled_tasks(self) -> None:
        st.subheader("⏰ 定时任务")
        st.caption('说明：此处展示"配置事实（cron）"与"落盘历史（json）"；不伪造调度器运行状态。')
        st.caption(
            "补充说明：没出现在这里，不代表系统完全没有这类能力；只代表它不是当前默认周期任务。"
            "像 `fundamental_analysis` 这类历史退役任务，现在只保留退役留痕，不属于默认日常主链。"
        )

        schedule = get_data_update_schedule_config()
        if schedule:
            df = pd.DataFrame([{"task": k, "cron": v} for k, v in schedule.items()])
            st.dataframe(df.rename(columns=_SCHEDULE_CONFIG_COLUMN_LABELS), use_container_width=True, hide_index=True)
        else:
            st.info("暂无 cron 配置（DataUpdateScheduler defaults 不可用或为空）。")

        st.divider()
        st.subheader("🧾 最近任务历史（落盘）")
        history = get_data_update_history_entries(limit=30)
        if history:
            dfh = pd.DataFrame(history)
            show_cols = [c for c in ["_file", "task_type", "status", "created_at", "started_at", "completed_at", "error", "error_message"] if c in dfh.columns]
            view = _humanize_task_history_dataframe(dfh[show_cols]).rename(columns=_TASK_HISTORY_COLUMN_LABELS)
            st.dataframe(view, use_container_width=True, hide_index=True)
        else:
            st.info("暂无任务历史文件。")

    def _render_periodic_workbench(self) -> None:
        render_periodic_workbench_section(
            st=st,
            get_data_update_schedule_config=get_data_update_schedule_config,
            get_data_update_history_entries=get_data_update_history_entries,
            build_periodic_workbench_rows=_build_periodic_workbench_rows,
            build_periodic_non_training_workbench_rows=_build_periodic_non_training_workbench_rows,
            load_active_training_tasks=_load_active_training_tasks,
            normalize_utc_text=_normalize_utc_text,
            format_progress_pct=_format_progress_pct,
            format_eta_compact=_format_eta_compact,
            summarize_active_training_profile=_summarize_active_training_profile,
            canonical_training_job_key=_canonical_training_job_key,
            status_text=_status_text,
            humanize_periodic_workbench_dataframe=_humanize_periodic_workbench_dataframe,
        )

    def _render_service_management(self) -> None:
        st.subheader("🔧 服务管理")
        st.info('该页为概览视图；更完整的操作请使用"后台服务"页面。')

        services = get_background_services_status()
        if not services:
            st.info("暂无后台服务状态。")
            return
        df = pd.DataFrame(services)
        view = _humanize_service_dataframe(df).rename(columns=_SERVICE_MANAGEMENT_COLUMN_LABELS)
        st.dataframe(view, use_container_width=True, hide_index=True)

    def _render_system_config(self) -> None:
        st.subheader("⚙️ 系统配置（只读）")
        st.caption("说明：UI 不写配置；关键配置以 SSOT 模块与运行环境为准。")

        # SSOT 解析（只展示可公开的关键字段；不展示密码等敏感信息）
        try:
            if mongo_settings is None or path_settings is None or redis_settings is None:
                raise ImportError("zinfra.config unavailable")

            data_dir = path_settings.resolve_data_dir()
            mongo_uri = mongo_settings.resolve_mongo_uri()
            redis_host = redis_settings.resolve_redis_host()
            redis_port = redis_settings.resolve_redis_port()
            redis_db = redis_settings.resolve_redis_db()

            st.markdown(
                """
+- Mongo：`zinfra.config.mongo_settings`
+- Redis：`zinfra.config.redis_settings`
+- 路径（data_dir 等）：`zinfra.config.path_settings`
+- 组合根（DI 装配）：`bootstrap_app_services.py`
+"""
            )

            st.table(
                pd.DataFrame(
                    [
                        {"key": "data_dir", "value": data_dir},
                        {"key": "mongo_uri", "value": _redact_uri(mongo_uri)},
                        {"key": "redis_host", "value": redis_host},
                        {"key": "redis_port", "value": redis_port},
                        {"key": "redis_db", "value": redis_db},
                    ]
                )
            )
        except (ImportError, OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            st.warning(f"SSOT 配置读取失败：{e!s}")

        st.divider()
        st.subheader("🔎 版本信息")
        git = get_git_info()
        runtime = get_runtime_info()
        if not isinstance(git, dict):
            git = {}
        if not isinstance(runtime, dict):
            runtime = {}
        st.table(
            pd.DataFrame(
                [
                    {"项目": "Git 引用", "值": git.get("ref")},
                    {"项目": "Git 提交", "值": git.get("commit")},
                    {"项目": "Python", "值": runtime.get("python_version")},
                    {"项目": "平台", "值": runtime.get("platform")},
                    {"项目": "进程ID", "值": runtime.get("pid")},
                ]
            )
        )


def _is_healthy(raw_status: object) -> bool:
    if isinstance(raw_status, bool):
        return raw_status
    if isinstance(raw_status, dict):
        if "healthy" in raw_status:
            return bool(raw_status.get("healthy", False))
        # Backward/alternate shapes: treat a service_state/status field as health evidence.
        for k in ("service_state", "state", "status"):
            v = raw_status.get(k)
            if isinstance(v, str) and v.strip().lower() == "running":
                return True
    return False


def _render_module_status(module_name: str, status_info: object) -> None:
    with st.expander(f"📦 {module_name}", expanded=False):
        healthy = _is_healthy(status_info)
        status_icon = "✅" if healthy else "❌"
        st.write(f"**状态：** {status_icon} {'健康' if healthy else '异常'}")

        if isinstance(status_info, dict) and "error" in status_info:
            st.error(f"**错误：** {status_info['error']}")

        last_update = "未知"
        if isinstance(status_info, dict):
            last_update = str(status_info.get("last_update", "未知"))
        st.write(f"**最后更新：** {last_update}")

        if isinstance(status_info, dict):
            for key, value in status_info.items():
                if key not in ["healthy", "error", "last_update"]:
                    st.write(f"**{key}：** {value}")


def _coerce_service_states_from_orchestration_status(all_status: object | None) -> dict[str, str]:
    """Extract service_states mapping from ServiceOrchestrator.get_orchestration_status() output."""
    if not isinstance(all_status, dict) or not all_status:
        return {}
    # If orchestrator is not running, treat service_states as not enabled (avoid misleading 1/9).
    if "orchestrator_running" in all_status and not bool(all_status.get("orchestrator_running")):
        return {}
    raw = all_status.get("service_states")
    if not isinstance(raw, dict) or not raw:
        return {}
    out: dict[str, str] = {}
    for k, v in raw.items():
        name = str(k or "").strip()
        if not name:
            continue
        state = str(v or "").strip().lower() or "unknown"
        out[name] = state
    return out


def _render_metrics_grid(metrics_data: list[dict[str, Any]], *, num_columns: int) -> None:
    cols = st.columns(num_columns)
    for i, metric in enumerate(metrics_data):
        with cols[i % num_columns]:
            delta = metric.get("delta")
            st.metric(
                label=str(metric.get("label", "")),
                value=str(metric.get("value", "")),
                delta=str(delta) if delta not in (None, "") else None,
                help=str(metric.get("help", "")),
            )


def _redact_uri(uri: str) -> str:
    # 仅做轻量脱敏：如果 uri 包含用户名/密码形式 user:pass@ 则掩码 pass
    if "@" not in uri or "://" not in uri:
        return uri
    try:
        scheme, rest = uri.split("://", 1)
        if "@" not in rest or ":" not in rest.split("@", 1)[0]:
            return uri
        userinfo, hostpart = rest.split("@", 1)
        user, _pwd = userinfo.split(":", 1)
        return f"{scheme}://{user}:***@{hostpart}"
    except (ValueError, TypeError):
        return uri


def render_system_overview() -> None:
    page = SystemOverviewPage()
    page.render()


__all__ = ["SystemOverviewPage", "render_system_overview"]
