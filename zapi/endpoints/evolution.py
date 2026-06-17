from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pymongo.errors import PyMongoError

from zapi.adapters.mongo_persistence import MongoPersistenceAdapter as _MongoPersistenceAdapter
from zapi.models.evolution_models import EvolutionRun, Generation, Strategy

router = APIRouter(prefix="/api/v1", tags=["evolution"])


class EvolutionDatabaseAdapter(_MongoPersistenceAdapter):
    """Compatibility alias for legacy tests and patch points."""


_DB_ADAPTER_SINGLETON: EvolutionDatabaseAdapter | None = None

RECOVERABLE_DB_INIT_EXCEPTIONS = (
    PyMongoError,
    OSError,
    TypeError,
    ValueError,
    AttributeError,
)


def _create_db_adapter() -> EvolutionDatabaseAdapter:
    """内部工厂，便于单元测试 patch。"""
    return EvolutionDatabaseAdapter()


def get_db_adapter() -> EvolutionDatabaseAdapter:
    """获取 DB 适配器（本地单例）。"""
    global _DB_ADAPTER_SINGLETON

    try:
        if _DB_ADAPTER_SINGLETON is None:
            _DB_ADAPTER_SINGLETON = _create_db_adapter()
        return _DB_ADAPTER_SINGLETON
    except RECOVERABLE_DB_INIT_EXCEPTIONS as exc:  # pragma: no cover - 保护性转换为 HTTP 异常
        raise HTTPException(status_code=500, detail=str(exc)) from exc


def get_db() -> EvolutionDatabaseAdapter:
    """FastAPI 依赖注入入口（间接调用，便于 patch）。"""
    try:
        return get_db_adapter()
    except HTTPException:
        raise
    except RECOVERABLE_DB_INIT_EXCEPTIONS as exc:
        raise HTTPException(status_code=500, detail="Database connection failed") from exc


# 创建依赖注入类型名（在函数定义后注册，便于依赖覆盖）
DbDependency = Annotated["EvolutionDatabaseAdapter", Depends(get_db)]


@router.get("/", response_model=dict)
def root() -> dict[str, str]:
    """Root endpoint for API health check."""
    return {"message": "Evolution API is running", "version": "1.0.0"}


@router.get("/runs", response_model=list[EvolutionRun])
def get_all_runs(db: DbDependency) -> list[EvolutionRun]:
    """Get list of all evolution runs."""
    runs = db.get_all_runs()
    if not runs:
        raise HTTPException(status_code=404, detail="No evolution runs found")
    return runs


@router.get("/runs/{run_id}/generations", response_model=list[Generation])
def get_generations_for_run(run_id: str, db: DbDependency) -> list[Generation]:
    """Get all generations for a specific evolution run."""
    generations = db.get_generations_by_run_id(run_id)
    if not generations:
        raise HTTPException(status_code=404, detail=f"No generations found for run_id {run_id}")
    return generations


@router.get("/generations/{generation_id}/best_strategy", response_model=Strategy)
def get_best_strategy_for_generation(generation_id: str, db: DbDependency) -> Strategy:
    """Get the best strategy for a specific generation."""
    strategy = db.get_best_strategy_by_generation_id(generation_id)
    if not strategy:
        raise HTTPException(
            status_code=404,
            detail=f"No best strategy found for generation_id {generation_id}",
        )
    return strategy
