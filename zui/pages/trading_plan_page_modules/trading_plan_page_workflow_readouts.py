"""
文件路径：zui/pages/trading_plan_page_modules/trading_plan_page_workflow_readouts.py
文件名：trading_plan_page_workflow_readouts.py
文件职责：承接 TradingPlan 页面中工作流历史、同日计划对比、持仓与最终计划摘要的只读读板逻辑，减少主页面文件体积。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import SupportsFloat, SupportsIndex

import pandas as pd

from zui.services.trading_plan_operations import (
    load_formal_account_events,
    validate_formal_account_snapshot,
)
from zui.services.trading_plan_read_model import (
    FORMAL_BASELINE_PLAN_FILE,
    FORMAL_FINAL_PLAN_FILE,
    describe_workflow_plan_file,
    resolve_current_formal_team_plan_path,
    resolve_workflow_visible_formal_team_plan_path,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]
_PROJECT_LOCAL_TIMEZONE = timezone(timedelta(hours=8))


def _try_read_json_dict(path: Path) -> JsonDict | None:
    from zui.pages.trading_plan_page_modules.trading_plan_page_ssot_loaders import (
        _try_read_json_dict as _impl,
    )

    return _impl(path)


def _load_stock_name_map_for_ui() -> dict[str, str]:
    basic_dir = Path("trad_data") / "unified" / "raw" / "stock" / "basic"
    candidates = [path for path in sorted(basic_dir.glob("stock_basic_*.csv"), reverse=True) if "test" not in path.name.lower()] if basic_dir.exists() else []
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


def _load_validated_formal_snapshot() -> tuple[JsonDict, str]:
    snap_path = Path("runtime_data") / "accounting" / "account_snapshot_last.json"
    snap = _dict_or_empty(_try_read_json_dict(snap_path))
    snapshot_status = str(snap.get("status") or "missing").strip().lower()
    if snapshot_status != "ok":
        return snap, f"account_snapshot_status_not_ok:{snapshot_status}"
    as_of_date = str(snap.get("as_of_date") or "").strip()
    try:
        failure = validate_formal_account_snapshot(
            snapshot=snap,
            as_of_date=as_of_date,
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return snap, f"account_snapshot_validation_unavailable:{type(exc).__name__}"
    return snap, str(failure or "")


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


def _infer_signal_action_for_display(signal: JsonDict) -> str:
    signal_action = str(signal.get("signal_action") or "").strip().lower()
    if signal_action == "hold":
        return "持有"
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
        if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            return None
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _to_int_or_default(value: object, default: int = 0) -> int:
    try:
        if value is None:
            return int(default)
        if not isinstance(value, (str, bytes, bytearray, SupportsIndex)):
            return int(default)
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _dict_or_empty(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _dict_rows_or_empty(value: object) -> JsonRows:
    return [_dict_or_empty(item) for item in _list_or_empty(value) if isinstance(item, dict)]


_AI_ORDER_PLAN_SOURCES = frozenset(
    {
        "ai_trading_decision_target_converter_v1",
        "f_raw_unified_a_account_projection_v1",
    }
)


def resolve_plan_total_order_value(trading_plan: JsonDict) -> float | None:
    """Resolve the displayed order total without trusting stale A metadata."""
    declared = _to_float_or_none(trading_plan.get("total_value"))
    source = str(trading_plan.get("source") or "").strip()
    if source not in _AI_ORDER_PLAN_SOURCES:
        return declared
    orders = _dict_rows_or_empty(trading_plan.get("orders"))
    if not orders:
        return 0.0
    order_values = [_to_float_or_none(row.get("value")) for row in orders]
    if any(value is None for value in order_values):
        return declared
    return float(sum(value or 0.0 for value in order_values))


def _read_plan_generated_at_for_status(path: Path) -> str:
    payload = _try_read_json_dict(path)
    if not isinstance(payload, dict):
        return "生成时间缺失"
    plan_metadata = _dict_or_empty(payload.get("plan_metadata"))
    generated_at = str(plan_metadata.get("generated_at") or payload.get("generated_at") or payload.get("created_at") or "").strip()
    return generated_at or "生成时间缺失"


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


def resolve_next_trading_day_for_display(as_of_date: str) -> str:
    day = str(as_of_date or "").strip()
    if not day:
        return ""

    try:
        from zui.services.trading_plan_operations import get_calendar_service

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
        if resolve_workflow_visible_formal_team_plan_path(expected_today_dir) is not None:
            return today_str, expected_today_dir

    for source_as_of_date, source_dir in reversed(_iter_workflow_plan_date_dirs(plan_root)):
        if source_as_of_date >= today_str:
            continue
        if resolve_workflow_visible_formal_team_plan_path(source_dir) is None:
            continue
        if resolve_next_trading_day_for_display(source_as_of_date) == today_str:
            return source_as_of_date, source_dir
    return None, None


def _resolve_data_update_history_dir_for_ui() -> Path:
    try:
        from zui.services.trading_plan_operations import resolve_history_dir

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
        return parsed.replace(tzinfo=_PROJECT_LOCAL_TIMEZONE).astimezone(timezone.utc)
    return parsed.astimezone(timezone.utc)


def _task_history_time_key(payload: JsonDict) -> str:
    for key in ("completed_at", "started_at", "created_at"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _build_latest_daily_plan_export_fact_for_as_of_date(
    *,
    history_dir: Path,
    as_of_date: str,
) -> JsonDict | None:
    if not history_dir.exists() or not history_dir.is_dir():
        return None
    latest: JsonDict | None = None
    latest_key = ""
    # The workflow date in task_id can be one day after metadata.as_of_date,
    # so filter by the stable task family and validate the payload date.
    for path in sorted(history_dir.glob("daily_workflow_*_trader_plan_export*.json")):
        payload = _try_read_json_dict(path)
        if not isinstance(payload, dict):
            continue
        if str(payload.get("task_type") or "").strip() != "trader_plan_export":
            continue
        metadata = payload.get("metadata")
        if not isinstance(metadata, dict):
            continue
        if str(metadata.get("as_of_date") or "").strip() != as_of_date:
            continue
        workflow_id = str(metadata.get("workflow_id") or "").strip()
        if not workflow_id.startswith("daily_workflow_"):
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
) -> JsonDict:
    history_dir = _resolve_data_update_history_dir_for_ui()
    latest_daily_export = _build_latest_daily_plan_export_fact_for_as_of_date(
        history_dir=history_dir,
        as_of_date=as_of_date,
    )
    formal_exists = formal_plan_path is not None
    daily_status = str((latest_daily_export or {}).get("status") or "").strip().lower()
    daily_completed_at = str((latest_daily_export or {}).get("completed_at") or "").strip()
    daily_completed_dt = _parse_iso_datetime_or_none(daily_completed_at)
    plan_mtime_dt: datetime | None = None
    if formal_plan_path is not None:
        try:
            plan_mtime_dt = datetime.fromtimestamp(formal_plan_path.stat().st_mtime, tz=timezone.utc)
        except (OSError, ValueError):
            plan_mtime_dt = None
    recovered_after_failed_daily = (
        formal_exists
        and daily_status == "failed"
        and daily_completed_dt is not None
        and plan_mtime_dt is not None
        and plan_mtime_dt > daily_completed_dt
    )
    if not formal_exists:
        status_kind = "missing"
        banner_level = "error"
        banner_text = "今日正式计划缺失。以下内容仅为历史计划，不可当作今日交易依据。"
    elif recovered_after_failed_daily:
        status_kind = "recovered_after_failed_daily_workflow"
        banner_level = "warning"
        banner_text = "今日正式计划已存在，但当日日工作流的 Trader 计划导出步骤曾失败；当前文件由后补恢复生成，使用前应核对失败原因、恢复时间和任务历史。"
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
        "today_formal_plan_status_kind": status_kind,
        "today_formal_plan_banner_level": banner_level,
        "today_formal_plan_banner_text": banner_text,
    }


def _build_formal_plan_account_input_freshness_status(
    formal_plan_path: Path | None,
) -> JsonDict:
    if formal_plan_path is None:
        return {"status": "missing_plan", "mismatch_count": 0, "facts_only": True}
    plan = _try_read_json_dict(formal_plan_path)
    if not isinstance(plan, dict):
        return {"status": "plan_unreadable", "mismatch_count": 0, "facts_only": True}
    diagnostics = _dict_or_empty(plan.get("diagnostics"))
    team_budget = _dict_or_empty(diagnostics.get("team_seat_budget"))
    inputs = _dict_or_empty(team_budget.get("inputs"))
    if not inputs:
        return {"status": "plan_account_inputs_missing", "mismatch_count": 0, "facts_only": True}

    account_path = Path("runtime_data") / "accounting" / "account_snapshot_last.json"
    account = _try_read_json_dict(account_path)
    if not isinstance(account, dict):
        return {
            "status": "current_account_unavailable",
            "account_snapshot_path": account_path.as_posix(),
            "mismatch_count": 0,
            "facts_only": True,
        }

    plan_metadata = _dict_or_empty(plan.get("plan_metadata"))
    generated_at = str(plan_metadata.get("generated_at") or team_budget.get("generated_at") or "").strip()
    generated_dt = _parse_iso_datetime_or_none(generated_at)
    account_mtime_dt: datetime | None = None
    try:
        account_mtime_dt = datetime.fromtimestamp(account_path.stat().st_mtime, tz=timezone.utc)
    except (OSError, ValueError):
        account_mtime_dt = None
    if generated_dt is not None and account_mtime_dt is not None and generated_dt >= account_mtime_dt:
        return {
            "status": "fresh",
            "account_snapshot_path": account_path.as_posix(),
            "plan_account_source": str(inputs.get("account_source") or ""),
            "plan_generated_at": generated_at,
            "account_snapshot_mtime": account_mtime_dt.isoformat(),
            "comparison_basis": "plan_generated_after_account_snapshot_mtime",
            "mismatch_count": 0,
            "facts_only": True,
        }

    checks = [
        (
            "total_value",
            _to_float_or_none(inputs.get("total_value")),
            _to_float_or_none(
                account.get("day_start_portfolio_value")
                if account.get("day_start_portfolio_value") is not None
                else account.get("current_portfolio_value")
                if account.get("current_portfolio_value") is not None
                else account.get("total_value")
            ),
        ),
    ]
    mismatches: JsonRows = []
    for field, plan_value, current_value in checks:
        if plan_value is None or current_value is None:
            continue
        diff = float(current_value) - float(plan_value)
        if abs(diff) > 0.01:
            mismatches.append(
                {
                    "field": field,
                    "plan_value": float(plan_value),
                    "current_value": float(current_value),
                    "diff": float(diff),
                }
            )
    status = "stale" if mismatches else "fresh"
    return {
        "status": status,
        "account_snapshot_path": account_path.as_posix(),
        "plan_account_source": str(inputs.get("account_source") or ""),
        "plan_generated_at": generated_at,
        "account_snapshot_mtime": account_mtime_dt.isoformat() if account_mtime_dt is not None else "",
        "comparison_basis": "account_value_mismatch",
        "cash_comparison": {
            "status": "skipped_not_comparable",
            "reason": "team_seat_budget_available_cash_is_budget_layer_not_account_cash",
            "plan_budget_available_cash": _to_float_or_none(inputs.get("available_cash")),
            "current_account_cash": _to_float_or_none(account.get("cash") if account.get("cash") is not None else account.get("available_cash")),
        },
        "mismatch_count": int(len(mismatches)),
        "mismatches": mismatches[:5],
        "facts_only": True,
    }


def _apply_formal_plan_account_input_freshness_status(
    status: JsonDict,
    *,
    formal_plan_path: Path | None,
) -> JsonDict:
    freshness = _build_formal_plan_account_input_freshness_status(formal_plan_path)
    status["formal_plan_account_input_freshness"] = freshness
    if formal_plan_path is not None and str(freshness.get("status") or "") == "stale" and _to_int_or_default(freshness.get("mismatch_count"), 0) > 0:
        status["today_formal_plan_status_kind"] = "formal_exists_but_account_input_stale"
        status["today_formal_plan_banner_level"] = "warning"
        status["today_formal_plan_banner_text"] = "今日正式计划文件已存在，但其账户输入已落后于当前正式账户；涉及现金或总资产差异，使用前应重新生成正式计划，不可直接当作今日交易依据。"
    return status


def _build_formal_plan_status_for_as_of_date(
    *,
    plan_root: Path,
    as_of_date: str,
) -> JsonDict:
    day = str(as_of_date or "").strip()
    if not day:
        return {
            "current_formal_exists": False,
            "today_formal_plan_status_kind": "missing",
            "today_formal_plan_banner_level": "error",
            "today_formal_plan_banner_text": "计划日期缺失，无法判断正式计划状态。",
        }
    plan_dir = plan_root / day
    formal_plan_path = resolve_current_formal_team_plan_path(plan_dir) if plan_dir.exists() and plan_dir.is_dir() else None
    status = _build_today_formal_plan_history_status(
        as_of_date=day,
        formal_plan_path=formal_plan_path,
    )
    status = _apply_formal_plan_account_input_freshness_status(
        status,
        formal_plan_path=formal_plan_path,
    )
    status["current_formal_exists"] = formal_plan_path is not None
    status["current_formal_plan_file"] = formal_plan_path.name if formal_plan_path is not None else ""
    return status


def _build_today_workflow_plan_status(*, plan_root: Path, today: date | None = None) -> JsonDict:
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
    workflow_visible_plan_path = resolve_workflow_visible_formal_team_plan_path(status_dir)
    current_formal_plan_path = resolve_current_formal_team_plan_path(status_dir)

    baseline_exists = baseline_path.exists()
    final_exists = final_path.exists()
    workflow_visible_exists = workflow_visible_plan_path is not None
    current_formal_exists = current_formal_plan_path is not None
    history_as_of_date = str(source_as_of_date or today_str)
    history_status = _build_today_formal_plan_history_status(
        as_of_date=history_as_of_date,
        formal_plan_path=current_formal_plan_path,
    )
    history_status = _apply_formal_plan_account_input_freshness_status(
        history_status,
        formal_plan_path=current_formal_plan_path,
    )
    if current_formal_exists and source_as_of_date and source_as_of_date != today_str:
        if str(history_status.get("today_formal_plan_banner_level") or "").strip().lower() == "success":
            history_status["today_formal_plan_banner_text"] = f"今日执行计划已存在，来源快照日为 {source_as_of_date}；这是按 as_of_date 生成的 T+1 正式计划。"
    effective_role = "missing"
    if current_formal_plan_path is not None:
        effective_role = str(describe_workflow_plan_file(current_formal_plan_path.name).get("role") or "missing")
    effective_role_label_map = {
        "baseline": "baseline（当前正式计划与基础计划一致）",
        "final": "final（当前正式计划）",
        "missing": "缺失（当前正式计划入口未生成）",
    }
    return {
        "date": today_str,
        "today_dir_exists": expected_today_dir.exists() and expected_today_dir.is_dir(),
        "today_dir_path": expected_today_dir.as_posix(),
        "resolved_plan_dir_path": resolved_plan_dir.as_posix() if resolved_plan_dir is not None else "",
        "resolved_source_as_of_date": str(source_as_of_date or ""),
        "baseline_exists": baseline_exists or workflow_visible_exists,
        "baseline_generated_at": (
            _read_plan_generated_at_for_status(baseline_path)
            if baseline_exists
            else _read_plan_generated_at_for_status(workflow_visible_plan_path)
            if workflow_visible_plan_path is not None
            else "未生成"
        ),
        "baseline_source_role": (
            "baseline" if baseline_exists else str(describe_workflow_plan_file(workflow_visible_plan_path.name).get("role") or "missing") if workflow_visible_plan_path is not None else "missing"
        ),
        "final_exists": final_exists,
        "final_generated_at": _read_plan_generated_at_for_status(final_path) if final_exists else "未生成",
        "current_formal_exists": current_formal_exists,
        "current_formal_generated_at": (_read_plan_generated_at_for_status(current_formal_plan_path) if current_formal_plan_path is not None else "未生成"),
        "current_formal_plan_file": current_formal_plan_path.name if current_formal_plan_path is not None else "",
        "current_formal_plan_role": effective_role,
        "current_formal_plan_role_label": effective_role_label_map.get(
            effective_role,
            effective_role_label_map["missing"],
        ),
        "baseline_status_text": (
            f"今日基础计划已生成（来源快照日 {source_as_of_date}）"
            if (baseline_exists or workflow_visible_exists) and source_as_of_date
            else "今日基础计划已生成"
            if (baseline_exists or workflow_visible_exists)
            else "今日基础计划未生成"
        ),
        "final_status_text": (f"今日最终计划已生成（来源快照日 {source_as_of_date}）" if final_exists and source_as_of_date else "今日最终计划已生成" if final_exists else "今日最终计划未生成"),
        **history_status,
    }


def _build_distribution_plan_adjustment_readout(
    *,
    plan_date: str,
    payload: JsonDict | None,
) -> JsonDict:
    if not payload:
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
            "status_reason": (f"当前找到的盘前修订留痕属于 {as_of_date}，不是 {plan_date}；这通常表示 {plan_date} 当天没有独立修订留痕，或留痕尚未生成。"),
        }

    adjustment_raw = payload.get("distribution_plan_adjustment")
    adjustment = _dict_or_empty(adjustment_raw)
    diff_summary = _dict_or_empty(adjustment.get("diff_summary"))
    blocked_rows = _dict_rows_or_empty(diff_summary.get("blocked_buy_rows"))
    reduced_rows = _dict_rows_or_empty(diff_summary.get("reduced_held_rows"))
    removed_order_symbols = _list_or_empty(diff_summary.get("removed_order_symbols"))
    reason_summary = _list_or_empty(adjustment.get("reason_summary"))
    plan_paths = _dict_or_empty(payload.get("plan_paths"))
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
        "adjusted_count": int(len(_list_or_empty(adjustment.get("adjusted_symbols")))),
        "blocked_count": int(len(_list_or_empty(adjustment.get("blocked_symbols")))),
        "reduced_held_count": int(len(reduced_rows)),
        "removed_order_count": int(len(removed_order_symbols)),
        "generated_at": str(adjustment.get("generated_at") or payload.get("generated_at") or "生成时间缺失"),
        "research_only": bool(payload.get("research_only", True)),
        "formal_use_allowed": bool(payload.get("formal_use_allowed")),
        "usage_boundary": usage_boundary,
        "baseline_plan_path": str(adjustment.get("baseline_plan_path") or plan_paths.get("baseline_plan_path") or ""),
        "final_plan_path": str(adjustment.get("final_plan_path") or plan_paths.get("final_plan_path") or ""),
        "adopted_formal_plan_path": str(
            adjustment.get("adopted_formal_plan_path")
            or adjustment.get("default_plan_path_after_apply")
            or plan_paths.get("adopted_formal_plan_path")
            or plan_paths.get("default_plan_path_after_apply")
            or ""
        ),
        "blocked_rows": blocked_rows[:10],
        "reduced_rows": reduced_rows[:10],
        "removed_order_symbols": [str(item) for item in removed_order_symbols if str(item).strip()][:20],
        "snapshot_path": str(payload.get("_snapshot_path") or ""),
    }


def _build_distribution_t_track_formal_pre_review_readout(
    *,
    plan_date: str,
    payload: JsonDict | None,
) -> JsonDict:
    if not payload:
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

    review_summary = _dict_or_empty(payload.get("review_summary"))
    readiness_checks = _dict_or_empty(payload.get("readiness_checks"))
    candidate_preview = _dict_or_empty(readiness_checks.get("formal_candidate_preview"))
    active_preview = _dict_or_empty(readiness_checks.get("formal_active_preview"))
    blocking_reasons = [str(item).strip() for item in _list_or_empty(review_summary.get("blocking_reasons")) if str(item).strip()]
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


def _load_current_holdings_readout() -> JsonDict:
    snap_path = Path("runtime_data") / "accounting" / "account_snapshot_last.json"
    snap, provenance_failure = _load_validated_formal_snapshot()
    status = str(snap.get("status") or "missing").strip().lower()
    if status == "ok" and provenance_failure:
        status = "stale"
    positions = _dict_or_empty(snap.get("positions")) if status == "ok" else {}
    name_map = _load_stock_name_map_for_ui()

    rows: JsonRows = []
    for symbol, payload in positions.items():
        payload_dict = _dict_or_empty(payload)
        seat_holdings = _list_or_empty(payload_dict.get("seat_holdings"))
        owner_ids = sorted(
            {
                str(_dict_or_empty(item).get("owner_trader") or _dict_or_empty(item).get("seat_id") or "").strip()
                for item in seat_holdings
                if str(_dict_or_empty(item).get("owner_trader") or _dict_or_empty(item).get("seat_id") or "").strip()
            }
        )
        rows.append(
            {
                "symbol": str(symbol or "").strip(),
                "name": _lookup_stock_name_for_ui(symbol, name_map),
                "shares": _to_float_or_none(payload_dict.get("shares")) or 0.0,
                "sellable_shares": _to_float_or_none(payload_dict.get("sellable_shares")) or 0.0,
                "avg_cost": payload_dict.get("cost_price"),
                "owner_traders": owner_ids,
                "owner_traders_text": "、".join(owner_ids),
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
        "provenance_failure": provenance_failure,
    }


def _load_current_epoch_formal_fills_readout() -> JsonDict:
    """Read today's official fills from the ledger, never from paper reports."""
    accounting_dir = Path("runtime_data") / "accounting"
    epoch = _dict_or_empty(_try_read_json_dict(accounting_dir / "account_epoch.json"))
    epoch_id = str(epoch.get("epoch_id") or "").strip()
    events_path = accounting_dir / "account_events.jsonl"
    snapshot, provenance_failure = _load_validated_formal_snapshot()
    execution_date = str(snapshot.get("as_of_date") or "").strip()
    snapshot_status = str(snapshot.get("status") or "missing").strip().lower()
    try:
        date.fromisoformat(execution_date)
        execution_date_valid = True
    except ValueError:
        execution_date_valid = False
    boundary_failure = str(provenance_failure or "")
    if not boundary_failure and snapshot_status != "ok":
        boundary_failure = f"account_snapshot_status_not_ok:{snapshot_status}"
    if not boundary_failure and not epoch_id:
        boundary_failure = "account_epoch_id_missing"
    if not boundary_failure and not execution_date_valid:
        boundary_failure = "account_snapshot_execution_date_invalid"
    if boundary_failure:
        return {
            "status": "unavailable" if snapshot_status != "ok" else "stale",
            "epoch_id": epoch_id,
            "execution_date": execution_date,
            "rows": [],
            "source_path": events_path.as_posix(),
            "error": boundary_failure,
        }
    rows: JsonRows = []
    try:
        events = load_formal_account_events()
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return {
            "status": "error",
            "epoch_id": epoch_id,
            "execution_date": execution_date,
            "rows": [],
            "source_path": events_path.as_posix(),
            "error": f"account_ledger_unreadable:{type(exc).__name__}",
        }
    for event in events:
        if str(event.get("type") or "") != "fill":
            continue
        payload = _dict_or_empty(event.get("payload"))
        if str(payload.get("source_scope") or "") != "official_team_plan" or str(payload.get("source_epoch_id") or "") != epoch_id or str(payload.get("source_execution_date") or "") != execution_date:
            continue
        rows.append(
            {
                "execution_date": execution_date,
                "symbol": str(payload.get("symbol") or ""),
                "side": str(payload.get("side") or ""),
                "quantity": _to_float_or_none(payload.get("quantity")) or 0.0,
                "price": _to_float_or_none(payload.get("price")) or 0.0,
                "fees_total": _to_float_or_none(payload.get("fees_total")) or 0.0,
                "owner_trader": str(payload.get("owner_trader") or payload.get("seat_id") or "-"),
                "plan_date": str(payload.get("source_plan_date") or ""),
            }
        )
    rows.sort(key=lambda row: (str(row.get("execution_date") or ""), str(row.get("symbol") or "")))
    return {
        "status": "ok",
        "epoch_id": epoch_id,
        "execution_date": execution_date,
        "rows": rows,
        "source_path": events_path.as_posix(),
        "error": "",
    }


