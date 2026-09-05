"""\
文件路径：zui/pages/system_introspection_page.py
文件名：system_introspection_page.py
主要功能/职责：系统内省页（面向开发/自用的系统工具页；仅展示可追溯的真实运行时信息与落盘事实；禁止演示/模拟/硬编码内容）。
"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Protocol, cast

import pandas as pd
import streamlit as st

from zinfra.logging import get_logger
from zui.base import ZBasePage
from zui.services.system_tools_data_service import (
    get_background_services_status,
    get_data_update_history_entries,
    get_data_update_schedule_config,
    get_git_info,
    get_runtime_info,
)


class _MongoSettingsLike(Protocol):
    def resolve_mongo_uri(self) -> str: ...


class _PathSettingsLike(Protocol):
    def resolve_data_dir(self) -> Path: ...


class _RedisSettingsLike(Protocol):
    def resolve_redis_host(self) -> str: ...

    def resolve_redis_port(self) -> int: ...

    def resolve_redis_db(self) -> int: ...


try:
    mongo_settings: object | None = importlib.import_module("zinfra.config.mongo_settings")
    path_settings: object | None = importlib.import_module("zinfra.config.path_settings")
    redis_settings: object | None = importlib.import_module("zinfra.config.redis_settings")
except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError):
    mongo_settings = None
    path_settings = None
    redis_settings = None

logger = get_logger(__name__)

_ENV_COLUMN_LABELS: dict[str, str] = {
    "key": "项目项",
    "value": "当前值",
}

_ENV_KEY_LABELS: dict[str, str] = {
    "git_ref": "Git 分支 / 标签",
    "git_commit": "Git 提交",
    "python": "Python 版本",
    "platform": "运行平台",
    "pid": "进程 PID",
    "cwd": "当前工作目录",
    "now_utc": "当前时间（UTC）",
    "process_create_time_utc": "进程启动时间（UTC）",
    "process_num_threads": "线程数",
}

_SERVICE_COLUMN_LABELS: dict[str, str] = {
    "service_id": "服务编号",
    "display_name": "显示名称",
    "status": "状态",
    "service_type": "服务类型",
    "restart_count": "重启次数",
    "last_start_time": "最近启动时间",
    "last_stop_time": "最近停止时间",
    "auto_start": "是否自动启动",
    "restart_policy": "重启策略",
    "error_message": "错误信息",
}

_SCHEDULE_COLUMN_LABELS: dict[str, str] = {
    "task": "任务类型",
    "cron": "Cron 表达式",
}

_HISTORY_COLUMN_LABELS: dict[str, str] = {
    "_file": "来源文件",
    "task_type": "任务类型",
    "status": "状态",
    "created_at": "创建时间",
    "started_at": "开始时间",
    "completed_at": "完成时间",
    "error": "错误摘要",
    "error_message": "错误详情",
}

_CONFIG_COLUMN_LABELS: dict[str, str] = {
    "key": "配置项",
    "value": "当前值",
}

_ROLE_COLUMN_LABELS: dict[str, str] = {
    "name": "角色名",
    "role_type": "角色类型",
    "status": "状态",
    "ml_enabled": "启用机器学习",
    "evolution_support": "支持进化",
    "version": "版本",
    "class_name": "类名",
    "implementation_file": "实现文件",
    "impl_exists": "实现文件存在",
}

_DIR_CHECK_COLUMN_LABELS: dict[str, str] = {
    "label": "目录",
    "status": "状态",
    "note": "说明",
}

_STATUS_LABELS: dict[str, str] = {
    "running": "运行中",
    "reload_required": "需要受控重启",
    "ready": "就绪",
    "ok": "正常",
    "healthy": "健康",
    "degraded": "降级",
    "stopped": "已停止",
    "deprecated": "已废弃",
    "missing": "缺失",
    "error": "错误",
    "failed": "失败",
    "unknown": "未知",
}


def _humanize_status(value: object) -> str:
    key = str(value or "").strip().lower()
    if not key:
        return "-"
    return _STATUS_LABELS.get(key, str(value))


def _yes_no_text(value: object) -> str:
    if isinstance(value, bool):
        return "是" if value else "否"
    key = str(value or "").strip().lower()
    if key in {"true", "1", "yes", "y", "是"}:
        return "是"
    if key in {"false", "0", "no", "n", "否", "-", ""}:
        return "否"
    return "是" if bool(value) else "否"


class SystemIntrospectionPage(ZBasePage):
    """系统内省页面（真实信息优先）。"""

    def __init__(self) -> None:
        super().__init__(page_name="system_introspection", title="🔍 系统内省")

    # UnifiedBaseManager 抽象方法实现
    def _initialize_impl(self) -> None:
        pass

    def _start_impl(self) -> None:
        pass

    def _stop_impl(self) -> None:
        pass

    def render_content(self) -> None:
        st.info("这页是系统内省工具。人话：主要用来确认当前环境、后台服务、关键目录和 AI 角色注册状态，不直接代表正式交易链是否赚钱。")
        st.markdown("---")

        tab_env, tab_services, tab_config, tab_roles = st.tabs(
            ["🧾 环境/版本", "⚙️ 服务/任务", "🧩 配置/目录", "🤖 AI角色/Registry"]
        )

        with tab_env:
            self._render_env_tab()

        with tab_services:
            self._render_services_tab()

        with tab_config:
            self._render_config_tab()

        with tab_roles:
            self._render_ai_roles_tab()

        st.markdown("---")
        st.caption("系统内省页：仅展示真实可追溯信息；缺失则明确空态。")

    def _render_env_tab(self) -> None:
        st.subheader("🧾 环境 / 版本")
        st.caption("先看这里，确认你现在看到的是哪套代码、哪个进程、哪个运行目录。")

        runtime = get_runtime_info()
        git = get_git_info()

        st.table(
            pd.DataFrame(
                [
                    {"key": "git_ref", "value": git.get("ref")},
                    {"key": "git_commit", "value": git.get("commit")},
                    {"key": "python", "value": runtime.get("python_version")},
                    {"key": "platform", "value": runtime.get("platform")},
                    {"key": "pid", "value": runtime.get("pid")},
                    {"key": "cwd", "value": runtime.get("cwd")},
                    {"key": "now_utc", "value": runtime.get("now_utc")},
                    {"key": "process_create_time_utc", "value": runtime.get("process_create_time_utc")},
                    {"key": "process_num_threads", "value": runtime.get("process_num_threads")},
                ]
            )
            .replace({"key": _ENV_KEY_LABELS})
            .rename(columns=_ENV_COLUMN_LABELS)
        )

    def _render_services_tab(self) -> None:
        st.subheader("⚙️ 服务 / 任务")

        st.markdown("#### 后台服务")
        services = get_background_services_status()
        if services:
            df = pd.DataFrame(services)
            preferred = [
                "service_id",
                "display_name",
                "status",
                "service_type",
                "restart_count",
                "last_start_time",
                "last_stop_time",
                "auto_start",
                "restart_policy",
                "error_message",
            ]
            cols = [c for c in preferred if c in df.columns]
            display_df = df[cols].copy()
            if "status" in display_df.columns:
                display_df["status"] = display_df["status"].map(_humanize_status)
            if "auto_start" in display_df.columns:
                display_df["auto_start"] = display_df["auto_start"].map(_yes_no_text)
            st.dataframe(display_df.rename(columns=_SERVICE_COLUMN_LABELS), use_container_width=True)
        else:
            st.info("暂无后台服务状态（可能尚未读取到正式 background_services 配置，或服务管理器不可用）。")

        st.divider()
        st.markdown("#### DataUpdateScheduler（配置与落盘历史）")
        st.caption(
            "说明：此处只展示 cron 配置与 data_update_history 目录中的落盘记录；"
            "不伪造“正在运行/已执行”，也不把独立历史任务误读成正式赚钱主链。"
        )

        schedule = get_data_update_schedule_config()
        if schedule:
            st.dataframe(
                pd.DataFrame([{"task": k, "cron": v} for k, v in schedule.items()]).rename(
                    columns=_SCHEDULE_COLUMN_LABELS
                ),
                use_container_width=True,
            )
            st.caption(
                "补充说明：这里展示的是 DEFAULT_SCHEDULE_CONFIG 的配置事实。"
                "未出现在这里的任务，不代表系统完全没有对应 handler，"
                "只代表它不是当前默认周期任务；像 `fundamental_analysis` 这类历史退役任务，"
                "当前只保留 tombstone 留痕，不属于默认 daily_workflow / 周训 / 正式交易计划主链。"
            )
        else:
            st.info("暂无 cron 配置。")

        history = get_data_update_history_entries(limit=50)
        if history:
            dfh = pd.DataFrame(history)
            show_cols = [c for c in ["_file", "task_type", "status", "created_at", "started_at", "completed_at", "error", "error_message"] if c in dfh.columns]
            display_df = dfh[show_cols].copy()
            if "status" in display_df.columns:
                display_df["status"] = display_df["status"].map(_humanize_status)
            st.dataframe(display_df.rename(columns=_HISTORY_COLUMN_LABELS), use_container_width=True)
        else:
            st.info("暂无任务历史文件。")

    def _render_config_tab(self) -> None:
        st.subheader("🧩 配置 / 目录")
        st.caption("这里只展示关键配置解析结果和核心目录是否存在，不展示敏感密钥明文。")

        # SSOT 解析（只展示关键字段；不展示敏感信息）
        try:
            if mongo_settings is None or path_settings is None or redis_settings is None:
                raise ImportError("zinfra.config unavailable")

            path_module = cast(_PathSettingsLike, path_settings)
            mongo_module = cast(_MongoSettingsLike, mongo_settings)
            redis_module = cast(_RedisSettingsLike, redis_settings)
            data_dir = path_module.resolve_data_dir()
            mongo_uri = mongo_module.resolve_mongo_uri()
            redis_host = redis_module.resolve_redis_host()
            redis_port = redis_module.resolve_redis_port()
            redis_db = redis_module.resolve_redis_db()

            st.table(
                pd.DataFrame(
                    [
                        {"key": "data_dir", "value": data_dir},
                        {"key": "mongo_uri", "value": _redact_uri(mongo_uri)},
                        {"key": "redis_host", "value": redis_host},
                        {"key": "redis_port", "value": redis_port},
                        {"key": "redis_db", "value": redis_db},
                    ]
                ).rename(columns=_CONFIG_COLUMN_LABELS)
            )
        except (ImportError, ValueError) as e:
            st.warning(f"SSOT 配置读取失败：{e!s}")

        st.divider()
        st.markdown("#### 目录巡检")
        dir_rows: list[dict[str, str]] = []
        try:
            from config.path_manager import get_path_manager

            path_manager = get_path_manager()
            paths = [
                ("project", path_manager.project_root),
                ("trad_data", path_manager.get_trad_data_root()),
                ("data_cache", path_manager.get_cache_dir("data")),
                ("runtime_data", path_manager.get_runtime_dir()),
            ]
        except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError):
            paths = [
                ("project", Path.cwd()),
                ("trad_data", Path("trad_data")),
                ("data_cache", Path("data_cache")),
                ("runtime_data", Path("runtime_data")),
            ]
        for label, path in paths:
            exists = path.exists()
            dir_rows.append(
                {
                    "label": label,
                    "status": "存在" if exists else "缺失",
                    "note": "正式运行常用目录" if exists else "当前环境未发现该目录",
                }
            )
        st.dataframe(pd.DataFrame(dir_rows).rename(columns=_DIR_CHECK_COLUMN_LABELS), use_container_width=True, hide_index=True)

    def _render_ai_roles_tab(self) -> None:
        st.subheader("🤖 AI 角色 / 模块（registry，仅供调研；非 SSOT）")
        st.caption(
            "只读展示 strategies/ai_role_registry.py 注册信息；生产主链路以调用点与落盘 SSOT 为准。人话：这里更像“注册清单”，不是正式生效证明。"
        )
        try:
            from strategies.ai_role_registry import ai_role_registry
        except ImportError as e:
            st.warning(f"导入 registry 失败：{e!s}")
            return

        try:
            all_roles = ai_role_registry.get_all_roles()
        except (AttributeError, TypeError, ValueError) as e:
            st.warning(f"读取 registry 失败：{e!s}")
            return

        if not isinstance(all_roles, dict) or not all_roles:
            st.info("registry 为空：未发现已注册 AI 角色。")
            return

        rows: list[dict[str, object]] = []
        for name, meta in all_roles.items():
            impl = str(getattr(meta, "implementation_file", "") or "")
            exists = False
            try:
                exists = bool(impl and Path(impl).exists())
            except OSError:
                exists = False

            rows.append(
                {
                    "name": str(getattr(meta, "name", name) or name),
                    "role_type": str(getattr(getattr(meta, "role_type", None), "value", "") or ""),
                    "status": str(getattr(getattr(meta, "status", None), "value", "") or ""),
                    "ml_enabled": bool(getattr(meta, "ml_enabled", False)),
                    "evolution_support": bool(getattr(meta, "evolution_support", False)),
                    "version": str(getattr(meta, "version", "") or ""),
                    "class_name": str(getattr(meta, "class_name", "") or ""),
                    "implementation_file": impl,
                    "impl_exists": bool(exists),
                }
            )

        df = pd.DataFrame(rows)
        preferred = [
            "name",
            "role_type",
            "status",
            "ml_enabled",
            "evolution_support",
            "version",
            "class_name",
            "implementation_file",
            "impl_exists",
        ]
        cols = [c for c in preferred if c in df.columns]
        active_df = df[df["status"] != "deprecated"].copy() if "status" in df.columns else df.copy()
        deprecated_df = df[df["status"] == "deprecated"].copy() if "status" in df.columns else pd.DataFrame()
        for node in (active_df, deprecated_df):
            if not node.empty:
                if "status" in node.columns:
                    node["status"] = node["status"].map(_humanize_status)
                if "ml_enabled" in node.columns:
                    node["ml_enabled"] = node["ml_enabled"].map(_yes_no_text)
                if "evolution_support" in node.columns:
                    node["evolution_support"] = node["evolution_support"].map(_yes_no_text)
                if "impl_exists" in node.columns:
                    node["impl_exists"] = node["impl_exists"].map(_yes_no_text)

        if not active_df.empty:
            st.markdown("#### 当前角色")
            st.dataframe(active_df[cols].rename(columns=_ROLE_COLUMN_LABELS), use_container_width=True)
        else:
            st.info("未发现当前角色条目。")

        if not deprecated_df.empty:
            st.markdown("#### 历史兼容角色")
            st.caption(
                "这些条目只用于历史可发现性 / 兼容检索，不代表当前正式现役模块。"
            )
            st.dataframe(deprecated_df[cols].rename(columns=_ROLE_COLUMN_LABELS), use_container_width=True)

        try:
            summary = ai_role_registry.get_registry_summary()
        except (AttributeError, TypeError, ValueError):
            summary = None
        if isinstance(summary, dict) and summary:
            st.markdown("#### Registry 摘要（非 SSOT）")
            st.json(summary)


def _redact_uri(uri: str) -> str:
    if "@" not in uri or "://" not in uri:
        return uri
    try:
        scheme, rest = uri.split("://", 1)
        if "@" not in rest or ":" not in rest.split("@", 1)[0]:
            return uri
        userinfo, hostpart = rest.split("@", 1)
        user, _pwd = userinfo.split(":", 1)
        return f"{scheme}://{user}:***@{hostpart}"
    except ValueError:
        return uri


def render_system_introspection_page() -> None:
    page = SystemIntrospectionPage()
    page.render()


__all__ = ["SystemIntrospectionPage", "render_system_introspection_page"]
