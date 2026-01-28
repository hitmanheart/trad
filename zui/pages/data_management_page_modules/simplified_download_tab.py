#!/usr/bin/env python3
"""简化的数据下载标签页

基于新的统一数据下载服务，提供简洁高效的下载管理界面。

核心功能：
1. 当日数据更新按钮（自动/手动触发）
2. 近3年数据下载（可自定义年数）
3. 下载历史记录
"""

import logging

import streamlit as st

from zservices.data.data_download_web_service import get_web_service

logger = logging.getLogger(__name__)


def _format_date_range(date_range: object) -> str:
    if isinstance(date_range, (list, tuple)) and len(date_range) == 2:
        start, end = date_range
        if start and end:
            return f"{start} ~ {end}"
    return "未知"


def _format_list(items: object, *, limit: int = 8) -> str:
    if not isinstance(items, (list, tuple)):
        return "未知"
    values = [str(x) for x in items if x]
    if not values:
        return "无"
    if len(values) <= limit:
        return ", ".join(values)
    remain = len(values) - limit
    return ", ".join(values[:limit]) + f", ...(+{remain})"


def _render_download_batch_summary(*, title: str, summary: dict, show_window_anchor: bool = False) -> None:
    """渲染"批量下载完成态摘要"（只做可读性展示，不输出原始 dict/json）。"""
    total_rows = int(summary.get("total_rows") or 0)
    if total_rows <= 0:
        return

    failed_rows = int(summary.get("failed_rows") or 0)
    date_count = int(summary.get("date_count") or 0)
    date_range = _format_date_range(summary.get("date_range"))
    data_types = summary.get("data_types") or []

    st.markdown(f"#### 📦 {title}")
    if show_window_anchor is True:
        anchor = summary.get("anchor_timestamp")
        window_minutes = int(summary.get("window_minutes") or 0)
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
        rows = []
        for data_type, counts in by_type.items():
            if not isinstance(counts, dict):
                continue
            rows.append({
                "data_type": str(data_type),
                "success": int(counts.get("success") or 0),
                "failed": int(counts.get("failed") or 0),
                "partial": int(counts.get("partial") or 0),
                "total": int(counts.get("total") or 0),
            })
        rows.sort(key=lambda r: (r["failed"], r["partial"], -r["success"]), reverse=True)
        if rows:
            st.table(rows)


def _render_global_versioned_ssot_status() -> None:
    """展示 global_versioned 类型的 SSOT 版本状态（不依赖任务/状态 DB，避免“看不见 macro”）。"""
    try:
        import json
        from pathlib import Path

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
                    p = Path(latest_file)
                    latest_exists = p.exists()
                    if latest_exists:
                        latest_kb = round(p.stat().st_size / 1024.0, 2)
                except Exception:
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
    except Exception as e:
        st.caption(f"⚠️ Global SSOT 状态展示失败（不影响下载功能本身）：{e}")

