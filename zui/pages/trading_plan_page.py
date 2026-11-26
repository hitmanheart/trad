"""
文件路径：zui/pages/trading_plan_page.py
文件名：trading_plan_page.py
文件职责：提供 Web UI 次日交易计划生成、展示与导出页面入口。

提供次日操作计划的生成和展示功能。

功能:
- 日期选择
- 持仓信息手动输入
- 触发/展示 production 落盘计划
- 计划生成统一走 TradingPlanGenerationService (canonical)
- 展示市场环境、资金状况、操作建议
- 导出计划为文本/CSV
"""

from __future__ import annotations

import hashlib
import hmac
import importlib.util
import json
import math
import os
import uuid
from collections.abc import Callable, Mapping
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Protocol, SupportsFloat, SupportsIndex, cast
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st
from pandas.io.formats.style import Styler

from share.types import TradingActionType
from zinfra.logging import get_logger
from zui.base import ZBasePage
from zui.services.trading_plan_read_model import (
    FORMAL_FINAL_PLAN_FILE,
    describe_workflow_plan_file,
    resolve_current_formal_team_plan_path,
)

logger = get_logger(__name__)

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
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class _TradingPlanMarketEnvJudge(Protocol):
    def judge_market_state(
        self,
        index_data: pd.DataFrame,
        *,
        sector_daily_data: pd.DataFrame | None = None,
        sector_index: pd.DataFrame | None = None,
        sector_member: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        timestamp: datetime | None = None,
    ) -> object: ...

    def identify_market_environment(self, data: pd.DataFrame, window: int = 20) -> object: ...

    def get_environment_features(self, data: pd.DataFrame, window: int = 20) -> dict[str, float]: ...


class _StylerApplyMap(Protocol):
    def __call__(self, func: Callable[[object], str], *, subset: list[str]) -> Styler: ...


def _as_dict(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


@st.cache_data(show_spinner=False, max_entries=32)
def _load_workflow_plan_json_cached(path: str, mtime_ns: int, size: int) -> JsonDict | None:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return _as_dict(raw) if isinstance(raw, dict) else None


@st.cache_data(show_spinner=False, max_entries=16)
def _load_rl_manifest_finished_at_cached(path: str, mtime_ns: int, size: int) -> str:
    del mtime_ns, size
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return str(raw.get("finished_at_utc") or "").strip() if isinstance(raw, dict) else ""


@st.cache_data(show_spinner=False, max_entries=32)
def _load_ai_account_snapshot_cached(path: str, mtime_ns: int, size: int) -> JsonDict | None:
    """按文件指纹缓存 A 轨快照读取，避免页面重复解析同一 JSON。"""
    del mtime_ns, size
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None
    return _as_dict(raw) if isinstance(raw, dict) else None


def _load_ai_account_readout(*, requested_as_of_date: str = "") -> JsonDict:
    """构建 A 轨账户只读摘要；历史计划严格按同日快照读取。"""
    root = Path("ai_trading") / "runtime" / "accounts" / "A"
    latest_path = root / "account_snapshot_last.json"
    history_dir = root / "account_snapshot_history"
    requested = str(requested_as_of_date or "").strip()
    if requested:
        dated_path = history_dir / f"{requested}_account_snapshot.json"
        if not dated_path.is_file():
            return {
                "status": "history_missing",
                "rows": [],
                "requested_as_of_date": requested,
                "source_path": dated_path.as_posix(),
            }
        snapshot_path = dated_path
    else:
        snapshot_path = latest_path
    if not snapshot_path.is_file():
        return {"status": "missing", "rows": [], "source_path": snapshot_path.as_posix()}
    try:
        stat = snapshot_path.stat()
    except OSError:
        return {"status": "unavailable", "rows": [], "source_path": snapshot_path.as_posix()}
    snapshot = _load_ai_account_snapshot_cached(snapshot_path.as_posix(), stat.st_mtime_ns, stat.st_size)
    if not snapshot:
        return {"status": "invalid", "rows": [], "source_path": snapshot_path.as_posix()}
    if requested and snapshot.get("as_of_date") != requested:
        return {
            "status": "invalid",
            "rows": [],
            "requested_as_of_date": requested,
            "source_path": snapshot_path.as_posix(),
        }

    rows: JsonRows = []
    positions = _as_dict(snapshot.get("positions"))
    for symbol, raw in positions.items():
        position = _as_dict(raw)
        owner_traders = sorted(
            {
                str(_as_dict(item).get("owner_trader") or _as_dict(item).get("seat_id") or "").strip()
                for item in _as_list(position.get("seat_holdings"))
                if str(_as_dict(item).get("owner_trader") or _as_dict(item).get("seat_id") or "").strip()
            }
        )
        rows.append(
            {
                "symbol": str(symbol),
                "shares": _float_or_zero(position.get("shares")),
                "sellable_shares": _float_or_zero(position.get("sellable_shares")),
                "market_value": _float_or_zero(position.get("market_value")),
                "avg_cost": position.get("cost_price"),
                "owner_traders": owner_traders,
            }
        )
    rows.sort(key=lambda row: str(row.get("symbol") or ""))
    return {
        "status": str(snapshot.get("status") or "unknown"),
        "requested_as_of_date": requested,
        "as_of_date": str(snapshot.get("as_of_date") or ""),
        "cash": snapshot.get("cash"),
        "current_portfolio_value": snapshot.get("current_portfolio_value"),
        "updated_at": _format_file_mtime_text(snapshot_path),
        "position_count": len(rows),
        "rows": rows,
        "epoch_id": str(snapshot.get("epoch_id") or ""),
        "source_path": snapshot_path.as_posix(),
    }


def _as_dict_rows(value: object) -> JsonRows:
    return [_as_dict(item) for item in _as_list(value) if isinstance(item, dict)]


def _as_str_dict_rows(value: object) -> list[dict[str, str]]:
    return [{str(key): str(cell) for key, cell in item.items()} for item in _as_list(value) if isinstance(item, dict)]


def _float_or_none(value: object) -> float | None:
    try:
        if value is None:
            return None
        if isinstance(value, (str, bytes, bytearray)):
            return float(value)
        return float(cast(SupportsFloat | SupportsIndex, value))
    except (TypeError, ValueError, OverflowError):
        return None


def _resolve_account_reset_epoch(epoch: object) -> tuple[bool, float | None]:
    payload = _as_dict(epoch)
    epoch_id = str(payload.get("epoch_id") or "").strip()
    reset_at = str(payload.get("reset_at") or "").strip()
    initial_capital = _float_or_none(payload.get("initial_capital"))
    valid = bool(epoch_id and reset_at and initial_capital is not None and math.isfinite(initial_capital) and initial_capital > 0.0)
    return valid, initial_capital if valid else None


def _float_or_zero(value: object) -> float:
    return _float_or_none(value) or 0.0


def _int_or_default(value: object, default: int = 0) -> int:
    parsed = _float_or_none(value)
    if parsed is None:
        return default
    try:
        return int(parsed)
    except (TypeError, ValueError, OverflowError):
        return default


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


def _load_data_update_task_history(task_id: str) -> JsonDict | None:
    tid = str(task_id or "").strip()
    if not tid:
        return None
    try:
        from zui.services.trading_plan_operations import resolve_history_dir

        history_dir = Path(str(resolve_history_dir())).expanduser()
        if not history_dir.is_absolute():
            history_dir = (Path("/app") / history_dir).resolve()
    except (ImportError, OSError, RuntimeError, TypeError, ValueError):
        history_dir = Path("data_cache/data_update_history")
    return _try_read_json_dict(history_dir / f"{tid}.json")


def _try_read_json_dict(path: Path) -> JsonDict | None:
    # Delegation shim to keep import surface stable while shrinking this file.
    from zui.pages.trading_plan_page_modules.trading_plan_page_ssot_loaders import (
        _try_read_json_dict as _impl,
    )

    return _impl(path)


def _load_latest_stock_selection_snapshot() -> JsonDict | None:
    """读取最近一次 stock_selection_by_trader 的落盘事实（只读）。"""
    from zui.pages.trading_plan_page_modules.trading_plan_page_ssot_loaders import (
        _load_latest_stock_selection_snapshot as _impl,
    )

    return _impl()


def _load_stock_selection_snapshot_for_date(as_of_date: str) -> JsonDict | None:
    from zui.pages.trading_plan_page_modules.trading_plan_page_ssot_loaders import (
        _load_stock_selection_snapshot_for_date as _impl,
    )

    return _impl(as_of_date)


def _load_stock_name_map_for_ui() -> dict[str, str]:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _load_stock_name_map_for_ui as _impl,
    )

    return _impl()


def _lookup_stock_name_for_ui(symbol: object, name_map: dict[str, str] | None) -> str:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _lookup_stock_name_for_ui as _impl,
    )

    return _impl(symbol, name_map)


def _load_trade_gate_pre_execution_snapshot() -> JsonDict | None:
    """Read latest TradeGate pre-execution snapshot (facts-only)."""
    from zui.pages.trading_plan_page_modules.trading_plan_page_ssot_loaders import (
        _load_trade_gate_pre_execution_snapshot as _impl,
    )

    return _impl()


def _load_review_memory_snapshot(*, as_of_date: str | None = None) -> JsonDict | None:
    """读取长期记忆快照（优先同日 history，其次 latest；只读）。"""
    from zui.pages.trading_plan_page_modules.trading_plan_page_ssot_loaders import (
        load_review_memory_snapshot as _impl,
    )

    return _impl(as_of_date=as_of_date)


def _load_strategy_quality_snapshot(*, as_of_date: str | None = None) -> JsonDict | None:
    """读取策略质量摘要（优先同日 history，其次 latest；只读）。"""
    from zui.pages.trading_plan_page_modules.trading_plan_page_ssot_loaders import (
        load_strategy_quality_snapshot as _impl,
    )

    return _impl(as_of_date=as_of_date)


def _load_distribution_plan_adjustment_snapshot(*, as_of_date: str | None = None) -> JsonDict | None:
    """读取盘前修订 latest/history（优先同日 history，其次 latest；只读）。"""
    from zui.pages.trading_plan_page_modules.trading_plan_page_ssot_loaders import (
        _load_distribution_plan_adjustment_snapshot as _impl,
    )

    return _impl(as_of_date=as_of_date)


def _load_distribution_t_track_formal_pre_review_snapshot(*, as_of_date: str | None = None) -> JsonDict | None:
    """读取 T轨 formal pre-review latest/history（优先同日 history，其次 latest；只读）。"""
    from zui.pages.trading_plan_page_modules.trading_plan_page_ssot_loaders import (
        _load_distribution_t_track_formal_pre_review_snapshot as _impl,
    )

    return _impl(as_of_date=as_of_date)


def _format_trading_plan_warning_line(item: JsonDict) -> str:
    summary_text = str(item.get("summary") or "暂无摘要")
    scope = str(item.get("scope") or "scope=unknown")
    source_lane = str(item.get("source_lane") or "unknown")
    hit_count = _int_or_default(item.get("hit_count"))
    last_hit_date = str(item.get("last_hit_date") or "")
    research_candidate = bool(item.get("research_candidate"))
    return f"  - {summary_text}｜范围={scope}｜来源={_humanize_cognitive_source_lane(source_lane)}｜性质={'研究候选' if research_candidate else '正式优先'}｜命中={hit_count}" + (
        f"｜最近={last_hit_date}" if last_hit_date else ""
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


def _build_trading_plan_experience_display(full_plan: JsonDict) -> JsonDict:
    warnings = _as_list(full_plan.get("active_experience_warnings"))
    strategy_quality = _as_dict(full_plan.get("strategy_quality"))
    summary = _as_dict(strategy_quality.get("summary"))
    review_memory_summary = _as_dict(full_plan.get("review_memory_summary"))
    source = _as_dict(full_plan.get("_source"))
    path_bits: list[str] = []
    review_memory_path = str(source.get("review_memory_path") or "").strip()
    strategy_quality_path = str(source.get("strategy_quality_path") or "").strip()
    if review_memory_path:
        path_bits.append(f"memory=`{review_memory_path}`")
    if strategy_quality_path:
        path_bits.append(f"quality=`{strategy_quality_path}`")
    primary_focus_summary = str(summary.get("primary_focus_summary") or "").strip()
    priority_order = review_memory_summary.get("source_lane_priority_order") if isinstance(review_memory_summary.get("source_lane_priority_order"), list) else summary.get("source_lane_priority_order")
    return {
        "lane_priority_line": _build_cognitive_lane_priority_line(priority_order if isinstance(priority_order, list) else []),
        "primary_focus_line": f"- 当前最该优先修： {primary_focus_summary}" if primary_focus_summary else "",
        "warning_header": "- 开盘前优先提醒：" if warnings else "",
        "warning_lines": [_format_trading_plan_warning_line(item) for item in _as_dict_rows(warnings)[:3]],
        "source_caption": "来源：" + "；".join(path_bits) if path_bits else "",
    }


def _market_env_display_from_diagnostics(diagnostics: JsonDict | None) -> JsonDict:
    """将 diagnostics.market_env（SSOT证据）转换为交易计划页的展示口径。

    关键语义：
    - neutral = "震荡/无明显趋势"，不是"没数据"
    - 缺数据/未接入/异常：用 status!=success + reason 表达，并展示为"未知"
    """
    from zui.pages.trading_plan_page_modules.trading_plan_page_display_adapters import (
        market_env_display_from_diagnostics as _impl,
    )

    return _impl(diagnostics)


def _render_market_env_interpretation(*, market_env: JsonDict) -> None:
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
    parsed = _float_or_none(value)
    if parsed is None:
        return "N/A"
    return f"{parsed:.1%}"


def _format_money_metric(value: object) -> str:
    parsed = _float_or_none(value)
    if parsed is None:
        return "N/A"
    return f"¥{parsed:,.2f}"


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
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _read_plan_generated_at_for_status as _impl,
    )

    return _impl(path)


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
    if final_path.exists():
        return "final"
    if default_path.exists():
        default_fp = _plan_file_fingerprint(default_path)
        baseline_fp = _plan_file_fingerprint(baseline_path)
        final_fp = _plan_file_fingerprint(final_path)
        if final_fp and default_fp == final_fp:
            return "final"
        if baseline_fp and default_fp == baseline_fp:
            return "baseline"
        return "default"
    if baseline_path.exists():
        return "baseline"
    return "missing"


def _iter_workflow_plan_date_dirs(plan_root: Path) -> list[tuple[str, Path]]:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _iter_workflow_plan_date_dirs as _impl,
    )

    return _impl(plan_root)


def _resolve_today_workflow_plan_source_dir(
    *,
    plan_root: Path,
    today_str: str,
) -> tuple[str | None, Path | None]:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _resolve_today_workflow_plan_source_dir as _impl,
    )

    return _impl(plan_root=plan_root, today_str=today_str)


