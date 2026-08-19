"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_io_mixin.py
文件名：scheduler_io_mixin.py
主要职责：DataUpdateScheduler 的拆分实现（从 scheduler.py 超大文件拆分，保持语义不变）。
"""


from zinfra.logging import get_logger
from zinfra.utils.atomic_file_writer import AtomicFileWriter

"""数据更新调度器实现，保持原日志/契约，内部逻辑拆分到子模块。"""


import datetime
import json
import math
from pathlib import Path

logger = get_logger(__name__)

SCHEDULER_JSON_SAFE_ENUM_EXCEPTIONS = (
    AttributeError,
    TypeError,
    ValueError,
    RuntimeError,
)



class DataUpdateSchedulerIOMixin:
    @staticmethod
    def _json_safe(value: object) -> object:
        if value is None:
            return None
        if isinstance(value, (str, int, bool)):
            return value
        if isinstance(value, float):
            return value if math.isfinite(value) else None
        if isinstance(value, datetime.datetime):
            return value.isoformat()
        if isinstance(value, datetime.date):
            return value.isoformat()
        if isinstance(value, Path):
            return str(value).replace("\\", "/")
        if hasattr(value, "value"):
            try:
                return DataUpdateSchedulerIOMixin._json_safe(value.value)
            except SCHEDULER_JSON_SAFE_ENUM_EXCEPTIONS:
                return str(value)
        if isinstance(value, dict):
            return {str(k): DataUpdateSchedulerIOMixin._json_safe(v) for k, v in value.items()}
        if isinstance(value, (list, tuple, set)):
            return [DataUpdateSchedulerIOMixin._json_safe(v) for v in value]
        return str(value)

    @staticmethod
    def _write_json(path: Path, payload: object) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        content = json.dumps(payload, ensure_ascii=False, indent=2)
        AtomicFileWriter.write_text(path, content, encoding="utf-8", backup=False)
