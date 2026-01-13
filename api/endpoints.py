"""
文件路径: api/endpoints.py
文件名: endpoints.py
主要功能/职责: 迁移期兼容薄层（migration shim），仅作为旧 import surface/patch 点保留。

约束（强制）:
- 仅允许 re-export / 简单委托；不得新增业务规则；不得静默吞错。
- 推荐统一 patch 点：zapi.endpoints.evolution.get_db_adapter
- 计划移除里程碑：2026-02-01（到期前需完成测试迁移与验证闭环）。
"""

from __future__ import annotations

import warnings

from fastapi import HTTPException

from zapi.endpoints.evolution import (
    EvolutionDatabaseAdapter as MongoPersistenceAdapter,
)


_DEPRECATION_WARNED = False


def get_db_adapter() -> MongoPersistenceAdapter:
    """迁移期兼容 patch 点（动态委托到 canonical 入口）。"""
    global _DEPRECATION_WARNED
    if not _DEPRECATION_WARNED:
        _DEPRECATION_WARNED = True
        warnings.warn(
            "api.endpoints.get_db_adapter 为迁移期兼容入口；请改用 zapi.endpoints.evolution.get_db_adapter",
            DeprecationWarning,
            stacklevel=2,
        )
    from zapi.endpoints.evolution import get_db_adapter as _get_db_adapter

    return _get_db_adapter()


def get_db() -> MongoPersistenceAdapter:
    """FastAPI 依赖注入入口（间接调用，便于 patch）。

    说明：
    - 推荐 patch zapi.endpoints.evolution.get_db_adapter；
    - 这里通过间接调用确保 patch 后的函数会在运行期生效，
      避免在模块 import 时把函数对象提前绑定到 Depends 内。
    """

    try:
        return get_db_adapter()
    except Exception as e:
        raise HTTPException(status_code=500, detail="Database connection failed") from e


__all__ = ["MongoPersistenceAdapter", "get_db_adapter", "get_db"]
