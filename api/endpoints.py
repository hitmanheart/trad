from fastapi import APIRouter, Depends, HTTPException

from api.models.evolution_models import EvolutionRun, Generation, Strategy
from autogen.persistence.mongo_adapter import MongoAdapter as MongoPersistenceAdapter

router = APIRouter()


# Module-level singleton variable to avoid calling functions in parameter defaults
_db_adapter_singleton = None


def get_db_adapter():
    """Get database adapter singleton instance.
    Using module-level singleton variable to avoid repeated connection creation."""
    global _db_adapter_singleton
    if _db_adapter_singleton is None:
        _db_adapter_singleton = MongoPersistenceAdapter()
    return _db_adapter_singleton


# Create dependency injection singleton
_db_dependency = Depends(get_db_adapter)


@router.get("/runs", response_model=list[EvolutionRun])
def get_all_runs(db: MongoPersistenceAdapter = _db_dependency):
    """Get list of all evolution runs."""
    runs = db.get_all_runs()
    if not runs:
        raise HTTPException(status_code=404, detail="No evolution runs found")
    return runs


@router.get("/runs/{run_id}/generations", response_model=list[Generation])
def get_generations_for_run(run_id: str, db: MongoPersistenceAdapter = _db_dependency):
    """Get all generations for a specific evolution run."""
    generations = db.get_generations_by_run_id(run_id)
    if not generations:
        raise HTTPException(status_code=404, detail=f"No generations found for run_id {run_id}")
    return generations


@router.get("/generations/{generation_id}/best_strategy", response_model=Strategy)
def get_best_strategy_for_generation(
    generation_id: str, db: MongoPersistenceAdapter = _db_dependency
):
    """Get the best strategy for a specific generation."""
    strategy = db.get_best_strategy_by_generation_id(generation_id)
    if not strategy:
        raise HTTPException(
            status_code=404, detail=f"No strategy found for generation_id {generation_id}"
        )
    return strategy
