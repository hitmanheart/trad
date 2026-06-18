"""
文件路径：tools/submit_offline_compare_request_common.py
文件名：submit_offline_compare_request_common.py
文件职责：
- 为 offline_compare request 提交脚本提供单点提交入口；
- 统一收口 phase0 / exit_policy / max_position_size / position_sizing_mode 的 task_request 提交逻辑；
- 不改变 request_type、payload 结构或 inbox 写入语义。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from zservices.jobs.data_update_scheduler.task_request_inbox import (
    TaskRequestPaths,
    submit_task_request,
)


def submit_offline_compare_request(
    *,
    request_type: str,
    payload: dict[str, Any],
    source: str,
    base_dir: str = "runtime_data/task_requests",
) -> dict[str, Any]:
    return submit_task_request(
        request_type=str(request_type),
        payload=dict(payload),
        source=str(source),
        paths=TaskRequestPaths(base_dir=Path(str(base_dir))),
    )


__all__ = ["submit_offline_compare_request"]
