"""
文件路径：share/utils/runtime_parse_utils.py
文件名：runtime_parse_utils.py
文件职责：
- 提供运行期常用的安全解析/安全类型收口 helper；
- 只做纯函数，不触网、不写盘、不承载业务语义；
- 供训练、治理、计划生成等主链复用，减少重复实现。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import SupportsFloat, SupportsIndex, SupportsInt

JsonDict = dict[str, object]

_TRADER_CANONICAL = ("stable", "trend", "opportunistic", "explorer")


def read_json_dict(path: str | Path | None) -> JsonDict | None:
    try:
        p = Path(path) if path is not None else None
        if p is None or not p.exists():
            return None
        raw = p.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None


def safe_float(value: object, default: float | None = None) -> float | None:
    try:
        if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            return default
        return float(value)
    except (TypeError, ValueError, OverflowError):
        if default is None:
            return None
        return float(default)


def safe_int(value: object, default: int | None = None) -> int | None:
    try:
        if not isinstance(value, (str, bytes, bytearray, SupportsInt, SupportsIndex)):
            return default
        return int(value)
    except (TypeError, ValueError, OverflowError):
        if default is None:
            return None
        return int(default)


def safe_str(value: object, default: str = "") -> str:
    try:
        return str(value or "").strip()
    except (TypeError, ValueError):
        return str(default)


def normalize_trader_type(raw: object, *, default: str = "stable") -> str:
    if hasattr(raw, "value") and isinstance(raw.value, str):
        base = str(raw.value or "").strip()
    else:
        base = str(raw or "").strip()
    if not base:
        return str(default)
    low = base.lower()
    if low.endswith("trader"):
        low = low[: -len("trader")]
    low = low.strip("_- ")
    for item in _TRADER_CANONICAL:
        if low == item or low.startswith(item):
            return item
    return low or str(default)