def _build_today_workflow_plan_status(*, plan_root: Path, today: date | None = None) -> JsonDict:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _build_today_workflow_plan_status as _impl,
    )

    return _impl(plan_root=plan_root, today=today)


def _build_distribution_plan_adjustment_readout(
    *,
    plan_date: str,
    payload: JsonDict | None,
) -> JsonDict:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _build_distribution_plan_adjustment_readout as _impl,
    )

    return _impl(plan_date=plan_date, payload=payload)


def _build_distribution_t_track_formal_pre_review_readout(
    *,
    plan_date: str,
    payload: JsonDict | None,
) -> JsonDict:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _build_distribution_t_track_formal_pre_review_readout as _impl,
    )

    return _impl(plan_date=plan_date, payload=payload)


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
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _format_file_mtime_text as _impl,
    )

    return _impl(path)


def _humanize_plan_action(action: object) -> str:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _humanize_plan_action as _impl,
    )

    return _impl(action)


def _humanize_market_environment_label(value: object, *, status: object = None) -> str:
    text = str(value or "").strip()
    status_text = str(status or "").strip().lower()
    if text and text != "未知":
        return text
    if status_text == "success":
        return "已生成（标签缺失）"
    return "未知"


def _build_formal_execution_empty_message(*, execution_day: object, snapshot_day: object, order_count: int) -> str:
    execution_day_text = str(execution_day or "").strip()[:10]
    snapshot_day_text = str(snapshot_day or "").strip()[:10]
    if order_count > 0 and snapshot_day_text and execution_day_text > snapshot_day_text:
        return f"当前账本读取到{_format_cn_date_label(snapshot_day_text)}，预计执行日的成交结果待账本确认。"
    return f"{snapshot_day_text or '当前账户状态日'}没有正式成交。"


def _humanize_breadth_signal(value: object) -> str:
    key = str(value or "").strip().upper()
    mapping = {
        "GREEN": "GREEN（3个来源一致偏强）",
        "YELLOW": "YELLOW（2个来源偏强，1个来源分歧）",
        "RED": "RED（多个来源偏弱）",
    }
    return mapping.get(key, str(value or "N/A"))


def _humanize_sector_resonance(value: object) -> str:
    score = _float_or_none(value)
    if score is None:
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


def _load_current_holdings_readout() -> JsonDict:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _load_current_holdings_readout as _impl,
    )

    return _impl()


def _load_current_epoch_formal_fills_readout() -> JsonDict:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _load_current_epoch_formal_fills_readout as _impl,
    )

    return _impl()


def _load_account_snapshot_summary_readout() -> JsonDict:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _load_account_snapshot_summary_readout as _impl,
    )

    return _impl()


def _build_final_plan_summary_rows(full_plan: JsonDict) -> JsonRows:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _build_final_plan_summary_rows as _impl,
    )

    return _impl(full_plan)


def _build_executable_order_summary_rows(full_plan: JsonDict) -> JsonRows:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _build_executable_order_summary_rows as _impl,
    )

    return _impl(full_plan)


def _resolve_ai_trading_decision_research_view(full_plan: JsonDict) -> JsonDict:
    """Resolve the exact-date optional A-track view through the zui facade."""
    from zui.services.ai_trading_decision_data_service import (
        resolve_ai_trading_decision_research_view_for_date,
    )

    source = _as_dict(full_plan.get("_source"))
    plan_metadata = _as_dict(source.get("plan_metadata")) or _as_dict(
        full_plan.get("plan_metadata")
    )
    as_of_date = str(
        full_plan.get("source_as_of_date") or plan_metadata.get("as_of_date") or ""
    ).strip()
    if not as_of_date:
        return {}
    return resolve_ai_trading_decision_research_view_for_date(
        as_of_date=as_of_date,
        formal_plan={
            "plan_metadata": plan_metadata,
            "signals": _as_list(full_plan.get("signals")),
        },
    )


def _normalize_confidence(value: object) -> float | None:
    from zui.pages.trading_plan_page_modules.trading_plan_page_view_models import (
        normalize_confidence as _impl,
    )

    return _impl(value)


def _classify_confidence(value: object) -> str:
    from zui.pages.trading_plan_page_modules.trading_plan_page_view_models import (
        classify_confidence as _impl,
    )

    return _impl(value)


def _format_confidence(value: object) -> str:
    from zui.pages.trading_plan_page_modules.trading_plan_page_view_models import (
        format_confidence as _impl,
    )

    return _impl(value)


def _build_signal_confidence_view(signal: JsonDict) -> JsonDict:
    from zui.pages.trading_plan_page_modules.trading_plan_page_view_models import (
        build_signal_confidence_view as _impl,
    )

    return _impl(signal)


def _resolve_plan_stock_selection_snapshot(full_plan: JsonDict) -> JsonDict:
    """Resolve the candidate snapshot date from the plan artifact itself."""
    source = _as_dict(full_plan.get("_source"))
    plan_metadata = _as_dict(full_plan.get("plan_metadata"))
    directory_as_of_date = str(full_plan.get("source_as_of_date") or full_plan.get("date") or source.get("as_of_date") or "").strip()
    plan_metadata_as_of_date = str(plan_metadata.get("as_of_date") or "").strip()
    effective_as_of_date = plan_metadata_as_of_date or directory_as_of_date
    return {
        "as_of_date": effective_as_of_date,
        "directory_as_of_date": directory_as_of_date,
        "plan_metadata_as_of_date": plan_metadata_as_of_date,
        "has_date_mismatch": bool(directory_as_of_date and plan_metadata_as_of_date and directory_as_of_date != plan_metadata_as_of_date),
    }


def _plan_stock_selection_as_of_date(full_plan: JsonDict) -> str:
    return str(_resolve_plan_stock_selection_snapshot(full_plan).get("as_of_date") or "").strip()


def _humanize_team_weight_source_mode(value: object) -> str:
    key = str(value or "").strip().lower()
    mapping = {
        "production_equal_seat": "正式四席等权",
        "offline_eval_applied": "历史字段（当前不参与资金）",
        "offline_eval_applied_market_env_policy": "历史字段（当前不参与资金）",
        "equal_weight_fallback": "历史字段（当前固定等权）",
        "blocked_missing_arbitration_weights": "历史字段（当前固定等权）",
        "disabled": "历史字段（当前固定等权）",
    }
    return mapping.get(key, _display_text_or_dash(value))


def _humanize_arbitration_reason(value: object) -> str:
    key = str(value or "").strip().lower()
    mapping = {
        "offline_eval_quality_insufficient": "近期离线评估证据不足，暂不直接更新权重",
        "offline_eval_missing": "离线评估报告缺失",
        "offline_eval_stale": "离线评估报告过期",
        "offline_eval_future_window_end": "离线评估窗口晚于计划日期",
    }
    return mapping.get(key, _display_text_or_dash(value))


def _resolve_local_artifact_path(value: object) -> Path | None:
    path_text = str(value or "").strip().replace("\\", "/")
    if not path_text:
        return None
    direct = Path(path_text)
    if direct.exists():
        return direct
    if path_text.startswith("/app/"):
        repository_relative = Path(path_text.removeprefix("/app/"))
        if repository_relative.exists():
            return repository_relative
    return None


def _format_beijing_datetime(value: object) -> str:
    raw = str(value or "").strip()
    if not raw:
        return "-"
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=ZoneInfo("UTC"))
        return parsed.astimezone(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError, OverflowError):
        return "-"


def _load_current_rl_champion_promotion_times(
    *,
    registry_path: Path = Path("runtime_data") / "trader_rl_incumbent_registry.json",
) -> dict[str, str]:
    """Resolve capability-promotion time without mistaking migration/recovery time for it."""
    registry = _try_read_json_dict(registry_path)
    incumbents = _as_dict((registry or {}).get("incumbents"))
    promotion_times: dict[str, str] = {}
    for trader in _EXPECTED_TRADER_TYPES:
        entry = _as_dict(incumbents.get(trader))
        migration = _as_dict(entry.get("deterministic_observation_migration"))
        manifest_path = _resolve_local_artifact_path(migration.get("source_manifest_path") or entry.get("manifest_path"))
        finished_at = ""
        if manifest_path is not None:
            try:
                stat = manifest_path.stat()
                finished_at = _load_rl_manifest_finished_at_cached(
                    str(manifest_path),
                    stat.st_mtime_ns,
                    stat.st_size,
                )
            except (OSError, RuntimeError, TypeError, ValueError, json.JSONDecodeError):
                finished_at = ""
        promotion_times[trader] = _format_beijing_datetime(finished_at)
    return promotion_times


def _build_trader_weight_rows(
    weights_raw: Mapping[str, object],
    *,
    performance_by_trader: JsonDict | None = None,
    performance_unavailable_reason: str = "",
    champion_promotion_times: dict[str, str] | None = None,
) -> JsonRows:
    performance = performance_by_trader if isinstance(performance_by_trader, dict) else {}
    promotion_times = champion_promotion_times or {}
    unavailable_hint = {
        "research_fair25d_current_incumbents_fingerprint_mismatch": ("当前冠军已变化，等待fair25d重建"),
        "research_fair25d_current_incumbents_fingerprint_unavailable": ("当前冠军指纹不可用，等待fair25d重建"),
    }.get(
        str(performance_unavailable_reason or "").strip(),
        "当前fair25d证据不可用",
    )
    rows: JsonRows = []
    for trader in _EXPECTED_TRADER_TYPES:
        weight = _to_float_or_none(weights_raw.get(trader))
        row: JsonDict = {
            "Trader": _humanize_trader_label(trader),
            "权重": _format_ratio_metric(weight),
            "原始值": round(float(weight), 6) if weight is not None else None,
            "当前冠军晋级时间": str(promotion_times.get(trader) or "-"),
        }
        perf = _as_dict(performance.get(trader))
        if perf:
            opportunity_status = str(perf.get("opportunity_boundary_status") or "").strip()
            selector_opportunity_return = _to_float_or_none(perf.get("selector_opportunity_boundary_total_return"))
            rl_reachable_opportunity_return = _to_float_or_none(perf.get("rl_reachable_opportunity_boundary_total_return"))
            mature_signal_days = _to_float_or_none(perf.get("opportunity_boundary_mature_signal_days"))
            required_mature_signal_days = _to_float_or_none(perf.get("opportunity_boundary_required_mature_signal_days"))
            opportunity_holding_days = _to_float_or_none(perf.get("opportunity_boundary_holding_days"))
            maturity_denominator = int(required_mature_signal_days or 0)
            opportunity_horizon_label = f"H{int(opportunity_holding_days)}" if opportunity_holding_days is not None else "-"
            selector_opportunity_label = (
                _format_ratio_metric(selector_opportunity_return)
                if opportunity_status == "ready" and selector_opportunity_return is not None
                else (f"证据不足（{int(mature_signal_days)}/{maturity_denominator}成熟日）" if mature_signal_days is not None and maturity_denominator > 0 else "证据不足")
            )
            rl_reachable_opportunity_label = (
                _format_ratio_metric(rl_reachable_opportunity_return)
                if opportunity_status == "ready" and rl_reachable_opportunity_return is not None
                else (f"证据不足（{int(mature_signal_days)}/{maturity_denominator}成熟日）" if mature_signal_days is not None and maturity_denominator > 0 else "证据不足")
            )
            evidence_status = str(perf.get("effective_25d_evidence_status") or "ok").strip().lower()
            decision_days = _to_float_or_none(perf.get("days_with_valid_decision"))
            if decision_days is None:
                evidence_status = "rebuild_required"
            if evidence_status != "ok":
                evidence_hint = "需重建（旧报告缺有效决策字段）" if decision_days is None else "证据不足"
                if decision_days is not None:
                    evidence_hint += f"（{int(decision_days)}/25有效决策日）"
                row.update(
                    {
                        "RAW 25d收益": evidence_hint,
                        "RAW 25d回撤": "-",
                        "RAW 25d胜率": "-",
                        "RAW 25d交易数": None,
                        "评估状态": evidence_hint,
                        "机会边界持有期": opportunity_horizon_label,
                        "选股可执行机会边界(风格期·5万)": selector_opportunity_label,
                        "RL槽位可执行机会边界(风格期·5万)": rl_reachable_opportunity_label,
                        "槽位/候选边界收益比": "-",
                        "RL入选固定持有收益": "-",
                        "训练提醒": "证据不足：暂不判断",
                    }
                )
                rows.append(row)
                continue
            total_return = _to_float_or_none(perf.get("total_return"))
            max_drawdown = _to_float_or_none(perf.get("max_drawdown"))
            win_rate = _to_float_or_none(perf.get("win_rate"))
            trade_count = _to_float_or_none(perf.get("trade_count"))
            projection_capture = _to_float_or_none(perf.get("projection_capture_rate"))
            benchmark_return = _to_float_or_none(perf.get("benchmark_total_return"))
            average_exposure = _to_float_or_none(perf.get("average_invested_ratio"))
            raw_exposure_adjusted_benchmark = float(benchmark_return) * float(average_exposure) if benchmark_return is not None and average_exposure is not None else None
            rl_selected_fixed_hold_return = _to_float_or_none(perf.get("rl_selected_fixed_hold_total_return"))
            if total_return is None or raw_exposure_adjusted_benchmark is None:
                training_reminder = "证据不足：缺少RAW或敞口调整市场基准"
            elif total_return >= raw_exposure_adjusted_benchmark:
                training_reminder = "继续观察：RAW不弱于敞口调整市场"
            else:
                training_reminder = "需要分层归因：RAW弱于敞口调整市场"
            row.update(
                {
                    "RAW 25d收益": _format_ratio_metric(total_return),
                    "RAW 25d回撤": _format_ratio_metric(max_drawdown),
                    "RAW 25d胜率": _format_ratio_metric(win_rate),
                    "RAW 25d交易数": int(trade_count) if trade_count is not None else None,
                    "评估状态": "证据有效",
                    "机会边界持有期": opportunity_horizon_label,
                    "选股可执行机会边界(风格期·5万)": selector_opportunity_label,
                    "RL槽位可执行机会边界(风格期·5万)": rl_reachable_opportunity_label,
                    "槽位/候选边界收益比": _format_ratio_metric(projection_capture),
                    "RL入选固定持有收益": _format_ratio_metric(rl_selected_fixed_hold_return),
                    "训练提醒": training_reminder,
                }
            )
        elif performance_unavailable_reason:
            row.update(
                {
                    "RAW 25d收益": "-",
                    "RAW 25d回撤": "-",
                    "RAW 25d胜率": "-",
                    "RAW 25d交易数": None,
                    "评估状态": unavailable_hint,
                    "机会边界持有期": "-",
                    "选股可执行机会边界(风格期·5万)": "-",
                    "RL槽位可执行机会边界(风格期·5万)": "-",
                    "槽位/候选边界收益比": "-",
                    "RL入选固定持有收益": "-",
                    "训练提醒": "证据不可用：暂不判断",
                }
            )
        rows.append(row)
    return rows


