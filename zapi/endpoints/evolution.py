from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from zapi.adapters.mongo_persistence import MongoPersistenceAdapter as _MongoPersistenceAdapter
from zapi.models.evolution_models import EvolutionRun, Generation, Strategy

router = APIRouter(prefix="/api/v1", tags=["evolution"])

# 创建依赖注入类型名
DbDependency = Annotated["EvolutionDatabaseAdapter", Depends(lambda: get_db_adapter())]


class EvolutionDatabaseAdapter(_MongoPersistenceAdapter):
    """Compatibility alias for legacy tests and patch points."""


def get_db_adapter() -> EvolutionDatabaseAdapter:
    """获取 DB 适配器（兼容旧 patch 路径）。

    - 旧测试 patch `api.endpoints.get_db_adapter`；这里每次运行期从该模块获取，确保 patch 生效。
    - 默认保持 legacy 单例逻辑，由 `api.endpoints.get_db_adapter` 内部控制。
    """
    try:
        from api import endpoints as legacy_endpoints

        return legacy_endpoints.get_db_adapter()  # 委托给兼容层，避免重复单例与 patch 失效
    except Exception as exc:  # pragma: no cover - 保护性转换为 HTTP 异常
        raise HTTPException(status_code=500, detail=str(exc))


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
