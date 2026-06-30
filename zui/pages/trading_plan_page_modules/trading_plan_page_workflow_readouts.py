"""
文件路径：zui/pages/trading_plan_page_modules/trading_plan_page_workflow_readouts.py
文件名：trading_plan_page_workflow_readouts.py
文件职责：承接 TradingPlan 页面中工作流历史、同日计划对比、持仓与最终计划摘要的只读读板逻辑，减少主页面文件体积。
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from zservices.trading.trading_plan_generation_shared import (
    FORMAL_BASELINE_PLAN_FILE,
    FORMAL_DEFAULT_PLAN_FILE,
    FORMAL_FINAL_PLAN_FILE,
    describe_workflow_plan_file,
    resolve_existing_formal_team_plan_path,
)


def _try_read_json_dict(path: Path) -> dict[str, Any] | None:
    from zui.pages.trading_plan_page_modules.trading_plan_page_ssot_loaders import (
        _try_read_json_dict as _impl,
    )

    return _impl(path)


def _load_stock_name_map_for_ui() -> dict[str, str]:
    basic_dir = Path("trad_data") / "unified" / "raw" / "stock" / "basic"
    candidates = (
        [
            path
            for path in sorted(basic_dir.glob("stock_basic_*.csv"), reverse=True)
            if "test" not in path.name.lower()
        ]
        if basic_dir.exists()
        else []
    )
    if not candidates:
        fallback = Path("trad_data") / "unified" / "stock_basic.csv"
        candidates = [fallback] if fallback.exists() else []
    for path in candidates:
        try:
            df = pd.read_csv(path, usecols=lambda col: str(col) in {"ts_code", "symbol", "name"})
        except (OSError, UnicodeDecodeError, pd.errors.ParserError, ValueError):
            continue
        if df is None or df.empty or "name" not in df.columns:
            continue
        code_col = "ts_code" if "ts_code" in df.columns else "symbol" if "symbol" in df.columns else ""
        if not code_col:
            continue
        out: dict[str, str] = {}
        for row in df[[code_col, "name"]].dropna(subset=[code_col]).itertuples(index=False):
            code = str(getattr(row, code_col) or "").strip()
            name = str(row.name or "").strip()
            if code:
                out[code] = name
        if out:
            return out
    return {}


def _lookup_stock_name_for_ui(symbol: object, name_map: dict[str, str] | None) -> str:
    code = str(symbol or "").strip()
    if not code or not name_map:
        return ""
    if code in name_map:
        return str(name_map.get(code) or "").strip()
    short_code = code.split(".", 1)[0]
    return str(name_map.get(short_code) or "").strip()


def _format_file_mtime_text(path: Path) -> str:
    try:
        if not path.exists():
            return "更新时间缺失"
        return datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
    except (OSError, ValueError):
        return "更新时间缺失"


def _humanize_plan_action(action: object) -> str:
    text = str(action or "").strip().upper()
    mapping = {
        "CLEAR": "清仓",
        "REDUCE": "减仓",
        "ADD": "增仓",
        "NEW": "新建仓",
        "HOLD": "持有",
        "SELL": "卖出",
        "BUY": "买入",
    }
    return mapping.get(text, text or "待定")


def _infer_signal_action_for_display(signal: dict[str, Any]) -> str:
    current_position = _to_float_or_none(signal.get("current_position"))
    target_position = _to_float_or_none(signal.get("target_position"))
    current = float(current_position or 0.0)
    target = float(target_position or 0.0)
    epsilon = 1e-9
    if target <= epsilon:
        return "候选清仓（未进最终订单）" if current > epsilon else "观察"
    if current <= epsilon:
        return "候选买入（未进最终订单）"
    if target > current + epsilon:
        return "候选加仓（未进最终订单）"
    if target < current - epsilon:
        return "候选减仓（未进最终订单）"
    return "候选持有（未进最终订单）"


def _to_float_or_none(value: object) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _read_plan_generated_at_for_status(path: Path) -> str:
    payload = _try_read_json_dict(path)
    if not isinstance(payload, dict):
        return "生成时间缺失"
    plan_metadata = payload.get("plan_metadata") if isinstance(payload.get("plan_metadata"), dict) else {}
    generated_at = str(plan_metadata.get("generated_at") or "").strip()
    return generated_at or "生成时间缺失"


def _plan_file_fingerprint(path: Path) -> str | None:
    try:
        if not path.exists() or not path.is_file():
            return None
        return hashlib.sha1(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _resolve_default_effective_role(
    *,
    baseline_path: Path,
    final_path: Path,
    default_path: Path,
) -> str:
    default_fp = _plan_file_fingerprint(default_path)
    if default_fp is None:
        return "missing"
    baseline_fp = _plan_file_fingerprint(baseline_path)
    if baseline_fp is not None and default_fp == baseline_fp:
        return "baseline"
    final_fp = _plan_file_fingerprint(final_path)
    if final_fp is not None and default_fp == final_fp:
        return "final"
    return "default"


def _iter_workflow_plan_date_dirs(plan_root: Path) -> list[tuple[str, Path]]:
    out: list[tuple[str, Path]] = []
    if not plan_root.exists() or not plan_root.is_dir():
        return out
    for date_dir in sorted([item for item in plan_root.iterdir() if item.is_dir()]):
        date_str = str(date_dir.name or "").strip()
        try:
            date.fromisoformat(date_str)
        except ValueError:
            continue
        out.append((date_str, date_dir))
    return out


def _resolve_next_trading_day_for_display(as_of_date: str) -> str:
    day = str(as_of_date or "").strip()
    if not day:
        return ""

    try:
        from zservices.trading.calendar_service import get_calendar_service

        current = date.fromisoformat(day)
        trading_days = get_calendar_service().get_trading_dates(
            (current + timedelta(days=1)).isoformat(),
            (current + timedelta(days=14)).isoformat(),
        )
    except (ImportError, RuntimeError, TypeError, ValueError, AttributeError):
        try:
            current = date.fromisoformat(day)
        except ValueError:
            return day
        probe = current + timedelta(days=1)
        while probe.weekday() >= 5:
            probe += timedelta(days=1)
        return probe.isoformat()

    return str(trading_days[0] or "").strip() if trading_days else day


def _resolve_today_workflow_plan_source_dir(
    *,
    plan_root: Path,
    today_str: str,
) -> tuple[str | None, Path | None]:
    expected_today_dir = plan_root / today_str
    if expected_today_dir.exists() and expected_today_dir.is_dir():
        if resolve_existing_formal_team_plan_path(expected_today_dir, include_baseline=True) is not None:
            return today_str, expected_today_dir

    for source_as_of_date, source_dir in reversed(_iter_workflow_plan_date_dirs(plan_root)):
        if source_as_of_date >= today_str:
            continue
        if resolve_existing_formal_team_plan_path(source_dir, include_baseline=True) is None:
            continue
        if _resolve_next_trading_day_for_display(source_as_of_date) == today_str:
            return source_as_of_date, source_dir
    return None, None


def _resolve_data_update_history_dir_for_ui() -> Path:
    try:
        from zservices.jobs.data_update_scheduler.defaults import resolve_history_dir

        history_dir = Path(str(resolve_history_dir())).expanduser()
        if not history_dir.is_absolute():
            return (Path.cwd() / history_dir).resolve()
        return history_dir
    except (ImportError, OSError, RuntimeError, TypeError, ValueError):
        return (Path.cwd() / "data_cache" / "data_update_history").resolve()


def _parse_iso_datetime_or_none(value: object) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _task_history_time_key(payload: dict[str, Any]) -> str:
    for key in ("completed_at", "started_at", "created_at"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _build_latest_task_fact_for_as_of_date(
    *,
    history_dir: Path,
    as_of_date: str,
    task_type: str,
    workflow_prefix: str | None = None,
) -> dict[str, Any] | None:
    if not history_dir.exists() or not history_dir.is_dir():
        return None
    latest: dict[str, Any] | None = None
    latest_key = ""
    for path in sorted(history_dir.glob("*.json")):
        payload = _try_read_json_dict(path)
        if not isinstance(payload, dict):
            continue
        if str(payload.get("task_type") or "").strip() != task_type:
            continue
        metadata = payload.get("metadata")
        if not isinstance(metadata, dict):
            continue
        if str(metadata.get("as_of_date") or "").strip() != as_of_date:
            continue
        workflow_id = str(metadata.get("workflow_id") or "").strip()
        if workflow_prefix and not workflow_id.startswith(workflow_prefix):
            continue
        payload_key = _task_history_time_key(payload)
        if latest is None or payload_key >= latest_key:
            latest = dict(payload)
            latest["_history_file"] = path.name
            latest_key = payload_key
    return latest


def _build_today_formal_plan_history_status(
    *,
    as_of_date: str,
    formal_plan_path: Path | None,
) -> dict[str, Any]:
    history_dir = _resolve_data_update_history_dir_for_ui()
    latest_daily_export = _build_latest_task_fact_for_as_of_date(
        history_dir=history_dir,
        as_of_date=as_of_date,
        task_type="trader_plan_export",
        workflow_prefix="daily_workflow_",
    )
    latest_export = _build_latest_task_fact_for_as_of_date(
        history_dir=history_dir,
        as_of_date=as_of_date,
        task_type="trader_plan_export",
    )
    formal_exists = formal_plan_path is not None
    daily_status = str((latest_daily_export or {}).get("status") or "").strip().lower()
    latest_status = str((latest_export or {}).get("status") or "").strip().lower()
    daily_completed_at = str((latest_daily_export or {}).get("completed_at") or "").strip()
    latest_completed_at = str((latest_export or {}).get("completed_at") or "").strip()
    daily_completed_dt = _parse_iso_datetime_or_none(daily_completed_at)
    latest_completed_dt = _parse_iso_datetime_or_none(latest_completed_at)
    plan_mtime_dt: datetime | None = None
    if formal_plan_path is not None:
        try:
            plan_mtime_dt = datetime.fromtimestamp(formal_plan_path.stat().st_mtime, tz=timezone.utc)
        except (OSError, ValueError):
            plan_mtime_dt = None
    recovered_after_failed_daily = (
        formal_exists
        and daily_status == "failed"
        and (
            (latest_status == "completed" and daily_completed_dt is not None and latest_completed_dt is not None and latest_completed_dt > daily_completed_dt)
            or (daily_completed_dt is not None and plan_mtime_dt is not None and plan_mtime_dt > daily_completed_dt)
        )
    )
    if not formal_exists:
        status_kind = "missing"
        banner_level = "error"
        banner_text = "今日正式计划缺失。以下内容仅为历史计划，不可当作今日交易依据。"
    elif recovered_after_failed_daily:
        status_kind = "recovered_after_failed_daily_workflow"
        banner_level = "warning"
        banner_text = "今日正式计划已存在，但当日日工作流主任务曾失败；当前文件属于后补恢复，使用前应先核对任务历史。"
    elif daily_status == "failed":
        status_kind = "formal_exists_but_daily_workflow_failed"
        banner_level = "warning"
        banner_text = "今日正式计划文件已存在，但最近一次当日日工作流计划导出仍显示失败；请先核对任务历史与生成时间。"
    else:
        status_kind = "ready"
        banner_level = "success"
        banner_text = "今日正式计划已存在，当前未发现当日日工作流计划导出的失败留痕。"
    return {
        "history_dir_path": history_dir.as_posix(),
        "latest_daily_workflow_trader_plan_export_status": daily_status,
        "latest_daily_workflow_trader_plan_export_task_id": str((latest_daily_export or {}).get("task_id") or ""),
        "latest_daily_workflow_trader_plan_export_completed_at": daily_completed_at,
        "latest_daily_workflow_trader_plan_export_error_message": str((latest_daily_export or {}).get("error_message") or ""),
        "latest_trader_plan_export_status": latest_status,
        "latest_trader_plan_export_task_id": str((latest_export or {}).get("task_id") or ""),
        "latest_trader_plan_export_completed_at": latest_completed_at,
        "latest_trader_plan_export_error_message": str((latest_export or {}).get("error_message") or ""),
        "today_formal_plan_status_kind": status_kind,
        "today_formal_plan_banner_level": banner_level,
        "today_formal_plan_banner_text": banner_text,
    }


def _build_formal_plan_status_for_as_of_date(
    *,
    plan_root: Path,
    as_of_date: str,
) -> dict[str, Any]:
    day = str(as_of_date or "").strip()
    if not day:
        return {
            "current_formal_exists": False,
            "today_formal_plan_status_kind": "missing",
            "today_formal_plan_banner_level": "error",
            "today_formal_plan_banner_text": "计划日期缺失，无法判断正式计划状态。",
        }
    plan_dir = plan_root / day
    formal_plan_path = (
        resolve_existing_formal_team_plan_path(plan_dir, include_baseline=True)
        if plan_dir.exists() and plan_dir.is_dir()
        else None
    )
    status = _build_today_formal_plan_history_status(
        as_of_date=day,
        formal_plan_path=formal_plan_path,
    )
    status["current_formal_exists"] = formal_plan_path is not None
    status["current_formal_plan_file"] = formal_plan_path.name if formal_plan_path is not None else ""
    return status


def _build_today_workflow_plan_status(*, plan_root: Path, today: date | None = None) -> dict[str, Any]:
    today_date = today or datetime.now().date()
    today_str = today_date.isoformat()
    expected_today_dir = plan_root / today_str
    source_as_of_date, resolved_plan_dir = _resolve_today_workflow_plan_source_dir(
        plan_root=plan_root,
        today_str=today_str,
    )
    status_dir = resolved_plan_dir if resolved_plan_dir is not None else (plan_root / "__missing_today_plan__")
    baseline_path = status_dir / FORMAL_BASELINE_PLAN_FILE
    final_path = status_dir / FORMAL_FINAL_PLAN_FILE
    formal_plan_path = resolve_existing_formal_team_plan_path(status_dir, include_baseline=True)

    baseline_exists = baseline_path.exists()
    final_exists = final_path.exists()
    formal_exists = formal_plan_path is not None
    history_as_of_date = str(source_as_of_date or today_str)
    history_status = _build_today_formal_plan_history_status(
        as_of_date=history_as_of_date,
        formal_plan_path=formal_plan_path,
    )
    if formal_exists and source_as_of_date and source_as_of_date != today_str:
        if str(history_status.get("today_formal_plan_banner_level") or "").strip().lower() == "success":
            history_status["today_formal_plan_banner_text"] = (
                f"今日执行计划已存在，来源快照日为 {source_as_of_date}；"
                "这是按 as_of_date 生成的 T+1 正式计划。"
            )
    effective_role = "missing"
    if formal_plan_path is not None:
        described_role = str(describe_workflow_plan_file(formal_plan_path.name).get("role") or "missing")
        if formal_plan_path.name == FORMAL_DEFAULT_PLAN_FILE:
            resolved_default_role = _resolve_default_effective_role(
                baseline_path=baseline_path,
                final_path=final_path,
                default_path=formal_plan_path,
            )
            if resolved_default_role in {"baseline", "final"}:
                effective_role = resolved_default_role
            else:
                effective_role = "formal_default_entry"
        else:
            effective_role = described_role
    effective_role_label_map = {
        "baseline": "baseline（当前正式计划与基础计划一致）",
        "final": "final（当前正式计划）",
        "formal_default_entry": "正式入口（default，指向当前正式计划）",
        "missing": "缺失（当前正式计划入口未生成）",
    }
    return {
        "date": today_str,
        "today_dir_exists": expected_today_dir.exists() and expected_today_dir.is_dir(),
        "today_dir_path": expected_today_dir.as_posix(),
        "resolved_plan_dir_path": resolved_plan_dir.as_posix() if resolved_plan_dir is not None else "",
        "resolved_source_as_of_date": str(source_as_of_date or ""),
        "baseline_exists": baseline_exists or (formal_exists and not baseline_exists),
        "baseline_generated_at": (
            _read_plan_generated_at_for_status(baseline_path)
            if baseline_exists
            else _read_plan_generated_at_for_status(formal_plan_path)
            if formal_plan_path is not None
            else "未生成"
        ),
        "baseline_source_role": "baseline" if baseline_exists else "default_alias" if formal_exists else "missing",
        "final_exists": final_exists,
        "final_generated_at": _read_plan_generated_at_for_status(final_path) if final_exists else "未生成",
        "default_exists": formal_exists,
        "default_generated_at": _read_plan_generated_at_for_status(formal_plan_path) if formal_plan_path is not None else "未生成",
        "current_formal_exists": formal_exists,
        "current_formal_generated_at": _read_plan_generated_at_for_status(formal_plan_path) if formal_plan_path is not None else "未生成",
        "current_formal_plan_file": formal_plan_path.name if formal_plan_path is not None else "",
        "current_formal_plan_role": effective_role,
        "current_formal_plan_role_label": effective_role_label_map.get(
            effective_role,
            effective_role_label_map["missing"],
        ),
        "baseline_status_text": (
            f"今日基础计划已生成（来源快照日 {source_as_of_date}）"
            if (baseline_exists or formal_exists) and source_as_of_date
            else "今日基础计划已生成"
            if (baseline_exists or formal_exists)
            else "今日基础计划未生成"
        ),
        "final_status_text": (
            f"今日最终计划已生成（来源快照日 {source_as_of_date}）"
            if final_exists and source_as_of_date
            else "今日最终计划已生成"
            if final_exists
            else "今日最终计划未生成"
        ),
        "default_status_text": (
            f"今日正式计划入口已生成（来源快照日 {source_as_of_date}）"
            if formal_exists and source_as_of_date
            else "今日正式计划入口已生成"
            if formal_exists
            else "今日正式计划入口未生成"
        ),
        **history_status,
    }


def _build_distribution_plan_adjustment_readout(
    *,
    plan_date: str,
    payload: dict[str, Any] | None,
) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {
            "available": False,
            "status_label": "未生成",
            "status_reason": "该日期暂无盘前修订留痕。",
        }

    as_of_date = str(payload.get("as_of_date") or "").strip()
    if as_of_date and as_of_date != str(plan_date):
        return {
            "available": False,
            "status_label": "日期不匹配",
            "status_reason": (
                f"当前找到的盘前修订留痕属于 {as_of_date}，不是 {plan_date}；"
                f"这通常表示 {plan_date} 当天没有独立修订留痕，或留痕尚未生成。"
            ),
        }

    adjustment_raw = payload.get("distribution_plan_adjustment")
    adjustment = adjustment_raw if isinstance(adjustment_raw, dict) else {}
    diff_summary = adjustment.get("diff_summary") if isinstance(adjustment.get("diff_summary"), dict) else {}
    blocked_rows = diff_summary.get("blocked_buy_rows") if isinstance(diff_summary.get("blocked_buy_rows"), list) else []
    reduced_rows = diff_summary.get("reduced_held_rows") if isinstance(diff_summary.get("reduced_held_rows"), list) else []
    removed_order_symbols = (
        diff_summary.get("removed_order_symbols")
        if isinstance(diff_summary.get("removed_order_symbols"), list)
        else []
    )
    reason_summary = adjustment.get("reason_summary") if isinstance(adjustment.get("reason_summary"), list) else []
    plan_paths = payload.get("plan_paths") if isinstance(payload.get("plan_paths"), dict) else {}
    status = str(adjustment.get("adjustment_status") or payload.get("status") or "unknown").strip()
    usage_boundary = str(adjustment.get("usage_boundary") or payload.get("usage_boundary") or "research_only").strip()
    status_label_map = {
        "baseline_only": "仅保留基础计划",
        "final_generated_research_only": "已生成 research-only 最终计划",
        "final_applied_formal": "已正式切换到最终计划",
        "failed_closed_to_baseline": "fail-closed 回退到基础计划",
    }
    if usage_boundary == "formal_candidate" and status == "final_generated_research_only":
        status_label_map["final_generated_research_only"] = "已生成 formal-candidate 最终计划"
    return {
        "available": True,
        "status": status,
        "status_label": status_label_map.get(status, status or "未知"),
        "status_reason": "；".join(str(item) for item in reason_summary if str(item).strip()) or "无额外原因摘要",
        "adjusted_count": int(len(adjustment.get("adjusted_symbols") or [])),
        "blocked_count": int(len(adjustment.get("blocked_symbols") or [])),
        "reduced_held_count": int(len(reduced_rows)),
        "removed_order_count": int(len(removed_order_symbols)),
        "generated_at": str(adjustment.get("generated_at") or payload.get("generated_at") or "生成时间缺失"),
        "research_only": bool(payload.get("research_only", True)),
        "formal_use_allowed": bool(payload.get("formal_use_allowed")),
        "usage_boundary": usage_boundary,
        "baseline_plan_path": str(adjustment.get("baseline_plan_path") or plan_paths.get("baseline_plan_path") or ""),
        "final_plan_path": str(adjustment.get("final_plan_path") or plan_paths.get("final_plan_path") or ""),
        "default_plan_path_after_apply": str(
            adjustment.get("default_plan_path_after_apply") or plan_paths.get("default_plan_path_after_apply") or ""
        ),
        "default_plan_file_path": str(plan_paths.get("default_plan_file_path") or ""),
        "blocked_rows": [dict(item) for item in blocked_rows if isinstance(item, dict)][:10],
        "reduced_rows": [dict(item) for item in reduced_rows if isinstance(item, dict)][:10],
        "removed_order_symbols": [str(item) for item in removed_order_symbols if str(item).strip()][:20],
        "snapshot_path": str(payload.get("_snapshot_path") or ""),
    }


def _build_distribution_t_track_formal_pre_review_readout(
    *,
    plan_date: str,
    payload: dict[str, Any] | None,
) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {
            "available": False,
            "status_reason": "今天没读到 T轨 手动入口预检卡。09:00 自动正式修订仍照常运行；只是当前不建议从页面放开手动 formal 入口。",
        }

    as_of_date = str(payload.get("as_of_date") or "").strip()
    if as_of_date and as_of_date != str(plan_date):
        return {
            "available": False,
            "status_reason": f"当前这张手动入口预检卡属于 {as_of_date}，不是 {plan_date}，今天不拿它做手动补跑判断。",
        }

    review_summary = payload.get("review_summary") if isinstance(payload.get("review_summary"), dict) else {}
    readiness_checks = payload.get("readiness_checks") if isinstance(payload.get("readiness_checks"), dict) else {}
    candidate_preview = (
        readiness_checks.get("formal_candidate_preview")
        if isinstance(readiness_checks.get("formal_candidate_preview"), dict)
        else {}
    )
    active_preview = (
        readiness_checks.get("formal_active_preview")
        if isinstance(readiness_checks.get("formal_active_preview"), dict)
        else {}
    )
    blocking_reasons = [
        str(item).strip()
        for item in (review_summary.get("blocking_reasons") if isinstance(review_summary.get("blocking_reasons"), list) else [])
        if str(item).strip()
    ]
    return {
        "available": True,
        "review_status": str(review_summary.get("review_status") or payload.get("status") or "unknown"),
        "recommended_usage_boundary": str(review_summary.get("recommended_usage_boundary") or "research_only"),
        "formal_candidate_ready": bool(review_summary.get("formal_candidate_ready")),
        "formal_active_ready": bool(review_summary.get("formal_active_ready")),
        "manual_signoff_required": bool(review_summary.get("manual_signoff_required")),
        "summary_line": str(review_summary.get("summary_line") or ""),
        "human_read_focus": "09:00 自动正式修订入口已在生产链固定运行；这张卡只说明页面手动补跑入口能不能放开。",
        "human_read_boundary": "它不是给 09:00 自动入口签字；手动入口仍受 pre-review、签出字段和执行端降级护栏约束。",
        "blocking_reasons_text": "、".join(blocking_reasons) if blocking_reasons else "无",
        "candidate_preview_status": str(candidate_preview.get("status") or "-"),
        "candidate_preview_adjustment_status": str(candidate_preview.get("adjustment_status") or "-"),
        "active_preview_status": str(active_preview.get("status") or "-"),
        "active_preview_adjustment_status": str(active_preview.get("adjustment_status") or "-"),
        "generated_at": str(payload.get("generated_at") or "生成时间缺失"),
        "snapshot_path": str(payload.get("_snapshot_path") or ""),
    }


def _load_current_holdings_readout() -> dict[str, Any]:
    snap_path = Path("runtime_data") / "accounting" / "account_snapshot_last.json"
    snap = _try_read_json_dict(snap_path) or {}
    status = str(snap.get("status") or "missing").strip().lower()
    positions = snap.get("positions") if isinstance(snap.get("positions"), dict) else {}
    name_map = _load_stock_name_map_for_ui()

    rows: list[dict[str, Any]] = []
    for symbol, payload in positions.items():
        if not isinstance(payload, dict):
            continue
        seat_holdings = payload.get("seat_holdings") if isinstance(payload.get("seat_holdings"), list) else []
        primary = seat_holdings[0] if seat_holdings and isinstance(seat_holdings[0], dict) else {}
        rows.append(
            {
                "symbol": str(symbol or "").strip(),
                "name": _lookup_stock_name_for_ui(symbol, name_map),
                "shares": float(primary.get("shares_total") or payload.get("shares") or 0.0),
                "sellable_shares": float(primary.get("sellable_shares") or 0.0),
                "avg_cost": primary.get("avg_cost"),
                "owner_trader": str(primary.get("owner_trader") or primary.get("seat_id") or "-"),
            }
        )
    rows.sort(key=lambda row: str(row.get("symbol") or ""))

    return {
        "status": status,
        "as_of_date": str(snap.get("as_of_date") or ""),
        "updated_at": _format_file_mtime_text(snap_path),
        "cash": snap.get("cash"),
        "current_portfolio_value": snap.get("current_portfolio_value"),
        "row_count": len(rows),
        "rows": rows,
        "source_path": snap_path.as_posix(),
    }


def _load_account_snapshot_summary_readout() -> dict[str, Any]:
    snap_path = Path("runtime_data") / "accounting" / "account_snapshot_last.json"
    snap = _try_read_json_dict(snap_path) or {}
    status = str(snap.get("status") or "missing").strip().lower()
    positions = snap.get("positions") if isinstance(snap.get("positions"), dict) else {}
    evidence = snap.get("evidence") if isinstance(snap.get("evidence"), dict) else {}
    seat_symbols = (
        evidence.get("seat_holdings_symbols")
        if isinstance(evidence.get("seat_holdings_symbols"), list)
        else []
    )

    try:
        cash_value = float(snap.get("cash") or 0.0)
    except (TypeError, ValueError, OverflowError):
        cash_value = 0.0
    try:
        total_value = float(snap.get("current_portfolio_value") or 0.0)
    except (TypeError, ValueError, OverflowError):
        total_value = 0.0

    holding_value = max(total_value - cash_value, 0.0)
    anomaly = (
        status == "ok"
        and not positions
        and cash_value <= 0.0
        and total_value <= 0.0
        and bool(seat_symbols)
    )
    anomaly_message = (
        "当前正式账户快照显示空仓且现金为 0，但 paper/accounting 历史事件里仍存在过往成交股票。"
        '这更像上游 paper/accounting 快照异常或回放异常，不能直接理解成"前几天已全部正常卖完"。'
        if anomaly
        else ""
    )

    return {
        "status": status,
        "as_of_date": str(snap.get("as_of_date") or ""),
        "updated_at": _format_file_mtime_text(snap_path),
        "cash": cash_value,
        "total_value": total_value,
        "holding_value": holding_value,
        "position_count": len(positions),
        "source_path": snap_path.as_posix(),
        "paper_trading_status": str(evidence.get("paper_trading_status") or ""),
        "paper_window_end": str(evidence.get("paper_window_end") or ""),
        "seat_holdings_symbol_count": len(seat_symbols),
        "has_zero_asset_anomaly": anomaly,
        "anomaly_message": anomaly_message,
    }


def _build_final_plan_summary_rows(full_plan: dict[str, Any]) -> list[dict[str, Any]]:
    trading_plan = full_plan.get("trading_plan") if isinstance(full_plan.get("trading_plan"), dict) else {}
    signals = full_plan.get("signals") if isinstance(full_plan.get("signals"), list) else []
    orders = trading_plan.get("orders") if isinstance(trading_plan.get("orders"), list) else []
    name_map = _load_stock_name_map_for_ui()

    signal_map: dict[str, dict[str, Any]] = {}
    for row in signals:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        signal_map[symbol] = row

    order_map: dict[str, dict[str, Any]] = {}
    for row in orders:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        order_map[symbol] = row

    symbols = sorted(set(signal_map.keys()) | set(order_map.keys()))
    rows: list[dict[str, Any]] = []
    for symbol in symbols:
        signal = signal_map.get(symbol) if isinstance(signal_map.get(symbol), dict) else {}
        order = order_map.get(symbol) if isinstance(order_map.get(symbol), dict) else {}
        action = _humanize_plan_action(order.get("action_type") or order.get("action"))
        if action == "待定":
            action = _infer_signal_action_for_display(signal)
        rows.append(
            {
                "symbol": symbol,
                "name": _lookup_stock_name_for_ui(symbol, name_map),
                "owner_trader": str(
                    next(
                        (
                            value
                            for value in (
                                order.get("owner_trader"),
                                signal.get("owner_trader"),
                                "-",
                            )
                            if value is not None and value != ""
                        ),
                        "-",
                    )
                ),
                "action": action,
                "target_position": signal.get("target_position"),
                "value": next(
                    (
                        value
                        for value in (order.get("value"), signal.get("planned_value"))
                        if value is not None and value != ""
                    ),
                    None,
                ),
                "quantity": next(
                    (
                        value
                        for value in (order.get("quantity"), signal.get("planned_quantity"))
                        if value is not None and value != ""
                    ),
                    None,
                ),
            }
        )
    action_rank = {
        "新建仓": 0,
        "买入": 0,
        "增仓": 1,
        "减仓": 2,
        "清仓": 3,
        "卖出": 3,
        "持有": 8,
        "观察": 9,
    }
    rows.sort(key=lambda row: (action_rank.get(str(row.get("action") or ""), 99), str(row.get("symbol") or "")))
    return rows


def _build_executable_order_summary_rows(full_plan: dict[str, Any]) -> list[dict[str, Any]]:
    trading_plan = full_plan.get("trading_plan") if isinstance(full_plan.get("trading_plan"), dict) else {}
    signals = full_plan.get("signals") if isinstance(full_plan.get("signals"), list) else []
    orders = trading_plan.get("orders") if isinstance(trading_plan.get("orders"), list) else []
    name_map = _load_stock_name_map_for_ui()
    signal_map: dict[str, dict[str, Any]] = {}
    for row in signals:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip()
        if symbol:
            signal_map[symbol] = row

    rows: list[dict[str, Any]] = []
    for order in orders:
        if not isinstance(order, dict):
            continue
        symbol = str(order.get("symbol") or "").strip()
        if not symbol:
            continue
        signal = signal_map.get(symbol) if isinstance(signal_map.get(symbol), dict) else {}
        rows.append(
            {
                "symbol": symbol,
                "name": _lookup_stock_name_for_ui(symbol, name_map),
                "owner_trader": str(order.get("owner_trader") or signal.get("owner_trader") or "-"),
                "action": _humanize_plan_action(order.get("action_type") or order.get("action")),
                "value": order.get("value"),
                "quantity": order.get("quantity", order.get("shares")),
            }
        )

    action_rank = {
        "新建仓": 0,
        "买入": 0,
        "增仓": 1,
        "减仓": 2,
        "清仓": 3,
        "卖出": 3,
        "持有": 8,
    }
    rows.sort(key=lambda row: (action_rank.get(str(row.get("action") or ""), 99), str(row.get("symbol") or "")))
    return rows


def _build_same_day_plan_file_row(
    *,
    plan_date: str,
    file_name: str,
    path: Path,
    raw_plan: dict[str, Any],
) -> dict[str, Any]:
    desc = describe_workflow_plan_file(file_name)
    plan_metadata = raw_plan.get("plan_metadata") if isinstance(raw_plan.get("plan_metadata"), dict) else {}
    signals = raw_plan.get("signals") if isinstance(raw_plan.get("signals"), list) else []
    trading_plan = raw_plan.get("trading_plan") if isinstance(raw_plan.get("trading_plan"), dict) else {}
    positive_signal_count = 0
    for row in signals:
        if not isinstance(row, dict):
            continue
        target_position = _to_float_or_none(row.get("target_position"))
        if target_position is not None and target_position > 0.0:
            positive_signal_count += 1
    orders = trading_plan.get("orders") if isinstance(trading_plan.get("orders"), list) else []
    return {
        "date": str(plan_date),
        "role": str(desc.get("role") or ""),
        "display_label": str(desc.get("display_label") or file_name),
        "display_label_with_counts": (
            f"{str(desc.get('display_label') or file_name)}"
            f"｜正式订单{int(len(orders))}｜信号{int(len(signals))}"
        ),
        "file_name": str(file_name),
        "path": str(path.as_posix()),
        "generated_at": str(plan_metadata.get("generated_at") or "生成时间缺失"),
        "signal_count": int(len(signals)),
        "positive_signal_count": int(positive_signal_count),
        "order_count": int(len(orders)),
        "total_order_value": _to_float_or_none(trading_plan.get("total_value")),
    }


def _build_signal_target_map(raw_plan: dict[str, Any] | None) -> dict[str, float]:
    if not isinstance(raw_plan, dict):
        return {}
    signals = raw_plan.get("signals") if isinstance(raw_plan.get("signals"), list) else []
    out: dict[str, float] = {}
    for row in signals:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        target_position = _to_float_or_none(row.get("target_position"))
        if target_position is None:
            continue
        out[symbol] = float(target_position)
    return out


def _fingerprint_jsonable_plan(raw_plan: dict[str, Any] | None) -> str | None:
    if not isinstance(raw_plan, dict):
        return None
    try:
        return hashlib.sha1(
            json.dumps(raw_plan, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
    except (TypeError, ValueError, OverflowError):
        return None


def _resolve_same_day_compare_baseline_plan(
    raw_by_role: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any] | None, str]:
    baseline_plan = raw_by_role.get("baseline")
    if isinstance(baseline_plan, dict):
        return baseline_plan, "baseline"

    default_plan = raw_by_role.get("formal_default_entry")
    if not isinstance(default_plan, dict):
        return None, "missing"

    final_fp = _fingerprint_jsonable_plan(raw_by_role.get("final"))
    default_fp = _fingerprint_jsonable_plan(default_plan)
    if final_fp and default_fp and final_fp == default_fp:
        return None, "default_points_to_final"
    return default_plan, "default_alias"


def _build_computed_signal_diff_rows(
    *,
    baseline_plan: dict[str, Any] | None,
    final_plan: dict[str, Any] | None,
    compare_target_label: str = "final",
) -> list[dict[str, Any]]:
    baseline_targets = _build_signal_target_map(baseline_plan)
    final_targets = _build_signal_target_map(final_plan)
    symbols = sorted(set(baseline_targets.keys()) | set(final_targets.keys()))
    rows: list[dict[str, Any]] = []
    for symbol in symbols:
        before = float(baseline_targets.get(symbol, 0.0))
        after = float(final_targets.get(symbol, 0.0))
        if abs(before - after) < 1e-12:
            continue
        if before <= 0.0 < after:
            change_type = "新增候选"
        elif before > 0.0 and after <= 0.0:
            change_type = "降到0" if compare_target_label == "final" else f"在{compare_target_label}里降到0"
        elif after < before:
            change_type = "下调仓位"
        else:
            change_type = "上调仓位"
        rows.append(
            {
                "变化类型": change_type,
                "symbol": symbol,
                "调整前目标仓位": before,
                "调整后目标仓位": after,
                "变化幅度": float(after - before),
                "来源": f"baseline_vs_{compare_target_label}_computed",
            }
        )
    return rows


def _build_same_day_workflow_plan_compare_readout(
    *,
    plan_root: Path,
    plan_date: str,
    adjustment_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    date_dir = plan_root / str(plan_date)
    if not date_dir.exists() or not date_dir.is_dir():
        return {
            "available": False,
            "status_reason": f"{plan_date} 目录不存在。",
            "plan_rows": [],
            "diff_rows": [],
        }

    file_rows: list[dict[str, Any]] = []
    raw_by_role: dict[str, dict[str, Any]] = {}
    for path in sorted([item for item in date_dir.iterdir() if item.is_file() and item.suffix.lower() == ".json"]):
        raw_plan = _try_read_json_dict(path)
        if not isinstance(raw_plan, dict):
            continue
        row = _build_same_day_plan_file_row(
            plan_date=str(plan_date),
            file_name=path.name,
            path=path,
            raw_plan=raw_plan,
        )
        file_rows.append(row)
        role = str(row.get("role") or "")
        if role and role not in raw_by_role:
            raw_by_role[role] = raw_plan

    file_rows.sort(
        key=lambda item: (
            int(
                describe_workflow_plan_file(str(item.get("file_name") or "")).get("sort_priority")
                if describe_workflow_plan_file(str(item.get("file_name") or "")).get("sort_priority") is not None
                else 99
            ),
            str(item.get("file_name") or ""),
        )
    )

    diff_rows: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    adjustment = (
        adjustment_payload.get("distribution_plan_adjustment")
        if isinstance(adjustment_payload, dict)
        and isinstance(adjustment_payload.get("distribution_plan_adjustment"), dict)
        else {}
    )
    diff_summary = adjustment.get("diff_summary") if isinstance(adjustment.get("diff_summary"), dict) else {}
    blocked_rows = diff_summary.get("blocked_buy_rows") if isinstance(diff_summary.get("blocked_buy_rows"), list) else []
    reduced_rows = diff_summary.get("reduced_held_rows") if isinstance(diff_summary.get("reduced_held_rows"), list) else []
    removed_order_symbols = (
        diff_summary.get("removed_order_symbols")
        if isinstance(diff_summary.get("removed_order_symbols"), list)
        else []
    )
    covered_symbols: set[str] = set()

    for row in blocked_rows:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        covered_symbols.add(symbol)
        key = ("阻断新买", symbol)
        seen_keys.add(key)
        before = _to_float_or_none(row.get("before_target_position"))
        after = _to_float_or_none(row.get("after_target_position"))
        diff_rows.append(
            {
                "变化类型": "阻断新买",
                "symbol": symbol,
                "调整前目标仓位": before,
                "调整后目标仓位": after,
                "变化幅度": (after - before) if before is not None and after is not None else None,
                "来源": "distribution_plan_adjustment",
            }
        )

    for row in reduced_rows:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        covered_symbols.add(symbol)
        key = ("下调持仓", symbol)
        seen_keys.add(key)
        before = _to_float_or_none(row.get("before_target_position"))
        after = _to_float_or_none(row.get("after_target_position"))
        diff_rows.append(
            {
                "变化类型": "下调持仓",
                "symbol": symbol,
                "调整前目标仓位": before,
                "调整后目标仓位": after,
                "变化幅度": (after - before) if before is not None and after is not None else None,
                "来源": "distribution_plan_adjustment",
            }
        )

    for symbol_raw in removed_order_symbols:
        symbol = str(symbol_raw or "").strip()
        if not symbol:
            continue
        key = ("移除订单", symbol)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        diff_rows.append(
            {
                "变化类型": "移除订单",
                "symbol": symbol,
                "调整前目标仓位": None,
                "调整后目标仓位": None,
                "变化幅度": None,
                "来源": "distribution_plan_adjustment",
            }
        )

    baseline_plan_for_diff, baseline_source_role = _resolve_same_day_compare_baseline_plan(raw_by_role)
    final_plan = raw_by_role.get("final")
    default_entry_plan = raw_by_role.get("formal_default_entry")
    compare_target_plan = final_plan if isinstance(final_plan, dict) else default_entry_plan
    compare_target_label = "final" if isinstance(final_plan, dict) else "default"
    computed_rows = _build_computed_signal_diff_rows(
        baseline_plan=baseline_plan_for_diff,
        final_plan=compare_target_plan,
        compare_target_label=compare_target_label,
    )
    for row in computed_rows:
        symbol = str(row.get("symbol") or "").strip()
        change_type = str(row.get("变化类型") or "").strip()
        if not symbol or not change_type:
            continue
        if symbol in covered_symbols:
            continue
        key = (change_type, symbol)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        diff_rows.append(dict(row))

    display_rows: list[dict[str, Any]] = []
    for row in file_rows:
        role = str(row.get("role") or "")
        if role == "baseline":
            display_rows.append(dict(row))
            continue
        if role == "final":
            display_rows.append(dict(row))
            continue
        if role == "formal_default_entry" and not isinstance(final_plan, dict):
            adapted = dict(row)
            adapted["role"] = "final_default_compat"
            adapted["display_label"] = "final（由正式入口 default 兼容读取）"
            display_rows.append(adapted)

    return {
        "available": bool(file_rows),
        "status_reason": "",
        "plan_rows": display_rows,
        "diff_rows": diff_rows,
        "baseline_exists": baseline_plan_for_diff is not None,
        "baseline_source_role": baseline_source_role,
        "final_exists": isinstance(final_plan, dict),
        "default_exists": isinstance(default_entry_plan, dict),
        "compare_target_label": compare_target_label,
    }
