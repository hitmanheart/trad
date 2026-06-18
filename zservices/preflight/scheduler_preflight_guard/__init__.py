"""
文件路径：zservices/preflight/scheduler_preflight_guard/__init__.py
文件名：__init__.py
文件职责：
- 暴露 scheduler preflight guard 子域的 canonical 入口；
- 保持对外 import surface 简单，不承载新的业务逻辑。
"""

from zservices.preflight.scheduler_preflight_guard.index_service import (
    run_data_update_task_preflight,
)

__all__ = ["run_data_update_task_preflight"]
