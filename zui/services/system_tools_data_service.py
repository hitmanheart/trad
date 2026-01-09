"""
文件路径：zui/services/system_tools_data_service.py
文件名：system_tools_data_service.py
主要功能/职责：为 Web UI 的“系统工具页”提供只读、可追溯的真实运行时信息采集（禁止演示/模拟/硬编码业务指标）。
"""

from __future__ import annotations

import json
import os
import platform
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TypedDict, cast


class ServiceStatusRow(TypedDict, total=False):
    service_id: str
    display_name: str
    status: str
    service_type: str
    last_start_time: str | None
    last_stop_time: str | None
    restart_count: int
    error_message: str | None
    auto_start: bool
    restart_policy: str


@dataclass(frozen=True)
class SystemResourceSnapshot:
    collected_at: datetime
    cpu_percent: float | None
    memory_percent: float | None
    memory_total_bytes: int | None
    memory_available_bytes: int | None
    loadavg_1: float | None
    loadavg_5: float | None
    loadavg_15: float | None
    disk_total_bytes: int | None
    disk_used_bytes: int | None
    disk_free_bytes: int | None


def _iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _iso_from_epoch_seconds(ts: float | int | None) -> str | None:
    if ts is None:
        return None
    try:
        return _iso_utc(datetime.fromtimestamp(float(ts), tz=timezone.utc))
    except Exception:
        return None


def get_runtime_info() -> dict[str, Any]:
    """获取运行时信息（真实信息；不可用则返回尽量少的字段，不做模拟兜底）。"""
    info: dict[str, Any] = {
        "pid": os.getpid(),
        "python_version": sys.version.split()[0],
        "platform": platform.platform(),
        "executable": sys.executable,
        "cwd": os.getcwd(),
        "now_utc": _iso_utc(datetime.now(tz=timezone.utc)),
    }

    try:
        import psutil

        proc = psutil.Process()
        info["process_create_time_utc"] = _iso_from_epoch_seconds(proc.create_time())
        info["process_num_threads"] = proc.num_threads()
    except Exception:
        # psutil 或权限不可用：不提供任何“看起来像真的”替代数据
        pass

    return info


def get_active_connections_count() -> int | None:
    """返回当前 inet 连接数（真实；不可用返回 None）。"""
    try:
        import psutil

        return len(psutil.net_connections(kind="inet"))
    except Exception:
        return None


def get_system_resource_snapshot(*, disk_path: str = "/app") -> SystemResourceSnapshot:
    """获取系统资源快照（真实；不可用字段返回 None）。"""
    collected_at = datetime.now(tz=timezone.utc)
    cpu_percent: float | None = None
    memory_percent: float | None = None
    memory_total_bytes: int | None = None
    memory_available_bytes: int | None = None
    loadavg_1: float | None = None
    loadavg_5: float | None = None
    loadavg_15: float | None = None
    disk_total_bytes: int | None = None
    disk_used_bytes: int | None = None
    disk_free_bytes: int | None = None

    try:
        import psutil

        cpu_percent = float(psutil.cpu_percent(interval=0.1))
        vm = psutil.virtual_memory()
        memory_percent = float(vm.percent)
        memory_total_bytes = int(vm.total)
        memory_available_bytes = int(vm.available)

        try:
            la1, la5, la15 = os.getloadavg()
            loadavg_1, loadavg_5, loadavg_15 = float(la1), float(la5), float(la15)
        except Exception:
            pass

        try:
            du = psutil.disk_usage(disk_path)
            disk_total_bytes = int(du.total)
            disk_used_bytes = int(du.used)
            disk_free_bytes = int(du.free)
        except Exception:
            pass
    except Exception:
        # 不生成模拟数据：所有字段保持 None
        pass

    return SystemResourceSnapshot(
        collected_at=collected_at,
        cpu_percent=cpu_percent,
        memory_percent=memory_percent,
        memory_total_bytes=memory_total_bytes,
        memory_available_bytes=memory_available_bytes,
        loadavg_1=loadavg_1,
        loadavg_5=loadavg_5,
        loadavg_15=loadavg_15,
        disk_total_bytes=disk_total_bytes,
        disk_used_bytes=disk_used_bytes,
        disk_free_bytes=disk_free_bytes,
    )


