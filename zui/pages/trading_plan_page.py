"""交易计划页面

提供次日操作计划的生成和展示功能。

功能:
- 日期选择
- 持仓信息手动输入
- 触发/展示 production 落盘计划
- 计划生成统一走 TradingPlanGenerationService (canonical)
- 展示市场环境、资金状况、操作建议
- 导出计划为文本/CSV

@author: Claude Code
@date: 2025-10-18
"""

from __future__ import annotations

import hashlib
import hmac
import importlib.util
import json
import logging
import os
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from share.types import TradingActionType
from zservices.trading.trading_plan_generation_shared import (
    FORMAL_BASELINE_PLAN_FILE,
    FORMAL_DEFAULT_PLAN_FILE,
    FORMAL_FINAL_PLAN_FILE,
    _describe_workflow_plan_file,
    _resolve_existing_formal_team_plan_path,
)
from zui.base import ZBasePage

logger = logging.getLogger(__name__)

_EXPECTED_TRADER_TYPES: tuple[str, ...] = ("stable", "trend", "opportunistic", "explorer")
_RESET_CONFIRM_TEXT = "确认重置"
_RESET_PASSWORD_ENV = "TRADING_ACCOUNT_RESET_PASSWORD"
TRADING_PLAN_UI_RECOVERABLE_EXCEPTIONS = (
    ImportError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


def _read_env_file_value(key: str, *, env_path: Path = Path(".env")) -> str:
    try:
        if not env_path.exists():
            return ""
        prefix = f"{key}="
        for line in env_path.read_text(encoding="utf-8").splitlines():
            raw = line.strip()
            if not raw or raw.startswith("#") or not raw.startswith(prefix):
                continue
            return raw[len(prefix) :].strip().strip('"').strip("'")
    except (OSError, UnicodeDecodeError):
        return ""
    return ""


def _read_trading_account_reset_password() -> str:
    return str(os.environ.get(_RESET_PASSWORD_ENV) or "").strip() or _read_env_file_value(_RESET_PASSWORD_ENV)


def _build_trading_account_reset_auth_proof(
    *,
    request_id: str,
    reset_at: str,
    initial_capital: float,
    confirm_text: str,
    secret: str,
) -> str:
    payload = {
        "confirm_text": str(confirm_text),
        "initial_capital": float(initial_capital),
        "request_id": str(request_id),
        "reset_at": str(reset_at),
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hmac.new(str(secret).encode("utf-8"), raw, hashlib.sha256).hexdigest()


def _load_data_update_task_history(task_id: str) -> dict[str, Any] | None:
    tid = str(task_id or "").strip()
    if not tid:
        return None
    try:
        from zservices.jobs.data_update_scheduler.defaults import resolve_history_dir

        history_dir = Path(str(resolve_history_dir())).expanduser()
        if not history_dir.is_absolute():
            history_dir = (Path("/app") / history_dir).resolve()
    except (ImportError, OSError, RuntimeError, TypeError, ValueError):
        history_dir = Path("/app/data_cache/data_update_history")
    return _try_read_json_dict(history_dir / f"{tid}.json")


def _try_read_json_dict(path: Path) -> dict[str, Any] | None:
    # Delegation shim to keep import surface stable while shrinking this file.
    from zui.pages.trading_plan_page_modules.trading_plan_page_ssot_loaders import (
        _try_read_json_dict as _impl,
    )

    return _impl(path)


def _load_latest_stock_selection_snapshot() -> dict[str, Any] | None:
    """读取最近一次 stock_selection_by_trader 的落盘事实（只读）。"""
    from zui.pages.trading_plan_page_modules.trading_plan_page_ssot_loaders import (
        _load_latest_stock_selection_snapshot as _impl,
    )

    return _impl()


def _load_stock_name_map_for_ui() -> dict[str, str]:
    """Best-effort load stock code -> Chinese name for read-only UI display."""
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
    """Best-effort resolve stock Chinese name for read-only UI display."""
    code = str(symbol or "").strip()
    if not code or not name_map:
        return ""
    if code in name_map:
        return str(name_map.get(code) or "").strip()
    short_code = code.split(".", 1)[0]
    return str(name_map.get(short_code) or "").strip()


def _load_trade_gate_pre_execution_snapshot() -> dict[str, Any] | None:
    """Read latest TradeGate pre-execution snapshot (facts-only)."""
    from zui.pages.trading_plan_page_modules.trading_plan_page_ssot_loaders import (
        _load_trade_gate_pre_execution_snapshot as _impl,
    )

    return _impl()


def _load_review_memory_snapshot(*, as_of_date: str | None = None) -> dict[str, Any] | None:
    """读取长期记忆快照（优先同日 history，其次 latest；只读）。"""
    from zui.pages.trading_plan_page_modules.trading_plan_page_ssot_loaders import (
        _load_review_memory_snapshot as _impl,
    )

    return _impl(as_of_date=as_of_date)


def _load_strategy_quality_snapshot(*, as_of_date: str | None = None) -> dict[str, Any] | None:
    """读取策略质量摘要（优先同日 history，其次 latest；只读）。"""
    from zui.pages.trading_plan_page_modules.trading_plan_page_ssot_loaders import (
        _load_strategy_quality_snapshot as _impl,
    )

    return _impl(as_of_date=as_of_date)


def _load_distribution_plan_adjustment_snapshot(*, as_of_date: str | None = None) -> dict[str, Any] | None:
    """读取盘前修订 latest/history（优先同日 history，其次 latest；只读）。"""
    from zui.pages.trading_plan_page_modules.trading_plan_page_ssot_loaders import (
        _load_distribution_plan_adjustment_snapshot as _impl,
    )

    return _impl(as_of_date=as_of_date)


def _load_distribution_t_track_formal_pre_review_snapshot(*, as_of_date: str | None = None) -> dict[str, Any] | None:
    """读取 T轨 formal pre-review latest/history（优先同日 history，其次 latest；只读）。"""
    from zui.pages.trading_plan_page_modules.trading_plan_page_ssot_loaders import (
        _load_distribution_t_track_formal_pre_review_snapshot as _impl,
    )

    return _impl(as_of_date=as_of_date)


def _format_trading_plan_warning_line(item: dict[str, Any]) -> str:
    summary_text = str(item.get("summary") or "暂无摘要")
    scope = str(item.get("scope") or "scope=unknown")
    source_lane = str(item.get("source_lane") or "unknown")
    hit_count = int(item.get("hit_count") or 0)
    last_hit_date = str(item.get("last_hit_date") or "")
    research_candidate = bool(item.get("research_candidate"))
    return (
        f"  - {summary_text}｜范围={scope}｜来源={_humanize_cognitive_source_lane(source_lane)}"
        f"｜性质={'研究候选' if research_candidate else '正式优先'}｜命中={hit_count}"
        + (f"｜最近={last_hit_date}" if last_hit_date else "")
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


def _build_cognitive_lane_priority_line(priority_order: list[str]) -> str:
    normalized = [str(item or "").strip().lower() for item in priority_order if str(item or "").strip()]
    if not normalized:
        return ""
    return "- 经验优先级：正式真实(real) > 纸面验证(paper) > 历史回放(backfill/replay，研究候选)"


def _build_trading_plan_experience_display(full_plan: dict[str, Any]) -> dict[str, Any]:
    warnings = (
        full_plan.get("active_experience_warnings")
        if isinstance(full_plan.get("active_experience_warnings"), list)
        else []
    )
    strategy_quality = (
        full_plan.get("strategy_quality")
        if isinstance(full_plan.get("strategy_quality"), dict)
        else {}
    )
    summary = (
        strategy_quality.get("summary")
        if isinstance(strategy_quality.get("summary"), dict)
        else {}
    )
    review_memory_summary = (
        full_plan.get("review_memory_summary")
        if isinstance(full_plan.get("review_memory_summary"), dict)
        else {}
    )
    source = full_plan.get("_source") if isinstance(full_plan.get("_source"), dict) else {}
    path_bits: list[str] = []
    review_memory_path = str(source.get("review_memory_path") or "").strip()
    strategy_quality_path = str(source.get("strategy_quality_path") or "").strip()
    if review_memory_path:
        path_bits.append(f"memory=`{review_memory_path}`")
    if strategy_quality_path:
        path_bits.append(f"quality=`{strategy_quality_path}`")
    primary_focus_summary = str(summary.get("primary_focus_summary") or "").strip()
    priority_order = (
        review_memory_summary.get("source_lane_priority_order")
        if isinstance(review_memory_summary.get("source_lane_priority_order"), list)
        else summary.get("source_lane_priority_order")
    )
    return {
        "lane_priority_line": _build_cognitive_lane_priority_line(priority_order if isinstance(priority_order, list) else []),
        "primary_focus_line": f"- 当前最该优先修： {primary_focus_summary}" if primary_focus_summary else "",
        "warning_header": "- 开盘前优先提醒：" if warnings else "",
        "warning_lines": [
            _format_trading_plan_warning_line(item)
            for item in warnings[:3]
            if isinstance(item, dict)
        ],
        "source_caption": "来源：" + "；".join(path_bits) if path_bits else "",
    }


def _market_env_display_from_diagnostics(diagnostics: dict[str, Any] | None) -> dict[str, Any]:
    """将 diagnostics.market_env（SSOT证据）转换为交易计划页的展示口径。

    关键语义：
    - neutral = "震荡/无明显趋势"，不是"没数据"
    - 缺数据/未接入/异常：用 status!=success + reason 表达，并展示为"未知"
    """
    from zui.pages.trading_plan_page_modules.trading_plan_page_display_adapters import (
        _market_env_display_from_diagnostics as _impl,
    )

    return _impl(diagnostics)


def _render_market_env_interpretation(*, market_env: dict[str, Any]) -> None:
    """市场环境解读：把 facts-only 证据变成"人能看懂"的解释。

    约束：
    - 只展示落盘证据，不猜测，不写入任何 SSOT。
    - 重点解决"中性=缺数据？"这类误解。
    """
    from zui.pages.trading_plan_page_modules.trading_plan_page_interpretation_renderers import (
        _render_market_env_interpretation as _impl,
    )

    return _impl(market_env=market_env)


def _format_ratio_metric(value: object) -> str:
    try:
        if value is None:
            return "N/A"
        return f"{float(value):.1%}"
    except (TypeError, ValueError, OverflowError):
        return "N/A"


def _format_money_metric(value: object) -> str:
    try:
        if value is None:
            return "N/A"
        return f"¥{float(value):,.2f}"
    except (TypeError, ValueError, OverflowError):
        return "N/A"


def _format_cn_date_label(value: object) -> str:
    raw = str(value or "").strip()
    if not raw:
        return "N/A"
    try:
        return datetime.strptime(raw[:10], "%Y-%m-%d").strftime("%Y年%m月%d日")
    except ValueError:
        return raw


def _humanize_plan_adoption_status(*, raw_target: object, formal_target: object) -> str:
    raw_value = _to_float_or_none(raw_target)
    formal_value = _to_float_or_none(formal_target)
    if raw_value is None or raw_value <= 0.0:
        return "N/A"
    if formal_value is None or formal_value <= 0.0:
        return "未采纳"
    if abs(formal_value - raw_value) < 1e-12:
        return "已采纳"
    if formal_value < raw_value:
        return "部分采纳"
    return "已采纳并上调"


def _first_present(*values: object) -> object | None:
    for value in values:
        if value is not None and value != "":
            return value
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


def _resolve_today_workflow_plan_source_dir(
    *,
    plan_root: Path,
    today_str: str,
) -> tuple[str | None, Path | None]:
    expected_today_dir = plan_root / today_str
    if expected_today_dir.exists() and expected_today_dir.is_dir():
        if _resolve_existing_formal_team_plan_path(expected_today_dir, include_baseline=True) is not None:
            return today_str, expected_today_dir
    candidates: list[tuple[str, Path, int, int, int]] = []
    for date_str, date_dir in _iter_workflow_plan_date_dirs(plan_root):
        if _resolve_next_trading_day_for_display(date_str) != today_str:
            continue
        baseline_exists = int((date_dir / FORMAL_BASELINE_PLAN_FILE).exists())
        final_exists = int((date_dir / FORMAL_FINAL_PLAN_FILE).exists())
        formal_exists = int(_resolve_existing_formal_team_plan_path(date_dir, include_baseline=True) is not None)
        if not (baseline_exists or final_exists or formal_exists):
            continue
        candidates.append((date_str, date_dir, formal_exists, final_exists, baseline_exists))

    if not candidates:
        return None, None

    candidates.sort(
        key=lambda item: (
            int(item[2]),
            int(item[3]),
            int(item[4]),
            str(item[0]),
        ),
        reverse=True,
    )
    source_date, source_dir, _, _, _ = candidates[0]
    return source_date, source_dir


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
    formal_plan_path = _resolve_existing_formal_team_plan_path(status_dir, include_baseline=True)

    baseline_exists = baseline_path.exists()
    final_exists = final_path.exists()
    formal_exists = formal_plan_path is not None
    effective_role = "missing"
    if formal_plan_path is not None:
        described_role = str(_describe_workflow_plan_file(formal_plan_path.name).get("role") or "missing")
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
        "current_formal_plan_role_label": effective_role_label_map.get(effective_role, effective_role_label_map["missing"]),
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
    usage_boundary = str(
        adjustment.get("usage_boundary")
        or payload.get("usage_boundary")
        or "research_only"
    ).strip()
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
        "baseline_plan_path": str(
            adjustment.get("baseline_plan_path")
            or plan_paths.get("baseline_plan_path")
            or ""
        ),
        "final_plan_path": str(
            adjustment.get("final_plan_path")
            or plan_paths.get("final_plan_path")
            or ""
        ),
        "default_plan_path_after_apply": str(
            adjustment.get("default_plan_path_after_apply")
            or plan_paths.get("default_plan_path_after_apply")
            or ""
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


def _humanize_distribution_usage_boundary(boundary: object) -> str:
    key = str(boundary or "").strip().lower()
    mapping = {
        "research_only": "只做研究对照（research_only）",
        "formal_candidate": "手动候选入口（formal_candidate，仍需复核）",
        "formal_active": "正式入口（formal_active，仍需签出与执行端检查）",
    }
    return mapping.get(key, str(boundary or "未知"))


def _humanize_raw_layer_account_mode(account_mode: object) -> str:
    key = str(account_mode or "").strip().lower()
    if key == "shared_virtual_account_same_total_asset":
        return "共享100000对照视角"
    return "N/A"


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
        "SWAP": "换仓",
        "HOLD": "持有",
        "SELL": "卖出",
        "BUY": "买入",
    }
    return mapping.get(text, text or "待定")


def _humanize_market_environment_label(value: object, *, status: object = None) -> str:
    text = str(value or "").strip()
    status_text = str(status or "").strip().lower()
    if text and text != "未知":
        return text
    if status_text == "success":
        return "已生成（标签缺失）"
    return "未知"


def _humanize_breadth_signal(value: object) -> str:
    key = str(value or "").strip().upper()
    mapping = {
        "GREEN": "GREEN（3个来源一致偏强）",
        "YELLOW": "YELLOW（2个来源偏强，1个来源分歧）",
        "RED": "RED（多个来源偏弱）",
    }
    return mapping.get(key, str(value or "N/A"))


def _humanize_sector_resonance(value: object) -> str:
    try:
        score = float(value)
    except (TypeError, ValueError, OverflowError):
        return "N/A"
    if score >= 0.7:
        note = "较强"
    elif score >= 0.4:
        note = "中等"
    else:
        note = "偏弱"
    return f"{score:.2f}（{note}）"


def _humanize_sector_state_code(value: object) -> str:
    key = str(value or "").strip().lower()
    if key == "retired":
        return "retired（旧状态码已退役，不再作为主读法）"
    return str(value or "N/A")


def _display_text_or_dash(value: object) -> str:
    text = str(value or "").strip()
    return text if text else "-"


def _humanize_yes_no(value: object) -> str:
    if value is None:
        return "-"
    return "是" if bool(value) else "否"


def _humanize_common_status(value: object) -> str:
    key = str(value or "").strip().lower()
    mapping = {
        "ok": "正常",
        "success": "成功",
        "ready": "就绪",
        "active": "启用中",
        "blocked": "阻断",
        "failed": "失败",
        "error": "异常",
        "missing": "缺失",
        "unknown": "未知",
        "research_only": "仅研究态",
    }
    return mapping.get(key, _display_text_or_dash(value))


def _humanize_trade_gate_decision(value: object) -> str:
    key = str(value or "").strip().lower()
    mapping = {
        "allow": "允许交易",
        "enabled": "允许交易",
        "block": "禁止交易",
        "disabled": "禁止交易",
        "review": "需人工确认",
        "shadow": "仅观察",
    }
    return mapping.get(key, _display_text_or_dash(value))


def _humanize_t_track_review_status(value: object) -> str:
    key = str(value or "").strip().lower()
    mapping = {
        "ready_for_manual_formal_candidate_review": "可放开手动候选入口",
        "ready_for_manual_formal_active_review": "可申请手动正式入口",
        "blocked": "当前不可放开",
        "missing": "未生成",
        "unknown": "未知",
    }
    return mapping.get(key, _display_text_or_dash(value))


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
            target_position = signal.get("target_position")
            try:
                target_position_f = float(target_position) if target_position is not None else 0.0
            except (TypeError, ValueError, OverflowError):
                target_position_f = 0.0
            action = "持有" if target_position_f > 0.0 else "观察"
        rows.append(
            {
                "symbol": symbol,
                "name": _lookup_stock_name_for_ui(symbol, name_map),
                "owner_trader": str(_first_present(order.get("owner_trader"), signal.get("owner_trader"), "-")),
                "action": action,
                "target_position": signal.get("target_position"),
                "value": _first_present(order.get("value"), signal.get("planned_value")),
                "quantity": _first_present(order.get("quantity"), signal.get("planned_quantity")),
            }
        )
    action_rank = {"新建仓": 0, "买入": 0, "增仓": 1, "减仓": 2, "清仓": 3, "卖出": 3, "换仓": 4, "持有": 8, "观察": 9}
    rows.sort(key=lambda row: (action_rank.get(str(row.get("action") or ""), 99), str(row.get("symbol") or "")))
    return rows


def _to_float_or_none(value: object) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _build_same_day_plan_file_row(
    *,
    plan_date: str,
    file_name: str,
    path: Path,
    raw_plan: dict[str, Any],
) -> dict[str, Any]:
    desc = _describe_workflow_plan_file(file_name)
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
                _describe_workflow_plan_file(str(item.get("file_name") or "")).get("sort_priority")
                if _describe_workflow_plan_file(str(item.get("file_name") or "")).get("sort_priority") is not None
                else 99
            ),
            str(item.get("file_name") or ""),
        )
    )

    diff_rows: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    adjustment = (
        adjustment_payload.get("distribution_plan_adjustment")
        if isinstance(adjustment_payload, dict) and isinstance(adjustment_payload.get("distribution_plan_adjustment"), dict)
        else {}
    )
    diff_summary = adjustment.get("diff_summary") if isinstance(adjustment.get("diff_summary"), dict) else {}
    blocked_rows = diff_summary.get("blocked_buy_rows") if isinstance(diff_summary.get("blocked_buy_rows"), list) else []
    reduced_rows = diff_summary.get("reduced_held_rows") if isinstance(diff_summary.get("reduced_held_rows"), list) else []
    removed_order_symbols = diff_summary.get("removed_order_symbols") if isinstance(diff_summary.get("removed_order_symbols"), list) else []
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