def _load_account_snapshot_summary_readout() -> JsonDict:
    snap_path = Path("runtime_data") / "accounting" / "account_snapshot_last.json"
    snap, provenance_failure = _load_validated_formal_snapshot()
    status = str(snap.get("status") or "missing").strip().lower()
    if status == "ok" and provenance_failure:
        status = "stale"
    positions = _dict_or_empty(snap.get("positions")) if status == "ok" else {}

    try:
        cash_value = _to_float_or_none(snap.get("cash")) or 0.0
    except (TypeError, ValueError, OverflowError):
        cash_value = 0.0
    try:
        total_value = _to_float_or_none(snap.get("current_portfolio_value")) or 0.0
    except (TypeError, ValueError, OverflowError):
        total_value = 0.0

    holding_value = max(total_value - cash_value, 0.0)

    return {
        "status": status,
        "as_of_date": str(snap.get("as_of_date") or ""),
        "updated_at": _format_file_mtime_text(snap_path),
        "cash": cash_value,
        "total_value": total_value,
        "holding_value": holding_value,
        "position_count": len(positions),
        "source_path": snap_path.as_posix(),
        "provenance_failure": provenance_failure,
    }


def _build_final_plan_summary_rows(full_plan: JsonDict) -> JsonRows:
    trading_plan = _dict_or_empty(full_plan.get("trading_plan"))
    signals = _dict_rows_or_empty(full_plan.get("signals"))
    orders = _dict_rows_or_empty(trading_plan.get("orders"))
    name_map = _load_stock_name_map_for_ui()

    signal_map: dict[str, JsonDict] = {}
    for row in signals:
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        signal_map[symbol] = row

    order_map: dict[str, JsonDict] = {}
    for row in orders:
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        order_map[symbol] = row

    symbols = sorted(set(signal_map.keys()) | set(order_map.keys()))
    rows: JsonRows = []
    for symbol in symbols:
        signal = _dict_or_empty(signal_map.get(symbol))
        order = _dict_or_empty(order_map.get(symbol))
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
                    (value for value in (order.get("value"), signal.get("planned_value")) if value is not None and value != ""),
                    None,
                ),
                "quantity": next(
                    (value for value in (order.get("quantity"), signal.get("planned_quantity")) if value is not None and value != ""),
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


def _build_executable_order_summary_rows(full_plan: JsonDict) -> JsonRows:
    import zui.pages.trading_plan_page as page

    trading_plan = _dict_or_empty(full_plan.get("trading_plan"))
    signals = _dict_rows_or_empty(full_plan.get("signals"))
    orders = _dict_rows_or_empty(trading_plan.get("orders"))
    name_map = _load_stock_name_map_for_ui()
    signals_by_symbol: dict[str, JsonRows] = {}
    for row in signals:
        symbol = str(row.get("symbol") or "").strip()
        if symbol:
            signals_by_symbol.setdefault(symbol, []).append(row)

    rows: JsonRows = []
    for order in orders:
        symbol = str(order.get("symbol") or "").strip()
        if not symbol:
            continue
        candidates = signals_by_symbol.get(symbol, [])
        order_seat = str(order.get("seat_id") or order.get("owner_trader") or "").strip()
        if order_seat:
            matches = [
                row for row in candidates
                if str(row.get("seat_id") or row.get("owner_trader") or "").strip() == order_seat
            ]
            if not matches and len(candidates) == 1:
                legacy_signal = candidates[0]
                if not (legacy_signal.get("seat_id") or legacy_signal.get("owner_trader")):
                    matches = candidates
            candidates = matches
        signal = candidates[0] if len(candidates) == 1 else {}
        confidence_view = page._build_signal_confidence_view(signal)
        supporting_traders = [str(item).strip() for item in _list_or_empty(signal.get("supporting_traders")) if str(item).strip()]
        market_bucket = str(signal.get("market_regime_position_bucket_4_state") or "").strip()
        risk_prompts: list[str] = []
        if confidence_view.get("confidence_level") == "low" and not supporting_traders:
            risk_prompts.append("低置信度且无交叉席位支持：属于探索型信号，不宜直接理解为高确定性机会。")
        if market_bucket == "extreme_risk" and confidence_view.get("confidence_level") != "high":
            risk_prompts.append("当前市场风险较高，仓位上限收紧；该仓位不代表信号具有高确定性。")
        rows.append(
            {
                "symbol": symbol,
                "name": _lookup_stock_name_for_ui(symbol, name_map),
                "owner_trader": str(order.get("owner_trader") or signal.get("owner_trader") or "-"),
                "source_traders": _list_or_empty(signal.get("source_traders")),
                "comfortable_buy_price": signal.get("comfortable_buy_price"),
                "action": _humanize_plan_action(order.get("action_type") or order.get("action")),
                "value": order.get("value"),
                "quantity": order.get("quantity", order.get("shares")),
                **confidence_view,
                "signal_strength": signal.get("signal_strength"),
                "policy_entry_score": signal.get("policy_entry_score"),
                "team_score": signal.get("team_score"),
                "supporting_traders": supporting_traders,
                "target_position": signal.get("target_position"),
                "override_reason": signal.get("override_reason") or order.get("override_reason"),
                "market_regime_position_bucket_4_state": market_bucket,
                "risk_prompts": risk_prompts,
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
    raw_plan: JsonDict,
) -> JsonDict:
    desc = describe_workflow_plan_file(file_name)
    plan_metadata = _dict_or_empty(raw_plan.get("plan_metadata"))
    signals = _dict_rows_or_empty(raw_plan.get("signals"))
    trading_plan = _dict_or_empty(raw_plan.get("trading_plan"))
    positive_signal_count = 0
    for row in signals:
        target_position = _to_float_or_none(row.get("target_position"))
        if target_position is not None and target_position > 0.0:
            positive_signal_count += 1
    orders = _list_or_empty(trading_plan.get("orders"))
    return {
        "date": str(plan_date),
        "role": str(desc.get("role") or ""),
        "display_label": str(desc.get("display_label") or file_name),
        "display_label_with_counts": (f"{str(desc.get('display_label') or file_name)}｜正式订单{int(len(orders))}｜信号{int(len(signals))}"),
        "file_name": str(file_name),
        "path": str(path.as_posix()),
        "generated_at": str(plan_metadata.get("generated_at") or raw_plan.get("generated_at") or raw_plan.get("created_at") or "生成时间缺失"),
        "signal_count": int(len(signals)),
        "positive_signal_count": int(positive_signal_count),
        "order_count": int(len(orders)),
        "total_order_value": resolve_plan_total_order_value(trading_plan),
    }


def _build_signal_target_map(raw_plan: JsonDict | None) -> dict[str, float]:
    if not raw_plan:
        return {}
    signals = _dict_rows_or_empty(raw_plan.get("signals"))
    out: dict[str, float] = {}
    for row in signals:
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        target_position = _to_float_or_none(row.get("target_position"))
        if target_position is None:
            continue
        out[symbol] = float(target_position)
    return out


def _resolve_same_day_compare_baseline_plan(
    raw_by_role: dict[str, JsonDict],
) -> tuple[JsonDict | None, str]:
    baseline_plan = raw_by_role.get("baseline")
    if isinstance(baseline_plan, dict):
        return baseline_plan, "baseline"
    return None, "missing"


def _build_computed_signal_diff_rows(
    *,
    baseline_plan: JsonDict | None,
    final_plan: JsonDict | None,
    compare_target_label: str = "final",
) -> JsonRows:
    baseline_targets = _build_signal_target_map(baseline_plan)
    final_targets = _build_signal_target_map(final_plan)
    symbols = sorted(set(baseline_targets.keys()) | set(final_targets.keys()))
    rows: JsonRows = []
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
    adjustment_payload: JsonDict | None = None,
) -> JsonDict:
    date_dir = plan_root / str(plan_date)
    if not date_dir.exists() or not date_dir.is_dir():
        return {
            "available": False,
            "status_reason": f"{plan_date} 目录不存在。",
            "plan_rows": [],
            "diff_rows": [],
        }

    file_rows: JsonRows = []
    raw_by_role: dict[str, JsonDict] = {}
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
            _to_int_or_default(
                describe_workflow_plan_file(str(item.get("file_name") or "")).get("sort_priority"),
                99,
            ),
            str(item.get("file_name") or ""),
        )
    )

    diff_rows: JsonRows = []
    seen_keys: set[tuple[str, str]] = set()
    adjustment_payload_dict = _dict_or_empty(adjustment_payload)
    adjustment = _dict_or_empty(adjustment_payload_dict.get("distribution_plan_adjustment"))
    diff_summary = _dict_or_empty(adjustment.get("diff_summary"))
    blocked_rows = _dict_rows_or_empty(diff_summary.get("blocked_buy_rows"))
    reduced_rows = _dict_rows_or_empty(diff_summary.get("reduced_held_rows"))
    removed_order_symbols = _list_or_empty(diff_summary.get("removed_order_symbols"))
    covered_symbols: set[str] = set()

    for row in blocked_rows:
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
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        covered_symbols.add(symbol)
        key = ("下调目标仓位", symbol)
        seen_keys.add(key)
        before = _to_float_or_none(row.get("before_target_position"))
        after = _to_float_or_none(row.get("after_target_position"))
        diff_rows.append(
            {
                "变化类型": "下调目标仓位",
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
    computed_rows = (
        _build_computed_signal_diff_rows(
            baseline_plan=baseline_plan_for_diff,
            final_plan=final_plan,
            compare_target_label="final",
        )
        if isinstance(final_plan, dict)
        else []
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
        diff_rows.append(row)

    display_rows: JsonRows = []
    for row in file_rows:
        role = str(row.get("role") or "")
        if role == "baseline":
            display_rows.append(row)
            continue
        if role == "final":
            display_rows.append(row)
            continue

    return {
        "available": bool(display_rows),
        "status_reason": "" if display_rows else "当日无 final/baseline 正式可见计划。",
        "plan_rows": display_rows,
        "diff_rows": diff_rows,
        "baseline_exists": baseline_plan_for_diff is not None,
        "baseline_source_role": baseline_source_role,
        "final_exists": isinstance(final_plan, dict),
        "compare_target_label": "final",
    }