def _render_initial_download_progress_and_completion(web_service) -> None:
    """在“数据下载”页展示初始下载的进度/完成态（刷新后也可见）。

    Plan B（单调度器）约束：
    - Web/UI 进程不再内嵌启动 DataUpdateScheduler；
    - 本页只展示本地 SSOT（download_status.db + task_requests receipts）派生的事实。
    """
    try:
        # Streamlit 页面不会自动刷新；提供显式刷新按钮，避免用户误以为“卡住/不更新”。
        if st.button("🔄 刷新初始下载状态", key="refresh_initial_download_status"):
            st.rerun()

        # 1) UI 提交请求回执（若有）
        rid = str(st.session_state.get("initial_download_request_id") or "").strip()
        if rid:
            try:
                from zservices.jobs.data_update_scheduler.task_request_inbox import (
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
            except Exception as e:
                st.caption(f"⚠️ 回执读取失败（不影响下载本身）：{e}")

        # 2) download_status.db 聚合事实（稳定、可跨进程/重启）
        summary = web_service.status_manager.get_recent_batch_summary(window_minutes=60)
        _render_download_batch_summary(
            title="最近一次下载完成态摘要（download_status.db）",
            summary=summary,
            show_window_anchor=True,
        )
    except Exception as e:
        st.caption(f"⚠️ 初始下载状态展示失败（不影响下载功能本身）：{e}")

def render_simplified_download_tab() -> None:
    """渲染简化的数据下载标签页"""
    try:
        st.subheader("📥 数据下载管理")

        web_service = get_web_service()

        # ===== 当日数据更新 =====
        with st.expander("📅 当日数据更新", expanded=True):
            st.markdown("### 自动/手动触发当日数据更新")

            # 获取今日状态
            today_status = web_service.get_today_status()

            col1, col2, col3 = st.columns(3)

            with col1:
                status = today_status.get("status", "pending")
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

                st.metric("今日状态", f"{status_color} {today_status_text}")

            with col2:
                if status == "completed":
                    success_types = today_status.get("success_types", 0)
                    total_types = today_status.get("total_types", 7)
                    st.metric("完成进度", f"{success_types}/{total_types}")
                else:
                    st.metric("完成进度", "-")

            with col3:
                update_time = today_status.get("update_time")
                if update_time:
                    st.metric(
                        "更新时间", update_time[:10] if len(update_time) > 10 else update_time
                    )
                else:
                    st.metric("更新时间", "-")

            # 手动触发按钮
            st.markdown("---")

            # 按钮状态判断
            button_disabled = status == "running"
            button_help = "正在更新中，请稍候..." if button_disabled else "手动触发当日数据更新"

            if st.button(
                "🚀 手动触发当日更新",
                type="primary",
                use_container_width=True,
                disabled=button_disabled,
                help=button_help,
                key="manual_daily_update",
            ):
                with st.spinner("正在提交当日更新请求（后台）..."):
                    from zservices.jobs.data_update_scheduler.task_request_inbox import submit_task_request

                    req = submit_task_request(
                        request_type="data_download",
                        payload={"download_mode": "daily"},
                        source="ui:data_management",
                    )
                    rid = str(req.get("request_id") or "").strip()
                    st.session_state["daily_update_request_id"] = rid

                    st.success(f"✅ 已提交当日更新请求（request_id={rid}）")
                    st.caption("说明：实际下载在独立 scheduler 容器后台执行；本页展示 download_status.db 的真实落盘状态。")
                    st.rerun()

            # 显示详细信息
            if status == "completed" and today_status.get("details"):
                with st.expander("查看更新详情"):
                    details = today_status["details"]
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

            # 无论是否刷新页面，都尽力展示后台任务进度/完成态（避免“看不到是否完成”）
            _render_initial_download_progress_and_completion(web_service)
            _render_global_versioned_ssot_status()

            # 检查是否需要初始下载
            need_check = web_service.check_need_initial_download()
            need_download = need_check.get("need_download", False)
            check_status = need_check.get("status")
            if check_status == "error" and need_check.get("error"):
                st.error(f"❌ 初始下载需求检查失败: {need_check.get('error')}")
            elif check_status == "no_data":
                st.info("ℹ️ 未发现本地历史数据（no_data），需要先执行一次初始下载")

            if need_download:
                st.warning(
                    "⚠️ 检测到部分数据不足3年，建议执行初始下载\n\n"
                    f"最早需要的数据日期: {need_check.get('three_years_ago', '未知')}"
                )
            else:
                st.success("✅ 所有数据已覆盖近3年，无需初始下载")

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

            # 说明：
            # - 该页的“后台队列任务”提交入口已禁用（Plan B：单调度器，避免 UI 内嵌 scheduler）。
            # - 若需精细选择 data_types（例如仅补齐 fund_data），请使用 CLI/容器命令执行下载。

            # 下载按钮（后台任务）
            if st.button(
                f"📥 开始下载近{years:.2f}年数据",
                type="primary",
                use_container_width=True,
                key="initial_download",
            ):
                try:
                    from zservices.jobs.data_update_scheduler.task_request_inbox import submit_task_request

                    req = submit_task_request(
                        request_type="data_download",
                        payload={"download_mode": "initial_download", "years": float(years)},
                        source="ui:data_management",
                    )
                    rid = str(req.get("request_id") or "").strip()
                    st.session_state["initial_download_request_id"] = rid
                    st.success(f"✅ 已提交初始下载请求（request_id={rid}）")
                    st.caption("说明：下载在独立 scheduler 容器后台执行；本页展示本地 SSOT（download_status.db）进度与完成态。")
                    st.rerun()
                except Exception as e:
                    st.error(f"❌ 提交初始下载请求失败：{e}")

            # 进度/完成态展示已统一收敛到：download_status.db + task_requests receipts（Plan B）。


            st.caption(
                "💡 首次运行建议下载近3年数据，后续通过当日更新维护；"
                "如发现少量缺口，建议用「初始数据下载」选择很小时间范围补齐（避免引入复杂缺口计算）。"
            )

        st.markdown("---")

        # ===== 下载历史 =====
        with st.expander("📋 下载历史记录"):
            st.markdown("### 最近7天的下载历史")

            # 获取下载历史
            history = web_service.get_download_history(days=7)

            if not history:
                st.info("暂无下载历史记录")
            else:
                # fail-fast(显式)：若 WebService 发生错误，history 会包含 status=error 记录
                if any(r.get("status") == "error" for r in history):
                    first_err = next((r for r in history if r.get("status") == "error"), {})
                    if first_err.get("error"):
                        st.error(f"❌ 获取下载历史失败: {first_err.get('error')}")
                for record in history:
                    date = record.get("date", "未知")
                    status = record.get("status", "unknown")
                    updated = record.get("updated", False)

                    status_icon = "✅" if updated else "⏰"

                    with st.expander(f"{status_icon} {date}", expanded=False):
                        col1, col2 = st.columns(2)

                        with col1:
                            st.write(f"**状态**: {status}")
                            st.write(f"**已更新**: {'是' if updated else '否'}")

                        with col2:
                            trigger_type = record.get("trigger_type", "未知")
                            update_time = record.get("update_time", "未知")
                            st.write(f"**触发方式**: {trigger_type}")
                            st.write(f"**更新时间**: {update_time}")

                        # 显示详情
                        details = record.get("details", [])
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

    except Exception as e:
        logger.error(f"渲染简化下载标签页失败: {e}", exc_info=True)
        st.error(f"❌ 页面渲染失败: {str(e)}")


# 导出
__all__ = ["render_simplified_download_tab"]
