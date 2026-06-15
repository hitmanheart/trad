"""\
文件路径：zui/pages/system_overview_page.py
文件名：system_overview_page.py
主要功能/职责：系统概览页（只展示可追溯的真实运行时信息与落盘事实；缺失则空态；禁止演示/模拟/硬编码指标）。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pandas as pd
import streamlit as st

from share.contracts.model_version_contracts import get_rl_observation_schema_lifecycle
from zinfra.logging import get_logger
from zservices.preflight.cloud_review_payload_service import describe_cloud_review_scene
from zservices.trading.promotion_evidence_service import describe_execution_sanity_scope_caption, humanize_rejection_reason_category
from zui.base import ZBasePage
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


def _yes_no_text(value: object) -> str:
    if isinstance(value, bool):
        return "是" if value else "否"
    text = str(value or "").strip().lower()
    if text in {"true", "1", "yes", "y"}:
        return "是"
    if text in {"false", "0", "no", "n"}:
        return "否"
    return _text_or_dash(value)


def _humanize_service_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    view = df.copy()
    if "status" in view.columns:
        view["status"] = view["status"].apply(_status_text)
    if "状态(中文)" in view.columns:
        view["状态(中文)"] = view["状态(中文)"].apply(_text_or_dash)
    if "auto_start" in view.columns:
        view["auto_start"] = view["auto_start"].apply(_yes_no_text)
    for col in ["error_message", "restart_policy", "service_type", "last_start_time", "last_stop_time", "display_name", "service_id"]:
        if col in view.columns:
            view[col] = view[col].apply(_text_or_dash)
    return view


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
    try:
        from zservices.preflight.redis_readout_cache_service import (
            CONTEXT_HUB_INDEX_READOUT_KEY,
            readout_cache_get_json,
            readout_cache_set_json,
        )
    except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError):
        CONTEXT_HUB_INDEX_READOUT_KEY = ""
        readout_cache_get_json = None
        readout_cache_set_json = None

    if readout_cache_get_json is not None:
        cached = readout_cache_get_json(CONTEXT_HUB_INDEX_READOUT_KEY)
        if isinstance(cached, dict):
            return cached

    try:
        from zservices.preflight.context_hub_mongo_index_service import (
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
            if readout_cache_set_json is not None:
                readout_cache_set_json(CONTEXT_HUB_INDEX_READOUT_KEY, payload)
            return payload
    except (ImportError, OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
        pass

    try:
        from zservices.preflight.context_hub_manifest_service import generate_context_hub_manifest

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
        if readout_cache_set_json is not None:
            readout_cache_set_json(CONTEXT_HUB_INDEX_READOUT_KEY, payload)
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
    try:
        from zservices.preflight.redis_readout_cache_service import (
            TRAD_DATA_ASSET_INDEX_READOUT_KEY,
            readout_cache_get_json,
            readout_cache_set_json,
        )
    except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError):
        TRAD_DATA_ASSET_INDEX_READOUT_KEY = ""
        readout_cache_get_json = None
        readout_cache_set_json = None

    if readout_cache_get_json is not None:
        cached = readout_cache_get_json(TRAD_DATA_ASSET_INDEX_READOUT_KEY)
        if isinstance(cached, dict):
            return cached

    try:
        from zservices.data.trad_data_asset_index_service import (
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
            if readout_cache_set_json is not None:
                readout_cache_set_json(TRAD_DATA_ASSET_INDEX_READOUT_KEY, payload)
            return payload
    except (ImportError, OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
        pass

    try:
        from zservices.data.trad_data_asset_index_service import build_trad_data_asset_documents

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
        if readout_cache_set_json is not None:
            readout_cache_set_json(TRAD_DATA_ASSET_INDEX_READOUT_KEY, payload)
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


def _load_latest_rl_high_budget_training_report() -> dict[str, Any] | None:
    """兼容层：优先正式 batch last；若不存在则回退旧 manual-compat 报告。"""
    batch_path = Path("runtime_data") / "tmp" / "rl_training_batch_last.json"
    obj = _try_read_json_dict(batch_path)
    if isinstance(obj, dict):
        obj = dict(obj)
        obj["_report_path"] = str(batch_path.as_posix())
        return obj

    latest_path = Path("runtime_data") / "tmp" / "rl_high_budget_training_last.json"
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
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def _load_latest_rl_high_budget_training_progress() -> dict[str, Any] | None:
    """兼容层：旧 manual-compat progress 仍可读，供迁移期工作台展示。"""
    path = Path("runtime_data") / "tmp" / "rl_high_budget_training_progress_last.json"
    obj = _try_read_json_dict(path)
    if isinstance(obj, dict):
        obj["_progress_path"] = str(path.as_posix())
    return obj if isinstance(obj, dict) else None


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


def _build_cognitive_readout_summary(
    *,
    review_memory: dict[str, Any] | None,
    strategy_quality: dict[str, Any] | None,
    cloud_review: dict[str, Any] | None = None,
    rl_attribution: dict[str, Any] | None = None,
) -> dict[str, Any]:
    warnings = (
        list(review_memory.get("active_experience_warnings") or [])[:3]
        if isinstance(review_memory, dict)
        else []
    )
    quality_summary = (
        strategy_quality.get("summary")
        if isinstance(strategy_quality, dict) and isinstance(strategy_quality.get("summary"), dict)
        else {}
    )
    memory_summary = (
        review_memory.get("summary")
        if isinstance(review_memory, dict) and isinstance(review_memory.get("summary"), dict)
        else {}
    )
    primary_cause = (
        cloud_review.get("primary_cause")
        if isinstance(cloud_review, dict) and isinstance(cloud_review.get("primary_cause"), dict)
        else {}
    )
    rl_global_summary = (
        rl_attribution.get("global_summary")
        if isinstance(rl_attribution, dict) and isinstance(rl_attribution.get("global_summary"), dict)
        else {}
    )
    return {
        "warning_count": int(len(warnings)),
        "warnings": warnings,
        "case_count": int(quality_summary.get("case_count") or 0),
        "issue_type_count": int(quality_summary.get("issue_type_count") or 0),
        "primary_focus_code": str(quality_summary.get("primary_focus_code") or ""),
        "primary_focus_summary": str(quality_summary.get("primary_focus_summary") or ""),
        "source_lane_priority_order": (
            list(memory_summary.get("source_lane_priority_order") or [])
            if isinstance(memory_summary.get("source_lane_priority_order"), list)
            else list(quality_summary.get("source_lane_priority_order") or [])
        ),
        "cloud_guard_grade": str(cloud_review.get("guard_grade") or "") if isinstance(cloud_review, dict) else "",
        "cloud_review_scene": str(cloud_review.get("review_scene") or "") if isinstance(cloud_review, dict) else "",
        "cloud_evidence_level": str(cloud_review.get("evidence_level") or "") if isinstance(cloud_review, dict) else "",
        "cloud_window_end": str(cloud_review.get("window_end") or "") if isinstance(cloud_review, dict) else "",
        "cloud_primary_cause_code": str(primary_cause.get("code") or ""),
        "cloud_primary_cause_summary": str(primary_cause.get("summary") or ""),
        "cloud_attribution_breakdown": (
            list(cloud_review.get("attribution_breakdown") or [])[:3]
            if isinstance(cloud_review, dict) and isinstance(cloud_review.get("attribution_breakdown"), list)
            else []
        ),
        "cloud_recommendations": (
            [str(x) for x in (cloud_review.get("recommendations") or []) if str(x)][:3]
            if isinstance(cloud_review, dict)
            else []
        ),
        "rl_attribution_status": str(rl_attribution.get("status") or "") if isinstance(rl_attribution, dict) else "",
        "rl_attribution_headline": str(rl_global_summary.get("headline") or ""),
        "rl_attribution_claim_boundary": str(rl_global_summary.get("claim_boundary") or ""),
        "rl_attribution_next_focus": str(rl_global_summary.get("next_focus") or ""),
        "rl_attribution_root_cause_priority": (
            [item for item in list(rl_attribution.get("root_cause_priority") or [])[:3] if isinstance(item, dict)]
            if isinstance(rl_attribution, dict)
            else []
        ),
        "rl_attribution_by_trader": (
            rl_attribution.get("by_trader")
            if isinstance(rl_attribution, dict) and isinstance(rl_attribution.get("by_trader"), dict)
            else {}
        ),
        "review_memory_path": str(review_memory.get("_snapshot_path") or "") if isinstance(review_memory, dict) else "",
        "strategy_quality_path": str(strategy_quality.get("_snapshot_path") or "") if isinstance(strategy_quality, dict) else "",
        "cloud_review_path": str(cloud_review.get("_snapshot_path") or "") if isinstance(cloud_review, dict) else "",
        "rl_attribution_path": str(rl_attribution.get("_snapshot_path") or "") if isinstance(rl_attribution, dict) else "",
    }


def _format_cognitive_warning_line(item: dict[str, Any]) -> str:
    source_lane = str(item.get("source_lane") or "unknown")
    research_candidate = bool(item.get("research_candidate"))
    return (
        f"  - {str(item.get('summary') or '暂无摘要')}｜范围={str(item.get('scope') or 'scope=unknown')}"
        f"｜来源={_humanize_cognitive_source_lane(source_lane)}｜性质={'研究候选' if research_candidate else '正式优先'}｜命中={int(item.get('hit_count') or 0)}"
        + (f"｜最近={str(item.get('last_hit_date') or '')}" if str(item.get('last_hit_date') or '').strip() else "")
    )


def _humanize_cognitive_source_lane(source_lane: str) -> str:
    lane = str(source_lane or "").strip().lower()
    if lane == "real":
        return "正式真实(real)"
    if lane == "paper":
        return "纸面验证(paper)"
    if lane == "backfill":
        return "历史回放(backfill)"
    if lane == "replay":
        return "历史回放(replay)"
    return f"未知({lane or 'unknown'})"


def _humanize_cloud_review_scene(scene: str) -> str:
    mapping = {
        "governance_case": "治理案卷复盘",
        "live_plan_case": "正式计划/执行案卷",
        "training_post_eval": "训练后复盘",
        "paper_trading_window": "纸面交易窗口复盘",
        "live_trading_window": "真实交易窗口复盘",
    }
    return mapping.get(str(scene or ""), str(scene or "unknown"))


def _describe_cloud_review_scene(scene: str) -> str:
    return str(describe_cloud_review_scene(scene) or "").strip()


def _build_cognitive_lane_priority_line(priority_order: list[str]) -> str:
    normalized = [str(item or "").strip().lower() for item in priority_order if str(item or "").strip()]
    if not normalized:
        return ""
    return "- 经验优先级：正式真实(real) > 纸面验证(paper) > 历史回放(backfill/replay，研究候选)"


def _humanize_rl_root_cause_code(code: str) -> str:
    mapping = {
        "selection_quality_weak": "上游选股质量偏弱",
        "execution_constraint_drag": "执行/现金约束拖累",
        "governance_or_risk_drag": "治理/风控门禁拖累",
        "market_regime_mismatch": "市场环境失配",
        "evidence_still_incomplete": "证据仍不完整",
    }
    return mapping.get(str(code or ""), str(code or "unknown"))


def _build_rl_attribution_trader_lines(
    *,
    priority_items: list[dict[str, Any]],
    by_trader: dict[str, Any],
) -> list[str]:
    ordered: list[str] = []
    for item in priority_items[:2]:
        refs = item.get("evidence_refs") if isinstance(item.get("evidence_refs"), list) else []
        for ref in refs:
            trader_type = str(ref).split(".")[-1].strip().lower()
            if trader_type and trader_type in by_trader and trader_type not in ordered:
                ordered.append(trader_type)
            if len(ordered) >= 2:
                break
        if len(ordered) >= 2:
            break
    if not ordered:
        ordered = [str(x) for x in list(by_trader.keys())[:2] if str(x).strip()]

    lines: list[str] = []
    for trader_type in ordered[:2]:
        row = by_trader.get(trader_type) if isinstance(by_trader.get(trader_type), dict) else {}
        if not row:
            continue
        root_cause_code = str(row.get("root_cause_code") or "")
        next_focus = str(row.get("recommended_next_focus") or "").strip()
        label = _humanize_rl_root_cause_code(root_cause_code)
        line = f"  - {trader_type}：{label}"
        if next_focus:
            line += f"｜下一步={next_focus}"
        lines.append(line)
    return lines


def _build_cognitive_readout_display_blocks(cognitive: dict[str, Any]) -> dict[str, Any]:
    primary_focus_summary = str(cognitive.get("primary_focus_summary") or "").strip()
    cloud_primary_cause_summary = str(cognitive.get("cloud_primary_cause_summary") or "").strip()
    cloud_scene = str(cognitive.get("cloud_review_scene") or "").strip()
    cloud_scene_desc = _describe_cloud_review_scene(cloud_scene)
    cloud_evidence = str(cognitive.get("cloud_evidence_level") or "").strip()
    cloud_window_end = str(cognitive.get("cloud_window_end") or "").strip()
    warnings = cognitive.get("warnings") if isinstance(cognitive.get("warnings"), list) else []
    cloud_recommendations = cognitive.get("cloud_recommendations") if isinstance(cognitive.get("cloud_recommendations"), list) else []
    cloud_attribution_breakdown = (
        cognitive.get("cloud_attribution_breakdown")
        if isinstance(cognitive.get("cloud_attribution_breakdown"), list)
        else []
    )
    rl_headline = str(cognitive.get("rl_attribution_headline") or "").strip()
    rl_claim_boundary = str(cognitive.get("rl_attribution_claim_boundary") or "").strip()
    rl_next_focus = str(cognitive.get("rl_attribution_next_focus") or "").strip()
    rl_root_cause_priority = (
        cognitive.get("rl_attribution_root_cause_priority")
        if isinstance(cognitive.get("rl_attribution_root_cause_priority"), list)
        else []
    )
    rl_by_trader = (
        cognitive.get("rl_attribution_by_trader")
        if isinstance(cognitive.get("rl_attribution_by_trader"), dict)
        else {}
    )
    rl_priority_lines = []
    for item in rl_root_cause_priority[:3]:
        if not isinstance(item, dict):
            continue
        summary = str(item.get("summary") or "").strip()
        code = str(item.get("code") or "").strip()
        weight = item.get("weight")
        weight_label = f"{float(weight) * 100:.0f}%" if isinstance(weight, (int, float)) else "-"
        humanized = _humanize_rl_root_cause_code(code)
        if summary or humanized:
            rl_priority_lines.append(f"  - {humanized}｜权重={weight_label}｜{summary or code}")
    rl_trader_lines = _build_rl_attribution_trader_lines(
        priority_items=[item for item in rl_root_cause_priority if isinstance(item, dict)],
        by_trader=rl_by_trader,
    )

    blocks: dict[str, Any] = {
        "lane_priority_line": _build_cognitive_lane_priority_line(
            cognitive.get("source_lane_priority_order")
            if isinstance(cognitive.get("source_lane_priority_order"), list)
            else []
        ),
        "primary_focus_line": f"- 当前最该优先修： {primary_focus_summary}" if primary_focus_summary else "",
        "cloud_scene_line": (
            "- 云端归因场景："
            + "；".join(
                [
                    f"scene={_humanize_cloud_review_scene(cloud_scene)}" if cloud_scene else "",
                    f"evidence={cloud_evidence}" if cloud_evidence else "",
                    f"window_end={cloud_window_end}" if cloud_window_end else "",
                ]
            ).strip("；")
            if cloud_scene or cloud_evidence or cloud_window_end
            else ""
        ),
        "cloud_scene_desc_line": f"- 场景说明：{cloud_scene_desc}" if cloud_scene_desc else "",
        "cloud_primary_cause_line": f"- 云端主因判断： {cloud_primary_cause_summary}" if cloud_primary_cause_summary else "",
        "cloud_attribution_header": "- 云端关键归因："
        if any(isinstance(item, dict) for item in cloud_attribution_breakdown[:3])
        else "",
        "cloud_attribution_lines": [
            f"  - {str(item.get('summary') or item.get('code') or '')}｜weight={str(item.get('weight') or '-')}"
            for item in cloud_attribution_breakdown[:3]
            if isinstance(item, dict) and str(item.get("summary") or item.get("code") or "").strip()
        ],
        "warning_header": "- 开盘前经验提醒：" if warnings else "",
        "warning_lines": [
            _format_cognitive_warning_line(item)
            for item in warnings[:3]
            if isinstance(item, dict)
        ],
        "cloud_recommendation_header": "- 云端建议（只读）："
        if any(str(item).strip() for item in cloud_recommendations[:3])
        else "",
        "cloud_recommendation_lines": [
            f"  - {str(item)}"
            for item in cloud_recommendations[:3]
            if str(item).strip()
        ],
        "rl_attribution_header": "- RL 归因摘要（只读）："
        if rl_headline or rl_claim_boundary or rl_next_focus or rl_priority_lines or rl_trader_lines
        else "",
        "rl_attribution_headline_line": f"  - 当前判断：{rl_headline}" if rl_headline else "",
        "rl_attribution_claim_boundary_line": f"  - 结论边界：{rl_claim_boundary}" if rl_claim_boundary else "",
        "rl_attribution_next_focus_line": f"  - 下一步：{rl_next_focus}" if rl_next_focus else "",
        "rl_attribution_priority_header": "- RL 根因优先级：" if rl_priority_lines else "",
        "rl_attribution_priority_lines": rl_priority_lines,
        "rl_attribution_trader_header": "- RL 按 Trader 提示：" if rl_trader_lines else "",
        "rl_attribution_trader_lines": rl_trader_lines,
        "source_caption": "",
    }

    path_bits = []
    if str(cognitive.get("review_memory_path") or "").strip():
        path_bits.append(f"memory=`{str(cognitive.get('review_memory_path') or '')}`")
    if str(cognitive.get("strategy_quality_path") or "").strip():
        path_bits.append(f"quality=`{str(cognitive.get('strategy_quality_path') or '')}`")
    if str(cognitive.get("cloud_review_path") or "").strip():
        path_bits.append(f"cloud=`{str(cognitive.get('cloud_review_path') or '')}`")
    if str(cognitive.get("rl_attribution_path") or "").strip():
        path_bits.append(f"rl=`{str(cognitive.get('rl_attribution_path') or '')}`")
    if path_bits:
        blocks["source_caption"] = "来源：" + "；".join(path_bits)

    return blocks


def _build_rl_workspace_entry_summary(
    *,
    rl_latest: dict[str, dict[str, Any]],
    rl_high_budget_last: dict[str, Any] | None,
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
    manual_training = rl_high_budget_last if isinstance(rl_high_budget_last, dict) else {}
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
        "manual_training_status": str(manual_training.get("status") or "missing"),
        "promoted_count": int(len(promoted)),
        "promoted_traders": promoted,
        "manual_training_report_path": str(
            manual_training.get("_report_path") or "runtime_data/tmp/rl_high_budget_training_last.json"
        ),
        "report_path": str(
            manual_training.get("_report_path") or "runtime_data/tmp/rl_high_budget_training_last.json"
        ),
    }


def _extract_market_env_pointer_trade_date_max(pointer: dict[str, Any]) -> str:
    files_by_index_symbol = (
        pointer.get("files_by_index_symbol")
        if isinstance(pointer.get("files_by_index_symbol"), dict)
        else {}
    )
    values = [
        str((node or {}).get("trade_date_max") or "").strip()
        for node in files_by_index_symbol.values()
        if isinstance(node, dict)
    ]
    values = [value for value in values if value]
    return max(values) if values else "-"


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


def _estimate_started_at_from_finish(*, finished_at_utc: object, wall_seconds: object) -> str:
    raw_finished = str(finished_at_utc or "").strip()
    if not raw_finished:
        return "-"
    try:
        dt = datetime.fromisoformat(raw_finished.replace("Z", "+00:00"))
        seconds = float(wall_seconds or 0.0)
        return (dt - pd.Timedelta(seconds=max(seconds, 0.0))).isoformat().replace("+00:00", "Z")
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
    items = [node for node in latest_by_trader.values() if isinstance(node, dict)]
    if not items:
        return {
            "job_key": "rl_formal_training",
            "job_name_en": "RL Formal Training",
            "job_name_zh": "RL 常规训练",
            "business_meaning_zh": "按正式训练计划持续给 4 个 Trader 做日常补课，维持策略持续进化。",
            "frequency": "每日/按 schedule",
            "cron": "0 4 * * *",
            "last_started_at": "-",
            "last_finished_at": "-",
            "last_status": "N/A",
            "last_result_summary": "暂无训练历史",
            "progress_pct": "-",
            "eta": "-",
            "artifact_path": "runtime_data/training_history.json",
        }
    manifests = [_load_manifest_summary(item.get("manifest_path")) for item in items]
    created_times = [_normalize_utc_text(m.get("created_at_utc")) for m in manifests if isinstance(m, dict) and str(m.get("created_at_utc") or "").strip()]
    finished_times = [_normalize_utc_text(m.get("finished_at_utc")) for m in manifests if isinstance(m, dict) and str(m.get("finished_at_utc") or "").strip()]
    statuses = [str(item.get("status") or "") for item in items]
    as_of_dates = sorted({str(item.get("as_of_date") or "").strip() for item in items if str(item.get("as_of_date") or "").strip()})
    completed_count = sum(1 for s in statuses if s == "completed")
    return {
        "job_key": "rl_formal_training",
        "job_name_en": "RL Formal Training",
        "job_name_zh": "RL 常规训练",
        "business_meaning_zh": "按正式训练计划持续给 4 个 Trader 做日常补课，维持策略持续进化。",
        "frequency": "每日/按 schedule",
        "cron": "0 4 * * *",
        "last_started_at": min(created_times) if created_times else "-",
        "last_finished_at": max(finished_times) if finished_times else _normalize_utc_text(max((item.get("timestamp") for item in items), default="-")),
        "last_status": "completed" if completed_count == len(items) else "partial",
        "last_result_summary": f"最近批次 Trader 完成 {completed_count}/{len(items)}；as_of_date={as_of_dates[-1] if as_of_dates else '-'}",
        "progress_pct": "-",
        "eta": "-",
        "artifact_path": "runtime_data/training_history.json",
    }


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


def _extract_turnover_cost_ratio_from_report(node: dict[str, Any]) -> float | None:
    metrics = node.get("metrics") if isinstance(node.get("metrics"), dict) else {}
    return _coerce_float(metrics.get("turnover_cost_ratio"))


def _history_metadata(entry: dict[str, Any]) -> dict[str, Any]:
    return entry.get("metadata") if isinstance(entry.get("metadata"), dict) else {}


def _find_active_training_task(active_tasks: list[dict[str, Any]], *, job_key: str) -> dict[str, Any] | None:
    for node in active_tasks:
        if str(node.get("job_key") or "").strip() == str(job_key):
            return dict(node)
    return None


def _summarize_active_training_profile(task: dict[str, Any]) -> str:
    chunks: list[str] = []
    current_pass = task.get("current_pass_index")
    sequential_passes = task.get("sequential_passes")
    if current_pass is not None and sequential_passes is not None:
        chunks.append(f"pass={current_pass}/{sequential_passes}")
    requested_parallel = task.get("requested_max_parallel_traders")
    if requested_parallel is not None:
        chunks.append(f"并行={requested_parallel}")
    schema_version = str(task.get("observation_schema_version") or "").strip()
    if schema_version:
        chunks.append(f"schema={schema_version}")
    profile_by_trader = task.get("profile_by_trader") if isinstance(task.get("profile_by_trader"), dict) else {}
    if profile_by_trader:
        first_key = next(iter(profile_by_trader.keys()), "")
        first_profile = profile_by_trader.get(first_key) if isinstance(profile_by_trader.get(first_key), dict) else {}
        if first_key and first_profile:
            chunks.append(
                f"{first_key}:s1={first_profile.get('stage1_timesteps') or 0},s2={first_profile.get('stage2_timesteps') or 0}"
            )
    return "；".join(chunks) if chunks else "-"


def _build_active_training_summary(task: dict[str, Any], *, fallback: str) -> str:
    targets = ",".join(list(task.get("targets") or [])) or "-"
    active = ",".join(list(task.get("active_traders") or [])) or "-"
    last_event = str(task.get("last_event") or "running")
    return f"运行中：对象={targets}；当前活跃={active}；事件={last_event}；参数={_summarize_active_training_profile(task) or '-'}"


def _overlay_row_with_active_training_task(row: dict[str, Any], task: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(task, dict) or not task:
        return dict(row)
    out = dict(row)
    out["last_started_at"] = _normalize_utc_text(task.get("started_at_utc") or row.get("last_started_at"))
    out["last_finished_at"] = _normalize_utc_text(task.get("finished_at_utc") or row.get("last_finished_at"))
    out["last_status"] = str(task.get("status") or row.get("last_status") or "running")
    out["last_result_summary"] = _build_active_training_summary(task, fallback=str(row.get("last_result_summary") or ""))
    out["progress_pct"] = _format_progress_pct(task.get("progress_pct"))
    out["eta"] = _format_eta_compact(task.get("eta_seconds"))
    out["artifact_path"] = str(task.get("result_path") or row.get("artifact_path") or "-")
    out["current_targets"] = ",".join(list(task.get("targets") or [])) or "-"
    out["current_profile_summary"] = _summarize_active_training_profile(task)
    return out


def _match_periodic_history_entries(
    entries: list[dict[str, Any]],
    *,
    task_type: str,
    schedule_job_id: str | None = None,
    workflow_prefix: str | None = None,
    download_mode: str | None = None,
) -> list[dict[str, Any]]:
    matched: list[dict[str, Any]] = []
    for entry in entries:
        if str(entry.get("task_type") or "") != str(task_type):
            continue
        metadata = _history_metadata(entry)
        if schedule_job_id:
            entry_schedule_job_id = str(metadata.get("schedule_job_id") or "").strip()
            if entry_schedule_job_id and entry_schedule_job_id != str(schedule_job_id):
                continue
            if not entry_schedule_job_id and str(task_type) != str(schedule_job_id):
                continue
        if workflow_prefix and not str(metadata.get("workflow_id") or "").startswith(str(workflow_prefix)):
            continue
        if download_mode and str(metadata.get("download_mode") or "").strip() != str(download_mode):
            continue
        matched.append(entry)
    return matched


def _build_daily_workflow_summary(entry: dict[str, Any]) -> str:
    metadata = _history_metadata(entry)
    workflow_id = str(metadata.get("workflow_id") or "-")
    step_name = str(metadata.get("step_name") or entry.get("task_type") or "-")
    if str(entry.get("task_type") or "") == "stock_price":
        repair = metadata.get("required_open_day_snapshot_gap_repair") if isinstance(metadata.get("required_open_day_snapshot_gap_repair"), dict) else {}
        remain = repair.get("missing_required_total_after")
        data_collection = metadata.get("data_collection") if isinstance(metadata.get("data_collection"), dict) else {}
        index_text = _format_trad_data_asset_index_readout()
        if remain is not None:
            return f"workflow={workflow_id}；步骤={step_name}；缺口修复后剩余={remain}；trad_data_index={index_text}"
        return (
            f"workflow={workflow_id}；步骤={step_name}；"
            f"date={data_collection.get('date') or metadata.get('date') or '-'}；"
            f"success={data_collection.get('success') if 'success' in data_collection else '-'}；"
            f"trad_data_index={index_text}"
        )
    if str(entry.get("task_type") or "") == "d1d2_evidence_check":
        diag = metadata.get("d1d2_evidence_check") if isinstance(metadata.get("d1d2_evidence_check"), dict) else {}
        generated = diag.get("generated")
        if generated is not None:
            return f"workflow={workflow_id}；步骤={step_name}；证据报告生成={'是' if bool(generated) else '否'}"
    if str(entry.get("task_type") or "") == "stock_selection":
        refresh = metadata.get("style_fit_shadow_refresh") if isinstance(metadata.get("style_fit_shadow_refresh"), dict) else {}
        if refresh:
            fit_count = int(refresh.get("fit_trader_count") or 0)
            mismatch_count = int(refresh.get("mismatch_trader_count") or 0)
            return (
                f"workflow={workflow_id}；步骤={step_name}；"
                f"shadow={refresh.get('status') or '-'}；"
                f"fit={fit_count}；mismatch={mismatch_count}"
            )
    return f"workflow={workflow_id}；步骤={step_name}"


def _summarize_periodic_history_entry(entry: dict[str, Any]) -> str:
    task_type = str(entry.get("task_type") or "")
    metadata = _history_metadata(entry)
    if str(metadata.get("workflow_id") or "").startswith("daily_workflow_"):
        return _build_daily_workflow_summary(entry)
    if task_type == "stock_basic":
        refresh = metadata.get("stock_basic_refresh") if isinstance(metadata.get("stock_basic_refresh"), dict) else {}
        return f"records={refresh.get('record_count') or '-'}；文件={Path(str(refresh.get('relative_path') or '-')).name}"
    if task_type == "trading_calendar":
        refresh = metadata.get("trading_calendar_refresh") if isinstance(metadata.get("trading_calendar_refresh"), dict) else {}
        return f"version={refresh.get('version_date') or '-'}；rows={refresh.get('row_count') or '-'}"
    if task_type == "stock_price" and str(metadata.get("download_mode") or "") == "sector_snapshot":
        types = metadata.get("data_types") if isinstance(metadata.get("data_types"), list) else []
        return f"板块快照={','.join(str(x) for x in types) or '-'}"
    if task_type == "stock_behavior_weekly_prepare":
        prep = metadata.get("stock_behavior_weekly_prepare") if isinstance(metadata.get("stock_behavior_weekly_prepare"), dict) else {}
        return (
            f"latest_trade_date={prep.get('latest_trade_date') or '-'}；"
            f"窗口={prep.get('prepared_start_date') or '-'}~{prep.get('prepared_end_date') or '-'}；"
            f"补齐={prep.get('refreshed_days') or 0}；"
            f"剩余缺口={prep.get('missing_days') or 0}"
        )
    if task_type == "lgbm_weekly_training":
        train = metadata.get("lgbm_weekly_training") if isinstance(metadata.get("lgbm_weekly_training"), dict) else {}
        style_fit_maintenance = train.get("style_fit_shadow_maintenance") if isinstance(train.get("style_fit_shadow_maintenance"), dict) else {}
        style_fit_status = str(style_fit_maintenance.get("status") or "")
        style_fit_status_human = {
            "supervised_shadow_pending_refresh_wait_daily_stock_selection": "待正式日选刷新",
            "supervised_shadow_trained": "监督式影子已更新",
            "stale_previous_version_kept": "沿用上一版成功影子",
        }.get(style_fit_status, "")
        style_fit_part = (
            f"；style_fit={style_fit_status or '-'}"
            f"{f'（{style_fit_status_human}）' if style_fit_status_human else ''}"
            if style_fit_maintenance
            else ""
        )
        return (
            f"design={train.get('design_version') or '-'}；"
            f"feature={train.get('feature_set_version') or '-'}；"
            f"Trader={train.get('success_trader_count') or 0}/{train.get('trader_count') or 0}；"
            f"manifest={Path(str(train.get('manifest_path') or '-')).name}"
            f"{style_fit_part}"
        )
    if task_type == "candidate_generation_governance":
        governance = (
            metadata.get("candidate_generation_governance")
            if isinstance(metadata.get("candidate_generation_governance"), dict)
            else {}
        )
        decision = governance.get("decision") if isinstance(governance.get("decision"), dict) else {}
        if governance:
            return (
                f"env={governance.get('env_tag') or '-'}；"
                f"dry_run={governance.get('dry_run') if 'dry_run' in governance else '-'}；"
                f"action={decision.get('action') or '-'}；"
                f"reason={decision.get('reason') or '-'}"
            )
    if task_type == "trade_gate_offline_compare":
        compare = (
            metadata.get("trade_gate_offline_compare")
            if isinstance(metadata.get("trade_gate_offline_compare"), dict)
            else {}
        )
        if compare:
            return (
                f"window={compare.get('window_mode') or '-'}"
                f"/{compare.get('window_days') or '-'}d；"
                f"recommendation={compare.get('recommendation') or '-'}；"
                f"summary={compare.get('summary') or '-'}"
            )
    if task_type == "trading_plan_offline_eval":
        schedule_job_id = str(metadata.get("schedule_job_id") or "").strip()
        refresh = (
            metadata.get("fix_jiaqiang_downstream_evidence_refresh")
            if isinstance(metadata.get("fix_jiaqiang_downstream_evidence_refresh"), dict)
            else {}
        )
        refresh_items = refresh.get("items") if isinstance(refresh.get("items"), dict) else {}

        def _refresh_status(item_key: str) -> str:
            node = refresh_items.get(item_key) if isinstance(refresh_items.get(item_key), dict) else {}
            status = str(node.get("status") or "").strip()
            if status:
                return status
            if node.get("generated") is True:
                return "ok"
            if str(node.get("error") or "").strip():
                return "error"
            return "-"

        if refresh_items:
            parts = [
                f"schedule_job_id={schedule_job_id or task_type}",
                f"task_id={entry.get('task_id') or '-'}",
                (
                    "证据刷新="
                    f"profit:{_refresh_status('profit_path_diagnostics')}/"
                    f"rootcause:{_refresh_status('fix_jiaqiang_stage1_rootcause')}/"
                    f"context:{_refresh_status('context_hub_manifest')}"
                ),
                f"context_mongo={_format_context_hub_index_readout()}",
            ]
            rootcause = (
                refresh_items.get("fix_jiaqiang_stage1_rootcause")
                if isinstance(refresh_items.get("fix_jiaqiang_stage1_rootcause"), dict)
                else {}
            )
            split_decision = str(rootcause.get("stage2_split_decision") or "").strip()
            readiness = str(rootcause.get("trader_style_divergence_readiness") or "").strip()
            if split_decision:
                parts.append(f"split={split_decision}")
            if readiness:
                parts.append(f"homogeneity={readiness}")
            return "；".join(parts)
    schedule_job_id = str(metadata.get("schedule_job_id") or "").strip()
    if task_type == "stock_price":
        data_collection = metadata.get("data_collection") if isinstance(metadata.get("data_collection"), dict) else {}
        parts = [
            f"schedule_job_id={schedule_job_id or task_type}",
            f"task_id={entry.get('task_id') or '-'}",
            f"date={data_collection.get('date') or metadata.get('date') or '-'}",
            f"success={data_collection.get('success') if 'success' in data_collection else '-'}",
            f"trad_data_index={_format_trad_data_asset_index_readout()}",
        ]
        return "；".join(parts)
    if schedule_job_id:
        return f"schedule_job_id={schedule_job_id}；task_id={entry.get('task_id') or '-'}"
    return f"task_id={entry.get('task_id') or '-'}；history={entry.get('_file') or '-'}"


def _build_periodic_non_training_workbench_rows(*, schedule: dict[str, str], history_entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    job_specs = [
        {
            "job_key": "daily_data_collection",
            "job_name_en": "Daily Data Collection",
            "job_name_zh": "每日数据采集",
            "business_meaning_zh": "先把当日行情和关键缺口补齐，后面的选股、计划、训练才不会用旧数据做判断。",
            "frequency": "每个交易日",
            "cron_key": "daily_workflow",
            "match": {"task_type": "stock_price", "workflow_prefix": "daily_workflow_", "download_mode": "daily"},
        },
        {
            "job_key": "daily_stock_pool_update",
            "job_name_en": "Daily Stock Pool Update",
            "job_name_zh": "每日股票池更新",
            "business_meaning_zh": "先把可交易候选池更新好，Trader 和后续风格分工才有正确教材。",
            "frequency": "每个交易日",
            "cron_key": "daily_workflow",
            "match": {"task_type": "stock_pool_update", "workflow_prefix": "daily_workflow_"},
        },
        {
            "job_key": "daily_stock_selection",
            "job_name_en": "Daily Stock Selection",
            "job_name_zh": "每日选股",
            "business_meaning_zh": "给不同 Trader 推送更贴风格的候选池，直接影响后续命中率和效率。",
            "frequency": "每个交易日",
            "cron_key": "daily_workflow",
            "match": {"task_type": "stock_selection", "workflow_prefix": "daily_workflow_"},
        },
        {
            "job_key": "daily_trader_plan_export",
            "job_name_en": "Daily Trader Plan Export",
            "job_name_zh": "每日交易计划生成",
            "business_meaning_zh": "把当日多 Trader 的计划落盘，供人审阅、回放和后续执行链消费。",
            "frequency": "每个交易日",
            "cron_key": "daily_workflow",
            "match": {"task_type": "trader_plan_export", "workflow_prefix": "daily_workflow_"},
        },
        {
            "job_key": "daily_d1d2_evidence_check",
            "job_name_en": "Daily D1D2 Evidence Check",
            "job_name_zh": "每日 D1D2 证据护栏",
            "business_meaning_zh": "检查计划主链的关键证据是否完整，避免计划生成了但证据链断裂。",
            "frequency": "每个交易日",
            "cron_key": "daily_workflow",
            "match": {"task_type": "d1d2_evidence_check", "workflow_prefix": "daily_workflow_"},
        },
        {
            "job_key": "daily_signal_generation",
            "job_name_en": "Daily Signal Generation",
            "job_name_zh": "每日信号生成",
            "business_meaning_zh": "把 Trader 计划转成可执行信号，直接影响当天有没有东西可审、可下、可回放。",
            "frequency": "每个交易日",
            "cron_key": "daily_workflow",
            "match": {"task_type": "signal_generation", "workflow_prefix": "daily_workflow_"},
        },
        {
            "job_key": "stock_basic_refresh",
            "job_name_en": "Stock Basic Refresh",
            "job_name_zh": "股票基础信息刷新",
            "business_meaning_zh": "刷新上市、退市、停牌等底层状态，避免把不能交易的票当成可交易。",
            "frequency": "每周",
            "cron_key": "stock_basic_refresh",
            "match": {"task_type": "stock_basic"},
        },
        {
            "job_key": "weekly_trading_calendar_update",
            "job_name_en": "Trading Calendar Update",
            "job_name_zh": "交易日历刷新",
            "business_meaning_zh": "先把交易日历校准好，回测、离线评估和周度任务才不会日期错位。",
            "frequency": "每周",
            "cron_key": "weekly_trading_calendar_update",
            "match": {"task_type": "trading_calendar"},
        },
        {
            "job_key": "weekly_sector_snapshot_update",
            "job_name_en": "Sector Snapshot Update",
            "job_name_zh": "板块快照归档",
            "business_meaning_zh": "沉淀板块列表和成分股快照，保证按历史日期回放时还能拿到当时的板块口径。",
            "frequency": "每周",
            "cron_key": "weekly_sector_snapshot_update",
            "match": {"task_type": "stock_price", "schedule_job_id": "weekly_sector_snapshot_update", "download_mode": "sector_snapshot"},
        },
        {
            "job_key": "stock_behavior_weekly_prepare",
            "job_name_en": "Stock Behavior Weekly Prepare",
            "job_name_zh": "股性周训前补缺",
            "business_meaning_zh": "在正式周训前把最近窗口的股性文件补齐，避免选股模型吃到缺列或旧列，误判哪版更赚钱。",
            "frequency": "每周",
            "cron_key": "stock_selection_lgbm_weekly_workflow",
            "match": {"task_type": "stock_behavior_weekly_prepare", "workflow_prefix": "weekly_lgbm_training_"},
        },
        {
            "job_key": "candidate_generation_governance",
            "job_name_en": "Candidate Generation Governance",
            "job_name_zh": "候选生成治理",
            "business_meaning_zh": "看候选生成 challenger 是否值得晋升，避免坏候选污染主链。",
            "frequency": "每周",
            "cron_key": "candidate_generation_governance",
            "match": {"task_type": "candidate_generation_governance"},
        },
        {
            "job_key": "trading_plan_offline_eval",
            "job_name_en": "Trading Plan Offline Eval",
            "job_name_zh": "交易计划离线评估",
            "business_meaning_zh": "用正式回放检查计划到底赚不赚钱、回撤大不大，是周度治理的核心证据。",
            "frequency": "每周",
            "cron_key": "trading_plan_offline_eval",
            "match": {"task_type": "trading_plan_offline_eval", "schedule_job_id": "trading_plan_offline_eval"},
        },
        {
            "job_key": "trade_gate_offline_compare",
            "job_name_en": "Trade Gate Offline Compare",
            "job_name_zh": "Trade Gate 离线对照",
            "business_meaning_zh": "验证交易门禁有没有帮你少踩坑，避免收益只是靠放松风控换来的。",
            "frequency": "每周",
            "cron_key": "trade_gate_offline_compare",
            "match": {"task_type": "trade_gate_offline_compare"},
        },
        {
            "job_key": "weekly_governance_review",
            "job_name_en": "Weekly Governance Review",
            "job_name_zh": "周治理总复盘",
            "business_meaning_zh": "把周度关键证据合并成一份总回执，方便判断下周该继续练、该治理，还是该暂停。",
            "frequency": "每周",
            "cron_key": "weekly_governance_review",
            "match": {"task_type": "weekly_governance_review", "schedule_job_id": "weekly_governance_review"},
        },
    ]

    rows: list[dict[str, Any]] = []
    for spec in job_specs:
        matched = _match_periodic_history_entries(history_entries, **dict(spec["match"]))
        latest = matched[0] if matched else {}
        rows.append(
            {
                "job_key": str(spec["job_key"]),
                "job_name_en": str(spec["job_name_en"]),
                "job_name_zh": str(spec["job_name_zh"]),
                "business_meaning_zh": str(spec["business_meaning_zh"]),
                "frequency": str(spec["frequency"]),
                "cron": str(schedule.get(str(spec["cron_key"])) or "-"),
                "last_started_at": _normalize_utc_text(latest.get("started_at")),
                "last_finished_at": _normalize_utc_text(latest.get("completed_at")),
                "last_status": str(latest.get("status") or "N/A"),
                "last_result_summary": _summarize_periodic_history_entry(latest) if latest else "暂无自动执行历史",
                "progress_pct": "-",
                "eta": "-",
                "artifact_path": (
                    f"data_cache/data_update_history/{latest.get('_file')}"
                    if latest and str(latest.get("_file") or "").strip()
                    else "data_cache/data_update_history/"
                ),
            }
        )
    return rows


def _build_periodic_workbench_rows(*, schedule: dict[str, str], history_entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rl_latest = _load_latest_trader_rl_training_entries()
    manual_training_report = _load_latest_rl_high_budget_training_report() or {}
    manual_training_progress = _load_latest_rl_high_budget_training_progress() or {}
    active_training_tasks = _load_active_training_tasks()
    market_env_last = _load_latest_market_env_training_history_entry() or {}
    sector_env_last = _load_latest_sector_env_training_history_entry() or {}
    market_env_pointer = _load_market_env_daily_facts_pointer() or {}
    sector_env_snapshot = _load_sector_env_calibration_snapshot() or {}
    weekly_evidence = _try_read_json_dict(Path("runtime_data") / "weekly_evidence_progress_last.json") or {}
    weekly_governance = _try_read_json_dict(Path("runtime_data") / "weekly_governance_review_last.json") or {}

    rows: list[dict[str, Any]] = []
    rows.append(_build_rl_regular_training_workbench_row(rl_latest))

    manual_training_results = (
        manual_training_report.get("results_by_trader_type")
        if isinstance(manual_training_report.get("results_by_trader_type"), dict)
        else {}
    )
    manual_training_acceptance = (
        manual_training_report.get("acceptance_summary")
        if isinstance(manual_training_report.get("acceptance_summary"), dict)
        else {}
    )
    manual_training_completed = sorted(
        str(trader)
        for trader, node in manual_training_results.items()
        if isinstance(node, dict) and str(node.get("status") or "").strip().lower() == "done"
    )
    manual_training_quality = sorted(
        str(trader)
        for trader, node in manual_training_results.items()
        for result in [node.get("result") if isinstance(node.get("result"), dict) else {}]
        for promotion in [result.get("promotion_decision") if isinstance(result.get("promotion_decision"), dict) else {}]
        if isinstance(node, dict)
        and isinstance(result, dict)
        and isinstance(promotion.get("challenger_compare_summary"), dict)
        and promotion.get("challenger_compare_summary", {}).get("quality_gate_passed") is True
    )
    manual_training_promoted = sorted(
        str(trader)
        for trader, node in manual_training_results.items()
        for result in [node.get("result") if isinstance(node.get("result"), dict) else {}]
        for promotion in [result.get("promotion_decision") if isinstance(result.get("promotion_decision"), dict) else {}]
        if isinstance(node, dict) and isinstance(result, dict) and promotion.get("promoted") is True
    )
    if not manual_training_completed:
        manual_training_completed = sorted(
            str(x) for x in list(manual_training_acceptance.get("completed_traders") or []) if str(x).strip()
        )
    if not manual_training_quality:
        manual_training_quality = sorted(
            str(x)
            for x in list(manual_training_acceptance.get("quality_gate_passed_traders") or [])
            if str(x).strip()
        )
    if not manual_training_promoted:
        manual_training_promoted = sorted(
            str(x) for x in list(manual_training_acceptance.get("promoted_traders") or []) if str(x).strip()
        )
    manual_training_turnover_ratio = _format_metric_float(
        manual_training_acceptance.get("turnover_cost_ratio_mean")
    )
    manual_training_status = str(
        manual_training_progress.get("status") or manual_training_report.get("status") or "N/A"
    )
    rows.append(
        {
            "job_key": "rl_high_budget_training",
            "job_name_en": "RL Manual Formal Batch",
            "job_name_zh": "RL 手工正式训练",
            "business_meaning_zh": "手工触发正式训练批次，允许按需要放大训练量或指定 trader，但不再维护第二套高预算训练入口。",
            "frequency": "人工触发",
            "cron": "-",
            "last_started_at": _normalize_utc_text(
                manual_training_progress.get("started_at_utc") or manual_training_report.get("started_at_utc")
            ),
            "last_finished_at": _normalize_utc_text(
                manual_training_progress.get("finished_at_utc") or manual_training_report.get("finished_at_utc")
            ),
            "last_status": manual_training_status,
            "last_result_summary": (
                f"完成={len(manual_training_completed)}；"
                f"过质量门={len(manual_training_quality)}；"
                f"晋升={','.join(manual_training_promoted) or '-'}；"
                f"batch_id={str(manual_training_report.get('batch_id') or '-')}；"
                f"换手成本比均值={manual_training_turnover_ratio}"
            ),
            "progress_pct": _format_progress_pct(manual_training_progress.get("progress_pct")),
            "eta": _format_eta_compact(manual_training_progress.get("eta_seconds")),
            "artifact_path": str(
                manual_training_progress.get("_progress_path")
                or manual_training_report.get("_report_path")
                or "runtime_data/tmp/rl_training_batch_last.json"
            ),
        }
    )

    rows.append(
        {
            "job_key": "market_env_training",
            "job_name_en": "Market Env Training",
            "job_name_zh": "市场环境模型训练",
            "business_meaning_zh": "持续刷新市场环境识别能力，为 RL 训练和交易计划提供市场阶段/趋势/强度等环境输入，不直接给买卖指令。",
            "frequency": "每周",
            "cron": str(schedule.get("market_env_training") or "-"),
            "last_started_at": _normalize_utc_text(market_env_last.get("created_at_utc")),
            "last_finished_at": _normalize_utc_text(market_env_last.get("created_at_utc")),
            "last_status": str(market_env_last.get("status") or "N/A"),
            "last_result_summary": (
                f"window={market_env_last.get('window_days') or '-'}d；"
                f"active_model={market_env_pointer.get('model_version_id') or market_env_last.get('model_version_id') or '-'}；"
                f"facts_latest={_extract_market_env_pointer_trade_date_max(market_env_pointer)}；"
                f"profile={market_env_pointer.get('model_feature_profile') or '-'}"
                f"/{market_env_pointer.get('model_feature_count') or '-'}维"
            ),
            "progress_pct": "-",
            "eta": "-",
            "artifact_path": str(market_env_pointer.get("_pointer_path") or market_env_last.get("manifest_path") or "runtime_data/market_env_training_history.json"),
        }
    )

    rows.append(
        {
            "job_key": "sector_env_training",
            "job_name_en": "Sector Env Training",
            "job_name_zh": "板块环境模型训练",
            "business_meaning_zh": "持续刷新板块热点与强度识别能力，为 RL 和计划层提供板块环境输入，不直接给买卖指令。",
            "frequency": "每周",
            "cron": str(schedule.get("sector_env_training") or "-"),
            "last_started_at": _normalize_utc_text(sector_env_last.get("created_at_utc")),
            "last_finished_at": _normalize_utc_text(sector_env_last.get("created_at_utc")),
            "last_status": str(sector_env_last.get("status") or "N/A") if sector_env_last else "N/A",
            "last_result_summary": (
                f"window={sector_env_last.get('window_days') or '-'}d；"
                f"model={sector_env_snapshot.get('model_version_id') or sector_env_last.get('model_version_id') or '-'}；"
                f"calibration_ready={sector_env_snapshot.get('ready') if sector_env_snapshot else '-'}；"
                f"status={sector_env_snapshot.get('status') or '-'}"
                if sector_env_last
                else "暂无板块模型训练历史"
            ),
            "progress_pct": "-",
            "eta": "-",
            "artifact_path": str(sector_env_snapshot.get("_snapshot_path") or sector_env_last.get("manifest_path") or "runtime_data/sector_env_training_history.json"),
        }
    )

    lgbm_histories = _match_periodic_history_entries(
        history_entries,
        task_type="lgbm_weekly_training",
        workflow_prefix="weekly_lgbm_training_",
    )
    latest_lgbm = lgbm_histories[0] if lgbm_histories else {}
    lgbm_meta = _history_metadata(latest_lgbm)
    lgbm_train = lgbm_meta.get("lgbm_weekly_training") if isinstance(lgbm_meta.get("lgbm_weekly_training"), dict) else {}
    rows.append(
        {
            "job_key": "lgbm_weekly_training",
            "job_name_en": "LGBM Weekly Training",
            "job_name_zh": "LGBM 周度正式训练",
            "business_meaning_zh": "周度刷新正式选股排序模型，直接影响下周候选股票排序质量，目标是更快筛出更值得买的票。",
            "frequency": "每周",
            "cron": str(schedule.get("stock_selection_lgbm_weekly_workflow") or "-"),
            "last_started_at": _normalize_utc_text(latest_lgbm.get("started_at")),
            "last_finished_at": _normalize_utc_text(latest_lgbm.get("completed_at")),
            "last_status": str(latest_lgbm.get("status") or "N/A"),
            "last_result_summary": _summarize_periodic_history_entry(latest_lgbm) if latest_lgbm else "暂无自动执行历史",
            "progress_pct": "-",
            "eta": "-",
            "artifact_path": str(
                lgbm_train.get("manifest_path")
                or (
                    f"data_cache/data_update_history/{latest_lgbm.get('_file')}"
                    if latest_lgbm and str(latest_lgbm.get("_file") or "").strip()
                    else "data_cache/data_update_history/"
                )
            ),
        }
    )

    rows.append(
        {
            "job_key": "weekly_evidence_progress",
            "job_name_en": "Weekly Evidence Progress",
            "job_name_zh": "周度证据进度",
            "business_meaning_zh": "统计周度离线评估证据积累到哪一步，用来判断策略晋升是否已经有足够周数支撑。",
            "frequency": "每周",
            "cron": str(schedule.get("trading_plan_offline_eval") or "-"),
            "last_started_at": "-",
            "last_finished_at": _normalize_utc_text(weekly_evidence.get("generated_at")),
            "last_status": str(weekly_evidence.get("status") or "N/A"),
            "last_result_summary": (
                f"unique_weeks={((weekly_evidence.get('summary') or {}).get('unique_window_ends') or '-')}; "
                f"weeks_remaining={((weekly_evidence.get('summary') or {}).get('weeks_remaining') or '-')}"
            ),
            "progress_pct": "-",
            "eta": "-",
            "artifact_path": "runtime_data/weekly_evidence_progress_last.json",
        }
    )

    rows.append(
        {
            "job_key": "weekly_governance_review",
            "job_name_en": "Weekly Governance Review",
            "job_name_zh": "周评审治理产物",
            "business_meaning_zh": "把周度治理证据聚合成正式回执，帮助判断权重校准、回放治理、策略门禁是否健康。",
            "frequency": "每周",
            "cron": str(schedule.get("weekly_governance_review") or "-"),
            "last_started_at": "-",
            "last_finished_at": _normalize_utc_text(weekly_governance.get("generated_at")),
            "last_status": str(weekly_governance.get("status") or "N/A"),
            "last_result_summary": f"window_end={weekly_governance.get('window_end') or '-'}",
            "progress_pct": "-",
            "eta": "-",
            "artifact_path": "runtime_data/weekly_governance_review_last.json",
        }
    )

    active_by_job = {
        str(node.get("job_key") or ""): dict(node)
        for node in active_training_tasks
        if isinstance(node, dict) and str(node.get("job_key") or "").strip()
    }
    return [
        _overlay_row_with_active_training_task(row, active_by_job.get(str(row.get("job_key") or "")))
        for row in rows
    ]


def _extract_team_seat_readout_from_offline_eval(tp_eval: dict[str, Any] | None) -> dict[str, Any] | None:
    """从 offline-eval 报告中提取团队席位管理的人话摘要（只读）。"""
    payload = tp_eval if isinstance(tp_eval, dict) else {}
    inputs = payload.get("inputs") if isinstance(payload.get("inputs"), dict) else {}
    plan_diag = inputs.get("plan_diagnostics_window_end") if isinstance(inputs.get("plan_diagnostics_window_end"), dict) else {}
    by_trader = plan_diag.get("by_trader") if isinstance(plan_diag.get("by_trader"), dict) else {}
    default_node = by_trader.get("default") if isinstance(by_trader.get("default"), dict) else {}
    diagnostics = default_node.get("diagnostics") if isinstance(default_node.get("diagnostics"), dict) else {}
    if not diagnostics:
        return None

    try:
        from zui.pages.trading_plan_page import (
            _build_learned_fields_verify_readout,
            _build_phase25_verify_readout,
            _build_seat_state_snapshot_readout,
            _build_team_seat_risk_readout,
            _build_team_trader_held_add_summary_line,
            _build_team_trader_held_reasoning_alert_summary_line,
            _build_team_trader_held_reasoning_comparison_rows,
            _build_team_trader_held_reasoning_comparison_summary_line,
            _build_team_trader_seat_state_action_evidence_rows,
            _build_team_trader_seat_state_action_rows,
            _build_trader_team_seat_feedback_rows,
            _humanize_explicit_sell_execution_reason,
            _humanize_override_reason_counts,
            _humanize_reduce_execution_reason,
        )
    except (ImportError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
        return None

    out = _build_team_seat_risk_readout(diagnostics)
    if not isinstance(out, dict) or not out:
        return None
    out = dict(out)
    explicit_sell_summary = diagnostics.get("explicit_sell_summary") if isinstance(diagnostics.get("explicit_sell_summary"), dict) else {}
    if explicit_sell_summary:
        explicit_sell_summary = dict(explicit_sell_summary)
        if not str(explicit_sell_summary.get("execution_reason_human") or "").strip():
            explicit_sell_summary["execution_reason_human"] = _humanize_explicit_sell_execution_reason(
                reason_code=str(explicit_sell_summary.get("execution_reason_code") or ""),
                missing_sell_order_count=int(explicit_sell_summary.get("missing_sell_order_count") or 0),
                explicit_sell_bypass_count=int(explicit_sell_summary.get("explicit_sell_bypass_count") or 0),
            )
        out["explicit_sell_summary"] = dict(explicit_sell_summary)
    reduce_summary = diagnostics.get("reduce_summary") if isinstance(diagnostics.get("reduce_summary"), dict) else {}
    if reduce_summary:
        reduce_summary = dict(reduce_summary)
        if not str(reduce_summary.get("execution_reason_human") or "").strip():
            reduce_summary["execution_reason_human"] = _humanize_reduce_execution_reason(
                reason_code=str(reduce_summary.get("execution_reason_code") or ""),
                missing_reduce_order_count=int(reduce_summary.get("missing_reduce_order_count") or 0),
            )
        out["reduce_summary"] = dict(reduce_summary)
    out["window_end"] = payload.get("window_end")
    out["generated_at"] = payload.get("generated_at")
    out["trader_feedback_rows"] = _build_trader_team_seat_feedback_rows(diagnostics)
    order_policy_scope_summary = diagnostics.get("order_policy_scope_summary") if isinstance(diagnostics.get("order_policy_scope_summary"), dict) else {}
    if order_policy_scope_summary:
        order_policy_scope_summary = dict(order_policy_scope_summary)
        if not isinstance(order_policy_scope_summary.get("override_reason_counts_human"), dict) or not str(order_policy_scope_summary.get("override_reason_summary_line") or "").strip():
            human_counts, summary_line = _humanize_override_reason_counts(order_policy_scope_summary.get("override_reason_counts"))
            if human_counts:
                order_policy_scope_summary["override_reason_counts_human"] = dict(human_counts)
            if summary_line:
                order_policy_scope_summary["override_reason_summary_line"] = summary_line
        out["order_policy_scope_summary"] = dict(order_policy_scope_summary)
    trader_evidence_window_end = inputs.get("trader_evidence_window_end") if isinstance(inputs.get("trader_evidence_window_end"), dict) else {}
    default_evidence = trader_evidence_window_end.get("default") if isinstance(trader_evidence_window_end.get("default"), dict) else {}
    seat_state_readout = _build_seat_state_snapshot_readout(default_evidence)
    if isinstance(seat_state_readout, dict) and seat_state_readout:
        out["seat_state_snapshot_rows"] = list(seat_state_readout.get("rows") or [])
        out["seat_state_snapshot_summary_line"] = str(seat_state_readout.get("summary_line") or "")
    seat_state_action_rows = _build_team_trader_seat_state_action_rows(by_trader)
    if seat_state_action_rows:
        out["seat_state_action_rows"] = list(seat_state_action_rows)
        action_evidence_rows = _build_team_trader_seat_state_action_evidence_rows(seat_state_action_rows)
        if action_evidence_rows:
            out["seat_state_action_evidence_rows"] = list(action_evidence_rows)
        comparison_rows = _build_team_trader_held_reasoning_comparison_rows(seat_state_action_rows)
        if comparison_rows:
            out["seat_state_action_comparison_rows"] = list(comparison_rows)
            comparison_summary_line = _build_team_trader_held_reasoning_comparison_summary_line(comparison_rows)
            if comparison_summary_line:
                out["seat_state_action_comparison_summary_line"] = comparison_summary_line
            alert_summary_line = _build_team_trader_held_reasoning_alert_summary_line(comparison_rows)
            if alert_summary_line:
                out["seat_state_action_alert_summary_line"] = alert_summary_line
        held_add_summary_line = _build_team_trader_held_add_summary_line(seat_state_action_rows)
        if held_add_summary_line:
            out["held_add_summary_line"] = held_add_summary_line
    learned_fields_verify_readout = _build_learned_fields_verify_readout(diagnostics)
    if isinstance(learned_fields_verify_readout, dict) and learned_fields_verify_readout:
        out["learned_fields_verify_readout"] = dict(learned_fields_verify_readout)
    phase25_verify_readout = _build_phase25_verify_readout(diagnostics)
    if isinstance(phase25_verify_readout, dict) and phase25_verify_readout:
        out["phase25_verify_readout"] = dict(phase25_verify_readout)
    return out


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
        st.subheader("📊 系统状态")
        all_status: object | None = None
        if self.service_orchestrator is not None:
            try:
                all_status = self.service_orchestrator.get_orchestration_status()
            except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
                logger.error("获取编排状态失败: %s", e)
                all_status = None

        service_states = _coerce_service_states_from_orchestration_status(all_status)
        orch_enabled = bool(service_states)
        bad_modules_preview: list[str] = []
        if orch_enabled:
            bad_modules_preview = [
                str(name)
                for name, state in service_states.items()
                if str(state).lower() != "running"
            ][:10]
        if bad_modules_preview:
            st.warning("编排器内存在未运行服务（预览）：" + "、".join(bad_modules_preview))
        if orch_enabled and service_states:
            with st.expander("查看模块状态详情（ServiceOrchestrator）", expanded=False):
                rows = [{"module": str(k), "state": str(v)} for k, v in sorted(service_states.items())]
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

        if st.button("打开后台服务页（推荐）", use_container_width=True):
            st.session_state.current_page = "background_service"
            st.rerun()

        st.divider()
        st.subheader("🎯 选股信息入口")
        st.write(
            "原来的 `选股链路摘要` 和 `StockSelector 配置` 已迁到导航 `选股与模型 -> 选股总览`。"
            "想看正式选股版本、最近快照、当前生效配置（effective_config），请去新页。"
        )
        if st.button("打开选股信息页（推荐）", use_container_width=True):
            st.session_state.current_page = "stock_selection_info"
            st.rerun()

        rl_latest = _load_latest_trader_rl_training_entries()
        rl_high_budget_last = _load_latest_rl_high_budget_training_report() or {}
        rl_workspace_summary = _build_rl_workspace_entry_summary(
            rl_latest=rl_latest,
            rl_high_budget_last=rl_high_budget_last,
        )
        st.markdown("### 🧠 RL 摘要入口")
        st.write(
            "这里只保留 RL 的全局摘要。想看正式冠军、最近训练、正式赚钱证据、RL 归因、训练后云端复盘，请转到导航 `选股与模型 -> RL训练总览`。"
        )
        rr1, rr2, rr3, rr4 = st.columns(4)
        with rr1:
            st.metric("最近有训练记录的 Trader 数", int(rl_workspace_summary.get("latest_ready_trader_count") or 0))
        with rr2:
            st.metric("最近观察版本", _text_or_dash(rl_workspace_summary.get("latest_schema")))
        with rr3:
            st.metric(
                "手工训练状态",
                _status_text(
                    rl_workspace_summary.get("manual_training_status")
                    or rl_workspace_summary.get("high_budget_status")
                ),
            )
        with rr4:
            st.metric("最近晋升数", int(rl_workspace_summary.get("promoted_count") or 0))
        st.write(f"- **手工训练报告文件**：`{_text_or_dash(rl_workspace_summary.get('report_path'))}`")
        promoted_traders = list(rl_workspace_summary.get("promoted_traders") or [])
        if promoted_traders:
            st.write(f"- **最近晋升 Trader**：`{','.join(str(item) for item in promoted_traders)}`")
        st.info("需要深入看 RL 时，请转到左侧导航 `选股与模型 -> RL训练总览`。")

        st.divider()
        st.subheader("🧰 系统工具入口")
        t1, t2, t3 = st.columns(3)
        with t1:
            if st.button("打开系统工具页", use_container_width=True, key="system_overview_jump_tools_catalog"):
                st.session_state.current_page = "tools_catalog"
                st.rerun()
        with t2:
            if st.button("打开后台服务页", use_container_width=True, key="system_overview_jump_background_service"):
                st.session_state.current_page = "background_service"
                st.rerun()
        with t3:
            if st.button("打开系统内省页", use_container_width=True, key="system_overview_jump_system_introspection"):
                st.session_state.current_page = "system_introspection"
                st.rerun()

        st.divider()
        st.subheader("📈 交易计划离线评估摘要（只读事实）")

        tp_eval = _try_read_json_dict(Path("runtime_data") / "trading_plan_offline_eval_last.json") or {}
        if not tp_eval:
            st.info("暂无离线评估报告：runtime_data/trading_plan_offline_eval_last.json")
        else:
            gen = _text_or_dash(tp_eval.get("generated_at"))
            win_end = _text_or_dash(tp_eval.get("window_end"))
            st.caption(f"生成时间（UTC）：{gen}；窗口终点：{win_end}")

            results = tp_eval.get("results") if isinstance(tp_eval.get("results"), dict) else {}
            trader_types = ("stable", "trend", "opportunistic", "explorer")
            st.caption(
                "说明：cand=交易计划信号回放；gov=governed 并行产物回放；eq=同 universe 等权基线；delta=cand-eq。默认展示 horizon=60（不足则回退 20/5）。"
            )

            team_readout = _extract_team_seat_readout_from_offline_eval(tp_eval)
            if isinstance(team_readout, dict) and team_readout:
                st.markdown("**团队协作与仓位风险（window_end 人话总览）**")
                st.caption("这块用于解释：最近一轮离线评估所对应的默认团队计划，在总账户层面是否已经出现拥挤或席位限制。")
                c_t1, c_t2, c_t3, c_t4 = st.columns(4)
                with c_t1:
                    st.metric("同票拥挤", int(team_readout.get("same_symbol_count") or 0))
                with c_t2:
                    st.metric("拥挤行业", int(team_readout.get("crowded_industry_count") or 0))
                with c_t3:
                    st.metric("拥挤主题", int(team_readout.get("crowded_theme_count") or 0))
                with c_t4:
                    st.metric(
                        "受限/冻结席位",
                        int(team_readout.get("limited_count") or 0) + int(team_readout.get("frozen_count") or 0),
                    )
                summary_bits: list[str] = []
                if team_readout.get("same_symbol_preview"):
                    summary_bits.append("同票=" + "、".join([str(x) for x in (team_readout.get("same_symbol_preview") or [])[:3]]))
                if team_readout.get("crowded_industry_preview"):
                    summary_bits.append("行业=" + "、".join([str(x) for x in (team_readout.get("crowded_industry_preview") or [])[:3]]))
                if team_readout.get("limited_preview") or team_readout.get("frozen_preview"):
                    seats_preview = [
                        str(x)
                        for x in ((team_readout.get("limited_preview") or [])[:2] + (team_readout.get("frozen_preview") or [])[:2])
                    ]
                    summary_bits.append("受影响席位=" + "、".join(seats_preview))
                if summary_bits:
                    st.write("- " + "；".join(summary_bits))
                top_constraints = team_readout.get("top_constraints") if isinstance(team_readout.get("top_constraints"), list) else []
                if top_constraints:
                    st.write(
                        "- 主要限制原因：" + "；".join([
                            f"{str(x.get('reason') or '未知')}（{int(x.get('seat_count') or 0)}席位）"
                            for x in top_constraints[:3]
                            if isinstance(x, dict)
                        ])
                    )
                evidence_status_line = str(team_readout.get("evidence_status_line") or "").strip()
                if evidence_status_line:
                    st.caption("证据来源：" + evidence_status_line)
                trader_feedback_rows = team_readout.get("trader_feedback_rows") if isinstance(team_readout.get("trader_feedback_rows"), list) else []
                if trader_feedback_rows:
                    st.write("- 分 Trader 席位反馈：" + "；".join([
                        f"{str(r.get('trader') or '')}={_status_text(r.get('status'))}，限制={str(r.get('constraints') or '')}"
                        for r in trader_feedback_rows[:3]
                        if isinstance(r, dict)
                    ]))
                seat_state_action_rows = team_readout.get("seat_state_action_rows") if isinstance(team_readout.get("seat_state_action_rows"), list) else []
                if seat_state_action_rows:
                    st.write("- Trader 席位动作：" + "；".join([
                        f"{str(r.get('trader') or '')}={str(r.get('headline') or '')}"
                        + (f"（{str(r.get('summary_line') or '').strip()}）" if str(r.get('summary_line') or '').strip() else "")
                        for r in seat_state_action_rows[:3]
                        if isinstance(r, dict)
                    ]))
                action_evidence_rows = team_readout.get("seat_state_action_evidence_rows") if isinstance(team_readout.get("seat_state_action_evidence_rows"), list) else []
                if action_evidence_rows:
                    st.caption("结构化 held 证据：这能直接看出各席位当前仓位、目标仓位和预算事实。")
                    st.table(action_evidence_rows[:6])
                comparison_rows = team_readout.get("seat_state_action_comparison_rows") if isinstance(team_readout.get("seat_state_action_comparison_rows"), list) else []
                comparison_summary_line = str(team_readout.get("seat_state_action_comparison_summary_line") or "").strip()
                alert_summary_line = str(team_readout.get("seat_state_action_alert_summary_line") or "").strip()
                if comparison_rows:
                    st.caption("4 个 Trader 并排对比：更适合一眼判断谁偏保守、谁更激进。")
                    if comparison_summary_line:
                        st.write("- Held 动作对比：" + comparison_summary_line)
                    if alert_summary_line:
                        st.write("- 异常高亮：" + alert_summary_line)
                    st.table(comparison_rows[:4])
                held_add_summary_line = str(team_readout.get("held_add_summary_line") or "").strip()
                if held_add_summary_line:
                    st.write("- 加仓动作摘要：" + held_add_summary_line)
                phase25_readout = team_readout.get("phase25_verify_readout") if isinstance(team_readout.get("phase25_verify_readout"), dict) else {}
                if phase25_readout:
                    st.write("- 学习/赚钱验收：" + str(phase25_readout.get("headline") or ""))
                    phase25_summary_line = str(phase25_readout.get("summary_line") or "").strip()
                    if phase25_summary_line:
                        st.caption("验收摘要：" + phase25_summary_line)
                    phase25_rows = phase25_readout.get("rows") if isinstance(phase25_readout.get("rows"), list) else []
                    if phase25_rows:
                        st.write("- Trader 赚钱验证：" + "；".join([
                            f"{str(r.get('trader') or '')}={str(r.get('headline') or '')}"
                            for r in phase25_rows[:3]
                            if isinstance(r, dict) and str(r.get('headline') or '').strip()
                        ]))
                seat_state_rows = team_readout.get("seat_state_snapshot_rows") if isinstance(team_readout.get("seat_state_snapshot_rows"), list) else []
                if seat_state_rows:
                    st.write("- 批准后席位状态：" + "；".join([
                        f"{str(r.get('trader') or '')}={_status_text(r.get('status'))}，可批新增={str(r.get('approved_buying_power') or '')}，持仓={str(r.get('positions') or '')}"
                        for r in seat_state_rows[:3]
                        if isinstance(r, dict)
                    ]))
                seat_state_summary_line = str(team_readout.get("seat_state_snapshot_summary_line") or "").strip()
                if seat_state_summary_line:
                    st.caption("批准后席位状态口径：" + seat_state_summary_line)
                order_policy_scope_summary = team_readout.get("order_policy_scope_summary") if isinstance(team_readout.get("order_policy_scope_summary"), dict) else {}
                if order_policy_scope_summary:
                    override_summary_line = str(order_policy_scope_summary.get("override_reason_summary_line") or "").strip()
                    override_counts: dict[str, Any] = {}
                    bits = [
                        f"seat={int(order_policy_scope_summary.get('seat_count') or 0)}",
                        f"global={int(order_policy_scope_summary.get('global_count') or 0)}",
                    ]
                    if int(order_policy_scope_summary.get('missing_count') or 0) > 0:
                        bits.append(f"未标作用域={int(order_policy_scope_summary.get('missing_count') or 0)}")
                    st.write("- 订单动作归因：" + "；".join(bits))
                    if not override_summary_line:
                        override_counts_human = (
                            order_policy_scope_summary.get("override_reason_counts_human")
                            if isinstance(order_policy_scope_summary.get("override_reason_counts_human"), dict)
                            else {}
                        )
                        override_counts = override_counts_human if override_counts_human else (
                            order_policy_scope_summary.get("override_reason_counts")
                            if isinstance(order_policy_scope_summary.get("override_reason_counts"), dict)
                            else {}
                        )
                    if override_counts:
                        ordered = sorted(override_counts.items(), key=lambda kv: (-int(kv[1] or 0), str(kv[0] or "")))
                        override_summary_line = "；".join([f"{str(k)}={int(v or 0)}" for k, v in ordered[:3]])
                    if override_summary_line:
                        st.caption("全局覆盖主因：" + override_summary_line)
                explicit_sell_summary = team_readout.get("explicit_sell_summary") if isinstance(team_readout.get("explicit_sell_summary"), dict) else {}
                if explicit_sell_summary:
                    bits = [
                        f"显式卖出 {int(explicit_sell_summary.get('sell_signal_count') or 0)} 条",
                        f"已落卖单 {int(explicit_sell_summary.get('sell_order_count') or 0)} 条",
                    ]
                    missing_count = int(explicit_sell_summary.get('missing_sell_order_count') or 0)
                    if missing_count > 0:
                        bits.append(f"未落卖单 {missing_count} 条")
                    bypass_count = int(explicit_sell_summary.get('explicit_sell_bypass_count') or 0)
                    if bypass_count > 0:
                        bits.append(f"直通清仓 {bypass_count} 条")
                    st.write("- 卖出执行证据：" + "；".join(bits))
                    reason_human = str(explicit_sell_summary.get('execution_reason_human') or '').strip()
                    reason_code = str(explicit_sell_summary.get('execution_reason_code') or '').strip()
                    if reason_human:
                        st.caption("卖出执行摘要：" + reason_human)
                    elif reason_code:
                        st.caption("卖出执行摘要：" + reason_code)
                reduce_summary = team_readout.get("reduce_summary") if isinstance(team_readout.get("reduce_summary"), dict) else {}
                if reduce_summary:
                    bits = [
                        f"减仓信号 {int(reduce_summary.get('reduce_signal_count') or 0)} 条",
                        f"已落减仓卖单 {int(reduce_summary.get('reduce_order_count') or 0)} 条",
                    ]
                    missing_count = int(reduce_summary.get('missing_reduce_order_count') or 0)
                    if missing_count > 0:
                        bits.append(f"未落减仓卖单 {missing_count} 条")
                    preview_rows = reduce_summary.get('target_positions_preview') if isinstance(reduce_summary.get('target_positions_preview'), list) else []
                    preview_bits = []
                    for row in preview_rows[:2]:
                        if not isinstance(row, dict):
                            continue
                        symbol = str(row.get('symbol') or '').strip()
                        try:
                            target_position = float(row.get('target_position') or 0.0)
                        except (TypeError, ValueError, OverflowError):
                            continue
                        if symbol:
                            preview_bits.append(f"{symbol}->{target_position * 100:.1f}%")
                    if preview_bits:
                        bits.append("目标=" + ", ".join(preview_bits))
                    st.write("- 减仓执行证据：" + "；".join(bits))
                    reason_human = str(reduce_summary.get('execution_reason_human') or '').strip()
                    reason_code = str(reduce_summary.get('execution_reason_code') or '').strip()
                    if reason_human:
                        st.caption("减仓执行摘要：" + reason_human)
                    elif reason_code:
                        st.caption("减仓执行摘要：" + reason_code)
                learned_fields_verify_readout = team_readout.get("learned_fields_verify_readout") if isinstance(team_readout.get("learned_fields_verify_readout"), dict) else {}
                if learned_fields_verify_readout:
                    headline = str(learned_fields_verify_readout.get("headline") or "").strip()
                    if headline:
                        st.write("- 学习层卖出验收：" + headline)
                    summary_line = str(learned_fields_verify_readout.get("summary_line") or "").strip()
                    if summary_line:
                        st.caption("学习层验收摘要：" + summary_line)
                    note = str(learned_fields_verify_readout.get("note") or "").strip()
                    if note:
                        st.caption("学习层边界提示：" + note)
                if int(team_readout.get("legacy_unassigned_symbol_count") or 0) > 0:
                    st.info(
                        f"还有 {int(team_readout.get('legacy_unassigned_symbol_count') or 0)} 只历史持仓未稳定归属到具体席位；"
                        "回放归因可以参考，但不要把它误当成完整席位绩效。"
                    )

            rows2: list[dict[str, Any]] = []
            for tt2 in trader_types:
                picked_h: int | None = None
                picked_item: dict[str, Any] | None = None
                picked_cand: dict[str, Any] = {}
                picked_gov: dict[str, Any] = {}
                picked_eq: dict[str, Any] = {}

                for h2 in (60, 20, 5):
                    item = results.get(f"{tt2}__{h2}") if isinstance(results, dict) else None
                    if not isinstance(item, dict):
                        continue
                    cand = item.get("candidate") if isinstance(item.get("candidate"), dict) else {}
                    gov = item.get("candidate_governed") if isinstance(item.get("candidate_governed"), dict) else {}
                    base = item.get("baselines") if isinstance(item.get("baselines"), dict) else {}
                    m_cand = cand.get("metrics") if isinstance(cand.get("metrics"), dict) else {}
                    m_gov = gov.get("metrics") if isinstance(gov.get("metrics"), dict) else {}
                    eq_blk = base.get("equal_weight") if isinstance(base.get("equal_weight"), dict) else {}
                    m_eq = eq_blk.get("metrics") if isinstance(eq_blk.get("metrics"), dict) else {}
                    if bool(m_cand.get("success")) and bool(m_eq.get("success")):
                        picked_h = int(h2)
                        picked_item = item
                        picked_cand = dict(m_cand)
                        picked_gov = dict(m_gov) if isinstance(m_gov, dict) else {}
                        picked_eq = dict(m_eq)
                        break

                cand_ret = None
                eq_ret = None
                delta_ret = None
                gov_ret = None
                delta_gov_ret = None
                if picked_h is not None:
                    try:
                        cand_ret = float(picked_cand.get("total_return"))
                        eq_ret = float(picked_eq.get("total_return"))
                        delta_ret = float(cand_ret - eq_ret)
                    except (TypeError, ValueError, OverflowError):
                        cand_ret = None
                        eq_ret = None
                        delta_ret = None
                    try:
                        if bool(picked_gov.get("success")) and eq_ret is not None:
                            gov_ret = float(picked_gov.get("total_return"))
                            delta_gov_ret = float(gov_ret - float(eq_ret))
                    except (TypeError, ValueError, OverflowError):
                        gov_ret = None
                        delta_gov_ret = None

                        cand_sharpe = None
                        cand_max_dd = None
                        cand_trade_count = None
                        cand_orders_rejected = None
                        cand_cash_partial = None
                        cand_turnover = None
                        if picked_h is not None:
                            try:
                                cand_sharpe = float(picked_cand.get("sharpe_ratio"))
                            except (TypeError, ValueError, OverflowError):
                                cand_sharpe = None
                            try:
                                cand_max_dd = float(picked_cand.get("max_drawdown"))
                            except (TypeError, ValueError, OverflowError):
                                cand_max_dd = None
                            try:
                                cand_trade_count = int(picked_cand.get("trade_count"))
                            except (TypeError, ValueError, OverflowError):
                                cand_trade_count = None
                            try:
                                cand_blk = picked_item.get("candidate") if isinstance(picked_item, dict) else {}
                                cand_exec = (
                                    cand_blk.get("execution_diagnostics")
                                    if isinstance(cand_blk, dict) and isinstance(cand_blk.get("execution_diagnostics"), dict)
                                    else {}
                                )
                                orders = cand_exec.get("orders") if isinstance(cand_exec.get("orders"), dict) else {}
                                cost = cand_exec.get("cost") if isinstance(cand_exec.get("cost"), dict) else {}
                                if "rejected" in orders:
                                    cand_orders_rejected = int(orders.get("rejected") or 0)
                                if "cash_constrained_partial_fill" in orders:
                                    cand_cash_partial = int(orders.get("cash_constrained_partial_fill") or 0)
                                if "turnover" in cost:
                                    cand_turnover = float(cost.get("turnover") or 0.0)
                            except (TypeError, ValueError, OverflowError):
                                cand_orders_rejected = None
                                cand_cash_partial = None
                                cand_turnover = None

                        rows2.append(
                            {
                                "trader_type": tt2,
                                "horizon_used": picked_h,
                                "cand_ret": cand_ret,
                                "gov_ret": gov_ret,
                                "eq_ret": eq_ret,
                                "delta_ret": delta_ret,
                                "delta_gov_ret": delta_gov_ret,
                                "cand_sharpe": cand_sharpe,
                                "cand_max_dd": cand_max_dd,
                                "cand_trade_count": cand_trade_count,
                                "cand_orders_rejected": cand_orders_rejected,
                                "cand_cash_partial": cand_cash_partial,
                                "cand_turnover": cand_turnover,
                                "universe_size": int((picked_item or {}).get("universe_size") or 0) if picked_h is not None else None,
                            }
                        )
            if rows2:
                df2 = pd.DataFrame(rows2)
                df2 = df2.rename(
                    columns={
                        "trader_type": "Trader",
                        "horizon_used": "窗口(交易日)",
                        "cand_ret": "计划收益",
                        "eq_ret": "等权收益",
                        "delta_ret": "计划-等权",
                        "gov_ret": "governed收益",
                        "delta_gov_ret": "governed-等权",
                        "cand_sharpe": "夏普",
                        "cand_max_dd": "最大回撤",
                        "cand_trade_count": "交易次数",
                        "cand_orders_rejected": "拒单数",
                        "cand_cash_partial": "现金不足(部分成交)",
                        "cand_turnover": "换手率",
                        "universe_size": "候选池规模",
                    }
                )
                st.dataframe(df2, use_container_width=True, hide_index=True)

            with st.expander("查看全部 horizons（5/20/60）"):
                rows3: list[dict[str, Any]] = []
                for tt3 in trader_types:
                    row: dict[str, Any] = {"trader_type": tt3}
                    for h3 in (5, 20, 60):
                        item = results.get(f"{tt3}__{h3}") if isinstance(results, dict) else None
                        cand = (item or {}).get("candidate") if isinstance(item, dict) else {}
                        base = (item or {}).get("baselines") if isinstance(item, dict) else {}
                        m_cand = (cand.get("metrics") if isinstance(cand, dict) else {}) or {}
                        m_eq = ((base.get("equal_weight") or {}).get("metrics") if isinstance(base, dict) else {}) or {}
                        row[f"cand_ret_{h3}"] = float(m_cand.get("total_return")) if m_cand.get("success") else None
                        row[f"eq_ret_{h3}"] = float(m_eq.get("total_return")) if m_eq.get("success") else None
                        if m_cand.get("success") and m_eq.get("success"):
                            try:
                                row[f"delta_ret_{h3}"] = float(row[f"cand_ret_{h3}"] - row[f"eq_ret_{h3}"])
                            except (TypeError, ValueError, OverflowError):
                                row[f"delta_ret_{h3}"] = None
                    rows3.append(row)
                if rows3:
                    df3 = pd.DataFrame(rows3)
                    df3 = df3.rename(columns={"trader_type": "Trader"})
                    st.dataframe(df3, use_container_width=True, hide_index=True)

        # Promotion evidence + paper lane auto actions (facts-only).
        st.subheader("🧠 经验与复盘摘要（只读事实）")
        st.info(
            "这里只保留本地长期记忆、质量摘要和 RL 归因；"
            "云端归因正文统一收口到 `系统工具 -> 云端归因`，避免两页重复。"
        )
        review_memory = _load_review_memory_snapshot()
        strategy_quality = _load_strategy_quality_snapshot()
        rl_attribution = _load_rl_attribution_snapshot()
        cognitive = _build_cognitive_readout_summary(
            review_memory=review_memory,
            strategy_quality=strategy_quality,
            cloud_review=None,
            rl_attribution=rl_attribution,
        )
        if not review_memory and not strategy_quality and not rl_attribution:
            st.info("暂无长期记忆/质量摘要：runtime_data/review/review_memory_last.json / strategy_quality_last.json / runtime_data/rl_attribution_last.json")
        else:
            c1, c2, c3, c4 = st.columns(4)
            with c1:
                st.metric("活跃经验提醒", int(cognitive.get("warning_count") or 0))
            with c2:
                st.metric("案卷样本数", int(cognitive.get("case_count") or 0))
            with c3:
                st.metric("当前首要修复点", _text_or_dash(cognitive.get("primary_focus_code")))
            with c4:
                st.metric("RL归因状态", _status_text(cognitive.get("rl_attribution_status")))
            display_blocks = _build_cognitive_readout_display_blocks(cognitive)
            if str(display_blocks.get("lane_priority_line") or "").strip():
                st.write(str(display_blocks.get("lane_priority_line") or ""))
            if str(display_blocks.get("primary_focus_line") or "").strip():
                st.write(str(display_blocks.get("primary_focus_line") or ""))
            if str(display_blocks.get("warning_header") or "").strip():
                st.write(str(display_blocks.get("warning_header") or ""))
                for line in display_blocks.get("warning_lines") or []:
                    st.write(str(line))
            if str(display_blocks.get("rl_attribution_header") or "").strip():
                st.write(str(display_blocks.get("rl_attribution_header") or ""))
            if str(display_blocks.get("rl_attribution_headline_line") or "").strip():
                st.write(str(display_blocks.get("rl_attribution_headline_line") or ""))
            if str(display_blocks.get("rl_attribution_claim_boundary_line") or "").strip():
                st.write(str(display_blocks.get("rl_attribution_claim_boundary_line") or ""))
            if str(display_blocks.get("rl_attribution_next_focus_line") or "").strip():
                st.write(str(display_blocks.get("rl_attribution_next_focus_line") or ""))
                st.write("更细的 RL 根因优先级与按 Trader 提示，统一到 `RL训练总览` 查看。")
            st.info("云端归因正式正文、按场景结果和手工补触发入口，统一转到左侧导航 `系统工具 -> 云端归因`。")
            if str(display_blocks.get("source_caption") or "").strip():
                st.caption(str(display_blocks.get("source_caption") or ""))

        # Promotion evidence + paper lane auto actions (facts-only).
        st.subheader("🧩 晋升证据 / Paper 自动演进（只读事实）")
        pe = _try_read_json_dict(Path("runtime_data") / "promotion_evidence_last.json") or {}
        pae = _try_read_json_dict(Path("runtime_data") / "paper_active" / "paper_auto_evolution_last.json") or {}
        prp = _try_read_json_dict(
            Path("runtime_data") / "paper_active" / "paper_risk_management_promotion_last.json"
        ) or {}

        if not pe:
            st.info("暂无晋升证据：runtime_data/promotion_evidence_last.json")
        else:
            rec = pe.get("recommendation") if isinstance(pe.get("recommendation"), dict) else {}
            c1, c2 = st.columns(2)
            with c1:
                st.metric("晋升建议(主线)", _text_or_dash(rec.get("decision")))
            with c2:
                st.metric("晋升状态", _status_text(rec.get("status")))

            blockers = rec.get("blockers") if isinstance(rec.get("blockers"), list) else []
            if blockers:
                st.error("存在阻塞项（建议先排查，再谈晋升/自动化）： " + "、".join([str(x) for x in blockers if str(x)]))
            reason = str(rec.get("reason") or "").strip()
            if reason:
                st.write("原因: " + reason)

        # Paper lane receipts
        c5, c8 = st.columns(2)
        with c5:
            st.metric("Paper自动进化状态", _status_text(pae.get("status")))
            st.write("只影响 paper：runtime_data/paper_active/trading_policy_config.json")
        with c8:
            st.metric("Paper风险晋级状态", _status_text(prp.get("status")))
            decision = prp.get("decision") if isinstance(prp.get("decision"), dict) else {}
            eff = decision.get("effective_max_position_size") if isinstance(decision, dict) else None
            if eff is not None:
                st.write("最大仓位上限（max_position_size）： " + str(eff))

        st.divider()
        st.subheader("🧾 PaperTrading 虚拟组合摘要（只读事实）")
        paper_last = _try_read_json_dict(Path("runtime_data") / "paper_trading_last.json") or {}
        if not paper_last:
            st.info("暂无 paper_trading 报告：runtime_data/paper_trading_last.json（由调度器监控产物生成）")
        else:
            status = str(paper_last.get("status") or "").strip() or "N/A"
            dropped_count = 0
            try:
                dropped_count = int(paper_last.get("universe_dropped_count") or 0)
            except (TypeError, ValueError, OverflowError):
                dropped_count = 0

            st.write(
                f"生成时间(UTC): {paper_last.get('generated_at')}；"
                f"评估窗口: {paper_last.get('window_start')} ~ {paper_last.get('window_end')}；"
                f"状态={status}"
            )
            if status.lower() != "ok" and status != "N/A":
                st.warning(
                    f"PaperTrading 状态={status}；被剔除标的数={dropped_count}。"
                    "（可在 runtime_data/paper_trading_last.json 查看缺口证据）"
                )

            result = paper_last.get("result") if isinstance(paper_last.get("result"), dict) else {}
            m_basic = result.get("metrics_basic") if isinstance(result.get("metrics_basic"), dict) else {}
            m_per = result.get("metrics_periodic") if isinstance(result.get("metrics_periodic"), dict) else {}

            c1, c2, c3, c4 = st.columns(4)
            with c1:
                st.metric("总收益(total_return)", str(m_basic.get("total_return") if m_basic else "N/A"))
            with c2:
                st.metric("最大回撤(max_drawdown)", str(m_basic.get("max_drawdown") if m_basic else "N/A"))
            with c3:
                w = m_per.get("weekly") if isinstance(m_per.get("weekly"), dict) else {}
                st.metric("周收益(最新)", str(w.get("latest_period_return") if w else "N/A"))
            with c4:
                m = m_per.get("monthly") if isinstance(m_per.get("monthly"), dict) else {}
                st.metric("月收益(最新)", str(m.get("latest_period_return") if m else "N/A"))

            d1, d2, d3 = st.columns(3)
            with d1:
                w = m_per.get("weekly") if isinstance(m_per.get("weekly"), dict) else {}
                st.metric("WoW(周环比收益Δ)", str(w.get("wow_return_delta") if w else "N/A"))
            with d2:
                m = m_per.get("monthly") if isinstance(m_per.get("monthly"), dict) else {}
                st.metric("MoM(月环比收益Δ)", str(m.get("mom_return_delta") if m else "N/A"))
            with d3:
                m = m_per.get("monthly") if isinstance(m_per.get("monthly"), dict) else {}
                st.metric("YoY(月同比收益Δ)", str(m.get("yoy_return_delta") if m else "N/A"))

            # Explainable cash utilization hints (facts-only).
            diag = (
                result.get("execution_diagnostics")
                if isinstance(result.get("execution_diagnostics"), dict)
                else {}
            )
            if isinstance(diag, dict) and diag:
                cu = diag.get("cash_utilization") if isinstance(diag.get("cash_utilization"), dict) else {}
                sw = diag.get("signals_window") if isinstance(diag.get("signals_window"), dict) else {}
                od = diag.get("orders") if isinstance(diag.get("orders"), dict) else {}
                hints = diag.get("hints") if isinstance(diag.get("hints"), list) else []

                try:
                    avg_cash_ratio = float(cu.get("avg_cash_ratio")) if cu.get("avg_cash_ratio") is not None else None
                except (TypeError, ValueError, OverflowError):
                    avg_cash_ratio = None
                try:
                    avg_sum_target = float(sw.get("avg_sum_target_position")) if sw.get("avg_sum_target_position") is not None else None
                except (TypeError, ValueError, OverflowError):
                    avg_sum_target = None

                with st.expander("资金利用率/信号覆盖解释（facts-only）"):
                    c11, c12, c13, c14 = st.columns(4)
                    with c11:
                        st.metric("平均现金占比", f"{avg_cash_ratio:.2%}" if isinstance(avg_cash_ratio, float) else "N/A")
                    with c12:
                        st.metric("平均目标总仓位", f"{avg_sum_target:.3f}" if isinstance(avg_sum_target, float) else "N/A")
                    with c13:
                        st.metric("订单拒绝数", str(od.get("rejected") if od else "N/A"))
                    with c14:
                        st.metric("交易日(窗口)", str(diag.get("portfolio_days") or "N/A"))

                    # Plan vs execution gap: only meaningful when plan intends to be invested.
                    try:
                        avg_invested = float(cu.get("avg_invested_ratio")) if cu.get("avg_invested_ratio") is not None else None
                    except (TypeError, ValueError, OverflowError):
                        avg_invested = None
                    if isinstance(avg_sum_target, float) and isinstance(avg_invested, float):
                        gap = float(avg_sum_target - avg_invested)
                        if avg_sum_target >= 0.60 and gap > 0.20:
                            st.warning(
                                f"计划-执行偏差偏大：平均计划总仓位≈{avg_sum_target:.3f}，但平均实际投入≈{avg_invested:.2%}。"
                                "这更像执行/约束导致未达成计划（常见：最小成交额/一手限制/订单拒绝/卖出买入顺序/风控上限）。"
                            )

                    pc = diag.get("plan_coverage") if isinstance(diag.get("plan_coverage"), dict) else {}
                    if pc:
                        try:
                            present = int(pc.get("plan_days_present") or 0)
                            expected = int(pc.get("plan_days_expected") or 0)
                            ratio = float(pc.get("plan_coverage_ratio") or 0.0)
                            hz = pc.get("horizon_requested")
                            mode = str(pc.get("window_mode") or "").strip()
                        except (TypeError, ValueError, OverflowError):
                            present, expected, ratio, hz, mode = 0, 0, 0.0, None, ""
                        sample = pc.get("missing_days_sample") if isinstance(pc.get("missing_days_sample"), list) else []
                        sample_s = "、".join([str(x) for x in sample[:5] if str(x)])
                        if expected > 0 and ratio < 0.80:
                            st.warning(
                                '计划覆盖偏低：回放窗口内大量交易日缺少落盘 team plan。系统会尝试在缺计划日沿用上一交易日计划，但指标可能代表"沿用旧计划"。'
                            )
                        st.caption(
                            f"计划覆盖: {present}/{expected} (ratio={ratio:.2%})"
                            + (f"; horizon={hz}" if hz is not None else "")
                            + (f"; window_mode={mode}" if mode else "")
                            + (f"; 缺失样例: {sample_s}" if sample_s else "")
                        )
                        try:
                            cf_cnt = int(pc.get("carried_forward_days_count") or 0)
                        except (TypeError, ValueError, OverflowError):
                            cf_cnt = 0
                        if cf_cnt > 0:
                            st.caption(f"缺计划日处理: carry_forward_last_plan; 沿用天数={cf_cnt}")

                        fsd = pc.get("fs_diagnostics") if isinstance(pc.get("fs_diagnostics"), dict) else {}
                        if fsd:
                            counts = fsd.get("counts") if isinstance(fsd.get("counts"), dict) else {}
                            first_present = str(fsd.get("first_present_day") or "").strip()
                            st.caption(
                                "FS诊断(计划文件): "
                                + f"missing_dir={counts.get('missing_day_dir', 'N/A')}, "
                                + f"missing_file={counts.get('missing_plan_file', 'N/A')}, "
                                + f"invalid_json={counts.get('invalid_plan_json', 'N/A')}, "
                                + f"empty_signals={counts.get('present_empty_signals', 'N/A')}, "
                                + f"with_signals={counts.get('present_with_signals', 'N/A')}"
                                + (f"; 首个有计划日≈{first_present}" if first_present else "")
                            )

                        sh = pc.get("scheduler_history") if isinstance(pc.get("scheduler_history"), dict) else {}
                        if sh:
                            st.caption(
                                "调度器历史(TRADER_PLAN_EXPORT): "
                                + f"days_with_task={sh.get('days_with_task', 'N/A')}/{sh.get('days_expected', 'N/A')}"
                                + (f"; first_task_day≈{sh.get('first_task_day')}" if sh.get("first_task_day") else "")
                            )
                            mt = sh.get("missing_task_days_sample") if isinstance(sh.get("missing_task_days_sample"), list) else []
                            if mt:
                                mt_s = "、".join([str(x) for x in mt[:5] if str(x)])
                                if mt_s:
                                    st.caption(f"未发现导出任务的日期样例: {mt_s}")

                    # Policy coverage audit (facts-only): helps explain whether "light/cash" is policy-driven.
                    try:
                        audit_path = Path("runtime_data") / "audits" / "trading_plan_exposure_audit_last.json"
                        aud = _try_read_json_dict(audit_path) or {}
                    except (OSError, RuntimeError, TypeError, ValueError):
                        aud = {}
                    if isinstance(aud, dict) and aud:
                        counts = aud.get("counts") if isinstance(aud.get("counts"), dict) else {}
                        try:
                            n_scan = int(counts.get("days_scanned") or 0)
                            n_emb = int(counts.get("days_policy_embedded_success") or 0)
                            n_der = int(counts.get("days_policy_derived") or 0)
                            n_un = int(counts.get("days_policy_unavailable") or 0)
                        except (TypeError, ValueError, OverflowError):
                            n_scan, n_emb, n_der, n_un = 0, 0, 0, 0
                        if n_scan > 0:
                            st.caption(
                                "TradingPolicy 覆盖(审计/facts-only): "
                                f"embedded={n_emb}, derived={n_der}, unavailable={n_un} (days={n_scan})"
                                + f"; SSOT={audit_path.as_posix()}"
                            )
                            ud = aud.get("policy_unavailable_days_sample") if isinstance(aud.get("policy_unavailable_days_sample"), list) else []
                            if ud:
                                s = "、".join([str(x) for x in ud[:5] if str(x)])
                                if s:
                                    st.caption(f"policy_unavailable 日期样例(多为旧产物缺 market_env): {s}")

                    ctx = (
                        diag.get("plan_context_last_day")
                        if isinstance(diag.get("plan_context_last_day"), dict)
                        else {}
                    )
                    if ctx:
                        me = ctx.get("market_env") if isinstance(ctx.get("market_env"), dict) else {}
                        pol = ctx.get("trading_policy") if isinstance(ctx.get("trading_policy"), dict) else {}
                        try:
                            tcr = float(pol.get("target_cash_ratio")) if pol.get("target_cash_ratio") is not None else None
                        except (TypeError, ValueError, OverflowError):
                            tcr = None
                        env = str(me.get("environment") or "").strip()
                        market_regime = pol.get("market_regime_position") if isinstance(pol.get("market_regime_position"), dict) else {}
                        bucket_4_state = str(market_regime.get("bucket_4_state") or "").strip()
                        parts = []
                        if env:
                            parts.append(f"environment={env}")
                        if bucket_4_state:
                            parts.append(f"market_regime_4state={bucket_4_state}")
                        if isinstance(tcr, float):
                            parts.append(f"target_cash_ratio={tcr:.0%}")
                        if parts:
                            st.caption("当日市场/政策口径(用于解释轻仓/空仓是否合理): " + "; ".join(parts))

                    if hints:
                        st.info("\n".join(["- " + str(x) for x in hints if str(x)]))
                    else:
                        st.caption("暂无可解释提示（可能是旧产物未包含 execution_diagnostics）。")

            weekly_series = m_per.get("weekly_series") if isinstance(m_per.get("weekly_series"), list) else []
            monthly_series = m_per.get("monthly_series") if isinstance(m_per.get("monthly_series"), list) else []
            if weekly_series:
                with st.expander("查看周度盈亏/收益序列"):
                    st.dataframe(pd.DataFrame(list(weekly_series)), use_container_width=True)
            if monthly_series:
                with st.expander("查看月度盈亏/收益序列"):
                    st.dataframe(pd.DataFrame(list(monthly_series)), use_container_width=True)

        st.divider()
        st.subheader("🚦 TradeGate 离线对照摘要（只读事实）")
        st.caption("说明：仅展示 runtime_data 落盘事实；ack 仅用于记录人工已阅，不会自动切换/晋升。")

        tg = _try_read_json_dict(TRADE_GATE_OFFLINE_COMPARE_LAST) or {}
        if not tg:
            st.info(f"暂无离线对照报告：{TRADE_GATE_OFFLINE_COMPARE_LAST.as_posix()}")
        else:
            report_id = (
                str(tg.get("run_id") or "").strip()
                or str(tg.get("generated_at") or "").strip()
                or "last"
            )
            item_id = f"trade_gate_offline_compare:{report_id}"
            acked = bool(is_acknowledged(item_id=item_id))

            status = str(tg.get("review_status") or "pending").strip() or "pending"
            generated_at = _text_or_dash(tg.get("generated_at"))
            window_start = _text_or_dash(tg.get("window_start"))
            window_end = _text_or_dash(tg.get("window_end"))

            ew = tg.get("evaluation_window") if isinstance(tg.get("evaluation_window"), dict) else {}
            ew_start = str((ew or {}).get("start_date") or window_start)
            ew_end = str((ew or {}).get("end_date") or window_end)
            ew_meta = (ew or {}).get("meta") if isinstance((ew or {}).get("meta"), dict) else {}
            ew_adjusted = bool(ew_meta.get("adjusted")) if isinstance(ew_meta, dict) else False

            rec = tg.get("recommendation") if isinstance(tg.get("recommendation"), dict) else {}
            rec_status = str((rec or {}).get("status") or "")
            rec_candidate = _text_or_dash((rec or {}).get("recommended_candidate"))
            rec_action = _text_or_dash((rec or {}).get("recommended_action"))

            c1, c2, c3, c4 = st.columns(4)
            with c1:
                st.metric("对照状态", _status_text(status))
                st.caption(f"已读确认：`{'是' if acked else '否'}`；记录ID：`{item_id}`")
            with c2:
                st.metric("生成时间（UTC）", generated_at)
            with c3:
                st.metric("证据窗口", f"{window_start} -> {window_end}")
            with c4:
                st.metric("评估窗口", f"{ew_start} -> {ew_end}" + ("（已自动校正）" if ew_adjusted else ""))

            st.write(f"建议状态：`{_status_text(rec_status)}`；候选对象：`{rec_candidate}`；建议动作：`{rec_action}`")
            summary = str(tg.get('summary') or '').strip()
            if summary:
                st.write(f"摘要：{summary}")
            st.caption(f"来源文件(SSOT): `{TRADE_GATE_OFFLINE_COMPARE_LAST.as_posix()}`")

        st.subheader("🧾 晋升/切换证据摘要（只读事实）")
        st.caption(
            "说明：仅展示 promotion_evidence_last.json 落盘事实；ack 仅用于记录人工已阅，不会自动切换/晋升。"
        )
        pe_path = Path("runtime_data") / "promotion_evidence_last.json"
        pe = _try_read_json_dict(pe_path) or {}
        if not pe:
            st.info(f"暂无晋升证据：{pe_path.as_posix()}")
        else:
            report_id2 = (
                str(pe.get("run_id") or "").strip()
                or str(pe.get("generated_at") or "").strip()
                or "last"
            )
            item_id2 = f"promotion_evidence:{report_id2}"
            acked2 = bool(is_acknowledged(item_id=item_id2))

            rec2 = pe.get("recommendation") if isinstance(pe.get("recommendation"), dict) else {}
            summ2 = pe.get("summary") if isinstance(pe.get("summary"), dict) else {}
            decision2 = str(rec2.get("decision") or "N/A")
            status2 = str(rec2.get("status") or "N/A")
            avg2 = summ2.get("avg_gov_minus_cand_ret")
            traders2 = summ2.get("traders_with_governed")

            cc1, cc2, cc3, cc4 = st.columns(4)
            with cc1:
                st.metric("建议结论", _text_or_dash(decision2))
                st.caption(f"已读确认：`{'是' if acked2 else '否'}`；记录ID：`{item_id2}`")
            with cc2:
                st.metric("建议状态", _status_text(status2))
            with cc3:
                st.metric("平均收益差（governed-candidate）", str(avg2) if avg2 is not None else "-")
            with cc4:
                st.metric("governed样本数（Trader数）", str(traders2) if traders2 is not None else "-")

            # profitability_gate 阈值快照（只读）
            inputs2 = pe.get("inputs") if isinstance(pe.get("inputs"), dict) else {}
            pg2 = (inputs2.get("profitability_gate") if isinstance(inputs2.get("profitability_gate"), dict) else {}) or {}
            if pg2:
                st.caption(
                    "赚钱门槛(profitability_gate，只读阈值快照): "
                    f"最少周数(min_weeks)={pg2.get('min_weeks')}, "
                    f"窗口(horizons)={pg2.get('horizons')}, "
                    f"最小收益差(epsilon_ret)={pg2.get('epsilon_ret')}"
                )

            # profitability_gate 结果（只读）：展示为何 fail/insufficient_data，避免误解阈值含义。
            pg_obj = pe.get("profitability_gate") if isinstance(pe.get("profitability_gate"), dict) else {}
            if pg_obj:
                pg_inputs = pg_obj.get("inputs") if isinstance(pg_obj.get("inputs"), dict) else {}
                st.caption(
                    "赚钱门槛（profitability_gate，只读结果）："
                    f"状态={_status_text(pg_obj.get('status'))}，原因={pg_obj.get('reason')}，"
                    f"历史样本数={pg_inputs.get('history_reports_total')}，"
                    f"去重窗口数={pg_inputs.get('history_reports_unique_window_ends')}"
                )
            if "trader_evidence_complete" in inputs2:
                st.caption(
                    "Trader 证据（只读完整性）: "
                    f"完整齐备(complete)={inputs2.get('trader_evidence_complete')}，"
                    f"缺失席位(missing)={inputs2.get('trader_evidence_missing_traders')}"
                )

            ex2 = pe.get("execution_sanity") if isinstance(pe.get("execution_sanity"), dict) else {}
            if ex2:
                summ_ex2 = ex2.get("summary") if isinstance(ex2.get("summary"), dict) else {}
                top_cat2 = (
                    summ_ex2.get("top_rejection_reason_categories")
                    if isinstance(summ_ex2.get("top_rejection_reason_categories"), list)
                    else []
                )
                top_cat_txt = ""
                if top_cat2 and isinstance(top_cat2[0], dict):
                    top_cat_txt = humanize_rejection_reason_category(str(top_cat2[0].get("key") or ""))
                st.caption(
                    "执行可交易性摘要（execution_sanity，只读）："
                    f"状态={_status_text(ex2.get('status'))}，拒单数={summ_ex2.get('orders_rejected')}，"
                    f"现金不足部分成交={summ_ex2.get('cash_constrained_partial_fill')}"
                    + (f"，主要拒单原因={top_cat_txt}" if top_cat_txt else "")
                )
                st.caption(describe_execution_sanity_scope_caption())

            if st.button("打开晋升证据审核页", use_container_width=True):
                st.session_state.current_page = "promotion_review"
                st.rerun()
            st.caption(f"来源文件(SSOT): `{pe_path.as_posix()}`")

        st.subheader("🧪 本地数据覆盖率预检摘要（只读事实）")
        st.caption(
            "说明：仅基于 trad_data/unified 下的本地落盘文件做覆盖率预检（facts-only），不触发下载；用于判断回测/评估结果是否可能受数据缺失影响。"
        )
        cov_path = Path("runtime_data") / "local_data_coverage_last.json"
        cov = _try_read_json_dict(cov_path) or {}
        if not cov:
            st.info(f"暂无覆盖率预检：{cov_path.as_posix()}")
        else:
            sd = cov.get("stock_daily") if isinstance(cov.get("stock_daily"), dict) else {}
            stats = sd.get("stats") if isinstance(sd.get("stats"), dict) else {}
            ok_flag = bool(sd.get("ok")) if sd else False
            checked = stats.get("checked")
            ok_cnt = stats.get("ok")
            miss = stats.get("missing_files")
            rr1, rr2, rr3, rr4 = st.columns(4)
            with rr1:
                st.metric("是否通过", "是" if ok_flag else "否")
            with rr2:
                st.metric("检查文件数", str(checked) if checked is not None else "N/A")
            with rr3:
                st.metric("通过数量", str(ok_cnt) if ok_cnt is not None else "N/A")
            with rr4:
                st.metric("缺失文件数", str(miss) if miss is not None else "N/A")
        st.caption(f"来源文件(SSOT): `{cov_path.as_posix()}`")

        st.subheader("📅 周度证据积累进度（只读事实）")
        st.caption(
            "说明：基于 trading_plan_offline_eval_history 汇总 unique window_end 计数；"
            "用于判断 profitability_gate 距离 min_weeks 还差多少周。"
        )
        prog_path = Path("runtime_data") / "weekly_evidence_progress_last.json"
        prog = _try_read_json_dict(prog_path) or {}
        if not prog:
            st.info(f"暂无周度证据进度：{prog_path.as_posix()}")
        else:
            summ_p = prog.get("summary") if isinstance(prog.get("summary"), dict) else {}
            target = (prog.get("inputs") if isinstance(prog.get("inputs"), dict) else {}).get("min_weeks_target")
            p1, p2, p3 = st.columns(3)
            with p1:
                st.metric("去重窗口终点数", str(summ_p.get("unique_window_ends") or "-"))
            with p2:
                st.metric("距目标剩余周数", str(summ_p.get("weeks_remaining") or "-"))
            with p3:
                st.metric("目标周数", str(target) if target is not None else "-")
            st.caption(
                f"最近窗口终点={summ_p.get('latest_window_end')}，"
                f"最早窗口终点={summ_p.get('oldest_window_end')}"
            )
            st.caption(f"来源文件(SSOT): `{prog_path.as_posix()}`")

        st.subheader("🗓️ 周评审一键治理产物（只读事实）")
        st.caption(
            "说明：周评审任务会聚合生成 MarketEnv 权重校准策略、Walk-forward 治理统计、TradingPolicy tuning 等产物；"
            "本页仅展示回执索引与关键状态，不改变交易行为。"
        )
        wgr_path = Path("runtime_data") / "weekly_governance_review_last.json"
        wgr = _try_read_json_dict(wgr_path) or {}
        if not wgr:
            st.info(f"暂无周评审治理回执：{wgr_path.as_posix()}")
        else:
            status_w = str(wgr.get("status") or "N/A")
            window_end = str(wgr.get("window_end") or "")
            p1, p2, p3 = st.columns(3)
            with p1:
                st.metric("回执状态", _status_text(status_w))
            with p2:
                st.metric("窗口终点", window_end or "-")
            with p3:
                st.metric("生成时间（UTC）", _text_or_dash(wgr.get("generated_at")))
            wgr_results = wgr.get("results") if isinstance(wgr.get("results"), dict) else {}
            market_breadth = (
                wgr_results.get("market_breadth_crosscheck")
                if isinstance(wgr_results.get("market_breadth_crosscheck"), dict)
                else {}
            )
            if market_breadth:
                b1, b2, b3 = st.columns(3)
                with b1:
                    st.metric("市场广度三源", str(market_breadth.get("crosscheck_signal") or "N/A"))
                with b2:
                    st.metric("个股上涨占比", _format_metric_float(market_breadth.get("breadth")))
                with b3:
                    st.metric(
                        "方向(指数/板块/个股)",
                        "/".join(
                            [
                                str(market_breadth.get("index_direction") or "-"),
                                str(market_breadth.get("sector_direction") or "-"),
                                str(market_breadth.get("stock_direction") or "-"),
                            ]
                        ),
                    )
                risk_note = str(market_breadth.get("risk_note") or "").strip()
                if risk_note:
                    st.caption(f"市场广度提醒：{risk_note}；仅作周治理只读展示，不改变交易行为。")
                st.caption(
                    "S1 来源日期="
                    f"{market_breadth.get('source_trade_date') or market_breadth.get('as_of_date') or window_end or '-'}；"
                    f"不改变行为={ '是' if market_breadth.get('no_behavior_change', True) else '否' }；"
                    f"周报生成时间={wgr.get('generated_at') or '-'}"
                )
            stable_env_shadow = (
                wgr_results.get("stable_env_shadow_summary")
                if isinstance(wgr_results.get("stable_env_shadow_summary"), dict)
                else {}
            )
            if stable_env_shadow:
                sector_resonance = (
                    stable_env_shadow.get("sector_resonance")
                    if isinstance(stable_env_shadow.get("sector_resonance"), dict)
                    else {}
                )
                s1, s2, s3 = st.columns(3)
                with s1:
                    st.metric("S3环境影子", str(stable_env_shadow.get("stable_env_shadow_hint") or "N/A"))
                with s2:
                    st.metric("板块resonance连续分", str(sector_resonance.get("sector_heat_resonance_score") or "N/A"))
                with s3:
                    st.metric("行为改变", "否" if stable_env_shadow.get("no_behavior_change", True) else "需复核")
                st.caption(
                    "S3 摘要仅合并市场广度与板块共振连续事实作为只读复盘线索；"
                    "resonance_level / trend_phase 仅为历史诊断，不改变交易行为。"
                )
                st.caption(
                    "S3 来源日期="
                    f"{stable_env_shadow.get('as_of_date') or stable_env_shadow.get('window_end') or window_end or '-'}；"
                    f"不改变行为={ '是' if stable_env_shadow.get('no_behavior_change', True) else '否' }；"
                    f"周报生成时间={wgr.get('generated_at') or '-'}"
                )
            arts = wgr.get("artifacts") if isinstance(wgr.get("artifacts"), dict) else {}
            if arts:
                # Keep it compact: show a few key pointers.
                st.code(json.dumps(arts, ensure_ascii=False, indent=2)[:2000])
            st.caption(f"来源文件(SSOT): `{wgr_path.as_posix()}`")

        st.subheader("🕵️ 隐形主线扫描摘要（只读事实）")
        st.caption(
            "说明：只读扫描代码库中可能绕开 scheduler->trading_plan_generation_service 的调用点；"
            "用于反脑裂与治理告警，不改变交易行为。"
        )
        scan_path = Path("runtime_data") / "invisible_mainline_scan_last.json"
        scan = _try_read_json_dict(scan_path) or {}
        if not scan:
            st.info(f"暂无隐形主线扫描：{scan_path.as_posix()}")
        else:
            summ = scan.get("summary") if isinstance(scan.get("summary"), dict) else {}
            status = str(scan.get("status") or "N/A")
            suspicious = summ.get("suspicious_findings")
            total = summ.get("total_findings")
            s1, s2, s3 = st.columns(3)
            with s1:
                st.metric("扫描状态", _status_text(status))
            with s2:
                st.metric("可疑发现数", str(suspicious) if suspicious is not None else "N/A")
            with s3:
                st.metric("发现总数", str(total) if total is not None else "N/A")
            st.caption(f"来源文件(SSOT): `{scan_path.as_posix()}`")

        st.subheader("🧹 Import surface / scripts 依赖审计（只读事实）")
        st.caption(
            "说明：只读扫描生产链路代码中的 scripts 依赖与迁移期导入面依赖；"
            "用于去债与反脑裂治理，不改变交易行为。"
        )
        audit_path = Path("runtime_data") / "import_surface_audit_last.json"
        audit = _try_read_json_dict(audit_path) or {}
        if not audit:
            st.info(f"暂无审计报告：{audit_path.as_posix()}")
        else:
            summ_a = audit.get("summary") if isinstance(audit.get("summary"), dict) else {}
            status_a = str(audit.get("status") or "N/A")
            scripts_cnt = summ_a.get("scripts_import_findings")
            shim_cnt = summ_a.get("shim_import_findings")
            a1, a2, a3 = st.columns(3)
            with a1:
                st.metric("状态", _status_text(status_a))
            with a2:
                st.metric("脚本导入依赖数", str(scripts_cnt) if scripts_cnt is not None else "N/A")
            with a3:
                st.metric("shim 导入依赖数", str(shim_cnt) if shim_cnt is not None else "N/A")
            st.caption(f"来源文件(SSOT): `{audit_path.as_posix()}`")

        st.subheader("🔧 后台服务汇总")
        st.caption("这里看后台服务是否健康、是否频繁重启，以及最近一次异常落在什么服务。")
        st.write(f"运行中：{running}｜已停止：{stopped}｜异常：{error}｜总数：{len(services)}")

        if services:
            df = pd.DataFrame(services)
            if "status" in df.columns:
                df["状态(中文)"] = df["status"].apply(lambda x: _service_state_to_cn(str(x)))

            # Put real problems first: show a short, human-readable error summary.
            try:
                if "status" in df.columns:
                    bad = df[df["status"].astype(str).str.lower() == "error"]
                else:
                    bad = pd.DataFrame()
                if not bad.empty:
                    st.error("检测到后台服务异常（请优先处理下面这些）：")
                    preview = []
                    for _idx, row in bad.head(6).iterrows():
                        name = str(row.get("display_name") or row.get("service_id") or "")
                        msg = str(row.get("error_message") or "").strip()
                        preview.append({"服务": name, "错误": msg or "（无错误信息）"})
                    st.table(preview)
            except (RuntimeError, TypeError, ValueError, KeyError, AttributeError):
                pass

            preferred = [
                "service_id",
                "display_name",
                "status",
                "状态(中文)",
                "service_type",
                "restart_count",
                "last_start_time",
                "last_stop_time",
                "auto_start",
                "restart_policy",
                "error_message",
            ]
            cols = [c for c in preferred if c in df.columns]
            view = _humanize_service_dataframe(df[cols]).rename(columns=_SERVICE_OVERVIEW_COLUMN_LABELS)
            st.dataframe(view, use_container_width=True)
        else:
            st.info("暂无后台服务状态（可能尚未读取到正式 background_services 配置，或服务管理器不可用）。")

        st.divider()
        st.subheader("📋 模块详细状态")
        if orch_enabled:
            # Show the actual per-service state list (instead of the orchestration_status top-level keys).
            bad = {k: v for k, v in service_states.items() if str(v).lower() != "running"}
            if bad:
                st.warning(
                    f"编排器内存在未运行服务：{len(bad)}/{len(service_states)}。"
                    "（若这些服务本就不需要常驻，可忽略；若期望常驻，请检查后台服务管理/依赖。）"
                )
                st.write("未运行服务（预览）：" + "、".join(list(bad.keys())[:10]))
            for name, state in sorted(service_states.items(), key=lambda x: x[0]):
                _render_module_status(
                    str(name),
                    {
                        "service_state": str(state),
                        "healthy": str(state).lower() == "running",
                        "last_update": "N/A",
                    },
                )
        elif isinstance(all_status, dict) and all_status:
            st.info(
                "ServiceOrchestrator 编排状态已接入，但当前未启用/未注册服务（service_states 为空）。"
                '因此"模块状态"不会按 1/9 之类的误导性口径计算。'
            )
            with st.expander("查看原始 orchestration_status（调试用）", expanded=False):
                st.json(all_status)
        else:
            st.info("暂无模块状态信息（ServiceOrchestrator 未接入或返回空）。")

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
        st.subheader("🗂️ 周期工作台")
        st.caption(
            '说明：拆成"训练任务表"和"其他自动任务表"，统一展示正式 cron / 最近一次落盘结果 / 手工正式训练进度。'
            "只读 facts-only（事实文件），不在 UI 内发明任务状态，也不触发训练。"
        )
        schedule = get_data_update_schedule_config()
        history_entries = get_data_update_history_entries(limit=300)
        training_rows = _build_periodic_workbench_rows(schedule=schedule, history_entries=history_entries)
        active_training_tasks = [
            task
            for task in _load_active_training_tasks()
            if isinstance(task, dict) and str(task.get("status") or "").strip().lower() == "running"
        ]
        automation_rows = _build_periodic_non_training_workbench_rows(schedule=schedule, history_entries=history_entries)
        if not training_rows and not automation_rows:
            st.info("暂无周期工作台数据。")
            return

        training_name_map = {
            str(row.get("job_key") or ""): {
                "job_name_en": str(row.get("job_name_en") or "-"),
                "job_name_zh": str(row.get("job_name_zh") or "-"),
            }
            for row in training_rows
            if isinstance(row, dict)
        }
        if active_training_tasks:
            st.markdown("**当前运行中训练**")
            active_rows = []
            for task in active_training_tasks:
                name_row = training_name_map.get(str(task.get("job_key") or ""), {})
                active_rows.append(
                    {
                        "job_name_en": str(name_row.get("job_name_en") or task.get("job_key") or "-"),
                        "job_name_zh": str(name_row.get("job_name_zh") or task.get("job_key") or "-"),
                        "targets": ",".join(list(task.get("targets") or [])) or "-",
                        "active_traders": ",".join(list(task.get("active_traders") or [])) or "-",
                        "started_at_utc": _normalize_utc_text(task.get("started_at_utc")),
                        "progress_pct": _format_progress_pct(task.get("progress_pct")),
                        "eta": _format_eta_compact(task.get("eta_seconds")),
                        "last_event": str(task.get("last_event") or "-"),
                        "profile_summary": _summarize_active_training_profile(task),
                        "result_path": str(task.get("result_path") or "-"),
                    }
                )
            st.dataframe(
                pd.DataFrame(active_rows).rename(columns=_ACTIVE_TRAINING_COLUMN_LABELS),
                use_container_width=True,
                hide_index=True,
            )

        high_budget_row = next((row for row in training_rows if str(row.get("job_key")) == "rl_high_budget_training"), None)
        if isinstance(high_budget_row, dict) and str(high_budget_row.get("last_status") or "").lower() == "running":
            c1, c2, c3, c4 = st.columns(4)
            with c1:
                st.metric("手工训练进度", str(high_budget_row.get("progress_pct") or "-"))
            with c2:
                st.metric("手工训练预计剩余时间", str(high_budget_row.get("eta") or "-"))
            with c3:
                st.metric("当前状态", _status_text(high_budget_row.get("last_status")))
            with c4:
                st.metric("最近完成", str(high_budget_row.get("last_result_summary") or "-"))

        preferred = [
            "job_name_en",
            "job_name_zh",
            "business_meaning_zh",
            "frequency",
            "cron",
            "last_started_at",
            "last_finished_at",
            "last_status",
            "last_result_summary",
            "progress_pct",
            "eta",
            "artifact_path",
        ]
        rename = {
            "job_name_en": "英文名",
            "job_name_zh": "中文名",
            "business_meaning_zh": "业务意义",
            "frequency": "周期频率",
            "cron": "正式调度表达式",
            "last_started_at": "上次开始时间",
            "last_finished_at": "上次结束时间",
            "last_status": "上次结果",
            "last_result_summary": "结果摘要",
            "progress_pct": "整体进度",
            "eta": "预计剩余时间",
            "artifact_path": "结果文件",
        }
        st.markdown("**训练任务表**")
        if training_rows:
            df_training = pd.DataFrame(training_rows)
            show_cols = [c for c in preferred if c in df_training.columns]
            view = _humanize_periodic_workbench_dataframe(df_training[show_cols]).rename(columns=rename)
            st.dataframe(view, use_container_width=True, hide_index=True)
        else:
            st.info("暂无训练任务事实。")

        st.markdown("**其他自动任务表**")
        if automation_rows:
            df_auto = pd.DataFrame(automation_rows)
            show_cols = [c for c in preferred if c in df_auto.columns]
            view = _humanize_periodic_workbench_dataframe(df_auto[show_cols]).rename(columns=rename)
            st.dataframe(view, use_container_width=True, hide_index=True)
        else:
            st.info("暂无其他自动任务事实。")
        st.caption(
            '注：手工正式训练的"整体进度/预计剩余时间"来自 `runtime_data/tmp/rl_high_budget_training_progress_last.json`；'
            "当前运行中训练来自 `runtime_data/tmp/active_training_tasks.json`；"
            "其他自动任务以 `data_cache/data_update_history/` 的最近一次真实落盘为准。"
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
            from zinfra.config import mongo_settings, path_settings, redis_settings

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


def _service_state_to_cn(state: str) -> str:
    s = str(state or "").strip().lower()
    return {
        "running": "运行中",
        "starting": "启动中",
        "stopping": "停止中",
        "stopped": "已停止",
        "failed": "失败",
        "unknown": "未知",
    }.get(s, s or "未知")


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


def _format_uptime(seconds: int) -> str:
    if seconds < 0:
        return "N/A"
    if seconds < 60:
        return f"{seconds}秒"
    if seconds < 3600:
        m, s = divmod(seconds, 60)
        return f"{m}分{s}秒"
    if seconds < 86400:
        h, rem = divmod(seconds, 3600)
        m = rem // 60
        return f"{h}小时{m}分钟"
    d, rem = divmod(seconds, 86400)
    h = rem // 3600
    return f"{d}天{h}小时"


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
