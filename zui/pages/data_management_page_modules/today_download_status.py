"""
文件路径：zui/pages/data_management_page_modules/today_download_status.py
文件名：today_download_status.py
文件职责：渲染 Web UI 今日数据下载完成状态。

显示今日是否已完成数据下载任务
"""

from datetime import datetime

import streamlit as st

from zinfra.logging import get_logger

_module_logger = get_logger(__name__)

JsonDict = dict[str, object]


def _dict_or_empty(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def _get_today_download_status() -> dict:
    """获取今日下载状态

    Returns:
        {
            "status": "completed" | "running" | "not_started",
            "task_id": str | None,
            "completed_at": datetime | None,
            "progress": int,
            "current_step": str | None,
            "total_gaps": int | None,
            "duration_minutes": float | None,
        }
    """
    try:
        from zui.services.data_management_operations import get_task_queue_manager

        task_manager = get_task_queue_manager()

        # 获取今天的起始时间（00:00:00）
        today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)

        # 查询今天创建的任务（按创建时间倒序）
        today_tasks = list(
            task_manager.tasks.find({"created_at": {"$gte": today_start}}).sort("created_at", -1)
        )

        if not today_tasks:
            return {"status": "not_started"}

        # today_tasks 已按创建时间倒序；按最新任务读取，而不是先按状态
        # 分类扫描。否则“最新失败 + 旧任务完成”会错误显示旧的 completed。
        for task in today_tasks:
            task_status = str(task.get("status") or "").strip().lower()
            metadata = _dict_or_empty(task.get("metadata"))
            task_id = str(task.get("_id") or "")
            if task_status == "running":
                return {
                    "status": "running",
                    "task_id": task_id,
                    "progress": task.get("progress", 0),
                    "current_step": task.get("current_step", "处理中..."),
                    "total_gaps": metadata.get("total_gaps"),
                    "started_at": task.get("started_at"),
                }
            if task_status == "completed":
                completed_at = task.get("completed_at")
                started_at = task.get("started_at")
                duration_minutes = None
                if completed_at and started_at:
                    if isinstance(completed_at, datetime) and isinstance(started_at, datetime):
                        duration_minutes = (completed_at - started_at).total_seconds() / 60.0
                return {
                    "status": "completed",
                    "task_id": task_id,
                    "completed_at": completed_at,
                    "total_gaps": metadata.get("total_gaps"),
                    "duration_minutes": duration_minutes,
                }
            if task_status == "pending":
                return {
                    "status": "pending",
                    "task_id": task_id,
                    "total_gaps": metadata.get("total_gaps"),
                }
            if task_status in {"failed", "cancelled"}:
                return {
                    "status": task_status,
                    "task_id": task_id,
                    "error": str(task.get("error") or task.get("error_message") or ""),
                    "total_gaps": metadata.get("total_gaps"),
                    "completed_at": task.get("completed_at"),
                }

        return {"status": "not_started"}

    except (ImportError, RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
        _module_logger.error("获取今日下载状态失败: %s", e, exc_info=True)
        return {"status": "error", "error": str(e)}


def render_today_download_status() -> None:
    """渲染今日下载状态显示"""
    st.subheader("📅 今日数据下载状态")

    status_info = _get_today_download_status()

    if status_info["status"] == "completed":
        # ✅ 已完成
        task_id = status_info.get("task_id", "")[:8]
        completed_at = status_info.get("completed_at")
        total_gaps = status_info.get("total_gaps", 0)
        duration = status_info.get("duration_minutes", 0)

        # 格式化时间
        if isinstance(completed_at, datetime):
            time_str = completed_at.strftime("%H:%M:%S")
        else:
            time_str = "未知"

        st.success(
            f"✅ **今日数据下载已完成**\n\n"
            f"- 完成时间：{time_str}\n"
            f"- 本次补齐的数据缺口数：{total_gaps}\n"
            f"- 耗时：{duration:.1f} 分钟\n"
            f"- 任务编号：`{task_id}`"
        )

    elif status_info["status"] == "running":
        # ⏳ 进行中
        task_id = status_info.get("task_id", "")[:8]
        progress = status_info.get("progress", 0)
        current_step = status_info.get("current_step", "处理中...")
        total_gaps = status_info.get("total_gaps", 0)

        st.warning(
            f"⏳ **今日数据下载进行中**\n\n"
            f"- 当前步骤：{current_step}\n"
            f"- 当前进度：{progress}%\n"
            f"- 本次准备补齐的数据缺口数：{total_gaps}\n"
            f"- 任务编号：`{task_id}`"
        )

        # 显示进度条
        st.progress(progress / 100 if progress > 0 else 0)

    elif status_info["status"] == "pending":
        # ⏰ 排队中
        task_id = status_info.get("task_id", "")[:8]
        total_gaps = status_info.get("total_gaps", 0)

        st.info(
            f"⏰ **今日数据下载任务排队中**\n\n"
            f"- 本次准备补齐的数据缺口数：{total_gaps}\n"
            f"- 任务编号：`{task_id}`\n\n"
            f"💡 任务会在后台自动开始，通常只会短暂排队。"
        )

    elif status_info["status"] == "not_started":
        # ⚠️ 未开始
        st.info(
            "💤 **今日尚未执行数据下载**\n\n"
            "💡 建议每日执行一次数据下载，保持行情和衍生数据最新。\n\n"
            "⏰ 当前默认定时触发时间：每日 17:30"
        )

    elif status_info["status"] == "error":
        # ❌ 错误
        error_msg = status_info.get("error", "未知错误")
        st.error(f"❌ 暂时无法读取今日下载状态：{error_msg}")

    elif status_info["status"] in {"failed", "cancelled"}:
        task_id = str(status_info.get("task_id") or "")[:8]
        state_label = "失败" if status_info["status"] == "failed" else "已取消"
        error_msg = status_info.get("error") or "未提供错误详情"
        st.error(
            f"❌ **今日数据下载{state_label}**\n\n"
            f"- 错误：{error_msg}\n"
            f"- 任务编号：`{task_id}`\n\n"
            "请先查看错误原因，再决定是否重新发起下载。"
        )

    else:
        # 未知状态
        st.warning(f"⚠️ 出现未识别的下载状态：{status_info.get('status')}")
