#!/usr/bin/env python3
"""
文件路径: zinfra/config/unified_config_manager_v2.py
文件名: unified_config_manager_v2.py
主要功能/职责: 迁移期 thin shim（仅恢复旧导入面），统一委托到 config.unified_config_v2（配置 SSOT）。

约束:
- 不新增任何业务规则；只做薄转发/别名。
- 不在 import 阶段做副作用；仅在首次调用时发出弃用提示（best-effort）。

移除窗口:
- 自 Batch-41 起保留该 shim（用于外部/历史代码兼容）；
- 当仓内与外部引用清零后，删除本文件（最终目标等同“直接清零删除”）。

验证(容器内):
- python tools/checks/no_pyc_syntax_gate.py
- ruff check --select E,F,B,I,UP .
- mypy --strict .
"""

from __future__ import annotations

import warnings
from typing import Any

from config.unified_config_v2 import config_manager as _config_manager


_WARNED = False


def _warn_deprecated() -> None:
    global _WARNED
    if _WARNED:
        return
    _WARNED = True
    warnings.warn(
        "zinfra.config.unified_config_manager_v2 已降级为 thin shim，SSOT 为 config.unified_config_v2；该 shim 将在后续批次删除。",
        DeprecationWarning,
        stacklevel=3,
    )


class UnifiedConfigManagerV2:
    """迁移期兼容 wrapper。

    说明：
    - 旧代码可能实例化 UnifiedConfigManagerV2 并调用 get_config/set_config；
    - 新 SSOT 是 config.unified_config_v2.config_manager（UnifiedConfigFacade 实例）。

    本类仅做薄委托，保持最小可用 API。
    """

    _instance: "UnifiedConfigManagerV2 | None" = None

    def __new__(cls, *args: Any, **kwargs: Any) -> "UnifiedConfigManagerV2":
        _ = args, kwargs
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    @classmethod
    def get_instance(cls) -> "UnifiedConfigManagerV2":
        _warn_deprecated()
        return cls()

    def get_config(self, key: str, default: Any = None) -> Any:
        _warn_deprecated()
        return _config_manager.get_config(key, default)

    def set_config(self, key: str, value: Any) -> None:
        _warn_deprecated()
        _config_manager.set_config(key, value)

    def reload_config(self) -> None:
        _warn_deprecated()
        _config_manager.reload_config()

    def save_config(self) -> None:
        _warn_deprecated()
        _config_manager.save_config()

    # Compat aliases
    def get(self, key: str, default: Any = None) -> Any:
        return self.get_config(key, default)

    def set(self, key: str, value: Any) -> None:
        self.set_config(key, value)


# 保留历史模块级实例名
unified_config_manager_v2 = UnifiedConfigManagerV2.get_instance()
