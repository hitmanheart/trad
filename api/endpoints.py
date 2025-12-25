"""
文件路径: api/endpoints.py
文件名: endpoints.py
主要功能: 迁移期兼容层，提供 `api.endpoints.get_db_adapter` 供旧 patch 路径与测试使用。
"""

from __future__ import annotations

from fastapi import HTTPException

from zapi.endpoints.evolution import (
    EvolutionDatabaseAdapter as MongoPersistenceAdapter,
    get_db_adapter,
)


def get_db() -> MongoPersistenceAdapter:
    """FastAPI 依赖注入入口（间接调用，便于 patch）。

    说明：
    - 测试会 patch `api.endpoints.get_db_adapter`；
    - 这里通过间接调用确保 patch 后的函数会在运行期生效，
      避免在模块 import 时把函数对象提前绑定到 Depends 内。
    """

    try:
        return get_db_adapter()
    except Exception as e:
        raise HTTPException(status_code=500, detail="Database connection failed") from e


__all__ = ["MongoPersistenceAdapter", "get_db_adapter", "get_db"]