def _style_fair25d_evidence_rows(rows: JsonRows) -> pd.DataFrame | Styler:
    df = pd.DataFrame(rows)
    if df.empty or "评估状态" not in df.columns:
        return df

    def _style_alert(value: object) -> str:
        text = str(value or "").strip()
        return "color: #dc2626; font-weight: 700;" if text and text != "证据有效" else ""

    styler = df.style
    if hasattr(styler, "map"):
        styler = styler.map(_style_alert, subset=["评估状态"])
        if "训练提醒" in df.columns:
            styler = styler.map(
                lambda value: "color: #dc2626; font-weight: 700;" if any(marker in str(value or "") for marker in ("优化", "诊断", "证据不足")) else "",
                subset=["训练提醒"],
            )
        return styler
    applymap = getattr(styler, "applymap", None)
    if callable(applymap):
        return cast(_StylerApplyMap, applymap)(
            _style_alert,
            subset=["评估状态"],
        )
    return styler


def _trader_type_sort_index(value: object) -> tuple[int, str]:
    key = str(value or "").strip().lower()
    try:
        return (_EXPECTED_TRADER_TYPES.index(key), key)
    except ValueError:
        return (len(_EXPECTED_TRADER_TYPES), key)


def _sort_rows_by_trader_type(rows: JsonRows) -> JsonRows:
    return sorted(rows, key=lambda row: _trader_type_sort_index(row.get("owner_trader")))


def _style_action_order_rows(rows: JsonRows) -> pd.DataFrame | Styler:
    df = pd.DataFrame(rows)
    action_column = "计划动作" if "计划动作" in df.columns else "动作"
    if df.empty or action_column not in df.columns:
        return df

    def _row_style(row: pd.Series) -> list[str]:
        action = str(row.get(action_column) or "").strip().upper()
        if any(marker in action for marker in ("买", "增", "NEW", "ADD", "BUY")):
            style = "color: #dc2626; font-weight: 700;"
        elif any(marker in action for marker in ("卖", "减", "清仓", "退出", "REDUCE", "CLEAR", "SELL")):
            style = "color: #16a34a; font-weight: 700;"
        else:
            style = ""
        return [style for _ in row]

    return df.style.apply(_row_style, axis=1)


def _humanize_fair25d_evidence_source(value: object) -> str:
    key = str(value or "").strip().lower()
    if not key:
        return "-"
    if "research" in key:
        return "研究链"
    if "production" in key or "official" in key or "formal" in key:
        return "生产侧"
    return _display_text_or_dash(value)


def _extract_plan_team_gate_weights(
    *,
    team_gate: JsonDict,
    arbitration: JsonDict,
) -> JsonDict:
    weights_raw = team_gate.get("weights_by_trader")
    if isinstance(weights_raw, dict) and weights_raw:
        return weights_raw
    arbitration_weights = arbitration.get("weights")
    if isinstance(arbitration_weights, dict) and arbitration_weights:
        return arbitration_weights
    return {}


def _load_fair25d_performance_from_report(
    report_path: str,
    *,
    report_payload: Mapping[str, object] | None = None,
) -> JsonDict:
    path_text = str(report_path or "").strip()
    if not path_text and not isinstance(report_payload, Mapping):
        return {}
    payload = (
        dict(report_payload)
        if isinstance(report_payload, Mapping)
        else _try_read_json_dict(Path(path_text))
    )
    if not isinstance(payload, dict) or not payload:
        return {}
    results = _as_dict(payload.get("results"))
    opportunity_bundle: JsonDict = {}
    try:
        from zui.services.trading_plan_operations import (
            current_fair25d_opportunity_bundle_path,
        )

        bundle_path = current_fair25d_opportunity_bundle_path(Path(path_text))
        candidate_payload = _try_read_json_dict(bundle_path)
        candidate_bundle = candidate_payload if isinstance(candidate_payload, dict) else {}
        source = _as_dict(candidate_bundle.get("source"))
        window = _as_dict(candidate_bundle.get("window"))
        source_report_path = str(source.get("offline_eval_report_path") or "").replace("\\", "/")
        source_report_matches = bool(source_report_path) and (Path(source_report_path).resolve() == Path(path_text).resolve())
        if (
            str(candidate_bundle.get("status") or "") in {"ready", "partial"}
            and str(candidate_bundle.get("schema_version") or "") == "current_fair25d_opportunity_boundary_bundle_v8"
            and source_report_matches
            and str(window.get("execution_window_end") or "") == str(payload.get("window_end") or "")
        ):
            opportunity_bundle = candidate_bundle
    except TRADING_PLAN_UI_RECOVERABLE_EXCEPTIONS:
        opportunity_bundle = {}
    opportunity_by_trader = _as_dict(opportunity_bundle.get("by_trader"))
    by_trader: JsonDict = {}
    window_start = ""
    window_end = str(payload.get("window_end") or "")
    for trader in _EXPECTED_TRADER_TYPES:
        result = _as_dict(results.get(f"{trader}__25"))
        candidate = _as_dict(result.get("candidate"))
        metrics = _as_dict(candidate.get("metrics"))
        execution_diagnostics = _as_dict(candidate.get("execution_diagnostics"))
        cash_utilization = _as_dict(execution_diagnostics.get("cash_utilization"))
        evidence = _as_dict(result.get("effective_25d_evidence"))
        baselines = _as_dict(result.get("baselines"))
        index_baseline = _as_dict(baselines.get("index"))
        benchmark_metrics = _as_dict(index_baseline.get("metrics"))
        opportunity = _as_dict(opportunity_by_trader.get(trader))
        if not window_start:
            window_start = str(result.get("window_start") or "")
        if not window_end:
            window_end = str(result.get("window_end") or "")
        if not metrics:
            valid_decision_days = evidence.get("days_with_valid_decision")
            by_trader[trader] = {
                "effective_25d_evidence_status": (str(evidence.get("status") or "missing") if valid_decision_days is not None else "rebuild_required"),
                "days_with_any_signal": evidence.get("days_with_any_signal"),
                "days_with_non_hold_action": evidence.get("days_with_non_hold_action", evidence.get("days_with_any_signal")),
                "days_with_valid_decision": valid_decision_days,
                "opportunity_boundary_status": opportunity.get("status"),
                "opportunity_boundary_mature_signal_days": opportunity.get("mature_signal_days"),
                "opportunity_boundary_required_mature_signal_days": opportunity.get("required_mature_signal_days"),
                "opportunity_boundary_holding_days": opportunity.get("holding_days"),
            }
            continue
        valid_decision_days = evidence.get("days_with_valid_decision")
        by_trader[trader] = {
            "total_return": metrics.get("total_return"),
            "max_drawdown": metrics.get("max_drawdown"),
            "win_rate": metrics.get("win_rate"),
            "sharpe_ratio": metrics.get("sharpe_ratio"),
            "trade_count": metrics.get("trade_count"),
            "effective_25d_evidence_status": (str(evidence.get("status") or "ok") if valid_decision_days is not None else "rebuild_required"),
            "days_with_any_signal": evidence.get("days_with_any_signal"),
            "days_with_non_hold_action": evidence.get("days_with_non_hold_action", evidence.get("days_with_any_signal")),
            "days_with_valid_decision": valid_decision_days,
            "benchmark_total_return": benchmark_metrics.get("total_return"),
            "average_invested_ratio": cash_utilization.get("avg_invested_ratio"),
            "opportunity_boundary_status": opportunity.get("status"),
            "opportunity_boundary_mature_signal_days": opportunity.get("mature_signal_days"),
            "opportunity_boundary_required_mature_signal_days": opportunity.get("required_mature_signal_days"),
            "opportunity_boundary_holding_days": opportunity.get("holding_days"),
            "selector_opportunity_boundary_total_return": opportunity.get("selector_opportunity_boundary_total_return"),
            "selector_opportunity_boundary_max_drawdown": opportunity.get("selector_opportunity_boundary_max_drawdown"),
            "selector_opportunity_boundary_average_invested_ratio": opportunity.get("selector_opportunity_boundary_average_invested_ratio"),
            "rl_reachable_opportunity_boundary_total_return": opportunity.get("rl_reachable_opportunity_boundary_total_return"),
            "rl_reachable_opportunity_boundary_max_drawdown": opportunity.get("rl_reachable_opportunity_boundary_max_drawdown"),
            "rl_reachable_opportunity_boundary_average_invested_ratio": opportunity.get("rl_reachable_opportunity_boundary_average_invested_ratio"),
            "rl_selected_fixed_hold_total_return": opportunity.get("rl_selected_fixed_hold_total_return"),
            "projection_capture_rate": opportunity.get("projection_capture_rate"),
            "rl_selection_capture_rate": opportunity.get("rl_selection_capture_rate"),
            "total_capture_rate": opportunity.get("total_capture_rate"),
        }
    return {
        "status": "ok" if by_trader else "missing",
        "window_start": window_start,
        "window_end": window_end,
        "generated_at": str(payload.get("generated_at") or ""),
        "by_trader": by_trader,
        "opportunity_boundary": opportunity_bundle,
    }


def _load_current_champion_fair25d_performance(*, as_of_date: str) -> JsonDict:
    """Load current-champion policy RAW performance from the validated resolver."""
    try:
        from zui.services.trading_plan_operations import (
            resolve_current_fair25d_evidence,
        )

        source = resolve_current_fair25d_evidence(
            as_of_date=str(as_of_date or ""),
            trader_types=list(_EXPECTED_TRADER_TYPES),
            evaluation_target_source="policy_raw_seat_local",
            horizon=25,
            primary_reason="trading_plan_page_current_champion_readout",
        )
    except TRADING_PLAN_UI_RECOVERABLE_EXCEPTIONS:
        return {"status": "missing", "reason": "current_fair25d_resolver_error", "by_trader": {}}
    if str(source.get("status") or "") != "ok":
        return {
            "status": str(source.get("status") or "missing"),
            "reason": str(source.get("reason") or "current_fair25d_missing"),
            "by_trader": {},
            "source": source,
        }
    resolved_payload = source.get("offline_eval_payload")
    if str(source.get("status") or "") == "ok" and not isinstance(resolved_payload, Mapping):
        resolved_payload = {}
    report = _load_fair25d_performance_from_report(
        str(source.get("offline_eval_report_path") or ""),
        report_payload=resolved_payload if isinstance(resolved_payload, Mapping) else None,
    )
    report["source"] = source
    report["evidence_source"] = "research_current_incumbents_policy_raw_fair25d"
    return report


def _load_current_team_gate_snapshot() -> JsonDict:
    # Production capital is fixed equal-seat. Do not revive the retired dynamic
    # arbitration snapshot merely to render the page; RAW fair25d has its own
    # validated resolver and independent refresh clock.
    weights = {trader: 1.0 / float(len(_EXPECTED_TRADER_TYPES)) for trader in _EXPECTED_TRADER_TYPES}
    fair25d = _load_current_champion_fair25d_performance(as_of_date="")
    performance_by_trader = _as_dict(fair25d.get("by_trader"))
    performance_unavailable_reason = str(fair25d.get("reason") or "") if str(fair25d.get("status") or "") != "ok" else ""
    champion_promotion_times = _load_current_rl_champion_promotion_times()
    return {
        "weights": weights,
        "rows": _build_trader_weight_rows(
            weights,
            performance_by_trader=performance_by_trader,
            performance_unavailable_reason=performance_unavailable_reason,
            champion_promotion_times=champion_promotion_times,
        ),
        "mode": "production_equal_seat",
        "mode_label": _humanize_team_weight_source_mode("production_equal_seat"),
        "as_of_date": str(fair25d.get("window_end") or ""),
        "window_end": str(fair25d.get("window_end") or ""),
        "generated_at": str(fair25d.get("generated_at") or ""),
        "evidence_source": str(fair25d.get("evidence_source") or ""),
        "report_path": str(_as_dict(fair25d.get("source")).get("offline_eval_report_path") or ""),
        "fair25d": fair25d,
    }


def _fair25d_ui_cache_identity() -> tuple[tuple[str, int, int], ...]:
    """Track the mutable pointers that can change the canonical fair25d answer."""
    paths = {
        Path("runtime_data") / "stock_selector_registry__global.json",
        Path("runtime_data") / "trader_rl_incumbent_registry.json",
    }
    runtime_root = Path("runtime_data")
    for pattern in (
        "production_aligned_replay_runtime__research_current_incumbents_policy_raw_fair25d_*_200kacct.json",
        "production_aligned_replay_runtime__research_current_incumbents_policy_raw_fair25d_*.json",
    ):
        paths.update(runtime_root.glob(pattern))
    identity: list[tuple[str, int, int]] = [(str(Path.cwd()), 0, 0)]
    for path in sorted(paths, key=lambda item: item.as_posix()):
        try:
            stat = path.stat()
        except OSError:
            continue
        identity.append((path.as_posix(), stat.st_mtime_ns, stat.st_size))
    return tuple(identity)


@st.cache_data(show_spinner=False, max_entries=8, ttl=300)
def _load_current_team_gate_snapshot_cached(
    cache_identity: tuple[tuple[str, int, int], ...],
) -> JsonDict:
    """Briefly cache the canonical result without persisting stale research state."""
    del cache_identity
    return _load_current_team_gate_snapshot()


def _weights_differ(left: JsonDict, right: JsonDict) -> bool:
    for trader in _EXPECTED_TRADER_TYPES:
        left_value = _to_float_or_none(left.get(trader))
        right_value = _to_float_or_none(right.get(trader))
        if left_value is None or right_value is None:
            return True
        if abs(left_value - right_value) > 0.0005:
            return True
    return False


