"""
文件路径：share/validation/pandera_runtime.py
文件名：pandera_runtime.py
文件职责：
- 维护 Pandera 契约层的运行期开关；
- 支持"默认开启、可按环境变量或调用参数关闭"的外挂式接入；
- 避免业务层直接依赖 Pandera 自身开关细节。
"""

from __future__ import annotations

import os

_PANDERA_VALIDATION_ENV = "TRAD_PANDERA_VALIDATION_ENABLED"
_FALSE_VALUES = {"0", "false", "off", "no", "disabled"}


def is_pandera_validation_enabled(enabled: bool | None = None) -> bool:
    if isinstance(enabled, bool):
        return enabled
    raw = str(os.getenv(_PANDERA_VALIDATION_ENV, "true") or "").strip().lower()
    if raw in _FALSE_VALUES:
        return False
    return True


__all__ = [
    "is_pandera_validation_enabled",
]
