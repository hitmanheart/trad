"""\
文件路径：zui/pages/data_management_page_modules/config_tab_renderer.py
文件名：config_tab_renderer.py
主要功能/职责：数据配置 Tab（只读）：展示可追溯的真实配置事实（SSOT/运行环境）；禁止演示/模拟/硬编码配置与伪保存。
"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Protocol, cast

import pandas as pd
import streamlit as st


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


def render_config_tab(page_instance: object) -> None:  # noqa: ARG001
    """渲染数据配置标签页（只读，真实信息优先）。

    说明：
    - 本页不提供“看起来可用”的伪数据源连接状态/伪保存按钮；
    - 关键配置以 SSOT 模块与部署环境为准（Mongo/Redis/路径）。

    Args:
        page_instance: DataManagementPage 实例（当前未使用；保留签名以兼容调用方）
    """

    st.subheader("⚙️ 数据配置（只读）")
    st.caption("本页仅展示真实配置事实；不提供演示/模拟/硬编码数据源状态，也不在 UI 层写配置。")

    st.markdown(
        """
- Mongo：`zinfra.config.mongo_settings`
- Redis：`zinfra.config.redis_settings`
- 路径（data_dir 等）：`zinfra.config.path_settings`
"""
    )

    rows: list[dict[str, object]] = []

    try:
        if mongo_settings is None or path_settings is None or redis_settings is None:
            raise ImportError("zinfra.config unavailable")

        path_module = cast(_PathSettingsLike, path_settings)
        mongo_module = cast(_MongoSettingsLike, mongo_settings)
        redis_module = cast(_RedisSettingsLike, redis_settings)
        rows.extend(
            [
                {"key": "data_dir", "value": path_module.resolve_data_dir()},
                {"key": "mongo_uri", "value": _redact_uri(mongo_module.resolve_mongo_uri())},
                {"key": "redis_host", "value": redis_module.resolve_redis_host()},
                {"key": "redis_port", "value": redis_module.resolve_redis_port()},
                {"key": "redis_db", "value": redis_module.resolve_redis_db()},
            ]
        )
    except (ImportError, AttributeError, OSError, ValueError) as e:
        rows.append({"key": "error", "value": f"SSOT 配置读取失败: {e!s}"})

    df = pd.DataFrame(rows)
    if "value" in df.columns:
        # Streamlit 侧会将 dataframe 序列化为 Arrow；混合类型（Path/int/None）
        # 容易触发 ArrowTypeError。这里统一转为字符串仅用于展示，不影响 SSOT。
        df["value"] = df["value"].map(lambda x: "" if x is None else str(x))
    st.table(df)

    st.divider()
    st.subheader("📁 目录检查")

    try:
        from config.path_manager import get_path_manager

        path_manager = get_path_manager()
        check_paths = [
            ("trad_data", path_manager.get_trad_data_root()),
            ("data_cache", path_manager.get_cache_dir("data")),
            ("runtime_data", path_manager.get_runtime_dir()),
        ]
    except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError):
        check_paths = [
            ("trad_data", Path("trad_data")),
            ("data_cache", Path("data_cache")),
            ("runtime_data", Path("runtime_data")),
        ]
    for label, p in check_paths:
        st.write(f"- {'✅' if p.exists() else '❌'} {label}")

    st.divider()
    st.subheader("🔗 数据源配置")
    st.info("数据源配置尚未接入可回放的 SSOT/落盘事实（已移除演示/模拟/硬编码数据源状态）。")
    st.caption("如需管理数据源，请在配置文件/环境变量层实现 SSOT 后再接入 UI。")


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
    except (ValueError, TypeError):
        return uri
