"""
文件路径：scripts/start_data_update_scheduler.py
文件名：start_data_update_scheduler.py
主要职责：为 Docker/运维提供稳定的 DataUpdateScheduler 启动入口（阻塞运行，便于容器常驻）。
"""

from __future__ import annotations

import time

from zservices.jobs.data_update_scheduler import DataUpdateScheduler, DataUpdateSchedulerConfig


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


if __name__ == '__main__':
    raise SystemExit(main())
