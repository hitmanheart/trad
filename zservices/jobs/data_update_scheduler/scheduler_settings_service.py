from __future__ import annotations

import json
from pathlib import Path
from typing import TypedDict, cast

from config.path_manager import get_path_manager
from zinfra.logging import get_logger

"""Scheduler settings service for DataUpdateScheduler.

提供一个轻量的配置读写层，用于控制“是否启用每日自动调度”：

- 配置文件：`runtime_data/system_scheduler_settings.json`；
- 字段：
    - enable_daily_scheduler: bool，默认 True。

注意：
- 此模块只负责读取/写入配置，不直接操作 APScheduler 或线程；
- 调度器在执行定时任务时应通过 `is_daily_scheduler_enabled()` 判断是否真正创建任务。
"""

logger = get_logger(__name__)


class SchedulerSettings(TypedDict):
    enable_daily_scheduler: bool

# 当前文件位于 zservices/jobs/data_update_scheduler/ 下，向上三级为项目根目录
PROJECT_ROOT = Path(__file__).resolve().parents[3]
# 注意：PathManager.get_runtime_dir() 参数语义是“子目录”，不是文件名；
# 这里必须显式拼接文件名，否则会尝试 mkdir 一个同名目录并在已有文件时崩溃。
SETTINGS_PATH = get_path_manager().get_runtime_dir() / "system_scheduler_settings.json"

_DEFAULT_SETTINGS: SchedulerSettings = {"enable_daily_scheduler": True}
SCHEDULER_SETTINGS_LOAD_EXCEPTIONS = (
    OSError,
    UnicodeDecodeError,
    json.JSONDecodeError,
    TypeError,
    ValueError,
)
SCHEDULER_SETTINGS_SAVE_EXCEPTIONS = (
    OSError,
    TypeError,
    ValueError,
)


def load_scheduler_settings() -> SchedulerSettings:
    """加载调度器设置，失败时返回默认值。

    返回结构至少包含：
        - enable_daily_scheduler: bool
    """
    try:
        if SETTINGS_PATH.exists():
            with SETTINGS_PATH.open("r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                # 以默认值为基础，覆盖用户配置
                merged = dict(_DEFAULT_SETTINGS)
                if "enable_daily_scheduler" in data:
                    merged["enable_daily_scheduler"] = bool(data["enable_daily_scheduler"])
                return cast(SchedulerSettings, merged)
    except SCHEDULER_SETTINGS_LOAD_EXCEPTIONS as exc:  # pragma: no cover - 防御性日志
        logger.warning(
            "Failed to load scheduler settings from %s: %s",
            SETTINGS_PATH,
            exc,
        )
    return cast(SchedulerSettings, dict(_DEFAULT_SETTINGS))


def is_daily_scheduler_enabled() -> bool:
    """是否启用每日自动调度（默认 True）。

    若配置损坏或缺失，视为 True，以保持与历史行为一致。
    """
    settings = load_scheduler_settings()
    return bool(settings.get("enable_daily_scheduler", True))


def update_scheduler_settings(enable_daily_scheduler: bool) -> SchedulerSettings:
    """更新调度器设置并返回最新配置（best-effort）。"""
    settings = load_scheduler_settings()
    settings["enable_daily_scheduler"] = bool(enable_daily_scheduler)
    try:
        SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        with SETTINGS_PATH.open("w", encoding="utf-8") as f:
            json.dump(settings, f, ensure_ascii=False, indent=2)
    except SCHEDULER_SETTINGS_SAVE_EXCEPTIONS as exc:  # pragma: no cover - 防御性日志
        logger.warning(
            "Failed to save scheduler settings to %s: %s",
            SETTINGS_PATH,
            exc,
        )
    return settings


__all__ = [
    "load_scheduler_settings",
    "is_daily_scheduler_enabled",
    "update_scheduler_settings",
]