def get_git_info(*, repo_root: Path | None = None) -> dict[str, str | None]:
    """从 .git 目录读取当前 ref/commit（无需执行 git 命令）。"""
    root = repo_root or Path("/app")
    git_dir = root / ".git"
    head_path = git_dir / "HEAD"
    if not head_path.exists():
        return {"ref": None, "commit": None}

    try:
        head = head_path.read_text(encoding="utf-8").strip()
    except Exception:
        return {"ref": None, "commit": None}

    if head.startswith("ref:"):
        ref = head.split(":", 1)[1].strip()
        ref_path = git_dir / ref
        commit: str | None = None
        try:
            if ref_path.exists():
                commit = ref_path.read_text(encoding="utf-8").strip() or None
        except Exception:
            commit = None
        return {"ref": ref, "commit": commit}

    # detached HEAD
    return {"ref": None, "commit": head or None}


def get_background_services_status() -> list[ServiceStatusRow]:
    """从 BackgroundServiceManager 获取服务状态（真实；不可用返回空列表）。"""
    try:
        from zservices.services.background_service_manager import get_service_manager

        sm = get_service_manager()
        status_map = sm.get_all_services_status()
        if not isinstance(status_map, dict):
            return []
    except Exception:
        return []

    rows: list[ServiceStatusRow] = []
    for service_id, raw in status_map.items():
        if not isinstance(raw, dict):
            continue
        info = cast(dict[str, Any], raw)
        rows.append(
            {
                "service_id": str(info.get("service_id") or service_id),
                "display_name": str(info.get("display_name") or service_id),
                "status": str(info.get("status") or "unknown"),
                "service_type": str(info.get("service_type") or ""),
                "last_start_time": _iso_from_epoch_seconds(info.get("last_start_time")),
                "last_stop_time": _iso_from_epoch_seconds(info.get("last_stop_time")),
                "restart_count": int(info.get("restart_count") or 0),
                "error_message": cast(str | None, info.get("error_message")),
                "auto_start": bool(info.get("auto_start", False)),
                "restart_policy": str(info.get("restart_policy") or ""),
            }
        )

    return rows


def get_data_update_schedule_config() -> dict[str, str]:
    """返回 DataUpdateScheduler 的 cron 配置（配置事实，不代表已执行）。"""
    try:
        from zservices.jobs.data_update_scheduler.defaults import DEFAULT_SCHEDULE_CONFIG

        if isinstance(DEFAULT_SCHEDULE_CONFIG, dict):
            return {str(k): str(v) for k, v in DEFAULT_SCHEDULE_CONFIG.items()}
    except Exception:
        pass
    return {}


def get_data_update_history_entries(*, limit: int = 20) -> list[dict[str, Any]]:
    """读取 data_update_history 目录中的任务落盘记录（真实；解析失败会标注 error）。"""
    try:
        from zservices.jobs.data_update_scheduler.defaults import resolve_history_dir

        history_dir = Path(str(resolve_history_dir())).expanduser()
        if not history_dir.is_absolute():
            history_dir = (Path("/app") / history_dir).resolve()
    except Exception:
        history_dir = Path("/app/data_cache/data_update_history")

    if not history_dir.exists() or not history_dir.is_dir():
        return []

    files = [p for p in history_dir.glob("*.json")]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)

    entries: list[dict[str, Any]] = []
    for p in files:
        if len(entries) >= limit:
            break
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                for item in raw:
                    if len(entries) >= limit:
                        break
                    if isinstance(item, dict):
                        row = dict(item)
                        row["_file"] = p.name
                        entries.append(row)
                continue
            if isinstance(raw, dict):
                row = dict(raw)
                row["_file"] = p.name
                entries.append(row)
                continue
            entries.append({"_file": p.name, "error": "unsupported json type"})
        except Exception as e:
            entries.append({"_file": p.name, "error": f"json parse failed: {e!s}"})

    return entries
