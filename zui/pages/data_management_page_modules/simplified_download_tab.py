#!/usr/bin/env python3
"""
文件路径：zui/pages/data_management_page_modules/simplified_download_tab.py
文件名：simplified_download_tab.py
文件职责：渲染 Web UI 简化数据下载标签页，并对接统一数据下载服务。

基于新的统一数据下载服务，提供简洁高效的下载管理界面。

核心功能：
1. 当日数据更新按钮（自动/手动触发）
2. 近3年数据下载（可自定义年数）
3. 下载历史记录
"""

import json
import time
from pathlib import Path
from typing import TypedDict

import streamlit as st

from share.types import DataType
from zinfra.logging import get_logger
from zui.services.data_download_operations import DataDownloadWebService, get_web_service

try:
    from config.data_download_config import (
        D_STAGE_INITIAL_DOWNLOAD_OPTIONAL_TYPES as _imported_initial_download_optional_types,
        D_STAGE_INITIAL_DOWNLOAD_SAFE_TYPES as _imported_initial_download_safe_types,
        DAILY_UPDATE_DATA_TYPES as _imported_daily_update_data_types,
        MONTHLY_UPDATE_DATA_TYPES as _imported_monthly_update_data_types,
        QUARTERLY_UPDATE_DATA_TYPES as _imported_quarterly_update_data_types,
    )
except (ImportError, RuntimeError, TypeError, ValueError, AttributeError):
    _INITIAL_DOWNLOAD_OPTIONAL_TYPES: object = None
    _INITIAL_DOWNLOAD_SAFE_TYPES: object = None
    _DAILY_UPDATE_DATA_TYPES: object = None
    _MONTHLY_UPDATE_DATA_TYPES: object = None
    _QUARTERLY_UPDATE_DATA_TYPES: object = None
else:
    _INITIAL_DOWNLOAD_OPTIONAL_TYPES = _imported_initial_download_optional_types
    _INITIAL_DOWNLOAD_SAFE_TYPES = _imported_initial_download_safe_types
    _DAILY_UPDATE_DATA_TYPES = _imported_daily_update_data_types
    _MONTHLY_UPDATE_DATA_TYPES = _imported_monthly_update_data_types
    _QUARTERLY_UPDATE_DATA_TYPES = _imported_quarterly_update_data_types

logger = get_logger(__name__)
_INITIAL_DOWNLOAD_PENDING_KEY = "initial_download_submit_pending"
_INITIAL_DOWNLOAD_DISABLE_UNTIL_KEY = "initial_download_disable_until_ts"
_INITIAL_DOWNLOAD_SUBMIT_LOCK_SECONDS = 30.0
SIMPLIFIED_DOWNLOAD_UI_RECOVERABLE_EXCEPTIONS = (
    ImportError,
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)
_RETIRED_DOWNLOAD_UI_DATA_TYPES = {"index_minute_30m"}
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class _DownloadSummaryRow(TypedDict):
    data_type: str
    success: int
    failed: int
    partial: int
    total: int


