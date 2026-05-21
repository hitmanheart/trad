"""
文件路径: zinfra/utils/offline_mode.py
文件名: offline_mode.py
主要功能/职责: 提供“强制离线(禁止隐式下载)”的统一判定与上下文管理器，供回测/对照/评估链路在运行期显式启用。
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass


@dataclass(frozen=True)
class OfflineModeState:
    enabled: bool
    reason: str


class OfflineModeError(RuntimeError):
    pass


def _truthy(value: str | None) -> bool:
    if value is None:
        return False
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def is_offline_mode() -> bool:
    """
    判定是否处于“强制离线”模式。

    约定：
    - TRAD_OFFLINE: 项目级离线开关（推荐）；为真时禁止隐式下载。
    - TS_OFFLINE: tushare loader 已存在的离线开关；为真时禁止触发 Tushare 网络请求。
    """

    return _truthy(os.getenv("TRAD_OFFLINE")) or _truthy(os.getenv("TS_OFFLINE"))


@contextmanager
def enforce_offline_env(*, reason: str, enabled: bool = True) -> Iterator[OfflineModeState]:
    """
    以“环境变量”的形式强制离线（进程内生效），用于避免评估/回测中发生隐式下载。

    注意：
    - 该机制只改变当前进程环境，不会修改 docker-compose.yml 或系统环境；
    - 离线模式下：缺数据应当 fail-fast 或显式降级（返回空/跳过），禁止造假数据。
    """

    if not enabled:
        yield OfflineModeState(enabled=False, reason=reason)
        return

    prev_trad = os.getenv("TRAD_OFFLINE")
    prev_ts = os.getenv("TS_OFFLINE")
    os.environ["TRAD_OFFLINE"] = "1"
    os.environ["TS_OFFLINE"] = "1"
    try:
        yield OfflineModeState(enabled=True, reason=reason)
    finally:
        if prev_trad is None:
            os.environ.pop("TRAD_OFFLINE", None)
        else:
            os.environ["TRAD_OFFLINE"] = prev_trad
        if prev_ts is None:
            os.environ.pop("TS_OFFLINE", None)
        else:
            os.environ["TS_OFFLINE"] = prev_ts