def _build_team_gate_weight_strategy_readout(
    full_plan: JsonDict,
    *,
    latest_snapshot: JsonDict | None = None,
) -> JsonDict:
    diagnostics = _as_dict(full_plan.get("diagnostics"))
    team_gate = _as_dict(diagnostics.get("team_gate"))
    arbitration = _as_dict(diagnostics.get("arbitration_weights"))
    weights_raw = _extract_plan_team_gate_weights(team_gate=team_gate, arbitration=arbitration)
    if not weights_raw:
        resolved_latest = latest_snapshot if latest_snapshot is not None else _load_current_team_gate_snapshot()
        if not resolved_latest:
            return {"available": False, "rows": []}
        return {
            "available": True,
            "mode": "",
            "mode_label": "-",
            "reason": "",
            "reason_label": "-",
            "regularized": False,
            "regularized_to": "",
            "original_top": "",
            "rows": [],
            "plan_rows": [],
            "latest": resolved_latest,
            "research_rows": resolved_latest.get("rows", []),
            "uses_retired_weight_semantics": False,
        }

    mode = _first_present(team_gate.get("weights_source_mode"), arbitration.get("mode"))
    reason = _first_present(arbitration.get("reason"), team_gate.get("reason"))
    # Current formal plans use the fixed four-seat budget. Legacy carry-forward
    # fields in historical artifacts are intentionally ignored by the readout.
    regularized = False
    regularized_to = ""
    original_weights: JsonDict = {}
    original_top = ""
    if original_weights:
        try:
            top_key, top_value = max(
                ((str(k), _float_or_zero(v)) for k, v in original_weights.items()),
                key=lambda item: item[1],
            )
            original_top = f"{_humanize_trader_label(top_key)} {_format_ratio_metric(top_value)}"
        except (TypeError, ValueError, OverflowError):
            original_top = ""

    resolved_latest = latest_snapshot if latest_snapshot is not None else _load_current_team_gate_snapshot()
    latest_weights = _as_dict(resolved_latest.get("weights"))
    has_latest = bool(latest_weights)
    uses_retired_weight_semantics = bool(has_latest and _weights_differ(weights_raw, latest_weights))
    plan_metadata = _as_dict(full_plan.get("plan_metadata"))
    plan_generated_at = str(plan_metadata.get("generated_at") or full_plan.get("generated_at") or full_plan.get("created_at") or "")

    return {
        "available": True,
        "mode": str(mode or ""),
        "mode_label": _humanize_team_weight_source_mode(mode),
        "reason": str(reason or ""),
        "reason_label": _humanize_arbitration_reason(reason),
        "regularized": regularized,
        "regularized_to": regularized_to,
        "original_top": original_top,
        "rows": _build_trader_weight_rows(weights_raw),
        "plan_rows": _build_trader_weight_rows(weights_raw),
        "plan_generated_at": plan_generated_at,
        "latest": resolved_latest,
        "research_rows": resolved_latest.get("rows", []) if has_latest else [],
        "uses_retired_weight_semantics": uses_retired_weight_semantics,
    }


def _to_float_or_none(value: object) -> float | None:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _to_float_or_none as _impl,
    )

    return _impl(value)


def _build_same_day_plan_file_row(
    *,
    plan_date: str,
    file_name: str,
    path: Path,
    raw_plan: JsonDict,
) -> JsonDict:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _build_same_day_plan_file_row as _impl,
    )

    return _impl(plan_date=plan_date, file_name=file_name, path=path, raw_plan=raw_plan)


def _build_signal_target_map(raw_plan: JsonDict | None) -> dict[str, float]:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _build_signal_target_map as _impl,
    )

    return _impl(raw_plan)


def _fingerprint_jsonable_plan(raw_plan: JsonDict | None) -> str | None:
    if not isinstance(raw_plan, dict):
        return None
    try:
        encoded = json.dumps(raw_plan, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    except (TypeError, ValueError):
        return None
    return hashlib.sha1(encoded).hexdigest()


def _resolve_same_day_compare_baseline_plan(
    raw_by_role: dict[str, JsonDict],
) -> tuple[JsonDict | None, str]:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _resolve_same_day_compare_baseline_plan as _impl,
    )

    return _impl(raw_by_role)


def _build_computed_signal_diff_rows(
    *,
    baseline_plan: JsonDict | None,
    final_plan: JsonDict | None,
    compare_target_label: str = "final",
) -> JsonRows:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _build_computed_signal_diff_rows as _impl,
    )

    return _impl(
        baseline_plan=baseline_plan,
        final_plan=final_plan,
        compare_target_label=compare_target_label,
    )


def _build_same_day_workflow_plan_compare_readout(
    *,
    plan_root: Path,
    plan_date: str,
    adjustment_payload: JsonDict | None = None,
) -> JsonDict:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _build_same_day_workflow_plan_compare_readout as _impl,
    )

    return _impl(
        plan_root=plan_root,
        plan_date=plan_date,
        adjustment_payload=adjustment_payload,
    )


def _format_readonly_source_caption(payload: JsonDict, *, label: str) -> str:
    source_date = payload.get("source_trade_date") or payload.get("as_of_date") or payload.get("window_end") or payload.get("generated_at") or payload.get("generated_at_utc") or "-"
    source_path = str(payload.get("source_path") or "-")
    no_behavior_change = payload.get("no_behavior_change", True)
    return f"{label}来源日期={source_date}；不改变交易行为={_humanize_yes_no(no_behavior_change)}；事实来源文件={source_path}"


def _load_market_breadth_crosscheck_for_display() -> JsonDict:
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
                "no_behavior_change": bool(payload.get("no_behavior_change", True)) and bool(raw_crosscheck.get("no_behavior_change", True)),
                "source_path": path.as_posix(),
            }
    return {}


def _load_stable_env_shadow_summary_for_display() -> JsonDict:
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
            results = _as_dict(payload.get("results"))
            summary = results.get("stable_env_shadow_summary")
        if isinstance(summary, dict):
            out = dict(summary)
            out.setdefault("source_path", path.as_posix())
            out.setdefault("as_of_date", str(payload.get("as_of_date") or ""))
            out.setdefault("window_end", str(payload.get("window_end") or ""))
            out.setdefault("generated_at", str(payload.get("generated_at") or ""))
            return out
    return {}


def _load_sector_env_validation_for_display() -> JsonDict:
    path = Path("runtime_data") / "sector_env_validation_last.json"
    payload = _try_read_json_dict(path)
    if not isinstance(payload, dict):
        return {}
    out = dict(payload)
    out.setdefault("source_path", path.as_posix())
    out.setdefault("no_behavior_change", True)
    return out


def _build_sector_env_status_readout(sector_env_validation: JsonDict | None) -> JsonDict:
    payload = sector_env_validation if isinstance(sector_env_validation, dict) else {}
    summary = _as_dict(payload.get("summary"))
    resonance = _as_dict(payload.get("resonance_shadow_summary"))
    latest = _as_dict(resonance.get("latest"))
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
        "no_behavior_change": bool(payload.get("no_behavior_change", True)) and bool(resonance.get("no_behavior_change", True)),
    }


def _trading_policy_display_from_diagnostics(diagnostics: JsonDict | None) -> JsonDict:
    from zui.pages.trading_plan_page_modules.trading_plan_page_display_adapters import (
        trading_policy_display_from_diagnostics as _impl,
    )

    return _impl(diagnostics)


def _local_market_data_preflight_display_from_diagnostics(diagnostics: JsonDict | None) -> JsonDict:
    from zui.pages.trading_plan_page_modules.trading_plan_page_display_adapters import (
        local_market_data_preflight_display_from_diagnostics as _impl,
    )

    return _impl(diagnostics)


def _render_local_market_data_preflight_interpretation(*, preflight: JsonDict) -> None:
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
    raw_plan: JsonDict,
    plan_path: str | None,
) -> JsonDict:
    """将 production 落盘计划（正式入口或历史兼容文件）包装成 UI 展示模型。"""
    from zui.pages.trading_plan_page_modules.trading_plan_page_view_models import (
        _build_view_plan_from_raw_plan as _impl,
    )

    return _impl(as_of_date=as_of_date, raw_plan=raw_plan, plan_path=plan_path)


def _resolve_next_trading_day_for_display(as_of_date: str) -> str:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        resolve_next_trading_day_for_display as _impl,
    )

    return _impl(as_of_date)


def _build_trader_raw_plan_compare_view(full_plan: JsonDict) -> JsonDict:
    from zui.pages.trading_plan_page_modules.trading_plan_page_view_models import (
        _build_trader_raw_plan_compare_view as _impl,
    )

    return _impl(full_plan)


def _build_formal_plan_status_for_as_of_date(
    *,
    plan_root: Path,
    as_of_date: str,
) -> JsonDict:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _build_formal_plan_status_for_as_of_date as _impl,
    )

    return _impl(plan_root=plan_root, as_of_date=as_of_date)


def export_trading_plan_as_csv(full_plan: JsonDict) -> str:
    from zui.pages.trading_plan_page_modules.trading_plan_page_exporters import (
        export_trading_plan_as_csv as _impl,
    )

    return _impl(full_plan)


def _get_learning_intent_source_labels() -> dict[str, str]:
    from zui.pages.trading_plan_page_modules.trading_plan_page_evidence_renderers import (
        _LEARNING_INTENT_SOURCE_LABELS as _labels,
    )

    return dict(_labels)


def _humanize_position_sizing_mode(value: object, *, formal_boundary: JsonDict | None = None) -> str:
    result = _call_trading_plan_evidence_renderer(
        "_humanize_position_sizing_mode",
        value,
        formal_boundary=formal_boundary,
    )
    return result if isinstance(result, str) else str(result or "")


def _refresh_view_plan_if_stale(view_plan: JsonDict) -> JsonDict:
    """对 session 中旧的 current_plan 做一次轻量刷新，避免继续展示空 portfolio。"""
    if not isinstance(view_plan, dict):
        return view_plan

    portfolio = _as_dict(view_plan.get("portfolio"))
    if bool(portfolio.get("_snapshot_available")):
        return view_plan

    source = _as_dict(view_plan.get("_source"))
    plan_path = str(source.get("plan_path") or "").strip()
    plan_meta = _as_dict(source.get("plan_metadata"))
    as_of_date = str(view_plan.get("date") or plan_meta.get("as_of_date") or "").strip()
    if not plan_path or not as_of_date:
        return view_plan

    raw_plan = _try_read_json_dict(Path(plan_path))
    if not isinstance(raw_plan, dict) or not raw_plan:
        return view_plan

    return _build_view_plan_from_raw_plan(as_of_date=as_of_date, raw_plan=raw_plan, plan_path=plan_path)


def _call_trading_plan_evidence_renderer(name: str, /, *args: object, **kwargs: object) -> object:
    """Canonical thin wrapper: keep external imports on trading_plan_page.py."""
    from zui.pages.trading_plan_page_modules import trading_plan_page_evidence_renderers as _mod

    return getattr(_mod, name)(*args, **kwargs)


def _call_trading_plan_seat_state_readout(name: str, /, *args: object, **kwargs: object) -> object:
    """Canonical thin wrapper: keep seat-state helper imports on trading_plan_page.py."""
    from zui.pages.trading_plan_page_modules import trading_plan_page_seat_state_readouts as _mod

    return getattr(_mod, name)(*args, **kwargs)


def _build_d1_observation_contract_brief(diagnostics: JsonDict | None) -> JsonDict | None:
    result = _call_trading_plan_evidence_renderer("_build_d1_observation_contract_brief", diagnostics)
    return result if isinstance(result, dict) else None


def _build_signal_observation_brief(row: JsonDict | None) -> str:
    result = _call_trading_plan_evidence_renderer("_build_signal_observation_brief", row)
    return result if isinstance(result, str) else str(result or "")


def _build_team_seat_risk_readout(diagnostics: JsonDict | None) -> JsonDict | None:
    result = _call_trading_plan_evidence_renderer("_build_team_seat_risk_readout", diagnostics)
    return result if isinstance(result, dict) else None


def _build_trader_team_seat_feedback_rows(diagnostics: JsonDict | None) -> JsonRows:
    result = _call_trading_plan_evidence_renderer("_build_trader_team_seat_feedback_rows", diagnostics)
    return _as_dict_rows(result)


def _build_seat_state_snapshot_readout(evidence: JsonDict | None) -> JsonDict | None:
    result = _call_trading_plan_evidence_renderer("_build_seat_state_snapshot_readout", evidence)
    return result if isinstance(result, dict) else None


def _build_opening_overview_readout(
    *,
    full_plan: JsonDict,
    market_breadth_crosscheck: JsonDict | None = None,
    stable_env_shadow: JsonDict | None = None,
    sector_env_validation: JsonDict | None = None,
) -> JsonDict:
    """Build the default-visible pre-open readout from existing read-only facts."""
    payload = full_plan if isinstance(full_plan, dict) else {}
    diagnostics = _as_dict(payload.get("diagnostics"))
    trader_evidence = _as_dict(payload.get("trader_evidence"))
    market_env_raw = _as_dict(payload.get("market_env"))
    position_budget = _as_dict(diagnostics.get("position_budget"))
    generation_limits = _as_dict(diagnostics.get("generation_limits"))
    derived_limits = _as_dict(generation_limits.get("derived"))
    team_budget = _as_dict(diagnostics.get("team_seat_budget"))
    global_budget = _as_dict(team_budget.get("global_budget"))

    breadth = market_breadth_crosscheck if isinstance(market_breadth_crosscheck, dict) else {}
    stable_shadow = stable_env_shadow if isinstance(stable_env_shadow, dict) else {}
    sector_resonance = _as_dict(stable_shadow.get("sector_resonance"))
    # 仅把与本计划日同日的板块事实用于开盘总览；历史 research-only 校验
    # 快照不能冒充当日板块状态。没有同日事实时明确显示未知，而不是显示 0.0。
    plan_date = str(payload.get("source_as_of_date") or payload.get("date") or "").strip()
    shadow_date = str(stable_shadow.get("as_of_date") or stable_shadow.get("source_trade_date") or "").strip()
    sector_validation_status = str(_as_dict(sector_env_validation).get("status") or "").strip().lower()
    if (plan_date and shadow_date and shadow_date != plan_date) or sector_validation_status == "research_only":
        sector_resonance = {}

    seat_state_readout = _build_seat_state_snapshot_readout(trader_evidence)
    seat_rows = _as_list(seat_state_readout.get("rows")) if isinstance(seat_state_readout, dict) else []
    sector_env = _build_sector_env_status_readout(sector_env_validation)
    market_env = market_env_raw if isinstance(market_env_raw, dict) and str(market_env_raw.get("status") or "").strip() else _market_env_display_from_diagnostics(diagnostics)

    trader_rows_out: list[dict[str, str]] = []
    for row in seat_rows:
        if not isinstance(row, dict):
            continue
        assigned_signals = row.get("assigned_signals")
        current_positions = row.get("current_position_count")
        trader_rows_out.append(
            {
                "trader": str(row.get("trader") or ""),
                "今日状态": str(row.get("status") or ""),
                "今日归属信号": str(assigned_signals if assigned_signals is not None else "0"),
                "当前持仓数": str(current_positions if current_positions is not None else "0"),
                "今日可批新增": str(row.get("approved_buying_power") or row.get("deployable_cash") or "未知"),
                "可动现金": str(row.get("deployable_cash") or "未知"),
                "已占用资本": str(row.get("committed_capital") or "未知"),
                "限制原因": str(row.get("constraints") or "无明显限制"),
            }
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
        "trader_rows": trader_rows_out[:4],
        "sector_env": sector_env,
    }