def _format_readonly_source_caption(payload: dict[str, Any], *, label: str) -> str:
    source_date = (
        payload.get("source_trade_date")
        or payload.get("as_of_date")
        or payload.get("window_end")
        or payload.get("generated_at")
        or payload.get("generated_at_utc")
        or "-"
    )
    source_path = str(payload.get("source_path") or "-")
    no_behavior_change = payload.get("no_behavior_change", True)
    return (
        f"{label}来源日期={source_date}；"
        f"不改变交易行为={_humanize_yes_no(no_behavior_change)}；"
        f"事实来源文件={source_path}"
    )


def _load_market_breadth_crosscheck_for_display() -> dict[str, Any]:
    for path in (
        Path("runtime_data") / "trading_plan_brief_last.json",
        Path("runtime_data") / "market_breadth_daily_last.json",
    ):
        payload = _try_read_json_dict(path)
        if not isinstance(payload, dict):
            continue
        if path.name == "trading_plan_brief_last.json":
            crosscheck = payload.get("market_breadth_crosscheck")
            if isinstance(crosscheck, dict):
                out = dict(crosscheck)
                out.setdefault("as_of_date", str(payload.get("as_of_date") or ""))
                out.setdefault("generated_at", str(payload.get("generated_at") or ""))
                out.setdefault("source_path", path.as_posix())
                out.setdefault("no_behavior_change", True)
                return out
        raw_crosscheck = payload.get("market_state_crosscheck")
        if isinstance(raw_crosscheck, dict):
            return {
                "status": str(raw_crosscheck.get("status") or payload.get("status") or ""),
                "as_of_date": str(payload.get("as_of_date") or ""),
                "source_trade_date": str(payload.get("source_trade_date") or ""),
                "breadth": payload.get("breadth"),
                "health_state": str(payload.get("health_state") or ""),
                "crosscheck_signal": str(raw_crosscheck.get("signal") or ""),
                "risk_note": str(raw_crosscheck.get("risk_note") or ""),
                "index_direction": str(raw_crosscheck.get("index_direction") or ""),
                "sector_direction": str(raw_crosscheck.get("sector_direction") or ""),
                "stock_direction": str(raw_crosscheck.get("stock_direction") or ""),
                "no_behavior_change": bool(payload.get("no_behavior_change", True))
                and bool(raw_crosscheck.get("no_behavior_change", True)),
                "source_path": path.as_posix(),
            }
    return {}


def _load_stable_env_shadow_summary_for_display() -> dict[str, Any]:
    for path in (
        Path("runtime_data") / "trading_plan_brief_last.json",
        Path("runtime_data") / "weekly_governance_review_last.json",
    ):
        payload = _try_read_json_dict(path)
        if not isinstance(payload, dict):
            continue
        if path.name == "trading_plan_brief_last.json":
            summary = payload.get("stable_env_shadow_summary")
        else:
            results = payload.get("results") if isinstance(payload.get("results"), dict) else {}
            summary = results.get("stable_env_shadow_summary")
        if isinstance(summary, dict):
            out = dict(summary)
            out.setdefault("source_path", path.as_posix())
            out.setdefault("as_of_date", str(payload.get("as_of_date") or ""))
            out.setdefault("window_end", str(payload.get("window_end") or ""))
            out.setdefault("generated_at", str(payload.get("generated_at") or ""))
            return out
    return {}


def _load_sector_env_validation_for_display() -> dict[str, Any]:
    path = Path("runtime_data") / "sector_env_validation_last.json"
    payload = _try_read_json_dict(path)
    if not isinstance(payload, dict):
        return {}
    out = dict(payload)
    out.setdefault("source_path", path.as_posix())
    out.setdefault("no_behavior_change", True)
    return out


def _build_sector_env_status_readout(sector_env_validation: dict[str, Any] | None) -> dict[str, Any]:
    payload = sector_env_validation if isinstance(sector_env_validation, dict) else {}
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    resonance = (
        payload.get("resonance_shadow_summary")
        if isinstance(payload.get("resonance_shadow_summary"), dict)
        else {}
    )
    latest = resonance.get("latest") if isinstance(resonance.get("latest"), dict) else {}
    if not payload and not summary and not resonance:
        return {}

    return {
        "status": str(payload.get("status") or "missing"),
        "ready_for_governed_reference": bool(summary.get("ready_for_governed_reference")),
        "claim_boundary": str(summary.get("claim_boundary") or ""),
        "member_snapshot_effective_date": str(summary.get("member_snapshot_effective_date") or "未接入/缺快照"),
        "member_snapshot_proxy_window_used": bool(summary.get("member_snapshot_proxy_window_used")),
        "resonance_status": str(resonance.get("status") or "N/A"),
        "sector_heat_resonance_score": str(latest.get("sector_heat_resonance_score") if latest.get("sector_heat_resonance_score") is not None else "N/A"),
        "sector_resonance_read_as": "continuous_fact_only",
        "legacy_state_fields_display": "retired",
        "source_path": str(payload.get("source_path") or "runtime_data/sector_env_validation_last.json"),
        "no_behavior_change": bool(payload.get("no_behavior_change", True))
        and bool(resonance.get("no_behavior_change", True)),
    }


def _trading_policy_display_from_diagnostics(diagnostics: dict[str, Any] | None) -> dict[str, Any]:
    from zui.pages.trading_plan_page_modules.trading_plan_page_display_adapters import (
        _trading_policy_display_from_diagnostics as _impl,
    )

    return _impl(diagnostics)


def _local_market_data_preflight_display_from_diagnostics(diagnostics: dict[str, Any] | None) -> dict[str, Any]:
    from zui.pages.trading_plan_page_modules.trading_plan_page_display_adapters import (
        _local_market_data_preflight_display_from_diagnostics as _impl,
    )

    return _impl(diagnostics)


def _render_local_market_data_preflight_interpretation(*, preflight: dict[str, Any]) -> None:
    """本地行情覆盖预检解读：把 facts-only 证据变成"人能看懂"的解释。

    约束：
    - 只展示落盘证据，不猜测，不写入任何 SSOT。
    - 重点解决"为什么计划生成失败/为什么数据看起来不够"这类运营问题。
    """
    from zui.pages.trading_plan_page_modules.trading_plan_page_interpretation_renderers import (
        _render_local_market_data_preflight_interpretation as _impl,
    )

    return _impl(preflight=preflight)


def _build_view_plan_from_raw_plan(
    *,
    as_of_date: str,
    raw_plan: dict[str, Any],
    plan_path: str | None,
) -> dict[str, Any]:
    """将 production 落盘计划（正式入口或历史兼容文件）包装成 UI 展示模型。"""
    from zui.pages.trading_plan_page_modules.trading_plan_page_view_models import (
        _build_view_plan_from_raw_plan as _impl,
    )

    return _impl(as_of_date=as_of_date, raw_plan=raw_plan, plan_path=plan_path)


def _resolve_next_trading_day_for_display(as_of_date: str) -> str:
    """将落盘快照日映射为页面主展示的交易使用日（下一交易日）。"""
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


def _build_trader_raw_plan_compare_view(full_plan: dict[str, Any]) -> dict[str, Any]:
    from zui.pages.trading_plan_page_modules.trading_plan_page_view_models import (
        _build_trader_raw_plan_compare_view as _impl,
    )

    return _impl(full_plan)


def _refresh_view_plan_if_stale(view_plan: dict[str, Any]) -> dict[str, Any]:
    """对 session 中旧的 current_plan 做一次轻量刷新，避免继续展示空 portfolio。"""
    if not isinstance(view_plan, dict):
        return view_plan

    portfolio = view_plan.get("portfolio") if isinstance(view_plan.get("portfolio"), dict) else {}
    if bool(portfolio.get("_snapshot_available")):
        return view_plan

    source = view_plan.get("_source") if isinstance(view_plan.get("_source"), dict) else {}
    plan_path = str(source.get("plan_path") or "").strip()
    plan_meta = source.get("plan_metadata") if isinstance(source.get("plan_metadata"), dict) else {}
    as_of_date = str(view_plan.get("date") or plan_meta.get("as_of_date") or "").strip()
    if not plan_path or not as_of_date:
        return view_plan

    raw_plan = _try_read_json_dict(Path(plan_path))
    if not isinstance(raw_plan, dict) or not raw_plan:
        return view_plan

    return _build_view_plan_from_raw_plan(as_of_date=as_of_date, raw_plan=raw_plan, plan_path=plan_path)


def _call_trading_plan_evidence_renderer(name: str, /, *args: Any, **kwargs: Any) -> Any:
    """Canonical thin wrapper: keep external imports on trading_plan_page.py."""
    from zui.pages.trading_plan_page_modules import trading_plan_page_evidence_renderers as _mod

    return getattr(_mod, name)(*args, **kwargs)


def _call_trading_plan_seat_state_readout(name: str, /, *args: Any, **kwargs: Any) -> Any:
    """Canonical thin wrapper: keep seat-state helper imports on trading_plan_page.py."""
    from zui.pages.trading_plan_page_modules import trading_plan_page_seat_state_readouts as _mod

    return getattr(_mod, name)(*args, **kwargs)


def _build_d1_observation_contract_brief(diagnostics: dict[str, Any] | None) -> dict[str, Any] | None:
    return _call_trading_plan_evidence_renderer("_build_d1_observation_contract_brief", diagnostics)


def _build_signal_observation_brief(row: dict[str, Any] | None) -> str:
    return _call_trading_plan_evidence_renderer("_build_signal_observation_brief", row)


def _build_team_seat_risk_readout(diagnostics: dict[str, Any] | None) -> dict[str, Any] | None:
    return _call_trading_plan_evidence_renderer("_build_team_seat_risk_readout", diagnostics)


def _build_trader_team_seat_feedback_rows(diagnostics: dict[str, Any] | None) -> list[dict[str, Any]]:
    return _call_trading_plan_evidence_renderer("_build_trader_team_seat_feedback_rows", diagnostics)


def _build_seat_state_snapshot_readout(evidence: dict[str, Any] | None) -> dict[str, Any] | None:
    return _call_trading_plan_evidence_renderer("_build_seat_state_snapshot_readout", evidence)


