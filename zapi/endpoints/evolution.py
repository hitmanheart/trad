from __future__ import annotations

from importlib import import_module
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from zapi.adapters.mongo_persistence import MongoPersistenceAdapter as _MongoPersistenceAdapter
from zapi.models.evolution_models import EvolutionRun, Generation, Strategy

router = APIRouter(prefix="/api/v1", tags=["evolution"])


class EvolutionDatabaseAdapter(_MongoPersistenceAdapter):
    """Compatibility alias for legacy tests and patch points."""


_DB_ADAPTER_SINGLETON: EvolutionDatabaseAdapter | None = None


def _create_db_adapter() -> EvolutionDatabaseAdapter:
    """内部工厂，便于单元测试 patch。"""
    return EvolutionDatabaseAdapter()


def get_db_adapter() -> EvolutionDatabaseAdapter:
    """获取 DB 适配器（本地单例，优先尊重 api.endpoints 的 patch）。"""
    global _DB_ADAPTER_SINGLETON
    # 若外部通过 api.endpoints.get_db_adapter 做了 patch，则优先使用
    try:
        legacy_endpoints = import_module("api.endpoints")
        legacy_func = getattr(legacy_endpoints, "get_db_adapter", None)
        if legacy_func is not None and legacy_func is not get_db_adapter:
            return legacy_func()
    except HTTPException:
        raise
    except ModuleNotFoundError:
        # 兼容缺少 legacy 模块的场景，继续走本地单例
        pass
    except Exception as exc:  # pragma: no cover - 保持接口一致的错误口径
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    try:
        if _DB_ADAPTER_SINGLETON is None:
            _DB_ADAPTER_SINGLETON = _create_db_adapter()
        return _DB_ADAPTER_SINGLETON
    except Exception as exc:  # pragma: no cover - 保护性转换为 HTTP 异常
        raise HTTPException(status_code=500, detail=str(exc)) from exc


# 创建依赖注入类型名（在函数定义后注册，便于依赖覆盖）
DbDependency = Annotated["EvolutionDatabaseAdapter", Depends(get_db_adapter)]


@router.get("/", response_model=dict)
def root():
    """Root endpoint for API health check."""
    return {"message": "Evolution API is running", "version": "1.0.0"}


@router.get("/runs", response_model=list[EvolutionRun])
def get_all_runs(db: DbDependency):
    """Get list of all evolution runs."""
    runs = db.get_all_runs()
    if not runs:
        raise HTTPException(status_code=404, detail="No evolution runs found")
    return runs


@router.get("/runs/{run_id}/generations", response_model=list[Generation])
def get_generations_for_run(run_id: str, db: DbDependency):
    """Get all generations for a specific evolution run."""
    generations = db.get_generations_by_run_id(run_id)
    if not generations:
        raise HTTPException(status_code=404, detail=f"No generations found for run_id {run_id}")
    return generations


@router.get("/generations/{generation_id}/best_strategy", response_model=Strategy)
def get_best_strategy_for_generation(generation_id: str, db: DbDependency):
    """Get the best strategy for a specific generation."""
    strategy = db.get_best_strategy_by_generation_id(generation_id)
    if not strategy:
        raise HTTPException(
            status_code=404,
            detail=f"No best strategy found for generation_id {generation_id}",
        )
    return strategy
