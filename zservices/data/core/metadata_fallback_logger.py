"""
文件路径：zservices/data/core/metadata_fallback_logger.py
文件名：metadata_fallback_logger.py
文件职责：
- 记录“元数据读侧 fallback 到 legacy 扫描器/MetaManagerFactory”的事实证据（SSOT）
- 避免静默降级（PROJECT_CONTRACTS.md §6）

注意：
- 该模块只用于“可观测性/治理闭环”，不得成为业务语义依赖。
- 写入 best-effort，不得阻断主流程。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


RUNTIME_DIR = Path("runtime_data")
DEFAULT_PATH = RUNTIME_DIR / "metadata_fallback_log.json"


@dataclass(frozen=True)
class MetadataFallbackEvent:
    consumer: str
    data_type: str
    reason: str
    at: str
    trace_id: str | None = None
    details: dict[str, Any] | None = None


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def record_metadata_fallback(
    *,
    consumer: str,
    data_type: str,
    reason: str,
    trace_id: str | None = None,
    details: dict[str, Any] | None = None,
    path: Path = DEFAULT_PATH,
    max_events: int = 2000,
) -> None:
    """记录一次 fallback 事实。

    - consumer：哪个模块触发（例如 zservices.data.unified_data_status_service）
    - data_type：哪个 DataType（string）
    - reason：为什么触发 fallback（facts-only）
    """
    try:
        ev = MetadataFallbackEvent(
            consumer=str(consumer),
            data_type=str(data_type),
            reason=str(reason),
            at=datetime.now().isoformat(),
            trace_id=str(trace_id) if trace_id else None,
            details=dict(details) if isinstance(details, dict) else None,
        )

        if path.exists():
            try:
                root = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                root = {}
        else:
            root = {}

        events = root.get("events")
        if not isinstance(events, list):
            events = []

        counters = root.get("counters")
        if not isinstance(counters, dict):
            counters = {}

        # Counter key: consumer|data_type
        ckey = f"{ev.consumer}|{ev.data_type}"
        try:
            counters[ckey] = int(counters.get(ckey, 0) or 0) + 1
        except Exception:
            counters[ckey] = 1

        events.append(
            {
                "consumer": ev.consumer,
                "data_type": ev.data_type,
                "reason": ev.reason,
                "at": ev.at,
                "trace_id": ev.trace_id,
                "details": ev.details,
            }
        )
        if len(events) > int(max_events):
            events = events[-int(max_events) :]

        out: dict[str, Any] = {
            "version": "1.0",
            "updated_at": datetime.now().isoformat(),
            "events": events,
            "counters": counters,
        }
        _atomic_write_json(path, out)
    except Exception:
        # Best-effort only.
        return
