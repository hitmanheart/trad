"""\
文件路径：zui/pages/system_introspection_page.py
文件名：system_introspection_page.py
主要功能/职责：系统内省页（面向开发/自用的系统工具页；仅展示可追溯的真实运行时信息与落盘事实；禁止演示/模拟/硬编码内容）。
"""

from __future__ import annotations

from pathlib import Path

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

logger = get_logger(__name__)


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
            st.dataframe(df[cols], use_container_width=True)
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
            st.dataframe(pd.DataFrame([{"task": k, "cron": v} for k, v in schedule.items()]), use_container_width=True)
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
            st.dataframe(dfh[show_cols], use_container_width=True)
        else:
            st.info("暂无任务历史文件。")

    def _render_config_tab(self) -> None:
        st.subheader("🧩 配置 / 目录")

        # SSOT 解析（只展示关键字段；不展示敏感信息）
        try:
            from zinfra.config import mongo_settings, path_settings, redis_settings

            data_dir = path_settings.resolve_data_dir()
            mongo_uri = mongo_settings.resolve_mongo_uri()
            redis_host = redis_settings.resolve_redis_host()
            redis_port = redis_settings.resolve_redis_port()
            redis_db = redis_settings.resolve_redis_db()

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
        except Exception as e:
            st.warning(f"SSOT 配置读取失败：{e!s}")

        st.divider()
        st.markdown("#### 目录巡检")
        for label, path in [("/app", Path("/app")), ("/app/trad_data", Path("/app/trad_data")), ("/app/data_cache", Path("/app/data_cache")), ("/app/runtime_data", Path("/app/runtime_data"))]:
            if path.exists():
                st.write(f"- ✅ {label}: exists")
            else:
                st.write(f"- ❌ {label}: missing")

    def _render_ai_roles_tab(self) -> None:
        st.subheader("🤖 AI 角色 / 模块（registry，仅供调研；非 SSOT）")
        st.caption(
            "只读展示 strategies/ai_role_registry.py 注册信息；生产主链路以调用点与落盘 SSOT 为准。"
        )
        try:
            from strategies.ai_role_registry import ai_role_registry
        except Exception as e:
            st.warning(f"导入 registry 失败：{e!s}")
            return

        try:
            all_roles = ai_role_registry.get_all_roles()
        except Exception as e:
            st.warning(f"读取 registry 失败：{e!s}")
            return

        if not isinstance(all_roles, dict) or not all_roles:
            st.info("registry 为空：未发现已注册 AI 角色。")
            return

        rows: list[dict[str, object]] = []
        for name, meta in all_roles.items():
            impl = ""
            try:
                impl = str(getattr(meta, "implementation_file", "") or "")
            except Exception:
                impl = ""
            exists = False
            try:
                exists = bool(impl and Path(impl).exists())
            except Exception:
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

        if not active_df.empty:
            st.markdown("#### 当前角色")
            st.dataframe(active_df[cols], use_container_width=True)
        else:
            st.info("未发现当前角色条目。")

        if not deprecated_df.empty:
            st.markdown("#### 历史兼容角色")
            st.caption(
                "这些条目只用于历史可发现性 / 兼容检索，不代表当前正式现役模块。"
            )
            st.dataframe(deprecated_df[cols], use_container_width=True)

        try:
            summary = ai_role_registry.get_registry_summary()
        except Exception:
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
    except Exception:
        return uri


def render_system_introspection_page() -> None:
    page = SystemIntrospectionPage()
    page.render()


__all__ = ["SystemIntrospectionPage", "render_system_introspection_page"]