def _build_opening_overview_readout(
    *,
    full_plan: dict[str, Any],
    market_breadth_crosscheck: dict[str, Any] | None = None,
    stable_env_shadow: dict[str, Any] | None = None,
    sector_env_validation: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the default-visible pre-open readout from existing read-only facts."""
    payload = full_plan if isinstance(full_plan, dict) else {}
    diagnostics = payload.get("diagnostics") if isinstance(payload.get("diagnostics"), dict) else {}
    trader_evidence = payload.get("trader_evidence") if isinstance(payload.get("trader_evidence"), dict) else {}
    market_env_raw = payload.get("market_env") if isinstance(payload.get("market_env"), dict) else {}
    position_budget = diagnostics.get("position_budget") if isinstance(diagnostics.get("position_budget"), dict) else {}
    generation_limits = diagnostics.get("generation_limits") if isinstance(diagnostics.get("generation_limits"), dict) else {}
    derived_limits = generation_limits.get("derived") if isinstance(generation_limits.get("derived"), dict) else {}
    team_budget = diagnostics.get("team_seat_budget") if isinstance(diagnostics.get("team_seat_budget"), dict) else {}
    global_budget = team_budget.get("global_budget") if isinstance(team_budget.get("global_budget"), dict) else {}

    breadth = market_breadth_crosscheck if isinstance(market_breadth_crosscheck, dict) else {}
    stable_shadow = stable_env_shadow if isinstance(stable_env_shadow, dict) else {}
    sector_resonance = (
        stable_shadow.get("sector_resonance")
        if isinstance(stable_shadow.get("sector_resonance"), dict)
        else {}
    )

    seat_state_readout = _build_seat_state_snapshot_readout(trader_evidence)
    seat_rows = (
        seat_state_readout.get("rows")
        if isinstance(seat_state_readout, dict) and isinstance(seat_state_readout.get("rows"), list)
        else []
    )
    if not seat_rows:
        seat_rows = _build_trader_team_seat_feedback_rows(diagnostics)
    sector_env = _build_sector_env_status_readout(sector_env_validation)
    market_env = (
        market_env_raw
        if isinstance(market_env_raw, dict) and str(market_env_raw.get("status") or "").strip()
        else _market_env_display_from_diagnostics(diagnostics)
    )

    return {
        "market": {
            "environment": str(market_env.get("environment") or "未知"),
            "volatility": str(market_env.get("volatility") or "未知"),
            "trend": str(market_env.get("trend") or "未知"),
            "status": str(market_env.get("status") or "unknown"),
            "reason": str(market_env.get("reason") or ""),
            "breadth_signal": str(breadth.get("crosscheck_signal") or "N/A"),
            "breadth": _format_ratio_metric(breadth.get("breadth")),
            "directions": "/".join(
                [
                    str(breadth.get("index_direction") or "-"),
                    str(breadth.get("sector_direction") or "-"),
                    str(breadth.get("stock_direction") or "-"),
                ]
            ),
            "sector_resonance": str(sector_resonance.get("sector_heat_resonance_score") or "N/A"),
        },
        "budget": {
            "target_gross_exposure": _format_ratio_metric(
                _first_present(
                    derived_limits.get("target_gross_exposure_effective"),
                    position_budget.get("target_total_exposure"),
                    position_budget.get("target_gross_exposure"),
                    global_budget.get("target_gross_exposure"),
                )
            ),
            "total_exposure_after": _format_ratio_metric(
                _first_present(
                    position_budget.get("total_exposure_after"),
                    position_budget.get("total_target_position_after"),
                    global_budget.get("total_exposure_after"),
                )
            ),
            "remaining_unallocated": _format_ratio_metric(
                _first_present(
                    position_budget.get("remaining_unallocated"),
                    position_budget.get("remaining_budget"),
                    global_budget.get("remaining_unallocated"),
                )
            ),
        },
        "trader_rows": [
            {
                "trader": str(row.get("trader") or ""),
                "今日状态": str(row.get("status") or ""),
                "今日可批新增": str(row.get("approved_buying_power") or row.get("deployable_cash") or "未知"),
                "可动现金": str(row.get("deployable_cash") or "未知"),
                "已占用资本": str(row.get("committed_capital") or "未知"),
                "限制原因": str(row.get("constraints") or "无明显限制"),
            }
            for row in seat_rows
            if isinstance(row, dict)
        ][:4],
        "sector_env": sector_env,
    }


def _build_explicit_sell_readout(
    *,
    signals: list[dict[str, Any]] | None,
    diagnostics: dict[str, Any] | None,
    orders: list[dict[str, Any]] | None,
) -> dict[str, Any] | None:
    return _call_trading_plan_evidence_renderer(
        "_build_explicit_sell_readout",
        signals=signals,
        diagnostics=diagnostics,
        orders=orders,
    )


def _build_reduce_readout(
    *,
    signals: list[dict[str, Any]] | None,
    diagnostics: dict[str, Any] | None,
    orders: list[dict[str, Any]] | None,
) -> dict[str, Any] | None:
    return _call_trading_plan_evidence_renderer(
        "_build_reduce_readout",
        signals=signals,
        diagnostics=diagnostics,
        orders=orders,
    )


def _humanize_executable_orders_reason(reason_code: str | None) -> str:
    return _call_trading_plan_evidence_renderer("_humanize_executable_orders_reason", reason_code)


def _humanize_explicit_sell_execution_reason(
    *,
    reason_code: str | None,
    missing_sell_order_count: int,
    explicit_sell_bypass_count: int,
) -> str | None:
    return _call_trading_plan_evidence_renderer(
        "_humanize_explicit_sell_execution_reason",
        reason_code=reason_code,
        missing_sell_order_count=missing_sell_order_count,
        explicit_sell_bypass_count=explicit_sell_bypass_count,
    )


def _humanize_reduce_execution_reason(
    *,
    reason_code: str | None,
    missing_reduce_order_count: int,
) -> str | None:
    return _call_trading_plan_evidence_renderer(
        "_humanize_reduce_execution_reason",
        reason_code=reason_code,
        missing_reduce_order_count=missing_reduce_order_count,
    )


def _humanize_override_reason_counts(
    reason_counts: dict[str, Any] | None,
) -> tuple[dict[str, int], str]:
    return _call_trading_plan_evidence_renderer("_humanize_override_reason_counts", reason_counts)


def _humanize_trader_label(value: object) -> str:
    return _call_trading_plan_evidence_renderer("_label_trader", value)


def _sell_readout_scope_caption() -> str:
    return _call_trading_plan_evidence_renderer("_sell_readout_scope_caption")


def _build_learned_fields_verify_readout(diagnostics: dict[str, Any] | None) -> dict[str, Any] | None:
    return _call_trading_plan_evidence_renderer("_build_learned_fields_verify_readout", diagnostics)


def _build_phase25_verify_readout(diagnostics: dict[str, Any] | None) -> dict[str, Any] | None:
    return _call_trading_plan_evidence_renderer("_build_phase25_verify_readout", diagnostics)


def _build_position_sizing_reason_sheet(full_plan: dict[str, Any] | None) -> dict[str, Any]:
    return _call_trading_plan_evidence_renderer("_build_position_sizing_reason_sheet", full_plan)


def _build_h2_soft_gate_ui_readout(full_plan: dict[str, Any] | None) -> dict[str, Any] | None:
    return _call_trading_plan_evidence_renderer("_build_h2_soft_gate_ui_readout", full_plan)


def render_plan_evidence(*, full_plan: dict[str, Any], expected_trader_types: tuple[str, ...]) -> None:
    return _call_trading_plan_evidence_renderer(
        "render_plan_evidence",
        full_plan=full_plan,
        expected_trader_types=expected_trader_types,
    )


def _build_single_trader_seat_state_action_readout(
    trader_name: str,
    row: dict[str, Any] | None,
) -> dict[str, Any]:
    return _call_trading_plan_seat_state_readout(
        "_build_single_trader_seat_state_action_readout",
        trader_name,
        row,
    )


def _build_team_trader_seat_state_action_rows(
    window_by_trader: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    return _call_trading_plan_seat_state_readout("_build_team_trader_seat_state_action_rows", window_by_trader)


def _build_team_trader_held_add_summary_line(action_rows: list[dict[str, Any]] | None) -> str:
    return _call_trading_plan_seat_state_readout("_build_team_trader_held_add_summary_line", action_rows)


def _build_team_trader_seat_state_action_evidence_rows(
    action_rows: list[dict[str, Any]] | None,
) -> list[dict[str, str]]:
    return _call_trading_plan_seat_state_readout("_build_team_trader_seat_state_action_evidence_rows", action_rows)


def _build_team_trader_held_reasoning_comparison_rows(
    action_rows: list[dict[str, Any]] | None,
) -> list[dict[str, str]]:
    return _call_trading_plan_seat_state_readout("_build_team_trader_held_reasoning_comparison_rows", action_rows)


def _build_team_trader_held_reasoning_comparison_summary_line(
    rows: list[dict[str, Any]] | None,
) -> str:
    return _call_trading_plan_seat_state_readout("_build_team_trader_held_reasoning_comparison_summary_line", rows)


def _build_team_trader_held_reasoning_alert_summary_line(
    rows: list[dict[str, Any]] | None,
) -> str:
    return _call_trading_plan_seat_state_readout("_build_team_trader_held_reasoning_alert_summary_line", rows)


def _build_signal_held_snapshot_brief(row: dict[str, Any] | None) -> str:
    return _call_trading_plan_seat_state_readout("_build_signal_held_snapshot_brief", row)


def _build_order_policy_scope_readout(orders: list[dict[str, Any]] | None) -> dict[str, Any] | None:
    return _call_trading_plan_evidence_renderer("_build_order_policy_scope_readout", orders)


def _build_signal_top_line(row: dict[str, Any] | None) -> str:
    return _call_trading_plan_evidence_renderer("_build_signal_top_line", row)


class TradingPlanPage(ZBasePage):
    """交易计划页面

    展示次日操作计划,包含:
    - 市场环境判断
    - 当前持仓和资金状况
    - 具体操作建议(清仓/减仓/增仓/新建仓)
    - 止盈止损点位
    - 操作理由和风险提示
    """

    def __init__(self) -> None:
        """初始化交易计划页面"""
        super().__init__(page_name="trading_plan", title="📋 交易计划")

        # 延迟初始化服务
        self._services_initialized = False
        self._market_env_judge = None

    def _init_services(self):
        """延迟初始化服务

        使用主 DI container 获取所需服务。
        如果服务不可用,使用降级策略。
        """
        if self._services_initialized:
            return

        try:
            from share.interfaces import IMarketEnvJudge
            from zinfra.di.bootstrap import get_container

            container = get_container()

            # Resolve optional services for display-only purposes.
            # Canonical DI key: interface type（避免 string-key 真值源脑裂）
            self._market_env_judge = container.try_resolve(IMarketEnvJudge)

            self._services_initialized = True

            logger.info(
                "services initialized: MarketEnvJudge=%s, TradingPlanGenerationServiceModule=%s",
                "yes" if self._market_env_judge else "no",
                "yes" if self._check_services_availability() else "no",
            )

        except Exception as e:
            logger.error("服务初始化失败: %s", e, exc_info=True)
            self._services_initialized = True  # 标记为已初始化,避免重复尝试

    def render_content(self) -> None:
        """渲染页面主体"""
        # 初始化服务
        self._init_services()

        # 页面标题由 BasePage.render() 自动添加
        st.markdown("---")
        self._render_formal_account_snapshot_summary()

        selected = st.radio(
            "交易计划主分区",
            options=["history_plan", "new_plan"],
            format_func=lambda key: {
                "new_plan": "📝 生成新计划",
                "history_plan": "📚 历史计划",
            }.get(str(key), str(key)),
            index=0,
            horizontal=True,
            key="trading_plan_root_section",
            label_visibility="collapsed",
        )

        if selected == "history_plan":
            self._render_history_tab()
        else:
            self._render_new_plan_tab()

    def _render_formal_account_snapshot_summary(self) -> None:
        summary = _load_account_snapshot_summary_readout()
        st.markdown("### 💼 当前正式账户摘要")
        st.caption("这里只显示正式模拟账户。研究/沙盒回放的隔离账户，不会写到这里。")
        cols = st.columns(4)
        with cols[0]:
            st.metric("总资产", _format_money_metric(summary.get("total_value")) if summary.get("status") == "ok" else "-")
        with cols[1]:
            st.metric("现金", _format_money_metric(summary.get("cash")) if summary.get("status") == "ok" else "-")
        with cols[2]:
            st.metric(
                "持仓市值",
                _format_money_metric(summary.get("holding_value")) if summary.get("status") == "ok" else "-",
            )
        with cols[3]:
            st.metric("持仓股票数", str(summary.get("position_count") or 0) if summary.get("status") == "ok" else "-")

        st.caption(
            f"账户快照日：{summary.get('as_of_date') or '-'}｜更新时间：{summary.get('updated_at') or '-'}｜"
            f"状态：{_humanize_common_status(summary.get('status'))}｜来源：`{summary.get('source_path') or ''}`"
        )
        if summary.get("paper_window_end"):
            st.caption(
                f"上游 paper 窗口终点：{summary.get('paper_window_end')}｜"
                f"paper 状态：{_humanize_common_status(summary.get('paper_trading_status'))}"
            )
        if summary.get("has_zero_asset_anomaly"):
            st.warning(str(summary.get("anomaly_message") or ""))
        st.markdown("---")

    def _render_new_plan_tab(self):
        """渲染生成新计划的tab"""

        # 页面说明
        with st.expander("📖 使用说明", expanded=False):
            st.markdown("""
            - 先看当前持仓，再看今日最终计划。
            - 资金状况用于确认总资产、现金余额、持仓市值。
            - 开盘前总览用于快速看市场强弱、仓位计划、Trader 席位。
            - 下方证据区只在需要追原因时再展开。
            """)

        # 日期选择
        col1, col2 = st.columns([2, 3])

        with col1:
            # 生产口径：计划生成以"最新选股快照（stock_selection_history）"的日期为准。
            # 避免 UI 手工指定未来日期导致 reports/trader_plans 目录出现"未来 as_of_date"，
            # 从而污染离线评估的 window_end / SSOT 证据链。
            latest_snapshot = _load_latest_stock_selection_snapshot() or {}
            default_plan_date = datetime.now().date()
            try:
                sp = str(latest_snapshot.get("_snapshot_path") or "").strip()
                name = Path(sp).name if sp else ""
                if len(name) >= 10:
                    default_plan_date = date.fromisoformat(name[:10])
            except (TypeError, ValueError):
                default_plan_date = datetime.now().date()

            plan_date = st.date_input(
                "📅 计划快照日（最新快照）",
                value=default_plan_date,
                help=(
                    "生产口径：计划生成以最新 stock_selection 快照日期为准；"
                    "UI 不建议手工指定未来日期（避免污染 reports/trader_plans 的评估窗口）。"
                ),
                disabled=True,
            )

        with col2:
            st.info(f"当前时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

        st.markdown("---")

        self._render_today_workflow_plan_status(today=datetime.now().date())

        # Paper 通道状态（只读事实）：帮助解释"为何资金/参数会变化"。
        with st.expander("🧬 Paper 通道状态（只读事实）", expanded=False):
            pae = _try_read_json_dict(Path("runtime_data") / "paper_active" / "paper_auto_evolution_last.json") or {}

            c1 = st.columns(1)[0]
            with c1:
                st.metric("Paper 自动进化状态", _humanize_common_status(pae.get("status")))
                if pae.get("window_end"):
                    st.caption(f"窗口终点：`{pae.get('window_end')}`")

            st.caption(
                "说明：Paper 通道（paper lane）的自动演进只影响 runtime_data/paper_active/；"
                "不改写 git 跟踪配置，也不影响生产 enforce。"
            )

        # 每日工作流选股落盘（只读事实）：展示最近一次"按 trader 的选股结果摘要"
        self._render_latest_stock_selection_summary()

        with st.expander("🧾 TradeGate（执行前门禁）摘要", expanded=False):
            self._render_trade_gate_pre_execution_summary()

        # 大盘/市场环境状态（真实数据优先）
        self._render_market_overview_panel()

        # 持仓信息输入
        st.subheader("💰 资金与持仓信息")
        portfolio = self._render_portfolio_input()

        st.markdown("---")

        # 生成计划按钮
        with st.expander("出货风险盘前修订（T轨；页面手动补跑入口）", expanded=False):
            st.caption("09:00 自动正式修订已在生产链固定运行；这里仅用于从页面手动补跑，或查看手动入口边界。")
            adjustment_enabled = st.checkbox(
                "本次生成后补跑 T轨 盘前修订",
                key="distribution_t_track_adjustment_enabled_ui",
                value=bool(st.session_state.get("distribution_t_track_adjustment_enabled_ui", False)),
                help="09:00 自动正式修订已在生产链固定运行；这里只影响你这次从页面发起的补跑请求。",
            )
            st.selectbox(
                "本次手动补跑边界",
                options=["research_only", "formal_candidate", "formal_active"],
                index=["research_only", "formal_candidate", "formal_active"].index(
                    str(st.session_state.get("distribution_t_track_usage_boundary_ui") or "research_only")
                    if str(st.session_state.get("distribution_t_track_usage_boundary_ui") or "research_only") in {"research_only", "formal_candidate", "formal_active"}
                    else "research_only"
                ),
                key="distribution_t_track_usage_boundary_ui",
                disabled=not adjustment_enabled,
                format_func=_humanize_distribution_usage_boundary,
                help="如果选 formal_active，仍要满足预检(pre-review)和手动签出；否则执行端会自动降级为 formal_candidate。",
            )
            st.caption(
                "边界说明：只做研究对照=只生成研究对照，不动正式入口；"
                "手动候选入口=允许生成 formal_candidate 结果继续复核；"
                "正式入口=允许请求 formal_active，但仍要过签出与执行端检查。"
            )
            c1, c2 = st.columns(2)
            with c1:
                st.checkbox(
                    "修订后刷新交易计划摘要(trading_plan_brief)",
                    key="distribution_t_track_refresh_trading_plan_brief_ui",
                    value=bool(st.session_state.get("distribution_t_track_refresh_trading_plan_brief_ui", False)),
                    disabled=not adjustment_enabled,
                )
            with c2:
                st.checkbox(
                    "修订后刷新每日信号(daily_signals)",
                    key="distribution_t_track_refresh_daily_signals_ui",
                    value=bool(st.session_state.get("distribution_t_track_refresh_daily_signals_ui", False)),
                    disabled=not adjustment_enabled,
                )
            if adjustment_enabled:
                selected_boundary = str(st.session_state.get("distribution_t_track_usage_boundary_ui") or "research_only")
                st.caption(
                    "这次页面请求会复用既有交易计划导出主链(trader_plan_export)，不会重跑全链。"
                    "formal_candidate 只生成手动候选结果；formal_active 若缺预检(pre-review)或手动签出，会被执行端自动降级。"
                )
                if selected_boundary in {"formal_candidate", "formal_active"}:
                    pre_review_payload = _load_distribution_t_track_formal_pre_review_snapshot(as_of_date=str(plan_date))
                    pre_review = _build_distribution_t_track_formal_pre_review_readout(
                        plan_date=str(plan_date),
                        payload=pre_review_payload,
                    )
                    st.caption("T轨手动入口预检卡（只读）：09:00 自动正式修订已在生产链固定运行；这里仅判断页面手动补跑边界。")
                    if bool(pre_review.get("available")):
                        pc1, pc2, pc3, pc4 = st.columns(4)
                        with pc1:
                            st.metric("复核状态", _humanize_t_track_review_status(pre_review.get("review_status")))
                        with pc2:
                            st.metric(
                                "推荐边界",
                                _humanize_distribution_usage_boundary(pre_review.get("recommended_usage_boundary") or "未知"),
                            )
                        with pc3:
                            st.metric(
                                "正式候选可用",
                                _humanize_yes_no(pre_review.get("formal_candidate_ready")),
                            )
                        with pc4:
                            st.metric(
                                "自动入口护栏满足",
                                _humanize_yes_no(pre_review.get("formal_active_ready")),
                            )
                        st.caption(str(pre_review.get("human_read_focus") or ""))
                        st.caption(f"摘要：{pre_review.get('summary_line') or '无'}")
                        st.caption(str(pre_review.get("human_read_boundary") or ""))
                        st.caption(
                            "执行预演："
                            f"candidate=`{pre_review.get('candidate_preview_status') or '-'}`"
                            f"/`{pre_review.get('candidate_preview_adjustment_status') or '-'}`；"
                            f"active=`{pre_review.get('active_preview_status') or '-'}`"
                            f"/`{pre_review.get('active_preview_adjustment_status') or '-'}`"
                        )
                        st.caption(
                            f"手动入口需要签出：{_humanize_yes_no(pre_review.get('manual_signoff_required'))}；"
                            f"阻断原因：{pre_review.get('blocking_reasons_text') or '无'}"
                        )
                        st.caption(
                            f"生成时间：{pre_review.get('generated_at') or '生成时间缺失'}；"
                            f"来源文件：`{pre_review.get('snapshot_path') or ''}`"
                        )
                    else:
                        st.info(str(pre_review.get("status_reason") or "当前未读到 T轨 手动入口预检(pre-review)。"))
                if selected_boundary == "formal_active":
                    st.checkbox(
                        "确认本次手动补跑已完成 formal_active 签出",
                        key="distribution_t_track_formal_active_manual_signoff_approved_ui",
                        value=bool(
                            st.session_state.get(
                                "distribution_t_track_formal_active_manual_signoff_approved_ui",
                                False,
                            )
                        ),
                        help="这里只提交本次页面手动补跑的签出字段；09:00 自动入口不需要你手工签字，执行端仍会继续检查预检(pre-review)。",
                    )
                    st.warning("当前选择正式入口（formal_active）：执行端仍会检查预检(pre-review)和手动签出；缺失时会自动降级为 formal_candidate。")

        col1, col2, col3 = st.columns([1, 2, 1])

        with col2:
            generate_button = st.button(
                "🔄 生成操作计划",
                type="primary",
                use_container_width=True,
                help="点击生成次日操作计划",
            )

        # 生成并显示计划
        if generate_button:
            self._generate_and_display_plan(plan_date, portfolio)

        # 显示历史计划(如果session中有)
        elif "current_plan" in st.session_state:
            st.session_state["current_plan"] = _refresh_view_plan_if_stale(st.session_state["current_plan"])
            st.markdown("---")
            st.subheader("📊 当前计划")
            self._render_plan(st.session_state["current_plan"])

    def _render_portfolio_input(self) -> dict[str, Any]:
        """展示/管理账户资金 SSOT（PaperTrading 模拟盘）。

        关键语义（长期方案，避免"100000 假资金"误导）：
        - 计划生成的资金/持仓以 SSOT 为准：paper_trading_last.json -> accounting/account_snapshot_*.json
        - UI 不再提供"手填总资产/现金/持仓明细"的入口；只允许通过"出入金事件/初始化重置"改变 SSOT。
        """
        from zoneinfo import ZoneInfo

        st.caption(
            "说明：本区展示并管理模拟盘资金 SSOT；它会驱动次日计划的仓位/金额（不再固定 100000）。"
        )

        # Best-effort infer current as_of_date from latest stock_selection snapshot filename.
        inferred_as_of_date = datetime.now().date().isoformat()
        try:
            latest_snapshot = _load_latest_stock_selection_snapshot() or {}
            sp = str(latest_snapshot.get("_snapshot_path") or "").strip()
            name = Path(sp).name if sp else ""
            if len(name) >= 10:
                inferred_as_of_date = name[:10]
        except (TypeError, ValueError):
            inferred_as_of_date = datetime.now().date().isoformat()

        snap_path = Path("runtime_data") / "accounting" / "account_snapshot_last.json"
        snap = _try_read_json_dict(snap_path) or {}
        summary = _load_account_snapshot_summary_readout()
        snap_as_of = str(summary.get("as_of_date") or "").strip()
        snap_updated_at = str(summary.get("updated_at") or "")
        status = str(summary.get("status") or "missing").strip().lower()
        reasons = snap.get("reasons") if isinstance(snap.get("reasons"), list) else []
        position_count = int(summary.get("position_count") or 0)

        c1, c2, c3, c4, c5 = st.columns(5)
        with c1:
            st.metric("计划日", inferred_as_of_date)
        with c2:
            st.metric("账户快照状态", _humanize_common_status(status))
        with c3:
            st.metric("现金", _format_money_metric(summary.get("cash")) if status == "ok" else "-")
        with c4:
            st.metric(
                "组合总资产",
                _format_money_metric(summary.get("total_value")) if status == "ok" else "-",
            )
        with c5:
            st.metric("持仓市值", _format_money_metric(summary.get("holding_value")) if status == "ok" else "-")

        st.caption(
            f"持仓股票数：{position_count}｜持仓更新时间：{snap_updated_at}｜快照文件：{snap_path.as_posix()}"
        )

        if snap_as_of and snap_as_of != inferred_as_of_date:
            st.info(
                f"账户快照日期（{snap_as_of}）与当前计划日（{inferred_as_of_date}）不一致。"
                "说明：它会在 scheduler 执行 TRADER_PLAN_EXPORT 时自动刷新。"
            )
        if status != "ok":
            reasons_text = "、".join([str(item) for item in reasons if str(item).strip()]) or "未提供"
            st.warning(f"当前账户快照不可用：状态={_humanize_common_status(status)}；原因={reasons_text}")
        elif summary.get("has_zero_asset_anomaly"):
            st.warning(str(summary.get("anomaly_message") or ""))

        with st.expander("正式账户操作（SSOT：出入金 / 正式账户重置）", expanded=False):
            epoch_path = Path("runtime_data") / "accounting" / "account_epoch.json"
            epoch = _try_read_json_dict(epoch_path) or {}
            epoch_initial = float(epoch.get("initial_capital") or 100000.0)
            reset_password_secret = _read_trading_account_reset_password()

            st.info(
                "这里管理的是正式模拟账户。日常正式回放只继承这份正式账户状态，"
                "不接受研究用临时账户快照。"
            )
            st.caption(
                "如果只是做研究/沙盒/生产对齐回放，请走独立研究入口；"
                "不要用这里给正式链临时换钱包。"
            )

            col_a, col_b, col_c = st.columns([2, 2, 1])
            with col_a:
                init_capital = st.number_input(
                    "正式账户初始资金（重置后现金=该值，持仓清零）",
                    min_value=0.0,
                    value=float(epoch_initial),
                    step=10000.0,
                    format="%.2f",
                )
            with col_b:
                reset_day = st.date_input(
                    "正式重置生效日期（交易日）",
                    value=date.fromisoformat(inferred_as_of_date),
                    help="建议选择当前计划日；正式模拟盘会从该日开始进入新账户纪元。",
                )
            with col_c:
                st.caption("高危操作")

            st.warning(
                "正式账户完整重置会归档并清理当前纸面账户、旧正式计划与旧 replay 证据，"
                "然后由 scheduler 重新播种空仓账户并导出首批正式计划。"
            )
            confirm_text = st.text_input(
                "输入正式重置确认词",
                value="",
                placeholder=_RESET_CONFIRM_TEXT,
                help=f"必须精确输入：{_RESET_CONFIRM_TEXT}",
                key="trading_account_reset_confirm_text",
            )
            reset_password_input = st.text_input(
                "输入正式重置口令",
                value="",
                type="password",
                help=f"口令来自环境变量或 .env：{_RESET_PASSWORD_ENV}",
                key="trading_account_reset_password_input",
            )
            if not reset_password_secret:
                st.error(
                    f"未配置 `{_RESET_PASSWORD_ENV}`，已禁用完整重置。"
                    "请在项目 `.env` 中添加该变量；本地开发环境会从 `.env` 读取。"
                )
            confirm_ok = str(confirm_text or "").strip() == _RESET_CONFIRM_TEXT
            password_ok = bool(reset_password_secret) and hmac.compare_digest(
                str(reset_password_input or "").strip(),
                str(reset_password_secret),
            )
            do_reset = st.button(
                "🧹 提交正式账户重置请求",
                use_container_width=True,
                disabled=not (confirm_ok and password_ok),
                help="必须先输入固定确认词和正确口令；实际执行由 scheduler 正式链完成。",
            )

            if do_reset:
                try:
                    from zservices.jobs.data_update_scheduler.task_request_inbox import (
                        submit_task_request,
                    )

                    reason = (
                        "ui_trading_plan_page_full_account_reset"
                        f"; previous_snapshot_status={status}; previous_snapshot_date={snap_as_of or '-'}"
                    )
                    request_id = uuid.uuid4().hex
                    auth_proof = _build_trading_account_reset_auth_proof(
                        request_id=request_id,
                        reset_at=reset_day.isoformat(),
                        initial_capital=float(init_capital),
                        confirm_text=_RESET_CONFIRM_TEXT,
                        secret=reset_password_secret,
                    )
                    payload = {
                        "reset_at": reset_day.isoformat(),
                        "initial_capital": float(init_capital),
                        "confirm_text": _RESET_CONFIRM_TEXT,
                        "auth_proof": auth_proof,
                        "reason": reason,
                    }
                    req = submit_task_request(
                        request_type="trading_account_reset",
                        payload=payload,
                        source="ui:trading_plan",
                        request_id=request_id,
                    )
                    rid = str(req.get("request_id") or "").strip()
                    if rid:
                        st.session_state["trading_account_reset_request_id"] = rid
                    st.success(f"✅ 已提交正式账户重置后台请求（request_id={rid}）")
                    st.info("请等待 scheduler receipt 和任务完成状态；完成后页面会刷新展示新的正式账户快照。")
                    st.rerun()
                except TRADING_PLAN_UI_RECOVERABLE_EXCEPTIONS as exc:
                    st.error(f"❌ 提交正式账户重置请求失败：{exc}")

            rid = str(st.session_state.get("trading_account_reset_request_id") or "").strip()
            if rid:
                try:
                    from zservices.jobs.data_update_scheduler.task_request_inbox import (
                        try_read_task_request_receipt,
                    )

                    receipt = try_read_task_request_receipt(request_id=rid)
                except TRADING_PLAN_UI_RECOVERABLE_EXCEPTIONS as exc:
                    receipt = {"status": "error", "error": str(exc)}
                with st.expander("最近一次正式账户重置请求回执", expanded=True):
                    st.write(
                        {
                            "request_id": rid,
                            "receipt_status": receipt.get("status") if isinstance(receipt, dict) else None,
                            "created_task_ids": receipt.get("created_task_ids") if isinstance(receipt, dict) else None,
                            "reasons": receipt.get("reasons") if isinstance(receipt, dict) else None,
                            "resolved": receipt.get("resolved") if isinstance(receipt, dict) else None,
                        }
                    )
                    created_task_ids = (
                        receipt.get("created_task_ids")
                        if isinstance(receipt, dict) and isinstance(receipt.get("created_task_ids"), list)
                        else []
                    )
                    reset_task_id = str(created_task_ids[0] if created_task_ids else "").strip()
                    if reset_task_id:
                        task_history = _load_data_update_task_history(reset_task_id)
                        if isinstance(task_history, dict):
                            st.write(
                                {
                                    "task_id": reset_task_id,
                                    "task_status": task_history.get("status"),
                                    "completed_at": task_history.get("completed_at"),
                                    "error_message": task_history.get("error_message"),
                                }
                            )
                            metadata = task_history.get("metadata") if isinstance(task_history.get("metadata"), dict) else {}
                            reset_meta = metadata.get("trading_account_reset") if isinstance(metadata.get("trading_account_reset"), dict) else {}
                            export_meta = (
                                metadata.get("trading_account_reset_initial_export")
                                if isinstance(metadata.get("trading_account_reset_initial_export"), dict)
                                else {}
                            )
                            if reset_meta:
                                st.json(
                                    {
                                        "archive_root": reset_meta.get("archive_root"),
                                        "epoch_id": reset_meta.get("epoch_id"),
                                        "postcheck": reset_meta.get("postcheck"),
                                        "initial_export": {
                                            "status": export_meta.get("status"),
                                            "plan_dirs": export_meta.get("plan_dirs"),
                                        },
                                    }
                                )
                            if (
                                str(task_history.get("status") or "") == "completed"
                                and str(st.session_state.get("trading_account_reset_done_rerun") or "") != reset_task_id
                            ):
                                st.session_state["trading_account_reset_done_rerun"] = reset_task_id
                                st.rerun()
                        else:
                            st.info("后台任务已创建，但任务历史尚未完成落盘；稍后刷新页面查看。")

            st.markdown("---")
            col_x, col_y, col_d, col_z = st.columns([1, 2, 2, 1])
            with col_x:
                cash_action = st.selectbox("资金动作", options=["deposit", "withdraw"])
            with col_y:
                cash_amount = st.number_input("金额（¥）", min_value=0.0, value=0.0, step=1000.0)
            with col_d:
                event_day = st.date_input(
                    "资金变动日期",
                    value=date.fromisoformat(inferred_as_of_date),
                    help="该日期将影响模拟盘现金，并驱动计划金额；建议选择交易日。",
                )
            with col_z:
                do_cash = st.button("✅ 记录", use_container_width=True)

            if do_cash:
                try:
                    if float(cash_amount) <= 0.0:
                        st.error("金额必须 > 0")
                    else:
                        tz_name = "Asia/Shanghai"
                        try:
                            from config.unified_config_v2 import get_system_config

                            tz_name = str(get_system_config().timezone or tz_name)
                        except (ImportError, RuntimeError, TypeError, ValueError, AttributeError):
                            tz_name = "Asia/Shanghai"

                        # Apply on the selected trading date (00:00 local time).
                        event_time = datetime.combine(event_day, datetime.min.time()).replace(
                            tzinfo=ZoneInfo(tz_name)
                        )
                        try:
                            from zservices.accounting.account_ledger import AccountLedger
                        except ImportError as exc:
                            raise RuntimeError(f"account_ledger_import_error:{exc}") from exc

                        ledger = AccountLedger()
                        ledger.append_event(
                            {
                                "event_id": uuid.uuid4().hex,
                                "event_time": event_time.isoformat(),
                                "type": str(cash_action),
                                "payload": {"amount": float(cash_amount)},
                                "timezone": tz_name,
                            }
                        )
                        st.success("✅ 已追加出入金事件（下次计划生成/模拟盘回放会纳入）")
                except TRADING_PLAN_UI_RECOVERABLE_EXCEPTIONS as exc:
                    st.error(f"❌ 记录失败：{exc}")

        # Return a display-only portfolio dict; production plan sizing uses scheduler/account_config.
        try:
            total_value = float(snap.get("current_portfolio_value") or 0.0)
        except (TypeError, ValueError, OverflowError):
            total_value = 0.0
        try:
            available_cash = float(snap.get("cash") or 0.0)
        except (TypeError, ValueError, OverflowError):
            available_cash = 0.0
        position_value = max(total_value - available_cash, 0.0)
        current_position_ratio = (position_value / total_value) if total_value > 0 else 0.0
        return {
            "total_value": float(total_value),
            "available_cash": float(available_cash),
            "cash": float(available_cash),
            "position_value": float(position_value),
            "current_position_ratio": float(current_position_ratio),
            "_snapshot_status": status,
            "_snapshot_available": bool(status == "ok"),
            "positions": {},
            "source": "ssot(runtime_data/accounting/account_snapshot_last.json)",
        }

    def _render_market_overview_panel(self) -> None:
        """展示当前大盘/市场环境状态（真实数据优先；无数据则空态）。

        说明：
        - 当前实现仅展示"市场环境官"可提供的信息（如环境类型/波动/趋势/置信度/特征）。
        - 板块/热点/主升板块等信息：如系统未接入，则不展示，避免误导。
        """
        st.subheader("📌 大盘状态（市场环境官）")

        st.caption(
            "说明：本区基于本地落盘指数数据（SSOT）推导市场环境标签/趋势/波动；"
            '不展示非事实性的"建议/置信度"。'
        )

        # 若未注入 market_env_judge，则保持空态（不生成"看起来像真的"结果）。

        envs = self._get_market_environment_multi()
        if not envs:
            st.info("当前未接入可用的大盘状态数据源（MarketEnvJudge 不可用或指数数据不可得）。")
            st.caption("如需展示板块/热点/主升板块等，需要先接入可回放的板块识别数据源（本页不会生成模拟数据）。")
            return

        for title, env in envs:
            st.markdown(f"#### {title}")
            col1, col2, col3 = st.columns(3)
            with col1:
                st.metric("环境类型", str(env.get("environment", "未知")))
            with col2:
                st.metric("波动率", str(env.get("volatility", "未知")))
            with col3:
                st.metric("趋势", str(env.get("trend", "未知")))

            features = env.get("features")
            if isinstance(features, dict) and features:
                with st.expander("查看环境特征（原始）", expanded=False):
                    st.json(features)

        # 板块/热点信息：仅在真实字段存在时展示
        sector_keys = [
            "hot_sectors",
            "leading_sectors",
            "ranging_sectors",
            "falling_sectors",
            "sector_states",
        ]
        sector_payload = None
        if isinstance(features, dict):
            for k in sector_keys:
                if k in features:
                    sector_payload = {k: features.get(k)}
                    break
        if sector_payload is not None:
            st.markdown("#### 板块/热点")
            st.json(sector_payload)
        else:
            st.caption("板块/热点信息：当前未接入（不展示）。")

    def _workflow_plan_root(self) -> Path:
        return Path("reports") / "trader_plans"

    def _workflow_history_cutoff_date(self) -> date:
        return datetime.now().date() - timedelta(days=370)

    def _render_today_workflow_plan_status(self, *, today: date | None = None) -> None:
        status = _build_today_workflow_plan_status(plan_root=self._workflow_plan_root(), today=today)
        st.markdown("### 🗂️ 今日计划状态")
        st.caption("业务主读法只保留两层：基础计划(baseline)=前夜计划；最终计划(final)=今日正式计划。")

        col1, col2 = st.columns(2)
        with col1:
            st.metric("基础计划(baseline)", "已生成" if status.get("baseline_exists") else "未生成")
            st.caption(f"生成时间：{status.get('baseline_generated_at') or '未生成'}")
        with col2:
            st.metric("最终计划(final)", "已生成" if status.get("final_exists") else "未生成")
            st.caption(f"生成时间：{status.get('final_generated_at') or '未生成'}")

        if status.get("baseline_exists"):
            st.success(str(status.get("baseline_status_text") or "今日基础计划已生成"))
        else:
            st.error(str(status.get("baseline_status_text") or "今日基础计划未生成"))

        if status.get("final_exists"):
            st.success(str(status.get("final_status_text") or "今日最终计划已生成"))
        else:
            st.error(str(status.get("final_status_text") or "今日最终计划未生成"))

        st.caption(
            "当前正式计划读取结果："
            + str(status.get("current_formal_plan_role_label") or "未知")
            + (
                f"；文件=`{status.get('current_formal_plan_file')}`"
                if str(status.get("current_formal_plan_file") or "").strip()
                else ""
            )
        )
        resolved_plan_dir_path = str(status.get("resolved_plan_dir_path") or "").strip()
        resolved_source_as_of_date = str(status.get("resolved_source_as_of_date") or "").strip()
        if resolved_plan_dir_path:
            st.caption(
                "今日计划来源："
                + (f"快照日 `{resolved_source_as_of_date}`；" if resolved_source_as_of_date else "")
                + f"目录=`{resolved_plan_dir_path}`"
            )
        else:
            st.caption(f"今日目录锚点：`{status.get('today_dir_path') or ''}`")

    def _render_distribution_plan_adjustment_summary(self, *, plan_date: str) -> None:
        st.markdown("### 🔁 盘前修订差异（T轨，只读）")
        payload = _load_distribution_plan_adjustment_snapshot(as_of_date=str(plan_date))
        readout = _build_distribution_plan_adjustment_readout(plan_date=str(plan_date), payload=payload)
        if not bool(readout.get("available")):
            st.info(str(readout.get("status_reason") or "该日期暂无盘前修订留痕。"))
            return
        st.caption("这里只显示当天真正发生过的盘前修订；没有修订留痕，不代表当天计划有问题。")

        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric("修订状态", str(readout.get("status_label") or "未知"))
        with col2:
            st.metric("调整股票数", int(readout.get("adjusted_count") or 0))
        with col3:
            st.metric("新买阻断数", int(readout.get("blocked_count") or 0))
        with col4:
            st.metric("持仓下调数", int(readout.get("reduced_held_count") or 0))

        st.caption(f"生成时间：{readout.get('generated_at') or '生成时间缺失'}")
        st.caption(f"原因摘要：{readout.get('status_reason') or '无'}")
        st.caption(
            "边界："
            + _humanize_distribution_usage_boundary(
                readout.get("usage_boundary") or ("research_only" if bool(readout.get("research_only", True)) else "formal")
            )
            + ("；允许正式生效=是" if bool(readout.get("formal_use_allowed")) else "；允许正式生效=否")
        )
        st.caption(
            "相关计划文件："
            f"基础计划=`{readout.get('baseline_plan_path') or ''}`；"
            f"最终计划=`{readout.get('final_plan_path') or ''}`；"
            f"正式入口文件(default)=`{readout.get('default_plan_file_path') or ''}`；"
            f"修订后正式入口指向=`{readout.get('default_plan_path_after_apply') or ''}`"
        )

        blocked_rows = readout.get("blocked_rows") if isinstance(readout.get("blocked_rows"), list) else []
        reduced_rows = readout.get("reduced_rows") if isinstance(readout.get("reduced_rows"), list) else []
        if blocked_rows:
            st.markdown("#### 被阻断的新买票")
            st.dataframe(blocked_rows, use_container_width=True)
        if reduced_rows:
            st.markdown("#### 被下调的持仓票")
            st.dataframe(reduced_rows, use_container_width=True)
        removed_order_symbols = (
            readout.get("removed_order_symbols")
            if isinstance(readout.get("removed_order_symbols"), list)
            else []
        )
        if removed_order_symbols:
            st.caption("被移除的买入订单：" + ", ".join(str(item) for item in removed_order_symbols))
        snapshot_path = str(readout.get("snapshot_path") or "").strip()
        if snapshot_path:
            st.caption(f"来源：`{snapshot_path}`")

        compare_readout = _build_same_day_workflow_plan_compare_readout(
            plan_root=self._workflow_plan_root(),
            plan_date=str(plan_date),
            adjustment_payload=payload,
        )
        plan_rows = compare_readout.get("plan_rows") if isinstance(compare_readout.get("plan_rows"), list) else []
        diff_rows = compare_readout.get("diff_rows") if isinstance(compare_readout.get("diff_rows"), list) else []
        compare_target_label = str(compare_readout.get("compare_target_label") or "final")
        name_map = _load_stock_name_map_for_ui()
        if plan_rows:
            if compare_target_label == "final":
                st.markdown("#### 同日基础/修订/正式对照")
            else:
                st.markdown("#### 同日基础/正式对照")
                st.caption("该日期未发现最终计划(final)文件，下面的差异改用正式入口文件(default)做兼容对照。")
            st.table(
                [
                    {
                        "计划角色": str(row.get("display_label") or ""),
                        "生成时间": str(row.get("generated_at") or ""),
                        "信号数": int(row.get("signal_count") or 0),
                        "正向信号数": int(row.get("positive_signal_count") or 0),
                        "订单数": int(row.get("order_count") or 0),
                        "计划金额": _format_money_metric(row.get("total_order_value")),
                    }
                    for row in plan_rows
                    if isinstance(row, dict)
                ]
            )
        if diff_rows:
            st.markdown("#### 逐条差异（只读）")
            st.table(
                [
                    {
                        "变化类型": str(row.get("变化类型") or ""),
                        "symbol": str(row.get("symbol") or ""),
                        "名称": _lookup_stock_name_for_ui(row.get("symbol"), name_map),
                        "调整前目标仓位": _format_ratio_metric(row.get("调整前目标仓位")),
                        "调整后目标仓位": _format_ratio_metric(row.get("调整后目标仓位")),
                        "变化幅度": _format_ratio_metric(row.get("变化幅度")),
                        "来源": str(row.get("来源") or ""),
                    }
                    for row in diff_rows
                    if isinstance(row, dict)
                ]
            )

    def _load_workflow_plans_index(self) -> list[dict[str, Any]]:
        """扫描落盘交易计划文件索引（不读取正文）。"""
        root = self._workflow_plan_root()
        if not root.exists() or not root.is_dir():
            return []

        plans: list[dict[str, str]] = []
        cutoff = self._workflow_history_cutoff_date()
        for date_dir in sorted([p for p in root.iterdir() if p.is_dir()]):
            date_str = date_dir.name
            try:
                if date.fromisoformat(date_str) < cutoff:
                    continue
            except ValueError:
                continue
            for f in sorted([x for x in date_dir.iterdir() if x.is_file() and x.suffix.lower() == '.json']):
                desc = _describe_workflow_plan_file(f.name)
                plans.append(
                    {
                        "date": date_str,
                        "file_name": f.name,
                        "path": str(f),
                        "plan_role": str(desc.get("role") or ""),
                        "display_label": str(desc.get("display_label") or f.name),
                        "compat_mode": str(desc.get("compat_mode") or ""),
                        "sort_priority": int(desc.get("sort_priority") if desc.get("sort_priority") is not None else 99),
                    }
                )
        plans.sort(
            key=lambda item: (
                str(item.get("date") or ""),
                int(item.get("sort_priority") if item.get("sort_priority") is not None else 99),
                str(item.get("file_name") or ""),
            )
        )
        return plans

    def _load_workflow_plan(self, meta: dict[str, str]) -> dict[str, Any] | None:
        """读取单个落盘计划文件并返回 full_plan dict。"""
        path = meta.get("path")
        if not path:
            return None

        try:
            import json

            raw = json.loads(Path(path).read_text(encoding="utf-8"))
            return raw if isinstance(raw, dict) else None
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as e:
            logger.error("读取落盘计划失败: %s", e, exc_info=True)
            return None

    def _generate_and_display_plan(self, plan_date: date, portfolio: dict[str, Any]):
        """提交后台任务并展示落盘交易计划（production SSOT）。

        重要变更（Plan B）：
        - 本页不再在 UI 进程内直接调用 generate_trading_plan_for_date 写入 reports/；
        - 改为写入 task_request inbox，由独立 scheduler 容器消费并生成计划，避免双主线/SSOT 污染。

        Args:
            plan_date: UI 展示用日期（当前固定为最新快照 as_of_date）
            portfolio: UI 输入的持仓信息（当前不参与 production 计划生成；避免 UI 临时输入污染 SSOT）
        """
        try:
            from zservices.jobs.data_update_scheduler.task_request_inbox import (
                submit_task_request,
                try_read_task_request_receipt,
            )

            latest_snapshot = _load_latest_stock_selection_snapshot() or {}
            sp = str(latest_snapshot.get("_snapshot_path") or "").strip()
            name = Path(sp).name if sp else ""
            inferred_as_of_date = name[:10] if len(name) >= 10 else plan_date.strftime("%Y-%m-%d")

            payload = {
                "as_of_date_mode": "latest_snapshot",
                # 默认：不覆盖 daily_workflow 当日产物（避免"按钮覆盖"造成评估 window_end 脑裂）。
                "plan_generation": {"mode": "generate_if_missing"},
                "gate_version_id": "gate_v1_preview",
                "prefer_governed_output": False,
                # Ensure per-trader plan artifacts exist for downstream offline-eval/evidence.
                "trader_types": ["stable", "trend", "opportunistic", "explorer"],
            }
            if bool(st.session_state.get("distribution_t_track_adjustment_enabled_ui", False)):
                selected_boundary = (
                    str(st.session_state.get("distribution_t_track_usage_boundary_ui") or "research_only").strip()
                    or "research_only"
                )
                payload["distribution_t_track_adjustment_enabled"] = True
                payload["distribution_t_track_usage_boundary"] = selected_boundary
                payload["distribution_t_track_formal_active_manual_signoff_approved"] = (
                    bool(
                        st.session_state.get(
                            "distribution_t_track_formal_active_manual_signoff_approved_ui",
                            False,
                        )
                    )
                    if selected_boundary == "formal_active"
                    else False
                )
                payload["distribution_t_track_refresh_trading_plan_brief"] = bool(
                    st.session_state.get("distribution_t_track_refresh_trading_plan_brief_ui", False)
                )
                payload["distribution_t_track_refresh_daily_signals"] = bool(
                    st.session_state.get("distribution_t_track_refresh_daily_signals_ui", False)
                )

            with st.spinner("🧾 正在提交后台计划生成请求..."):
                req = submit_task_request(
                    request_type="trader_plan_export",
                    payload=payload,
                    source="ui:trading_plan",
                )

            rid = str(req.get("request_id") or "").strip()
            if rid:
                st.session_state["trader_plan_export_request_id"] = rid

            st.success(f"✅ 已提交后台任务请求（request_id={rid}）")
            st.caption(
                "说明：计划生成由独立 scheduler 容器执行；"
                "如 scheduler 未运行，请先 `docker compose up -d scheduler`。"
            )

            # 1) 展示回执（如已生成）
            receipt = try_read_task_request_receipt(request_id=rid) if rid else None

            st.markdown("---")
            st.subheader("📬 请求回执（SSOT）")
            if receipt is None:
                st.info(
                    "尚未收到回执（可能 scheduler 尚未消费 inbox 或尚未启动）。"
                    "可稍后点击页面刷新。"
                )
            else:
                st.write(
                    {
                        "status": receipt.get("status"),
                        "created_task_ids": receipt.get("created_task_ids"),
                        "reasons": receipt.get("reasons"),
                        "resolved": receipt.get("resolved"),
                    }
                )

            # 2) 尝试读取当前 latest_snapshot 对应日期的落盘计划（若已存在则直接展示）
            out_dir = self._workflow_plan_root() / inferred_as_of_date
            plan_path = _resolve_existing_formal_team_plan_path(out_dir, include_baseline=True) or (
                out_dir / FORMAL_FINAL_PLAN_FILE
            )

            # Fact rewrite risk: make plan_generation.mode explicit (especially force_regenerate).
            resolved = receipt.get('resolved') if isinstance(receipt, dict) else {}
            pg = resolved.get('plan_generation') if isinstance(resolved, dict) else {}
            plan_mode = str((pg or {}).get('mode') or '').strip()
            if plan_mode == 'force_regenerate':
                msg = (
                    "⚠️ 危险：该请求为 force_regenerate，会覆盖已存在的计划文件；"
                    "可能污染 paper trading / 离线评估的历史可比性。"
                )
                st.error(msg)
            elif plan_mode:
                st.caption('计划生成模式: ' + plan_mode)
            raw_plan = _try_read_json_dict(plan_path)
            if raw_plan is None:
                st.info(
                    "尚未发现落盘计划文件（等待后台生成）。"
                    f"期望路径：{plan_path.as_posix()}"
                )
                return

            view_plan = _build_view_plan_from_raw_plan(
                as_of_date=inferred_as_of_date,
                raw_plan=raw_plan,
                plan_path=str(plan_path.as_posix()),
            )

            st.session_state.current_plan = view_plan

            st.success(f"✅ 已读取落盘计划({plan_path.name})")
            st.caption(
                "说明：本页仅展示 production 落盘计划；"
                "计划文件由 scheduler 生成并写入 reports/trader_plans。"
            )
            st.markdown("---")
            self._render_plan(view_plan)

        except Exception as e:
            logger.error("提交/读取交易计划时发生错误: %s", e, exc_info=True)
            st.error(f"❌ 操作失败: {str(e)}\n\n请查看日志获取详细信息。")

    def _check_services_availability(self) -> bool:
        """检查核心服务模块是否可被解析。

        Returns:
            True表示 scheduler 侧 canonical 模块可被导入系统解析。
        """
        if importlib.util.find_spec("zservices.trading.trading_plan_generation_service") is None:
            logger.warning("TradingPlanGenerationService module 不可用")
            return False
        return True

    def _get_market_environment_for_symbol(self, symbol: str) -> dict[str, Any]:
        """基于本地指数数据（SSOT）推导市场环境（facts-only）。

        注意：
        - 本函数用于"页面展示"辅助信息，不应触发任何隐式下载。
        - MarketEnvJudgeService 需要 trade_date/close 等字段；UnifiedDataManager 的指数数据使用 date 列，
          需在 UI 层做一次轻量转换，否则会触发"默认输出=neutral"路径，导致"看起来总是中性"。
        """
        if self._market_env_judge is None:
            return {}

        try:
            from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
        except (ImportError, RuntimeError, AttributeError):
            return {}

        try:
            udm = get_local_unified_data_manager()
            end = datetime.now().strftime("%Y-%m-%d")
            start = (datetime.now() - timedelta(days=60)).strftime("%Y-%m-%d")
            index_data = udm.load_index_data(symbol=symbol, start_date=start, end_date=end)
        except (OSError, RuntimeError, TypeError, ValueError, AttributeError):
            index_data = None

        if index_data is None or getattr(index_data, "empty", False):
            return {}

        try:
            df = index_data.copy()
            if "trade_date" not in df.columns and "date" in df.columns:
                df["trade_date"] = pd.to_datetime(df["date"]).dt.strftime("%Y%m%d")

            # 以数据本身的最新日期作为"as_of"（避免用 datetime.now() 造成口径漂移）
            ts = datetime.now()
            if "date" in df.columns and not df["date"].isna().all():
                try:
                    mx = pd.to_datetime(df["date"]).max()
                    ts = mx.to_pydatetime() if hasattr(mx, "to_pydatetime") else ts
                except (TypeError, ValueError, AttributeError):
                    ts = datetime.now()

            # 支持两类实现（兼容 judge_market_state / identify_market_environment）：
            # - canonical: zservices.market_env.market_env_judge_service.MarketEnvJudgeService
            if hasattr(self._market_env_judge, "judge_market_state"):
                score = self._market_env_judge.judge_market_state(  # type: ignore[attr-defined]
                    index_data=df,
                    macro_data=None,
                    timestamp=ts,
                )
                market_env = getattr(score, "environment", None)
            else:
                market_env = self._market_env_judge.identify_market_environment(  # type: ignore[attr-defined]
                    df,
                    window=20,
                )

            features = self._market_env_judge.get_environment_features(  # type: ignore[attr-defined]
                df,
                window=20,
            )

            raw = getattr(market_env, "value", market_env)
            key = str(raw).lower() if raw is not None else "unknown"

            # Normalize different enum vocabularies (share.types vs zcore.domain).
            if key in {"sideways_market", "range_bound", "calm_sideways", "volatile_sideways"}:
                key = "sideways"
            if key == "high_volatility":
                key = "high_vol"
            if key == "low_volatility":
                key = "low_vol"

            env_map = {
                "bull_market": ("牛市", "持续上涨"),
                "bear_market": ("熊市", "持续下跌"),
                "trend_up": ("上升趋势", "趋势向上"),
                "trend_down": ("下降趋势", "趋势向下"),
                "sideways": ("震荡市", "横盘整理"),
                "high_vol": ("高波动", "价格剧烈波动"),
                "low_vol": ("低波动", "价格相对稳定"),
                # neutral 是合法市场状态：表示"无明显趋势/震荡"，不是"缺数据"。
                "neutral": ("震荡（无明显趋势）", "无明显趋势"),
            }
            env_label, trend = env_map.get(key, ("未知", "无法判断"))

            volatility = float((features or {}).get("volatility") or 0.0)
            if volatility > 0.02:
                vol_label = "高"
            elif volatility > 0.01:
                vol_label = "中等"
            else:
                vol_label = "低"

            return {
                "environment": env_label,
                "volatility": vol_label,
                "trend": trend,
                "features": features,
                "facts_only": True,
                "inputs": {"symbol": symbol, "window_days": 60, "judge_window": 20},
            }
        except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
            return {}

    def _get_market_environment_multi(self) -> list[tuple[str, dict[str, Any]]]:
        envs: list[tuple[str, dict[str, Any]]] = []
        e1 = self._get_market_environment_for_symbol("000001.SH")
        if e1:
            envs.append(("上证综指（000001.SH）", e1))
        e2 = self._get_market_environment_for_symbol("000300.SH")
        if e2:
            envs.append(("沪深300（000300.SH）", e2))
        return envs

    def _render_action_recommendations_section(self, full_plan: dict[str, Any]) -> bool:
        """把最关键的买卖建议放在前面，降低页面阅读负担。"""
        st.markdown("### 📋 今日建议动作")
        st.caption('先看这块：这里直接回答"今天计划买什么、卖什么、当前持仓如何处理"。')

        trading_plan = full_plan.get("trading_plan", {})
        orders = trading_plan.get("orders", [])

        if not orders:
            status = trading_plan.get("status", "unknown")
            if status == "no_signals":
                st.warning("⚠️ 当前没有新的交易信号，建议继续观察。")
            elif status == "risk_blocked":
                st.error(f"🚫 风险阻止: {trading_plan.get('reason', '未知原因')}")
            elif status == "error":
                st.error(f"❌ 生成失败: {trading_plan.get('error', '未知错误')}")
            else:
                st.info("📭 暂无操作建议")
            return False

        orders_by_action = self._group_orders_by_action(orders)
        total_orders = len(orders)
        total_value = trading_plan.get("total_value", 0)

        col1, col2 = st.columns(2)
        with col1:
            st.metric("操作数量", f"{total_orders}只")
        with col2:
            st.metric("涉及金额", f"¥{total_value:,.2f}")

        self._render_orders_by_action(orders_by_action)
        return True

    def _render_current_holdings_vs_plan_section(self, full_plan: dict[str, Any]) -> None:
        holdings = _load_current_holdings_readout()
        plan_rows = _build_final_plan_summary_rows(full_plan)
        holdings_rows = holdings.get("rows") if isinstance(holdings.get("rows"), list) else []
        holdings_count = int(holdings.get("row_count") or len(holdings_rows) or 0)
        plan_date_label = _format_cn_date_label(full_plan.get("display_date") or full_plan.get("date"))
        st.markdown("### 🧩 当前持仓")

        left, right = st.columns(2)
        with left:
            st.markdown(f"#### 当前持仓-{holdings_count}只")
            if holdings.get("status") != "ok":
                st.warning(
                    f"当前持仓快照不可用：状态={_humanize_common_status(holdings.get('status') or 'missing')}"
                )
            elif holdings_rows:
                st.dataframe(
                    [
                        {
                            "股票": (
                                (str(row.get("name") or "").strip() + " ")
                                if str(row.get("name") or "").strip()
                                else ""
                            ) + str(row.get("symbol") or ""),
                            "持股(股)": int(float(row.get("shares") or 0.0)),
                            "可卖(股)": int(float(row.get("sellable_shares") or 0.0)),
                            "席位": _humanize_trader_label(row.get("owner_trader") or "-"),
                            "成本": _format_money_metric(row.get("avg_cost")),
                        }
                        for row in holdings_rows
                        if isinstance(row, dict)
                    ],
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.info("当前没有持仓。")
            st.caption(f"来源：`{holdings.get('source_path') or ''}`")

        with right:
            st.markdown(f"#### 今日最终计划 {plan_date_label}")
            if plan_rows:
                st.dataframe(
                    [
                        {
                            "动作": str(row.get("action") or "待定"),
                            "股票": (
                                (str(row.get("name") or "").strip() + " ")
                                if str(row.get("name") or "").strip()
                                else ""
                            ) + str(row.get("symbol") or ""),
                            "股数": int(float(row.get("quantity") or 0.0)) if row.get("quantity") not in {None, ""} else 0,
                            "计划金额": _format_money_metric(row.get("value")),
                            "目标仓位": _format_ratio_metric(row.get("target_position")),
                            "席位": _humanize_trader_label(row.get("owner_trader") or "-"),
                        }
                        for row in plan_rows
                        if isinstance(row, dict)
                    ],
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.info("今天最终计划没有生成新的持仓动作。")

    def _render_funding_status_section(self, full_plan: dict[str, Any]) -> None:
        title_col, note_col = st.columns(2)
        with title_col:
            st.markdown("### 💰 资金状况")
        with note_col:
            st.markdown(
                "<div style='font-size:0.85rem;color:#6b7280;padding-top:0.55rem;'>"
                "左边是 4 个 Trader 的原始计划意图，只做对照；右边是当前正式系统实际采用的账户资金与计划。"
                "</div>",
                unsafe_allow_html=True,
            )
        portfolio = full_plan.get("portfolio", {})
        portfolio_snapshot_available = bool(portfolio.get("_snapshot_available"))
        compare_view = _build_trader_raw_plan_compare_view(full_plan)

        if isinstance(compare_view, dict) and compare_view.get("available"):
            raw_layer = compare_view.get("raw_layer") if isinstance(compare_view.get("raw_layer"), dict) else {}
            formal_layer = compare_view.get("formal_layer") if isinstance(compare_view.get("formal_layer"), dict) else {}
            name_map = _load_stock_name_map_for_ui()
            left, right = st.columns(2)

            with left:
                st.markdown("#### 原始意图层")
                c1, c2, c3 = st.columns(3)
                with c1:
                    st.metric("对照基准总资产", _format_money_metric(raw_layer.get("total_value")))
                with c2:
                    st.metric("当前现金余额", _format_money_metric(raw_layer.get("available_cash")))
                with c3:
                    st.metric("持仓市值", _format_money_metric(raw_layer.get("position_value")))
                raw_ratio = float(raw_layer.get("position_ratio") or 0.0)
                st.progress(raw_ratio, text=f"原始计划仓位: {raw_ratio:.1%}")
                c4, c5, c6 = st.columns(3)
                with c4:
                    st.metric("计划股票数", str(raw_layer.get("signal_count") or 0))
                with c5:
                    st.metric("计划金额", _format_money_metric(raw_layer.get("total_order_value")))
                with c6:
                    st.metric("对照账户模式", _humanize_raw_layer_account_mode(raw_layer.get("account_mode")))
                scope_note = str(raw_layer.get("scope_note") or "").strip()
                if scope_note:
                    st.caption(scope_note)
                st.caption("这里只是同一账户基准下的原始意图对照，不是另一套真实账户；因此总资产口径与右侧一致，区别在于现金分配、持仓市值和最终是否被采纳。")
                per_trader_rows = raw_layer.get("per_trader_rows") if isinstance(raw_layer.get("per_trader_rows"), list) else []
                if per_trader_rows:
                    st.table(
                        [
                            {
                                "席位": str(row.get("trader") or ""),
                                "计划总仓位": _format_ratio_metric(row.get("raw_target_gross")),
                                "股票数": int(row.get("raw_symbol_count") or 0),
                            }
                            for row in per_trader_rows
                            if isinstance(row, dict)
                        ]
                    )

            with right:
                st.markdown("#### 正式采用层")
                f1, f2, f3 = st.columns(3)
                with f1:
                    st.metric("账户总资产", _format_money_metric(formal_layer.get("total_value")) if portfolio_snapshot_available else "-")
                with f2:
                    st.metric("当前现金余额", _format_money_metric(formal_layer.get("available_cash")) if portfolio_snapshot_available else "-")
                with f3:
                    st.metric("持仓市值", _format_money_metric(formal_layer.get("position_value")) if portfolio_snapshot_available else "-")
                formal_ratio = float(formal_layer.get("position_ratio") or 0.0)
                if portfolio_snapshot_available:
                    st.progress(formal_ratio, text=f"最终计划仓位: {formal_ratio:.1%}")
                else:
                    st.warning("正式系统层账户快照缺失，当前只显示计划层事实。")
                f4, f5, f6 = st.columns(3)
                with f4:
                    st.metric("计划股票数", str(formal_layer.get("signal_count") or 0))
                with f5:
                    st.metric("计划动作数", str(formal_layer.get("order_count") or 0))
                with f6:
                    st.metric("计划金额", _format_money_metric(formal_layer.get("total_order_value")))
                formal_scope_note = str(formal_layer.get("scope_note") or "").strip()
                if formal_scope_note:
                    st.caption(formal_scope_note)

            raw_rows = raw_layer.get("rows") if isinstance(raw_layer.get("rows"), list) else []
            ordered_raw_rows = sorted(
                [row for row in raw_rows if isinstance(row, dict)],
                key=lambda row: (
                    str(row.get("owner_trader") or ""),
                    str(row.get("source_traders") or ""),
                    str(row.get("symbol") or ""),
                ),
            )
            if ordered_raw_rows:
                st.markdown("#### 原始计划明细")
                st.table(
                    [
                        {
                            "股票": (
                                (str(_lookup_stock_name_for_ui(row.get("symbol"), name_map) or "").strip() + " ")
                                if str(_lookup_stock_name_for_ui(row.get("symbol"), name_map) or "").strip()
                                else ""
                            ) + str(row.get("symbol") or ""),
                            "归属席位": str(row.get("owner_trader_human") or row.get("owner_trader") or ""),
                            "信号来源席位": str(
                                row.get("source_traders_human") or row.get("source_traders") or ""
                            ),
                            "采纳情况": _humanize_plan_adoption_status(
                                raw_target=row.get("raw_target_position"),
                                formal_target=row.get("formal_target_position"),
                            ),
                            "原始计划仓位": _format_ratio_metric(row.get("raw_target_position")),
                            "最终采用仓位": _format_ratio_metric(row.get("formal_target_position")),
                            "计划金额": _format_money_metric(row.get("implied_value")),
                            "调整原因": str(
                                row.get("override_reason_human") or row.get("override_reason") or ""
                            ),
                        }
                        for row in ordered_raw_rows
                    ]
                )
            return

        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("总资产", _format_money_metric(portfolio.get("total_value")) if portfolio_snapshot_available else "-")
        with col2:
            st.metric(
                "当前现金余额",
                _format_money_metric(portfolio.get("available_cash")) if portfolio_snapshot_available else "-",
            )
        with col3:
            st.metric(
                "持仓市值",
                _format_money_metric(portfolio.get("position_value")) if portfolio_snapshot_available else "-",
            )

        current_ratio = portfolio.get("current_position_ratio", 0)
        if portfolio_snapshot_available:
            st.progress(current_ratio, text=f"当前仓位: {current_ratio:.1%}")
        else:
            st.warning("当前仓位暂缺。账户快照缺失或状态异常，不能把缺快照误读成空仓或零资金。")

    def _render_plan(self, full_plan: dict[str, Any]):
        """渲染完整的交易计划

        Args:
            full_plan: 包含完整信息的计划字典
        """
        st.subheader("📊 交易计划详情")

        # 基本信息
        plan_date_label = str(full_plan.get("display_date") or full_plan["date"])
        generated_at_label = str(full_plan.get("generated_at") or "生成时间缺失")
        source_as_of_date = str(full_plan.get("source_as_of_date") or "").strip()
        summary_line = f"计划日：{plan_date_label}｜生成时间：{generated_at_label}"
        if source_as_of_date:
            summary_line += f"｜数据快照日：{source_as_of_date}"
        st.caption(summary_line)

        self._render_current_holdings_vs_plan_section(full_plan)
        st.markdown("---")
        market_breadth_crosscheck = _load_market_breadth_crosscheck_for_display()
        stable_env_shadow = _load_stable_env_shadow_summary_for_display()
        sector_env_validation = _load_sector_env_validation_for_display()
        self._render_opening_overview(
            full_plan=full_plan,
            market_breadth_crosscheck=market_breadth_crosscheck,
            stable_env_shadow=stable_env_shadow,
            sector_env_validation=sector_env_validation,
        )
        self._render_distribution_plan_adjustment_summary(plan_date=str(full_plan.get("date") or ""))

        self._render_pending_research_sections(full_plan=full_plan, stable_env_shadow=stable_env_shadow)

        st.markdown("---")

        # Evidence/diagnostics: keep the old overview, and add a dedicated position-sizing explanation sheet.
        self._render_plan_detail_sections(full_plan)

    def _render_opening_overview(
        self,
        *,
        full_plan: dict[str, Any],
        market_breadth_crosscheck: dict[str, Any] | None = None,
        stable_env_shadow: dict[str, Any] | None = None,
        sector_env_validation: dict[str, Any] | None = None,
    ) -> None:
        """默认展示开盘前最关键的环境、板块和仓位事实。"""
        readout = _build_opening_overview_readout(
            full_plan=full_plan,
            market_breadth_crosscheck=market_breadth_crosscheck,
            stable_env_shadow=stable_env_shadow,
            sector_env_validation=sector_env_validation,
        )
        market = readout.get("market") if isinstance(readout.get("market"), dict) else {}
        budget = readout.get("budget") if isinstance(readout.get("budget"), dict) else {}
        trader_rows = readout.get("trader_rows") if isinstance(readout.get("trader_rows"), list) else []

        st.markdown("### 🧭 开盘前总览")
        st.info("先看这块：快速判断今天市场强弱、板块共振、整体还能用多少仓位，以及各 Trader 席位是否受限。")

        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.metric(
                "市场环境",
                _humanize_market_environment_label(market.get("environment"), status=market.get("status")),
            )
        with c2:
            st.metric("趋势/波动", f"{market.get('trend') or '未知'} / {market.get('volatility') or '未知'}")
        with c3:
            st.metric("广度信号", _humanize_breadth_signal(market.get("breadth_signal")))
        with c4:
            st.metric("板块共振", _humanize_sector_resonance(market.get("sector_resonance")))

        st.write(
            "市场方向（指数/行业/个股）="
            + str(market.get("directions") or "-/-/-")
            + "；个股上涨占比="
            + str(market.get("breadth") or "-")
        )
        market_status = str(market.get("status") or "").strip().lower()
        market_reason = str(market.get("reason") or "").strip()
        if market_status and market_status != "success":
            st.warning(
                f"市场环境主证据不可用：状态={_humanize_common_status(market_status)}"
                + (f"；原因={market_reason}" if market_reason else "")
                + "。这不是震荡/中性，而是缺证据或失败。"
            )

        b1, b2, b3 = st.columns(3)
        with b1:
            st.metric("计划目标仓位", str(budget.get("target_gross_exposure") or "-"))
        with b2:
            st.metric("计划预算后仓位", str(budget.get("total_exposure_after") or "-"))
        with b3:
            st.metric("未分配仓位", str(budget.get("remaining_unallocated") or "-"))
        st.caption(
            '说明：这里的仓位是"今天计划想把组合调到多少"，不是"当前已经持有多少"。'
            '当前真实持仓请看上面的"当前持仓"区块。'
        )

        if trader_rows:
            st.markdown("**Trader 今日可用席位**")
            st.table(trader_rows)
        else:
            st.info("当前计划未提供 Trader 席位快照；请展开下方证据区查看 team_seat_budget / seat_state_snapshot 是否缺失。")

    def _render_experience_readout(self, full_plan: dict[str, Any]) -> None:
        """渲染长期记忆提醒与滚动质量摘要（只读）。"""
        warnings = (
            full_plan.get("active_experience_warnings")
            if isinstance(full_plan.get("active_experience_warnings"), list)
            else []
        )
        strategy_quality = (
            full_plan.get("strategy_quality")
            if isinstance(full_plan.get("strategy_quality"), dict)
            else {}
        )
        if not warnings and not strategy_quality:
            return
        summary = (
            strategy_quality.get("summary")
            if isinstance(strategy_quality.get("summary"), dict)
            else {}
        )

        st.markdown("#### 🧠 长期记忆与复盘提醒")
        st.caption("说明：这里只读展示 `review_memory / strategy_quality` 的长期记忆结果，不会自动改今日交易计划。")
        display = _build_trading_plan_experience_display(full_plan)
        if summary:
            c1, c2, c3 = st.columns(3)
            with c1:
                st.metric("样本案卷数", int(summary.get("case_count") or 0))
            with c2:
                st.metric("高频问题类型", int(summary.get("issue_type_count") or 0))
            with c3:
                st.metric(
                    "当前首要修复点",
                    _display_text_or_dash(
                        summary.get("primary_focus_summary") or summary.get("primary_focus_code")
                    ),
                )
        if str(display.get("lane_priority_line") or "").strip():
            st.write(str(display.get("lane_priority_line") or ""))
        if str(display.get("primary_focus_line") or "").strip():
            st.write(str(display.get("primary_focus_line") or ""))
        if str(display.get("warning_header") or "").strip():
            st.write(str(display.get("warning_header") or ""))
            for line in display.get("warning_lines") or []:
                st.write(str(line))
        if str(display.get("source_caption") or "").strip():
            st.caption(str(display.get("source_caption") or ""))

    def _render_pending_research_sections(
        self,
        *,
        full_plan: dict[str, Any],
        stable_env_shadow: dict[str, Any] | None = None,
    ) -> None:
        has_experience = bool(full_plan.get("active_experience_warnings")) or bool(full_plan.get("strategy_quality"))
        has_shadow = isinstance(stable_env_shadow, dict) and bool(stable_env_shadow)
        if not has_experience and not has_shadow:
            return

        with st.expander("复盘与影子提示（只读）", expanded=False):
            st.caption("这里只保留长期记忆与影子提示；RL 研究/治理读板已迁往 `RL研究专项`。")
            if has_shadow:
                shadow = stable_env_shadow if isinstance(stable_env_shadow, dict) else {}
                st.markdown("#### S3 稳定环境影子摘要（只读）")
                s1, s2, s3 = st.columns(3)
                sector_resonance = (
                    shadow.get("sector_resonance")
                    if isinstance(shadow.get("sector_resonance"), dict)
                    else {}
                )
                with s1:
                    st.metric("影子结论", _display_text_or_dash(shadow.get("stable_env_shadow_hint")))
                with s2:
                    st.metric("板块共振连续分", _display_text_or_dash(sector_resonance.get("sector_heat_resonance_score")))
                with s3:
                    st.metric("不改变交易行为", _humanize_yes_no(shadow.get("no_behavior_change", True)))
                st.write("S3 只给人工复盘看，不改变订单、仓位、权重、选股器(selector)或 RL 输入。")
                st.caption(_format_readonly_source_caption(shadow, label="S3"))
            if has_experience:
                self._render_experience_readout(full_plan)

    def _render_plan_detail_sections(self, full_plan: dict[str, Any]) -> None:
        """默认先展示最常看的仓位原因，证据与诊断折叠按需展开。"""
        self._render_position_sizing_reason_sheet(full_plan)
        with st.expander("📚 只读证据与诊断", expanded=False):
            st.caption("这里只保留与当天计划直接相关的只读证据；RL 研究/治理读板已迁往 `RL研究专项`。")
            self._render_plan_evidence(full_plan)

    @staticmethod
    def _plan_section_key_suffix(full_plan: dict[str, Any]) -> str:
        source = full_plan.get("_source") if isinstance(full_plan.get("_source"), dict) else {}
        raw = "|".join(
            [
                str(full_plan.get("date") or ""),
                str(full_plan.get("generated_at") or ""),
                str(source.get("plan_path") or ""),
                str(source.get("source_kind") or ""),
            ]
        )
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]

    def _render_plan_evidence(self, full_plan: dict[str, Any]) -> None:
        """渲染证据字段(只读展示, 不参与交易语义生成)。

        目标：默认展示'人类可读摘要'，原始 JSON 仅在需要时展开查看，避免用户感知为'代码'。

        说明：实现已下沉到 trading_plan_page_modules/，此处保留稳定入口。
        """

        from zui.pages.trading_plan_page_modules.trading_plan_page_evidence_renderers import (
            render_plan_evidence as _impl,
        )

        return _impl(full_plan=full_plan, expected_trader_types=_EXPECTED_TRADER_TYPES)

    def _render_position_sizing_reason_sheet(self, full_plan: dict[str, Any]) -> None:
        from zui.pages.trading_plan_page_modules.trading_plan_page_evidence_renderers import (
            render_position_sizing_reason_sheet as _impl,
        )

        return _impl(full_plan=full_plan)

    def _group_orders_by_action(
        self, orders: list[dict[str, Any]]
    ) -> dict[str, list[dict[str, Any]]]:
        """按操作类型分组订单

        Args:
            orders: 订单列表

        Returns:
            按操作类型分组的订单字典
        """
        grouped: dict[str, list[dict[str, Any]]] = {
            "CLEAR": [],
            "REDUCE": [],
            "ADD": [],
            "NEW": [],
            "HOLD": [],
            "SWAP": [],
            "WATCH": [],
        }

        for order in orders:
            action_type = order.get("action_type")

            if isinstance(action_type, TradingActionType):
                action_key = action_type.name
            else:
                # 兼容字符串格式
                action_key = str(order.get("action", "HOLD")).upper()
                alias_map = {
                    "BUY": "NEW",
                    "SELL": "CLEAR",
                }
                action_key = alias_map.get(action_key, action_key)

            if action_key in grouped:
                grouped[action_key].append(order)
            else:
                # 未知操作类型,归入HOLD
                grouped["HOLD"].append(order)

        return grouped

    def _render_orders_by_action(self, orders_by_action: dict[str, list]):
        """渲染按操作类型分组的订单

        Args:
            orders_by_action: 按操作类型分组的订单
        """
        # 定义渲染顺序和样式
        action_config = {
            "CLEAR": {"title": "🔴 清仓", "color": "red", "icon": "⛔"},
            "REDUCE": {"title": "🟠 减仓", "color": "orange", "icon": "⬇️"},
            "ADD": {"title": "🟢 增仓", "color": "green", "icon": "⬆️"},
            "NEW": {"title": "🟢 新建仓", "color": "green", "icon": "🆕"},
            "SWAP": {"title": "🔵 换仓", "color": "blue", "icon": "🔄"},
            "HOLD": {"title": "⚪ 持有", "color": "gray", "icon": "➖"},
        }

        name_map = _load_stock_name_map_for_ui()

        for action_type, config in action_config.items():
            orders = orders_by_action.get(action_type, [])

            if not orders:
                continue

            st.markdown(f"#### {config['title']} ({len(orders)}只)")

            for order in orders:
                self._render_order_card(order, config, name_map=name_map)

            st.markdown("")  # 空行分隔

    def _render_order_card(
        self,
        order: dict[str, Any],
        config: dict[str, str],
        *,
        name_map: dict[str, str] | None = None,
    ):
        """渲染单个订单卡片

        Args:
            order: 订单信息
            config: 显示配置
        """
        symbol = order.get("symbol", "未知")
        stock_name = _lookup_stock_name_for_ui(symbol, name_map)
        symbol_display = f"{symbol} {stock_name}" if stock_name else str(symbol)
        description = order.get("description", "无描述")

        # 如果没有description,生成简单描述
        if not description or description == "无描述":
            action_type = order.get("action_type")
            if isinstance(action_type, TradingActionType):
                description = f"{symbol_display}: {action_type.get_description()}"
            else:
                description = f"{symbol_display}: {order.get('action', 'unknown')}"
        elif stock_name and str(symbol) in str(description) and stock_name not in str(description):
            description = str(description).replace(str(symbol), symbol_display, 1)

        # 卡片容器
        with st.container():
            col1, col2 = st.columns([3, 1])

            with col1:
                st.markdown(f"**{config['icon']} {description}**")

            with col2:
                value = order.get("value", 0)
                st.markdown(f"`¥{value:,.0f}`")
                ex = order.get("executable")
                if isinstance(ex, dict) and ex.get("status") == "success":
                    try:
                        qty = int(ex.get("quantity") or 0)
                    except (TypeError, ValueError, OverflowError):
                        qty = 0
                    if qty > 0:
                        st.caption(f"{qty}股")

        # 详细信息(可展开)
        with st.expander("查看详情", expanded=False):
                col1, col2 = st.columns(2)

                with col1:
                    st.markdown("**基本信息**")
                    st.text(f"股票代码: {symbol}")
                    if stock_name:
                        st.text(f"股票名称: {stock_name}")
                    st.text(f"当前仓位: {order.get('current_position', 0):.1%}")
                    st.text(f"订单目标仓位: {order.get('target_position', 0):.1%}")
                    st.text(f"订单仓位变化: {order.get('position_change', 0):.1%}")

                with col2:
                    st.markdown("**风控信息**")
                    st.text(f"止损: {order.get('stop_loss', '待定')}")
                    st.text(f"止盈: {order.get('target_profit', '待定')}")
                    st.text(f"持仓周期: {order.get('holding_period', '待定')}")

                if "reason" in order and order["reason"]:
                    st.markdown("**操作理由**")
                    st.info(order["reason"])

                # 技术指标
                st.markdown("**技术指标**")
                col1, col2, col3 = st.columns(3)
                with col1:
                    st.text(f"信号强度: {order.get('signal_strength', 0):.2f}")
                with col2:
                    st.text(f"优先级: {order.get('priority', 0):.2f}")
                with col3:
                    st.text(f"交易成本: ¥{order.get('transaction_cost', 0):.2f}")

        st.markdown("---")

    def _render_export_options(self, full_plan: dict[str, Any]):
        """渲染导出选项

        Args:
            full_plan: 完整计划
        """
        from zui.pages.trading_plan_page_modules.trading_plan_page_exporters import (
            render_export_options as _impl,
        )

        return _impl(full_plan=full_plan)

    def _export_as_text(self, full_plan: dict[str, Any]) -> str:
        """导出为文本格式

        Args:
            full_plan: 完整计划

        Returns:
            文本格式的计划内容
        """
        from zui.pages.trading_plan_page_modules.trading_plan_page_exporters import (
            export_trading_plan_as_text as _impl,
        )

        return _impl(full_plan)

    def _export_as_csv(self, full_plan: dict[str, Any]) -> str:
        """导出为CSV格式

        Args:
            full_plan: 完整计划

        Returns:
            CSV格式的计划内容
        """
        from zui.pages.trading_plan_page_modules.trading_plan_page_exporters import (
            export_trading_plan_as_csv as _impl,
        )

        return _impl(full_plan)

    def _render_history_tab(self) -> None:
        """渲染历史计划 tab，只保留正式每日工作流落盘历史。"""
        st.markdown("### 📚 历史交易计划")
        st.caption("这里仅保留正式每日工作流落盘历史；本页会话内临时手动历史已退役，避免和正式口径混淆。")
        self._render_workflow_history_section()

    def _render_workflow_history_section(self) -> None:
        st.caption(
            "数据来源：reports/trader_plans/YYYY-MM-DD/*.json（每日工作流落盘，近1年）；"
            "业务主口径只看 baseline / final，default 只作为正式入口展示。"
        )
        today_status = _build_today_workflow_plan_status(
            plan_root=self._workflow_plan_root(),
            today=datetime.now().date(),
        )
        if not bool(today_status.get("current_formal_exists")):
            st.error(
                "今日正式计划缺失。以下内容仅为历史计划，不可当作今日交易依据。"
            )
        plans = self._load_workflow_plans_index()
        if not plans:
            st.info("暂无落盘交易计划文件。")
            return

        available_dates = sorted({p["date"] for p in plans if p.get("date")})
        preferred_date = st.session_state.get("workflow_plan_selected_date")
        if isinstance(preferred_date, str) and preferred_date in available_dates:
            date_index = available_dates.index(preferred_date)
        else:
            date_index = len(available_dates) - 1
        selector_left, selector_right = st.columns(2)
        with selector_left:
            selected_date = st.selectbox(
                "选择日期（落盘）",
                options=available_dates,
                index=date_index,
                key="workflow_plan_selected_date",
            )
        date_plans = [p for p in plans if p.get("date") == selected_date]
        if not date_plans:
            st.info("该日期下没有落盘计划文件。")
            return

        file_options = [p.get("file_name", "") for p in date_plans]
        display_by_file = {
            str(p.get("file_name") or ""): str(p.get("display_label") or p.get("file_name") or "")
            for p in date_plans
        }
        preferred_file = st.session_state.get("workflow_plan_selected_file")
        if isinstance(preferred_file, str) and preferred_file in file_options:
            file_index = file_options.index(preferred_file)
        else:
            file_index = 0
        with selector_right:
            file_choice = st.selectbox(
                "选择计划文件",
                options=file_options,
                index=file_index,
                format_func=lambda value: display_by_file.get(str(value), str(value)),
                key="workflow_plan_selected_file",
            )
        selected = next((p for p in date_plans if p.get("file_name") == file_choice), None)
        if selected is None:
            st.error("选择的计划文件不存在（索引异常）。")
            return

        full_plan = self._load_workflow_plan(selected)
        if not full_plan:
            st.error("计划文件读取失败或内容为空。")
            return

        with st.expander("查看计划详情", expanded=True):
            view_plan = _build_view_plan_from_raw_plan(
                as_of_date=str(selected_date),
                raw_plan=full_plan,
                plan_path=str(selected.get("path") or ""),
            )
            self._render_plan(view_plan)

    def _render_trade_gate_pre_execution_summary(self) -> None:
        """Render latest TradeGate pre-execution snapshot (facts-only)."""
        snapshot = _load_trade_gate_pre_execution_snapshot()
        st.subheader("执行前门禁快照（TradeGate）")
        st.caption("这里先看今天计划在执行前有没有被门禁挡住，以及挡住的直接原因是什么。")
        st.caption("数据来源：runtime_data/trade_gate_pre_execution.json（只读事实）。")

        if snapshot is None:
            st.info(
                "暂无门禁快照（尚未落盘）。它会由 daily_workflow -> TRADER_PLAN_EXPORT 生成并写入。"
            )
            return

        decision_raw = snapshot.get("trade_gate_pre_execution")
        decision: dict[str, Any] = decision_raw if isinstance(decision_raw, dict) else {}

        as_of_date = snapshot.get("as_of_date")
        workflow_id = snapshot.get("workflow_id")
        snapshot_path = snapshot.get("_snapshot_path")

        gate_version_id = decision.get("gate_version_id")
        trade_enabled = decision.get("trade_enabled")
        decision_code = decision.get("decision")
        reason = decision.get("reason")

        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.metric("计划日", str(as_of_date) if as_of_date else "-")
        with c2:
            st.metric("门禁版本", str(gate_version_id) if gate_version_id else "-")
        with c3:
            st.metric("门禁决策", _humanize_trade_gate_decision(decision_code))
        with c4:
            st.metric(
                "是否允许交易",
                _humanize_yes_no(trade_enabled),
            )

        if workflow_id:
            st.caption(f"工作流 ID：{workflow_id}")
        if snapshot_path:
            st.caption(f"来源文件：{snapshot_path}")
        if reason:
            st.write(f"阻断或放行原因：{reason}")

        evidence_raw = decision.get("evidence")
        evidence: dict[str, Any] = evidence_raw if isinstance(evidence_raw, dict) else {}
        rec_raw = evidence.get("recommendation")
        rec: dict[str, Any] = rec_raw if isinstance(rec_raw, dict) else {}
        if rec:
            st.markdown("**建议摘要（只作证据展示，不直接绑定执行）**")
            st.json(rec)

        with st.expander("原始快照（只读 JSON）", expanded=False):
            st.json(snapshot)

    def _render_latest_stock_selection_summary(self) -> None:
        """展示"最近一次每日工作流选股落盘摘要"（只读，不触发计算）。"""
        snapshot = _load_latest_stock_selection_snapshot()
        st.subheader("🎯 每日工作流选股落盘摘要（最近一次）")
        st.caption("这里先看今天 4 个 Trader 有没有产出候选，再看各自产出了多少。")
        st.caption("数据来源：runtime_data/stock_selection_history/*_stock_selection_by_trader.json（只读事实）。")

        if snapshot is None:
            st.info("暂无选股落盘事实文件。")
            return

        as_of_date = snapshot.get("as_of_date")
        generated_at = snapshot.get("generated_at")
        trace_id = snapshot.get("trace_id")
        snapshot_path = snapshot.get("_snapshot_path")

        by_trader_raw = snapshot.get("stock_selection_by_trader")
        by_trader: dict[str, Any] = by_trader_raw if isinstance(by_trader_raw, dict) else {}

        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.metric("快照日", str(as_of_date) if as_of_date else "-")
        with c2:
            st.metric("生成时间", str(generated_at) if generated_at else "-")
        with c3:
            st.metric("已产出 Trader 数", str(len(by_trader)) if by_trader else "0")
        with c4:
            total_selected = 0
            for tt in _EXPECTED_TRADER_TYPES:
                item = by_trader.get(tt)
                if not isinstance(item, dict):
                    continue
                cnt = item.get("selection_count")
                if isinstance(cnt, int):
                    total_selected += cnt
            st.metric("合计入选数", str(total_selected))

        if snapshot_path:
            st.caption(f"来源文件：{snapshot_path}")
        if trace_id:
            st.caption(f"跟踪 ID：{trace_id}")

        rows: list[dict[str, Any]] = []
        for tt in _EXPECTED_TRADER_TYPES:
            item = by_trader.get(tt)
            if not isinstance(item, dict):
                rows.append({"trader_type": tt, "selected_count": 0, "selection_kind": ""})
                continue

            sel = item.get("selected_symbols")
            count = item.get("selection_count")
            selected_count = count if isinstance(count, int) else (len(sel) if isinstance(sel, list) else 0)

            diagnostics = item.get("diagnostics")
            selection_kind = ""
            if isinstance(diagnostics, dict):
                selection_kind = str(diagnostics.get("selection_kind") or "")

            rows.append(
                {
                    "trader_type": str(item.get("trader_type") or tt),
                    "selected_count": int(selected_count),
                    "selection_kind": selection_kind,
                }
            )

        cols = st.columns(4)
        for i, row in enumerate(rows[:4]):
            with cols[i]:
                st.metric(label=str(row.get("trader_type") or ""), value=str(row.get("selected_count") or 0))
                if row.get("selection_kind"):
                    st.caption(f"产出口径：{row['selection_kind']}")

        if all(int(r.get("selected_count") or 0) == 0 for r in rows):
            st.warning("本次快照中所有 Trader 的选股结果均为空（可能是数据缺失/过滤过严/尚未跑通该日期数据链路）。")

        with st.expander("查看摘要表与入选样例（只读）", expanded=False):
            st.table(rows)

            name_map = _load_stock_name_map_for_ui()
            top20_rows: list[dict[str, Any]] = []
            for tt in _EXPECTED_TRADER_TYPES:
                item = by_trader.get(tt)
                if not isinstance(item, dict):
                    continue
                sel = item.get("selected_symbols")
                if not isinstance(sel, list) or not sel:
                    continue
                scores = item.get("scores") if isinstance(item.get("scores"), list) else []
                for rank, symbol in enumerate([str(x) for x in sel[:20] if str(x).strip()], start=1):
                    score_value = scores[rank - 1] if rank - 1 < len(scores) else None
                    top20_rows.append(
                        {
                            "trader_type": tt,
                            "rank": rank,
                            "symbol": symbol,
                            "股票名称": name_map.get(symbol, ""),
                            "score": f"{float(score_value):.6f}" if isinstance(score_value, (int, float)) else "",
                        }
                    )
            if top20_rows:
                st.markdown("**4 个 Trader 最近一次入选前 20（只读）**")
                st.dataframe(
                    pd.DataFrame(top20_rows).rename(columns={"trader_type": "Trader", "score": "分数"}),
                    use_container_width=True,
                    hide_index=True,
                )
                if not name_map:
                    st.caption("提示：未读取到 stock_basic 名称映射，本表仅展示代码。")



# 页面工厂函数
def create_trading_plan_page() -> TradingPlanPage:
    """创建交易计划页面实例

    Returns:
        TradingPlanPage实例
    """
    return TradingPlanPage()
