#!/usr/bin/env python3
"""简化的数据下载标签页

基于新的统一数据下载服务，提供简洁高效的下载管理界面。

核心功能：
1. 当日数据更新按钮（自动/手动触发）
2. 近3年数据下载（可自定义年数）
3. 补充缺失数据（最多10天）
4. 下载历史记录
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
    """在“数据下载”页展示初始下载的进度/完成态（刷新后也可见）。"""
    try:
        from datetime import datetime

        from share.types.business.data_types import DataUpdateTaskType
        from zservices.jobs.data_update_scheduler import ensure_data_update_scheduler_started

        # Streamlit 页面不会自动刷新；提供显式刷新按钮，避免用户误以为“卡住/不更新”。
        if st.button("🔄 刷新初始下载状态", key="refresh_initial_download_status"):
            st.rerun()

        scheduler = ensure_data_update_scheduler_started(wait_seconds=1.0)
        tasks = scheduler.list_tasks(task_type=DataUpdateTaskType.STOCK_PRICE, limit=200)
        candidates = [
            t
            for t in tasks
            if (t.get("metadata") or {}).get("download_mode") == "initial_download"
        ]
        if not candidates:
            # 兜底：若调度器历史不可用（例如进程重启），至少展示最近一次批量写入窗口
            summary = web_service.status_manager.get_recent_batch_summary(window_minutes=30)
            _render_download_batch_summary(
                title="最近一次下载完成态摘要（兜底）",
                summary=summary,
                show_window_anchor=True,
            )
            return

        status_order = {"running": 0, "pending": 1, "completed": 2, "failed": 3}
        candidates.sort(
            key=lambda t: (
                status_order.get((t.get("status") or "").lower(), 9),
                t.get("created_at") or "",
            )
        )
        task = candidates[0]
        md = task.get("metadata") or {}
        prog = md.get("initial_download") or {}
        data_collection = md.get("data_collection") or {}

        st.markdown("#### 🧾 初始下载任务状态（后台）")
        st.write(
            {
                "task_id": task.get("task_id"),
                "status": task.get("status"),
                "created_at": task.get("created_at"),
                "started_at": task.get("started_at"),
                "completed_at": task.get("completed_at"),
                "error_message": task.get("error_message"),
            }
        )
        if str(task.get("status") or "").lower() == "completed":
            st.success("✅ 初始下载后台任务已完成（如仍看到“下载中”，请点击上方刷新按钮）")

        cur = int(prog.get("current") or 0)
        total = int(prog.get("total") or 0)
        cur_date = prog.get("current_date")
        if total > 0:
            st.progress(
                min(max(cur / total, 0.0), 1.0),
                text=f"{cur_date or ''} ({cur}/{total})",
            )
        else:
            st.info("等待任务开始执行（如刚点击按钮，可能需要数秒入队）")

        # global_versioned（例如 stock_basic/macro）：不按交易日循环，单独展示结果更直观。
        global_results = data_collection.get("global_results")
        if isinstance(global_results, list) and global_results:
            st.markdown("#### 🌍 Global 版本数据（只下载一次）")
            rows = []
            for r in global_results:
                if not isinstance(r, dict):
                    continue
                rows.append(
                    {
                        "data_type": r.get("data_type"),
                        "status": r.get("status"),
                        "error": r.get("error"),
                    }
                )
            if rows:
                st.table(rows)

        # 完成态摘要：基于 download_status.db 时间窗口聚合（无需依赖 session_state）
        started_at = task.get("started_at") or task.get("created_at")
        completed_at = task.get("completed_at")
        if isinstance(started_at, str) and started_at:
            end_ts = (
                completed_at
                if isinstance(completed_at, str) and completed_at
                else datetime.now().isoformat()
            )
            summary = web_service.status_manager.get_download_batch_summary(
                start_timestamp=started_at,
                end_timestamp=end_ts,
            )
            _render_download_batch_summary(
                title="本次下载完成态摘要（download_status.db）",
                summary=summary,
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
                with st.spinner("正在触发当日更新..."):
                    result = web_service.trigger_daily_update()

                    if result.get("status") == "success":
                        st.success(
                            f"✅ 当日更新已触发！\n\n"
                            f"成功: {result['success']} 个\n"
                            f"失败: {result['failed']} 个\n"
                            f"总计: {result['total']} 个数据类型"
                        )
                        st.rerun()
                    elif result.get("status") == "error":
                        st.error(f"❌ 更新失败: {result.get('error', '未知错误')}")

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

            st.caption("💡 每交易日17:30自动触发当日数据更新")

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

            # 可选：限制下载的数据类型（避免“为补一个缺口，重下全量”）。
            # 全选/不支持时：保持默认行为（下载全部初始类型）。
            selected_type_values: list[str] | None = None
            try:
                from config.data_download_config import (
                    DAILY_UPDATE_DATA_TYPES,
                    MONTHLY_UPDATE_DATA_TYPES,
                    QUARTERLY_UPDATE_DATA_TYPES,
                )

                all_types = (
                    DAILY_UPDATE_DATA_TYPES
                    + MONTHLY_UPDATE_DATA_TYPES
                    + QUARTERLY_UPDATE_DATA_TYPES
                )
                all_type_values = [dt.value for dt in all_types]
                selected_type_values = st.multiselect(
                    "选择要下载的数据类型（可选）",
                    options=all_type_values,
                    default=all_type_values,
                    help=(
                        "用于精确补齐缺口（例如仅 fund_data）。"
                        "monthly 的 global_versioned（如 stock_basic/macro）属于关键 SSOT，"
                        "不需要按交易日循环下载。"
                    ),
                    key="initial_download_data_types",
                )
            except Exception:
                selected_type_values = None

            # 下载按钮（后台任务）
            if st.button(
                f"📥 开始下载近{years:.2f}年数据",
                type="primary",
                use_container_width=True,
                key="initial_download",
            ):
                try:
                    from share.types.business.data_types import DataUpdateTaskType
                    from zservices.jobs.data_update_scheduler import (
                        TaskPriority,
                        ensure_data_update_scheduler_started,
                    )

                    # Streamlit 的后台服务初始化是异步的：用户可能在服务未就绪时点按钮。
                    # 这里做短等待 + 兜底自启动，保证“点击即可提交任务”。
                    scheduler = ensure_data_update_scheduler_started(wait_seconds=15.0)
                    task_id = scheduler.create_task(
                        DataUpdateTaskType.STOCK_PRICE,
                        priority=TaskPriority.HIGH,
                        metadata={
                            "download_mode": "initial_download",
                            "years": years,
                            "data_types": selected_type_values,
                        },
                    )
                    st.session_state["initial_download_task_id"] = task_id
                    st.success(
                        f"✅ 已提交后台初始下载任务：{task_id}\n\n"
                        "💡 现在可以切换到其他页面，下载不会中断；返回此页可继续查看进度。"
                    )
                except Exception as e:
                    st.error(f"❌ 提交后台下载任务失败：{e}")

            # 进度展示（跨页面 rerun 仍可查看：任务在后台线程池运行）
            task_id = st.session_state.get("initial_download_task_id")
            if not task_id:
                # 若用户切换到其他页面/刷新导致 session_state 丢失，则弱恢复“最近一次初始下载任务”
                try:
                    from share.types.business.data_types import DataUpdateTaskType
                    from zservices.jobs.data_update_scheduler import (
                        ensure_data_update_scheduler_started,
                    )

                    scheduler = ensure_data_update_scheduler_started(wait_seconds=1.0)
                    recent = scheduler.list_tasks(
                        task_type=DataUpdateTaskType.STOCK_PRICE,
                        limit=50,
                    )
                    candidates = [
                        t
                        for t in recent
                        if (t.get("metadata") or {}).get("download_mode") == "initial_download"
                        and t.get("task_id")
                    ]
                    if candidates:
                        recovered = candidates[0]["task_id"]
                        st.session_state["initial_download_task_id"] = recovered
                        st.info(f"已自动恢复最近一次初始下载任务：{recovered}")
                        task_id = recovered
                except Exception:
                    # 恢复失败不影响页面基本功能
                    pass

            if task_id:
                try:
                    from zservices.jobs.data_update_scheduler import (
                        ensure_data_update_scheduler_started,
                    )

                    if st.button("🔄 刷新后台任务快照", key="refresh_task_snapshot"):
                        st.rerun()

                    scheduler = ensure_data_update_scheduler_started(wait_seconds=3.0)
                    info = scheduler.get_task_snapshot(str(task_id))
                    if not info:
                        st.warning(
                            f"⚠️ 未找到任务：{task_id}（可能已完成且被清理，或尚未入队）"
                        )
                    else:
                        st.markdown("#### 📌 后台任务状态")
                        st.write(
                            {
                                "task_id": info.get("task_id"),
                                "task_type": info.get("task_type"),
                                "status": info.get("status"),
                                "error_message": info.get("error_message"),
                            }
                        )
                        status_v = str(info.get("status") or "").lower()
                        if status_v == "completed":
                            st.success("✅ 后台任务已完成")
                        elif status_v == "failed":
                            st.error("❌ 后台任务失败（请展开下载历史/完成态摘要查看具体失败项）")

                        data_collection = (info.get("metadata") or {}).get("data_collection") or {}
                        if isinstance(data_collection, dict) and data_collection:
                            st.markdown("#### 🧩 下载汇总（任务 metadata）")
                            st.write(
                                {
                                    "mode": data_collection.get("mode"),
                                    "years": data_collection.get("years"),
                                    "total_days": data_collection.get("total_days"),
                                    "success_days": data_collection.get("success_days"),
                                    "failed_days": data_collection.get("failed_days"),
                                }
                            )
                            global_results = data_collection.get("global_results")
                            if isinstance(global_results, list) and global_results:
                                st.markdown("#### 🌍 Global 版本数据（任务 metadata）")
                                st.table(
                                    [
                                        {
                                            "data_type": r.get("data_type"),
                                            "status": r.get("status"),
                                            "error": r.get("error"),
                                        }
                                        for r in global_results
                                        if isinstance(r, dict)
                                    ]
                                )

                        prog = (info.get("metadata") or {}).get("initial_download") or {}
                        cur = int(prog.get("current") or 0)
                        total = int(prog.get("total") or 0)
                        cur_date = prog.get("current_date")
                        if total > 0:
                            st.progress(
                                min(max(cur / total, 0.0), 1.0),
                                text=f"{cur_date or ''} ({cur}/{total})",
                            )
                        else:
                            st.info("等待任务开始执行（首次触发可能需要数秒入队）")
                except Exception as e:
                    st.warning(f"⚠️ 获取后台任务状态失败：{e}")

            st.caption("💡 首次运行建议下载近3年数据，后续通过当日更新维护")

        st.markdown("---")

        # ===== 补充缺失数据 =====
        with st.expander("🔧 补充缺失数据"):
            st.markdown("### 检测并补充缺失的交易日数据")

            # 检查缺失数据
            if st.button("🔍 检测缺失数据", key="check_missing"):
                with st.spinner("正在检测缺失数据..."):
                    missing_check = web_service.check_missing_data()

                    missing_count = missing_check.get("missing_count", 0)

                    if missing_count == 0:
                        st.success("✅ 没有检测到缺失数据！")
                    elif missing_count > 10:
                        st.error(
                            f"❌ 检测到 {missing_count} 天缺失数据，超过限制（最多10天）\n\n"
                            "建议使用「初始数据下载」功能重新下载近3年数据"
                        )
                    else:
                        st.warning(f"⚠️ 检测到 {missing_count} 天缺失数据")

                        # 显示缺失日期
                        missing_dates = missing_check.get("missing_dates", [])
                        st.write("**缺失日期：**")
                        st.write(", ".join(missing_dates[:10]))

                        # 预估时间
                        estimated_minutes = missing_check.get("estimated_time_minutes", 0)
                        st.info(f"预估补充时间: {estimated_minutes} 分钟")

                        # 存储到session_state供下载使用
                        st.session_state["missing_data_info"] = missing_check

            # 补充按钮
            if "missing_data_info" in st.session_state:
                missing_info = st.session_state["missing_data_info"]
                missing_count = missing_info.get("missing_count", 0)

                if missing_count > 0 and missing_count <= 10:
                    st.markdown("---")

                    st.radio(
                        "补充模式",
                        ["missing_only", "redownload_all"],
                        format_func=lambda x: "仅缺失数据" if x == "missing_only" else "全部重下",
                        key="补充_mode",
                    )

                    if st.button(
                        f"🚀 开始补充 ({missing_count} 天)",
                        type="primary",
                        use_container_width=True,
                        key="start_补充",
                    ):
                        # 显示进度
                        progress_bar = st.progress(0)
                        status_placeholder = st.empty()

                        def progress_callback(current, total, message):
                            """进度回调"""
                            progress = current / total if total > 0 else 0
                            progress_bar.progress(progress)
                            status_placeholder.text(f"{message} ({current}/{total})")

                        with st.spinner("正在补充缺失数据..."):
                            # 使用新的接口：fill_missing_data(missing_dates)
                            missing_dates = missing_info.get("missing_dates", [])
                            result = web_service.fill_missing_data(missing_dates)

                            if result.get("status") == "success":
                                st.success(
                                    f"✅ 数据补充完成！\n\n"
                                    f"补充天数: {result.get('filled_dates', 0)} 天\n"
                                    f"成功: {result.get('success_count', 0)} 天"
                                )
                                # 清除缓存
                                del st.session_state["missing_data_info"]
                                st.rerun()
                            elif result.get("status") == "error":
                                st.error(f"❌ 补充失败: {result.get('error', '未知错误')}")

            st.caption("💡 补充功能最多支持10天，超过请使用初始数据下载")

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
