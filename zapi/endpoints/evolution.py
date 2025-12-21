from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from zinfra.config.mongo_settings import DEFAULT_MONGO_URI, resolve_mongo_uri
from zapi.adapters.mongo_persistence import MongoPersistenceAdapter as _MongoPersistenceAdapter
from zapi.models.evolution_models import EvolutionRun, Generation, Strategy

router = APIRouter(prefix="/api/v1", tags=["evolution"])

# 创建依赖注入类型名
DbDependency = Annotated["EvolutionDatabaseAdapter", Depends(lambda: get_db_adapter())]


class EvolutionDatabaseAdapter(_MongoPersistenceAdapter):
    """Compatibility alias for legacy tests and patch points."""


_db_adapter_instance: EvolutionDatabaseAdapter | None = None


def get_db_adapter() -> EvolutionDatabaseAdapter:
    """Get DB adapter (singleton).

    Tests patch this symbol directly: `zapi.endpoints.evolution.get_db_adapter`.
    """

    global _db_adapter_instance
    if _db_adapter_instance is None:
        mongo_uri = resolve_mongo_uri(default=DEFAULT_MONGO_URI)
        _db_adapter_instance = EvolutionDatabaseAdapter(
            connection_string=mongo_uri,
            database_name="evolution_data",
            collection_name="runs",
        )
    return _db_adapter_instance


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