def _build_explicit_sell_readout(
    *,
    signals: JsonRows | None,
    diagnostics: JsonDict | None,
    orders: JsonRows | None,
) -> JsonDict | None:
    result = _call_trading_plan_evidence_renderer(
        "_build_explicit_sell_readout",
        signals=signals,
        diagnostics=diagnostics,
        orders=orders,
    )
    return result if isinstance(result, dict) else None


def _build_reduce_readout(
    *,
    signals: JsonRows | None,
    diagnostics: JsonDict | None,
    orders: JsonRows | None,
) -> JsonDict | None:
    result = _call_trading_plan_evidence_renderer(
        "_build_reduce_readout",
        signals=signals,
        diagnostics=diagnostics,
        orders=orders,
    )
    return result if isinstance(result, dict) else None


def _humanize_executable_orders_reason(reason_code: str | None) -> str:
    result = _call_trading_plan_evidence_renderer("_humanize_executable_orders_reason", reason_code)
    return result if isinstance(result, str) else str(result or "")


def _humanize_explicit_sell_execution_reason(
    *,
    reason_code: str | None,
    missing_sell_order_count: int,
    explicit_sell_bypass_count: int,
) -> str | None:
    result = _call_trading_plan_evidence_renderer(
        "_humanize_explicit_sell_execution_reason",
        reason_code=reason_code,
        missing_sell_order_count=missing_sell_order_count,
        explicit_sell_bypass_count=explicit_sell_bypass_count,
    )
    return result if isinstance(result, str) else None


def _humanize_reduce_execution_reason(
    *,
    reason_code: str | None,
    missing_reduce_order_count: int,
) -> str | None:
    result = _call_trading_plan_evidence_renderer(
        "_humanize_reduce_execution_reason",
        reason_code=reason_code,
        missing_reduce_order_count=missing_reduce_order_count,
    )
    return result if isinstance(result, str) else None


def _humanize_override_reason_counts(
    reason_counts: JsonDict | None,
) -> tuple[dict[str, int], str]:
    result = _call_trading_plan_evidence_renderer("humanize_override_reason_counts", reason_counts)
    if not isinstance(result, tuple) or len(result) != 2:
        return {}, ""
    counts_raw, label_raw = result
    counts = {str(key): _int_or_default(value) for key, value in counts_raw.items()} if isinstance(counts_raw, dict) else {}
    return counts, str(label_raw or "")


def _humanize_trader_label(value: object) -> str:
    result = _call_trading_plan_evidence_renderer("_label_trader", value)
    return result if isinstance(result, str) else str(result or "")


def _humanize_market_regime_position_bucket(value: object) -> str:
    result = _call_trading_plan_evidence_renderer("_humanize_market_regime_position_bucket", value)
    return result if isinstance(result, str) else str(result or "未知")


def _sell_readout_scope_caption() -> str:
    result = _call_trading_plan_evidence_renderer("_sell_readout_scope_caption")
    return result if isinstance(result, str) else str(result or "")


def _build_learned_fields_verify_readout(diagnostics: JsonDict | None) -> JsonDict | None:
    result = _call_trading_plan_evidence_renderer("_build_learned_fields_verify_readout", diagnostics)
    return result if isinstance(result, dict) else None


def _build_phase25_verify_readout(diagnostics: JsonDict | None) -> JsonDict | None:
    result = _call_trading_plan_evidence_renderer("_build_phase25_verify_readout", diagnostics)
    return result if isinstance(result, dict) else None


def _build_position_sizing_reason_sheet(full_plan: JsonDict | None) -> JsonDict:
    result = _call_trading_plan_evidence_renderer("_build_position_sizing_reason_sheet", full_plan)
    return result if isinstance(result, dict) else {}


def render_plan_evidence(*, full_plan: JsonDict, expected_trader_types: tuple[str, ...]) -> None:
    _call_trading_plan_evidence_renderer(
        "render_plan_evidence",
        full_plan=full_plan,
        expected_trader_types=expected_trader_types,
    )


def _build_single_trader_seat_state_action_readout(
    trader_name: str,
    row: JsonDict | None,
) -> JsonDict:
    result = _call_trading_plan_seat_state_readout(
        "_build_single_trader_seat_state_action_readout",
        trader_name,
        row,
    )
    return result if isinstance(result, dict) else {}


def _build_team_trader_seat_state_action_rows(
    window_by_trader: JsonDict | None,
) -> JsonRows:
    result = _call_trading_plan_seat_state_readout("_build_team_trader_seat_state_action_rows", window_by_trader)
    return _as_dict_rows(result)


def _build_team_trader_held_add_summary_line(action_rows: JsonRows | None) -> str:
    result = _call_trading_plan_seat_state_readout("_build_team_trader_held_add_summary_line", action_rows)
    return result if isinstance(result, str) else str(result or "")


def _build_team_trader_seat_state_action_evidence_rows(
    action_rows: JsonRows | None,
) -> list[dict[str, str]]:
    result = _call_trading_plan_seat_state_readout("_build_team_trader_seat_state_action_evidence_rows", action_rows)
    return _as_str_dict_rows(result)


def _build_team_trader_held_reasoning_comparison_rows(
    action_rows: JsonRows | None,
) -> list[dict[str, str]]:
    result = _call_trading_plan_seat_state_readout("_build_team_trader_held_reasoning_comparison_rows", action_rows)
    return _as_str_dict_rows(result)


def _build_team_trader_held_reasoning_comparison_summary_line(
    rows: JsonRows | None,
) -> str:
    result = _call_trading_plan_seat_state_readout("_build_team_trader_held_reasoning_comparison_summary_line", rows)
    return result if isinstance(result, str) else str(result or "")


def _build_team_trader_held_reasoning_alert_summary_line(
    rows: JsonRows | None,
) -> str:
    result = _call_trading_plan_seat_state_readout("_build_team_trader_held_reasoning_alert_summary_line", rows)
    return result if isinstance(result, str) else str(result or "")


def _build_signal_held_snapshot_brief(row: JsonDict | None) -> str:
    result = _call_trading_plan_seat_state_readout("_build_signal_held_snapshot_brief", row)
    return result if isinstance(result, str) else str(result or "")


def _build_order_policy_scope_readout(orders: JsonRows | None) -> JsonDict | None:
    result = _call_trading_plan_evidence_renderer("_build_order_policy_scope_readout", orders)
    return result if isinstance(result, dict) else None


