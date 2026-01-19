"""
文件路径：zservices/jobs/data_update_scheduler/__main__.py
文件名：__main__.py
主要功能/职责：为 DataUpdateScheduler 提供稳定的模块级启动入口（容器常驻/阻塞运行）。

说明：
- 这是对 `scripts/start_data_update_scheduler.py` 的 canonical 收敛替代；
- 通过 `python -m zservices.jobs.data_update_scheduler` 启动，避免 `scripts/` 目录成为第二入口。
"""

from __future__ import annotations

import time

from . import DataUpdateScheduler, DataUpdateSchedulerConfig


def main() -> int:
    scheduler = DataUpdateScheduler(config=DataUpdateSchedulerConfig())
    scheduler.initialize()

    # DataUpdateScheduler 会自行启动 APScheduler + 队列监控线程；
    # 这里保持主线程阻塞，避免容器进程退出。
    try:
        while True:
            time.sleep(60)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
