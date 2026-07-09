"""
文件路径：share/validation/pandera_observability.py
文件名：pandera_observability.py
文件职责：
- 为 Pandera 只读告警提供统一、可发现的运行期落点；
- 落盘到 runtime_data/tmp 下的 append-only jsonl，不引入正式 latest/history/manifest；
- 让新人或新 AI 窗口有固定路径可查。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol, cast

from config.path_manager import PathManager
from share.types import ValidationReport

_PANDERA_READONLY_ALERTS_JSONL = "pandera_readonly_alerts.jsonl"
_ISSUE_SAMPLE_LIMIT = 10
JsonDict = dict[str, object]


class _PathManagerLike(Protocol):
    def get_runtime_dir(self, subdir: str | None = None) -> Path: ...


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def get_pandera_readonly_alerts_path(*, runtime_root: Path | None = None) -> Path:
    if runtime_root is not None:
        return Path(runtime_root) / "tmp" / _PANDERA_READONLY_ALERTS_JSONL
    try:
        path_manager_cls = cast(type[_PathManagerLike], PathManager)
        pm = path_manager_cls()
        return pm.get_runtime_dir("tmp") / _PANDERA_READONLY_ALERTS_JSONL
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
        return Path("runtime_data") / "tmp" / _PANDERA_READONLY_ALERTS_JSONL


def append_pandera_readonly_alert(
    *,
    source: str,
    data_type: str,
    contract_name: str,
    report: ValidationReport,
    extra: JsonDict | None = None,
    runtime_root: Path | None = None,
) -> str | None:
    path = get_pandera_readonly_alerts_path(runtime_root=runtime_root)
    payload = {
        "created_at_utc": _utc_now_iso(),
        "mode": "readonly_warning",
        "source": str(source),
        "data_type": str(data_type),
        "contract_name": str(contract_name),
        "error_files": int(getattr(report, "error_files", 0) or 0),
        "warning_files": int(getattr(report, "warning_files", 0) or 0),
        "issue_count": int(len(getattr(report, "issues", []) or [])),
        "summary": dict(getattr(report, "summary", {}) or {}),
        "issues": [
            {
                "message": str(getattr(issue, "message", "")).strip(),
                "details": dict(getattr(issue, "details", {}) or {}),
            }
            for issue in list(getattr(report, "issues", []) or [])[: int(_ISSUE_SAMPLE_LIMIT)]
        ],
        "extra": dict(extra or {}),
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=False) + "\n")
        return str(path).replace("\\", "/")
    except (OSError, TypeError, ValueError):
        return None


__all__ = [
    "append_pandera_readonly_alert",
    "get_pandera_readonly_alerts_path",
]
