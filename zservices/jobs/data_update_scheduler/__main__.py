"""
文件路径：zservices/jobs/data_update_scheduler/__main__.py
文件名：__main__.py
主要功能/职责：为 DataUpdateScheduler 提供稳定的模块级启动入口（容器常驻/阻塞运行）。

说明：
- 这是对历史 scripts 启动入口的 canonical 收敛替代；
- 通过 `python -m zservices.jobs.data_update_scheduler` 启动，避免出现第二入口。
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from . import DataUpdateScheduler, DataUpdateSchedulerConfig
from zinfra.utils.atomic_file_writer import AtomicFileWriter


def _iso_utc_now() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _write_scheduler_heartbeat(*, started_at_utc: str) -> None:
    """落盘后台调度器心跳 SSOT（供 UI 读取，避免“看起来在跑但无证据”）。"""
    root = Path("/app/runtime_data/background_services")
    root.mkdir(parents=True, exist_ok=True)
    payload = {
        "service_id": "scheduler",
        "display_name": "调度器（scheduler 容器）",
        "status": "running",
        "pid": os.getpid(),
        "started_at_utc": started_at_utc,
        "last_heartbeat_utc": _iso_utc_now(),
        "component": "zservices.jobs.data_update_scheduler",
    }
    AtomicFileWriter.write_text(
        root / "scheduler.json",
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
        backup=False,
    )


def main() -> int:
    scheduler = DataUpdateScheduler(config=DataUpdateSchedulerConfig())
    scheduler.initialize()

    # DataUpdateScheduler 会自行启动 APScheduler + 队列监控线程；
    # 这里保持主线程阻塞，避免容器进程退出。
    try:
        started = _iso_utc_now()
        while True:
            # 心跳用于 UI “后台服务状态”页面；不代表任务执行成功，仅代表进程存活。
            try:
                _write_scheduler_heartbeat(started_at_utc=started)
            except Exception:
                # 只影响可观测性，不影响调度器主语义
                pass
            time.sleep(20)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