def _dict_or_empty(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _dict_or_none(value: object) -> JsonDict | None:
    if not isinstance(value, dict):
        return None
    return _dict_or_empty(value)


def _json_rows(value: object) -> JsonRows:
    if not isinstance(value, list):
        return []
    return [_dict_or_empty(row) for row in value if isinstance(row, dict)]


def _int_or_zero(value: object) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if not isinstance(value, (float, str, bytes, bytearray)):
        return 0
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


@st.cache_data(ttl=300, show_spinner=False)
def _cached_check_need_initial_download():
    """缓存初始下载需求检查结果（遍历 12 个数据类型元数据，5 分钟 TTL）。"""
    web_service = get_web_service()
    return web_service.check_need_initial_download()


@st.cache_data(ttl=120, show_spinner=False)
def _cached_get_download_history(days: int = 7):
    """缓存下载历史查询结果（2 分钟 TTL）。"""
    web_service = get_web_service()
    return web_service.get_download_history(days=days)


@st.cache_data(ttl=60, show_spinner=False)
def _cached_get_focus_data_alerts():
    """缓存下载监控重点提醒（1 分钟 TTL）。"""
    web_service = get_web_service()
    return web_service.get_focus_data_alerts()


def _format_date_range(date_range: object) -> str:
    if isinstance(date_range, (list, tuple)) and len(date_range) == 2:
        start, end = date_range
        if start and end:
            return f"{start} ~ {end}"
    return "未知"


def _format_list(items: object, *, limit: int = 8) -> str:
    if not isinstance(items, (list, tuple)):
        return "未知"
    values = [str(x) for x in items if x and not _is_retired_download_ui_data_type(x)]
    if not values:
        return "无"
    if len(values) <= limit:
        return ", ".join(values)
    remain = len(values) - limit
    return ", ".join(values[:limit]) + f", ...(+{remain})"


def _data_type_value(data_type: object) -> str:
    value = getattr(data_type, "value", data_type)
    return str(value)


def _format_active_download_hint(status: JsonDict) -> str:
    modes = _format_list(status.get("modes") or [], limit=4)
    data_types = _format_list(status.get("data_types") or [], limit=6)
    task_count = _int_or_zero(status.get("task_count"))
    return f"后台有 {task_count} 个正式下载任务在跑；模式：{modes}；数据类型：{data_types}"


def _is_retired_download_ui_data_type(value: object) -> bool:
    return str(value or "").strip().lower() in _RETIRED_DOWNLOAD_UI_DATA_TYPES


def _filter_retired_download_detail_rows(details: object) -> JsonRows:
    rows: JsonRows = []
    for detail in _json_rows(details):
        data_type = detail.get("type", detail.get("data_type"))
        if _is_retired_download_ui_data_type(data_type):
            continue
        rows.append(detail)
    return rows


def _filter_retired_download_summary(summary: object) -> JsonDict:
    out = _dict_or_empty(summary)
    data_types = out.get("data_types") or []
    if isinstance(data_types, list):
        out["data_types"] = [dt for dt in data_types if not _is_retired_download_ui_data_type(dt)]

    raw_by_type = out.get("by_type")
    by_type = raw_by_type if isinstance(raw_by_type, dict) else {}
    filtered_by_type = {
        str(data_type): _dict_or_empty(counts)
        for data_type, counts in by_type.items()
        if isinstance(counts, dict) and not _is_retired_download_ui_data_type(data_type)
    }
    if filtered_by_type:
        out["by_type"] = filtered_by_type
        out["total_rows"] = sum(_int_or_zero(counts.get("total")) for counts in filtered_by_type.values())
        out["failed_rows"] = sum(_int_or_zero(counts.get("failed")) for counts in filtered_by_type.values())
    elif by_type:
        out["by_type"] = {}
        out["total_rows"] = 0
        out["failed_rows"] = 0
    return out


def _render_focus_data_alerts(alerts: object) -> None:
    rows = _json_rows(alerts)
    if not rows:
        return

    st.markdown("#### 重点数据提醒")
    for row in rows:
        title = str(row.get("title") or row.get("data_type") or "重点数据")
        message = str(row.get("message") or "").strip()
        if str(row.get("level") or "").strip().lower() == "error":
            st.error(f"🔴 {title}：{message}")
        else:
            st.warning(f"🟡 {title}：{message}")
        if bool(row.get("readonly")):
            st.caption("说明：这是只读数据提醒，当前不会直接改变正式交易计划或主任务成功判定。")
        else:
            st.caption("说明：这是主数据链提醒。即使主任务显示完成，也不能把这里的连续缺失当作正常。")


def _compute_initial_download_submit_state(
    runtime_status: JsonDict | None,
    *,
    pending_submit: bool,
    receipt: JsonDict | None,
    now_ts: float | None = None,
    disable_until_ts: float | None = None,
    selected_type_values: list[str] | None = None,
) -> JsonDict:
    """计算初始化下载按钮状态。

    业务语义：
    - 只要后台已有正式活跃下载，按钮必须锁定；
    - 用户刚点完提交、但 scheduler 还没来得及落 active 快照时，也必须先锁定，避免误点重复提交；
    - 若收到 skipped/failed 回执，则解除这把「本地锁」，让用户能根据回执重新操作。
    """

    status = runtime_status if isinstance(runtime_status, dict) else {}
    receipt_status = ""
    if isinstance(receipt, dict):
        receipt_status = str(receipt.get("status") or "").strip().lower()
    now_value = float(now_ts if now_ts is not None else time.time())
    submit_disable_until = float(disable_until_ts or 0.0)

    if bool(status.get("has_active_download")):
        return {
            "disabled": True,
            "state": "active_download",
            "help": "后台已有正式下载任务在跑，先等这一轮完成，避免同类型数据重复下载。",
        }

    if pending_submit:
        if receipt_status in {"failed", "skipped"}:
            if submit_disable_until > now_value:
                remaining = int((submit_disable_until - now_value) + 0.999)
                return {
                    "disabled": True,
                    "state": f"{receipt_status}_cooldown",
                    "help": f"上一次提交未进入执行态，但按钮仍保留短暂冷却（约剩 {remaining} 秒），避免连续误点。",
                }
            return {
                "disabled": False,
                "state": receipt_status,
                "help": "上一次提交没有进入执行态，可根据回执信息决定是否重新提交。",
            }
        if receipt_status == "accepted":
            return {
                "disabled": True,
                "state": "accepted_waiting_start",
                "help": "请求已被正式受理，正在等待 scheduler 进入运行态。",
            }
        if submit_disable_until > now_value:
            remaining = int((submit_disable_until - now_value) + 0.999)
            return {
                "disabled": True,
                "state": "submit_cooldown",
                "help": f"请求已提交，按钮先锁定（约剩 {remaining} 秒），避免重复点击。",
            }
        return {
            "disabled": True,
            "state": "waiting_receipt",
            "help": "请求已提交，正在等待 scheduler 回执，先不要重复点击。",
        }

    if selected_type_values is not None and not selected_type_values:
        return {
            "disabled": True,
            "state": "no_data_types_selected",
            "help": "至少选择一种数据类型后才能提交下载。",
        }

    return {
        "disabled": False,
        "state": "idle",
        "help": "提交正式初始下载请求（由 scheduler 容器后台执行）",
    }


def _read_initial_download_receipt() -> JsonDict | None:
    rid = str(st.session_state.get("initial_download_request_id") or "").strip()
    if not rid:
        return None
    try:
        from zui.services.data_management_operations import (
            try_read_task_request_receipt,
        )

        return _dict_or_none(try_read_task_request_receipt(request_id=rid))
    except (ImportError, OSError, ValueError):
        logger.debug("read initial download receipt failed", exc_info=True)
        return None


def _render_download_batch_summary(*, title: str, summary: object, show_window_anchor: bool = False) -> None:
    """渲染"批量下载完成态摘要"（只做可读性展示，不输出原始 dict/json）。"""
    summary = _filter_retired_download_summary(summary)
    total_rows = _int_or_zero(summary.get("total_rows"))
    if total_rows <= 0:
        return

    failed_rows = _int_or_zero(summary.get("failed_rows"))
    date_count = _int_or_zero(summary.get("date_count"))
    date_range = _format_date_range(summary.get("date_range"))
    raw_data_types = summary.get("data_types") or []
    data_types = raw_data_types if isinstance(raw_data_types, list) else []

    st.markdown(f"#### 📦 {title}")
    if show_window_anchor is True:
        anchor = summary.get("anchor_timestamp")
        window_minutes = _int_or_zero(summary.get("window_minutes"))
        if anchor and window_minutes > 0:
            st.caption(f"窗口：最近 {window_minutes} 分钟（锚点：{anchor}）")

    fail_rate = (failed_rows / total_rows) if total_rows > 0 else 0.0
    st.markdown("\n".join([
        f"- 日期范围：{date_range}（{date_count} 个交易日）",
        f"- 数据类型：{len(data_types)} 个（{_format_list(data_types)}）",
        f"- 状态记录：{total_rows} 条；失败：{failed_rows} 条（失败率 {fail_rate:.1%}）",
    ]))

    by_type = summary.get("by_type") or {}
    if isinstance(by_type, dict) and by_type:
        rows: list[_DownloadSummaryRow] = []
        for data_type, counts in by_type.items():
            if not isinstance(counts, dict):
                continue
            rows.append(
                {
                    "data_type": str(data_type),
                    "success": _int_or_zero(counts.get("success")),
                    "failed": _int_or_zero(counts.get("failed")),
                    "partial": _int_or_zero(counts.get("partial")),
                    "total": _int_or_zero(counts.get("total")),
                }
            )
        rows.sort(key=lambda r: (r["failed"], r["partial"], -r["success"]), reverse=True)
        if rows:
            st.table(rows)


def _render_global_versioned_ssot_status() -> None:
    """展示 global_versioned 类型的 SSOT 版本状态（不依赖任务/状态 DB，避免「看不见 macro」）。"""
    try:
        # MetadataManager stores file_path as a raw-relative path (relative to
        # trad_data/unified/raw). UI must join it to avoid false "missing file".
        raw_root = Path("trad_data") / "unified" / "raw"

        targets = [
            ("stock_basic", Path("trad_data/unified/metadata/stock_basic.meta.json")),
            ("macro", Path("trad_data/unified/metadata/macro.meta.json")),
        ]
        rows = []
        for name, meta_path in targets:
            if not meta_path.exists():
                rows.append(
                    {
                        "data_type": name,
                        "meta_exists": False,
                        "latest_version_date": None,
                        "total_versions": None,
                        "latest_file_exists": False,
                        "latest_file_size_kb": None,
                    }
                )
                continue

            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            stats = meta.get("statistics") or {}
            if not isinstance(stats, dict):
                stats = {}
            latest = stats.get("latest_version_date")
            total_versions = stats.get("total_versions")

            latest_file = None
            vi = meta.get("version_index") or {}
            if isinstance(vi, dict) and isinstance(latest, str) and latest in vi:
                entry = vi.get(latest) or {}
                if isinstance(entry, dict):
                    latest_file = entry.get("file_path")

            latest_exists = False
            latest_kb = None
            if isinstance(latest_file, str) and latest_file:
                try:
                    p0 = Path(latest_file)
                    p = p0 if p0.is_absolute() else (raw_root / p0)
                    latest_exists = p.exists()
                    if latest_exists:
                        latest_kb = round(p.stat().st_size / 1024.0, 2)
                except (OSError, ValueError):
                    latest_exists = False
                    latest_kb = None

            rows.append(
                {
                    "data_type": name,
                    "meta_exists": True,
                    "latest_version_date": latest,
                    "total_versions": total_versions,
                    "latest_file_exists": latest_exists,
                    "latest_file_size_kb": latest_kb,
                }
            )

        st.markdown("#### 🌍 Global 版本数据（SSOT 视角）")
        st.table(rows)
        st.caption("说明：这块是读取本地 SSOT（meta.json + raw 文件）得出的事实，不依赖任务状态。")
    except (OSError, UnicodeDecodeError, ValueError) as e:
        st.caption(f"⚠️ Global SSOT 状态展示失败（不影响下载功能本身）：{e}")

def _render_initial_download_progress_and_completion(web_service: DataDownloadWebService) -> None:
    """在「数据下载」页展示初始下载的进度/完成态（刷新后也可见）。

    Plan B（单调度器）约束：
    - Web/UI 进程不再内嵌启动 DataUpdateScheduler；
    - 本页只展示本地 SSOT（download_status.db + task_requests receipts）派生的事实。
    """
    try:
        # Streamlit 页面不会自动刷新；提供显式刷新按钮，避免用户误以为「卡住/不更新」。
        if st.button("🔄 刷新初始下载状态", key="refresh_initial_download_status"):
            st.rerun()

        # 1) UI 提交请求回执（若有）
        rid = str(st.session_state.get("initial_download_request_id") or "").strip()
        if rid:
            try:
                from zui.services.data_management_operations import (
                    try_read_task_request_receipt,
                )

                receipt = try_read_task_request_receipt(request_id=rid)
                st.markdown("#### 📬 初始下载请求回执（task_requests/receipts）")
                if receipt is None:
                    st.caption("尚未收到回执（可能 scheduler 尚未消费 inbox 或尚未启动）。")
                else:
                    st.write(
                        {
                            "status": receipt.get("status"),
                            "created_task_ids": receipt.get("created_task_ids"),
                            "reasons": receipt.get("reasons"),
                            "resolved": receipt.get("resolved"),
                        }
                    )
            except (ImportError, OSError, ValueError) as e:
                st.caption(f"⚠️ 回执读取失败（不影响下载本身）：{e}")

        # 2) download_status.db 聚合事实（稳定、可跨进程/重启）
        summary = web_service.status_manager.get_recent_batch_summary(window_minutes=60)
        _render_download_batch_summary(
            title="最近一次下载完成态摘要（download_status.db）",
            summary=summary,
            show_window_anchor=True,
        )
    except (AttributeError, OSError, RuntimeError, TypeError, ValueError) as e:
        st.caption(f"⚠️ 初始下载状态展示失败（不影响下载功能本身）：{e}")


@st.fragment(run_every=15)
def _render_initial_download_submit_controls(
    *,
    web_service: DataDownloadWebService,
    years: float,
    selected_type_values: list[str] | None,
) -> None:
    runtime_status = _dict_or_empty(web_service.get_active_data_download_runtime_status())
    receipt = _read_initial_download_receipt()
    now_ts = time.time()
    pending_submit = bool(st.session_state.get(_INITIAL_DOWNLOAD_PENDING_KEY))
    disable_until_ts = float(st.session_state.get(_INITIAL_DOWNLOAD_DISABLE_UNTIL_KEY) or 0.0)
    has_active_download = bool(runtime_status.get("has_active_download"))
    submit_state = _compute_initial_download_submit_state(
        runtime_status,
        pending_submit=pending_submit,
        receipt=receipt,
        now_ts=now_ts,
        disable_until_ts=disable_until_ts,
        selected_type_values=selected_type_values,
    )

    if has_active_download:
        st.session_state[_INITIAL_DOWNLOAD_PENDING_KEY] = False
        st.session_state[_INITIAL_DOWNLOAD_DISABLE_UNTIL_KEY] = 0.0
    elif pending_submit and isinstance(receipt, dict):
        receipt_status = str(receipt.get("status") or "").strip().lower()
        if receipt_status in {"failed", "skipped"}:
            if disable_until_ts <= now_ts:
                st.session_state[_INITIAL_DOWNLOAD_PENDING_KEY] = False
                st.session_state[_INITIAL_DOWNLOAD_DISABLE_UNTIL_KEY] = 0.0
    elif not submit_state.get("disabled"):
        st.session_state[_INITIAL_DOWNLOAD_PENDING_KEY] = False
        st.session_state[_INITIAL_DOWNLOAD_DISABLE_UNTIL_KEY] = 0.0

    if runtime_status.get("status") == "error" and runtime_status.get("error"):
        st.warning(f"⚠️ 活跃下载状态读取失败：{runtime_status.get('error')}")
    elif has_active_download:
        st.info(f"⏳ {_format_active_download_hint(runtime_status)}")
        active_tasks = runtime_status.get("tasks") or []
        if isinstance(active_tasks, list) and active_tasks:
            preview = []
            for item in active_tasks[:3]:
                if not isinstance(item, dict):
                    continue
                data_types = item.get("data_types")
                if isinstance(data_types, list):
                    data_types = [dt for dt in data_types if not _is_retired_download_ui_data_type(dt)]
                preview.append(
                    {
                        "task_id": item.get("task_id"),
                        "status": item.get("status"),
                        "download_mode": item.get("download_mode"),
                        "data_types": data_types,
                    }
                )
            if preview:
                st.caption(f"活跃任务预览：{preview}")
    elif submit_state.get("state") == "waiting_receipt":
        st.info("⏳ 下载请求已提交，正在等待 scheduler 回执；按钮暂时锁定，避免重复点击。")
    elif submit_state.get("state") == "accepted_waiting_start":
        st.info("⏳ 下载请求已被 scheduler 受理，正在等待进入运行态；按钮暂时锁定。")
    elif submit_state.get("state") == "submit_cooldown":
        st.info(f"⏳ {submit_state.get('help')}")
    elif submit_state.get("state") == "skipped" and isinstance(receipt, dict):
        st.warning(f"⚠️ 上一次提交被跳过：{receipt.get('reasons') or '未知原因'}")
    elif submit_state.get("state") == "failed" and isinstance(receipt, dict):
        st.error(f"❌ 上一次提交失败：{receipt.get('reasons') or '未知原因'}")
    elif submit_state.get("state") == "no_data_types_selected":
        st.warning("请至少选择一种数据类型。")

    button_help = str(submit_state.get("help") or "提交正式初始下载请求（由 scheduler 容器后台执行）")

    if st.button(
        f"📥 开始下载近{years:.2f}年数据",
        type="primary",
        width="stretch",
        key="initial_download",
        disabled=bool(submit_state.get("disabled")),
        help=button_help,
    ):
        try:
            from zui.services.data_management_operations import submit_task_request

            payload: JsonDict = {"download_mode": "initial_download", "years": float(years)}
            if selected_type_values is not None:
                payload["data_types"] = selected_type_values

            req = submit_task_request(
                request_type="data_download",
                payload=payload,
                source="ui:data_management",
            )
            rid = str(req.get("request_id") or "").strip()
            st.session_state["initial_download_request_id"] = rid
            st.session_state[_INITIAL_DOWNLOAD_PENDING_KEY] = True
            st.session_state[_INITIAL_DOWNLOAD_DISABLE_UNTIL_KEY] = time.time() + _INITIAL_DOWNLOAD_SUBMIT_LOCK_SECONDS
            st.success(f"✅ 已提交初始下载请求（request_id={rid}）")
            st.caption("说明：下载在独立 scheduler 容器后台执行；按钮会按正式活跃任务状态自动置灰/恢复。")
            st.rerun(scope="fragment")
        except SIMPLIFIED_DOWNLOAD_UI_RECOVERABLE_EXCEPTIONS as e:
            st.session_state[_INITIAL_DOWNLOAD_PENDING_KEY] = False
            st.session_state[_INITIAL_DOWNLOAD_DISABLE_UNTIL_KEY] = 0.0
            st.error(f"❌ 提交初始下载请求失败：{e}")

def render_simplified_download_tab() -> None:
    """渲染简化的数据下载标签页"""
    try:
        st.subheader("📥 数据下载管理")

        web_service = get_web_service()

        # ===== 当日数据更新 =====
        with st.expander("📅 当日数据更新", expanded=True):
            st.markdown("### 自动/手动触发当日数据更新")

            # 获取今日状态
            today_status = _dict_or_empty(web_service.get_today_status())

            col1, col2, col3, col4 = st.columns(4)

            with col1:
                status = str(today_status.get("status") or "pending")
                today_status_text = {
                    "pending": "待更新",
                    "running": "更新中",
                    "completed": "已完成",
                    "failed": "失败",
                }.get(status, "未知")

                status_color = {
                    "pending": "⏰",
                    "running": "⏳",
                    "completed": "✅",
                    "failed": "❌",
                }.get(status, "❓")

                st.metric("DB任务状态", f"{status_color} {today_status_text}")

            with col2:
                if status == "completed":
                    success_types = today_status.get("success_types", 0)
                    total_types = today_status.get("total_types", 0)
                    st.metric("完成进度", f"{success_types}/{total_types}")
                else:
                    st.metric("完成进度", "-")

            with col3:
                raw_complete_day = today_status.get("raw_audit_complete_day")
                raw_cov = _dict_or_empty(today_status.get("raw_snapshot_coverage"))
                latest_expected = raw_cov.get("latest_expected_open_date") or "-"
                if raw_complete_day:
                    st.metric("raw审计完整日", str(raw_complete_day))
                elif raw_cov.get("checked"):
                    missing_latest = _int_or_zero(raw_cov.get("missing_required_latest_expected_total"))
                    st.metric("raw审计完整日", "-", delta=f"{latest_expected} 缺 {missing_latest} 类")
                else:
                    st.metric("raw审计完整日", "-")

            with col4:
                update_time = today_status.get("update_time")
                if update_time:
                    update_time_text = str(update_time)
                    st.metric(
                        "更新时间", update_time_text[:10] if len(update_time_text) > 10 else update_time_text
                    )
                else:
                    st.metric("更新时间", "-")

            _render_focus_data_alerts(_cached_get_focus_data_alerts())

            # 手动触发按钮
            st.markdown("---")

            # 按钮状态判断
            button_disabled = status == "running"
            button_help = "正在更新中，请稍候..." if button_disabled else "手动触发当日数据更新"

            if st.button(
                "手动触发当日更新",
                type="primary",
                width="stretch",
                disabled=button_disabled,
                help=button_help,
                key="manual_daily_update",
            ):
                with st.spinner("正在提交当日更新请求（后台）..."):
                    from zui.services.data_management_operations import submit_task_request

                    req = submit_task_request(
                        request_type="data_download",
                        payload={"download_mode": "daily"},
                        source="ui:data_management",
                    )
                    rid = str(req.get("request_id") or "").strip()
                    st.session_state["daily_update_request_id"] = rid

                    st.success(f"✅ 已提交当日更新请求（request_id={rid}）")
                    st.caption(
                        "说明：实际下载在独立 scheduler 容器后台执行；本页同时展示 download_status.db "
                        "任务状态和 raw 审计事实。"
                    )
                    st.rerun()

            # 显示详细信息
            if today_status.get("db_status_overridden_by_raw_coverage"):
                st.info("DB 明细仍保留失败记录；raw 审计显示该日必需快照已完整。")

            if status == "completed" and today_status.get("details"):
                with st.expander("查看更新详情"):
                    details = _filter_retired_download_detail_rows(today_status["details"])
                    for detail in details:
                        data_type = detail.get("type", "未知")
                        detail_status = detail.get("status", "unknown")

                        if detail_status == "success":
                            records = detail.get("records", 0)
                            time = detail.get("time", "")
                            st.success(f"✅ {data_type}: {records} 条记录 ({time})")
                        else:
                            error = detail.get("error", "未知错误")
                            st.error(f"❌ {data_type}: {error}")

            st.caption(
                "💡 每交易日17:30自动触发当日数据更新；非交易日自动跳过。"
                "若上一交易日下载不完整，会在拉取今天前先补拉上一交易日；"
                "若连续两天不完整，会自动回填最近5个交易日（应急回填，无cron）。"
            )

        st.markdown("---")

        # ===== 初始数据下载（近N年） =====
        with st.expander("📊 初始数据下载", expanded=True):
            st.markdown("### 下载近N年历史数据")

            # 无论是否刷新页面，都尽力展示后台任务进度/完成态（避免「看不到是否完成」）
            _render_initial_download_progress_and_completion(web_service)
            _render_global_versioned_ssot_status()

            # 检查是否需要初始下载
            need_check = _cached_check_need_initial_download()
            need_download = need_check.get("need_download", False)
            check_status = need_check.get("status")
            if check_status == "error" and need_check.get("error"):
                st.error(f"❌ 初始下载需求检查失败: {need_check.get('error')}")
            elif check_status == "no_data":
                st.info("ℹ️ 未发现本地历史数据（no_data），需要先执行一次初始下载")

            if need_download:
                types_needing_download = need_check.get("types_needing_download")
                type_summary = (
                    ", ".join(str(item) for item in types_needing_download)
                    if isinstance(types_needing_download, list) and types_needing_download
                    else "未知"
                )
                st.warning(
                    "⚠️ 检测到部分数据不足3年，建议执行初始下载\n\n"
                    f"目标起始日期: {need_check.get('three_years_ago', '未知')}\n\n"
                    f"需要补充的数据类型: {type_summary}"
                )
            else:
                st.success("✅ 默认初始化数据类型的起始记录均已覆盖近3年")

            # 自定义年数
            col1, col2 = st.columns([2, 1])

            with col1:
                years = st.slider(
                    "选择年数",
                    min_value=0.08,  # 1个月
                    max_value=5.0,  # 5年
                    value=3.0,
                    step=0.08,
                    help="0.08 = 1个月, 0.25 = 3个月, 1.0 = 1年",
                )

                # 显示对应的月数
                months = int(years * 12)
                st.caption(f"约 {months} 个月")

            with col2:
                # 预估时间和数据量
                days_count = int(years * 250)  # 每年约250个交易日
                estimated_minutes = days_count * 2  # 每天约2分钟

                st.metric("预估交易日", f"{days_count} 天")
                st.metric("预估时间", f"{estimated_minutes} 分钟")

            # 数据类型选择（可选，用于精确补齐缺口）
            try:
                optional_types = _INITIAL_DOWNLOAD_OPTIONAL_TYPES
                safe_types = _INITIAL_DOWNLOAD_SAFE_TYPES
                daily_types = _DAILY_UPDATE_DATA_TYPES
                monthly_types = _MONTHLY_UPDATE_DATA_TYPES
                quarterly_types = _QUARTERLY_UPDATE_DATA_TYPES
                if not isinstance(optional_types, list):
                    raise ImportError("config.data_download_config unavailable")
                if not isinstance(safe_types, list):
                    raise ImportError("config.data_download_config unavailable")
                if not isinstance(daily_types, list):
                    raise ImportError("config.data_download_config unavailable")
                if not isinstance(monthly_types, list):
                    raise ImportError("config.data_download_config unavailable")
                if not isinstance(quarterly_types, list):
                    raise ImportError("config.data_download_config unavailable")

                default_types = (
                    [
                        dt
                        for dt in daily_types
                        if dt not in optional_types
                    ]
                    + monthly_types
                    + quarterly_types
                    + safe_types
                )
                all_types = default_types + optional_types + [DataType.STOCK_TECHNICAL]
                all_type_values = list(dict.fromkeys([_data_type_value(dt) for dt in all_types]))
                default_type_values = list(dict.fromkeys([_data_type_value(dt) for dt in default_types]))
                selected_type_values = st.multiselect(
                    "选择要下载的数据类型（可选）",
                    options=all_type_values,
                    default=default_type_values,
                    help=(
                        "用于精确补齐缺口（例如仅补齐 fund_data 或新增的 stk_limit）。"
                        "默认全选；monthly 的 global_versioned（如 stock_basic/macro）"
                        "不按交易日循环下载。`cyq_perf` 若勾选，当前按基础股票池初始化下载，"
                        "不是全市场一键全量。"
                    ),
                    key="initial_download_data_types",
                )
                st.caption(
                    "补充说明：当前已开放 `moneyflow_ind_ths / moneyflow_cnt_ths` 的通用初始化下载；"
                    "`cyq_perf` 现支持在 UI 中显式勾选，但业务语义是「基础股票池 + 你选择的时间范围」"
                    "的初始化下载，默认不自动全选，也不是全市场一键全量。"
                )
            except (ImportError, RuntimeError, TypeError, ValueError, AttributeError):
                selected_type_values = None

            _render_initial_download_submit_controls(
                web_service=web_service,
                years=float(years),
                selected_type_values=list(selected_type_values) if selected_type_values is not None else None,
            )

            # 进度/完成态展示已统一收敛到：download_status.db + task_requests receipts（Plan B）。


            st.caption(
                "💡 首次运行建议下载近3年数据，后续通过当日更新维护；"
                "如发现少量缺口，建议用「初始数据下载」选择很小时间范围补齐（避免引入复杂缺口计算）。"
            )
            st.caption("💡 当前页面会每 5 秒自动同步一次正式下载活跃状态；页面开着时不需要手工刷新按钮可用性。")

        st.markdown("---")

        # ===== 下载历史 =====
        with st.expander("📋 下载历史记录"):
            st.markdown("### 最近7天的下载历史")

            # 获取下载历史
            history = _cached_get_download_history(days=7)

            if not history:
                st.info("暂无下载历史记录")
            else:
                # fail-fast(显式)：若 WebService 发生错误，history 会包含 status=error 记录
                if any(r.get("status") == "error" for r in history):
                    first_err: dict[str, object] = next(
                        (r for r in history if r.get("status") == "error"),
                        {},
                    )
                    if first_err.get("error"):
                        st.error(f"❌ 获取下载历史失败: {first_err.get('error')}")
                for record in history:
                    date = record.get("date", "未知")
                    status = record.get("status", "unknown")
                    updated = record.get("updated", False)
                    effective_status = record.get("effective_data_status") or status
                    effective_updated = bool(record.get("effective_updated"))

                    status_icon = "✅" if effective_updated else "⏰"

                    with st.expander(f"{status_icon} {date}", expanded=False):
                        col1, col2, col3 = st.columns(3)

                        with col1:
                            st.write(f"**DB任务状态**: {status}")
                            st.write(f"**DB已更新**: {'是' if updated else '否'}")

                        with col2:
                            trigger_type = record.get("trigger_type", "未知")
                            update_time = record.get("update_time", "未知")
                            st.write(f"**触发方式**: {trigger_type}")
                            st.write(f"**更新时间**: {update_time}")

                        with col3:
                            raw_day = record.get("raw_audit_complete_day") or "-"
                            st.write(f"**有效数据状态**: {effective_status}")
                            st.write(f"**raw审计完整日**: {raw_day}")
                            if record.get("db_status_overridden_by_raw_coverage"):
                                st.caption("DB 失败明细已保留；raw 文件事实已完整。")

                        # 显示详情
                        details = _filter_retired_download_detail_rows(record.get("details", []))
                        if details:
                            st.markdown("**详细结果：**")
                            for detail in details:
                                data_type = detail.get("type", "未知")
                                detail_status = detail.get("status", "unknown")

                                if detail_status == "success":
                                    records = detail.get("records", 0)
                                    st.success(f"{data_type}: {records} 条记录")
                                else:
                                    error = detail.get("error", "未知错误")
                                    st.error(f"{data_type}: {error}")

            st.caption("💡 显示最近7个交易日的下载历史")

    except SIMPLIFIED_DOWNLOAD_UI_RECOVERABLE_EXCEPTIONS as e:
        logger.error("渲染简化下载标签页失败: %s", e, exc_info=True)
        st.error(f"❌ 页面渲染失败: {str(e)}")


# 导出
__all__ = ["render_simplified_download_tab"]