def _build_signal_top_line(row: JsonDict | None) -> str:
    result = _call_trading_plan_evidence_renderer("_build_signal_top_line", row)
    return result if isinstance(result, str) else str(result or "")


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
        self._market_env_judge: _TradingPlanMarketEnvJudge | None = None
        self._workflow_plan_cache: dict[tuple[str, int, int], JsonDict] = {}

    def _init_services(self):
        """延迟初始化服务

        使用主 DI container 获取所需服务。
        如果服务不可用,使用降级策略。
        """
        if self._services_initialized:
            return

        try:
            from share.interfaces import IMarketEnvJudge
            from zui.services.shared_resources import get_di_container

            container = get_di_container()

            # Resolve optional services for display-only purposes.
            # Canonical DI key: interface type（避免 string-key 真值源脑裂）
            self._market_env_judge = cast(_TradingPlanMarketEnvJudge | None, container.try_resolve(IMarketEnvJudge))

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
        st.caption(
            "这里只显示正式模拟账户：成交事实来自 account_events.jsonl，当前现金/持仓来自其派生的 "
            "account_snapshot_last.json（内嵌四席状态）。paper_trading_last.json 是T+1执行/回放监控报告，"
            "其末态不等于当前正式持仓。正式 final orders 会在下一交易日数据就绪后由主链自动模拟执行；"
            "成功fill写入account_events.jsonl后，资金、持仓和市值会连续反映到这里。"
        )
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
                help=("生产口径：计划生成以最新 stock_selection 快照日期为准；UI 不建议手工指定未来日期（避免污染 reports/trader_plans 的评估窗口）。"),
                disabled=True,
            )

        with col2:
            st.info(f"当前时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

        st.markdown("---")

        self._render_today_workflow_plan_status(today=datetime.now().date())

        from zui.pages.trading_plan_page_modules.trading_plan_page_readonly_panels import (
            as_streamlit_like,
            render_distribution_t_track_manual_entry_panel,
            render_paper_lane_status_panel,
        )

        render_paper_lane_status_panel(
            st=as_streamlit_like(st),
            paper_auto_evolution_payload=_try_read_json_dict(Path("runtime_data") / "paper_active" / "paper_auto_evolution_last.json") or {},
            humanize_common_status=_humanize_common_status,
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
        render_distribution_t_track_manual_entry_panel(
            st=as_streamlit_like(st),
            plan_date=plan_date,
            humanize_distribution_usage_boundary=_humanize_distribution_usage_boundary,
            humanize_t_track_review_status=_humanize_t_track_review_status,
            humanize_yes_no=_humanize_yes_no,
            load_distribution_t_track_formal_pre_review_snapshot=_load_distribution_t_track_formal_pre_review_snapshot,
            build_distribution_t_track_formal_pre_review_readout=_build_distribution_t_track_formal_pre_review_readout,
        )

        col1, col2, col3 = st.columns([1, 2, 1])

        with col2:
            generate_button = st.button(
                "🔄 生成操作计划",
                type="primary",
                width="stretch",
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

    def _render_portfolio_input(self) -> JsonDict:
        """展示/管理账户资金 SSOT（PaperTrading 模拟盘）。

        关键语义（长期方案，避免"100000 假资金"误导）：
        - 计划生成的资金/持仓以统一 accounting snapshot（内嵌 seats）为准。
        - UI 不再提供"手填总资产/现金/持仓明细"的入口；只允许通过"出入金事件/初始化重置"改变 SSOT。
        """
        st.caption("说明：本区展示并管理模拟盘资金 SSOT；它会驱动次日计划的仓位/金额（不再固定 100000）。")

        # Selection, formal plan, and account state are separate dated facts.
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
        reasons = _as_list(snap.get("reasons"))
        position_count = _int_or_default(summary.get("position_count"))

        formal_plan_date = ""
        for candidate_date, candidate_dir in reversed(_iter_workflow_plan_date_dirs(self._workflow_plan_root())):
            if resolve_current_formal_team_plan_path(candidate_dir) is not None:
                formal_plan_date = str(candidate_date)
                break

        d1, d2, d3 = st.columns(3)
        with d1:
            st.metric("选股数据日", inferred_as_of_date)
        with d2:
            st.metric("正式计划日", formal_plan_date or "-")
        with d3:
            st.metric("账户状态日", snap_as_of or "-")

        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.metric("账户快照状态", _humanize_common_status(status))
        with c2:
            st.metric("现金", _format_money_metric(summary.get("cash")) if status == "ok" else "-")
        with c3:
            st.metric(
                "组合总资产",
                _format_money_metric(summary.get("total_value")) if status == "ok" else "-",
            )
        with c4:
            st.metric("持仓市值", _format_money_metric(summary.get("holding_value")) if status == "ok" else "-")

        st.caption(f"持仓股票数：{position_count}｜持仓更新时间：{snap_updated_at}｜快照文件：{snap_path.as_posix()}")

        if status != "ok":
            reasons_text = "、".join([str(item) for item in reasons if str(item).strip()]) or "未提供"
            st.warning(f"当前账户快照不可用：状态={_humanize_common_status(status)}；原因={reasons_text}")

        with st.expander("正式账户操作（SSOT：出入金 / 正式账户重置）", expanded=False):
            epoch_path = Path("runtime_data") / "accounting" / "account_epoch.json"
            epoch = _try_read_json_dict(epoch_path) or {}
            epoch_valid, epoch_initial = _resolve_account_reset_epoch(epoch)
            reset_password_secret = _read_trading_account_reset_password()

            # 旧 scheduler 发布副本或过期心跳时禁止提交高危重置，避免请求落入迁移前逻辑。
            try:
                from zui.services.system_tools_data_service import get_background_services_status

                scheduler_status = next(
                    ({str(key): value for key, value in row.items()} for row in get_background_services_status() if str(row.get("service_id") or "") == "scheduler"),
                    {},
                )
            except TRADING_PLAN_UI_RECOVERABLE_EXCEPTIONS as exc:
                scheduler_status = {"status": "error", "error_message": str(exc)}
            scheduler_ready = str(scheduler_status.get("status") or "") == "running"

            st.info("这里管理的是正式模拟账户。日常正式回放只继承这份正式账户状态，不接受研究用临时账户快照。")
            st.caption("如果只是做研究/沙盒/生产对齐回放，请走独立研究入口；不要用这里给正式链临时换钱包。")

            col_a, col_b, col_c = st.columns([2, 2, 1])
            with col_a:
                init_capital = st.number_input(
                    "正式账户初始资金（重置后现金=该值，持仓清零）",
                    min_value=0.01,
                    value=float(epoch_initial) if epoch_valid and epoch_initial is not None else None,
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
                "正式账户完整重置会先自动归档当前账户、正式计划和相关 current 报告到 "
                "runtime_data/reset_archives/<新 epoch>/，归档成功后才清理并建立新空仓账户；"
                "若新账户建立失败，服务会自动恢复重置前数据。任务完成回执会显示 archive_root 和校验结果。"
                "模型主线与正式工作模型不会被清空，review/context/offline_eval 等派生证据也不在本次自动清理范围内。"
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
                st.error(f"未配置 `{_RESET_PASSWORD_ENV}`，已禁用完整重置。请在项目 `.env` 中添加该变量；本地开发环境会从 `.env` 读取。")
            if not epoch_valid:
                st.error("正式账户 epoch 缺失或初始资金非法，已禁用重置；请先修复正式账户事实链，系统不会使用默认资金兜底。")
            if not scheduler_ready:
                st.error(f"scheduler 未处于可写状态，已禁用完整重置：{scheduler_status.get('error_message') or scheduler_status.get('status') or 'unknown'}。")
            confirm_ok = str(confirm_text or "").strip() == _RESET_CONFIRM_TEXT
            password_ok = bool(reset_password_secret) and hmac.compare_digest(
                str(reset_password_input or "").strip(),
                str(reset_password_secret),
            )
            init_capital_value = _float_or_none(init_capital)
            init_capital_valid = bool(init_capital_value is not None and math.isfinite(init_capital_value) and init_capital_value > 0.0)
            do_reset = st.button(
                "🧹 自动归档后提交正式账户重置",
                width="stretch",
                disabled=not (confirm_ok and password_ok and scheduler_ready and epoch_valid and init_capital_valid),
                help="必须先输入固定确认词和正确口令；scheduler 会先归档旧账户，再执行重置。",
            )

            if do_reset:
                try:
                    from zui.services.trading_plan_operations import (
                        submit_task_request,
                    )

                    reason = f"ui_trading_plan_page_full_account_reset; previous_snapshot_status={status}; previous_snapshot_date={snap_as_of or '-'}"
                    request_id = uuid.uuid4().hex
                    if init_capital_value is None:
                        raise ValueError("trading_account_reset_initial_capital_invalid")
                    auth_proof = _build_trading_account_reset_auth_proof(
                        request_id=request_id,
                        reset_at=reset_day.isoformat(),
                        initial_capital=init_capital_value,
                        confirm_text=_RESET_CONFIRM_TEXT,
                        secret=reset_password_secret,
                    )
                    payload = {
                        "reset_at": reset_day.isoformat(),
                        "initial_capital": init_capital_value,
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
                    from zui.services.trading_plan_operations import (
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
                    created_task_ids = _as_list(receipt.get("created_task_ids")) if isinstance(receipt, dict) else []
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
                            metadata = _as_dict(task_history.get("metadata"))
                            reset_meta = _as_dict(metadata.get("trading_account_reset"))
                            export_meta = _as_dict(metadata.get("trading_account_reset_initial_export"))
                            if reset_meta.get("status") == "ok" and reset_meta.get("epoch_id") and export_meta.get("status") == "error":
                                st.warning(
                                    "本次账户重置已完成，首批计划在该任务中导出失败。"
                                    "请先核对正式计划是否已恢复。仍缺失时，请通过正式计划导出入口补齐。"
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
                            if str(task_history.get("status") or "") == "completed" and str(st.session_state.get("trading_account_reset_done_rerun") or "") != reset_task_id:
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
                event_day = datetime.now(ZoneInfo("Asia/Shanghai")).date()
                st.text_input("资金变动日期", value=event_day.isoformat(), disabled=True)
            with col_z:
                do_cash = st.button("✅ 记录", width="stretch")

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
                        event_time = datetime.combine(event_day, datetime.min.time()).replace(tzinfo=ZoneInfo(tz_name))
                        from zui.services.trading_plan_operations import submit_task_request

                        request_id = uuid.uuid4().hex
                        req = submit_task_request(
                            request_type="trading_account_cash_event",
                            payload={
                                "event_type": str(cash_action),
                                "amount": float(cash_amount),
                                "event_time": event_time.isoformat(),
                                "timezone": tz_name,
                                "submission_nonce": request_id,
                            },
                            source="ui:trading_plan",
                            request_id=request_id,
                        )
                        rid = str(req.get("request_id") or "").strip()
                        if rid:
                            st.session_state["trading_account_cash_event_request_id"] = rid
                        st.success(f"✅ 已提交人工出入金请求（request_id={rid}）")
                        st.info("请等待 scheduler receipt 和任务完成状态；完成后下次计划生成/模拟盘回放会纳入。")
                        st.rerun()
                except TRADING_PLAN_UI_RECOVERABLE_EXCEPTIONS as exc:
                    st.error(f"❌ 提交人工出入金请求失败：{exc}")

            cash_request_id = str(st.session_state.get("trading_account_cash_event_request_id") or "").strip()
            if cash_request_id:
                try:
                    from zui.services.trading_plan_operations import try_read_task_request_receipt

                    cash_receipt = try_read_task_request_receipt(request_id=cash_request_id)
                except TRADING_PLAN_UI_RECOVERABLE_EXCEPTIONS as exc:
                    cash_receipt = {"status": "error", "error": str(exc)}
                with st.expander("最近一次人工出入金请求回执", expanded=True):
                    st.write(
                        {
                            "request_id": cash_request_id,
                            "receipt_status": cash_receipt.get("status") if isinstance(cash_receipt, dict) else None,
                            "created_task_ids": cash_receipt.get("created_task_ids") if isinstance(cash_receipt, dict) else None,
                            "reasons": cash_receipt.get("reasons") if isinstance(cash_receipt, dict) else None,
                            "resolved": cash_receipt.get("resolved") if isinstance(cash_receipt, dict) else None,
                        }
                    )
                    created_task_ids = _as_list(cash_receipt.get("created_task_ids")) if isinstance(cash_receipt, dict) else []
                    cash_task_id = str(created_task_ids[0] if created_task_ids else "").strip()
                    if cash_task_id:
                        task_history = _load_data_update_task_history(cash_task_id)
                        if isinstance(task_history, dict):
                            st.write(
                                {
                                    "task_id": cash_task_id,
                                    "task_status": task_history.get("status"),
                                    "completed_at": task_history.get("completed_at"),
                                    "error_message": task_history.get("error_message"),
                                }
                            )
                            if str(task_history.get("status") or "") == "completed" and str(st.session_state.get("trading_account_cash_event_done_rerun") or "") != cash_task_id:
                                st.session_state["trading_account_cash_event_done_rerun"] = cash_task_id
                                st.rerun()
                        else:
                            st.info("后台任务已创建，但任务历史尚未完成落盘；稍后刷新页面查看。")

        # Return a display-only portfolio dict; production plan sizing uses scheduler/account_config.
        try:
            total_value = _float_or_zero(snap.get("current_portfolio_value"))
        except (TypeError, ValueError, OverflowError):
            total_value = 0.0
        try:
            available_cash = _float_or_zero(snap.get("cash"))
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
        # MarketEnv 只服务于“生成新计划”的市场概览。历史计划首屏不得
        # 为未展示的功能提前加载模型及其重型依赖。
        self._init_services()
        from zui.pages.trading_plan_page_modules.trading_plan_page_readonly_panels import (
            as_streamlit_like,
            render_market_overview_panel,
        )

        render_market_overview_panel(
            st=as_streamlit_like(st),
            envs=self._get_market_environment_multi(),
        )

    def _workflow_plan_root(self) -> Path:
        return Path("reports") / "trader_plans"

    def _workflow_history_cutoff_date(self) -> date:
        return datetime.now().date() - timedelta(days=370)

    def _render_today_workflow_plan_status(self, *, today: date | None = None) -> None:
        from zui.pages.trading_plan_page_modules.trading_plan_page_readonly_panels import (
            as_streamlit_like,
            render_today_workflow_plan_status,
        )

        status = _build_today_workflow_plan_status(plan_root=self._workflow_plan_root(), today=today)
        render_today_workflow_plan_status(st=as_streamlit_like(st), status=status)

    def _render_distribution_plan_adjustment_summary(self, *, plan_date: str) -> None:
        from zui.pages.trading_plan_page_modules.trading_plan_page_readonly_panels import (
            as_streamlit_like,
            render_distribution_plan_adjustment_summary,
        )

        payload = _load_distribution_plan_adjustment_snapshot(as_of_date=str(plan_date))
        readout = _build_distribution_plan_adjustment_readout(plan_date=str(plan_date), payload=payload)
        compare_readout = _build_same_day_workflow_plan_compare_readout(
            plan_root=self._workflow_plan_root(),
            plan_date=str(plan_date),
            adjustment_payload=payload,
        )
        render_distribution_plan_adjustment_summary(
            st=as_streamlit_like(st),
            readout=readout,
            payload=payload,
            compare_readout=compare_readout,
            humanize_distribution_usage_boundary=_humanize_distribution_usage_boundary,
            lookup_stock_name_for_ui=_lookup_stock_name_for_ui,
            load_stock_name_map_for_ui=_load_stock_name_map_for_ui,
            format_money_metric=_format_money_metric,
            format_ratio_metric=_format_ratio_metric,
        )

    def _load_workflow_plans_index(self) -> JsonRows:
        """扫描落盘交易计划文件索引（不读取正文）。"""
        root = self._workflow_plan_root()
        if not root.exists() or not root.is_dir():
            return []

        plans: JsonRows = []
        cutoff = self._workflow_history_cutoff_date()
        for date_dir in sorted([p for p in root.iterdir() if p.is_dir()]):
            date_str = date_dir.name
            try:
                if date.fromisoformat(date_str) < cutoff:
                    continue
            except ValueError:
                continue
            for f in sorted([x for x in date_dir.iterdir() if x.is_file() and x.suffix.lower() == ".json"]):
                desc = describe_workflow_plan_file(f.name)
                plans.append(
                    {
                        "date": date_str,
                        "file_name": f.name,
                        "path": str(f),
                        "plan_role": str(desc.get("role") or ""),
                        "display_label": str(desc.get("display_label") or f.name),
                        "compat_mode": str(desc.get("compat_mode") or ""),
                        "sort_priority": _int_or_default(desc.get("sort_priority"), 99),
                    }
                )
        plans.sort(
            key=lambda item: (
                str(item.get("date") or ""),
                _int_or_default(item.get("sort_priority"), 99),
                str(item.get("file_name") or ""),
            )
        )
        return plans

    def _load_workflow_plan(self, meta: JsonDict) -> JsonDict | None:
        """读取单个落盘计划文件并返回 full_plan dict。"""
        path = meta.get("path")
        if not path:
            return None

        try:
            plan_path = Path(str(path))
            stat = plan_path.stat()
            cache_key = (str(plan_path), int(stat.st_mtime_ns), int(stat.st_size))
            cached = self._workflow_plan_cache.get(cache_key)
            if cached is not None:
                return cached

            raw = _load_workflow_plan_json_cached(str(plan_path), int(stat.st_mtime_ns), int(stat.st_size))
            if raw is None:
                return None
            self._workflow_plan_cache = {cache_key: raw}
            return raw
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as e:
            logger.error("读取落盘计划失败: %s", e, exc_info=True)
            return None

    def _generate_and_display_plan(self, plan_date: date, portfolio: JsonDict):
        """提交后台任务并展示落盘交易计划（production SSOT）。

        重要变更（Plan B）：
        - 本页不再在 UI 进程内直接调用 generate_trading_plan_for_date 写入 reports/；
        - 改为写入 task_request inbox，由独立 scheduler 容器消费并生成计划，避免双主线/SSOT 污染。

        Args:
            plan_date: UI 展示用日期（当前固定为最新快照 as_of_date）
            portfolio: UI 输入的持仓信息（当前不参与 production 计划生成；避免 UI 临时输入污染 SSOT）
        """
        try:
            from zui.services.trading_plan_operations import (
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
                selected_boundary = str(st.session_state.get("distribution_t_track_usage_boundary_ui") or "research_only").strip() or "research_only"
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
                payload["distribution_t_track_refresh_trading_plan_brief"] = bool(st.session_state.get("distribution_t_track_refresh_trading_plan_brief_ui", False))
                payload["distribution_t_track_refresh_daily_signals"] = bool(st.session_state.get("distribution_t_track_refresh_daily_signals_ui", False))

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
            st.caption("说明：计划生成由独立 scheduler 容器执行；如 scheduler 未运行，请先 `docker compose up -d scheduler`。")

            # 1) 展示回执（如已生成）
            receipt = try_read_task_request_receipt(request_id=rid) if rid else None

            st.markdown("---")
            st.subheader("📬 请求回执（SSOT）")
            if receipt is None:
                st.info("尚未收到回执（可能 scheduler 尚未消费 inbox 或尚未启动）。可稍后点击页面刷新。")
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
            plan_path = resolve_current_formal_team_plan_path(out_dir) or (out_dir / FORMAL_FINAL_PLAN_FILE)

            # Fact rewrite risk: make plan_generation.mode explicit (especially force_regenerate).
            resolved = receipt.get("resolved") if isinstance(receipt, dict) else {}
            pg = resolved.get("plan_generation") if isinstance(resolved, dict) else {}
            plan_mode = str((pg or {}).get("mode") or "").strip()
            if plan_mode == "force_regenerate":
                msg = "⚠️ 危险：该请求为 force_regenerate，会覆盖已存在的计划文件；可能污染 paper trading / 离线评估的历史可比性。"
                st.error(msg)
            elif plan_mode:
                st.caption("计划生成模式: " + plan_mode)
            raw_plan = _try_read_json_dict(plan_path)
            if raw_plan is None:
                st.info(f"尚未发现落盘计划文件（等待后台生成）。期望路径：{plan_path.as_posix()}")
                return

            view_plan = _build_view_plan_from_raw_plan(
                as_of_date=inferred_as_of_date,
                raw_plan=raw_plan,
                plan_path=str(plan_path.as_posix()),
            )

            st.session_state.current_plan = view_plan

            st.success(f"✅ 已读取落盘计划({plan_path.name})")
            st.caption("说明：本页仅展示 production 落盘计划；计划文件由 scheduler 生成并写入 reports/trader_plans。")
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

    def _get_market_environment_for_symbol(self, symbol: str) -> JsonDict:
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
            if hasattr(udm, "get_index_data"):
                index_data = udm.get_index_data(symbol=symbol, start_date=start, end_date=end)
            elif hasattr(udm, "load_index_data"):
                index_data = udm.load_index_data(symbol=symbol, start_date=start, end_date=end)
            else:
                index_data = None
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
                score = self._market_env_judge.judge_market_state(
                    index_data=df,
                    macro_data=None,
                    timestamp=ts,
                )
                market_env = getattr(score, "environment", None)
            else:
                market_env = self._market_env_judge.identify_market_environment(
                    df,
                    window=20,
                )

            features = self._market_env_judge.get_environment_features(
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

    def _get_market_environment_multi(self) -> list[tuple[str, JsonDict]]:
        envs: list[tuple[str, JsonDict]] = []
        e1 = self._get_market_environment_for_symbol("000001.SH")
        if e1:
            envs.append(("上证综指（000001.SH）", e1))
        e2 = self._get_market_environment_for_symbol("000300.SH")
        if e2:
            envs.append(("沪深300（000300.SH）", e2))
        return envs

    def _render_current_holdings_vs_plan_section(self, full_plan: JsonDict) -> None:
        holdings = _load_current_holdings_readout()
        fills = _load_current_epoch_formal_fills_readout()
        order_rows = _build_executable_order_summary_rows(full_plan)
        holdings_rows = _sort_rows_by_trader_type(_as_dict_rows(holdings.get("rows")))
        holdings_count = _int_or_default(holdings.get("row_count"), len(holdings_rows))
        snapshot_day = full_plan.get("date")
        execution_day = full_plan.get("display_date") or snapshot_day
        snapshot_date_label = _format_cn_date_label(snapshot_day)
        execution_date_label = _format_cn_date_label(execution_day)
        st.markdown("### 🧩 当前持仓和所选交易计划")

        left, right = st.columns(2)
        with left:
            st.markdown(f"#### 当前持仓-{holdings_count}只")
            if holdings.get("status") != "ok":
                st.warning(f"当前持仓快照不可用：状态={_humanize_common_status(holdings.get('status') or 'missing')}")
            elif holdings_rows:
                st.dataframe(
                    [
                        {
                            "股票": ((str(row.get("name") or "").strip() + " ") if str(row.get("name") or "").strip() else "") + str(row.get("symbol") or ""),
                            "持股(股)": _int_or_default(row.get("shares")),
                            "可卖(股)": _int_or_default(row.get("sellable_shares")),
                            "席位": "、".join(_humanize_trader_label(seat_id) for seat_id in str(row.get("owner_traders_text") or "").split("、") if seat_id) or "-",
                            "成本": _format_money_metric(row.get("avg_cost")),
                        }
                        for row in holdings_rows
                        if isinstance(row, dict)
                    ],
                    width="stretch",
                    hide_index=True,
                )
            else:
                st.info("当前没有持仓。")
            st.caption(f"来源：`{holdings.get('source_path') or ''}`")

        with right:
            st.markdown(f"#### 计划订单（预计执行日） {execution_date_label}")
            st.caption(
                f"计划快照日：{snapshot_date_label}。本表列出计划中的正式模拟交易指令，实际成交以对应执行日的正式账户账本为准。"
                "盘后补生成的计划用于账务恢复，前瞻评价需核验盘前证据。"
            )
            if order_rows:
                display_rows = [
                    {
                        "计划动作": str(row.get("action") or "待定"),
                        "股票": ((str(row.get("name") or "").strip() + " ") if str(row.get("name") or "").strip() else "") + str(row.get("symbol") or ""),
                        "股数": _int_or_default(row.get("quantity")) if row.get("quantity") not in {None, ""} else 0,
                        "计划金额": _format_money_metric(row.get("value")),
                        "席位": _humanize_trader_label(row.get("owner_trader") or "-"),
                        "信号置信度": str(row.get("confidence_level_short") or "未知"),
                        "置信度数值": str(row.get("confidence_text") or "未知"),
                    }
                    for row in order_rows
                    if isinstance(row, dict)
                ]
                st.dataframe(
                    _style_action_order_rows(display_rows),
                    width="stretch",
                    hide_index=True,
                )
                st.caption("置信度表示模型信号强度，不代表收益概率、胜率或确定性。")
                with st.expander("查看信号置信度与策略约束详情", expanded=False):
                    detail_rows: JsonRows = []
                    for row in order_rows:
                        source_traders = [str(item).strip() for item in _as_list(row.get("source_traders")) if str(item).strip()]
                        supporting_traders = [str(item).strip() for item in _as_list(row.get("supporting_traders")) if str(item).strip()]
                        reason = str(row.get("override_reason") or "").strip()
                        reason_counts, _ = _humanize_override_reason_counts({reason: 1} if reason else {})
                        reason_human = next(iter(reason_counts), reason or "无")
                        bucket = str(row.get("market_regime_position_bucket_4_state") or "").strip()
                        bucket_human = _humanize_market_regime_position_bucket(bucket)
                        target_position = _float_or_none(row.get("target_position"))
                        signal_strength = _normalize_confidence(row.get("signal_strength"))
                        policy_entry_score = _float_or_none(row.get("policy_entry_score"))
                        team_score = _float_or_none(row.get("team_score"))
                        raw_confidence = row.get("confidence_raw")
                        raw_confidence_text = str(raw_confidence) if row.get("confidence_raw_status") == "present" else "缺失"
                        detail_rows.append(
                            {
                                "股票": ((str(row.get("name") or "").strip() + " ") if str(row.get("name") or "").strip() else "") + str(row.get("symbol") or ""),
                                "信号置信度": str(row.get("confidence_level_label") or "未知"),
                                "置信度数值": str(row.get("confidence_text") or "未知"),
                                "原始 confidence": raw_confidence_text,
                                "置信度来源": "confidence"
                                if row.get("confidence_source") == "confidence"
                                else "signal_strength（旧计划兼容回退）"
                                if row.get("confidence_source") == "signal_strength_fallback"
                                else "未知",
                                "signal_strength": f"{signal_strength:.3f}" if signal_strength is not None else "未知",
                                "策略入口分数": f"{policy_entry_score:.3f}" if policy_entry_score is not None and math.isfinite(policy_entry_score) else "未知",
                                "团队分数": f"{team_score:.3f}" if team_score is not None and math.isfinite(team_score) else "未知",
                                "归属席位": f"{_humanize_trader_label(row.get('owner_trader'))}（{row.get('owner_trader')}）",
                                "来源席位": "、".join(f"{_humanize_trader_label(item)}（{item}）" for item in source_traders) or "无",
                                "支持席位": "、".join(f"{_humanize_trader_label(item)}（{item}）" for item in supporting_traders) or "无",
                                "目标仓位": f"{target_position:.2%}" if target_position is not None and math.isfinite(target_position) else "未知",
                                "市场风险桶": f"{bucket_human.split('：', 1)[0]}（{bucket}）" if bucket else "未知",
                                "仓位调整原因": reason_human,
                            }
                        )
                    st.dataframe(detail_rows, width="stretch", hide_index=True)
                    for row in order_rows:
                        for prompt in _as_list(row.get("risk_prompts")):
                            if str(prompt).strip():
                                st.warning(f"{row.get('symbol') or '未知股票'}：{prompt}")
            else:
                st.info("这份计划无买卖订单。")

        candidate_snapshot = _resolve_plan_stock_selection_snapshot(full_plan)
        self._render_trader_top3_candidates_summary(
            as_of_date=str(candidate_snapshot.get("as_of_date") or "").strip()
        )

        fills_day = str(fills.get("execution_date") or "").strip()
        st.markdown("#### 当前账户正式成交")
        fill_rows = _as_dict_rows(fills.get("rows"))
        if str(fills.get("status") or "") != "ok":
            st.warning(f"正式成交账本不可用：{fills.get('error') or fills.get('status') or 'unknown'}")
        elif fill_rows:
            st.caption(f"账本成交日：{_format_cn_date_label(fills_day)}。共 {len(fill_rows)} 笔成交。")
        else:
            st.caption(
                "后台正式账本当前没有成交明细："
                + _build_formal_execution_empty_message(
                    execution_day=execution_day,
                    snapshot_day=fills_day,
                    order_count=len(order_rows),
                )
            )
        if fill_rows:
            with st.expander("查看正式成交明细", expanded=False):
                st.dataframe(
                    [
                        {
                            "成交日": str(row.get("execution_date") or "-"),
                            "股票": str(row.get("symbol") or "-"),
                            "方向": _humanize_plan_action(row.get("side")),
                            "股数": _int_or_default(row.get("quantity")),
                            "成交价": _format_money_metric(row.get("price")),
                            "费用": _format_money_metric(row.get("fees_total")),
                            "席位": _humanize_trader_label(row.get("owner_trader") or "-"),
                            "计划日": str(row.get("plan_date") or "-"),
                        }
                        for row in fill_rows
                    ],
                    width="stretch",
                    hide_index=True,
                )
        st.caption(f"成交来源：`{fills.get('source_path') or ''}`；只读正式账本，不读取 paper。")

    def _render_team_gate_weight_strategy(self, full_plan: JsonDict) -> None:
        readout = _build_team_gate_weight_strategy_readout(
            full_plan,
            latest_snapshot=_load_current_team_gate_snapshot_cached(
                _fair25d_ui_cache_identity()
            ),
        )
        if not bool(readout.get("available")):
            return

        st.markdown("#### 四席当前冠军与 fair25d 研究表现")
        st.caption("正式资金固定四席等权；fair25d 只展示模型能力和下游兑现，不改变资金、席位预算或订单。")
        plan_generated_at = str(readout.get("plan_generated_at") or "").strip()
        if bool(readout.get("regularized")):
            original_top = str(readout.get("original_top") or "").strip()
            regularized_to = str(readout.get("regularized_to") or "").strip()
            st.caption(f"这份计划里发现旧权重过度集中{('（' + original_top + '）') if original_top else ''}，正则化为 {regularized_to or 'equal_weight'}。")

        if bool(readout.get("uses_retired_weight_semantics")):
            st.warning(f"这份历史计划包含已退役的非等权字段，仅用于历史读回，不能作为当前资金口径。计划生成时间：{plan_generated_at or '-'}；当前正式资金仍固定四席各 25%。")

        research_rows = readout.get("research_rows") if isinstance(readout.get("research_rows"), list) else []
        if research_rows:
            latest = _as_dict(readout.get("latest"))
            fair25d = _as_dict(latest.get("fair25d"))
            fair25d_window_start = str(fair25d.get("window_start") or "").strip()
            fair25d_window_end = str(fair25d.get("window_end") or latest.get("window_end") or "").strip()
            fair25d_generated_at = str(fair25d.get("generated_at") or "").strip()
            fair25d_source = _humanize_fair25d_evidence_source(latest.get("evidence_source"))
            if fair25d_window_start or fair25d_window_end or fair25d_generated_at:
                st.caption(f"最新公平窗口25d：{fair25d_window_start or '-'} 至 {fair25d_window_end or '-'}；生成：{fair25d_generated_at or '-'}；来源：{fair25d_source}。")
            latest_parts = [
                f"来源：{_display_text_or_dash(latest.get('evidence_source'))}",
                f"窗口：{_display_text_or_dash(latest.get('window_end'))}",
                f"更新：{_display_text_or_dash(latest.get('generated_at'))}",
            ]
            st.caption("fair25d 研究证据（" + "；".join(latest_parts) + "）")
            st.caption(
                "选股可执行机会边界(风格期·5万)使用每日真实 selector 输出；"
                "RL槽位可执行机会边界(风格期·5万)只使用同日"
                "模型实际看见的槽位。两者均复用同一 fair25d 冻结身份，并按每个 trader"
                "独立5万元标准席位、正式单票/总敞口/一手/费用约束，以及冻结 selector"
                "标签对应的持有期计算。槽位/候选边界收益比是两种事后边界收益的比值；"
                "实际槽位优先保留已有持仓，可能包含当天候选之外的股票，两个集合不保证包含关系，"
                "比率可能超过100%，不能当作覆盖概率或投影损失。低值不能单独证明投影错误或应该扩槽，"
                "必须结合rank IC、TopK和排名分段收益。"
                "RL入选固定持有收益用于展示正式RL serving正目标股票按同一风格期"
                "固定持有后的费后结果，可直接与旁边的RL槽位可执行机会边界比较。"
                "绝对收益为负不能单独判断选股或RL需要优化；只有在同日、同持有期、"
                "同可交易范围下弱于市场/候选池基准，才支持对应优化结论。"
                "当前冠军晋级时间追溯能力冠军的原始训练manifest；V11等价迁移或恢复时间不冒充晋级时间。"
                "该边界不读取生产动态权重，也不证明当时能够"
                "识别赢家，也不代表RL可学习收益。训练提醒只做选股、候选投影、"
                "是否进入分层归因；事后机会边界、固定持有和边界收益比只展示诊断，"
                "不得单独把责任归给selector或RL，"
                "不会自动改权重、下单或启动训练。"
            )
            st.dataframe(
                _style_fair25d_evidence_rows(_as_dict_rows(research_rows)),
                width="stretch",
                hide_index=True,
            )
        else:
            plan_rows = _as_dict_rows(readout.get("plan_rows"))
            if plan_rows:
                st.caption("本计划生成时采用的权重")
                st.dataframe(plan_rows, width="stretch", hide_index=True)

    def _render_funding_status_section(self, full_plan: JsonDict) -> None:
        title_col, note_col = st.columns(2)
        with title_col:
            st.markdown("### 💰 资金状况")
        with note_col:
            st.markdown(
                "<div style='font-size:0.85rem;color:#6b7280;padding-top:0.55rem;'>左边是 4 个 Trader 的原始计划意图，只做对照；右边是当前正式系统实际采用的账户资金与计划。</div>",
                unsafe_allow_html=True,
            )
        portfolio = _as_dict(full_plan.get("portfolio"))
        portfolio_snapshot_available = bool(portfolio.get("_snapshot_available"))
        compare_view = _build_trader_raw_plan_compare_view(full_plan)

        if isinstance(compare_view, dict) and compare_view.get("available"):
            raw_layer = _as_dict(compare_view.get("raw_layer"))
            formal_layer = _as_dict(compare_view.get("formal_layer"))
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
                raw_ratio = _float_or_zero(raw_layer.get("position_ratio"))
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
                per_trader_rows = _as_dict_rows(raw_layer.get("per_trader_rows"))
                if per_trader_rows:
                    st.table(
                        [
                            {
                                "席位": str(row.get("trader") or ""),
                                "计划总仓位": _format_ratio_metric(row.get("raw_target_gross")),
                                "股票数": _int_or_default(row.get("raw_symbol_count")),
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
                formal_ratio = _float_or_zero(formal_layer.get("position_ratio"))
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

            ordered_raw_rows = sorted(
                _as_dict_rows(raw_layer.get("rows")),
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
                                (str(_lookup_stock_name_for_ui(row.get("symbol"), name_map) or "").strip() + " ") if str(_lookup_stock_name_for_ui(row.get("symbol"), name_map) or "").strip() else ""
                            )
                            + str(row.get("symbol") or ""),
                            "归属席位": str(row.get("owner_trader_human") or row.get("owner_trader") or ""),
                            "信号来源席位": str(row.get("source_traders_human") or row.get("source_traders") or ""),
                            "采纳情况": _humanize_plan_adoption_status(
                                raw_target=row.get("raw_target_position"),
                                formal_target=row.get("formal_target_position"),
                            ),
                            "原始计划仓位": _format_ratio_metric(row.get("raw_target_position")),
                            "最终采用仓位": _format_ratio_metric(row.get("formal_target_position")),
                            "计划金额": _format_money_metric(row.get("implied_value")),
                            "调整原因": str(row.get("override_reason_human") or row.get("override_reason") or ""),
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

        current_ratio = _float_or_zero(portfolio.get("current_position_ratio"))
        if portfolio_snapshot_available:
            st.progress(current_ratio, text=f"当前仓位: {current_ratio:.1%}")
        else:
            st.warning("当前仓位暂缺。账户快照缺失或状态异常，不能把缺快照误读成空仓或零资金。")

    def _render_plan(self, full_plan: JsonDict):
        """渲染完整的交易计划

        Args:
            full_plan: 包含完整信息的计划字典
        """
        st.markdown(
            """
            <style>
            .trading-plan-detail-font-tuning {
                display: none;
            }
            div[data-testid="stCaptionContainer"],
            div[data-testid="stMarkdownContainer"] p,
            div[data-testid="stDataFrame"] div,
            div[data-testid="stDataFrame"] *,
            div[data-testid="stTable"] table,
            div[data-testid="stTable"] th,
            div[data-testid="stTable"] td {
                font-size: 18px !important;
                line-height: 1.5;
            }
            div[data-testid="stDataFrame"] [role="gridcell"],
            div[data-testid="stDataFrame"] [role="columnheader"] {
                font-size: 18px !important;
                line-height: 1.5;
            }
            </style>
            <div class="trading-plan-detail-font-tuning"></div>
            """,
            unsafe_allow_html=True,
        )
        st.subheader("📊 交易计划详情")

        # 基本信息
        snapshot_date_label = str(full_plan["date"])
        execution_date_label = str(full_plan.get("display_date") or full_plan["date"])
        generated_at_label = str(full_plan.get("generated_at") or "生成时间缺失")
        source_as_of_date = str(full_plan.get("source_as_of_date") or "").strip()
        summary_line = (
            f"计划快照日：{snapshot_date_label}｜预计执行日：{execution_date_label}｜"
            f"生成时间：{generated_at_label}"
        )
        if source_as_of_date:
            summary_line += f"｜数据快照日：{source_as_of_date}"
        st.caption(summary_line)

        candidate_snapshot = _resolve_plan_stock_selection_snapshot(full_plan)
        if bool(candidate_snapshot.get("has_date_mismatch")):
            st.warning(
                "计划目录日期与计划内数据快照日不一致："
                f"目录={candidate_snapshot.get('directory_as_of_date') or '-'}，"
                f"快照={candidate_snapshot.get('plan_metadata_as_of_date') or '-'}。"
                "候选栏已按计划内快照日读取，请核对计划落盘来源。"
            )

        st.markdown("### 传统业务")
        self._render_current_holdings_vs_plan_section(full_plan)
        self._render_team_gate_weight_strategy(full_plan)
        self._render_ai_trading_decision_comparison(full_plan)
        st.caption("上面的传统业务与 AI 业务线已按同一结构展示；开盘前总览和其他低频诊断按需展开。")
        show_low_priority_sections = st.checkbox(
            "显示开盘前总览和低频诊断",
            value=False,
            key=f"trading_plan_show_low_priority_sections_{self._plan_section_key_suffix(full_plan)}",
            help="默认先显示当前持仓、计划订单和候选摘要；勾选后再渲染开盘前总览、长期记忆、仓位原因和只读证据。",
        )
        if show_low_priority_sections is True:
            self._render_low_priority_plan_sections(full_plan)

    def _render_ai_trading_decision_comparison(self, full_plan: JsonDict) -> None:
        """Render the optional exact-date A-track view without affecting the formal plan."""
        try:
            research_view = _resolve_ai_trading_decision_research_view(full_plan)
        except TRADING_PLAN_UI_RECOVERABLE_EXCEPTIONS as exc:
            logger.warning("AI trading-decision research view unavailable: %s", exc)
            return
        from zui.pages.trading_plan_page_modules.trading_plan_page_readonly_panels import (
            as_streamlit_like,
            render_ai_trading_decision_comparison_panel,
        )

        # F 页面按来源快照日加载计划，但 A 账户事实按实际执行日封存。
        # 使用 resolver 已确认的执行日，避免把不同交易日的账户快照与计划拼在一起。
        account_as_of_date = str(
            research_view.get("execution_date")
            or full_plan.get("display_date")
            or full_plan.get("source_as_of_date")
            or full_plan.get("date")
            or ""
        ).strip()

        account_readout = _load_ai_account_readout(
            requested_as_of_date=account_as_of_date
        )
        continuity_readout = None
        if (
            str(research_view.get("status") or "").strip().lower()
            in {"ready", "no_ai_plan"}
            and account_readout.get("status") == "history_missing"
        ):
            plan_date = str(research_view.get("as_of_date") or "").strip()
            if plan_date:
                continuity_readout = _load_ai_account_readout(
                    requested_as_of_date=plan_date
                )

        render_ai_trading_decision_comparison_panel(
            st=as_streamlit_like(st),
            research_view=research_view,
            account_readout=account_readout,
            continuity_readout=continuity_readout,
            order_rows=[
                {
                    **row,
                    "owner_trader_label": _humanize_trader_label(
                        row.get("owner_trader") or "-"
                    ),
                }
                for row in _build_executable_order_summary_rows(
                    _as_dict(research_view.get("selected_plan"))
                )
            ]
            if str(research_view.get("status") or "").strip().lower()
            == "ready"
            else [],
            humanize_trader=_humanize_trader_label,
            style_order_rows=_style_action_order_rows,
            load_stock_name_map_for_ui=_load_stock_name_map_for_ui,
            lookup_stock_name_for_ui=_lookup_stock_name_for_ui,
        )

    def _render_ai_account_snapshot(self, full_plan: JsonDict) -> None:
        """在正式计划之后展示 A 轨隔离账户的只读连续状态。"""
        from zui.pages.trading_plan_page_modules.trading_plan_page_readonly_panels import (
            as_streamlit_like,
            render_ai_account_snapshot_panel,
        )

        render_ai_account_snapshot_panel(
            st=as_streamlit_like(st),
            readout=_load_ai_account_readout(
                requested_as_of_date=str(
                    full_plan.get("source_as_of_date") or full_plan.get("date") or ""
                )
            ),
            load_stock_name_map_for_ui=_load_stock_name_map_for_ui,
            lookup_stock_name_for_ui=_lookup_stock_name_for_ui,
        )

    def _render_low_priority_plan_sections(self, full_plan: JsonDict) -> None:
        """渲染低频详情区；仅在按需展开后执行，避免拖慢交易计划首屏。"""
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
        full_plan: JsonDict,
        market_breadth_crosscheck: JsonDict | None = None,
        stable_env_shadow: JsonDict | None = None,
        sector_env_validation: JsonDict | None = None,
    ) -> None:
        """默认展示开盘前最关键的环境、板块和仓位事实。"""
        readout = _build_opening_overview_readout(
            full_plan=full_plan,
            market_breadth_crosscheck=market_breadth_crosscheck,
            stable_env_shadow=stable_env_shadow,
            sector_env_validation=sector_env_validation,
        )
        market = _as_dict(readout.get("market"))
        budget = _as_dict(readout.get("budget"))
        trader_rows = _as_list(readout.get("trader_rows"))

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

        st.write("市场方向（指数/行业/个股）=" + str(market.get("directions") or "-/-/-") + "；个股上涨占比=" + str(market.get("breadth") or "-"))
        market_status = str(market.get("status") or "").strip().lower()
        market_reason = str(market.get("reason") or "").strip()
        if market_status and market_status != "success":
            st.warning(f"市场环境主证据不可用：状态={_humanize_common_status(market_status)}" + (f"；原因={market_reason}" if market_reason else "") + "。这不是震荡/中性，而是缺证据或失败。")

        b1, b2, b3 = st.columns(3)
        with b1:
            st.metric("计划目标仓位", str(budget.get("target_gross_exposure") or "-"))
        with b2:
            st.metric("计划预算后仓位", str(budget.get("total_exposure_after") or "-"))
        with b3:
            st.metric("未分配仓位", str(budget.get("remaining_unallocated") or "-"))
        st.caption('说明：这里的仓位是"今天计划想把组合调到多少"，不是"当前已经持有多少"。当前真实持仓请看上面的"当前持仓"区块。')
        st.caption('说明：下表里的"今日归属信号"表示今天哪些候选/信号被分给该 Trader 负责，不等于账户已经持有这些股票；真实持股请只看"当前持仓数"和上方"当前持仓"区块。')

        if trader_rows:
            st.markdown("**Trader 今日可用席位**")
            st.table(trader_rows)
        else:
            st.info("当前计划未提供 Trader 席位快照；请展开下方证据区查看 team_seat_budget / seat_state_snapshot 是否缺失。")

    def _render_experience_readout(self, full_plan: JsonDict) -> None:
        """渲染长期记忆提醒与滚动质量摘要（只读）。"""
        warnings = _as_list(full_plan.get("active_experience_warnings"))
        strategy_quality = _as_dict(full_plan.get("strategy_quality"))
        if not warnings and not strategy_quality:
            return
        summary = _as_dict(strategy_quality.get("summary"))

        st.markdown("#### 🧠 长期记忆与复盘提醒")
        st.caption("说明：这里只读展示 `review_memory / strategy_quality` 的长期记忆结果，不会自动改今日交易计划。")
        display = _build_trading_plan_experience_display(full_plan)
        if summary:
            c1, c2, c3 = st.columns(3)
            with c1:
                st.metric("样本案卷数", _int_or_default(summary.get("case_count")))
            with c2:
                st.metric("高频问题类型", _int_or_default(summary.get("issue_type_count")))
            with c3:
                st.metric(
                    "当前首要修复点",
                    _display_text_or_dash(summary.get("primary_focus_summary") or summary.get("primary_focus_code")),
                )
        if str(display.get("lane_priority_line") or "").strip():
            st.write(str(display.get("lane_priority_line") or ""))
        if str(display.get("primary_focus_line") or "").strip():
            st.write(str(display.get("primary_focus_line") or ""))
        if str(display.get("warning_header") or "").strip():
            st.write(str(display.get("warning_header") or ""))
            for line in _as_list(display.get("warning_lines")):
                st.write(str(line))
        if str(display.get("source_caption") or "").strip():
            st.caption(str(display.get("source_caption") or ""))

    def _render_pending_research_sections(
        self,
        *,
        full_plan: JsonDict,
        stable_env_shadow: JsonDict | None = None,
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
                sector_resonance = _as_dict(shadow.get("sector_resonance"))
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

    def _render_plan_detail_sections(self, full_plan: JsonDict) -> None:
        """默认先展示最常看的仓位原因，证据与诊断折叠按需展开。"""
        self._render_position_sizing_reason_sheet(full_plan)
        with st.expander("📚 只读证据与诊断", expanded=False):
            st.caption("这里只保留与当天计划直接相关的只读证据；RL 研究/治理读板已迁往 `RL研究专项`。")
            self._render_plan_evidence(full_plan)

    @staticmethod
    def _plan_section_key_suffix(full_plan: JsonDict) -> str:
        source = _as_dict(full_plan.get("_source"))
        raw = "|".join(
            [
                str(full_plan.get("date") or ""),
                str(full_plan.get("generated_at") or ""),
                str(source.get("plan_path") or ""),
                str(source.get("source_kind") or ""),
            ]
        )
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]

    def _render_plan_evidence(self, full_plan: JsonDict) -> None:
        """渲染证据字段(只读展示, 不参与交易语义生成)。

        目标：默认展示'人类可读摘要'，原始 JSON 仅在需要时展开查看，避免用户感知为'代码'。

        说明：实现已下沉到 trading_plan_page_modules/，此处保留稳定入口。
        """

        from zui.pages.trading_plan_page_modules.trading_plan_page_evidence_renderers import (
            render_plan_evidence as _impl,
        )

        return _impl(full_plan=full_plan, expected_trader_types=_EXPECTED_TRADER_TYPES)

    def _render_position_sizing_reason_sheet(self, full_plan: JsonDict) -> None:
        from zui.pages.trading_plan_page_modules.trading_plan_page_evidence_renderers import (
            render_position_sizing_reason_sheet as _impl,
        )

        return _impl(full_plan=full_plan)

    def _group_orders_by_action(self, orders: JsonRows) -> dict[str, JsonRows]:
        """按操作类型分组订单

        Args:
            orders: 订单列表

        Returns:
            按操作类型分组的订单字典
        """
        grouped: dict[str, JsonRows] = {
            "CLEAR": [],
            "REDUCE": [],
            "ADD": [],
            "NEW": [],
            "HOLD": [],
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
        from zui.pages.trading_plan_page_modules.trading_plan_page_order_renderers import (
            render_orders_by_action as _impl,
        )

        return _impl(
            orders_by_action=orders_by_action,
            load_stock_name_map_for_ui=_load_stock_name_map_for_ui,
            lookup_stock_name_for_ui=_lookup_stock_name_for_ui,
        )

    def _render_order_card(
        self,
        order: JsonDict,
        config: dict[str, str],
        *,
        name_map: dict[str, str] | None = None,
    ):
        """渲染单个订单卡片。"""
        from zui.pages.trading_plan_page_modules.trading_plan_page_order_renderers import (
            render_order_card as _impl,
        )

        return _impl(
            order=order,
            config=config,
            name_map=name_map,
            lookup_stock_name_for_ui=_lookup_stock_name_for_ui,
        )

    def _render_export_options(self, full_plan: JsonDict):
        """渲染导出选项

        Args:
            full_plan: 完整计划
        """
        from zui.pages.trading_plan_page_modules.trading_plan_page_exporters import (
            render_export_options as _impl,
        )

        return _impl(full_plan=full_plan)

    def _export_as_text(self, full_plan: JsonDict) -> str:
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

    def _export_as_csv(self, full_plan: JsonDict) -> str:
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
        from zui.pages.trading_plan_page_modules.trading_plan_page_readonly_panels import (
            as_streamlit_like,
            render_workflow_history_section as _impl,
        )

        return _impl(
            st=as_streamlit_like(st),
            today=datetime.now().date(),
            workflow_plan_root=self._workflow_plan_root(),
            build_today_workflow_plan_status=_build_today_workflow_plan_status,
            load_workflow_plans_index=self._load_workflow_plans_index,
            load_workflow_plan=self._load_workflow_plan,
            build_view_plan_from_raw_plan=_build_view_plan_from_raw_plan,
            render_plan=self._render_plan,
        )

    def _render_trade_gate_pre_execution_summary(self) -> None:
        from zui.pages.trading_plan_page_modules.trading_plan_page_readonly_panels import (
            as_streamlit_like,
            render_trade_gate_pre_execution_summary as _impl,
        )

        return _impl(
            st=as_streamlit_like(st),
            snapshot=_load_trade_gate_pre_execution_snapshot(),
            humanize_trade_gate_decision=_humanize_trade_gate_decision,
            humanize_yes_no=_humanize_yes_no,
        )

    def _render_latest_stock_selection_summary(self) -> None:
        from zui.pages.trading_plan_page_modules.trading_plan_page_readonly_panels import (
            as_streamlit_like,
            render_latest_stock_selection_summary as _impl,
        )

        return _impl(
            st=as_streamlit_like(st),
            expected_trader_types=_EXPECTED_TRADER_TYPES,
            snapshot=_load_latest_stock_selection_snapshot(),
            load_stock_name_map_for_ui=_load_stock_name_map_for_ui,
        )

    def _render_trader_top3_candidates_summary(self, *, as_of_date: str) -> None:
        from zui.pages.trading_plan_page_modules.trading_plan_page_readonly_panels import (
            as_streamlit_like,
            render_trader_top3_candidates_summary as _impl,
        )

        return _impl(
            st=as_streamlit_like(st),
            expected_trader_types=_EXPECTED_TRADER_TYPES,
            snapshot=_load_stock_selection_snapshot_for_date(as_of_date) or {},
            load_stock_name_map_for_ui=_load_stock_name_map_for_ui,
        )


# 页面工厂函数
def create_trading_plan_page() -> TradingPlanPage:
    """创建交易计划页面实例

    Returns:
        TradingPlanPage实例
    """
    return TradingPlanPage()
